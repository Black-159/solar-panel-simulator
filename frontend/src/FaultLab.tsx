import { useMemo } from "react";
import { type Fault, type FaultSimulation, type Simulation, useApi } from "./api";
import { CurveChart, type Line, type Marker } from "./CurveChart";
import { FAULT_TEXT } from "./faultText";
import { Section } from "./InputPanel";
import { Button, Choice, Columns, ErrorNote } from "./Layout";
import { NumberField } from "./NumberField";
import type { Panel } from "./panel";
import { Headline, Row, Warnings } from "./ResultsPanel";
import { ConditionSliders, PanelPicker, STC } from "./SimulatorTab";

export interface Lab {
  irradiance_w_m2: number;
  t_cell_c: number;
  bypass_diodes: number;
  fault: Fault;
}

const HEALTHY: Fault = { series_ohm: 0, leak_ohm: null, dirt: 0, shade: null, shorted_groups: 0 };
const LEAF: Fault = { ...HEALTHY, shade: { fraction: 0.6, groups: 1, cells: 1 } };

export const START_LAB: Lab = { ...STC, bypass_diodes: 3, fault: LEAF };

/** Typical cases, so the shapes can be compared with one click each. */
const EXAMPLES: { name: string; fault: (diodes: number) => Fault }[] = [
  { name: "Leaf on one cell", fault: () => LEAF },
  {
    name: "Shadow along the short edge",
    fault: (diodes) => ({
      ...HEALTHY,
      shade: { fraction: 0.7, groups: Math.max(diodes, 1), cells: 2 },
    }),
  },
  { name: "Corroded connector", fault: () => ({ ...HEALTHY, series_ohm: 0.5 }) },
  { name: "Leaking cells", fault: () => ({ ...HEALTHY, leak_ohm: 25 }) },
  { name: "Dusty glass", fault: () => ({ ...HEALTHY, dirt: 0.15 }) },
  { name: "Failed bypass diode", fault: () => ({ ...HEALTHY, shorted_groups: 1 }) },
];

export function FaultLab(props: {
  panel: Panel;
  lab: Lab;
  setLab: (lab: Lab) => void;
  onMeasure: () => void;
  theme: string;
}) {
  const { panel, lab, setLab, onMeasure, theme } = props;
  const { parameters } = panel;
  const response = useApi<FaultSimulation>("/api/faults", parameters && { parameters, ...lab });
  const stc = useApi<Simulation>("/api/simulate", parameters && { parameters, ...STC });
  const error = panel.error ?? response.error;
  const result = error ? null : response.data;
  const setFault = (change: Partial<Fault>) => setLab({ ...lab, fault: { ...lab.fault, ...change } });

  return (
    <Columns
      inputs={
        <>
          <Section title="Examples">
            <div className="grid grid-cols-2 gap-1.5">
              {EXAMPLES.map((e) => (
                <Button key={e.name} onClick={() => setLab({ ...lab, fault: e.fault(lab.bypass_diodes) })}>
                  {e.name}
                </Button>
              ))}
            </div>
            <Button onClick={() => setLab({ ...lab, fault: HEALTHY })}>Remove all faults</Button>
          </Section>
          <FaultInputs lab={lab} setFault={setFault} />
          <Section title="Operating conditions">
            <ConditionSliders conditions={lab} onChange={(c) => setLab({ ...lab, ...c })} />
          </Section>
          <Section title="Panel">
            <PanelPicker panel={panel} />
            <NumberField
              label="Bypass diodes"
              integer
              min={0}
              max={20}
              value={lab.bypass_diodes}
              onChange={(bypass_diodes) => setLab({ ...lab, bypass_diodes })}
            />
          </Section>
        </>
      }
      results={
        result &&
        parameters && (
          <FaultResults {...{ result, lab, onMeasure }} cells={parameters.cells_in_series} />
        )
      }
    >
      {error && <ErrorNote>No result: {error}</ErrorNote>}
      {result && (
        <FaultCharts result={result} stc={stc.data} theme={theme} zoomKey={JSON.stringify(parameters)} />
      )}
    </Columns>
  );
}

function FaultInputs({ lab, setFault }: { lab: Lab; setFault: (change: Partial<Fault>) => void }) {
  const { fault } = lab;
  const shade = fault.shade ?? { fraction: 0, groups: 1, cells: 1 };
  const setShade = (change: Partial<typeof shade>) => {
    const next = { ...shade, ...change };
    setFault({ shade: next.fraction > 0 ? next : null });
  };
  return (
    <Section title="Faults">
      <Slider
        label="Shade on a cell"
        unit="%"
        max={100}
        step={1}
        value={Math.round(100 * shade.fraction)}
        onChange={(x) => setShade({ fraction: x / 100 })}
      />
      {shade.fraction > 0 && (
        <>
          <NumberField
            label="Shaded cells per group"
            integer
            min={1}
            max={1000}
            value={shade.cells}
            onChange={(cells) => setShade({ cells })}
          />
          <NumberField
            label="Shaded groups"
            integer
            min={1}
            max={Math.max(lab.bypass_diodes, 1)}
            value={shade.groups}
            onChange={(groups) => setShade({ groups })}
          />
        </>
      )}
      <Slider
        label="Bad connection"
        unit="Ω"
        max={3}
        step={0.05}
        value={fault.series_ohm}
        onChange={(series_ohm) => setFault({ series_ohm })}
      />
      <Leak value={fault.leak_ohm} onChange={(leak_ohm) => setFault({ leak_ohm })} />
      <Slider
        label="Dirt, less light everywhere"
        unit="%"
        max={90}
        step={1}
        value={Math.round(100 * fault.dirt)}
        onChange={(x) => setFault({ dirt: x / 100 })}
      />
      {lab.bypass_diodes > 1 && (
        <div className="flex items-center gap-2">
          <span className="flex-1 text-muted">Shorted groups</span>
          <div className="w-32">
            <Choice
              label="Shorted groups"
              value={fault.shorted_groups}
              options={Array.from({ length: Math.min(lab.bypass_diodes, 4) }, (_, k) => ({
                value: k,
                label: String(k),
              }))}
              onChange={(shorted_groups) => setFault({ shorted_groups })}
            />
          </div>
        </div>
      )}
    </Section>
  );
}

function Slider(props: {
  label: string;
  unit: string;
  max: number;
  step: number;
  value: number;
  onChange: (value: number) => void;
}) {
  const { label, unit, max, step, value, onChange } = props;
  return (
    <div>
      <NumberField label={label} unit={unit} min={0} max={max} value={value} onChange={onChange} />
      <input
        type="range"
        aria-label={`${label} slider`}
        className="mt-1 w-full"
        min={0}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </div>
  );
}

const WEAK_LEAK = 1000;
const STRONG_LEAK = 2;

/** A leak is a resistor across the panel: the smaller, the worse. The slider runs from none to bad. */
function Leak({ value, onChange }: { value: number | null; onChange: (ohm: number | null) => void }) {
  const range = Math.log(WEAK_LEAK / STRONG_LEAK);
  const position = value === null ? 0 : 1 + (99 * Math.log(WEAK_LEAK / value)) / range;
  const move = (x: number) => {
    const ohm = WEAK_LEAK * Math.exp((-range * (x - 1)) / 99);
    onChange(x < 1 ? null : Number(ohm.toPrecision(2)));
  };
  return (
    <div>
      {value === null ? (
        <div className="flex items-center gap-2 py-1">
          <span className="flex-1 text-muted">Leakage</span>
          <span className="w-24 px-2 text-right">none</span>
          <span className="w-14" />
        </div>
      ) : (
        <NumberField label="Leakage" unit="Ω" min={0.01} max={1e9} value={value} onChange={onChange} />
      )}
      <input
        type="range"
        aria-label="Leakage slider, from none to strong"
        className="mt-1 w-full"
        min={0}
        max={100}
        step={1}
        value={Math.min(100, Math.max(0, position))}
        onChange={(e) => move(Number(e.target.value))}
      />
    </div>
  );
}

const watts = (x: number) => `${x.toFixed(1)} W`;

function FaultCharts(props: {
  result: FaultSimulation;
  stc: Simulation | null;
  theme: string;
  zoomKey: string;
}) {
  const { result, stc, theme, zoomKey } = props;
  const { healthy, faulty } = result;
  const lines = useMemo(() => {
    const pair = (quantity: "current_a" | "power_w", color: string): Line[] => [
      { name: "Healthy", x: healthy.voltage_v, y: healthy[quantity], color: "--muted", kind: "reference" },
      { name: "With the fault", x: faulty.voltage_v, y: faulty[quantity], color, kind: "main" },
    ];
    return { iv: pair("current_a", "--current"), pv: pair("power_w", "--power") };
  }, [healthy, faulty]);
  const markers = useMemo(() => {
    const trap = result.tracker_stops_at;
    const missed = trap !== null && trap.p_w < faulty.p_max_w;
    return {
      iv: result.peaks.map((p): Marker => ({ name: watts(p.p_w), x: p.v_v, y: p.i_a, position: "bottom left" })),
      // Under a peak there is room for a short label. The long one fits above the dip before it,
      // except on a phone.
      pv: result.peaks.map((p): Marker => {
        const here = missed && p.v_v === trap.v_v;
        return {
          name: here && innerWidth > 640 ? `${watts(p.p_w)}, tracker stops here` : watts(p.p_w),
          x: p.v_v,
          y: p.p_w,
          position: here ? "top left" : "bottom center",
        };
      }),
    };
  }, [result, faulty]);
  const limit = (reference: number | undefined, now: number) =>
    Math.max(1.25 * (reference ?? now), 1.12 * now) || 1;
  const shared = { xMax: limit(stc?.v_oc_v, healthy.v_oc_v), zoomKey, theme };
  return (
    <>
      <CurveChart
        {...shared}
        title="I-V curve"
        yTitle="Current (A)"
        yUnit="A"
        color="--current"
        lines={lines.iv}
        markers={markers.iv}
        yMax={limit(stc?.i_sc_a, healthy.i_sc_a)}
      />
      <CurveChart
        {...shared}
        title="P-V curve"
        yTitle="Power (W)"
        yUnit="W"
        color="--power"
        lines={lines.pv}
        markers={markers.pv}
        yMax={limit(stc?.p_max_w, healthy.p_max_w)}
      />
    </>
  );
}

function FaultResults(props: {
  result: FaultSimulation;
  lab: Lab;
  cells: number;
  onMeasure: () => void;
}) {
  const { result, lab, cells, onMeasure } = props;
  const { healthy, faulty, peaks, tracker_stops_at: trap, hot_cell_at_mpp: hot, hot_cell_worst: worst } = result;
  const { fault } = lab;
  const present = [
    fault.shade && ("shade" as const),
    fault.series_ohm > 0 && ("bad_connection" as const),
    fault.leak_ohm !== null && ("leakage" as const),
    fault.dirt > 0 && ("dirt" as const),
    fault.shorted_groups > 0 && ("shorted_group" as const),
  ].filter((name) => name !== false && name !== null);
  const change = (label: string, a: number, b: number, unit: string, digits = 2) => (
    <tr key={label} className="border-t border-line">
      <td className="py-1 text-muted">{label}</td>
      <td className="py-1 text-right">{a.toFixed(digits)}</td>
      <td className="py-1 text-right font-medium">{b.toFixed(digits)}</td>
      <td className="w-8 py-1 pl-2 text-muted">{unit}</td>
    </tr>
  );
  return (
    <>
      <Section title="Effect of the fault">
        <Headline
          label="Power lost"
          value={result.power_loss === null ? "–" : (100 * result.power_loss).toFixed(1)}
          unit="%"
          testId="power-loss"
        />
        <table className="w-full tabular-nums">
          <thead className="text-right text-muted">
            <tr>
              <th className="text-left font-normal">At {lab.irradiance_w_m2} W/m²</th>
              <th className="font-normal">Healthy</th>
              <th className="font-normal">Now</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {change("Pmax", healthy.p_max_w, faulty.p_max_w, "W", 1)}
            {change("Voc", healthy.v_oc_v, faulty.v_oc_v, "V")}
            {change("Isc", healthy.i_sc_a, faulty.i_sc_a, "A")}
            {change("Vmp", healthy.v_mp_v, faulty.v_mp_v, "V")}
            {change("Imp", healthy.i_mp_a, faulty.i_mp_a, "A")}
            {healthy.fill_factor !== null &&
              faulty.fill_factor !== null &&
              change("Fill factor", 100 * healthy.fill_factor, 100 * faulty.fill_factor, "%", 1)}
          </tbody>
        </table>
        {present.map((name) => (
          <p key={name}>
            <span className="font-medium">{FAULT_TEXT[name].title}. </span>
            {FAULT_TEXT[name].shape}
          </p>
        ))}
        <Warnings items={result.warnings} />
        {!result.converged && <p className="font-semibold text-bad">✕ Not converged</p>}
      </Section>

      {trap && peaks.length > 1 && (
        <Section title="Tracker">
          <p>
            The P-V curve has {peaks.length} peaks.{" "}
            {trap.p_w < faulty.p_max_w
              ? `A simple tracker that starts at Voc stays on the first one and gets ${watts(trap.p_w)}, ${(100 * (1 - trap.p_w / faulty.p_max_w)).toFixed(0)} % less than the panel can give.`
              : "The one next to Voc is the best, so a simple tracker finds it."}
          </p>
        </Section>
      )}

      {hot && worst && (
        <Section title="Hot cell">
          <Row label="Heat in one shaded cell, at MPP" value={hot.power_w.toFixed(1)} unit="W" />
          <Row label="Reverse voltage there" value={hot.reverse_voltage_v.toFixed(1)} unit="V" />
          <Row label="Worst case on the curve" value={worst.power_w.toFixed(1)} unit="W" />
          <p className="text-muted">
            In full light this cell would make {(healthy.p_max_w / cells).toFixed(1)} W. In shade it
            takes power from the others.
          </p>
        </Section>
      )}

      <Section title="Measure it">
        <p className="text-muted">
          A virtual I-V tracer sweeps this panel with noise and sensor errors. The diagnosis then sees
          only the measured points.
        </p>
        <Button primary onClick={onMeasure}>
          Measure and diagnose
        </Button>
      </Section>
    </>
  );
}
