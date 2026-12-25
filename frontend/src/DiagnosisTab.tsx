import { useMemo } from "react";
import {
  type Curve,
  type Diagnosis,
  type FaultName,
  type Fingerprint,
  type Parameters,
  type SampleSet,
  useApi,
} from "./api";
import { FileInputs, HealthyInputs, RealInputs, VirtualInputs } from "./DiagnosisInputs";
import { DiagnosisCharts, Verdict } from "./DiagnosisResults";
import type { Lab } from "./FaultLab";
import { describeFault } from "./faultText";
import { Section } from "./InputPanel";
import { Choice, Columns, ErrorNote } from "./Layout";
import type { Panel } from "./panel";

export interface NamedCurve {
  name: string;
  curve: Curve;
}

/** Where the curve comes from, and what is known about the healthy panel. */
export interface Source {
  kind: "real" | "file" | "virtual";
  sample: string | null; // null = the first one
  seed: number; // of the virtual sweep
  file: NamedCurve | null;
  healthyFiles: NamedCurve[];
  bypass_diodes: number;
  sensors: { irradiance_error: number; temperature_error_k: number };
}

export const FIRST_SOURCE: Source = {
  kind: "real",
  sample: null,
  seed: 1,
  file: null,
  healthyFiles: [],
  bypass_diodes: 3,
  sensors: { irradiance_error: 0.02, temperature_error_k: 2 },
};

interface Props {
  panel: Panel;
  lab: Lab;
  source: Source;
  setSource: (source: Source) => void;
  theme: string;
}

/** One curve ready to be judged, whatever it came from. */
export interface Case {
  curve: Curve;
  parameters: Parameters;
  bypass_diodes: number;
  sensors: Source["sensors"];
  truth: string | null;
  /** Something about the inputs that limits what the verdict means. */
  caution?: string;
}

export function DiagnosisTab({ panel, lab, source, setSource, theme }: Props) {
  const change = (next: Partial<Source>) => setSource({ ...source, ...next });
  const real = useRealCase(source);
  const virtual = useVirtualCase(source, panel, lab);
  const own = useOwnCase(source, panel);
  const { data: input, error: inputError } = { real, virtual, file: own }[source.kind];

  const answer = useApi<Diagnosis>(
    "/api/diagnose",
    input && {
      parameters: input.parameters,
      bypass_diodes: input.bypass_diodes,
      curve: input.curve,
      sensors: input.sensors,
    },
  );
  const error = inputError ?? answer.error;
  // An answer to the previous curve must not stand next to the new one.
  const result = error || answer.pending ? null : answer.data;

  return (
    <Columns
      inputs={
        <>
          <Section title="Measured curve">
            <Choice
              label="Source of the curve"
              value={source.kind}
              options={[
                { value: "real", label: "Real panels" },
                { value: "file", label: "My file" },
                { value: "virtual", label: "Virtual" },
              ]}
              onChange={(kind) => change({ kind })}
            />
            {source.kind === "real" && <RealInputs {...{ source, change }} sets={real.sets} />}
            {source.kind === "virtual" && (
              <VirtualInputs {...{ change, source, panel, lab }} curve={virtual.data?.curve ?? null} />
            )}
            {source.kind === "file" && <FileInputs {...{ source, change }} />}
          </Section>
          {source.kind === "file" && (
            <HealthyInputs {...{ source, change, panel }} fingerprint={own.fingerprint} />
          )}
        </>
      }
      results={
        input &&
        (result ? (
          <Verdict result={result} input={input} />
        ) : (
          !error && (
            <Section title="Verdict">
              <p role="status" className="text-muted">
                Trying every explanation on this curve…
              </p>
            </Section>
          )
        ))
      }
    >
      {error && <ErrorNote>No result: {error}</ErrorNote>}
      {input ? (
        <DiagnosisCharts result={result} curve={input.curve} theme={theme} />
      ) : (
        !error && (
          <p role="status" className="p-3 text-muted">
            {source.kind === "file" && !source.file
              ? "Choose a CSV file with the voltage and current of one sweep."
              : "Loading…"}
          </p>
        )
      )}
    </Columns>
  );
}

function useRealCase(source: Source) {
  const sets = useApi<SampleSet[]>(
    "/api/samples",
    // The first answer takes a moment: the server fits the healthy curves of both panels.
    source.kind === "real" ? undefined : null,
  );
  const data = useMemo((): Case | null => {
    for (const set of sets.data ?? []) {
      const sample = set.samples.find((s) => source.sample === null || s.id === source.sample);
      if (sample) {
        return {
          curve: sample.curve,
          parameters: set.parameters,
          bypass_diodes: set.bypass_diodes,
          sensors: FIRST_SOURCE.sensors,
          truth: truthText(sample.truth, sample.severity),
        };
      }
    }
    return null;
  }, [sets.data, source.sample]);
  return { data, error: sets.error, sets: sets.data ?? [] };
}

function truthText(truth: FaultName, severity: number | null): string {
  if (truth === "healthy") return "The authors changed nothing on this panel.";
  if (truth === "bad_connection") return `The authors put a ${severity} Ω resistor in series.`;
  return "Measured under mismatched conditions (partial shade). The authors did not publish how much light was missing.";
}

function useVirtualCase(source: Source, panel: Panel, lab: Lab) {
  const { parameters } = panel;
  const sweep = useApi<Curve>(
    "/api/measure",
    source.kind === "virtual" ? parameters && { parameters, ...lab, seed: source.seed } : null,
  );
  const curve = sweep.pending ? null : sweep.data;
  const data = useMemo(
    (): Case | null =>
      curve &&
      parameters && {
        curve,
        parameters,
        bypass_diodes: lab.bypass_diodes,
        sensors: FIRST_SOURCE.sensors,
        truth: `The simulated panel has: ${describeFault(lab.fault)}.`,
      },
    [curve, parameters, lab],
  );
  return { data, error: panel.error ?? sweep.error };
}

const DATASHEET_ONLY =
  "Compared with the datasheet, not with your healthy panel. The tolerance of the label and the resistance of your cables look like faults too.";

function useOwnCase(source: Source, panel: Panel) {
  const { file, healthyFiles, sensors, bypass_diodes } = source;
  const fingerprint = useApi<Fingerprint>(
    "/api/fingerprint",
    source.kind === "file" && healthyFiles.length > 0
      ? panel.parameters && {
          parameters: panel.parameters,
          curves: healthyFiles.map((f) => f.curve),
          sensors,
        }
      : null,
  );
  const mark = fingerprint.pending ? null : fingerprint.data;
  const parameters = healthyFiles.length > 0 ? (mark?.parameters ?? null) : panel.parameters;
  const data = useMemo(
    (): Case | null =>
      file &&
      parameters && {
        curve: file.curve,
        parameters,
        bypass_diodes,
        sensors,
        truth: null,
        caution: healthyFiles.length === 0 ? DATASHEET_ONLY : undefined,
      },
    [file, parameters, bypass_diodes, sensors, healthyFiles.length],
  );
  return { data, error: panel.error ?? fingerprint.error, fingerprint: mark };
}
