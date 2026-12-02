"""夹具「半截乙逻辑5」全量走查。

覆盖题面断言：
半截后立即读出 / 补齐收口 / 失败回退 / 只动主卡 / 逻2不牵连 / 直写仍对齐 /
水位半截半3 / 连续两刀不翻听法 / 副卡块数不变 / 两串长度不同 /
在途空却落空先红 / 核读补齐前无双成功 / 擦除队不凭空多行 / 迁迹单一落点 /
停服务拉起后账一致 / 读出口径两臂对立。
"""
from __future__ import annotations
import pytest
from fastapi import HTTPException

from app.services.remap import (
    FIXTURE_LBA,
    FIXTURE_NAME,
    STANCE_NEW,
    STANCE_OLD,
    audit_run,
    block_at,
    complete_lba,
    list_fixtures,
    list_inflight,
    map_of,
    read_lba,
    rollback_lba,
    verify_readback,
    write_lba,
)

CUT_B = "半截乙"        # 半截乙：3 字，首字节「半」
FULL_B = "补齐乙完整串"  # 补齐乙：6 字，必须比半截乙长，首字节「补」
WATERMARK = "半截半3"


def _cut(conn, stance=STANCE_OLD, payload=CUT_B):
    return write_lba(
        conn, FIXTURE_LBA, payload, cut=True,
        stance=stance, watermark=WATERMARK, fixture=FIXTURE_NAME,
    )


def _block(conn, phys):
    return block_at(conn, 1, phys)


def _map5(conn):
    return map_of(conn, 1, FIXTURE_LBA)


def _erase_count(conn):
    return conn.execute("SELECT COUNT(*) AS n FROM erase_jobs WHERE media_id=1").fetchone()["n"]


def _trail_kinds(conn, kind, lba=FIXTURE_LBA):
    return conn.execute(
        "SELECT COUNT(*) AS n FROM trail_events WHERE media_id=1 AND kind=? AND lba=?",
        (kind, lba),
    ).fetchone()["n"]


# ---------- 夹具题头：两串必须能区分 ----------

def test_题头_半截乙与补齐乙长度与首字节不同():
    assert len(FULL_B) > len(CUT_B)
    assert CUT_B[0] != FULL_B[0]
    assert CUT_B != FULL_B


# ---------- 1. 半截后立即读出，两种听法相反读数 ----------

def test_听旧块_读出旧块半截字节且映射落空(conn):
    view = _cut(conn, STANCE_OLD)
    assert view["align"] == "错位"
    assert view["listen"] == STANCE_OLD
    assert view["phys_no"] != view["eff_phys"]          # 映射号与听号不同屏给出
    target = _block(conn, view["phys_no"])
    old = _block(conn, view["old_phys"])
    assert target["kind"] == "落空" and target["payload"] == ""
    assert old["payload"] == CUT_B                      # 旧块留半截
    read = read_lba(conn, FIXTURE_LBA)
    assert read["payload"] == CUT_B                     # 读出来自旧块
    assert read["eff_phys"] == old["phys_no"]
    assert read["phys_no"] == target["phys_no"]         # 映射仍指空
    rows = list_inflight(conn)
    assert len(rows) == 1 and rows[0]["lba"] == FIXTURE_LBA
    assert rows[0]["heard_payload"] == CUT_B and rows[0]["mapped_payload"] == ""


def test_听新块_读出空位且旧半截不得当成功(conn):
    view = _cut(conn, STANCE_NEW)
    assert view["listen"] == STANCE_NEW
    target = _block(conn, view["phys_no"])
    old = _block(conn, view["old_phys"])
    assert old["payload"] == CUT_B                      # 旧字节还在盘面上
    read = read_lba(conn, FIXTURE_LBA)
    assert read["eff_phys"] == target["phys_no"]
    assert read["payload"] == ""                        # 听新块只吐空位
    assert read["phys_no"] == target["phys_no"]
    rows = list_inflight(conn)
    assert rows[0]["heard_payload"] == "" and rows[0]["mapped_payload"] == ""


def test_两臂读数对立可同时验证(conn):
    v_old = _cut(conn, STANCE_OLD)
    r_old = read_lba(conn, FIXTURE_LBA)
    assert r_old["payload"] == CUT_B and r_old["phys_no"] == v_old["phys_no"]
    rollback_lba(conn, FIXTURE_LBA)
    v_new = _cut(conn, STANCE_NEW)
    r_new = read_lba(conn, FIXTURE_LBA)
    assert r_new["payload"] == "" and r_new["phys_no"] == v_new["phys_no"]
    # 同一块盘、同一逻5，听法不同读数必须相反
    assert r_old["payload"] != r_new["payload"]
    assert _block(conn, v_new["old_phys"])["payload"] == CUT_B


# ---------- 2. 补齐收口 ----------

def test_补齐后错位消失只剩一种落点(conn):
    _cut(conn, STANCE_OLD)
    view = complete_lba(conn, FIXTURE_LBA, FULL_B)
    assert view["align"] == "对齐"
    assert view["payload"] == FULL_B
    assert view["phys_no"] == view["eff_phys"]
    assert list_inflight(conn) == []
    row = _map5(conn)
    assert row["align"] == "对齐" and row["fixture"] == "" and row["old_phys"] is None
    runs = [r for r in list_fixtures(conn) if r["state"] == "补齐"]
    assert runs and runs[0]["cut_len"] == len(CUT_B)
    assert runs[0]["full_len"] == len(FULL_B)
    assert _trail_kinds(conn, "补齐") == 1              # 只许一种落点事件


def test_补齐串与半截同长被拒(conn):
    _cut(conn, STANCE_OLD)
    with pytest.raises(HTTPException) as ei:
        complete_lba(conn, FIXTURE_LBA, "同长串")   # 恰好 3 字，与半截乙等长
    assert ei.value.status_code == 409
    assert list_inflight(conn)                           # 仍在途，没被假收口


def test_在途直写被挡必须走补齐或回退(conn):
    _cut(conn, STANCE_OLD)
    with pytest.raises(HTTPException) as ei:
        write_lba(conn, FIXTURE_LBA, FULL_B, cut=False)
    assert ei.value.status_code == 409


# ---------- 3. 半截失败回退到半截前 ----------

def test_水位失败回退_字节与映射同回半截前(conn):
    before = _map5(conn)
    before_payload = _block(conn, before["phys_no"])["payload"]
    erase_before = _erase_count(conn)
    _cut(conn, STANCE_OLD)
    assert _map5(conn)["watermark"] == WATERMARK
    view = rollback_lba(conn, FIXTURE_LBA)
    assert view["align"] == "对齐"
    back = _map5(conn)
    assert back["phys_no"] == before["phys_no"]
    assert back["generation"] == before["generation"]
    assert _block(conn, before["phys_no"])["payload"] == before_payload
    assert _erase_count(conn) == erase_before           # 回退不添擦除行
    assert list_inflight(conn) == []
    run = list_fixtures(conn)[0]
    assert run["state"] == "回退"


def test_回退样可复现_再来一次同样回得去(conn):
    for _ in range(2):
        _cut(conn, STANCE_OLD)
        rollback_lba(conn, FIXTURE_LBA)
        m = _map5(conn)
        assert m["align"] == "对齐"
        assert _block(conn, m["phys_no"])["payload"] == "主5"


# ---------- 4. 连续两次半截，第二刀不翻听法 ----------

def test_连续半截第二刀翻听法被拒(conn):
    _cut(conn, STANCE_OLD)
    with pytest.raises(HTTPException) as ei:
        write_lba(conn, FIXTURE_LBA, "再半", cut=True,
                  stance=STANCE_NEW, watermark=WATERMARK, fixture=FIXTURE_NAME)
    assert ei.value.status_code == 409
    m = _map5(conn)
    assert m["stance"] == STANCE_OLD                    # 听法没被改写


def test_连续半截同听法第二刀不翻臂且可收口(conn):
    _cut(conn, STANCE_OLD)
    first_target = _map5(conn)["phys_no"]
    write_lba(conn, FIXTURE_LBA, "再半", cut=True,
              stance=STANCE_OLD, watermark=WATERMARK, fixture=FIXTURE_NAME)
    m = _map5(conn)
    assert m["stance"] == STANCE_OLD
    assert m["phys_no"] != first_target                 # 换了落空块
    assert m["old_phys"] == 5
    assert _block(conn, first_target)["kind"] == "备用"  # 前落空块回收
    read = read_lba(conn, FIXTURE_LBA)
    assert read["payload"] == "再半" and read["eff_phys"] == 5
    complete_lba(conn, FIXTURE_LBA, FULL_B)
    assert list_inflight(conn) == []


# ---------- 5. 只动主卡，副卡与逻2不牵连 ----------

def test_副卡盘面块数前后相同且无在途(conn):
    before = conn.execute(
        "SELECT COUNT(*) AS n FROM blocks WHERE media_id=2"
    ).fetchone()["n"]
    _cut(conn, STANCE_OLD)
    after = conn.execute(
        "SELECT COUNT(*) AS n FROM blocks WHERE media_id=2"
    ).fetchone()["n"]
    assert before == after
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM map_rows WHERE media_id=2 AND align='错位'"
    ).fetchone()["n"] == 0
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM fixture_runs WHERE media_id=2"
    ).fetchone()["n"] == 0


def test_逻辑2已迁行不被半截改写(conn):
    lba2_before = dict(map_of(conn, 1, 2))
    _cut(conn, STANCE_OLD)
    complete_lba(conn, FIXTURE_LBA, FULL_B)
    lba2_after = dict(map_of(conn, 1, 2))
    assert lba2_before == lba2_after


# ---------- 6. 不半截的直写仍对齐 ----------

def test_直写仍对齐(conn):
    view = write_lba(conn, FIXTURE_LBA, FULL_B, cut=False)
    assert view["align"] == "对齐"
    assert view["payload"] == FULL_B
    assert list_inflight(conn) == []


# ---------- 7. 擦除队 / 核读 / 迁迹口径 ----------

def test_半截不凭空多擦除行补齐才入队(conn):
    erase_before = _erase_count(conn)
    _cut(conn, STANCE_OLD)
    assert _erase_count(conn) == erase_before
    complete_lba(conn, FIXTURE_LBA, FULL_B)
    assert _erase_count(conn) == erase_before + 1       # 补齐时旧块才入队


def test_核读补齐前绝不报双成功(conn):
    _cut(conn, STANCE_OLD)
    verdict = verify_readback(conn, FIXTURE_LBA)
    assert verdict["verify"] == "失败"
    _cut_new = _cut  # 听新块同样不许成功
    rollback_lba(conn, FIXTURE_LBA)
    write_lba(conn, FIXTURE_LBA, CUT_B, cut=True,
              stance=STANCE_NEW, watermark=WATERMARK, fixture=FIXTURE_NAME)
    verdict_new = verify_readback(conn, FIXTURE_LBA)
    assert verdict_new["verify"] == "失败"
    complete_lba(conn, FIXTURE_LBA, FULL_B)
    assert verify_readback(conn, FIXTURE_LBA)["verify"] == "通过"


def test_半截乙首字节与补齐乙在读出里可区分(conn):
    _cut(conn, STANCE_OLD)
    first_byte = read_lba(conn, FIXTURE_LBA)["payload"][0]
    assert first_byte == CUT_B[0] == "半"
    complete_lba(conn, FIXTURE_LBA, FULL_B)
    full_first = read_lba(conn, FIXTURE_LBA)["payload"][0]
    assert full_first == FULL_B[0] == "补"
    assert first_byte != full_first


# ---------- 8. 对拍：红项先红、全绿收口 ----------

def test_对拍_在途空却盘面落空先红(conn):
    _cut(conn, STANCE_OLD)
    # 手工抹掉在途行，制造「在途空却盘面已落空」错账
    conn.execute("UPDATE map_rows SET align='对齐', old_phys=NULL WHERE lba=?", (FIXTURE_LBA,))
    report = audit_run(conn)
    reds = [c for c in report["checks"] if c["status"] == "红"]
    assert any("在途空却盘面落空" in c["check_name"] for c in reds)


def test_对拍_半截在途全绿补齐收口全绿(conn):
    _cut(conn, STANCE_OLD)
    report = audit_run(conn)
    assert report["red"] == 0, report["checks"]
    complete_lba(conn, FIXTURE_LBA, FULL_B)
    report2 = audit_run(conn)
    assert report2["red"] == 0, report2["checks"]


def test_对拍_听法裂缝能被抓(conn):
    # 听旧块却把新块当有数：手工污染新块字节，对拍必须红
    _cut(conn, STANCE_OLD)
    m = _map5(conn)
    conn.execute("UPDATE blocks SET payload='假对齐' WHERE phys_no=?", (m["phys_no"],))
    report = audit_run(conn)
    assert report["red"] >= 1


# ---------- 9. 夹具入口纪律 ----------

def test_夹具只能打逻辑5且不能拿标坏冒充(conn):
    with pytest.raises(HTTPException) as ei:
        write_lba(conn, 3, CUT_B, cut=True, stance=STANCE_OLD,
                  watermark=WATERMARK, fixture=FIXTURE_NAME)
    assert ei.value.status_code == 400
    # 不带夹具名的散打半截仍然允许
    view = write_lba(conn, 3, CUT_B, cut=True, stance=STANCE_OLD, watermark="")
    assert view["align"] == "错位"


def test_非法听法被拒(conn):
    with pytest.raises(HTTPException) as ei:
        write_lba(conn, FIXTURE_LBA, CUT_B, cut=True, stance="两侧都听")
    assert ei.value.status_code == 400


# ---------- 10. 停服务再拉起：在途列表与映射一致 ----------

def test_停服务拉起后错位行仍只对应一种听法(conn, monkeypatch, tmp_path):
    db_file = conn.execute("PRAGMA database_list").fetchone()[2]
    _cut(conn, STANCE_OLD)
    conn.commit()
    # 模拟重启：丢掉全部连接内状态，重新种子（库非空不会重置）
    from app.db import connect
    from app.services.remap import list_inflight as inflight_after

    fresh = connect()
    try:
        fresh.execute("PRAGMA foreign_keys = ON")
        rows = inflight_after(fresh)
        assert len(rows) == 1 and rows[0]["lba"] == FIXTURE_LBA
        assert rows[0]["stance"] == STANCE_OLD
        read = read_lba(fresh, FIXTURE_LBA)
        assert read["payload"] == CUT_B and read["listen"] == STANCE_OLD
        report = audit_run(fresh)
        assert report["red"] == 0
    finally:
        fresh.close()
