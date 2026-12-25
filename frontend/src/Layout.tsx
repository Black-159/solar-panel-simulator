/** The three columns every tab uses: inputs, charts, results. */
export function Columns(props: {
  inputs: React.ReactNode;
  results: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <main className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] lg:grid-cols-[300px_minmax(0,1fr)_300px]">
      <aside className="border-r border-line bg-surface lg:overflow-y-auto">{props.inputs}</aside>
      <div className="flex min-h-0 flex-col gap-3 p-3 lg:overflow-y-auto">{props.children}</div>
      <aside className="border-l border-line bg-surface lg:overflow-y-auto">{props.results}</aside>
    </main>
  );
}

export function ErrorNote({ children }: { children: React.ReactNode }) {
  return (
    <p role="alert" className="border border-bad bg-surface p-3 text-bad">
      {children}
    </p>
  );
}

export function Button(props: {
  onClick: () => void;
  children: React.ReactNode;
  disabled?: boolean;
  primary?: boolean;
}) {
  const look = props.primary
    ? "border-current-series bg-current-series font-semibold text-white"
    : "border-line";
  return (
    <button
      type="button"
      disabled={props.disabled}
      className={`rounded-sm border px-3 py-1.5 disabled:opacity-50 ${look}`}
      onClick={props.onClick}
    >
      {props.children}
    </button>
  );
}

/** A row of buttons of which exactly one is pressed. */
export function Choice<T extends string | number>(props: {
  label: string;
  options: { value: T; label: string; disabled?: boolean }[];
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className="flex rounded-sm border border-line" role="group" aria-label={props.label}>
      {props.options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={props.value === o.value}
          disabled={o.disabled}
          className="flex-1 px-1 py-1.5 disabled:opacity-50 aria-pressed:bg-current-series aria-pressed:font-semibold aria-pressed:text-white"
          onClick={() => props.onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
