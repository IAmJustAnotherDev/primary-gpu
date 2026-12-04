from pathlib import Path

import pytest

from primary_gpu.system import SCRIPT, install_rule


def test_one_elevated_shell_call_with_positional_paths(tmp_path):
    seen = []

    def runner(cmd):
        seen.append((cmd, Path(cmd[5]).read_text()))
        return 0

    assert install_rule("RULE\n", tmp_path / "61.rules", runner) is None
    (cmd, content), = seen
    assert cmd[:4] == ["sudo", "/bin/sh", "-c", SCRIPT] and cmd[4] == "primary-gpu"
    assert cmd[6] == str(tmp_path / "61.rules") and content == "RULE\n"
    assert not Path(cmd[5]).exists()  # temp file removed


def test_script_passes_paths_as_arguments_not_text():
    assert SCRIPT == ('install -m 644 "$1" "$2" || exit 10; '
                      'udevadm control --reload || exit 11; '
                      'udevadm trigger --subsystem-match=drm || exit 12')


def test_pkexec_elevation(tmp_path):
    seen = []
    install_rule("R\n", tmp_path / "x", lambda c: seen.append(c) or 0, elevate=("pkexec",))
    assert seen[0][0] == "pkexec" and seen[0][1] == "/bin/sh"


@pytest.mark.parametrize("code,elevate,result", [
    (11, ("sudo",), "reload"), (12, ("sudo",), "trigger"), (10, ("sudo",), "install"),
    (1, ("sudo",), "install"), (127, ("pkexec",), "install"),
    (126, ("pkexec",), "cancelled"), (126, ("sudo",), "install")])
def test_result_mapping(tmp_path, code, elevate, result):
    assert install_rule("R\n", tmp_path / "x", lambda c: code, elevate=elevate) == result


def test_temp_file_removed_on_failure(tmp_path):
    seen = []
    install_rule("R\n", tmp_path / "x", lambda c: seen.append(c) or 1)
    assert not Path(seen[0][5]).exists()
