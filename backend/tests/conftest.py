from __future__ import annotations
import os
import tempfile
import pytest


@pytest.fixture()
def conn(monkeypatch):
    """每个用例一个全新库：种子后主卡逻5→物5，逻2已迁到物12。"""
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    monkeypatch.setenv("SPAREMAP_DB", tmp.name)
    from app.db import db as db_ctx
    from app.seed import seed_if_empty

    seed_if_empty()
    with db_ctx() as c:
        yield c
    for suffix in ("", "-wal", "-shm"):
        try:
            os.unlink(tmp.name + suffix)
        except FileNotFoundError:
            pass
