import { useMemo, useState } from "react";
import { type Datasheet, type Fit, type Parameters, type PvModule, type Simulation, useApi } from "./api";
import { CurveChart, type Marker } from "./CurveChart";
import { Condition, DatasheetForm, ParameterForm, Section } from "./InputPanel";
import { NumberField } from "./NumberField";
import { FitPanel, ResultsPanel } from "./ResultsPanel";

const STC = { irradiance_w_m2: 1000, t_cell_c: 25 };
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

export function App() {
  const modules = useApi<PvModule[]>("/api/modules", undefined);
  return modules.data?.[0] ? (
    <Simulator modules={modules.data} first={modules.data[0]} />
  ) : (
    <p className="p-6" role="status">
      {modules.error ?? "Loading modules…"}
    </p>
  );
}

function Simulator({ modules, first }: { modules: PvModule[]; first: PvModule }) {
  const [module, setModule] = useState(first);
  const [sheet, setSheet] = useState<Datasheet>(first.datasheet);
  const [area, setArea] = useState<number | null>(first.area_m2);
  const [assumedN, setAssumedN] = useState<number | null>(null);
  // null = parameters come from the datasheet fit; otherwise they are edited by hand
  const [manual, setManual] = useState<Parameters | null>(null);
  const [conditions, setConditions] = useState(STC);

  const [theme, setTheme] = useState(startTheme);
  // Applied here and not in an effect: the charts read the colours while they redraw.
  const switchTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    applyTheme(next);
    localStorage.setItem(THEME_KEY, next);
    setTheme(next);
  };

  const fit = useApi<Fit>("/api/fit", {
    datasheet: assumedN === null ? sheet : { ...sheet, beta_voc_v_per_k: null },
    assumed_ideality_factor: assumedN,
  });
  const parameters = manual ?? fit.data?.parameters ?? null;
  const simulation = useApi<Simulation>(
    "/api/simulate",
    parameters && { parameters, ...conditions, area_m2: area },
  );
  // Fixed axis scale. Rescaling to every curve would hide exactly the change being studied.
  const stc = useApi<Simulation>("/api/simulate", parameters && { parameters, ...STC });

  const chooseModule = (id: string) => {
    const next = modules.find((m) => m.id === id);
    if (!next) return;
    setModule(next);
    setSheet(next.datasheet);
    setArea(next.area_m2);
    setAssumedN(null);
    setManual(null);
  };

  const edited = manual !== null || assumedN !== null || sheet !== module.datasheet;
  const error = (manual ? null : fit.error) ?? simulation.error;
  const result = error ? null : simulation.data;

  return (
    <div className="flex min-h-screen flex-col lg:h-screen">
      <header className="flex items-center gap-4 border-b border-line bg-surface px-4 py-2">
        <h1 className="text-base font-semibold">Solar Panel I-V Simulator</h1>
        <span className="flex-1 text-muted">Single-diode model output, not a measurement</span>
        <button
          type="button"
          className="rounded-sm border border-line px-3 py-1"
          onClick={switchTheme}
        >
          {theme === "dark" ? "Light theme" : "Dark theme"}
        </button>
      </header>

      <main className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] lg:grid-cols-[300px_minmax(0,1fr)_280px]">
        <aside className="border-r border-line bg-surface lg:overflow-y-auto">
          <Section title="Operating conditions">
            <Condition
              label="Irradiance"
              unit="W/m²"
              min={0}
              max={1500}
              step={10}
              value={conditions.irradiance_w_m2}
              onChange={(irradiance_w_m2) => setConditions({ ...conditions, irradiance_w_m2 })}
            />
            <Condition
              label="Cell temperature"
              unit="°C"
              min={-40}
              max={100}
              step={1}
              value={conditions.t_cell_c}
              onChange={(t_cell_c) => setConditions({ ...conditions, t_cell_c })}
            />
            <button
              type="button"
              className="rounded-sm border border-line py-1.5"
              onClick={() => setConditions(STC)}
            >
              Reset to STC (1000 W/m², 25 °C)
            </button>
          </Section>

          <Section title="Panel">
            <select
              aria-label="Panel"
              className="w-full rounded-sm border border-line bg-page p-1.5"
              value={module.id}
              onChange={(e) => chooseModule(e.target.value)}
            >
              {modules.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.manufacturer} {m.model}
                </option>
              ))}
            </select>
            <p className="text-muted">
              {module.technology}.{" "}
              <a className="underline" href={module.source_url} target="_blank" rel="noreferrer">
                Datasheet
              </a>
            </p>
            {edited && (
              <p className="flex items-center gap-2">
                <span className="flex-1 font-medium">Values edited, no longer the datasheet</span>
                <button type="button" className="underline" onClick={() => chooseModule(module.id)}>
                  Restore
                </button>
              </p>
            )}
            {area !== null && (
              <NumberField label="Gross area" unit="m²" min={0.0001} max={100} value={area} onChange={setArea} />
            )}
            <label className="flex items-center gap-2 text-muted">
              <input
                type="checkbox"
                checked={area === null}
                onChange={(e) => setArea(e.target.checked ? null : module.area_m2)}
              />
              Area unknown (no efficiency)
            </label>
          </Section>

          <Section title="Electrical parameters">
            <div className="grid grid-cols-2 rounded-sm border border-line" role="group" aria-label="Input mode">
              {[false, true].map((advanced) => (
                <button
                  key={String(advanced)}
                  type="button"
                  aria-pressed={(manual !== null) === advanced}
                  disabled={advanced && !parameters}
                  className="py-1.5 aria-pressed:bg-current-series aria-pressed:font-semibold aria-pressed:text-white"
                  onClick={() => setManual(advanced ? parameters : null)}
                >
                  {advanced ? "Model (5 params)" : "Datasheet (STC)"}
                </button>
              ))}
            </div>
            {manual ? (
              <ParameterForm parameters={manual} onChange={setManual} />
            ) : (
              <DatasheetForm
                key={module.id}
                sheet={sheet}
                onSheet={setSheet}
                assumedN={assumedN}
                onAssumedN={setAssumedN}
              />
            )}
          </Section>
        </aside>

        <div className="flex min-h-0 flex-col gap-3 p-3 lg:overflow-y-auto">
          {error && (
            <p role="alert" className="border border-bad bg-surface p-3 text-bad">
              No result: {error}
            </p>
          )}
          {result && (
            <Charts result={result} stc={stc.data} zoomKey={JSON.stringify(parameters)} theme={theme} />
          )}
        </div>

        <aside className="border-l border-line bg-surface lg:overflow-y-auto">
          {result && <ResultsPanel result={result} areaKnown={area !== null} />}
          {!manual && fit.data && <FitPanel fit={fit.data} />}
        </aside>
      </main>
    </div>
  );
}

function Charts(props: {
  result: Simulation;
  stc: Simulation | null;
  zoomKey: string;
  theme: string;
}) {
  const { result: r, stc, zoomKey, theme } = props;
  const lit = r.irradiance_w_m2 > 0;
  const mpp = `MPP ${r.p_max_w.toFixed(1)} W`;
  const ivMarkers = useMemo<Marker[]>(
    () =>
      lit
        ? [
            { name: `Isc ${r.i_sc_a.toFixed(2)} A`, x: 0, y: r.i_sc_a, position: "top right" },
            { name: mpp, x: r.v_mp_v, y: r.i_mp_a, position: "top right" },
            { name: `Voc ${r.v_oc_v.toFixed(2)} V`, x: r.v_oc_v, y: 0, position: "top right" },
          ]
        : [],
    [r, lit, mpp],
  );
  const pvMarkers = useMemo<Marker[]>(
    () => (lit ? [{ name: mpp, x: r.v_mp_v, y: r.p_max_w, position: "top center" }] : []),
    [r, lit, mpp],
  );
  // 25 % headroom over the reference curve; grows only if the curve would leave the frame.
  const limit = (reference: number | undefined, actual: number) =>
    Math.max(1.25 * (reference ?? actual), 1.12 * actual) || 1;
  const xMax = limit(stc?.v_oc_v, r.v_oc_v);
  const shared = { x: r.voltage_v, xMax, zoomKey, theme };
  return (
    <>
      <CurveChart
        {...shared}
        title="I-V curve"
        yTitle="Current (A)"
        yUnit="A"
        color="--current"
        y={r.current_a}
        markers={ivMarkers}
        yMax={limit(stc?.i_sc_a, r.i_sc_a)}
      />
      <CurveChart
        {...shared}
        title="P-V curve"
        yTitle="Power (W)"
        yUnit="W"
        color="--power"
        y={r.power_w}
        markers={pvMarkers}
        yMax={limit(stc?.p_max_w, r.p_max_w)}
      />
    </>
  );
}
