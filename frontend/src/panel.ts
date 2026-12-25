import { useState } from "react";
import { type Datasheet, type Fit, type Parameters, type PvModule, useApi } from "./api";

/** The panel all three tabs work on: a datasheet from the list, or edited values. */
export function usePanel(modules: PvModule[], first: PvModule) {
  const [module, setModule] = useState(first);
  const [sheet, setSheet] = useState<Datasheet>(first.datasheet);
  const [area, setArea] = useState<number | null>(first.area_m2);
  const [assumedN, setAssumedN] = useState<number | null>(null);
  // null = parameters come from the datasheet fit; otherwise they are edited by hand
  const [manual, setManual] = useState<Parameters | null>(null);

  const fit = useApi<Fit>("/api/fit", {
    datasheet: assumedN === null ? sheet : { ...sheet, beta_voc_v_per_k: null },
    assumed_ideality_factor: assumedN,
  });

  const choose = (id: string) => {
    const next = modules.find((m) => m.id === id);
    if (!next) return;
    setModule(next);
    setSheet(next.datasheet);
    setArea(next.area_m2);
    setAssumedN(null);
    setManual(null);
  };

  return {
    modules, module, sheet, setSheet, area, setArea, assumedN, setAssumedN, manual, setManual,
    choose,
    fit: fit.data,
    error: manual ? null : fit.error,
    parameters: manual ?? fit.data?.parameters ?? null,
    edited: manual !== null || assumedN !== null || sheet !== module.datasheet,
    name: `${module.manufacturer} ${module.model}`,
  };
}

export type Panel = ReturnType<typeof usePanel>;
