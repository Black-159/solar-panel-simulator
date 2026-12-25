import { useEffect, useState } from "react";
import { type PvModule, useApi } from "./api";
import { DiagnosisTab, FIRST_SOURCE } from "./DiagnosisTab";
import { FaultLab, START_LAB } from "./FaultLab";
import { usePanel } from "./panel";
import { type Kept, SimulatorTab, STC } from "./SimulatorTab";

const THEME_KEY = "pv-simulator-theme";

type Theme = "light" | "dark";

function initialTheme(): Theme {
  const saved = localStorage.getItem(THEME_KEY);
  if (saved === "light" || saved === "dark") return saved;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
}

const startTheme = initialTheme();
applyTheme(startTheme);

const TABS = [
  { id: "simulator", label: "Simulator", note: "Single-diode model output, not a measurement" },
  { id: "fault-lab", label: "Fault lab", note: "A panel with a fault, from the model" },
  { id: "diagnosis", label: "Diagnosis", note: "From a measured curve to the most likely fault" },
] as const;
type TabId = (typeof TABS)[number]["id"];

/** The tab is part of the address, so a reload or a bookmark comes back to it. */
function useTab(): [TabId, (id: TabId) => void] {
  const read = () => TABS.find((t) => `#${t.id}` === location.hash)?.id ?? "simulator";
  const [tab, setTab] = useState<TabId>(read);
  useEffect(() => {
    const follow = () => setTab(read());
    addEventListener("hashchange", follow);
    return () => removeEventListener("hashchange", follow);
  }, []);
  return [
    tab,
    (id) => {
      location.hash = id;
    },
  ];
}

export function App() {
  const modules = useApi<PvModule[]>("/api/modules", undefined);
  return modules.data?.[0] ? (
    <Workbench modules={modules.data} first={modules.data[0]} />
  ) : (
    <p className="p-6" role="status">
      {modules.error ?? "Loading modules…"}
    </p>
  );
}

/** Holds what must survive a change of tab: the panel, the conditions and the faults. */
function Workbench({ modules, first }: { modules: PvModule[]; first: PvModule }) {
  const [tab, setTab] = useTab();
  const panel = usePanel(modules, first);
  const [conditions, setConditions] = useState(STC);
  const [kept, setKept] = useState<Kept[]>([]);
  const [lab, setLab] = useState(START_LAB);
  const [source, setSource] = useState(FIRST_SOURCE);

  const [theme, setTheme] = useState(startTheme);
  // Applied here and not in an effect: the charts read the colours while they redraw.
  const switchTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    applyTheme(next);
    localStorage.setItem(THEME_KEY, next);
    setTheme(next);
  };

  return (
    <div className="flex min-h-screen flex-col lg:h-screen">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-surface px-4 py-2">
        <h1 className="text-base font-semibold">SolarLab</h1>
        <nav className="flex rounded-sm border border-line" aria-label="Views">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              aria-current={tab === t.id ? "page" : undefined}
              className="px-3 py-1 aria-[current=page]:bg-current-series aria-[current=page]:font-semibold aria-[current=page]:text-white"
              onClick={() => setTab(t.id)}
            >
              {t.label}
            </button>
          ))}
        </nav>
        <span className="flex-1 text-muted">{TABS.find((t) => t.id === tab)?.note}</span>
        <button type="button" className="rounded-sm border border-line px-3 py-1" onClick={switchTheme}>
          {theme === "dark" ? "Light theme" : "Dark theme"}
        </button>
      </header>
      {tab === "simulator" && (
        <SimulatorTab {...{ panel, conditions, setConditions, kept, setKept, theme }} />
      )}
      {tab === "fault-lab" && (
        <FaultLab
          {...{ panel, lab, setLab, theme }}
          onMeasure={() => {
            setSource({ ...source, kind: "virtual", seed: source.seed + 1 });
            setTab("diagnosis");
          }}
        />
      )}
      {tab === "diagnosis" && <DiagnosisTab {...{ panel, lab, source, setSource, theme }} />}
    </div>
  );
}
