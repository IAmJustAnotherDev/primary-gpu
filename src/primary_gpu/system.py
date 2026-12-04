"""The only place that runs other programs: installing the rule (as root) and logging out."""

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


def install_rule(content: str, dest: Path, runner: Runner = run) -> bool:
    fd, tmp = tempfile.mkstemp(suffix=".rules")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
        steps = [
            ELEVATE + ["install", "-m", "644", tmp, str(dest)],
            ELEVATE + ["udevadm", "control", "--reload"],
            ELEVATE + ["udevadm", "trigger", "--subsystem-match=drm"],
        ]
        return all(runner(cmd) == 0 for cmd in steps)  # all() stops at the first failure
    finally:
        os.unlink(tmp)


def logout(runner: Runner = run) -> bool:
    return runner(["gnome-session-quit", "--logout", "--no-prompt"]) == 0
