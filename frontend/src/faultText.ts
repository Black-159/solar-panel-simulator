import type { Explanation, Fault, FaultName } from "./api";

/** Everything the interface says about a fault, in one place. */
export const FAULT_TEXT: Record<FaultName, { title: string; shape: string; look: string }> = {
  healthy: {
    title: "Healthy",
    shape: "Nothing changes.",
    look: "No fault that costs 2 % of the power or more.",
  },
  bad_connection: {
    title: "Bad connection",
    shape: "The steep right side leans to the left. Voc and Isc stay where they are.",
    look: "Check connectors, solder joints, the junction box and the cable. The current still flows through the bad spot and heats it.",
  },
  leakage: {
    title: "Leakage",
    shape: "The flat top slopes down. Voc and Isc hardly move.",
    look: "Current finds a way around the cells: damaged cell edges, moisture, ageing. Compare the panel at low light, where a leak hurts most.",
  },
  dirt: {
    title: "Less light everywhere",
    shape: "The whole curve moves down and keeps its shape.",
    look: "Clean the glass and measure again. A dirty or tilted irradiance sensor looks the same, so clean that too.",
  },
  shade: {
    title: "Shade or a broken cell",
    shape: "A step: the shaded cells limit the current until a bypass diode takes over.",
    look: "Look for leaves, droppings or a shadow. If nothing covers the panel, a cracked cell gives the same curve.",
  },
  shorted_group: {
    title: "Cell group without voltage",
    shape: "The curve is cut off on the right by one group. Isc stays.",
    look: "A bypass diode has probably failed as a short circuit, or a ribbon to one group is broken.",
  },
};

export const UNEXPLAINED =
  "No fault explains this curve, not even together with dirt. The light may have changed during the sweep, so measure again. Two other faults at once also end up here.";

const percent = (x: number) => (100 * x).toFixed(0);

/** Value and one-sigma error, with as many decimals as two digits of the error need. */
function withError(value: number, error: number, most = 3): string {
  const needed = error > 0 ? 1 - Math.floor(Math.log10(error)) : most;
  const digits = Math.min(Math.max(needed, 0), most);
  return `${value.toFixed(digits)} ± ${error.toFixed(digits)}`;
}

/** The size of a found fault with its uncertainty, in words. */
export function severityText(e: Explanation, groups: number): string {
  const { severity: s, severity_error: error } = e;
  switch (e.name) {
    case "bad_connection":
      return `${withError(s, error)} Ω extra in series`;
    case "leakage":
      return `${withError(s, error)} Ω across the panel`;
    case "dirt":
      return `${withError(100 * s, 100 * error, 1)} % of the light missing`;
    case "shade":
      return `${withError(100 * s, 100 * error, 1)} % of the light missing on a cell, in ${e.fault.shade?.groups ?? 1} of ${groups} groups`;
    case "shorted_group":
      return `${s} of ${groups} groups`;
    case "healthy":
      return "";
  }
}

/** Dirt found together with another fault. */
export function dirtOnTop(e: Explanation): string | null {
  if (e.name === "dirt" || e.fault.dirt === 0) return null;
  return `and ${withError(100 * e.fault.dirt, 100 * e.dirt_error, 1)} % less light on the whole panel`;
}

/** What is wrong with the simulated panel, for comparison with what the diagnosis says. */
export function describeFault(f: Fault): string {
  const parts = [
    f.shade && f.shade.fraction > 0
      ? `${percent(f.shade.fraction)} % shade on ${f.shade.cells} cell(s) in ${f.shade.groups} group(s)`
      : null,
    f.series_ohm > 0 ? `${f.series_ohm} Ω extra in series` : null,
    f.leak_ohm !== null ? `a leak of ${f.leak_ohm} Ω` : null,
    f.dirt > 0 ? `${percent(f.dirt)} % less light everywhere` : null,
    f.shorted_groups > 0 ? `${f.shorted_groups} shorted group(s)` : null,
  ].filter((p) => p !== null);
  return parts.length > 0 ? parts.join(", ") : "no fault";
}
