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
}

/**
 * Latest request wins: a slow answer for an old slider position is aborted, never drawn.
 * While a request is pending the previous data stays; after an error it is cleared, so the
 * screen cannot show numbers that do not belong to the inputs. Pass null to skip.
 */
export function useApi<T>(path: string, body: object | null | undefined): ApiState<T> {
  const key = body === undefined ? undefined : JSON.stringify(body);
  const [state, setState] = useState<ApiState<T>>({ data: null, error: null });
  useEffect(() => {
    if (key === "null") return;
    const controller = new AbortController();
    request<T>(path, key, controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data, error: null });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setState({ data: null, error: (error as Error).message });
      },
    );
    return () => controller.abort();
  }, [path, key]);
  return key === "null" ? { data: null, error: null } : state;
}
