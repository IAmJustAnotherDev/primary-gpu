import os
from dataclasses import replace

from primary_gpu.gpus import Gpu
from primary_gpu.rule import Rule
from primary_gpu.status import resolve, session_start

G1 = Gpu(1, "0000:00:02.0", "card1", "i915", "Intel Iris Xe Graphics", "integrated", True, ("eDP-1",))
G2 = Gpu(2, "0000:01:00.0", "card0", "nvidia", "NVIDIA RTX A1000 Laptop GPU", "discrete", False, ("HDMI-A-1",))


def test_no_rule_active_is_boot_gpu():
    s = resolve([G1, G2], None, start=1000.0)
    assert (s.active, s.configured, s.pending) == (G1, G1, False)


def test_no_boot_vga_defaults_to_index_1():
    g1 = Gpu(1, "0000:05:00.0", "card0", "nvidia", "x", "discrete", False, ())
    g2 = Gpu(2, "0000:06:00.0", "card1", "nvidia", "x", "discrete", False, ())
    assert resolve([g1, g2], None, start=1000.0).configured == g1


def test_rule_older_than_session_is_active():
    s = resolve([G1, G2], Rule(G2.pci, G1.pci, mtime=900.0), start=1000.0)
    assert (s.active, s.configured, s.pending) == (G2, G2, False)


def test_rule_changed_this_session_is_pending():
    s = resolve([G1, G2], Rule(G2.pci, G1.pci, mtime=1100.0), start=1000.0)
    assert (s.active, s.configured, s.pending) == (G1, G2, True)


def test_switched_back_in_same_session_not_pending():
    s = resolve([G1, G2], Rule(G1.pci, G1.pci, mtime=1200.0), start=1000.0)
    assert (s.active, s.configured, s.pending) == (G1, G1, False)


def test_no_session_active_unknown():
    s = resolve([G1, G2], Rule(G2.pci, G1.pci, mtime=900.0), start=None)
    assert (s.active, s.configured, s.pending, s.start) == (None, G2, False, None)


def test_stale_rule_warns_and_falls_back():
    s = resolve([G1, G2], Rule("0000:09:00.0", G1.pci, mtime=900.0), start=1000.0)
    assert s.configured == G1
    assert len(s.warnings) == 1 and "0000:09:00.0" in s.warnings[0]


def test_no_gpus():
    s = resolve([], None, start=1000.0)
    assert (s.active, s.configured, s.pending) == (None, None, False)


def test_session_start_picks_users_gnome_shell(fake_system):
    fake_system.set_btime(1_000_000)
    tck = os.sysconf("SC_CLK_TCK")
    fake_system.add_process(100, "gnome-shell", uid=42, start_ticks=10 * tck)  # gdm greeter
    fake_system.add_process(200, "gnome-shell", uid=1000, start_ticks=50 * tck)
    fake_system.add_process(300, "bash", uid=1000, start_ticks=5 * tck)
    assert session_start(fake_system.paths, 1000) == 1_000_050.0


def test_session_start_none_without_gnome_shell(fake_system):
    fake_system.set_btime(1_000_000)
    assert session_start(fake_system.paths, 1000) is None


def test_rule_needs_rewrite_flags():
    assert resolve([G1, G2], None, 1000.0).rule_needs_rewrite is False
    assert resolve([G1, G2], Rule(G2.pci, G1.pci, 900.0), 1000.0).rule_needs_rewrite is False
    assert resolve([G1, G2], Rule("0000:09:00.0", G1.pci, 900.0), 1000.0).rule_needs_rewrite is True
    assert replace(resolve([G1, G2], None, 1000.0), rule_broken=True).rule_needs_rewrite is True
