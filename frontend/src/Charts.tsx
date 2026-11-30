import { useState } from 'react';
import { categoryColor, money, niceStep, shortMoney } from './data';
import type { Dashboard } from './data';

export function SpendingChart({ dashboard }: { dashboard: Dashboard }) {
  const { forecast: f, budget } = dashboard;
  const [hoverDay, setHoverDay] = useState<number | null>(null);
  const width = 1500, left = 66, right = 18, top = 10, bottom = 150;
  const peak = Math.max(f.forecast_high, f.forecast_total, budget || 0, f.spent_so_far, 1000);
  const step = niceStep(peak / 9);
  const steps = Math.ceil(peak / step);
  const max = step * steps;
  const x = (day: number) => left + (day - 1) / Math.max(f.days_in_month - 1, 1) * (width - left - right);
  const y = (value: number) => bottom - value / max * (bottom - top);
  const actual = f.path.filter(p => p.actual !== null);
  const projected = [actual[actual.length - 1], ...f.path.filter(p => p.projected !== null)].filter(Boolean);
  const line = (points: typeof actual, key: 'actual' | 'projected') => points.map((p, i) => `${i ? 'L' : 'M'}${x(p.day)},${y(p[key] ?? p.actual ?? 0)}`).join(' ');
  const day = hoverDay ?? f.day_of_month;
  const point = f.path.find(p => p.day === day);
  const value = point?.actual ?? point?.projected ?? f.spent_so_far;
  const tooltipX = Math.min(Math.max(x(day), left + 42), width - 60);
  const tooltipY = Math.max(y(value) - 64, 0);
  return <div className="spending-chart">
    <svg viewBox={`0 0 ${width} 194`} role="img" aria-label={`Cumulative spending: ${money(f.spent_so_far)} on day ${f.day_of_month}, projected ${money(f.forecast_total)} at month end.`} onMouseLeave={() => setHoverDay(null)}>
      <defs><linearGradient id="spend-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#a345f2" stopOpacity=".55" /><stop offset="100%" stopColor="#a345f2" stopOpacity=".12" /></linearGradient></defs>
      {Array.from({ length: steps + 1 }, (_, i) => {
        const v = step * i;
        return <g key={i}><line x1={left} x2={width - right} y1={y(v)} y2={y(v)} className="grid-line" /><text x={left - 12} y={y(v) + 4} textAnchor="end">{max >= 1e5 ? shortMoney(v) : money(v)}</text></g>;
      })}
      <path d={`M${left},${top}V${bottom}H${width - right}`} className="axis-line" />
      <path d={`${line(actual, 'actual')} L${x(actual.at(-1)?.day ?? 1)},${bottom} L${left},${bottom} Z`} fill="url(#spend-fill)" />
      {budget !== null && <line x1={left} x2={width - right} y1={y(budget)} y2={y(budget)} stroke="#ffc43b" strokeWidth="2.5" />}
      <path d={line(actual, 'actual')} fill="none" stroke="#b45cf5" strokeWidth="4" strokeLinejoin="round" strokeLinecap="round" />
      <path d={line(projected, 'projected')} fill="none" stroke="#c68bf5" strokeWidth="2.5" strokeDasharray="11 7" />
      {f.path.map(p => <g key={p.day}><line x1={x(p.day)} x2={x(p.day)} y1={bottom} y2={bottom + 4} className="axis-line" /><text x={x(p.day)} y={bottom + 19} textAnchor="middle">{p.day}</text><rect x={x(p.day) - 22} y={top} width="44" height={bottom - top} fill="transparent" onMouseEnter={() => setHoverDay(p.day)} /></g>)}
      <text x={width / 2} y="187" textAnchor="middle" className="axis-caption">Day of month</text>
      <g pointerEvents="none"><circle cx={x(day)} cy={y(value)} r="5.5" fill="#f4e7ff" stroke="#aa58ed" strokeWidth="2.5" /><path d={`M${tooltipX - 40},${tooltipY} h64 q8,0 8,8 v27 q0,8 -8,8 h-24 l-8,9 -8,-9 h-24 q-8,0 -8,-8 v-27 q0,-8 8,-8Z`} fill="#252032" stroke="#d5bce9" strokeWidth="1.2" /><text x={tooltipX - 38} y={tooltipY + 17}>Day {day}</text><text x={tooltipX - 38} y={tooltipY + 34} className="tooltip-value">{money(value)}</text></g>
    </svg>
    <div className="chart-legend"><span><i className="legend-line actual" />Actual</span><span><i className="legend-line projected" />Projected</span><span><i className="legend-line budget" />Budget {budget !== null ? `(${money(budget)})` : '(not set)'}</span></div>
  </div>;
}

export function MonthlyChart({ dashboard }: { dashboard: Dashboard }) {
  const totals = dashboard.monthly_totals.slice(-6);
  // Eight gridlines, leaving room above the tallest bar for its label.
  const max = niceStep(Math.max(...totals.map(t => t.spent), 100) * 1.1 / 8) * 8;
  const left = 65, bottom = 127, top = 13, width = 740;
  const step = (width - left - 12) / Math.max(totals.length, 1);
  return <svg className="monthly-chart" viewBox={`0 0 ${width} 151`} role="img" aria-label="Monthly spending for the last six months">
    <defs><linearGradient id="bar-fill" x1="0" x2="0" y1="0" y2="1"><stop stopColor="#b56bf6" /><stop offset="1" stopColor="#8d39d8" /></linearGradient></defs>
    {Array.from({ length: 9 }, (_, i) => <g key={i}><line x1={left} x2={width - 12} y1={bottom - i / 8 * (bottom - top)} y2={bottom - i / 8 * (bottom - top)} className="grid-line" /><text x={left - 20} y={bottom - i / 8 * (bottom - top) + 4} textAnchor="end">{shortMoney(max / 8 * i)}</text></g>)}
    <path d={`M${left},${top}V${bottom}H${width - 12}`} className="axis-line" />
    {totals.map((t, i) => {
      const height = t.spent / max * (bottom - top);
      const x = left + step * i + step * .21;
      const month = new Date(`${t.month}-01T12:00:00`).toLocaleDateString('en', { month: 'short' });
      return <g key={t.month} className="bar-group"><title>{`${month}: ${money(t.spent)}`}</title><rect x={x} y={bottom - height} width={step * .74} height={height} rx="2" fill="url(#bar-fill)" stroke="#c08af5" strokeWidth=".6" /><text x={x + step * .37} y={bottom - height - 8} textAnchor="middle" className="bar-value">{shortMoney(t.spent)}</text><text x={x + step * .37} y={bottom + 18} textAnchor="middle">{month}{t.month === dashboard.month ? ' (so far)' : ''}</text></g>;
    })}
  </svg>;
}

export function CategoryChart({ dashboard }: { dashboard: Dashboard }) {
  const [active, setActive] = useState<string | null>(null);
  const categories = dashboard.category_this_month;
  const total = categories.reduce((sum, c) => sum + c.amount, 0);
  let offset = 0;
  const selected = categories.find(c => c.category === active);
  return <div className="category-chart">
    <svg className="donut" viewBox="0 0 220 170" role="img" aria-label={`Spending by category, total ${money(total)}`}>
      {categories.map(c => {
        const fraction = total ? c.amount / total : 0;
        const start = offset; offset += fraction;
        return <circle key={c.category} cx="110" cy="85" r="61" fill="none" stroke={categoryColor(c.category)} strokeWidth={active === c.category ? 33 : 29} pathLength="100" strokeDasharray={`${fraction * 100} ${100 - fraction * 100}`} strokeDashoffset={-start * 100} transform="rotate(-90 110 85)" className="donut-segment" onMouseEnter={() => setActive(c.category)} onMouseLeave={() => setActive(null)}><title>{`${c.category}: ${money(c.amount)}`}</title></circle>;
      })}
      <text x="110" y="88" textAnchor="middle" className="donut-total">{money(selected?.amount ?? total)}</text><text x="110" y="106" textAnchor="middle">{selected?.category ?? 'Total'}</text>
    </svg>
    <div className="category-legend">{categories.map(c => <div className={`category-legend-row ${active === c.category ? 'highlighted' : ''}`} key={c.category} onMouseEnter={() => setActive(c.category)} onMouseLeave={() => setActive(null)}><span><i className="swatch" style={{ background: categoryColor(c.category) }} />{c.category}</span><span>{money(c.amount)}</span><span>({(c.share * 100).toFixed(1)}%)</span></div>)}</div>
  </div>;
}
