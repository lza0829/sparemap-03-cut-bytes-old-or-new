import React from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import Face from "./pages/Face";
import Media from "./pages/Media";
import Io from "./pages/Io";
import Bad from "./pages/Bad";
import Spare from "./pages/Spare";
import MapTable from "./pages/MapTable";
import Inflight from "./pages/Inflight";
import Wear from "./pages/Wear";
import Erase from "./pages/Erase";
import Trail from "./pages/Trail";
import Verify from "./pages/Verify";
import Rules from "./pages/Rules";
import Audit from "./pages/Audit";

const links = [
  ["/io", "读写"],
  ["/inflight", "在途"],
  ["/audit", "对拍夹具"],
  ["/", "盘面"],
  ["/map", "映射"],
  ["/media", "介质"],
  ["/spare", "备块"],
  ["/erase", "擦除"],
  ["/trail", "迁迹"],
  ["/verify", "核读"],
  ["/bad", "坏块"],
  ["/wear", "磨损"],
  ["/rules", "块规"],
];

export default function App() {
  return (
    <div className="shell">
      <header className="stamp">
        <div className="mark">楔</div>
        <div>
          <div className="stamp-name">备块楔</div>
          <div className="stamp-sub">读写打到坏块就改指备用块。半截乙逻辑5：映射指空、旧块留半截，一次只听一种，补齐/回退收口，对拍同屏算账。</div>
        </div>
      </header>
      <div className="body">
        <main className="stage">
          <Routes>
            <Route path="/" element={<Face />} />
            <Route path="/media" element={<Media />} />
            <Route path="/io" element={<Io />} />
            <Route path="/bad" element={<Bad />} />
            <Route path="/spare" element={<Spare />} />
            <Route path="/map" element={<MapTable />} />
            <Route path="/inflight" element={<Inflight />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/wear" element={<Wear />} />
            <Route path="/erase" element={<Erase />} />
            <Route path="/trail" element={<Trail />} />
            <Route path="/verify" element={<Verify />} />
            <Route path="/rules" element={<Rules />} />
          </Routes>
        </main>
        <nav className="rail">
          {links.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "rail-on" : "")}>
              {label}
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  );
}
