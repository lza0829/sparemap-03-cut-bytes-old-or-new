import React, { useEffect, useState } from "react";
import { api } from "../api";

export default function Face() {
  const [cells, setCells] = useState([]);
  const [err, setErr] = useState("");

  const load = () => api("/盘面").then(setCells).catch((e) => setErr(e.message));
  useEffect(() => {
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  return (
    <section className="sheet">
      <h2>盘面 · 旧新块字节可见性按所听</h2>
      {err && <p className="err">{err}</p>}
      <div className="grid">
        {cells.map((c) => (
          <div key={c.phys_no} className={`cell kind-${c.kind}`}>
            <b>物{c.phys_no}</b>
            <div>{c.kind}</div>
            <div>{c.lba === null ? "无映射" : `逻${c.lba}`}</div>
            <div>磨{c.wear} · 软{c.soft_hits}</div>
            <div>{c.payload || "空"}</div>
            {c.align === "错位" && (
              <div className="red small">
                {c.align} · 听{c.stance}
                {c.watermark ? ` · ${c.watermark}` : ""}
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
