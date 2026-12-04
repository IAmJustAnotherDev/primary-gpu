"""Readable GPU model names from the pci.ids hardware database."""

import re
from pathlib import Path

SHORT_VENDORS = {"10de": "NVIDIA", "8086": "Intel", "1002": "AMD"}

_BRACKETS = re.compile(r"\[([^\]]+)\][^\[]*$")


def _lookup(pci_ids: Path, vendor_id: str, device_id: str) -> tuple[str | None, str | None]:
    """Return (vendor name, device name) from the database; either may be None."""
    vendor_name = None
    try:
        with pci_ids.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                if not line.strip() or line.startswith("#"):
                    continue
                if not line.startswith("\t"):
                    if vendor_name is not None:
                        break  # past the wanted vendor's block
                    if line[:4].lower() == vendor_id:
                        vendor_name = line[4:].strip()
                elif vendor_name is not None and not line.startswith("\t\t"):
                    if line[1:5].lower() == device_id:
                        return vendor_name, line[5:].strip()
    except OSError:
        pass
    return vendor_name, None


def model_name(pci_ids: Path, vendor_id: str, device_id: str) -> str:
    """E.g. 'NVIDIA Corporation GA107GLM [RTX A1000 Laptop GPU]' -> 'NVIDIA RTX A1000 Laptop GPU'."""
    vendor_name, device_name = _lookup(pci_ids, vendor_id, device_id)
    vendor = SHORT_VENDORS.get(vendor_id, vendor_name) if vendor_name else None
    if device_name is None:
        ids = f"{vendor_id}:{device_id}"
        return f"{vendor} {ids}" if vendor else ids
    match = _BRACKETS.search(device_name)
    device = match.group(1) if match else device_name
    return f"{vendor} {device}"
