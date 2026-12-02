"""HTTP 契约走查：前端 api.js 实际调用的路径与字段。"""
from __future__ import annotations
import tempfile
import os

import pytest


@pytest.fixture()
def client(monkeypatch):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    monkeypatch.setenv("SPAREMAP_DB", tmp.name)
    from fastapi.testclient import TestClient
    from app.main import app
    from app.seed import seed_if_empty

    seed_if_empty()  # app 模块已缓存时不会再自动种子，这里对新库显式建表灌种
    with TestClient(app) as c:
        yield c
    for suffix in ("", "-wal", "-shm"):
        try:
            os.unlink(tmp.name + suffix)
        except FileNotFoundError:
            pass


CUT = {"lba": 5, "payload": "半截乙", "stance": "旧块",
       "watermark": "半截半3", "fixture": "半截乙逻辑5"}


def test_半截读出补齐全链路_http(client):
    r = client.post("/api/读写/半截", json=CUT)
    assert r.status_code == 200
    body = r.json()
    assert body["align"] == "错位" and body["listen"] == "旧块"
    assert body["payload"] == "半截乙" and body["mapped_kind"] == "落空"

    r = client.post("/api/读写/读出", json={"lba": 5})
    assert r.json()["payload"] == "半截乙"
    assert r.json()["eff_phys"] == r.json()["old_phys"]

    r = client.post("/api/读写/读回", json={"lba": 5})
    assert r.json()["verify"] == "失败"

    r = client.get("/api/在途")
    rows = r.json()
    assert len(rows) == 1 and rows[0]["lba"] == 5 and rows[0]["heard_payload"] == "半截乙"

    r = client.post("/api/读写/补齐", json={"lba": 5, "payload": "补齐乙完整串"})
    assert r.status_code == 200 and r.json()["align"] == "对齐"
    assert client.get("/api/在途").json() == []

    r = client.post("/api/夹具/对拍", json={"name": "半截乙逻辑5"})
    report = r.json()
    assert report["red"] == 0
    rows = client.get(f"/api/夹具/对拍?batch={report['batch']}").json()
    assert rows and all(x["status"] in ("红", "绿") for x in rows)


def test_听新块_http(client):
    body = {**CUT, "stance": "新块"}
    client.post("/api/读写/半截", json=body)
    r = client.post("/api/读写/读出", json={"lba": 5})
    assert r.json()["payload"] == "" and r.json()["listen"] == "新块"


def test_回退_http(client):
    client.post("/api/读写/半截", json=CUT)
    r = client.post("/api/读写/回退", json={"lba": 5})
    assert r.status_code == 200
    m = [x for x in client.get("/api/映射").json() if x["lba"] == 5][0]
    assert m["align"] == "对齐" and m["phys_no"] == 5


def test_连续半截翻听法被拒_http(client):
    client.post("/api/读写/半截", json=CUT)
    r = client.post("/api/读写/半截", json={**CUT, "stance": "新块"})
    assert r.status_code == 409


def test_夹具打别的逻辑号被拒_http(client):
    r = client.post("/api/读写/半截", json={**CUT, "lba": 3})
    assert r.status_code == 400


def test_在途空却落空对拍先红_http(client):
    client.post("/api/读写/半截", json=CUT)
    # 直接改库制造错账：对齐行留着、落空块留着
    import sqlite3
    from app.config import db_path
    with sqlite3.connect(db_path()) as c:
        c.execute("UPDATE map_rows SET align='对齐', old_phys=NULL WHERE lba=5")
    report = client.post("/api/夹具/对拍", json={"name": "半截乙逻辑5"}).json()
    reds = [x for x in report["checks"] if x["status"] == "红"]
    assert any("在途空却盘面落空" in x["check_name"] for x in reds)


def test_副卡不动_http(client):
    before = client.get("/api/介质").json()
    client.post("/api/读写/半截", json=CUT)
    after = client.get("/api/介质").json()
    sub_before = [m for m in before if m["name"] == "副卡"][0]
    sub_after = [m for m in after if m["name"] == "副卡"][0]
    assert sub_before == sub_after
