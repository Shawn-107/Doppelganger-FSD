import Icon from './Icon';
import { money } from './data';
import type { Dashboard } from './data';

const monthName = (month: string) => new Date(`${month}-01T12:00:00`).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' });
const ordinal = (day: number) => `${day}${['th', 'st', 'nd', 'rd'][day % 10 > 3 || Math.floor(day / 10) === 1 ? 0 : day % 10]}`;
const percent = (value: number) => `${Math.round(Math.abs(value))}%`;

function Verdict({ error }: { error: number }) {
  if (Math.abs(error) < 0.5) return <span className="verdict close">Spot on</span>;
  const size = Math.abs(error) <= 10 ? 'close' : Math.abs(error) <= 25 ? 'off' : 'far';
  return <span className={`verdict ${size}`}>{percent(error)} too {error > 0 ? 'high' : 'low'}</span>;
}

export default function TwinHistory({ history }: { history: NonNullable<Dashboard['twin_history']> }) {
  const { months, day, twin_miss_pct: twin, usual_miss_pct: usual } = history;
  const largest = Math.max(...months.flatMap(m => [m.predicted, m.actual]), 1);
  const bar = (value: number, kind: string) => <div className="twin-amount"><span className={`twin-bar ${kind}`} style={{ width: `${value / largest * 100}%` }} /><span>{money(value)}</span></div>;
  return <section className="panel history-panel"><h2><Icon name="trend" size={22} />Twin vs you</h2>
    {months.length && twin !== null && usual !== null ? <>
      <p className="history-summary">Predicting each month on its {ordinal(day)}, your twin was typically off by <strong>{percent(twin)}</strong>. Assuming a usual month would have been off by <strong>{percent(usual)}</strong>.</p>
      <div className="table-scroll"><table className="history-table"><thead><tr><th>Month</th><th>Twin predicted</th><th>You spent</th><th>Twin was</th></tr></thead>
        <tbody>{[...months].reverse().map(m => <tr key={m.month}><td>{monthName(m.month)}</td><td>{bar(m.predicted, 'predicted')}</td><td>{bar(m.actual, 'actual')}</td><td><Verdict error={m.error_pct} /></td></tr>)}</tbody></table></div>
    </> : <p className="empty-state">{history.note}</p>}
  </section>;
}
