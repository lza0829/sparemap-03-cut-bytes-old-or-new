import React, { useState } from "react";
import { api } from "../api";

const FIXTURE = "半截乙逻辑5";
const LBA5 = 5;
const CUT_B = "半截乙";
const FULL_B = "补齐乙完整串";

export default function Io() {
  const [lba, setLba] = useState(LBA5);
  const [payload, setPayload] = useState(CUT_B);
  const [stance, setStance] = useState("旧块");
  const [watermark, setWatermark] = useState("半截半3");
  const [useFixture, setUseFixture] = useState(true);
  const [last, setLast] = useState(null);
  const [err, setErr] = useState("");

  const run = async (path, body) => {
    setErr("");
    try {
      const row = await api(path, { method: "POST", body: JSON.stringify(body) });
      setLast(row);
    } catch (e) {
      setErr(e.message);
    }
  };

  const cutBody = () => ({
    lba: Number(lba),
    payload,
    stance,
    watermark,
    fixture: useFixture ? FIXTURE : "",
  });

  return (
    <section className="sheet">
      <h2>读写 · 半截乙逻辑5</h2>
      <div className="card">
        <div className="form-line">
          <label>逻辑号 <input type="number" min="0" value={lba} onChange={(e) => setLba(e.target.value)} /></label>
          <label>字节串 <input value={payload} onChange={(e) => setPayload(e.target.value)} /></label>
        </div>
        <div className="form-line">
          <label>听法
            <select value={stance} onChange={(e) => setStance(e.target.value)}>
              <option value="旧块">听旧块（读半截字节）</option>
              <option value="新块">听新块（读映射落空位）</option>
            </select>
          </label>
          <label>水位 <input value={watermark} onChange={(e) => setWatermark(e.target.value)} /></label>
          <label className="check">
            <input type="checkbox" checked={useFixture} onChange={(e) => setUseFixture(e.target.checked)} />
            夹具{FIXTURE}（只许逻辑号5）
          </label>
        </div>
        <div className="form-line">
          <button onClick={() => run("/读写/写入", { lba: Number(lba), payload })}>完整写入</button>
          <button className="ghost" onClick={() => run("/读写/半截", cutBody())}>打到一半（半截入口）</button>
          <button className="ghost" onClick={() => run("/读写/补齐", { lba: Number(lba), payload: FULL_B })}>补齐乙收口</button>
          <button className="ghost" onClick={() => run("/读写/回退", { lba: Number(lba) })}>回退到半截前</button>
          <button className="ghost" onClick={() => run("/读写/读出", { lba: Number(lba) })}>读出</button>
          <button className="ghost" onClick={() => run("/读写/读出", { lba: Number(lba), soft: true })}>软错读</button>
          <button className="ghost" onClick={() => run("/读写/读回", { lba: Number(lba) })}>读回校验（核读）</button>
        </div>
        <p className="hint">半截乙「{CUT_B}」{CUT_B.length}字、首字节半；补齐乙「{FULL_B}」{FULL_B.length}字、首字节补，两串长度不同、首字节分袋抄录。</p>
      </div>
      {err && <p className="err">{err}</p>}
      {last && (
        <div className="card readback">
          <p>
            逻{last.lba} → 映射物{last.phys_no}
            {last.align === "错位" && <> · 听{last.listen} · 实读物{last.eff_phys}</>}
            {" "}· 第{last.generation}代 · {last.kind} · <b className={last.align === "错位" ? "red" : "green"}>{last.align}</b>
            {last.watermark && <span className="tag">水位{last.watermark}</span>}
            {last.fixture && <span className="tag">{last.fixture}</span>}
            {last.verify && <span className={`tag ${last.verify === "失败" ? "tag-red" : "tag-green"}`}>{last.verify}</span>}
            {last.result && <span className="tag">{last.result}</span>}
          </p>
          {last.align === "错位" && (
            <p className="hint">
              读出口径单臂：当前只听{last.listen}，读出「{last.payload || "空"}」；
              映射物{last.phys_no}（{last.mapped_kind}）与旧块物{last.old_phys}（{last.old_payload || "空"}）不得各取一半。
            </p>
          )}
          {last.align !== "错位" && <p className="hint">读出「{last.payload || "空"}」，唯一落点物{last.eff_phys}。</p>}
        </div>
      )}
    </section>
  );
}
