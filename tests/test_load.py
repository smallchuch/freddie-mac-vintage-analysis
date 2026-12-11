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


def test_codes_keep_their_leading_zeros(tmp_path, monkeypatch):
    # Regression (2026-12-11): with dtype="category", pandas 3 read "01" as the number 1, so no
    # zero balance code ever matched "01"/"02"/... and no loan was flagged prepaid.
    import freddie.load as load
    from freddie.config import PERF_COLS

    def row(period, dlq, zbc):
        values = dict.fromkeys(PERF_COLS, "")
        values.update(loan_id="F07Q10000001", period=period, current_dlq_status=dlq, zero_balance_code=zbc)
        return "|".join(values[c] for c in PERF_COLS)

    lines = [row("200701", "00", ""), row("200702", "03", ""), row("200703", "00", "01")]
    (tmp_path / "sample_perf_2007.txt").write_text("\n".join(lines) + "\n")
    monkeypatch.setattr(load, "RAW_DIR", tmp_path)

    perf = load.load_perf(2007)
    assert perf["zero_balance_code"].isin(["01"]).sum() == 1
    assert perf["current_dlq_status"].tolist() == ["00", "03", "00"]
