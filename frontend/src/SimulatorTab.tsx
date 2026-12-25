import { useMemo, useState } from "react";
import { type Parameters, post, type Simulation, useApi } from "./api";
import { CurveChart, type Line, type Marker } from "./CurveChart";
import { curvesToCsv, download } from "./csv";
import { Condition, DatasheetForm, ParameterForm, Section } from "./InputPanel";
import { Button, Choice, Columns, ErrorNote } from "./Layout";
import { NumberField } from "./NumberField";
import type { Panel } from "./panel";
import { FitPanel, KeptPanel, ResultsPanel } from "./ResultsPanel";

export const STC = { irradiance_w_m2: 1000, t_cell_c: 25 };
type Conditions = typeof STC;

/** A result set aside to compare with. */
export interface Kept {
  id: number;
  name: string;
  result: Simulation;
}

const MOST_KEPT = 5;
const SWEEPS = {
  irradiance_w_m2: { label: "Sweep irradiance", unit: "W/m²", values: [200, 400, 600, 800, 1000] },
  t_cell_c: { label: "Sweep temperature", unit: "°C", values: [0, 20, 40, 60, 80] },
} as const;

export function SimulatorTab(props: {
  panel: Panel;
  conditions: Conditions;
  setConditions: (c: Conditions) => void;
  kept: Kept[];
  setKept: (kept: Kept[]) => void;
  theme: string;
}) {
  const { panel, conditions, setConditions, kept, setKept, theme } = props;
  const { parameters, area } = panel;
  const [sweepError, setSweepError] = useState<string | null>(null);

  const simulation = useApi<Simulation>(
    "/api/simulate",
    parameters && { parameters, ...conditions, area_m2: area },
  );
  // Fixed axis scale. Rescaling to every curve would hide exactly the change being studied.
  const stc = useApi<Simulation>("/api/simulate", parameters && { parameters, ...STC });

  const error = panel.error ?? simulation.error;
  const result = error ? null : simulation.data;
  const describe = (r: Simulation) => `${panel.name}, ${r.irradiance_w_m2} W/m², ${r.t_cell_c} °C`;

  const keep = (r: Simulation) => {
    const id = Math.max(0, ...kept.map((k) => k.id)) + 1;
    setKept([...kept, { id, name: describe(r), result: r }].slice(-MOST_KEPT));
  };
  const sweep = async (variable: keyof typeof SWEEPS) => {
    if (!parameters) return;
    const { values, unit } = SWEEPS[variable];
    try {
      const results = await Promise.all(
        values.map((value) =>
          post<Simulation>("/api/simulate", { parameters, ...conditions, [variable]: value, area_m2: area }),
        ),
      );
      setKept(results.map((r, k) => ({ id: k + 1, name: `${values[k]} ${unit}`, result: r })));
      setSweepError(null);
    } catch (e) {
      setSweepError((e as Error).message);
    }
  };
  const save = (r: Simulation) => {
    const curves = [...kept, { name: describe(r), result: r }];
    download("solarlab-curves.csv", curvesToCsv(curves.map((c) => ({ ...c.result, name: c.name }))));
  };

  return (
    <Columns
      inputs={<Inputs {...{ panel, conditions, setConditions }} />}
      results={
        <>
          {result && <ResultsPanel result={result} areaKnown={area !== null} />}
          {kept.length > 0 && <KeptPanel kept={kept} />}
          {!panel.manual && panel.fit && <FitPanel fit={panel.fit} />}
        </>
      }
    >
      {(error ?? sweepError) && <ErrorNote>No result: {error ?? sweepError}</ErrorNote>}
      {result && (
        <>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Compare and export">
            <Button onClick={() => keep(result)}>Keep this curve</Button>
            {(Object.keys(SWEEPS) as (keyof typeof SWEEPS)[]).map((variable) => (
              <Button key={variable} onClick={() => void sweep(variable)}>
                {SWEEPS[variable].label}
              </Button>
            ))}
            <Button onClick={() => setKept([])} disabled={kept.length === 0}>
              Clear kept
            </Button>
            <Button onClick={() => save(result)}>Export CSV</Button>
          </div>
          <Charts {...{ result, kept, theme }} stc={stc.data} zoomKey={JSON.stringify(parameters)} />
        </>
      )}
    </Columns>
  );
}

function Inputs(props: {
  panel: Panel;
  conditions: Conditions;
  setConditions: (c: Conditions) => void;
}) {
  const { panel, conditions, setConditions } = props;
  const { module, area, manual, parameters } = panel;
  return (
    <>
      <Section title="Operating conditions">
        <ConditionSliders conditions={conditions} onChange={setConditions} />
        <Button onClick={() => setConditions(STC)}>Reset to STC (1000 W/m², 25 °C)</Button>
      </Section>

      <Section title="Panel">
        <PanelPicker panel={panel} />
        {area !== null && (
          <NumberField label="Gross area" unit="m²" min={0.0001} max={100} value={area} onChange={panel.setArea} />
        )}
        <label className="flex items-center gap-2 text-muted">
          <input
            type="checkbox"
            checked={area === null}
            onChange={(e) => panel.setArea(e.target.checked ? null : module.area_m2)}
          />
          Area unknown (no efficiency)
        </label>
      </Section>

      <Section title="Electrical parameters">
        <Choice
          label="Input mode"
          value={manual ? "model" : "datasheet"}
          options={[
            { value: "datasheet", label: "Datasheet (STC)" },
            { value: "model", label: "Model (5 params)", disabled: !parameters },
          ]}
          onChange={(mode) => panel.setManual(mode === "model" ? parameters : null)}
        />
        {manual ? (
          <ParameterForm parameters={manual} onChange={(p: Parameters) => panel.setManual(p)} />
        ) : (
          <DatasheetForm
            key={module.id}
            sheet={panel.sheet}
            onSheet={panel.setSheet}
            assumedN={panel.assumedN}
            onAssumedN={panel.setAssumedN}
          />
        )}
      </Section>
    </>
  );
}

export function ConditionSliders(props: {
  conditions: Conditions;
  onChange: (c: Conditions) => void;
}) {
  const { conditions, onChange } = props;
  return (
    <>
      <Condition
        label="Irradiance"
        unit="W/m²"
        min={0}
        max={1500}
        step={10}
        value={conditions.irradiance_w_m2}
        onChange={(irradiance_w_m2) => onChange({ ...conditions, irradiance_w_m2 })}
      />
      <Condition
        label="Cell temperature"
        unit="°C"
        min={-40}
        max={100}
        step={1}
        value={conditions.t_cell_c}
        onChange={(t_cell_c) => onChange({ ...conditions, t_cell_c })}
      />
    </>
  );
}

export function PanelPicker({ panel }: { panel: Panel }) {
  return (
    <>
      <select
        aria-label="Panel"
        className="w-full rounded-sm border border-line bg-page p-1.5"
        value={panel.module.id}
        onChange={(e) => panel.choose(e.target.value)}
      >
        {panel.modules.map((m) => (
          <option key={m.id} value={m.id}>
            {m.manufacturer} {m.model}
          </option>
        ))}
      </select>
      <p className="text-muted">
        {panel.module.technology}.{" "}
        <a className="underline" href={panel.module.source_url} target="_blank" rel="noreferrer">
          Datasheet
        </a>
      </p>
      {panel.edited && (
        <p className="flex items-center gap-2">
          <span className="flex-1 font-medium">Values edited, no longer the datasheet</span>
          <button type="button" className="underline" onClick={() => panel.choose(panel.module.id)}>
            Restore
          </button>
        </p>
      )}
    </>
  );
}

function Charts(props: {
  result: Simulation;
  kept: Kept[];
  stc: Simulation | null;
  zoomKey: string;
  theme: string;
}) {
  const { result: r, kept, stc, zoomKey, theme } = props;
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
  const lines = (quantity: "current_a" | "power_w", color: string): Line[] => [
    ...kept.map(
      (k, n): Line => ({
        name: k.name,
        x: k.result.voltage_v,
        y: k.result[quantity],
        color: `--kept-${n + 1}`,
        kind: "context",
      }),
    ),
    { name: "Now", x: r.voltage_v, y: r[quantity], color, kind: "main" },
  ];
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `lines` only reads r and kept
  const iv = useMemo(() => lines("current_a", "--current"), [r, kept]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const pv = useMemo(() => lines("power_w", "--power"), [r, kept]);

  // 25 % headroom over the reference curve; grows only if a curve would leave the frame.
  const limit = (value: (s: Simulation) => number) =>
    Math.max(1.25 * value(stc ?? r), ...[r, ...kept.map((k) => k.result)].map((s) => 1.12 * value(s))) || 1;
  const shared = { xMax: limit((s) => s.v_oc_v), zoomKey, theme };
  return (
    <>
      <CurveChart
        {...shared}
        title="I-V curve"
        yTitle="Current (A)"
        yUnit="A"
        color="--current"
        lines={iv}
        markers={ivMarkers}
        yMax={limit((s) => s.i_sc_a)}
      />
      <CurveChart
        {...shared}
        title="P-V curve"
        yTitle="Power (W)"
        yUnit="W"
        color="--power"
        lines={pv}
        markers={pvMarkers}
        yMax={limit((s) => s.p_max_w)}
      />
    </>
  );
}
