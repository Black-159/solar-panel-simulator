import assert from "node:assert/strict";
import { test } from "node:test";
import { curvesToCsv, curveToCsv, parseCurve } from "./csv.ts";

const rows = (separator: string, decimal: string) =>
  Array.from({ length: 12 }, (_, k) =>
    [`${k}.5`, `${1 - k / 20}`].map((x) => x.replace(".", decimal)).join(separator),
  ).join("\n");

test("reads the format it writes", () => {
  const curve = {
    voltage_v: Array.from({ length: 10 }, (_, k) => k / 3),
    current_a: Array.from({ length: 10 }, (_, k) => 1 - k / 100),
    irradiance_w_m2: 850.5,
    t_cell_c: -3,
  };
  assert.deepEqual(parseCurve(curveToCsv(curve)), curve);
});

test("works without header and comments", () => {
  const curve = parseCurve(rows(",", "."));
  assert.equal(curve.voltage_v[1], 1.5);
  assert.equal(curve.current_a[1], 0.95);
  assert.equal(curve.irradiance_w_m2, null);
});

test("reads semicolons with a decimal comma, a byte order mark and Windows line ends", () => {
  const text = `\uFEFFGerilim (V);Akım (A)\r\n${rows(";", ",").replaceAll("\n", "\r\n")}\r\n`;
  assert.deepEqual(parseCurve(text).voltage_v.slice(0, 2), [0.5, 1.5]);
});

test("finds the columns by name", () => {
  const body = Array.from({ length: 10 }, (_, k) => `${k},${2 - k / 10},${k + 100}`).join("\n");
  const curve = parseCurve(`time_s,current_a,voltage_v\n${body}`);
  assert.equal(curve.voltage_v[0], 100);
  assert.equal(curve.current_a[0], 2);
});

test("names the line that cannot be read", () => {
  assert.throws(() => parseCurve(`${rows(",", ".")}\n3.2,abc`), /Line 13/);
  assert.throws(() => parseCurve("1,2\n3,4"), /at least 10 rows/);
  assert.throws(() => parseCurve(""), /at least 10 rows/);
});

test("exports one row per point with the curve name", () => {
  const curve = { name: 'KC200GT "A"', irradiance_w_m2: 1000, t_cell_c: 25, voltage_v: [0, 1], current_a: [8, 7], power_w: [0, 7] };
  assert.deepEqual(curvesToCsv([curve]).trimEnd().split("\n"), [
    "curve,irradiance_w_m2,t_cell_c,voltage_v,current_a,power_w",
    `"KC200GT 'A'",1000,25,0,8,0`,
    `"KC200GT 'A'",1000,25,1,7,7`,
  ]);
});
