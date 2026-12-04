"""The only place that runs other programs: installing the rule as root."""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

Runner = Callable[[list[str]], int]

# Swapped for pkexec when the GNOME extension needs a graphical password prompt.
ELEVATE: list[str] = ["sudo"]


def run(cmd: list[str]) -> int:
    try:
        return subprocess.run(cmd).returncode
    except FileNotFoundError:
        return 127


def install_rule(content: str, dest: Path, runner: Runner = run) -> str | None:
    """Returns None on success, else the step that failed: "install", "reload" or "trigger"."""
    fd, tmp = tempfile.mkstemp(suffix=".rules")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
        steps = {
            "install": ELEVATE + ["install", "-m", "644", tmp, str(dest)],
            "reload": ELEVATE + ["udevadm", "control", "--reload"],
            "trigger": ELEVATE + ["udevadm", "trigger", "--subsystem-match=drm"],
        }
        for step, cmd in steps.items():
            if runner(cmd) != 0:
                return step
        return None
    finally:
        os.unlink(tmp)

