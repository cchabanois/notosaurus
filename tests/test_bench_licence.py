"""tools/bench.py's test relay licence, as the private repository keeps it: its licences/
folder first, its root as before (2026-11-29)."""

from tools import bench

KEY = "nts_" + "a" * 40


def test_a_key_in_the_licences_folder_first(tmp_path):
    (tmp_path / "licences").mkdir()
    (tmp_path / "licences" / "test-licence-dev").write_text(f"Key: {KEY}\nId: 123\n")
    (tmp_path / ".test-licence-bench").write_text("Key: nts_old\n")  # an older place, its own
    assert bench.kept_key(tmp_path) == KEY


def test_a_key_where_it_was_kept_before(tmp_path):
    (tmp_path / ".test-licence-bench").write_text(f"Key: {KEY}\n")
    assert bench.kept_key(tmp_path) == KEY


def test_no_key(tmp_path):
    assert bench.kept_key(tmp_path) == ""
