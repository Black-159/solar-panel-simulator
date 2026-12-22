import { useId, useState } from "react";

interface Props {
  label: string;
  unit?: React.ReactNode;
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  integer?: boolean;
  hideLabel?: boolean;
}

const show = (value: number) => String(Number(value.toPrecision(7)));

/**
 * Text input that only commits valid numbers. While typing, "1e-" or "" is kept as a draft and
 * marked invalid instead of being sent as 0 or NaN. A decimal comma is accepted.
 */
export function NumberField(props: Props) {
  const { label, unit, value, onChange, min = -Infinity, max = Infinity, integer } = props;
  const id = useId();
  const [draft, setDraft] = useState<string | null>(null);

  const parse = (text: string) => {
    const number = Number(text.trim().replace(",", "."));
    const valid =
      text.trim() !== "" &&
      Number.isFinite(number) &&
      number >= min &&
      number <= max &&
      (!integer || Number.isInteger(number));
    return valid ? number : null;
  };
  const invalid = draft !== null && parse(draft) === null;

  return (
    <div className="flex items-center gap-2">
      <label htmlFor={id} className={props.hideLabel ? "sr-only" : "flex-1 text-muted"}>
        {label}
      </label>
      <input
        id={id}
        type="text"
        inputMode="decimal"
        autoComplete="off"
        value={draft ?? show(value)}
        aria-invalid={invalid}
        title={invalid ? `Allowed: ${min} to ${max}` : undefined}
        onChange={(e) => {
          setDraft(e.target.value);
          const number = parse(e.target.value);
          if (number !== null) onChange(number);
        }}
        onBlur={() => setDraft(null)}
        className={`w-24 rounded-sm border bg-page px-2 py-1 text-right tabular-nums ${
          invalid ? "border-bad" : "border-line"
        }`}
      />
      <span className="w-14 text-muted">{unit}</span>
    </div>
  );
}
