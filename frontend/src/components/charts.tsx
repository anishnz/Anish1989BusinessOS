/**
 * Small inline-SVG charts for the FarmConnect dashboards (task F.8a). No chart library.
 *
 * Rules (dataviz skill): one y axis; colours by role from CSS tokens (--viz-1..3, light and dark validated); thin marks with
 * 4 px rounded data ends on the baseline and a 2 px gap between neighbouring bars; 2 px lines; a legend for 2+ series and direct
 * labels where they fit; hover/focus tooltips; every chart has "Show as a table". Text uses text tokens, never the series colour.
 */
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { labelEvery, niceTicks } from "../farmconnect";

export interface Series {
  name: string;
  values: number[];
  /** Categorical slot 1–3 (fixed order: never cycled). */
  slot: 1 | 2 | 3;
}

type Fmt = (n: number) => string;
const plain: Fmt = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, ""));
const colour = (slot: number) => `var(--viz-${slot})`;

/** Width of the chart's box, kept up to date (jsdom and first paint get a sensible default). */
function useWidth(fallback = 600) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => { if (el.clientWidth > 0) setWidth(el.clientWidth); };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return { ref, width };
}

function Legend({ series, line = false }: { series: Series[]; line?: boolean }) {
  if (series.length < 2) return null;
  return (
    <ul className="viz-legend">
      {series.map((s) => (
        <li key={s.name}><span className={`viz-swatch${line ? " line" : ""}`} style={{ background: colour(s.slot) }} aria-hidden="true" />{s.name}</li>
      ))}
    </ul>
  );
}

function DataTable({ labels, series, format }: { labels: string[]; series: Series[]; format: Fmt }) {
  return (
    <details className="viz-table">
      <summary className="muted small">Show as a table</summary>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Week</th>{series.map((s) => <th key={s.name} className="num">{s.name}</th>)}</tr></thead>
          <tbody>
            {labels.map((l, i) => (
              <tr key={`${l}-${i}`}><td>{l}</td>{series.map((s) => <td key={s.name} className="num">{format(s.values[i] ?? 0)}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function Tooltip({ x, width, label, rows, format }: { x: number; width: number; label: string; rows: { name: string; value: number; slot: number }[]; format: Fmt }) {
  const left = Math.min(Math.max(x, 70), Math.max(70, width - 70));
  return (
    <div className="viz-tip" style={{ left }} role="status">
      <strong>{label}</strong>
      {rows.map((r) => (
        <div key={r.name} className="row-v"><span className="viz-swatch" style={{ background: colour(r.slot) }} aria-hidden="true" />{r.name}: <strong>{format(r.value)}</strong></div>
      ))}
    </div>
  );
}

/** Rounded top on a bar that stands on the baseline (radius shrinks for short bars). */
function barPath(x: number, base: number, w: number, h: number, rounded: boolean): string {
  if (h <= 0) return "";
  const y = base - h;
  const r = rounded ? Math.min(4, h, w / 2) : 0;
  return `M${x},${base} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${base} Z`;
}

interface PlotProps {
  title: string;
  desc: string;
  labels: string[];
  format?: Fmt;
  height?: number;
}

/**
 * Columns per week: grouped (side by side) or stacked. An optional `line` series (same unit, same axis) is drawn on top,
 * for example seats booked over seats offered.
 */
export function ColumnChart({ title, desc, labels, series, line, stacked = false, format = plain, height = 220 }: PlotProps & { series: Series[]; line?: Series; stacked?: boolean }) {
  const { ref, width } = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const n = labels.length;
  const all = line ? [...series, line] : series;
  const maxCol = stacked
    ? Math.max(0, ...labels.map((_, i) => series.reduce((a, s) => a + (s.values[i] ?? 0), 0)))
    : Math.max(0, ...series.flatMap((s) => s.values));
  const max = Math.max(maxCol, ...(line ? line.values : [0]));
  const ticks = niceTicks(max, { integer: all.every((s) => s.values.every((v) => Number.isInteger(v))) });
  const top = ticks[ticks.length - 1];
  const L = 36, R = 8, T = 10, B = 24;
  const W = Math.max(260, width), plotW = W - L - R, plotH = height - T - B, base = T + plotH;
  const slot = n > 0 ? plotW / n : plotW;
  const groupW = Math.min(slot * 0.7, stacked ? 28 : 18 * series.length + 2 * (series.length - 1));
  const barW = stacked ? groupW : Math.max(2, (groupW - 2 * (series.length - 1)) / Math.max(1, series.length));
  const y = (v: number) => base - (v / top) * plotH;
  const every = labelEvery(n, plotW);
  const empty = all.every((s) => s.values.every((v) => !v));
  return (
    <div className="viz" ref={ref}>
      <Legend series={all} />
      <svg viewBox={`0 0 ${W} ${height}`} width={W} height={height} role="img">
        <title>{title}</title>
        <desc>{desc}</desc>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "base-line" : "grid-line"} x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text x={L - 6} y={y(t)} textAnchor="end" dominantBaseline="middle">{format(t)}</text>
          </g>
        ))}
        {labels.map((l, i) => (
          <rect key={`hit-${i}`} className="hit" x={L + slot * i} y={T} width={slot} height={plotH} tabIndex={0}
            aria-label={`${l}: ${all.map((s) => `${s.name} ${format(s.values[i] ?? 0)}`).join(", ")}`}
            onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} />
        ))}
        {labels.map((l, i) => {
          const gx = L + slot * i + (slot - groupW) / 2;
          let acc = 0;
          return (
            <g key={`${l}-${i}`}>
              {series.map((s, k) => {
                const v = s.values[i] ?? 0;
                if (stacked) {
                  const h = (v / top) * plotH;
                  const isTop = series.slice(k + 1).every((o) => !(o.values[i] ?? 0));
                  const segBase = base - acc;
                  acc += h;
                  const gap = k > 0 && h > 2 ? 2 : 0;
                  const d = barPath(gx, segBase - gap, barW, h - gap, isTop);
                  return d ? <path key={s.name} d={d} fill={colour(s.slot)} /> : null;
                }
                const d = barPath(gx + k * (barW + 2), base, barW, (v / top) * plotH, true);
                return d ? <path key={s.name} d={d} fill={colour(s.slot)} /> : null;
              })}
              {i % every === 0 && <text x={L + slot * i + slot / 2} y={height - 6} textAnchor="middle">{l}</text>}
            </g>
          );
        })}
        {line && n > 0 && (
          <>
            <polyline fill="none" stroke={colour(line.slot)} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
              points={line.values.map((v, i) => `${L + slot * i + slot / 2},${y(v)}`).join(" ")} />
            {line.values.map((v, i) => (
              <circle key={i} cx={L + slot * i + slot / 2} cy={y(v)} r={hover === i ? 4.5 : 2.5} fill={colour(line.slot)} stroke="var(--surface)" strokeWidth={2} />
            ))}
          </>
        )}
      </svg>
      {empty && <p className="muted small" style={{ margin: "4px 0 0" }}>Nothing in these weeks yet.</p>}
      {hover !== null && (
        <Tooltip x={((L + slot * hover + slot / 2) / W) * width} width={width} label={labels[hover]} format={format}
          rows={all.map((s) => ({ name: s.name, value: s.values[hover] ?? 0, slot: s.slot }))} />
      )}
      <DataTable labels={labels} series={all} format={format} />
    </div>
  );
}

/** Lines over weeks on one axis, with a crosshair, a tooltip and the series name at the end of each line when it fits. */
export function LineChart({ title, desc, labels, series, format = plain, height = 220 }: PlotProps & { series: Series[] }) {
  const { ref, width } = useWidth();
  const [hover, setHover] = useState<number | null>(null);
  const n = labels.length;
  const max = Math.max(0, ...series.flatMap((s) => s.values));
  const ticks = niceTicks(max, { integer: series.every((s) => s.values.every((v) => Number.isInteger(v))) });
  const top = ticks[ticks.length - 1];
  const W = Math.max(260, width);
  const direct = W >= 480 && series.length <= 4;
  const L = 36, R = direct ? 78 : 10, T = 12, B = 24;
  const plotW = W - L - R, plotH = height - T - B, base = T + plotH;
  const step = n > 1 ? plotW / (n - 1) : 0;
  const x = (i: number) => (n > 1 ? L + step * i : L + plotW / 2);
  const y = (v: number) => base - (v / top) * plotH;
  const every = labelEvery(n, plotW);
  // End labels: nudge apart so they never overlap (12 px apart, kept inside the plot).
  const ends = series.map((s) => ({ s, y: y(s.values[n - 1] ?? 0) })).sort((a, b) => a.y - b.y);
  for (let k = 1; k < ends.length; k++) if (ends[k].y - ends[k - 1].y < 13) ends[k].y = ends[k - 1].y + 13;
  const empty = series.every((s) => s.values.every((v) => !v));
  return (
    <div className="viz" ref={ref}>
      <Legend series={series} line />
      <svg viewBox={`0 0 ${W} ${height}`} width={W} height={height} role="img">
        <title>{title}</title>
        <desc>{desc}</desc>
        {ticks.map((t) => (
          <g key={t}>
            <line className={t === 0 ? "base-line" : "grid-line"} x1={L} x2={L + plotW} y1={y(t)} y2={y(t)} />
            <text x={L - 6} y={y(t)} textAnchor="end" dominantBaseline="middle">{format(t)}</text>
          </g>
        ))}
        {labels.map((l, i) => (i % every === 0 ? <text key={`${l}-${i}`} x={x(i)} y={height - 6} textAnchor="middle">{l}</text> : null))}
        {labels.map((l, i) => {
          const half = n > 1 ? step / 2 : plotW / 2;
          return (
            <rect key={`hit-${i}`} className="hit" x={x(i) - half} y={T} width={half * 2} height={plotH} tabIndex={0}
              aria-label={`${l}: ${series.map((s) => `${s.name} ${format(s.values[i] ?? 0)}`).join(", ")}`}
              onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)} />
          );
        })}
        {hover !== null && <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={T} y2={base} />}
        {series.map((s) => (
          <g key={s.name}>
            <polyline fill="none" stroke={colour(s.slot)} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
              points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} />
            {hover !== null && <circle cx={x(hover)} cy={y(s.values[hover] ?? 0)} r={4.5} fill={colour(s.slot)} stroke="var(--surface)" strokeWidth={2} />}
            {n > 0 && <circle cx={x(n - 1)} cy={y(s.values[n - 1] ?? 0)} r={3} fill={colour(s.slot)} stroke="var(--surface)" strokeWidth={1.5} />}
          </g>
        ))}
        {direct && n > 0 && ends.map(({ s, y: ly }) => (
          <text key={s.name} className="direct" x={L + plotW + 8} y={ly} dominantBaseline="middle">{s.name}</text>
        ))}
      </svg>
      {empty && <p className="muted small" style={{ margin: "4px 0 0" }}>Nothing in these weeks yet.</p>}
      {hover !== null && (
        <Tooltip x={(x(hover) / W) * width} width={width} label={labels[hover]} format={format}
          rows={series.map((s) => ({ name: s.name, value: s.values[hover] ?? 0, slot: s.slot }))} />
      )}
      <DataTable labels={labels} series={series} format={format} />
    </div>
  );
}

/** Horizontal bars for counts by status. The value is printed next to every bar, so the bars are readable without colour. */
export function BarList({ title, items, format = plain, hideZero = false }: { title: string; items: { label: string; value: number }[]; format?: Fmt; hideZero?: boolean }) {
  const shown = hideZero ? items.filter((i) => i.value > 0) : items;
  const max = Math.max(0, ...shown.map((i) => i.value));
  if (shown.length === 0 || max === 0) return <p className="muted">None yet.</p>;
  return (
    <div className="hbars" role="list" aria-label={title}>
      {shown.map((i) => (
        <div key={i.label} className="hbar" role="listitem" title={`${i.label}: ${format(i.value)}`}>
          <span className="label">{i.label}</span>
          <span className="track" aria-hidden="true"><span className="fill" style={{ display: "block", width: `${(i.value / max) * 100}%` }} /></span>
          <span className="v">{format(i.value)}</span>
        </div>
      ))}
    </div>
  );
}

/** A number with a label; links to the page where the person can act on it. */
export function StatTile({ label, value, note, to, tone }: { label: string; value: ReactNode; note?: ReactNode; to?: string; tone?: "needs" | "" }) {
  const body = (
    <>
      <div className="label small">{label}</div>
      <div className={`value${tone === "needs" ? " error" : ""}`}>{value}</div>
      {note && <div className="muted small">{note}</div>}
    </>
  );
  return to ? <Link className="card stat" to={to}>{body}</Link> : <div className="card stat">{body}</div>;
}

/** A card with a heading and a one-line note above a chart. */
export function ChartCard({ title, note, children, wide = false }: { title: string; note?: ReactNode; children: ReactNode; wide?: boolean }) {
  return (
    <section className={`card${wide ? " wide" : ""}`} style={{ minWidth: 0 }}>
      <h2>{title}</h2>
      {note && <p className="muted small" style={{ margin: "0 0 8px" }}>{note}</p>}
      {children}
    </section>
  );
}
