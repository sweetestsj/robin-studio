import { useState } from "react";

export const TABS = ["로빈네컷", "카드뉴스", "시네마틱", "보관함"] as const;
export type Tab = (typeof TABS)[number];

export default function App() {
  const [tab, setTab] = useState<Tab>("로빈네컷");
  return (
    <div className="app">
      <main className="content">
        <h1>{tab}</h1>
        <p>준비 중이에요 🐣</p>
      </main>
      <nav className="bottom-nav" aria-label="메인 메뉴">
        {TABS.map((t) => (
          <button
            key={t}
            type="button"
            className={t === tab ? "active" : ""}
            aria-current={t === tab ? "page" : undefined}
            onClick={() => setTab(t)}
          >
            {t}
          </button>
        ))}
      </nav>
    </div>
  );
}
