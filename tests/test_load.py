import zipfile

import pytest

from freddie.load import open_raw


def _read(year, kind, raw_dir):
    with open_raw(year, kind, raw_dir=raw_dir) as f:
        return f.read()


def test_extracted_folder(tmp_path):
    (tmp_path / "sample_2006").mkdir()
    (tmp_path / "sample_2006" / "sample_orig_2006.txt").write_bytes(b"a|b\n")
    assert _read(2006, "orig", tmp_path) == b"a|b\n"


def test_loose_txt(tmp_path):
    (tmp_path / "sample_perf_2007.txt").write_bytes(b"x\n")
    assert _read(2007, "perf", tmp_path) == b"x\n"


def test_zip(tmp_path):
    with zipfile.ZipFile(tmp_path / "sample_2010.zip", "w") as z:
        z.writestr("sample_orig_2010.txt", "z\n")
    assert _read(2010, "orig", tmp_path) == b"z\n"


def test_extracted_wins_over_zip(tmp_path):
    with zipfile.ZipFile(tmp_path / "sample_2016.zip", "w") as z:
        z.writestr("sample_orig_2016.txt", "zip\n")
    (tmp_path / "sample_orig_2016.txt").write_bytes(b"txt\n")
    assert _read(2016, "orig", tmp_path) == b"txt\n"


def test_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        _read(2006, "orig", tmp_path)
