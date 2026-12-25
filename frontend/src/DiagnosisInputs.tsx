import { useState } from "react";
import type { Curve, Fingerprint, SampleSet } from "./api";
import { curveToCsv, download, parseCurve } from "./csv";
import type { NamedCurve, Source } from "./DiagnosisTab";
import type { Lab } from "./FaultLab";
import { Section } from "./InputPanel";
import { Button } from "./Layout";
import { NumberField } from "./NumberField";
import type { Panel } from "./panel";
import { Row, Warnings } from "./ResultsPanel";
import { PanelPicker } from "./SimulatorTab";

interface InputProps {
  source: Source;
  change: (next: Partial<Source>) => void;
}

export function RealInputs({ source, change, sets }: InputProps & { sets: SampleSet[] }) {
  const all = sets.flatMap((set) => set.samples.map((s) => s.id));
  const now = source.sample ?? all[0] ?? "";
  const set = sets.find((s) => s.samples.some((c) => c.id === now));
  if (!set) return null;
  const step = (by: number) => change({ sample: all[(all.indexOf(now) + by + all.length) % all.length] ?? null });
  const curve = set.samples.find((s) => s.id === now)?.curve;
  return (
    <>
      <select
        aria-label="Measured curve"
        className="w-full rounded-sm border border-line bg-page p-1.5"
        value={now}
        onChange={(e) => change({ sample: e.target.value })}
      >
        {sets.map((s) => (
          <optgroup key={s.id} label={s.panel}>
            {s.samples.map((c, k) => (
              <option key={c.id} value={c.id}>
                {s.panel.split(",")[0]}, sweep {k + 1}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      <div className="grid grid-cols-2 gap-1.5">
        <Button onClick={() => step(-1)}>Previous</Button>
        <Button onClick={() => step(1)}>Next</Button>
      </div>
      <p>{set.panel}</p>
      {curve && <Readings curve={curve} />}
      <p className="text-muted">
        The healthy state of this panel comes from other sweeps of the same data set.
      </p>
      <p className="text-muted">
        Data: {set.credit}.{" "}
        <a className="underline" href={`https://doi.org/${set.doi}`} target="_blank" rel="noreferrer">
          doi:{set.doi}
        </a>
        , {set.licence}, thinned to 80 points.
      </p>
    </>
  );
}

function Readings({ curve }: { curve: Curve }) {
  const { irradiance_w_m2: g, t_cell_c: t } = curve;
  return (
    <p className="text-muted">
      Irradiance {g === null ? "not measured" : `${g.toFixed(0)} W/m²`}, temperature{" "}
      {t === null ? "not measured" : `${t.toFixed(1)} °C`}
    </p>
  );
}

export function VirtualInputs(props: InputProps & { panel: Panel; lab: Lab; curve: Curve | null }) {
  const { source, change, panel, lab, curve } = props;
  return (
    <>
      <p>
        {panel.name} from the fault lab at {lab.irradiance_w_m2} W/m² and {lab.t_cell_c} °C, swept by a
        virtual I-V tracer.
      </p>
      {curve && <Readings curve={curve} />}
      <p className="text-muted">
        Gain errors, noise and sensor errors of a careful low-cost build. Every sweep comes out a little
        different.
      </p>
      <Button onClick={() => change({ seed: source.seed + 1 })}>Measure again</Button>
      <Button onClick={() => curve && download("virtual-sweep.csv", curveToCsv(curve))} disabled={!curve}>
        Save this sweep as CSV
      </Button>
    </>
  );
}

export function FileInputs({ source, change }: InputProps) {
  const [error, setError] = useState<string | null>(null);
  const { file, sensors } = source;
  const load = async (chosen: FileList | null) => {
    try {
      const [first] = await readCurves(chosen);
      if (first) change({ file: first });
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const setCurve = (part: Partial<Curve>) =>
    file && change({ file: { ...file, curve: { ...file.curve, ...part } } });
  return (
    <>
      <FilePicker label="Choose a CSV file" onFiles={(f) => void load(f)} />
      {error && <p className="text-bad">{error}</p>}
      {file && (
        <>
          <p className="font-medium">
            {file.name}, {file.curve.voltage_v.length} points
          </p>
          <OptionalNumber
            label="Irradiance"
            unit="W/m²"
            min={1}
            max={2000}
            fallback={800}
            value={file.curve.irradiance_w_m2}
            onChange={(irradiance_w_m2) => setCurve({ irradiance_w_m2 })}
          />
          <OptionalNumber
            label="Cell temperature"
            unit="°C"
            min={-40}
            max={100}
            fallback={25}
            value={file.curve.t_cell_c}
            onChange={(t_cell_c) => setCurve({ t_cell_c })}
          />
          <NumberField
            label="Irradiance sensor error"
            unit="%"
            min={0.1}
            max={50}
            value={100 * sensors.irradiance_error}
            onChange={(x) => change({ sensors: { ...sensors, irradiance_error: x / 100 } })}
          />
          <NumberField
            label="Temperature error"
            unit="K"
            min={0.1}
            max={30}
            value={sensors.temperature_error_k}
            onChange={(temperature_error_k) => change({ sensors: { ...sensors, temperature_error_k } })}
          />
        </>
      )}
      <details className="text-muted">
        <summary className="cursor-pointer">File format</summary>
        <pre className="mt-2 overflow-x-auto border border-line bg-page p-2">
          {"# irradiance_w_m2 = 850\n# t_cell_c = 47.5\nvoltage_v,current_a\n0.41,8.052\n0.96,8.049\n…"}
        </pre>
        <p className="mt-2">The first three lines are optional. Semicolons and a decimal comma work too.</p>
      </details>
    </>
  );
}

export function HealthyInputs(props: InputProps & { panel: Panel; fingerprint: Fingerprint | null }) {
  const { source, change, panel, fingerprint } = props;
  const [error, setError] = useState<string | null>(null);
  const load = async (chosen: FileList | null) => {
    try {
      change({ healthyFiles: await readCurves(chosen) });
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Section title="The healthy panel">
      <PanelPicker panel={panel} />
      <NumberField
        label="Bypass diodes"
        integer
        min={0}
        max={20}
        value={source.bypass_diodes}
        onChange={(bypass_diodes) => change({ bypass_diodes })}
      />
      <p className="text-muted">
        Enter your datasheet in the Simulator view. It describes the product, not your panel, so sweeps
        taken while the panel was healthy, at different irradiance, make small faults visible.
      </p>
      <FilePicker label="Add healthy sweeps (CSV)" multiple onFiles={(f) => void load(f)} />
      {error && <p className="text-bad">{error}</p>}
      {source.healthyFiles.length > 0 && (
        <p className="flex items-center gap-2">
          <span className="flex-1 font-medium">{source.healthyFiles.length} healthy sweep(s) used</span>
          <button type="button" className="underline" onClick={() => change({ healthyFiles: [] })}>
            Remove
          </button>
        </p>
      )}
      {fingerprint && (
        <>
          <Row label="Misfit of the model" value={(100 * fingerprint.misfit_relative).toFixed(2)} unit="%" />
          <Warnings items={fingerprint.warnings} />
        </>
      )}
    </Section>
  );
}

async function readCurves(files: FileList | null): Promise<NamedCurve[]> {
  return Promise.all(
    [...(files ?? [])].map(async (file) => {
      try {
        return { name: file.name, curve: parseCurve(await file.text()) };
      } catch (e) {
        throw new Error(`${file.name}: ${(e as Error).message}`, { cause: e });
      }
    }),
  );
}

function FilePicker(props: { label: string; multiple?: boolean; onFiles: (files: FileList | null) => void }) {
  return (
    <label className="cursor-pointer rounded-sm border border-line px-3 py-1.5 text-center focus-within:outline-2 focus-within:outline-current-series">
      {props.label}
      <input
        type="file"
        accept=".csv,.txt,text/csv,text/plain"
        multiple={props.multiple}
        className="sr-only"
        onChange={(e) => {
          props.onFiles(e.target.files);
          e.target.value = ""; // the same file can be chosen again after a change
        }}
      />
    </label>
  );
}

function OptionalNumber(props: {
  label: string;
  unit: string;
  min: number;
  max: number;
  fallback: number;
  value: number | null;
  onChange: (value: number | null) => void;
}) {
  const { label, unit, min, max, fallback, value, onChange } = props;
  return (
    <>
      {value !== null && <NumberField {...{ label, unit, min, max, value, onChange }} />}
      <label className="flex items-center gap-2 text-muted">
        <input
          type="checkbox"
          checked={value === null}
          onChange={(e) => onChange(e.target.checked ? null : fallback)}
        />
        {label} not measured
      </label>
    </>
  );
}
