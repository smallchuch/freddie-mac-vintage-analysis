import importlib
from pathlib import Path

import freddie.config


def test_data_dir_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("FREDDIE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("FREDDIE_RAW_DIR", raising=False)
    cfg = importlib.reload(freddie.config)
    assert cfg.RAW_DIR == tmp_path / "raw"
    assert cfg.PROCESSED_DIR == tmp_path / "processed"


def test_raw_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("FREDDIE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FREDDIE_RAW_DIR", str(tmp_path / "zips"))
    cfg = importlib.reload(freddie.config)
    assert cfg.RAW_DIR == Path(tmp_path / "zips")
