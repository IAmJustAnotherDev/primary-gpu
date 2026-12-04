"""The only place that runs other programs: installing the rule as root."""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Sequence

Runner = Callable[[list[str]], int]

# One elevated call does everything; the paths arrive as $1/$2, never as script text.
SCRIPT = ('install -m 644 "$1" "$2" || exit 10; '
          'udevadm control --reload || exit 11; '
          'udevadm trigger --subsystem-match=drm || exit 12')
_FAILED_STEP = {11: "reload", 12: "trigger"}
PKEXEC_DISMISSED = 126


def run(cmd: list[str]) -> int:
    try:
        return subprocess.run(cmd).returncode
    except FileNotFoundError:
        return 127


def install_rule(content: str, dest: Path, runner: Runner = run,
                 elevate: Sequence[str] = ("sudo",)) -> str | None:
    """None on success, else "cancelled", "install", "reload" or "trigger"."""
    fd, tmp = tempfile.mkstemp(suffix=".rules")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
        code = runner([*elevate, "/bin/sh", "-c", SCRIPT, "primary-gpu", tmp, str(dest)])
    finally:
        os.unlink(tmp)
    if code == 0:
        return None
    if code == PKEXEC_DISMISSED and elevate[0] == "pkexec":
        return "cancelled"
    return _FAILED_STEP.get(code, "install")
