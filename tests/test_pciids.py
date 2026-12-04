import pytest

from primary_gpu.pciids import model_name

SAMPLE = """\
# comment line
10de  NVIDIA Corporation
\t25b9  GA107GLM [RTX A1000 Laptop GPU]
\t\t17aa 2317  some subsystem
8086  Intel Corporation
\ta7a0  Raptor Lake-P [Iris Xe Graphics]
1af4  Red Hat, Inc.
\t1050  Virtio 1.0 GPU
"""


@pytest.fixture
def ids(tmp_path):
    p = tmp_path / "pci.ids"
    p.write_text(SAMPLE)
    return p


def test_bracket_text_with_short_vendor(ids):
    assert model_name(ids, "10de", "25b9") == "NVIDIA RTX A1000 Laptop GPU"
    assert model_name(ids, "8086", "a7a0") == "Intel Iris Xe Graphics"


def test_no_brackets_uses_device_name_and_full_vendor(ids):
    assert model_name(ids, "1af4", "1050") == "Red Hat, Inc. Virtio 1.0 GPU"


def test_unknown_device_falls_back_to_ids(ids):
    assert model_name(ids, "10de", "ffff") == "NVIDIA 10de:ffff"
    assert model_name(ids, "abcd", "0001") == "abcd:0001"


def test_missing_database_falls_back_to_ids(tmp_path):
    assert model_name(tmp_path / "nope", "10de", "25b9") == "10de:25b9"


def test_comments_and_subsystem_lines_ignored(ids):
    # the subsystem line under 25b9 must not be mistaken for a device
    assert model_name(ids, "10de", "17aa") == "NVIDIA 10de:17aa"
