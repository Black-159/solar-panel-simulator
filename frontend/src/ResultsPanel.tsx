import type { Fit, Simulation } from "./api";
import { Section } from "./InputPanel";

function Row({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="flex-1 text-muted">{label}</span>
      <span className="font-medium tabular-nums">{value}</span>
      <span className="w-8 text-muted">{unit}</span>
    </div>
  );
}

export function Warnings({ items }: { items: string[] }) {
  return items.map((text) => (
    <p key={text} role="status" className="border-l-2 border-power-series pl-2">
      <span aria-hidden>⚠ </span>
      {text}
    </p>
  ));
}

const percent = (value: number | null) =>
  value === null ? "undefined" : (value * 100).toFixed(2);

const SOLVE_NAMES: Record<string, string> = { v_oc: "Voc", i_sc: "Isc", mpp: "MPP" };

export function ResultsPanel({ result, areaKnown }: { result: Simulation; areaKnown: boolean }) {
  return (
    <>
      <Section title="Results">
        <p className="text-muted">
          At {result.irradiance_w_m2} W/m² and {result.t_cell_c} °C cell temperature
        </p>
        <div className="flex items-baseline gap-2">
          <span className="flex-1 text-muted">Pmax</span>
          <span className="text-2xl font-semibold" data-testid="pmax">
            {result.p_max_w.toFixed(2)}
          </span>
          <span className="w-8 text-muted">W</span>
        </div>
        <Row label="Voc" value={result.v_oc_v.toFixed(3)} unit="V" />
        <Row label="Isc" value={result.i_sc_a.toFixed(3)} unit="A" />
        <Row label="Vmp" value={result.v_mp_v.toFixed(3)} unit="V" />
        <Row label="Imp" value={result.i_mp_a.toFixed(3)} unit="A" />
        <Row
          label="Fill factor"
          value={percent(result.fill_factor)}
          unit={result.fill_factor === null ? "" : "%"}
        />
        <Row
          label="Efficiency (gross area)"
          value={areaKnown ? percent(result.efficiency) : "no area"}
          unit={result.efficiency === null ? "" : "%"}
        />
        <Warnings items={result.warnings} />
      </Section>
      <Section title="Solver">
        <p className={result.converged ? "" : "font-semibold text-bad"}>
          {result.converged ? "✓ Converged" : "✕ Not converged"}
        </p>
        {Object.entries(result.solves).map(([name, solve]) => (
          <Row
            key={name}
            label={`${SOLVE_NAMES[name] ?? name}: ${solve.iterations} iterations`}
            value={Math.abs(solve.residual).toExponential(1)}
            unit={solve.residual_unit}
          />
        ))}
        <Row label="Worst curve residual" value={result.max_curve_residual_a.toExponential(1)} unit="A" />
      </Section>
    </>
  );
}

export function FitPanel({ fit }: { fit: Fit }) {
  const p = fit.parameters;
  return (
    <Section title="Parameter fit">
      <p className={fit.converged ? "" : "font-semibold text-bad"}>
        {fit.converged ? "✓ Datasheet reproduced at STC" : "✕ Fit did not converge"}
      </p>
      <Row label="Photocurrent IL" value={p.photocurrent_a.toFixed(4)} unit="A" />
      <Row label="Saturation I0" value={p.saturation_current_a.toExponential(3)} unit="A" />
      <Row label="Series Rs" value={p.series_resistance_ohm.toFixed(4)} unit="Ω" />
      <Row label="Shunt Rsh" value={p.shunt_resistance_ohm.toFixed(1)} unit="Ω" />
      <Row
        label={fit.ideality_source === "assumed" ? "Ideality n (ASSUMED)" : "Ideality n (from β Voc)"}
        value={p.ideality_factor.toFixed(4)}
      />
      {fit.ideality_source === "assumed" && (
        <Row label="β Voc this implies" value={fit.implied_beta_voc_v_per_k.toFixed(4)} unit="V/K" />
      )}
      <Row label="Worst relative residual" value={fit.max_relative_residual.toExponential(1)} />
      <Warnings items={fit.warnings} />
    </Section>
  );
}
