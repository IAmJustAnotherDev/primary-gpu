"""The udev rule that tells mutter which GPU to prefer as primary."""

import re
from dataclasses import dataclass
from pathlib import Path

TAG = "mutter-device-preferred-primary"

_ACTIVE = re.compile(r"^# active-at-login:\s*(\S+)", re.MULTILINE)
_RULE = re.compile(r'KERNELS=="([^"]+)".*TAG\+="' + re.escape(TAG) + '"')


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
    try:
        text = path.read_text()
        mtime = path.stat().st_mtime
    except OSError:
        return None
    rule = _RULE.search(text)
    if rule is None:
        return None
    active = _ACTIVE.search(text)
    return Rule(pci=rule.group(1), active_at_login=active.group(1) if active else None, mtime=mtime)
