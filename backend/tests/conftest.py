"""Shared pytest fixtures for ToneAnvil backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_dir = tmp_path / "data"
    exports_dir = tmp_path / "exports"
    tmp_dir = tmp_path / "tmp"
    db_path = data_dir / "test_toneanvil.db"

    monkeypatch.setattr(config, "DATA_DIR", data_dir)
    monkeypatch.setattr(config, "EXPORTS_DIR", exports_dir)
    monkeypatch.setattr(config, "TMP_DIR", tmp_dir)
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(db, "DB_PATH", db_path)
    monkeypatch.setattr(db, "EXPORTS_DIR", exports_dir)

    config.ensure_directories()
    db.reset_engine_for_tests(db_path)
    return {
        "root": tmp_path,
        "data_dir": data_dir,
        "exports_dir": exports_dir,
        "db_path": db_path,
    }


@pytest.fixture()
def client(test_env):
    with TestClient(app) as c:
        yield c
