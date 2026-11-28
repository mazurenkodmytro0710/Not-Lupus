import type { SimpleExtras } from '../types'
import { metricWord, plainName } from './glossary'

const W = 960, H = 320, L = 64, R = 24, T = 24, B = 44
const ROLE_CLASS = { root: 'ln-root', obvious: 'ln-obvious', other: 'ln-other' }

/** Each line = one service's main measurement divided by its own normal level (1× = normal), log scale. */
export function SimpleChart({ series }: { series: NonNullable<SimpleExtras['series']> }) {
  const t = series.t
  if (!t.length || !series.lines.length) return null
  const vals = series.lines.flatMap((l) => l.values.filter((v): v is number => v !== null && v > 0))
  const hi = Math.max(2, ...vals), lo = Math.min(1, ...vals, 1)
  const ymax = Math.log10(Math.min(hi, 5000)) + 0.25, ymin = Math.log10(Math.max(lo, 0.2))
  const x = (s: number) => L + ((s - t[0]) / (t[t.length - 1] - t[0])) * (W - L - R)
  const y = (v: number) => T + (1 - (Math.log10(Math.min(Math.max(v, 0.2), 5000)) - ymin) / (ymax - ymin || 1)) * (H - T - B)
  const ticks = [1, 10, 100, 1000].filter((v) => Math.log10(v) <= ymax + 1e-9)
  const minutes = [-10, -5, 0, 5, 10].filter((m) => m * 60 >= t[0] && m * 60 <= t[t.length - 1])
  const path = (vs: (number | null)[]) => vs.map((v, i) => (v === null ? null : `${x(t[i]).toFixed(1)},${y(v).toFixed(1)}`))
    .reduce<string>((acc, p, i, arr) => (p === null ? acc : acc + (i === 0 || arr[i - 1] === null ? ` M${p}` : ` L${p}`)), '')
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="How far each service moved from its normal level over time">
        {ticks.map((v) => (
          <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v === 1 ? 'ch-normal' : 'ch-grid'} />
            <text x={L - 8} y={y(v) + 4} className="ch-axis" textAnchor="end">{v === 1 ? 'normal' : `${v}×`}</text></g>
        ))}
        {minutes.map((m) => <text key={m} x={x(m * 60)} y={H - 14} className="ch-axis" textAnchor="middle">{m === 0 ? '0' : `${m > 0 ? '+' : ''}${m} min`}</text>)}
        <line x1={x(0)} x2={x(0)} y1={T - 6} y2={H - B} className="ch-start" />
        <text x={x(0) - 8} y={T + 10} className="ch-start-label" textAnchor="end">incident start →</text>
        {[...series.lines].sort((a, b) => Number(a.role === 'root') - Number(b.role === 'root')).map((l) => <path key={l.service} d={path(l.values)} className={`ln ${ROLE_CLASS[l.role]}`} />)}
      </svg>
      <figcaption className="chart-legend">
        {series.lines.map((l) => (
          <span key={l.service} className={`cl-item cl-${l.role}`}><span className="cl-swatch" />{plainName(l.service)} — {metricWord(l.metric)}</span>
        ))}
      </figcaption>
    </figure>
  )
}
