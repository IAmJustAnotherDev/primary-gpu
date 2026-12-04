"""Every filesystem location the tool reads or writes, overridable in tests."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Paths:
    sysfs: Path = Path("/sys")
    udev_data: Path = Path("/run/udev/data")
    pci_ids: Path = Path("/usr/share/hwdata/pci.ids")
    proc: Path = Path("/proc")
    rule: Path = Path("/etc/udev/rules.d/61-primary-gpu.rules")
