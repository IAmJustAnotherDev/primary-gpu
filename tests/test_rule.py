import pytest

from primary_gpu.rule import read_rule, render_rule


def test_render_exact_text():
    assert render_rule("0000:01:00.0", "0000:00:02.0") == (
        "# Managed by primary-gpu. Do not edit by hand.\n"
        "# active-at-login: 0000:00:02.0\n"
        'SUBSYSTEM=="drm", KERNEL=="card*", KERNELS=="0000:01:00.0", '
        'TAG+="mutter-device-preferred-primary"\n')


def test_round_trip(tmp_path):
    p = tmp_path / "61-primary-gpu.rules"
    p.write_text(render_rule("0000:01:00.0", "0000:00:02.0"))
    r = read_rule(p)
    assert (r.pci, r.active_at_login) == ("0000:01:00.0", "0000:00:02.0")
    assert r.mtime == p.stat().st_mtime


def test_missing_file(tmp_path):
    assert read_rule(tmp_path / "nope.rules") is None


def test_missing_active_at_login_header(tmp_path):
    p = tmp_path / "x.rules"
    p.write_text('SUBSYSTEM=="drm", KERNELS=="0000:01:00.0", TAG+="mutter-device-preferred-primary"\n')
    assert read_rule(p).active_at_login is None


def test_tag_before_kernels(tmp_path):
    p = tmp_path / "x.rules"
    p.write_text('SUBSYSTEM=="drm", TAG+="mutter-device-preferred-primary", KERNELS=="0000:01:00.0"\n')
    assert read_rule(p).pci == "0000:01:00.0"


def test_commented_out_rule_is_not_a_rule(tmp_path):
    p = tmp_path / "x.rules"
    p.write_text('#SUBSYSTEM=="drm", KERNELS=="0000:01:00.0", TAG+="mutter-device-preferred-primary"\n')
    with pytest.raises(ValueError):
        read_rule(p)


def test_existing_file_without_our_rule_is_an_error(tmp_path):
    p = tmp_path / "x.rules"
    p.write_text("# empty\n")
    with pytest.raises(ValueError):
        read_rule(p)
