from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def app(tmp_path):
    """每个测试用独立 SQLite 文件，互不影响。"""
    return create_app(Settings(db_path=tmp_path / "test.db"))


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db(app):
    return app.state.db
