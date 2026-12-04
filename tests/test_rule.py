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


def test_file_without_our_rule(tmp_path):
    p = tmp_path / "x.rules"
    p.write_text("# empty\n")
    assert read_rule(p) is None


def test_missing_active_at_login_header(tmp_path):
    p = tmp_path / "x.rules"
    p.write_text('SUBSYSTEM=="drm", KERNELS=="0000:01:00.0", TAG+="mutter-device-preferred-primary"\n')
    assert read_rule(p).active_at_login is None
