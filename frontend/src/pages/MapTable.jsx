import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function MapTable() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState("");

  const load = () => api("/映射").then(setRows).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  return (
    <section className="sheet">
      <h2>映射</h2>
      {err && <p className="err">{err}</p>}
      <table>
        <thead>
          <tr>
            <th>逻辑号</th><th>物理号</th><th>代次</th><th>对齐</th>
            <th>听法</th><th>旧块</th><th>半截前字节</th><th>水位</th><th>夹具</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.lba} className={r.align === "错位" ? "row-drift" : ""}>
              <td>{r.lba}</td><td>物{r.phys_no}</td><td>{r.generation}</td>
              <td className={r.align === "错位" ? "red" : "green"}>{r.align}</td>
              <td>{r.align === "错位" ? `听${r.stance}` : "—"}</td>
              <td>{r.old_phys === null || r.old_phys === undefined ? "—" : `物${r.old_phys}`}</td>
              <td>{r.old_payload || "—"}</td>
              <td>{r.watermark || "—"}</td>
              <td>{r.fixture || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
