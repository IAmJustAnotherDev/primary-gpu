from primary_gpu.gpus import discover


def test_laptop_intel_plus_nvidia(fake_system):
    fake_system.add_card(0, "0000:01:00.0", "nvidia", "10de", "25b9",
                         outputs={"HDMI-A-1": "connected", "DP-1": "disconnected"}, discrete=True)
    fake_system.add_card(1, "0000:00:02.0", "i915", "8086", "a7a0",
                         boot_vga=True, outputs={"eDP-1": "connected"})
    gpus = discover(fake_system.paths)
    assert [(g.index, g.pci, g.card, g.driver, g.role) for g in gpus] == [
        (1, "0000:00:02.0", "card1", "i915", "integrated"),
        (2, "0000:01:00.0", "card0", "nvidia", "discrete"),
    ]
    assert gpus[0].boot_vga and not gpus[1].boot_vga
    assert gpus[1].outputs == ("HDMI-A-1",)
    assert gpus[1].label() == "2  NVIDIA RTX A1000 Laptop GPU · discrete"


def test_two_identical_discrete_cards_get_distinct_indexes(fake_system):
    fake_system.add_card(0, "0000:06:00.0", "nvidia", "10de", "25b9", discrete=True)
    fake_system.add_card(1, "0000:05:00.0", "nvidia", "10de", "25b9", discrete=True)
    assert [(g.index, g.pci) for g in discover(fake_system.paths)] == [
        (1, "0000:05:00.0"), (2, "0000:06:00.0")]


def test_virtual_display_role(fake_system):
    fake_system.add_card(0, "0000:00:01.0", "virtio_gpu", "1af4", "1050", boot_vga=True)
    assert discover(fake_system.paths)[0].role == "virtual"


def test_single_gpu(fake_system):
    fake_system.add_card(0, "0000:00:02.0", "i915", "8086", "a7a0", boot_vga=True)
    assert len(discover(fake_system.paths)) == 1


def test_missing_udev_db_means_not_discrete(fake_system):
    fake_system.add_card(0, "0000:01:00.0", "amdgpu", "1002", "73ff", discrete=True)
    (fake_system.paths.udev_data / "c226:0").unlink()
    assert discover(fake_system.paths)[0].role == "integrated"


def test_no_drm_cards(fake_system):
    assert discover(fake_system.paths) == []


def test_virtio_card_uses_pci_parent(fake_system):
    fake_system.add_virtio_card(0, "0000:00:01.0")
    g = discover(fake_system.paths)[0]
    assert (g.pci, g.driver, g.role, g.boot_vga, g.model) == (
        "0000:00:01.0", "virtio_gpu", "virtual", True, "Red Hat, Inc. Virtio 1.0 GPU")


def test_non_pci_card_skipped(fake_system):
    fake_system.add_card(0, "0000:00:02.0", "i915", "8086", "a7a0", boot_vga=True)
    fake_system.add_platform_card(1, "evdi.0")
    assert [g.pci for g in discover(fake_system.paths)] == ["0000:00:02.0"]
