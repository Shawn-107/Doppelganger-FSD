import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import Icon from './Icon';
import type { IconName } from './Icon';
import { CategoryChart, MonthlyChart, SpendingChart } from './Charts';
import StatusPanel from './StatusPanel';
import TwinHistory from './TwinHistory';
import { categoryColor, dateLabel, demoCategories, demoDashboard, demoModel, demoTransactions, money } from './data';
import type { Dashboard, ModelStatus, Transaction } from './data';
import { api, ApiError, fetchAllTransactions } from './api';

type Modal = 'upload' | 'budget' | 'account' | null;
type Status = 'demo' | 'loading' | 'empty' | 'error' | 'ready';
const ROWS_PER_PAGE = 100;
const readSaved = <T,>(key: string, fallback: T): T => {
  try { return JSON.parse(localStorage.getItem(key) || 'null') ?? fallback; } catch { return fallback; }
};
const suggestedCuts = (dashboard: Dashboard) => Object.fromEntries(dashboard.recommendation.suggestions.map(s => [s.category, s.suggested_cut_percent]));
const referenceDashboard = (): Dashboard => {
  const budget = readSaved<number>('doppel-demo-budget', 75000);
  if (budget === 75000) return demoDashboard;
  const f = demoDashboard.forecast;
  return { ...demoDashboard, budget, forecast: {
    ...f,
    suggested_daily_limit: Math.max(0, budget - f.spent_so_far) / (f.days_in_month - f.day_of_month),
    budget_cross_day: f.path.find(p => (p.actual ?? p.projected ?? 0) >= budget)?.day ?? null,
  } };
};

/** Labels the model was unsure of: everything it could not place, and anything it placed without near certainty. */
const needsReview = (t: Transaction) => t.category_source === 'model' && (t.category === 'Other' || (t.confidence ?? 0) < .95);

function Badge({ category }: { category: string }) {
  return <span className="category-badge" style={{ '--category-color': categoryColor(category) } as React.CSSProperties}>{category}</span>;
}

function StatCard({ icon, label, value, children, warning = false }: { icon: IconName; label: string; value: string; children?: React.ReactNode; warning?: boolean }) {
  return <section className={`stat-card panel ${warning ? 'warning-card' : ''} ${value.startsWith('₹') && value.length > 10 ? 'long-value' : ''}`}><span className="stat-icon"><Icon name={icon} size={30} /></span><div className="stat-copy"><span className="stat-label">{label}</span><div className="stat-value">{value}</div>{children}</div></section>;
}

function Overview({ dashboard: d, onBudget, isDemo }: { dashboard: Dashboard; onBudget: () => void; isDemo: boolean }) {
  const f = d.forecast;
  const exceeds = d.budget !== null && f.forecast_total > d.budget;
  const exceeded = d.budget !== null && f.spent_so_far >= d.budget;
  const insights = d.insights.insights;
  return <main className="dashboard overview" id="overview-panel" role="tabpanel" aria-labelledby="overview-tab">
    <div className="stats-grid">
      <StatCard icon="wallet" label="Spent so far" value={money(f.spent_so_far)}><span className="stat-detail">Day {f.day_of_month} of {f.days_in_month}</span>{!!d.transfers_this_month && <span className="stat-detail transfers-note">Excludes {money(d.transfers_this_month)} in transfers</span>}</StatCard>
      <StatCard icon="trend" label="Forecast month-end" value={money(f.forecast_total)}><span className="stat-detail">{money(f.forecast_low)} – {money(f.forecast_high)}</span></StatCard>
      <StatCard icon="target" label="Budget" value={d.budget === null ? 'Set a budget' : money(d.budget)} warning={exceeds}>
        <button className="edit-budget icon-button" onClick={onBudget} aria-label="Edit monthly budget"><Icon name="edit" size={18} /></button>
        {d.budget !== null && <span className={`budget-status ${exceeds ? '' : 'positive'}`}>{exceeded ? 'Over budget' : exceeds ? 'Will exceed' : 'On track'}</span>}
        <span className="stat-detail budget-detail">{exceeds ? `${exceeded ? 'Crossed' : 'Expected to cross'} on day ${f.budget_cross_day ?? '—'}` : d.budget === null ? 'Choose your monthly spending limit' : 'Your forecast is within budget'}</span>
      </StatCard>
      <StatCard icon="shield" label="Safe daily limit" value={f.suggested_daily_limit === null ? '—' : money(f.suggested_daily_limit)} />
    </div>
    <section className="panel spending-panel"><h2>Spending this month</h2><SpendingChart dashboard={d} /></section>
    <section className="panel insights-panel"><h2><Icon name="sparkles" />What your twin noticed</h2>
      <div className="insights-grid">{insights.length ? insights.map((insight, i) => <article className="insight-card" key={insight.driver}>
        <span className="insight-tag">{insight.driver === 'dow' ? 'Day of week' : insight.driver === 'days_since_payday' ? 'Payday effect' : 'Spending pattern'}</span>
        <div className={`insight-visual ${i === 0 && insight.effect_ratio >= 0.05 ? 'ratio' : ''}`}>{i === 0 && insight.effect_ratio >= 0.05 ? `${insight.effect_ratio.toFixed(1)}×` : <Icon name="coins" size={49} />}</div>
        <div className="insight-copy">{i === 0 ? <p>{isDemo ? <>Your weekend spending is 2.9×<br className="desktop-break" /> higher than weekdays.</> : insight.title}</p> : <><h3>{insight.title}</h3><p>{insight.detail}</p></>}</div>
      </article>) : <p className="empty-state">{d.insights.note || 'Your twin is learning. Upload more history to discover spending patterns.'}</p>}</div>
    </section>
    <div className="charts-grid">
      <section className="panel monthly-panel"><h2>Monthly spending</h2><MonthlyChart dashboard={d} /></section>
      <section className="panel categories-panel"><h2>Where it goes <span>(This month)</span></h2><CategoryChart dashboard={d} /></section>
    </div>
    {d.twin_history && <TwinHistory history={d.twin_history} />}
    <section className="panel unusual-panel"><h2><Icon name="warning" size={22} />Unusual spends</h2><div className="table-scroll"><table className="unusual-table"><thead><tr><th>Date</th><th>Description</th><th>Category</th><th>Amount</th><th>× Typical</th><th>Reason</th></tr></thead><tbody>{d.anomalies.map(a => <tr key={a.id}><td>{dateLabel(a.date, false)}</td><td>{a.description}</td><td><Badge category={a.category} /></td><td>{money(a.amount)}</td><td><span className="multiple-badge">{a.times_typical.toFixed(1)}×</span></td><td>{a.reason}</td></tr>)}</tbody></table>{!d.anomalies.length && <p className="empty-state">No unusual spends detected.</p>}</div></section>
  </main>;
}

function Plan({ dashboard: d, transactions, categories, model, onCorrect, notify, isDemo }: {
  dashboard: Dashboard; transactions: Transaction[]; categories: string[]; model: ModelStatus;
  onCorrect: (transaction: Transaction, category: string) => Promise<void>;
  notify: (text: string) => void; isDemo: boolean;
}) {
  const [cuts, setCuts] = useState<Record<string, number>>(() => suggestedCuts(d));
  const [category, setCategory] = useState('All categories');
  const [search, setSearch] = useState('');
  const [review, setReview] = useState(false);
  const [correcting, setCorrecting] = useState<number | null>(null);
  const [lastCorrection, setLastCorrection] = useState<string | null>(null);
  const [shown, setShown] = useState(ROWS_PER_PAGE);
  useEffect(() => setCuts(suggestedCuts(d)), [d.month, isDemo]);
  useEffect(() => setShown(ROWS_PER_PAGE), [category, search, review]);
  const options = [...new Set([...categories, ...transactions.filter(t => t.kind !== 'income').map(t => t.category)])].filter(c => c !== 'Income');
  const isFixed = (cat: string) => cat === 'Rent' || cat === 'Bills';
  // Fixed costs are listed after the categories that can be cut.
  const remaining = Object.entries(d.expected_remaining_by_category).sort(([a], [b]) => Number(isFixed(a)) - Number(isFixed(b)));
  const firstFixed = remaining.find(([cat]) => isFixed(cat))?.[0];
  const saved = remaining.reduce((sum, [cat, amount]) => sum + (isFixed(cat) ? 0 : Math.round(amount * (cuts[cat] || 0) / 100)), 0);
  const newForecast = d.forecast.forecast_total - saved;
  const withinBudget = d.budget !== null && newForecast <= d.budget;
  const filtered = transactions.filter(t => (category === 'All categories' || t.category === category) && t.description.toLowerCase().includes(search.toLowerCase()) && (!review || needsReview(t)));
  const sourceTotal = Object.values(model.by_source).reduce((a, b) => a + b, 0) || 1;
  async function correct(t: Transaction, value: string) {
    setCorrecting(t.id);
    try { await onCorrect(t, value); setLastCorrection(`${t.description} → ${value}`); } catch { /* The app displays the request error in a notification. */ } finally { setCorrecting(null); }
  }
  return <main className="dashboard plan" id="plan-panel" role="tabpanel" aria-labelledby="plan-tab">
    <section className="panel planner-panel"><h1><span className="planner-title-icon"><Icon name="target" size={31} /></span>Plan your month</h1>
      <div className="planner-grid"><aside className={`track-card ${withinBudget ? '' : 'off-track'}`}>
        <Icon name={withinBudget ? 'check' : 'target'} size={52} /><h2>{withinBudget ? 'On track' : d.budget === null ? 'Make a plan' : 'Let’s adjust'}</h2>
        <p>{withinBudget ? <>Your current forecast is within<br /> your budget.</> : d.budget === null ? 'Set your budget to track your monthly goal.' : <>Trim your remaining spending<br /> to stay within your budget.</>}</p>
        <button className="primary-button" onClick={() => { setCuts(suggestedCuts(d)); notify('Suggested cuts applied. Your forecast has been updated.'); }}>Apply suggested cuts</button>
      </aside>
      <div className="cuts-table-wrap"><table className="cuts-table"><thead><tr><th>Category</th><th>Expected remaining <span>(this month)</span></th><th>Cut</th><th>Save</th></tr></thead><tbody>{remaining.map(([cat, amount]) => {
        const fixed = isFixed(cat);
        const pct = cuts[cat] || 0;
        return <tr key={cat} className={`${fixed ? 'fixed-row' : ''} ${cat === firstFixed ? 'fixed-start' : ''}`}><td>{fixed ? <Icon name={cat === 'Rent' ? 'home' : 'bolt'} size={23} /> : <i className="swatch" style={{ background: cat === 'Transport' ? '#60cde8' : categoryColor(cat) }} />}<span>{cat}</span></td><td>{money(amount)}</td><td><div className="slider-control"><input aria-label={`${cat} spending cut`} type="range" min="0" max="100" step="1" disabled={fixed} value={fixed ? 0 : pct} style={{ '--cut': `${fixed ? 0 : pct}%` } as React.CSSProperties} onChange={e => setCuts({ ...cuts, [cat]: Number(e.target.value) })} /><span className={`cut-value ${fixed ? 'fixed-label' : ''}`}>{fixed ? 'Fixed cost' : `${pct}%`}</span></div></td><td>{fixed ? '' : money(Math.round(amount * pct / 100))}</td></tr>;
      })}</tbody></table></div></div>
      <div className="forecast-summary"><div className="summary-item"><Icon name="bars" size={36} /><div><span>Baseline forecast</span><strong>{money(d.forecast.forecast_total)}</strong></div></div><div className="summary-item"><Icon name="target" size={39} /><div><span>New forecast</span><strong>{money(newForecast)}</strong></div></div><div className="summary-item"><Icon name="piggy" size={39} /><div><span>Total saved</span><strong>{money(saved)}</strong></div></div><div className="summary-status"><span className={`within-budget ${withinBudget ? '' : 'over-budget'}`}><Icon name={withinBudget ? 'check' : 'warning'} size={28} />{withinBudget ? 'Within budget' : d.budget === null ? 'No budget set' : 'Over budget'}</span></div></div>
      <button className="reset-button" onClick={() => { setCuts({}); notify('Sliders reset. Adjust a category to explore your savings.'); }}><Icon name="reset" size={19} />Reset sliders</button>
    </section>
    <div className="plan-bottom-grid"><section className="panel transactions-panel"><h2><Icon name="layers" size={29} />Transactions</h2><div className="transaction-controls"><div className="select-wrap"><select aria-label="Filter transactions by category" value={category} onChange={e => setCategory(e.target.value)}><option>All categories</option>{[...options, 'Income'].map(c => <option key={c}>{c}</option>)}</select><Icon name="chevron" size={18} /></div><label className="search-field"><Icon name="search" size={23} /><input type="search" placeholder="Search transactions..." value={search} onChange={e => setSearch(e.target.value)} aria-label="Search transactions" /></label><button className={`review-button ${review ? 'active' : ''}`} aria-pressed={review} onClick={() => setReview(!review)}><Icon name="warning" size={23} />Needs review</button></div>
      <div className="table-scroll"><table className="transactions-table"><thead><tr><th>Date</th><th>Description</th><th>Category</th><th>Source</th><th>Amount</th></tr></thead><tbody>{filtered.slice(0, shown).map(t => <tr key={t.id}><td>{dateLabel(t.date)}</td><td>{t.description}</td><td>{t.kind === 'income' ? 'Income' : <div className="category-select" style={{ '--category-color': categoryColor(t.category) } as React.CSSProperties}><select aria-label={`Category for ${t.description}`} value={t.category} disabled={correcting === t.id} onChange={e => void correct(t, e.target.value)}>{options.map(c => <option key={c}>{c}</option>)}</select><Icon name="chevron" size={15} /></div>}</td><td><span className={`source-badge source-${t.category_source}`}>{t.category_source.charAt(0).toUpperCase() + t.category_source.slice(1)}</span></td><td className={t.kind === 'income' ? 'income' : ''}>{t.kind === 'income' ? '+' : ''}{money(t.amount)}</td></tr>)}</tbody></table>{!filtered.length && <p className="empty-state">{review ? 'No transactions need review with these filters.' : 'No transactions match your search.'}</p>}</div>
      {filtered.length > ROWS_PER_PAGE && <div className="table-footer"><span>Showing {Math.min(shown, filtered.length)} of {filtered.length} transactions</span>{shown < filtered.length && <button className="secondary-button" onClick={() => setShown(shown + ROWS_PER_PAGE)}>Show more</button>}</div>}
    </section>
    <section className="panel twin-panel"><h2><Icon name="sparkles" size={30} />My Twin</h2><div className="twin-stats"><div><span>Corrected by you</span><strong>{model.user_corrections}</strong></div><div><span>Categoriser accuracy</span><strong>{model.cv_accuracy === null ? '—' : `${Math.round(model.cv_accuracy * 100)}%`}</strong></div><div><span>History used</span><strong className="history-value">{d.forecast.months_used} {d.forecast.months_used === 1 ? 'month' : 'months'}</strong></div></div><div className="twin-info sources">{['model', 'rule', 'imported', 'user'].map((source, i) => <span key={source}>{i > 0 && <b>·</b>}{source.charAt(0).toUpperCase() + source.slice(1)} {Math.round((model.by_source[source] || 0) / sourceTotal * 100)}%</span>)}</div><div className="twin-info last-correction">Last correction: {lastCorrection || (isDemo ? 'AMAZON LAPTOP BAG → Shopping' : 'Your next correction helps your twin learn.')}</div><p className="twin-journey">Learn → Understand → Predict → Recommend → Adapt</p></section></div>
  </main>;
}

export default function App() {
  const [screen, setScreen] = useState(() => window.location.hash === '#plan' ? 'plan' : 'overview');
  const [token, setToken] = useState(() => sessionStorage.getItem('doppel-token') || '');
  const [dashboard, setDashboard] = useState<Dashboard>(referenceDashboard);
  const [transactions, setTransactions] = useState<Transaction[]>(() => readSaved('doppel-demo-transactions', demoTransactions));
  const [model, setModel] = useState<ModelStatus>(() => readSaved('doppel-demo-model', demoModel));
  const [categories, setCategories] = useState<string[]>(demoCategories);
  const [status, setStatus] = useState<Status>(() => token ? 'loading' : 'demo');
  const [loadError, setLoadError] = useState('');
  const isDemo = !token;
  const hasData = status === 'demo' || status === 'ready';
  // Bumped on every load and sign-out, so a slow response can never overwrite newer data.
  const latestLoad = useRef(0);
  const [menu, setMenu] = useState(false);
  const [modal, setModal] = useState<Modal>(null);
  const [toast, setToast] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [register, setRegister] = useState(false);
  const [budgetDraft, setBudgetDraft] = useState('75000');
  const [file, setFile] = useState<File | null>(null);
  const [replace, setReplace] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const notify = (message: string) => setToast(message);

  useEffect(() => { const onHash = () => setScreen(window.location.hash === '#plan' ? 'plan' : 'overview'); window.addEventListener('hashchange', onHash); return () => window.removeEventListener('hashchange', onHash); }, []);
  useEffect(() => { if (!toast) return; const timeout = window.setTimeout(() => setToast(''), 5000); return () => clearTimeout(timeout); }, [toast]);
  useEffect(() => { if (modal) { setError(''); dialogRef.current?.showModal(); } else { dialogRef.current?.close(); } }, [modal]);
  useEffect(() => { const close = (event: MouseEvent) => { if (menuRef.current && !menuRef.current.contains(event.target as Node)) setMenu(false); }; const key = (event: KeyboardEvent) => { if (event.key === 'Escape') setMenu(false); }; document.addEventListener('click', close); document.addEventListener('keydown', key); return () => { document.removeEventListener('click', close); document.removeEventListener('keydown', key); }; }, []);

  async function refresh(accessToken: string) {
    const load = ++latestLoad.current;
    const [data, txns, modelStatus, list] = await Promise.all([
      api<Dashboard>('/dashboard', accessToken), fetchAllTransactions(accessToken),
      api<ModelStatus>('/ml/status', accessToken), api<{ categories: string[] }>('/categories', accessToken),
    ]);
    if (load !== latestLoad.current) return;
    if (data.empty) { setStatus('empty'); return; }
    setDashboard(data); setTransactions(txns); setModel(modelStatus); setCategories(list.categories); setStatus('ready');
  }
  function showDemo() {
    latestLoad.current++;
    sessionStorage.removeItem('doppel-token'); setToken(''); setStatus('demo'); setFile(null); setCategories(demoCategories);
    setDashboard(referenceDashboard()); setTransactions(readSaved('doppel-demo-transactions', demoTransactions)); setModel(readSaved('doppel-demo-model', demoModel));
  }
  /** Returns the message to show. An expired session signs the user out and asks them to sign in again. */
  function failure(e: unknown, fallback: string) {
    if (e instanceof ApiError && e.status === 401) {
      showDemo(); setRegister(false); setModal('account'); notify('Your session expired. Sign in again.');
      return '';
    }
    return e instanceof Error ? e.message : fallback;
  }
  function load(accessToken: string) {
    setStatus('loading');
    const attempt = latestLoad.current + 1;
    void refresh(accessToken).catch(e => {
      if (attempt !== latestLoad.current) return;
      const message = failure(e, 'Could not load your data.');
      if (message) { setLoadError(message); setStatus('error'); }
    });
  }
  useEffect(() => { if (token) load(token); }, [token]);

  async function loadSample() {
    setBusy(true);
    try { await api('/demo/load?variant=bank', token, { method: 'POST' }); await refresh(token); notify('Sample data loaded into your account.'); }
    catch (e) { const message = failure(e, 'Could not load the sample data.'); if (message) notify(message); }
    finally { setBusy(false); }
  }

  function navigate(value: string) { window.location.hash = value; setScreen(value); }
  function openModal(value: Modal) { setMenu(false); setModal(value); if (value === 'budget') setBudgetDraft(String(dashboard.budget ?? 75000)); }
  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError('');
    const form = new FormData(event.currentTarget);
    try {
      const result = await api<{ token: string }>(`/auth/${register ? 'register' : 'login'}`, '', { method: 'POST', body: JSON.stringify({ email: form.get('email'), password: form.get('password') }) });
      sessionStorage.setItem('doppel-token', result.token); setStatus('loading'); setToken(result.token); setModal(file ? 'upload' : null); notify('Connected to your account.');
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not connect to the backend. Start it on port 8000 and try again.'); } finally { setBusy(false); }
  }
  async function saveBudget(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('');
    const budget = Number(budgetDraft);
    try {
      if (!isDemo) { await api('/budget', token, { method: 'PUT', body: JSON.stringify({ monthly_budget: budget }) }); await refresh(token); }
      else {
        const f = dashboard.forecast;
        setDashboard({ ...dashboard, budget, forecast: { ...f, suggested_daily_limit: Math.max(0, budget - f.spent_so_far) / Math.max(1, f.days_in_month - f.day_of_month), budget_cross_day: f.path.find(p => (p.actual ?? p.projected ?? 0) >= budget)?.day ?? null } });
        localStorage.setItem('doppel-demo-budget', JSON.stringify(budget));
      }
      setModal(null); notify('Monthly budget updated.');
    } catch (e) { setError(failure(e, 'Could not update your budget.')); } finally { setBusy(false); }
  }
  async function upload(event: FormEvent) {
    event.preventDefault(); if (!file) return;
    if (!token) { setModal('account'); return; }
    setBusy(true); setError('');
    try {
      const body = new FormData(); body.append('file', file); body.append('replace', String(replace));
      const result = await api<{ imported: number; skipped_rows: number }>('/transactions/upload', token, { method: 'POST', body });
      await refresh(token); setModal(null); setFile(null); notify(`${result.imported} transactions imported.${result.skipped_rows ? ` ${result.skipped_rows} rows skipped.` : ''}`);
    } catch (e) { setError(failure(e, 'Upload failed. Please try again.')); } finally { setBusy(false); }
  }
  async function correct(transaction: Transaction, category: string) {
    try {
      if (!isDemo) { await api(`/transactions/${transaction.id}`, token, { method: 'PATCH', body: JSON.stringify({ category }) }); await refresh(token); }
      else {
        const updated = transactions.map(t => t.id === transaction.id ? { ...t, category, category_source: 'user', confidence: 1 } : t);
        const bySource = { ...model.by_source };
        if (transaction.category_source !== 'user') {
          bySource[transaction.category_source] = Math.max(0, (bySource[transaction.category_source] || 0) - 1);
          bySource.user = (bySource.user || 0) + 1;
        }
        const updatedModel = { ...model, user_corrections: model.user_corrections + (transaction.category_source === 'user' ? 0 : 1), by_source: bySource };
        setTransactions(updated); setModel(updatedModel); localStorage.setItem('doppel-demo-transactions', JSON.stringify(updated)); localStorage.setItem('doppel-demo-model', JSON.stringify(updatedModel));
      }
      notify(`Updated ${transaction.description} to ${category}. Your twin is learning.`);
    } catch (e) { const message = failure(e, 'Could not save the correction.'); if (message) notify(message); throw e; }
  }
  function disconnect() { showDemo(); setMenu(false); notify('Showing the reference demo.'); }
  return <>
    <header className="app-header"><a className="brand" href="#overview" aria-label="Spending Doppelgänger overview"><Icon name="wave" size={34} /><span>Spending Doppelgänger</span></a><nav className="tabs" aria-label="Dashboard screens" role="tablist"><button role="tab" id="overview-tab" aria-selected={screen === 'overview'} aria-controls="overview-panel" className={screen === 'overview' ? 'selected' : ''} onClick={() => navigate('overview')}>Overview</button><button role="tab" id="plan-tab" aria-selected={screen === 'plan'} aria-controls="plan-panel" className={screen === 'plan' ? 'selected' : ''} onClick={() => navigate('plan')}>Plan &amp; Adapt</button></nav><div className="header-actions">{hasData && <span className="data-date">Data up to {dateLabel(dashboard.as_of)}</span>}<button className="primary-button upload-button" onClick={() => openModal('upload')}><Icon name="upload" size={17} />Upload data</button><div className="menu-wrap" ref={menuRef}><button className="icon-button more-button" aria-label="More options" aria-expanded={menu} aria-controls="account-menu" onClick={() => setMenu(!menu)}><Icon name="more" size={22} /></button>{menu && <div className="dropdown-menu" id="account-menu"><span className="menu-caption">{isDemo ? 'Reference demo' : 'Connected to your account'}</span>{hasData && <button onClick={() => openModal('budget')}>Edit monthly budget</button>}<button onClick={() => openModal(token ? 'upload' : 'account')}>{token ? 'Upload transactions' : 'Connect to backend'}</button>{token && <button onClick={disconnect}>Sign out · show demo</button>}</div>}</div></div></header>
    {status !== 'demo' && status !== 'ready' ? <StatusPanel status={status} busy={busy} error={loadError} onUpload={() => openModal('upload')} onSample={() => void loadSample()} onRetry={() => load(token)} onSignOut={disconnect} /> : screen === 'overview' ? <Overview dashboard={dashboard} onBudget={() => openModal('budget')} isDemo={isDemo} /> : <Plan dashboard={dashboard} transactions={transactions} categories={categories} model={model} onCorrect={correct} notify={notify} isDemo={isDemo} />}
    <dialog ref={dialogRef} className="app-dialog" onCancel={e => { if (busy) e.preventDefault(); else setModal(null); }} onClick={e => { if (e.target === e.currentTarget && !busy) setModal(null); }}><div className="dialog-content"><button className="icon-button close-dialog" aria-label="Close dialog" disabled={busy} onClick={() => setModal(null)}><Icon name="close" /></button>
      {modal === 'budget' && <form onSubmit={saveBudget}><span className="dialog-eyebrow">YOUR MONTH, YOUR PLAN</span><h2>Set your monthly budget</h2><p>Your twin will help you stay within it.</p><label className="form-label">Monthly budget (₹)<input type="number" min="1" max="1000000000" step="1" required value={budgetDraft} onChange={e => setBudgetDraft(e.target.value)} autoFocus /></label><button className="primary-button dialog-submit" disabled={busy}>{busy ? 'Saving…' : 'Save budget'}</button></form>}
      {modal === 'account' && <form onSubmit={authenticate}><span className="dialog-eyebrow">MEET YOUR SPENDING TWIN</span><h2>{register ? 'Create your account' : 'Connect your account'}</h2><p>Use your backend account to upload data and save corrections.</p><label className="form-label">Email<input type="email" name="email" autoComplete="email" required autoFocus /></label><label className="form-label">Password<input type="password" name="password" minLength={6} autoComplete={register ? 'new-password' : 'current-password'} required /></label><button className="primary-button dialog-submit" disabled={busy}>{busy ? 'Connecting…' : register ? 'Create account' : 'Sign in'}</button><button className="text-button account-switch" type="button" onClick={() => { setRegister(!register); setError(''); }}>{register ? 'Already have an account? Sign in' : 'New here? Create an account'}</button></form>}
      {modal === 'upload' && <form onSubmit={upload}><span className="dialog-eyebrow">LET YOUR TWIN LEARN</span><h2>Upload your transactions</h2><p>Choose a bank or UPI CSV with a date and an amount column. Maximum file size: 5 MB.</p><label className="file-drop"><Icon name="upload" size={34} /><strong>{file?.name || 'Choose a CSV file'}</strong><span>Bank statements or transaction exports</span><input type="file" accept=".csv,text/csv" onChange={e => { const next = e.target.files?.[0] ?? null; if (next && next.size > 5 * 1024 * 1024) { setError('Please choose a file smaller than 5 MB.'); setFile(null); } else { setFile(next); setError(''); } }} required={!file} /></label><label className="checkbox-label"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)} />Replace existing transactions</label>{!token && <p className="connection-note">Sign in to import this file into your account.</p>}<button className="primary-button dialog-submit" disabled={busy || !file}>{busy ? 'Importing…' : token ? 'Import transactions' : 'Continue to sign in'}</button></form>}
      {error && <p role="alert" className="form-error">{error}</p>}
    </div></dialog>
    {toast && <div className="toast" role="status"><Icon name="sparkles" size={21} /><span>{toast}</span><button className="icon-button" aria-label="Dismiss notification" onClick={() => setToast('')}><Icon name="close" size={18} /></button></div>}
  </>;
}
