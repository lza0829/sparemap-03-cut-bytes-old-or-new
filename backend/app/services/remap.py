from __future__ import annotations
import json
from fastapi import HTTPException
from app.services.common import now_iso, row_dict

FIXTURE_NAME = "半截乙逻辑5"
FIXTURE_LBA = 5
STANCE_OLD = "旧块"
STANCE_NEW = "新块"
ALIGN_DRIFT = "错位"
ALIGN_OK = "对齐"


def rules_one(conn):
    row = conn.execute("SELECT * FROM block_rules ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(500, "块规未初始化")
    return row


def media_one(conn):
    row = conn.execute("SELECT * FROM media WHERE active='是' ORDER BY id LIMIT 1").fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM media ORDER BY id LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(404, "还没有介质")
    return row


def list_media(conn) -> list[dict]:
    return [row_dict(r) for r in conn.execute("SELECT * FROM media ORDER BY id").fetchall()]


def set_active(conn, media_id: int) -> dict:
    row = conn.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "介质不在")
    conn.execute("UPDATE media SET active='否'")
    conn.execute("UPDATE media SET active='是' WHERE id=?", (media_id,))
    return row_dict(conn.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone())


def retire_media(conn, media_id: int) -> dict:
    row = conn.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "介质不在")
    inflight = conn.execute(
        "SELECT COUNT(*) AS n FROM map_rows WHERE media_id=? AND align='错位'",
        (media_id,),
    ).fetchone()["n"]
    residual = conn.execute(
        "SELECT COUNT(*) AS n FROM blocks WHERE media_id=? AND kind='残留'",
        (media_id,),
    ).fetchone()["n"]
    if inflight or residual:
        raise HTTPException(409, "还有错位或残留，不能撤卡")
    if row["active"] == "是":
        other = conn.execute(
            "SELECT id FROM media WHERE id<>? ORDER BY id LIMIT 1",
            (media_id,),
        ).fetchone()
        if other is None:
            raise HTTPException(409, "最后一张卡不能撤")
        conn.execute("UPDATE media SET active='否' WHERE id=?", (media_id,))
        conn.execute("UPDATE media SET active='是' WHERE id=?", (other["id"],))
    conn.execute("DELETE FROM audit_rows WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM fixture_runs WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM verify_proj WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM erase_jobs WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM trail_events WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM io_log WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM map_rows WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM blocks WHERE media_id=?", (media_id,))
    conn.execute("DELETE FROM media WHERE id=?", (media_id,))
    return {"id": media_id, "result": "已撤"}


def map_of(conn, media_id: int, lba: int):
    return conn.execute(
        "SELECT * FROM map_rows WHERE media_id=? AND lba=?",
        (media_id, lba),
    ).fetchone()


def block_at(conn, media_id: int, phys_no: int):
    return conn.execute(
        "SELECT * FROM blocks WHERE media_id=? AND phys_no=?",
        (media_id, phys_no),
    ).fetchone()


def pick_spare(conn, media_id: int):
    rules = rules_one(conn)
    order = "ASC" if rules["pick"] == "最小空闲号" else "DESC"
    return conn.execute(
        f"SELECT * FROM blocks WHERE media_id=? AND kind='备用' ORDER BY phys_no {order} LIMIT 1",
        (media_id,),
    ).fetchone()


def _log(conn, media_id: int, op: str, lba: int, phys_no, payload: str, result: str) -> None:
    conn.execute(
        "INSERT INTO io_log(media_id, op, lba, phys_no, payload, result, at) VALUES (?,?,?,?,?,?,?)",
        (media_id, op, lba, phys_no, payload, result, now_iso()),
    )


def _trail(conn, media_id: int, kind: str, lba, from_phys, to_phys, detail: str) -> None:
    conn.execute(
        "INSERT INTO trail_events(media_id, kind, lba, from_phys, to_phys, detail, at) VALUES (?,?,?,?,?,?,?)",
        (media_id, kind, lba, from_phys, to_phys, detail, now_iso()),
    )


def _proj(conn, media_id: int, kind: str, ref_id, projection: str) -> None:
    conn.execute(
        "INSERT INTO verify_proj(media_id, kind, ref_id, projection, at) VALUES (?,?,?,?,?)",
        (media_id, kind, ref_id, projection, now_iso()),
    )


def _queue_erase(conn, media_id: int, phys_no: int) -> None:
    rules = rules_one(conn)
    if rules["scrub"] == "立刻擦":
        conn.execute(
            "UPDATE blocks SET kind='备用', payload='', soft_hits=0, wear=wear+1 WHERE media_id=? AND phys_no=?",
            (media_id, phys_no),
        )
        conn.execute(
            "INSERT INTO erase_jobs(media_id, phys_no, state, at) VALUES (?,?,?,?)",
            (media_id, phys_no, "已擦", now_iso()),
        )
        _trail(conn, media_id, "擦除", None, phys_no, phys_no, "立刻擦")
    else:
        conn.execute(
            "INSERT INTO erase_jobs(media_id, phys_no, state, at) VALUES (?,?,?,?)",
            (media_id, phys_no, "待擦", now_iso()),
        )
        _trail(conn, media_id, "擦除", None, phys_no, None, "入队")


def _heard_phys(mapped) -> int:
    """在途行只返回唯一听法对应的物理号：一次只听一种。"""
    if mapped["align"] == ALIGN_DRIFT:
        return mapped["old_phys"] if mapped["stance"] == STANCE_OLD else mapped["phys_no"]
    return mapped["phys_no"]


def read_view(conn, lba: int) -> dict:
    media = media_one(conn)
    mapped = map_of(conn, media["id"], lba)
    if mapped is None:
        raise HTTPException(404, "逻辑号不在盘上")
    mapped_phys = mapped["phys_no"]
    if mapped["align"] == ALIGN_DRIFT:
        # 映射物理号（落空块）与实际听的物理号同时给全，读数只来自所听一侧
        eff_phys = _heard_phys(mapped)
        block = block_at(conn, media["id"], eff_phys)
        mapped_block = block_at(conn, media["id"], mapped_phys)
        return {
            "media_id": media["id"],
            "lba": lba,
            "phys_no": mapped_phys,
            "eff_phys": eff_phys,
            "listen": mapped["stance"],
            "generation": mapped["generation"],
            "align": mapped["align"],
            "kind": block["kind"] if block else "",
            "payload": block["payload"] if block else "",
            "mapped_kind": mapped_block["kind"] if mapped_block else "",
            "old_phys": mapped["old_phys"],
            "old_payload": mapped["old_payload"],
            "watermark": mapped["watermark"],
            "fixture": mapped["fixture"],
            "wear": block["wear"] if block else 0,
            "soft_hits": block["soft_hits"] if block else 0,
        }
    block = block_at(conn, media["id"], mapped_phys)
    return {
        "media_id": media["id"],
        "lba": lba,
        "phys_no": mapped_phys,
        "eff_phys": mapped_phys,
        "listen": "映射",
        "generation": mapped["generation"],
        "align": mapped["align"],
        "kind": block["kind"],
        "payload": block["payload"],
        "mapped_kind": block["kind"],
        "old_phys": None,
        "old_payload": "",
        "watermark": mapped["watermark"],
        "fixture": mapped["fixture"],
        "wear": block["wear"],
        "soft_hits": block["soft_hits"],
    }


def read_lba(conn, lba: int, soft: bool = False) -> dict:
    media = media_one(conn)
    mapped = map_of(conn, media["id"], lba)
    if mapped is None:
        raise HTTPException(404, "逻辑号不在盘上")
    if mapped["align"] == ALIGN_DRIFT:
        # 在途只读唯一听臂：旧块听半截字节，新块听空位，不允许各取一半
        view = read_view(conn, lba)
        _log(
            conn, media["id"], "读", lba, view["eff_phys"], view["payload"],
            f"在途读出·听{mapped['stance']}",
        )
        return view
    block = block_at(conn, media["id"], mapped["phys_no"])
    if soft and block is not None and block["kind"] != "已坏":
        soft_hits = block["soft_hits"] + 1
        conn.execute("UPDATE blocks SET soft_hits=? WHERE id=?", (soft_hits, block["id"]))
        limit = rules_one(conn)["soft_limit"]
        if soft_hits >= limit:
            conn.execute("UPDATE blocks SET kind='已坏' WHERE id=?", (block["id"],))
            _trail(conn, media["id"], "软错转硬", lba, block["phys_no"], None, f"累计{soft_hits}")
            _log(conn, media["id"], "读", lba, block["phys_no"], block["payload"], "软错转硬")
            return read_view(conn, lba)
        _log(conn, media["id"], "读", lba, block["phys_no"], block["payload"], f"软错{soft_hits}")
        return {**read_view(conn, lba), "soft_hits": soft_hits, "result": "软错"}
    _log(conn, media["id"], "读", lba, mapped["phys_no"], block["payload"] if block else "", "读出")
    return read_view(conn, lba)


def _open_fixture_run(conn, media_id: int, lba: int, stance: str, watermark: str,
                      name: str, cut_payload: str, snapshot: dict, target_phys: int) -> None:
    run = conn.execute(
        "SELECT * FROM fixture_runs WHERE name=? AND media_id=? AND state='在途' ORDER BY id DESC LIMIT 1",
        (name, media_id),
    ).fetchone()
    if run is not None:
        targets = json.loads(run["target_phys"])
        if target_phys not in targets:
            targets.append(target_phys)
        conn.execute(
            "UPDATE fixture_runs SET target_phys=? WHERE id=?",
            (json.dumps(targets, ensure_ascii=False), run["id"]),
        )
        return
    conn.execute(
        """
        INSERT INTO fixture_runs(name, media_id, lba, stance, watermark, cut_payload, full_payload,
                                 cut_len, full_len, state, snapshot, target_phys, at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            name, media_id, lba, stance, watermark, cut_payload, "",
            len(cut_payload), 0, "在途",
            json.dumps(snapshot, ensure_ascii=False),
            json.dumps([target_phys], ensure_ascii=False),
            now_iso(),
        ),
    )


def write_lba(conn, lba: int, payload: str, cut: bool,
              stance: str = STANCE_OLD, watermark: str = "", fixture: str = "") -> dict:
    media = media_one(conn)
    if stance not in (STANCE_OLD, STANCE_NEW):
        raise HTTPException(400, "听法只能是旧块或新块")
    if fixture and (fixture != FIXTURE_NAME or lba != FIXTURE_LBA):
        raise HTTPException(400, f"夹具{fixture}只能打逻辑号{FIXTURE_LBA}，不许拿标坏页或别的入口冒充")
    if media["frozen"] == "是" and not cut:
        mapped = map_of(conn, media["id"], lba)
        block = block_at(conn, media["id"], mapped["phys_no"]) if mapped else None
        if block and block["kind"] == "已坏":
            raise HTTPException(409, "映射已冻结，拒迁")
    mapped = map_of(conn, media["id"], lba)
    if mapped is None:
        raise HTTPException(404, "逻辑号不在盘上")
    block = block_at(conn, media["id"], mapped["phys_no"])
    if block is None:
        raise HTTPException(404, "映射指向的物理块不在")
    if not cut and mapped["align"] == ALIGN_DRIFT:
        raise HTTPException(409, "逻辑号在途错位：先补齐或回退，不能直写盖账")
    rules = rules_one(conn)
    wear_force = block["wear"] >= rules["wear_limit"] and block["kind"] == "在用"
    need_move = cut or block["kind"] == "已坏" or wear_force
    if need_move:
        spare = pick_spare(conn, media["id"])
        if spare is None:
            if rules["exhausted"] == "挤掉最大逻辑号" and not cut:
                victim = conn.execute(
                    "SELECT * FROM map_rows WHERE media_id=? ORDER BY lba DESC LIMIT 1",
                    (media["id"],),
                ).fetchone()
                if victim and victim["lba"] != lba:
                    vblock = block_at(conn, media["id"], victim["phys_no"])
                    conn.execute(
                        "UPDATE blocks SET kind='备用', payload='', soft_hits=0 WHERE id=?",
                        (vblock["id"],),
                    )
                    conn.execute("DELETE FROM map_rows WHERE id=?", (victim["id"],))
                    _trail(conn, media["id"], "挤号", victim["lba"], victim["phys_no"], None, "耗尽挤号")
                    spare = pick_spare(conn, media["id"])
            if spare is None:
                _log(conn, media["id"], "写", lba, block["phys_no"], payload, "备块已尽")
                raise HTTPException(409, "备块已尽，映射未改")
        old_phys = block["phys_no"]
        if cut:
            erase_before = conn.execute(
                "SELECT COUNT(*) AS n FROM erase_jobs WHERE media_id=?", (media["id"],)
            ).fetchone()["n"]
            if mapped["align"] == ALIGN_DRIFT:
                # 连续第二次半截：听法不许翻到另一侧
                if stance != mapped["stance"]:
                    raise HTTPException(
                        409,
                        f"同一逻辑号连续半截，听法必须仍是{mapped['stance']}，翻到{stance}被拒",
                    )
                prev_target = block_at(conn, media["id"], mapped["phys_no"])
                conn.execute(
                    "UPDATE blocks SET kind='备用', payload='', soft_hits=0 WHERE id=?",
                    (prev_target["id"],),
                )
                old_phys = mapped["old_phys"]
                snapshot = {}
                cut_no = conn.execute(
                    "SELECT COUNT(*) AS n FROM trail_events WHERE media_id=? AND kind='半截' AND lba=?",
                    (media["id"], lba),
                ).fetchone()["n"] + 1
            else:
                snapshot = {
                    "map_phys": mapped["phys_no"],
                    "generation": mapped["generation"],
                    "old_kind": block["kind"],
                    "old_payload": block["payload"],
                    "erase_count": erase_before,
                }
                cut_no = 1
            old_block = block_at(conn, media["id"], old_phys)
            # 半截字节只落在旧块上，新备块置空；旧块字节保留到补齐/回退
            conn.execute(
                "UPDATE blocks SET payload=? WHERE id=?", (payload, old_block["id"])
            )
            if old_block["kind"] == "在用":
                conn.execute("UPDATE blocks SET kind='残留' WHERE id=?", (old_block["id"],))
            conn.execute(
                "UPDATE blocks SET kind='落空', payload='' WHERE id=?", (spare["id"],)
            )
            if mapped["align"] == ALIGN_DRIFT:
                conn.execute(
                    """
                    UPDATE map_rows SET phys_no=?, generation=generation+1
                    WHERE id=?
                    """,
                    (spare["phys_no"], mapped["id"]),
                )
            else:
                conn.execute(
                    """
                    UPDATE map_rows
                    SET phys_no=?, generation=generation+1, align='错位',
                        stance=?, old_phys=?, old_generation=?, old_payload=?,
                        watermark=?, fixture=?
                    WHERE id=?
                    """,
                    (
                        spare["phys_no"], stance, old_phys, mapped["generation"],
                        snapshot["old_payload"], watermark, fixture, mapped["id"],
                    ),
                )
            _log(conn, media["id"], "写", lba, spare["phys_no"], payload,
                 f"半截·第{cut_no}刀·听{stance}")
            _trail(
                conn, media["id"], "半截", lba, old_phys, spare["phys_no"],
                f"第{cut_no}刀·听{stance}·水位{watermark or '无'}·{fixture or '散打'}·映射指空旧块留半截",
            )
            _proj(
                conn, media["id"], "半截", lba,
                f"听{stance}·物{old_phys}留半截·物{spare['phys_no']}落空·水位{watermark or '无'}",
            )
            if fixture:
                _open_fixture_run(
                    conn, media["id"], lba, stance, watermark, fixture,
                    payload, snapshot, spare["phys_no"],
                )
            # 半截不凭空开擦除队：旧块去留等补齐/回退决定
        else:
            conn.execute(
                "UPDATE blocks SET kind='在用', payload=?, wear=wear+1, soft_hits=0 WHERE id=?",
                (payload, spare["id"]),
            )
            if block["kind"] == "在用":
                conn.execute("UPDATE blocks SET kind='残留' WHERE id=?", (block["id"],))
                _queue_erase(conn, media["id"], old_phys)
            elif block["kind"] == "已坏":
                pass
            conn.execute(
                "UPDATE map_rows SET phys_no=?, generation=generation+1, align='对齐' WHERE id=?",
                (spare["phys_no"], mapped["id"]),
            )
            why = "磨损先迁" if wear_force and block["kind"] != "已坏" else "迁写"
            _log(conn, media["id"], "写", lba, spare["phys_no"], payload, why)
            _trail(conn, media["id"], why, lba, old_phys, spare["phys_no"], payload)
            _proj(conn, media["id"], "映射", lba, f"逻{lba}→物{spare['phys_no']}")
    else:
        conn.execute(
            "UPDATE blocks SET kind='在用', payload=?, wear=wear+1 WHERE id=?",
            (payload, block["id"]),
        )
        conn.execute("UPDATE map_rows SET align='对齐' WHERE id=?", (mapped["id"],))
        _log(conn, media["id"], "写", lba, block["phys_no"], payload, "直写")
    return read_view(conn, lba)


def complete_lba(conn, lba: int, payload: str) -> dict:
    """补齐乙：完整写一次，在途收口，落点只剩新块一种。"""
    media = media_one(conn)
    mapped = map_of(conn, media["id"], lba)
    if mapped is None:
        raise HTTPException(404, "逻辑号不在盘上")
    if mapped["align"] != ALIGN_DRIFT:
        raise HTTPException(409, "逻辑号不在在途，没有可补齐的半截")
    if not payload:
        raise HTTPException(400, "补齐串不能为空")
    run = None
    if mapped["fixture"]:
        run = conn.execute(
            "SELECT * FROM fixture_runs WHERE name=? AND media_id=? AND state='在途' ORDER BY id DESC LIMIT 1",
            (mapped["fixture"], media["id"]),
        ).fetchone()
        if run is not None and len(payload) == run["cut_len"]:
            raise HTTPException(409, f"补齐乙长度{len(payload)}与半截乙{run['cut_len']}相同，禁止同长占位")
    target = block_at(conn, media["id"], mapped["phys_no"])
    old = block_at(conn, media["id"], mapped["old_phys"])
    conn.execute(
        "UPDATE blocks SET kind='在用', payload=?, wear=wear+1, soft_hits=0 WHERE id=?",
        (payload, target["id"]),
    )
    # 第二次半截留下的落空备块回收
    if run is not None:
        for phys in json.loads(run["target_phys"]):
            if phys != target["phys_no"]:
                other = block_at(conn, media["id"], phys)
                if other is not None and other["kind"] == "落空":
                    conn.execute(
                        "UPDATE blocks SET kind='备用', payload='', soft_hits=0 WHERE id=?",
                        (other["id"],),
                    )
    if old is not None and old["kind"] in ("在用", "残留"):
        conn.execute("UPDATE blocks SET kind='残留' WHERE id=?", (old["id"],))
        _queue_erase(conn, media["id"], old["phys_no"])
    conn.execute(
        """
        UPDATE map_rows
        SET align='对齐', old_phys=NULL, old_generation=NULL, old_payload='', watermark='', fixture=''
        WHERE id=?
        """,
        (mapped["id"],),
    )
    _log(conn, media["id"], "写", lba, target["phys_no"], payload, "补齐收口")
    _trail(conn, media["id"], "补齐", lba, mapped["old_phys"], target["phys_no"],
           f"补齐乙收口·唯一落点物{target['phys_no']}")
    _proj(conn, media["id"], "映射", lba, f"逻{lba}→物{target['phys_no']}·补齐对齐")
    if run is not None:
        conn.execute(
            "UPDATE fixture_runs SET state='补齐', full_payload=?, full_len=? WHERE id=?",
            (payload, len(payload), run["id"]),
        )
    return read_view(conn, lba)


def rollback_lba(conn, lba: int) -> dict:
    """回退到半截前：旧块字节与映射同回，擦除队不添行。"""
    media = media_one(conn)
    mapped = map_of(conn, media["id"], lba)
    if mapped is None:
        raise HTTPException(404, "逻辑号不在盘上")
    if mapped["align"] != ALIGN_DRIFT:
        raise HTTPException(409, "逻辑号不在在途，没有可回退的半截")
    target = block_at(conn, media["id"], mapped["phys_no"])
    old = block_at(conn, media["id"], mapped["old_phys"])
    conn.execute(
        "UPDATE blocks SET kind='备用', payload='', soft_hits=0 WHERE id=?",
        (target["id"],),
    )
    run = None
    if mapped["fixture"]:
        run = conn.execute(
            "SELECT * FROM fixture_runs WHERE name=? AND media_id=? AND state='在途' ORDER BY id DESC LIMIT 1",
            (mapped["fixture"], media["id"]),
        ).fetchone()
        if run is not None:
            for phys in json.loads(run["target_phys"]):
                if phys != target["phys_no"]:
                    other = block_at(conn, media["id"], phys)
                    if other is not None and other["kind"] == "落空":
                        conn.execute(
                            "UPDATE blocks SET kind='备用', payload='', soft_hits=0 WHERE id=?",
                            (other["id"],),
                        )
    restore_kind = "已坏" if old is not None and old["kind"] == "已坏" else "在用"
    conn.execute(
        "UPDATE blocks SET kind=?, payload=? WHERE id=?",
        (restore_kind, mapped["old_payload"], old["id"]),
    )
    conn.execute(
        """
        UPDATE map_rows
        SET phys_no=?, generation=?, align='对齐', stance='旧块',
            old_phys=NULL, old_generation=NULL, old_payload='', watermark='', fixture=''
        WHERE id=?
        """,
        (mapped["old_phys"], mapped["old_generation"], mapped["id"]),
    )
    _log(conn, media["id"], "写", lba, mapped["old_phys"], mapped["old_payload"], "半截回退")
    _trail(conn, media["id"], "回退", lba, target["phys_no"], mapped["old_phys"],
           "字节与映射同回半截前·擦除队不添行")
    _proj(conn, media["id"], "读回", lba,
          f"回退到物{mapped['old_phys']}·字节{mapped['old_payload'] or '空'}")
    if run is not None:
        conn.execute("UPDATE fixture_runs SET state='回退' WHERE id=?", (run["id"],))
    return read_view(conn, lba)


def verify_readback(conn, lba: int) -> dict:
    view = read_lba(conn, lba, soft=False)
    media = media_one(conn)
    if view["align"] == ALIGN_DRIFT:
        # 补齐前核读绝不许报双成功：在途就是失败，并写明所听一侧
        _proj(conn, media["id"], "读回", lba,
              f"失败·在途听{view['listen']}·物{view['eff_phys']}·{view['payload'] or '空'}")
        return {**view, "verify": "失败"}
    ok = view["align"] == ALIGN_OK and view["payload"] != ""
    _proj(conn, media["id"], "读回", lba, "通过" if ok else "失败")
    return {**view, "verify": "通过" if ok else "失败"}


def mark_bad(conn, phys_no: int) -> dict:
    media = media_one(conn)
    block = block_at(conn, media["id"], phys_no)
    if block is None:
        raise HTTPException(404, "物理块不在")
    if block["kind"] == "已坏":
        raise HTTPException(409, "这块已经是坏块")
    conn.execute("UPDATE blocks SET kind='已坏' WHERE id=?", (block["id"],))
    _trail(conn, media["id"], "标坏", None, phys_no, None, f"软错{block['soft_hits']}")
    return row_dict(block_at(conn, media["id"], phys_no))


def clear_soft(conn, phys_no: int) -> dict:
    media = media_one(conn)
    block = block_at(conn, media["id"], phys_no)
    if block is None:
        raise HTTPException(404, "物理块不在")
    conn.execute("UPDATE blocks SET soft_hits=0 WHERE id=?", (block["id"],))
    _trail(conn, media["id"], "软错清零", None, phys_no, None, "")
    return row_dict(block_at(conn, media["id"], phys_no))


def set_frozen(conn, frozen: bool) -> dict:
    media = media_one(conn)
    conn.execute(
        "UPDATE media SET frozen=? WHERE id=?",
        ("是" if frozen else "否", media["id"]),
    )
    return row_dict(conn.execute("SELECT * FROM media WHERE id=?", (media["id"],)).fetchone())


def face(conn) -> list[dict]:
    media = media_one(conn)
    blocks = conn.execute(
        "SELECT * FROM blocks WHERE media_id=? ORDER BY phys_no",
        (media["id"],),
    ).fetchall()
    maps = conn.execute(
        "SELECT lba, phys_no, align, generation, stance, old_phys, old_payload, watermark, fixture FROM map_rows WHERE media_id=?",
        (media["id"],),
    ).fetchall()
    by_phys = {m["phys_no"]: m for m in maps}
    out = []
    for block in blocks:
        pointed = by_phys.get(block["phys_no"])
        out.append({
            "phys_no": block["phys_no"],
            "kind": block["kind"],
            "payload": block["payload"],
            "wear": block["wear"],
            "soft_hits": block["soft_hits"],
            "lba": pointed["lba"] if pointed else None,
            "align": pointed["align"] if pointed else "",
            "generation": pointed["generation"] if pointed else None,
            "stance": pointed["stance"] if pointed else "",
            "old_phys": pointed["old_phys"] if pointed else None,
            "watermark": pointed["watermark"] if pointed else "",
            "fixture": pointed["fixture"] if pointed else "",
        })
    return out


def list_bad(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM blocks WHERE media_id=? AND kind='已坏' ORDER BY phys_no",
        (media["id"],),
    ).fetchall()
    return [row_dict(r) for r in rows]


def list_spare(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM blocks WHERE media_id=? AND kind IN ('备用','落空') ORDER BY phys_no",
        (media["id"],),
    ).fetchall()
    return [row_dict(r) for r in rows]


def list_map(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM map_rows WHERE media_id=? ORDER BY lba",
        (media["id"],),
    ).fetchall()
    return [row_dict(r) for r in rows]


def list_inflight(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM map_rows WHERE media_id=? AND align='错位' ORDER BY lba",
        (media["id"],),
    ).fetchall()
    out = []
    for row in rows:
        d = row_dict(row)
        heard = block_at(conn, media["id"], _heard_phys(row))
        empty = block_at(conn, media["id"], row["phys_no"])
        d["eff_phys"] = _heard_phys(row)
        d["heard_payload"] = heard["payload"] if heard else ""
        d["mapped_payload"] = empty["payload"] if empty else ""
        out.append(d)
    return out


def list_wear(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT phys_no, kind, wear, soft_hits, payload FROM blocks WHERE media_id=? ORDER BY wear DESC, phys_no",
        (media["id"],),
    ).fetchall()
    limit = rules_one(conn)["wear_limit"]
    return [{**row_dict(r), "wear_limit": limit} for r in rows]


def list_erase(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM erase_jobs WHERE media_id=? ORDER BY id DESC LIMIT 80",
        (media["id"],),
    ).fetchall()
    return [row_dict(r) for r in rows]


def run_erase(conn, job_id: int) -> dict:
    media = media_one(conn)
    job = conn.execute(
        "SELECT * FROM erase_jobs WHERE id=? AND media_id=?",
        (job_id, media["id"]),
    ).fetchone()
    if job is None:
        raise HTTPException(404, "擦除行不在")
    if job["state"] != "待擦":
        raise HTTPException(409, "不是待擦")
    conn.execute(
        "UPDATE blocks SET kind='备用', payload='', soft_hits=0, wear=wear+1 WHERE media_id=? AND phys_no=?",
        (media["id"], job["phys_no"]),
    )
    conn.execute("UPDATE erase_jobs SET state='已擦', at=? WHERE id=?", (now_iso(), job_id))
    _trail(conn, media["id"], "擦除", None, job["phys_no"], job["phys_no"], "出队擦完")
    return row_dict(conn.execute("SELECT * FROM erase_jobs WHERE id=?", (job_id,)).fetchone())


def list_trail(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM trail_events WHERE media_id=? ORDER BY id DESC LIMIT 80",
        (media["id"],),
    ).fetchall()
    return [row_dict(r) for r in rows]


def list_verify(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM verify_proj WHERE media_id=? ORDER BY id DESC LIMIT 80",
        (media["id"],),
    ).fetchall()
    return [row_dict(r) for r in rows]


def refresh_verify(conn) -> list[dict]:
    media = media_one(conn)
    maps = list_map(conn)
    for row in maps:
        block = block_at(conn, media["id"], row["phys_no"])
        payload = block["payload"] if block else ""
        if row["align"] == ALIGN_DRIFT:
            note = f"物{row['phys_no']}·错位·听{row['stance']}·映射侧{payload or '空'}"
        else:
            note = f"物{row['phys_no']}·{row['align']}·{payload or '空'}"
        _proj(conn, media["id"], "册面", row["lba"], note)
    return list_verify(conn)


def list_fixtures(conn) -> list[dict]:
    media = media_one(conn)
    rows = conn.execute(
        "SELECT * FROM fixture_runs WHERE media_id=? ORDER BY id DESC LIMIT 80",
        (media["id"],),
    ).fetchall()
    out = []
    for row in rows:
        d = row_dict(row)
        d["target_phys"] = json.loads(d["target_phys"])
        d["snapshot"] = json.loads(d["snapshot"]) if d["snapshot"] else {}
        out.append(d)
    return out


def _audit_add(conn, batch: str, media_id: int, scope: str, name: str, ok: bool, detail: str) -> None:
    conn.execute(
        "INSERT INTO audit_rows(batch, media_id, scope, check_name, status, detail, at) VALUES (?,?,?,?,?,?,?)",
        (batch, media_id, scope, name, "绿" if ok else "红", detail, now_iso()),
    )


def audit_run(conn, name: str = FIXTURE_NAME) -> dict:
    """对拍：在途、映射、盘面、擦除队、核读同屏算账，红项先红。"""
    media = media_one(conn)
    batch = now_iso()
    checks: list[dict] = []

    def add(scope: str, check_name: str, ok: bool, detail: str) -> None:
        _audit_add(conn, batch, media["id"], scope, check_name, ok, detail)
        checks.append({"scope": scope, "check_name": check_name,
                       "status": "绿" if ok else "红", "detail": detail})

    inflight = conn.execute(
        "SELECT * FROM map_rows WHERE media_id=? AND align='错位'", (media["id"],)
    ).fetchall()
    drift_lbas = {r["lba"]: r for r in inflight}
    empty_blocks = conn.execute(
        "SELECT * FROM blocks WHERE media_id=? AND kind='落空'", (media["id"],)
    ).fetchall()
    referenced = {r["phys_no"] for r in inflight}

    # 1. 在途页空却盘面已落空：先红
    orphan = [b["phys_no"] for b in empty_blocks if b["phys_no"] not in referenced]
    add("在途·盘面", "在途空却盘面落空", not orphan and not (not inflight and empty_blocks),
        f"落空块{[b['phys_no'] for b in empty_blocks]}·在途行{list(drift_lbas)}·孤儿{orphan}")

    # 2. 每条在途行：错位标记与映射落空同屏
    for lba, row in drift_lbas.items():
        target = block_at(conn, media["id"], row["phys_no"])
        ok_target = target is not None and target["kind"] == "落空" and target["payload"] == ""
        add("映射·盘面", f"逻{lba}映射指落空块", bool(ok_target),
            f"物{row['phys_no']}·{target['kind'] if target else '缺块'}·{target['payload'] if target else ''}")
        old = block_at(conn, media["id"], row["old_phys"])
        add("在途·盘面", f"逻{lba}旧块留字节可核", old is not None and old["payload"] != "",
            f"旧物{row['old_phys']}·{old['kind'] if old else '缺块'}·{old['payload'] if old else ''}")

        # 3. 读出口径对立：两数同时只支持所听一侧
        heard = block_at(conn, media["id"], _heard_phys(row))
        heard_payload = heard["payload"] if heard else ""
        if row["stance"] == STANCE_OLD:
            ok_arm = (heard_payload == old["payload"] and heard_payload != ""
                      and target["payload"] == "")
            detail = f"听旧块物{row['old_phys']}={heard_payload or '空'}·新块物{row['phys_no']}=空"
        else:
            ok_arm = (_heard_phys(row) == row["phys_no"] and target["payload"] == ""
                      and old["payload"] != "")
            detail = f"听新块物{row['phys_no']}=空·旧块物{row['old_phys']}={old['payload']}不得当成功"
        add("读写·核读", f"逻{lba}单臂读出口径", ok_arm, detail)

        # 4. 核读补齐前不得报双成功
        last_proj = conn.execute(
            "SELECT * FROM verify_proj WHERE media_id=? AND kind='读回' AND ref_id=? ORDER BY id DESC LIMIT 1",
            (media["id"], lba),
        ).fetchone()
        ok_verify = last_proj is None or "通过" not in last_proj["projection"]
        add("核读", f"逻{lba}补齐前无双成功", ok_verify,
            last_proj["projection"] if last_proj else "尚无读回投影")

    # 5. 夹具台账对拍
    run = conn.execute(
        "SELECT * FROM fixture_runs WHERE name=? AND media_id=? ORDER BY id DESC LIMIT 1",
        (name, media["id"]),
    ).fetchone()
    if run is not None:
        d = row_dict(run)
        if d["state"] == "在途":
            row = drift_lbas.get(d["lba"])
            add("夹具·在途", "在途行逻辑号必须是5且不空行",
                row is not None and row["lba"] == FIXTURE_LBA,
                f"夹具逻{d['lba']}·映射在途{list(drift_lbas)}")
            add("夹具·听法", "听法与台账一致不翻臂",
                row is not None and row["stance"] == d["stance"],
                f"台账听{d['stance']}·映射听{row['stance'] if row else '无'}")
            add("夹具·擦除队", "半截不凭空多擦除行",
                conn.execute("SELECT COUNT(*) AS n FROM erase_jobs WHERE media_id=?",
                             (media["id"],)).fetchone()["n"]
                == json.loads(d["snapshot"]).get("erase_count", 0),
                f"半截前擦除行{json.loads(d['snapshot']).get('erase_count')}·现值{conn.execute('SELECT COUNT(*) AS n FROM erase_jobs WHERE media_id=?', (media['id'],)).fetchone()['n']}")
        else:
            row = map_of(conn, media["id"], d["lba"])
            add("夹具·收口", "补齐/回退后在途行消失",
                row is not None and row["align"] == ALIGN_OK,
                f"台账状态{d['state']}·映射对齐{row['align'] if row else '无'}")
            if d["state"] == "补齐":
                add("夹具·题头", "半截乙与补齐乙长度不同",
                    d["cut_len"] != d["full_len"] and d["cut_payload"] != d["full_payload"],
                    f"半截乙{d['cut_len']}字·补齐乙{d['full_len']}字")
                trail_n = conn.execute(
                    "SELECT COUNT(*) AS n FROM trail_events WHERE media_id=? AND kind='补齐' AND lba=?",
                    (media["id"], d["lba"]),
                ).fetchone()["n"]
                add("迁迹", "补齐后只许一种落点事件", trail_n == 1, f"补齐事件{trail_n}行")

    # 6. 副卡不被半截牵连：块数对建卡基准，错位/夹具都必须是零
    other_media = conn.execute(
        "SELECT * FROM media WHERE id<>? ORDER BY id", (media["id"],)
    ).fetchall()
    for om in other_media:
        other_drift = conn.execute(
            "SELECT COUNT(*) AS n FROM map_rows WHERE media_id=? AND align='错位'",
            (om["id"],),
        ).fetchone()["n"]
        other_runs = conn.execute(
            "SELECT COUNT(*) AS n FROM fixture_runs WHERE media_id=?", (om["id"],)
        ).fetchone()["n"]
        block_n = conn.execute(
            "SELECT COUNT(*) AS n FROM blocks WHERE media_id=?", (om["id"],)
        ).fetchone()["n"]
        baseline = om["block_count"] or (om["data_count"] + om["spare_count"])
        add("副卡", f"{om['name']}块数不变且无在途无夹具",
            other_drift == 0 and other_runs == 0 and block_n == baseline,
            f"基准{baseline}·现块数{block_n}·错位{other_drift}·夹具{other_runs}")

    reds = [c for c in checks if c["status"] == "红"]
    return {"batch": batch, "red": len(reds), "green": len(checks) - len(reds), "checks": checks}


def list_audit(conn, batch: str | None = None) -> list[dict]:
    media = media_one(conn)
    if batch:
        rows = conn.execute(
            "SELECT * FROM audit_rows WHERE media_id=? AND batch=? ORDER BY id",
            (media["id"], batch),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM audit_rows WHERE media_id=? ORDER BY id DESC LIMIT 120",
            (media["id"],),
        ).fetchall()
    return [row_dict(r) for r in rows]
