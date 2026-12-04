"""The udev rule that tells mutter which GPU to prefer as primary."""

import re
from dataclasses import dataclass
from pathlib import Path

TAG = "mutter-device-preferred-primary"

_ACTIVE = re.compile(r"^# active-at-login:\s*(\S+)", re.MULTILINE)
_KERNELS = re.compile(r'KERNELS=="([^"]+)"')
_TAG = 'TAG+="' + TAG + '"'


@dataclass(frozen=True)
class Rule:
    pci: str
    active_at_login: str | None  # PCI address of the GPU in use when the session started
    mtime: float


def render_rule(pci: str, active_at_login: str) -> str:
    return (
        "# Managed by primary-gpu. Do not edit by hand.\n"
        f"# active-at-login: {active_at_login}\n"
        f'SUBSYSTEM=="drm", KERNEL=="card*", KERNELS=="{pci}", TAG+="{TAG}"\n'
    )


def read_rule(path: Path) -> Rule | None:
    """None if there is no rule file; ValueError if it exists but has no usable rule."""
    try:
        text = path.read_text()
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return None
    except OSError as e:
        raise ValueError(f"cannot read {path}: {e.strerror}") from e
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#") or _TAG not in line:
            continue
        kernels = _KERNELS.search(line)
        if kernels:
            active = _ACTIVE.search(text)
            return Rule(kernels.group(1), active.group(1) if active else None, mtime)
    raise ValueError(f"{path} has no primary-gpu rule")
