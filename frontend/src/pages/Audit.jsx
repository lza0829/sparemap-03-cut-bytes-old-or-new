import React, { useEffect, useState } from "react";
import { api } from "../api";

const CUT_B = "半截乙";
const FULL_B = "补齐乙完整串";

export default function Audit() {
  const [data, setData] = useState(null);
  const [inflight, setInflight] = useState([]);
  const [maps, setMaps] = useState([]);
  const [face, setFace] = useState([]);
  const [verify, setVerify] = useState([]);
  const [auditRows, setAuditRows] = useState([]);
  const [report, setReport] = useState(null);
  const [err, setErr] = useState("");

  const loadAll = async () => {
    try {
      const [fx, inf, mp, fc, vf, ar] = await Promise.all([
        api("/夹具"), api("/在途"), api("/映射"), api("/盘面"), api("/核读"), api("/夹具/对拍"),
      ]);
      setData(fx); setInflight(inf); setMaps(mp); setFace(fc); setVerify(vf.slice(0, 12)); setAuditRows(ar);
    } catch (e) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    loadAll();
    const t = setInterval(loadAll, 5000);
    return () => clearInterval(t);
  }, []);

  const runAudit = async () => {
    setErr("");
    try {
      const r = await api("/夹具/对拍", { method: "POST", body: JSON.stringify({ name: "半截乙逻辑5" }) });
      setReport(r);
      const ar = await api(`/夹具/对拍?batch=${encodeURIComponent(r.batch)}`);
      setAuditRows(ar);
    } catch (e) {
      setErr(e.message);
    }
  };

  const lba5Face = face.filter((c) => c.lba === 5 || inflight.some((i) => i.old_phys === c.phys_no || i.phys_no === c.phys_no));
  const driftMap = maps.filter((m) => m.align === "错位");

  return (
    <section className="sheet">
      <h2>对拍 · 夹具「半截乙逻辑5」</h2>
      <div className="card paper">
        <p><b>纸面题头</b>：夹具名 半截乙逻辑5 · 逻辑号 5 · 主存卡</p>
        <p>半截乙「{CUT_B}」长度 {CUT_B.length} 字、首字节【半】单独抄录；补齐乙「{FULL_B}」长度 {FULL_B.length} 字、首字节【补】另格。长度差 {FULL_B.length - CUT_B.length}，禁止同长占位。</p>
      </div>
      <div className="form-line">
        <button onClick={runAudit}>跑对拍（在途·映射·盘面·擦除队·迁迹·核读同屏）</button>
        {report && (
          <span className={`tag ${report.red ? "tag-red" : "tag-green"} big`}>
            批次 {report.batch} · 红 {report.red} · 绿 {report.green}
          </span>
        )}
      </div>
      {err && <p className="err">{err}</p>}

      <h3>同屏一：在途 × 映射落空</h3>
      {inflight.length === 0 ? (
        <p className="green">在途页空。若盘面仍有落空块，对拍第一项必先红。</p>
      ) : (
        <table>
          <thead><tr><th>逻辑号</th><th>映射物</th><th>听法</th><th>实听物</th><th>听侧字节</th><th>映射侧</th><th>水位</th></tr></thead>
          <tbody>
            {inflight.map((r) => (
              <tr key={r.lba}>
                <td>{r.lba}</td><td>物{r.phys_no}</td><td className="brass">听{r.stance}</td>
                <td>物{r.eff_phys}</td><td>{r.heard_payload || "空"}</td>
                <td>{r.mapped_payload || "空"}</td><td>{r.watermark}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <h3>同屏二：盘面旧块 / 新落空块（逻5相关）</h3>
      <table>
        <thead><tr><th>物理号</th><th>块态</th><th>盘面上的字节</th><th>被映射</th><th>对齐</th><th>听法</th></tr></thead>
        <tbody>
          {lba5Face.map((c) => (
            <tr key={c.phys_no}>
              <td>物{c.phys_no}</td><td>{c.kind}</td><td>{c.payload || "空"}</td>
              <td>{c.lba === null ? "无映射" : `逻${c.lba}`}</td><td>{c.align || "—"}</td><td>{c.stance || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>同屏三：核读投影（补齐前不得报双成功）</h3>
      <table>
        <thead><tr><th>种类</th><th>引用</th><th>投影</th><th>时间</th></tr></thead>
        <tbody>
          {verify.map((r) => (
            <tr key={r.id} className={r.projection.includes("失败") ? "row-red" : ""}>
              <td>{r.kind}</td><td>{r.ref_id}</td><td>{r.projection}</td><td>{r.at}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>对拍账（红项先红）</h3>
      <table>
        <thead><tr><th>批次</th><th>范围</th><th>检查项</th><th>灯</th><th>明细</th></tr></thead>
        <tbody>
          {auditRows.map((r) => (
            <tr key={r.id} className={r.status === "红" ? "row-red" : "row-green"}>
              <td>{r.batch}</td><td>{r.scope}</td><td>{r.check_name}</td>
              <td className={r.status === "红" ? "red" : "green"}>{r.status}</td><td>{r.detail}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h3>夹具台账（半截乙 / 补齐乙分袋）</h3>
      <table>
        <thead><tr><th>夹具</th><th>逻</th><th>听法</th><th>水位</th><th>半截乙(长)</th><th>补齐乙(长)</th><th>状态</th><th>落空块序列</th></tr></thead>
        <tbody>
          {(data?.runs || []).map((r) => (
            <tr key={r.id}>
              <td>{r.name}</td><td>{r.lba}</td><td>{r.stance}</td><td>{r.watermark}</td>
              <td>{r.cut_payload}（{r.cut_len}）</td>
              <td>{r.full_payload || "—"}{r.full_payload ? `（${r.full_len}）` : ""}</td>
              <td className={r.state === "在途" ? "red" : "green"}>{r.state}</td>
              <td>{r.target_phys.map((p) => `物${p}`).join(" → ")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">迁迹只许一种落点事件、擦除队旁读只作旁证不另开听法、副卡块数与逻2已迁行均在对拍账内核对。</p>
      {driftMap.length > 0 && <p className="hint">当前错位映射：{driftMap.map((m) => `逻${m.lba}→物${m.phys_no}`).join("，")}</p>}
    </section>
  );
}
