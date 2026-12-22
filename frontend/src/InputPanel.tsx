import { useState } from "react";
import type { Datasheet, Parameters } from "./api";
import { NumberField } from "./NumberField";

export function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-b border-line p-4 last:border-b-0">
      <h2 className="mb-3 text-xs font-semibold tracking-wide text-muted uppercase">{title}</h2>
      <div className="flex flex-col gap-2">{children}</div>
    </section>
  );
}

interface ConditionProps {
  label: string;
  unit: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
}

export function Condition(props: ConditionProps) {
  const { label, unit, value, min, max, step, onChange } = props;
  return (
    <div>
      <NumberField {...{ label, unit, value, min, max, onChange }} />
      <input
        type="range"
        aria-label={`${label} slider`}
        className="mt-1 w-full"
        {...{ min, max, step, value }}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </div>
  );
}

/**
 * Datasheets print temperature coefficients in A/K, V/K or %/K. The unit is chosen explicitly
 * and the value is always stored in A/K or V/K.
 */
function Coefficient(props: {
  label: string;
  absoluteUnit: string;
  stcValue: number;
  value: number;
  max?: number;
  onChange: (value: number) => void;
}) {
  const { label, absoluteUnit, stcValue, value, max, onChange } = props;
  const [percent, setPercent] = useState(false);
  const factor = percent ? 100 / stcValue : 1;
  return (
    <NumberField
      label={label}
      value={value * factor}
      max={max}
      onChange={(shown) => onChange(shown / factor)}
      unit={
        <select
          aria-label={`${label} unit`}
          className="w-14 rounded-sm border border-line bg-page py-1"
          value={percent ? "percent" : "absolute"}
          onChange={(e) => setPercent(e.target.value === "percent")}
        >
          <option value="absolute">{absoluteUnit}</option>
          <option value="percent">%/K</option>
        </select>
      }
    />
  );
}

export function DatasheetForm(props: {
  sheet: Datasheet;
  onSheet: (sheet: Datasheet) => void;
  assumedN: number | null;
  onAssumedN: (n: number | null) => void;
}) {
  const { sheet, onSheet, assumedN, onAssumedN } = props;
  const field = (key: keyof Datasheet) => (value: number) => onSheet({ ...sheet, [key]: value });
  return (
    <>
      <NumberField label="Voc" unit="V" min={0} value={sheet.v_oc_v} onChange={field("v_oc_v")} />
      <NumberField label="Isc" unit="A" min={0} value={sheet.i_sc_a} onChange={field("i_sc_a")} />
      <NumberField label="Vmp" unit="V" min={0} value={sheet.v_mp_v} onChange={field("v_mp_v")} />
      <NumberField label="Imp" unit="A" min={0} value={sheet.i_mp_a} onChange={field("i_mp_a")} />
      <NumberField
        label="Cells in series"
        integer
        min={1}
        max={1000}
        value={sheet.cells_in_series}
        onChange={field("cells_in_series")}
      />
      <Coefficient
        label="α Isc"
        absoluteUnit="A/K"
        stcValue={sheet.i_sc_a}
        value={sheet.alpha_sc_a_per_k}
        onChange={field("alpha_sc_a_per_k")}
      />
      {assumedN === null && sheet.beta_voc_v_per_k !== null && (
        <Coefficient
          label="β Voc"
          absoluteUnit="V/K"
          stcValue={sheet.v_oc_v}
          value={sheet.beta_voc_v_per_k}
          max={0}
          onChange={field("beta_voc_v_per_k")}
        />
      )}
      <label className="flex items-center gap-2 text-muted">
        <input
          type="checkbox"
          checked={assumedN !== null}
          onChange={(e) => onAssumedN(e.target.checked ? 1.1 : null)}
        />
        β Voc unknown: assume an ideality factor
      </label>
      {assumedN !== null && (
        <NumberField
          label="n (assumed)"
          min={0.5}
          max={2}
          value={assumedN}
          onChange={onAssumedN}
        />
      )}
    </>
  );
}

export function ParameterForm(props: {
  parameters: Parameters;
  onChange: (parameters: Parameters) => void;
}) {
  const { parameters: p, onChange } = props;
  const field = (key: keyof Parameters) => (value: number) => onChange({ ...p, [key]: value });
  return (
    <>
      <p className="text-muted">Module-level values at reference conditions; n is per cell.</p>
      <NumberField label="Photocurrent IL" unit="A" min={0} max={100} value={p.photocurrent_a} onChange={field("photocurrent_a")} />
      <NumberField label="Saturation I0" unit="A" min={1e-30} max={1} value={p.saturation_current_a} onChange={field("saturation_current_a")} />
      <NumberField label="Series Rs" unit="Ω" min={0} max={1000} value={p.series_resistance_ohm} onChange={field("series_resistance_ohm")} />
      <NumberField label="Shunt Rsh" unit="Ω" min={1e-3} max={1e12} value={p.shunt_resistance_ohm} onChange={field("shunt_resistance_ohm")} />
      <NumberField label="Ideality n" min={0.1} max={5} value={p.ideality_factor} onChange={field("ideality_factor")} />
      <NumberField label="Cells in series" integer min={1} max={1000} value={p.cells_in_series} onChange={field("cells_in_series")} />
      <NumberField label="α Isc" unit="A/K" min={-1} max={1} value={p.alpha_sc_a_per_k} onChange={field("alpha_sc_a_per_k")} />
      <NumberField label="Ref. irradiance" unit="W/m²" min={1} max={2000} value={p.irradiance_ref_w_m2} onChange={field("irradiance_ref_w_m2")} />
      <NumberField label="Ref. cell temp." unit="°C" min={-40} max={100} value={p.t_cell_ref_c} onChange={field("t_cell_ref_c")} />
    </>
  );
}
