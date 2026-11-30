import { MODES, type Mode } from "../state/layers";
import type { Theme } from "../map/basemap";

type Props = {
  mode: Mode;
  onMode: (mode: Mode) => void;
  theme: Theme;
  onTheme: (theme: Theme) => void;
};

export default function TopBar({ mode, onMode, theme, onTheme }: Props) {
  return (
    <header className="topbar">
      <div className="brand">
        <img src="/favicon.svg" alt="" width={26} height={26} />
        <div>
          <h1>SmokeTrace</h1>
          <p>Punjab–Haryana crop fires, wind and Delhi PM2.5</p>
        </div>
      </div>
      <nav className="modes" role="tablist" aria-label="View">
        {MODES.map((m) => (
          <button
            key={m.id}
            role="tab"
            aria-selected={mode === m.id}
            className={mode === m.id ? "active" : ""}
            onClick={() => onMode(m.id)}
          >
            {m.label}
          </button>
        ))}
      </nav>
      <button
        className="theme-toggle"
        onClick={() => onTheme(theme === "light" ? "dark" : "light")}
        aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
      >
        {theme === "light" ? "Dark" : "Light"}
      </button>
    </header>
  );
}
