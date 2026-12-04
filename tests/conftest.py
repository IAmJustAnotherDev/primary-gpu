"""A fake system tree (sysfs, udev db, /proc, pci.ids) built under tmp_path."""

import os
from pathlib import Path

import pytest

from primary_gpu.paths import Paths

PCI_IDS = """\
10de  NVIDIA Corporation
\t25b9  GA107GLM [RTX A1000 Laptop GPU]
8086  Intel Corporation
\ta7a0  Raptor Lake-P [Iris Xe Graphics]
1af4  Red Hat, Inc.
\t1050  Virtio 1.0 GPU
"""


class FakeSystem:
    def __init__(self, root: Path):
        self.root = root
        self.paths = Paths(
            sysfs=root / "sys",
            udev_data=root / "run/udev/data",
            pci_ids=root / "pci.ids",
            proc=root / "proc",
            rule=root / "etc/udev/rules.d/61-primary-gpu.rules",
        )
        (root / "sys/class/drm").mkdir(parents=True)
        (root / "sys/devices").mkdir(parents=True)
        self.paths.udev_data.mkdir(parents=True)
        self.paths.proc.mkdir(parents=True)
        self.paths.pci_ids.write_text(PCI_IDS)

    def add_card(self, n, pci, driver, vendor, device, *, boot_vga=False, outputs=None, discrete=False):
        sysfs = self.paths.sysfs
        dev = sysfs / "devices" / pci
        dev.mkdir()
        (dev / "vendor").write_text(f"0x{vendor}\n")
        (dev / "device").write_text(f"0x{device}\n")
        (dev / "boot_vga").write_text("1\n" if boot_vga else "0\n")
        drv = sysfs / "bus/pci/drivers" / driver
        drv.mkdir(parents=True, exist_ok=True)
        (dev / "driver").symlink_to(drv)

        drm = sysfs / "class/drm"
        card = drm / f"card{n}"
        card.mkdir()
        (card / "device").symlink_to(dev)
        (card / "dev").write_text(f"226:{n}\n")
        for name, state in (outputs or {}).items():
            conn = drm / f"card{n}-{name}"
            conn.mkdir()
            (conn / "status").write_text(f"{state}\n")
        (drm / f"renderD{128 + n}").mkdir()

        tags = ["seat", "uaccess"] + (["switcheroo-discrete-gpu"] if discrete else [])
        db = [f"E:ID_PATH=pci-{pci}"] + [f"G:{t}" for t in tags] + [f"Q:{t}" for t in tags]
        (self.paths.udev_data / f"c226:{n}").write_text("\n".join(db) + "\n")

    def add_virtio_card(self, n, pci):
        """virtio-gpu: the card's device is virtio0, a child of the PCI device."""
        sysfs = self.paths.sysfs
        parent = sysfs / "devices" / pci
        parent.mkdir()
        (parent / "vendor").write_text("0x1af4\n")
        (parent / "device").write_text("0x1050\n")
        (parent / "boot_vga").write_text("1\n")
        dev = parent / "virtio0"
        dev.mkdir()
        (dev / "vendor").write_text("0x1af4\n")
        (dev / "device").write_text("0x0010\n")
        drv = sysfs / "bus/virtio/drivers/virtio_gpu"
        drv.mkdir(parents=True)
        (dev / "driver").symlink_to(drv)
        card = sysfs / "class/drm" / f"card{n}"
        card.mkdir()
        (card / "device").symlink_to(dev)
        (card / "dev").write_text(f"226:{n}\n")

    def add_platform_card(self, n, name):
        """A DRM card with no PCI device behind it (e.g. a DisplayLink evdi dock)."""
        dev = self.paths.sysfs / "devices/platform" / name
        dev.mkdir(parents=True)
        card = self.paths.sysfs / "class/drm" / f"card{n}"
        card.mkdir()
        (card / "device").symlink_to(dev)
        (card / "dev").write_text(f"226:{n}\n")

    def set_btime(self, epoch):
        (self.paths.proc / "stat").write_text(f"cpu  1 2 3 4\nbtime {epoch}\nprocesses 1\n")

    def add_process(self, pid, comm, uid, start_ticks):
        d = self.paths.proc / str(pid)
        d.mkdir()
        (d / "comm").write_text(f"{comm}\n")
        (d / "status").write_text(f"Name:\t{comm}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n")
        # comm in stat with a space and parens forces parsing after the last ')'
        fields = ["S"] + ["0"] * 18 + [str(start_ticks)] + ["0"] * 10
        (d / "stat").write_text(f"{pid} ({comm.replace('-', ' ')} (x)) " + " ".join(fields) + "\n")


@pytest.fixture
def fake_system(tmp_path):
    return FakeSystem(tmp_path)
