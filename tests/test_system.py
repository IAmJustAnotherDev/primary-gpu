from pathlib import Path

from primary_gpu.system import install_rule


def test_install_runs_three_elevated_commands_in_order(tmp_path):
    calls = []

    def runner(cmd):
        if cmd[1] == "install":
            calls.append(("content", Path(cmd[4]).read_text()))
        calls.append(cmd)
        return 0

    assert install_rule("RULE\n", tmp_path / "61.rules", runner) is None
    assert calls[0] == ("content", "RULE\n")
    assert calls[1][:4] == ["sudo", "install", "-m", "644"]
    assert calls[1][5] == str(tmp_path / "61.rules")
    assert calls[2] == ["sudo", "udevadm", "control", "--reload"]
    assert calls[3] == ["sudo", "udevadm", "trigger", "--subsystem-match=drm"]
    assert not Path(calls[1][4]).exists()  # temp file removed


def test_install_stops_on_failure_and_cleans_temp(tmp_path):
    seen = []

    def runner(cmd):
        seen.append(cmd)
        return 1  # e.g. sudo cancelled

    assert install_rule("RULE\n", tmp_path / "61.rules", runner) == "install"
    assert len(seen) == 1 and not Path(seen[0][4]).exists()



def test_install_reports_failed_udev_step(tmp_path):
    def runner(cmd):
        return 1 if cmd[1:3] == ["udevadm", "trigger"] else 0
    assert install_rule("RULE\n", tmp_path / "61.rules", runner) == "trigger"
