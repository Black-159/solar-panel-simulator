import { useEffect, useState } from "react";

export interface Datasheet {
  v_oc_v: number;
  i_sc_a: number;
  v_mp_v: number;
  i_mp_a: number;
  cells_in_series: number;
  alpha_sc_a_per_k: number;
  beta_voc_v_per_k: number | null;
}

export interface PvModule {
  id: string;
  manufacturer: string;
  model: string;
  technology: string;
  area_m2: number;
  source_url: string;
  source_note: string;
  datasheet: Datasheet;
}

export interface Parameters {
  photocurrent_a: number;
  saturation_current_a: number;
  series_resistance_ohm: number;
  shunt_resistance_ohm: number;
  ideality_factor: number;
  cells_in_series: number;
  alpha_sc_a_per_k: number;
  irradiance_ref_w_m2: number;
  t_cell_ref_c: number;
}

export interface Fit {
  parameters: Parameters;
  ideality_source: "beta_voc" | "assumed";
  converged: boolean;
  max_relative_residual: number;
  implied_beta_voc_v_per_k: number;
  warnings: string[];
}

export interface Solve {
  converged: boolean;
  iterations: number;
  residual: number;
  residual_unit: string;
}

export interface Simulation {
  irradiance_w_m2: number;
  t_cell_c: number;
  v_oc_v: number;
  i_sc_a: number;
  v_mp_v: number;
  i_mp_a: number;
  p_max_w: number;
  fill_factor: number | null;
  efficiency: number | null;
  voltage_v: number[];
  current_a: number[];
  power_w: number[];
  converged: boolean;
  max_curve_residual_a: number;
  solves: Record<string, Solve>;
  warnings: string[];
}

export interface PanelCurve {
  v_oc_v: number;
  i_sc_a: number;
  v_mp_v: number;
  i_mp_a: number;
  p_max_w: number;
  fill_factor: number | null;
  voltage_v: number[];
  current_a: number[];
  power_w: number[];
}

export interface Fault {
  series_ohm: number;
  leak_ohm: number | null;
  dirt: number;
  shade: { fraction: number; groups: number; cells: number } | null;
  shorted_groups: number;
}

export interface Peak {
  v_v: number;
  i_a: number;
  p_w: number;
  bypassed_groups: number;
}

export interface HotCell {
  reverse_voltage_v: number;
  power_w: number;
}

export interface FaultSimulation {
  healthy: PanelCurve;
  faulty: PanelCurve;
  power_loss: number | null;
  peaks: Peak[];
  tracker_stops_at: Peak | null;
  hot_cell_at_mpp: HotCell | null;
  hot_cell_worst: HotCell | null;
  converged: boolean;
  warnings: string[];
}

export interface Curve {
  voltage_v: number[];
  current_a: number[];
  irradiance_w_m2: number | null;
  t_cell_c: number | null;
}

export type FaultName =
  | "healthy"
  | "bad_connection"
  | "leakage"
  | "dirt"
  | "shade"
  | "shorted_group";

export interface Explanation {
  name: FaultName;
  fault: Fault;
  severity: number;
  severity_error: number;
  /** Error of fault.dirt when dirt comes on top of another fault. */
  dirt_error: number;
  power_loss: number;
  misfit: number;
  score: number;
  irradiance_w_m2: number;
  t_cell_c: number;
}

export interface Diagnosis {
  verdict: "healthy" | "fault" | "unexplained";
  confidence: "high" | "medium" | "low";
  explanations: Explanation[];
  measured: { v_oc_v: number; i_sc_a: number; p_max_w: number; fill_factor: number } | null;
  healthy_curve: PanelCurve;
  best_curve: PanelCurve;
  warnings: string[];
}

export interface Fingerprint {
  parameters: Parameters;
  misfit_relative: number;
  irradiance_ratio: number;
  warnings: string[];
}

export interface SampleSet {
  id: string;
  panel: string;
  bypass_diodes: number;
  credit: string;
  doi: string;
  licence: string;
  parameters: Parameters;
  samples: { id: string; truth: FaultName; severity: number | null; curve: Curve }[];
}

export async function post<T>(path: string, body: object): Promise<T> {
  return request<T>(path, JSON.stringify(body), new AbortController().signal);
}

async function request<T>(path: string, body: string | undefined, signal: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(
      path,
      body === undefined
        ? { signal }
        : { method: "POST", headers: { "Content-Type": "application/json" }, body, signal },
    );
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error("The simulation server does not answer. Is start.ps1 still running?", {
      cause: error,
    });
  }
  const payload: unknown = await response.json().catch(() => null);
  if (response.ok) return payload as T;
  throw new Error(describeError(payload) ?? `Server error ${response.status}`);
}

/** The engine sends a sentence; request validation sends a list of field errors. */
function describeError(payload: unknown): string | null {
  const detail = (payload as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (!Array.isArray(detail)) return null;
  return (detail as { loc: (string | number)[]; msg: string }[])
    .map((e) => `${e.loc.at(-1)}: ${e.msg}`)
    .join("; ");
}

export interface ApiState<T> {
  data: T | null;
  error: string | null;
  /** The data belongs to an earlier request; the answer to this one is still on its way. */
  pending: boolean;
}

/**
 * Latest request wins: a slow answer for an old slider position is aborted, never drawn.
 * While a request is pending the previous data stays; after an error it is cleared, so the
 * screen cannot show numbers that do not belong to the inputs. Pass null to skip.
 */
export function useApi<T>(path: string, body: object | null | undefined): ApiState<T> {
  const key = body === undefined ? "" : JSON.stringify(body);
  const [state, setState] = useState<{ data: T | null; error: string | null; key: string | null }>({
    data: null,
    error: null,
    key: null,
  });
  useEffect(() => {
    if (key === "null") return;
    const controller = new AbortController();
    request<T>(path, key === "" ? undefined : key, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data, error: null, key });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ data: null, error: (error as Error).message, key });
      },
    );
    return () => controller.abort();
  }, [path, key]);
  if (key === "null") return { data: null, error: null, pending: false };
  return { data: state.data, error: state.error, pending: state.key !== key };
}
