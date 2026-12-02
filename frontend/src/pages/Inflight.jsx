import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Inflight() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");

  const load = () => api("/在途").then(setRows).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  return (
    <section className="sheet">
      <h2>在途 · 错位标记与映射落空同屏</h2>
      {err && <p className="err">{err}</p>}
      {rows.length === 0 && <p className="green">在途已清空（无错位行），没有空行冒充收口。</p>}
      <table>
        <thead>
          <tr>
            <th>逻辑号</th><th>映射物理号(落空)</th><th>听法</th><th>实听物理号</th>
            <th>听侧字节</th><th>映射侧字节</th><th>旧块</th><th>旧块半截</th>
            <th>水位</th><th>夹具</th><th>代次</th><th>对齐</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.lba} className="row-drift">
              <td><b>{r.lba}</b></td>
              <td>物{r.phys_no}</td>
              <td className="brass">听{r.stance}</td>
              <td>物{r.eff_phys}</td>
              <td>{r.heard_payload || "空"}</td>
              <td>{r.mapped_payload || "空"}</td>
              <td>物{r.old_phys}</td>
              <td>{r.old_payload || "空"}</td>
              <td>{r.watermark || "—"}</td>
              <td>{r.fixture || "散打"}</td>
              <td>{r.generation}</td>
              <td className="red">{r.align}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">一次只听一种：听旧块时听侧字节必须是旧块半截、映射侧为空；听新块时两侧都为空且旧半截不得再当成功对齐。</p>
    </section>
  );
}
