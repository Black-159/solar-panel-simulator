import type { Config, Data, Layout } from "plotly.js";
import Plotly from "plotly.js-basic-dist-min";
import { useEffect, useRef } from "react";

export interface Marker {
  name: string;
  x: number;
  y: number;
  position: "top right" | "top left" | "bottom left" | "top center";
}

interface Props {
  title: string;
  yTitle: string;
  yUnit: string;
  color: "--current" | "--power";
  x: number[];
  y: number[];
  markers: Marker[];
  /** Axis limits of the panel at reference conditions, so a change in the curve is visible. */
  xMax: number;
  yMax: number;
  /** Zoom survives new operating conditions but resets when this changes. */
  zoomKey: string;
  theme: string;
}

const CONFIG: Partial<Config> = {
  displaylogo: false,
  scrollZoom: true,
  // Plotly 4 shows an upload-to-cloud button by default. This application stays local.
  plotlyServerURL: "",
  modeBarButtonsToRemove: ["sendChartToCloud", "select2d", "lasso2d", "autoScale2d"],
};

export function CurveChart(props: Props) {
  const { title, yTitle, yUnit, color, x, y, markers, xMax, yMax, zoomKey, theme } = props;
  const host = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!host.current) return;
    const css = getComputedStyle(document.documentElement);
    const token = (name: string) => css.getPropertyValue(name).trim();
    const axis = {
      gridcolor: token("--grid"),
      linecolor: token("--axis"),
      zeroline: false,
      showspikes: true,
      spikemode: "across" as const,
      spikesnap: "cursor" as const,
      spikethickness: 1,
      spikedash: "dot",
      spikecolor: token("--muted"),
      hoverformat: ".3f",
    };
    const data: Data[] = [
      {
        x,
        y,
        type: "scatter",
        mode: "lines",
        name: title,
        line: { color: token(color), width: 2 },
        hovertemplate: `%{x:.3f} V<br>%{y:.3f} ${yUnit}<extra></extra>`,
      },
      {
        x: markers.map((m) => m.x),
        y: markers.map((m) => m.y),
        text: markers.map((m) => m.name),
        // Plotly accepts one position per point; its type only knows the single value.
        textposition: markers.map((m) => m.position) as unknown as Marker["position"],
        type: "scatter",
        mode: "text+markers",
        cliponaxis: false,
        hoverinfo: "skip",
        textfont: { color: token("--ink"), size: 12 },
        marker: { color: token(color), size: 10, line: { color: token("--surface"), width: 2 } },
      },
    ];
    const layout: Partial<Layout> = {
      autosize: true,
      showlegend: false,
      margin: { l: 56, r: 24, t: 12, b: 44 },
      paper_bgcolor: token("--surface"),
      plot_bgcolor: token("--surface"),
      font: { family: 'system-ui, "Segoe UI", sans-serif', size: 12, color: token("--muted") },
      hovermode: "x",
      dragmode: "zoom",
      uirevision: zoomKey,
      xaxis: { ...axis, title: { text: "Voltage (V)" }, range: [0, xMax] },
      yaxis: { ...axis, title: { text: yTitle }, range: [0, yMax] },
      modebar: { bgcolor: "rgba(0,0,0,0)", color: token("--muted"), activecolor: token("--ink") },
    };
    void Plotly.react(host.current, data, layout, CONFIG);
  }, [title, yTitle, yUnit, color, x, y, markers, xMax, yMax, zoomKey, theme]);

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver(() => {
      // The observer can fire before the first draw or while hidden; Plotly rejects both.
      if (element.offsetWidth > 0 && element.classList.contains("js-plotly-plot")) {
        void Plotly.Plots.resize(element);
      }
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      Plotly.purge(element);
    };
  }, []);

  return (
    <figure className="flex min-h-72 flex-1 flex-col border border-line bg-surface">
      <figcaption className="px-4 pt-3 font-semibold">{title}</figcaption>
      <div ref={host} className="min-h-0 flex-1" role="img" aria-label={title} />
    </figure>
  );
}
