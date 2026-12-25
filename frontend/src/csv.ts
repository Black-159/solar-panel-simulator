import type { Curve } from "./api";

/**
 * Reads one measured curve. The format, also written by this app and meant for the device:
 *
 *     # irradiance_w_m2 = 850
 *     # t_cell_c = 47.5
 *     voltage_v,current_a
 *     0.41,1.052
 *
 * Comments and header are optional. Semicolon or tab files with a decimal comma work too, because
 * that is what Excel writes in many countries.
 */
export function parseCurve(text: string): Curve {
  const curve: Curve = { voltage_v: [], current_a: [], irradiance_w_m2: null, t_cell_c: null };
  let columns: [number, number] = [0, 1];
  text
    .replace(/^\uFEFF/, "")
    .split(/\r?\n/)
    .forEach((raw, k) => {
      const line = raw.trim();
      if (line === "") return;
      if (line.startsWith("#")) {
        const note = /^#\s*(\w+)\s*[=:]\s*(\S+)/.exec(line);
        const value = number(note?.[2] ?? "");
        if (value !== null && note?.[1] === "irradiance_w_m2") curve.irradiance_w_m2 = value;
        if (value !== null && note?.[1] === "t_cell_c") curve.t_cell_c = value;
        return;
      }
      const cells = split(line);
      const v = number(cells[columns[0]] ?? "");
      const i = number(cells[columns[1]] ?? "");
      if (v !== null && i !== null) {
        curve.voltage_v.push(v);
        curve.current_a.push(i);
      } else if (curve.voltage_v.length === 0 && cells.every((c) => number(c) === null)) {
        columns = findColumns(cells);
      } else {
        throw new Error(`Line ${k + 1} has no voltage and current: "${line.slice(0, 40)}"`);
      }
    });
  if (curve.voltage_v.length < 10) throw new Error("The file needs at least 10 rows of numbers.");
  return curve;
}

function split(line: string): string[] {
  const separator = line.includes(";") ? ";" : line.includes("\t") ? "\t" : ",";
  return line.split(separator).map((c) => c.trim().replace(/^"(.*)"$/, "$1"));
}

function number(cell: string): number | null {
  if (cell === "") return null;
  const value = Number(cell.replace(",", "."));
  return Number.isFinite(value) ? value : null;
}

function findColumns(header: string[]): [number, number] {
  const find = (pattern: RegExp, fallback: number) => {
    const k = header.findIndex((name) => pattern.test(name));
    return k < 0 ? fallback : k;
  };
  return [find(/^(v|u|volt|gerilim)/i, 0), find(/^(i|a$|amp|current|ak[ıi]m)/i, 1)];
}

export function curveToCsv(curve: Curve): string {
  const lines = [];
  if (curve.irradiance_w_m2 !== null) lines.push(`# irradiance_w_m2 = ${curve.irradiance_w_m2}`);
  if (curve.t_cell_c !== null) lines.push(`# t_cell_c = ${curve.t_cell_c}`);
  lines.push("voltage_v,current_a");
  curve.voltage_v.forEach((v, k) => lines.push(`${v},${curve.current_a[k] ?? ""}`));
  return lines.join("\n") + "\n";
}

export interface ExportedCurve {
  name: string;
  irradiance_w_m2: number;
  t_cell_c: number;
  voltage_v: number[];
  current_a: number[];
  power_w: number[];
}

/** Simulated curves below each other, one row per point. */
export function curvesToCsv(curves: ExportedCurve[]): string {
  const rows = curves.flatMap((c) =>
    c.voltage_v.map((v, k) =>
      [`"${c.name.replaceAll('"', "'")}"`, c.irradiance_w_m2, c.t_cell_c, v, c.current_a[k], c.power_w[k]].join(","),
    ),
  );
  return ["curve,irradiance_w_m2,t_cell_c,voltage_v,current_a,power_w", ...rows].join("\n") + "\n";
}

export function download(name: string, text: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  link.download = name;
  link.click();
  URL.revokeObjectURL(link.href);
}
