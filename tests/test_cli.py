import json
import os
import shutil
from pathlib import Path

import pytest

from primary_gpu.cli import main
from primary_gpu.rule import read_rule, render_rule

UID = 1000


def laptop(fs, with_session=True):
    fs.add_card(0, "0000:01:00.0", "nvidia", "10de", "25b9",
                outputs={"HDMI-A-1": "connected"}, discrete=True)
    fs.add_card(1, "0000:00:02.0", "i915", "8086", "a7a0",
                boot_vga=True, outputs={"eDP-1": "connected"})
    fs.set_btime(1_000_000)
    if with_session:
        fs.add_process(200, "gnome-shell", uid=UID, start_ticks=100 * os.sysconf("SC_CLK_TCK"))


def write_rule(fs, pci, active_at_login, mtime):
    fs.paths.rule.parent.mkdir(parents=True, exist_ok=True)
    fs.paths.rule.write_text(render_rule(pci, active_at_login))
    os.utime(fs.paths.rule, (mtime, mtime))


class FakeRunner:
    """Records commands; on a successful elevated /bin/sh call really copies the temp file
    to the destination ($1 -> $2) so later reads see it."""

    def __init__(self, code=0):
        self.code = code
        self.calls = []

    def __call__(self, cmd):
        self.calls.append(cmd)
        if isinstance(self.code, BaseException):
            raise self.code
        if self.code == 0 and cmd[1] == "/bin/sh":
            Path(cmd[6]).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(cmd[5], cmd[6])
        return self.code


def run(fs, *argv, **kw):
    return main(list(argv), paths=fs.paths, uid=UID, **kw)


def test_list_text(fake_system, capsys):
    laptop(fake_system)
    assert run(fake_system, "list") == 0
    assert capsys.readouterr().out.splitlines() == [
        "* 1  Intel Iris Xe Graphics · integrated   eDP-1   [active]",
        "  2  NVIDIA RTX A1000 Laptop GPU · discrete   HDMI-A-1",
    ]


def test_list_no_gpus(fake_system, capsys):
    assert run(fake_system, "list") == 0
    assert capsys.readouterr().out == "No GPUs found.\n"


def test_status_json_matches_list_json(fake_system, capsys):
    laptop(fake_system)
    run(fake_system, "list", "--json")
    a = json.loads(capsys.readouterr().out)
    run(fake_system, "status", "--json")
    b = json.loads(capsys.readouterr().out)
    assert a == b
    assert (a["active"], a["configured"], a["pending"], a["warnings"]) == (1, 1, False, [])
    assert a["rule_needs_rewrite"] is False
    assert a["gpus"][1] == {
        "index": 2, "pci": "0000:01:00.0", "card": "card0", "driver": "nvidia",
        "model": "NVIDIA RTX A1000 Laptop GPU", "role": "discrete",
        "label": "2  NVIDIA RTX A1000 Laptop GPU · discrete",
        "boot_vga": False, "outputs": ["HDMI-A-1"],
    }


def test_set_writes_rule_and_says_to_log_out(fake_system, capsys):
    laptop(fake_system)
    r = FakeRunner()
    assert run(fake_system, "set", "2", runner=r) == 0
    rule = read_rule(fake_system.paths.rule)
    assert (rule.pci, rule.active_at_login) == ("0000:01:00.0", "0000:00:02.0")
    assert all(c[0] == "sudo" for c in r.calls)  # nothing but the rule install runs
    assert capsys.readouterr().out.splitlines() == [
        "Selected: 2  NVIDIA RTX A1000 Laptop GPU · discrete",
        "Log out and back in to apply.",
    ]


@pytest.mark.parametrize("flag", ["--logout", "--no-logout"])
def test_logout_flags_are_gone(fake_system, flag):
    laptop(fake_system)
    with pytest.raises(SystemExit) as exc:
        run(fake_system, "set", "2", flag, runner=FakeRunner())
    assert exc.value.code == 2


def test_set_twice_in_session_back_to_active(fake_system, capsys):  # Review Focus 1
    laptop(fake_system)
    r = FakeRunner()
    run(fake_system, "set", "2", runner=r)
    run(fake_system, "set", "1", runner=r)
    assert "This GPU is already in use; no logout needed." in capsys.readouterr().out
    assert read_rule(fake_system.paths.rule).active_at_login == "0000:00:02.0"
    run(fake_system, "status", "--json")
    assert json.loads(capsys.readouterr().out)["pending"] is False


def test_status_text_pending(fake_system, capsys):
    laptop(fake_system)
    run(fake_system, "set", "2", runner=FakeRunner())
    capsys.readouterr()
    run(fake_system, "status")
    assert capsys.readouterr().out.splitlines() == [
        "Active now:    1  Intel Iris Xe Graphics · integrated",
        "After login:   2  NVIDIA RTX A1000 Laptop GPU · discrete   (log out to apply)",
    ]


def test_status_text_without_session(fake_system, capsys):
    laptop(fake_system, with_session=False)
    run(fake_system, "status")
    assert capsys.readouterr().out.splitlines()[0] == "Active now:    unknown"


def test_set_without_session_says_next_login(fake_system, capsys):  # Review Focus 3
    laptop(fake_system, with_session=False)
    assert run(fake_system, "set", "2", runner=FakeRunner()) == 0
    assert "Takes effect at your next GNOME login." in capsys.readouterr().out


def test_sudo_failed_exit_2(fake_system, capsys):
    laptop(fake_system)
    r = FakeRunner(code=1)
    assert run(fake_system, "set", "2", runner=r) == 2
    out = capsys.readouterr()
    assert "Selected" not in out.out
    assert "error: could not install the rule (authentication failed or not allowed)" in out.err


def test_set_uses_sudo_by_default(fake_system):
    laptop(fake_system)
    r = FakeRunner()
    run(fake_system, "set", "2", runner=r)
    assert len(r.calls) == 1 and r.calls[0][0] == "sudo"


def test_pkexec_dismissed_exit_3(fake_system, capsys):
    laptop(fake_system)
    r = FakeRunner(code=126)
    assert run(fake_system, "set", "2", "--pkexec", runner=r) == 3
    out = capsys.readouterr()
    assert r.calls[0][0] == "pkexec"
    assert "Selected" not in out.out and "error: cancelled" in out.err


def test_pkexec_success(fake_system, capsys):
    laptop(fake_system)
    r = FakeRunner()
    assert run(fake_system, "set", "2", "--pkexec", runner=r) == 0
    assert r.calls[0][0] == "pkexec"
    assert read_rule(fake_system.paths.rule).pci == "0000:01:00.0"


@pytest.mark.parametrize("arg", ["nvidia", "0", "3", "-1"])
def test_bad_index_exit_1(fake_system, capsys, arg):  # Review Focus 5
    laptop(fake_system)
    r = FakeRunner()
    assert run(fake_system, "set", arg, runner=r) == 1
    assert r.calls == []
    assert "choose 1-2 (see 'primary-gpu list')" in capsys.readouterr().err


def test_already_selected_no_write(fake_system, capsys):
    laptop(fake_system)
    r = FakeRunner()
    assert run(fake_system, "set", "1", runner=r) == 0
    assert r.calls == []
    assert "Already selected: 1  Intel Iris Xe Graphics · integrated" in capsys.readouterr().out


def test_single_gpu_set(fake_system, capsys):
    fake_system.add_card(0, "0000:00:02.0", "i915", "8086", "a7a0", boot_vga=True)
    r = FakeRunner()
    assert run(fake_system, "set", "1", runner=r) == 0
    assert r.calls == []
    assert capsys.readouterr().out == "Only one GPU (1  Intel Iris Xe Graphics · integrated); nothing to switch.\n"


def test_stale_rule_warning_on_stderr(fake_system, capsys):  # Review Focus 2
    laptop(fake_system)
    write_rule(fake_system, "0000:09:00.0", "0000:00:02.0", mtime=1.0)
    assert run(fake_system, "list") == 0
    assert "warning: rule names 0000:09:00.0" in capsys.readouterr().err


def test_no_subcommand_exit_1(fake_system, capsys):
    assert run(fake_system) == 1


def test_set_rewrites_stale_rule_even_if_target_is_default(fake_system, capsys):
    laptop(fake_system)
    write_rule(fake_system, "0000:09:00.0", "0000:00:02.0", mtime=1.0)
    r = FakeRunner()
    assert run(fake_system, "set", "1", runner=r) == 0
    assert read_rule(fake_system.paths.rule).pci == "0000:00:02.0"
    capsys.readouterr()
    run(fake_system, "list")
    assert capsys.readouterr().err == ""


def test_unparseable_rule_warns_and_set_rewrites_it(fake_system, capsys):
    laptop(fake_system)
    fake_system.paths.rule.parent.mkdir(parents=True)
    fake_system.paths.rule.write_text("# someone emptied this\n")
    run(fake_system, "status")
    assert "warning:" in capsys.readouterr().err
    assert run(fake_system, "set", "1", runner=FakeRunner()) == 0
    assert read_rule(fake_system.paths.rule).pci == "0000:00:02.0"


def test_ctrl_c_at_sudo_prompt_exit_3(fake_system, capsys):
    laptop(fake_system)
    assert run(fake_system, "set", "2", runner=FakeRunner(code=KeyboardInterrupt())) == 3
    assert "error: cancelled" in capsys.readouterr().err


def test_udev_reload_failure_says_rule_was_installed(fake_system, capsys):
    laptop(fake_system)
    assert run(fake_system, "set", "2", runner=FakeRunner(code=11)) == 2
    assert ("error: rule installed but udev reload failed; run as root: "
            "udevadm control --reload && udevadm trigger --subsystem-match=drm") in capsys.readouterr().err


def test_unknown_active_stays_unknown_after_set(fake_system, capsys):
    laptop(fake_system)
    fake_system.paths.rule.parent.mkdir(parents=True)
    # hand-written during this session, no active-at-login header
    fake_system.paths.rule.write_text(
        'SUBSYSTEM=="drm", KERNELS=="0000:01:00.0", TAG+="mutter-device-preferred-primary"\n')
    assert run(fake_system, "set", "1", runner=FakeRunner()) == 0
    assert "Log out and back in to apply." in capsys.readouterr().out
    run(fake_system, "status", "--json")
    assert json.loads(capsys.readouterr().out)["active"] is None


def test_json_rule_needs_rewrite_for_unparseable_rule(fake_system, capsys):
    laptop(fake_system)
    fake_system.paths.rule.parent.mkdir(parents=True)
    fake_system.paths.rule.write_text("# someone emptied this\n")
    run(fake_system, "status", "--json")
    assert json.loads(capsys.readouterr().out)["rule_needs_rewrite"] is True
