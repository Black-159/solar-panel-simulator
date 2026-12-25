import { useMemo } from "react";
import type { Curve, Diagnosis } from "./api";
import { CurveChart, type Line, type Marker } from "./CurveChart";
import type { Case } from "./DiagnosisTab";
import { dirtOnTop, FAULT_TEXT, severityText, UNEXPLAINED } from "./faultText";
import { Section } from "./InputPanel";
import { Headline, Row, Warnings } from "./ResultsPanel";

/** The points show at once; the model curves join them when the diagnosis is ready. */
export function DiagnosisCharts(props: { result: Diagnosis | null; curve: Curve; theme: string }) {
  const { result, curve, theme } = props;
  const measuredPower = useMemo(
    () => curve.voltage_v.map((v, k) => v * (curve.current_a[k] ?? 0)),
    [curve],
  );
  const lines = useMemo(() => {
    const pair = (quantity: "current_a" | "power_w", color: string): Line[] => {
      if (!result) return [];
      const { healthy_curve: healthy, best_curve: best, verdict } = result;
      const fitted: Line = {
        name: verdict === "healthy" ? "Healthy panel (model)" : "Best explanation (model)",
        x: best.voltage_v,
        y: best[quantity],
        color,
        kind: "main",
      };
      const reference: Line = {
        name: "Healthy panel (model)",
        x: healthy.voltage_v,
        y: healthy[quantity],
        color: "--muted",
        kind: "reference",
      };
      return verdict === "healthy" ? [fitted] : [reference, fitted];
    };
    return { iv: pair("current_a", "--current"), pv: pair("power_w", "--power") };
  }, [result]);
  const points = useMemo(
    () => ({
      iv: { name: "Measured", x: curve.voltage_v, y: curve.current_a },
      pv: { name: "Measured", x: curve.voltage_v, y: measuredPower },
    }),
    [curve, measuredPower],
  );
  const none = useMemo<Marker[]>(() => [], []);
  const top = (values: number[], model: number | undefined) =>
    1.12 * values.reduce((a, b) => Math.max(a, b), model ?? 0) || 1;
  const healthy = result?.healthy_curve;
  const shared = {
    xMax: top(curve.voltage_v, healthy?.v_oc_v),
    zoomKey: JSON.stringify([curve.voltage_v.length, curve.voltage_v[0], curve.current_a[0]]),
    theme,
    markers: none,
  };
  return (
    <>
      <CurveChart
        {...shared}
        title="I-V curve"
        yTitle="Current (A)"
        yUnit="A"
        color="--current"
        lines={lines.iv}
        points={points.iv}
        yMax={top(curve.current_a, healthy?.i_sc_a)}
      />
      <CurveChart
        {...shared}
        title="P-V curve"
        yTitle="Power (W)"
        yUnit="W"
        color="--power"
        lines={lines.pv}
        points={points.pv}
        yMax={top(measuredPower, healthy?.p_max_w)}
      />
    </>
  );
}

/** Smaller losses are never reported as a fault; the same limit as MIN_POWER_LOSS in the engine. */
const REPORTED_LOSS = 0.02;

const upTo = (limit: number, x: number, digits: number) =>
  x > limit ? `over ${limit}` : x.toFixed(digits);

export function Verdict({ result, input }: { result: Diagnosis; input: Case }) {
  const [best] = result.explanations;
  if (!best) return null;
  const { verdict, confidence, measured, warnings } = result;
  const { curve } = input;
  const groups = Math.max(input.bypass_diodes, 1);
  return (
    <>
      <Section title="Verdict">
        <p
          data-testid="verdict"
          className={`text-lg font-semibold ${verdict === "healthy" ? "text-good" : "text-bad"}`}
        >
          <span aria-hidden>{verdict === "healthy" ? "✓ " : verdict === "fault" ? "✕ " : "? "}</span>
          {verdict === "unexplained" ? "Unexplained" : FAULT_TEXT[best.name].title}
        </p>
        {verdict === "fault" && (
          <p className="font-medium">
            {severityText(best, groups)}
            {dirtOnTop(best) && <span className="block">{dirtOnTop(best)}</span>}
          </p>
        )}
        {verdict !== "unexplained" && <Row label="Confidence" value={confidence} />}
        {verdict === "fault" && (
          <Headline label="Power lost" value={(100 * best.power_loss).toFixed(1)} unit="%" />
        )}
        {verdict === "fault" && best.name === "bad_connection" && (
          <Row
            label="Heat in the bad spot at MPP"
            value={(best.severity * result.best_curve.i_mp_a ** 2).toFixed(1)}
            unit="W"
          />
        )}
        <p>{verdict === "unexplained" ? UNEXPLAINED : FAULT_TEXT[best.name].look}</p>
        <Warnings items={input.caution ? [input.caution, ...warnings] : warnings} />
      </Section>

      {input.truth && (
        <Section title="What it really was">
          <p>{input.truth}</p>
        </Section>
      )}

      <Section title="How well each explanation fits">
        <table className="w-full tabular-nums">
          <thead className="text-muted">
            <tr>
              <th className="text-left font-normal">Explanation</th>
              <th className="pl-3 text-right font-normal">Misfit</th>
              <th className="pl-3 text-right font-normal">Behind by</th>
            </tr>
          </thead>
          <tbody>
            {result.explanations.map((e) => {
              // Every fault can be made so small that it changes nothing. That is no rival.
              const harmless = e.name !== "healthy" && e.power_loss < REPORTED_LOSS;
              const behind = e === best ? "–" : harmless ? "no loss" : upTo(1000, e.score - best.score, 1);
              return (
                <tr key={e.name} className="border-t border-line">
                  <td className={`py-1 ${e === best ? "font-medium" : "text-muted"}`}>
                    {FAULT_TEXT[e.name].title}
                    {dirtOnTop(e) && ", with dirt"}
                  </td>
                  <td className="py-1 pl-3 text-right whitespace-nowrap">{upTo(100, e.misfit, 2)}</td>
                  <td className="py-1 pl-3 text-right whitespace-nowrap">{behind}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="text-muted">
          Misfit 1 is as close as the model gets to a real panel; above 3 nothing is accepted. “No loss”
          means the fault fits only if it is too small to cost {100 * REPORTED_LOSS} % of the power. The
          best one leads clearly when the next is more than 10 behind.
        </p>
      </Section>

      <Section title="Light and temperature">
        <Row
          label="Irradiance, reading"
          value={curve.irradiance_w_m2 === null ? "none" : curve.irradiance_w_m2.toFixed(0)}
          unit={curve.irradiance_w_m2 === null ? "" : "W/m²"}
        />
        <Row label="Irradiance that fits" value={best.irradiance_w_m2.toFixed(0)} unit="W/m²" />
        <Row
          label="Temperature, reading"
          value={curve.t_cell_c === null ? "none" : curve.t_cell_c.toFixed(1)}
          unit={curve.t_cell_c === null ? "" : "°C"}
        />
        <Row label="Temperature that fits" value={best.t_cell_c.toFixed(1)} unit="°C" />
      </Section>

      {measured && (
        <Section title="From the points alone">
          <Row label="Pmax" value={measured.p_max_w.toFixed(2)} unit="W" />
          <Row label="Voc" value={measured.v_oc_v.toFixed(2)} unit="V" />
          <Row label="Isc" value={measured.i_sc_a.toFixed(3)} unit="A" />
          <Row label="Fill factor" value={(100 * measured.fill_factor).toFixed(1)} unit="%" />
        </Section>
      )}
    </>
  );
}
