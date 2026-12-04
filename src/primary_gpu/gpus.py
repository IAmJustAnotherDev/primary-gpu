"""Discover GPUs from sysfs and the udev database."""

import re
from dataclasses import dataclass
from pathlib import Path

from .paths import Paths
from .pciids import model_name

DISCRETE_TAG = "switcheroo-discrete-gpu"
VIRTUAL_DRIVERS = {"virtio_gpu", "qxl", "bochs", "vmwgfx", "cirrus"}
_CARD = re.compile(r"^card\d+$")
_PCI = re.compile(r"^[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]$")


@dataclass(frozen=True)
class Gpu:
    index: int
    pci: str
    card: str
    driver: str
    model: str
    role: str
    boot_vga: bool
    outputs: tuple[str, ...]

    def label(self) -> str:
        return f"{self.index}  {self.model} · {self.role}"


def _read(path: Path, default: str = "") -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return default


def _udev_tags(paths: Paths, card: Path) -> set[str]:
    dev = _read(card / "dev")  # "226:0"
    text = _read(paths.udev_data / f"c{dev}") if dev else ""
    return {line[2:] for line in text.splitlines() if line.startswith(("G:", "Q:"))}


def _role(driver: str, tags: set[str]) -> str:
    if DISCRETE_TAG in tags:
        return "discrete"
    if driver in VIRTUAL_DRIVERS:
        return "virtual"
    return "integrated"


def _outputs(drm: Path, card: str) -> tuple[str, ...]:
    prefix = f"{card}-"
    return tuple(
        conn.name[len(prefix):]
        for conn in sorted(drm.glob(f"{prefix}*"))
        if _read(conn / "status") == "connected"
    )


def _pci_device(device: Path) -> Path | None:
    """The device itself if it's PCI, else its nearest PCI ancestor (e.g. virtio-gpu)."""
    for d in (device, *device.parents):
        if _PCI.match(d.name):
            return d
    return None


def discover(paths: Paths) -> list[Gpu]:
    drm = paths.sysfs / "class/drm"
    found = []
    for card in drm.iterdir() if drm.is_dir() else ():
        if not _CARD.match(card.name):
            continue
        device = (card / "device").resolve()
        pci = _pci_device(device)
        if pci is None:
            continue  # not a PCI GPU (e.g. a DisplayLink dock); mutter can't use it as primary
        driver_link = device / "driver"
        driver = driver_link.resolve().name if driver_link.exists() else "unknown"
        vendor = _read(pci / "vendor").removeprefix("0x").lower()
        device_id = _read(pci / "device").removeprefix("0x").lower()
        found.append(dict(
            pci=pci.name,
            card=card.name,
            driver=driver,
            model=model_name(paths.pci_ids, vendor, device_id),
            role=_role(driver, _udev_tags(paths, card)),
            boot_vga=_read(pci / "boot_vga") == "1",
            outputs=_outputs(drm, card.name),
        ))
    found.sort(key=lambda g: g["pci"])
    return [Gpu(index=i, **g) for i, g in enumerate(found, start=1)]
