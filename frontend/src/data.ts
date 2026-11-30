export interface Transaction {
  id: number;
  date: string;
  description: string;
  amount: number;
  kind: string;
  category: string;
  category_source: string;
  confidence?: number;
}

export interface Dashboard {
  empty: boolean;
  as_of: string;
  month: string;
  budget: number | null;
  forecast: {
    day_of_month: number;
    days_in_month: number;
    spent_so_far: number;
    forecast_total: number;
    forecast_low: number;
    forecast_high: number;
    budget_cross_day: number | null;
    suggested_daily_limit: number | null;
    months_used: number;
    path: { day: number; actual: number | null; projected: number | null }[];
  };
  monthly_totals: { month: string; spent: number }[];
  /** Moved to savings or between accounts this month. Not part of any spending figure. */
  transfers_this_month?: number;
  category_this_month: { category: string; amount: number; share: number }[];
  expected_remaining_by_category: Record<string, number>;
  anomalies: { id: number; date: string; description: string; category: string; amount: number; times_typical: number; reason: string }[];
  insights: { insights: { title: string; detail: string; effect_ratio: number; driver: string }[]; note?: string };
  recommendation: { suggestions: { category: string; suggested_cut_percent: number }[] };
  /** What the forecast would have said on `day` of past months, beside what was spent. */
  twin_history?: {
    day: number;
    months: { month: string; predicted: number; actual: number; error_pct: number }[];
    twin_miss_pct: number | null;
    usual_miss_pct: number | null;
    note: string | null;
  };
}

export interface ModelStatus {
  user_corrections: number;
  cv_accuracy: number | null;
  by_source: Record<string, number>;
}

export const colors: Record<string, string> = {
  Food: '#b35df4', Shopping: '#f570ba', Groceries: '#63e77c', Transport: '#599df3',
  Entertainment: '#ffc34d', Other: '#a8a5bd', Health: '#2fae9a', Rent: '#7c6fe0', Bills: '#d6d162', Income: '#74ea79',
  Education: '#4fd6c4', Subscriptions: '#ff8a65', Transfers: '#8fa3bf',
};
/** Offered in the demo. A connected account gets its list from the backend. */
export const demoCategories = ['Bills', 'Education', 'Entertainment', 'Food', 'Groceries', 'Health', 'Other', 'Rent', 'Shopping', 'Subscriptions', 'Transfers', 'Transport'];
const extraColors = ['#e57373', '#4dd0e1', '#aed581', '#ffb74d', '#9575cd', '#f06292', '#7986cb', '#c0ca33', '#4db6ac', '#a1887f'];
/** Categories from imported files get a colour chosen by their name, so it stays the same everywhere. */
export const categoryColor = (category: string) =>
  colors[category] || extraColors[[...category].reduce((hash, ch) => (hash * 31 + ch.charCodeAt(0)) >>> 0, 0) % extraColors.length];
export const money = (value: number) => `₹${Math.round(value).toLocaleString('en-IN')}`;
/** A compact amount for chart labels: ₹750, ₹4.5K, ₹54K, ₹2.5 L, ₹3 Cr. */
export const shortMoney = (value: number) => {
  const rounded = (n: number) => Number(n.toFixed(n < 10 ? 2 : n < 100 ? 1 : 0)).toLocaleString('en-IN');
  if (value >= 1e7) return `₹${rounded(value / 1e7)} Cr`;
  if (value >= 1e5) return `₹${rounded(value / 1e5)} L`;
  if (value >= 1e4) return `₹${Math.round(value / 1e3)}K`;
  if (value >= 1e3) return `₹${rounded(value / 1e3)}K`;
  return money(value);
};
/** The smallest round number (1, 2, 2.5 or 5 times a power of ten) that is at least `minimum`. */
export const niceStep = (minimum: number) => {
  const magnitude = 10 ** Math.floor(Math.log10(minimum));
  return [1, 2, 2.5, 5, 10].map(m => m * magnitude).find(step => step >= minimum) ?? 10 * magnitude;
};
export const dateLabel = (date: string, year = true) => new Date(`${date}T12:00:00`).toLocaleDateString('en-GB', {
  day: '2-digit', month: 'short', ...(year ? { year: 'numeric' } : {}),
});

export const demoTransactions: Transaction[] = [
  { id: 1, date: '2026-11-14', description: 'SWIGGY ORDER', amount: 842, kind: 'expense', category: 'Food', category_source: 'model', confidence: .94 },
  { id: 2, date: '2026-11-12', description: 'IRCTC', amount: 3240, kind: 'expense', category: 'Transport', category_source: 'rule', confidence: 1 },
  { id: 3, date: '2026-11-10', description: 'APOLLO HOSPITALS', amount: 5800, kind: 'expense', category: 'Health', category_source: 'user', confidence: 1 },
  { id: 4, date: '2026-11-08', description: 'AMAZON LAPTOP BAG', amount: 4299, kind: 'expense', category: 'Shopping', category_source: 'imported', confidence: 1 },
  { id: 5, date: '2026-11-01', description: 'SALARY CREDIT', amount: 80000, kind: 'income', category: 'Income', category_source: 'imported', confidence: 1 },
];
const actual = [0, 4200, 7600, 9300, 11100, 15100, 16800, 17900, 21800, 23800, 26600, 33000, 37200, 42300];
export const demoDashboard: Dashboard = {
  empty: false, as_of: '2026-11-14', month: '2026-11', budget: 75000,
  forecast: {
    day_of_month: 14, days_in_month: 30, spent_so_far: 42300, forecast_total: 78000,
    forecast_low: 74000, forecast_high: 82000, budget_cross_day: 29, suggested_daily_limit: 2044, months_used: 6,
    path: Array.from({ length: 30 }, (_, i) => ({ day: i + 1, actual: i < 14 ? actual[i] : null, projected: i >= 14 ? 42300 + (78000 - 42300) * (i - 13) / 16 : null })),
  },
  monthly_totals: [54000, 60000, 48000, 70000, 65000, 42300].map((spent, i) => ({ month: `2026-${String(i + 6).padStart(2, '0')}`, spent })),
  category_this_month: [
    { category: 'Food', amount: 12690, share: .30 }, { category: 'Shopping', amount: 8460, share: .20 },
    { category: 'Groceries', amount: 7190, share: .17 }, { category: 'Transport', amount: 5070, share: .12 },
    { category: 'Entertainment', amount: 3380, share: .08 }, { category: 'Other', amount: 5510, share: .13 },
  ],
  expected_remaining_by_category: { Food: 7400, Groceries: 4800, Transport: 2600, Shopping: 5200, Entertainment: 2400, Other: 6000, Bills: 7300 },
  anomalies: [
    { ...demoTransactions[1], times_typical: 3.1, reason: 'Higher than usual' },
    { ...demoTransactions[2], times_typical: 4.2, reason: 'Unusual medical bill' },
    { ...demoTransactions[3], times_typical: 3.6, reason: 'Large purchase' },
  ],
  insights: { insights: [
    { title: 'Your weekend spending is 2.9× higher than weekdays.', detail: 'Your weekend spending is 2.9× higher than weekdays.', effect_ratio: 2.9, driver: 'dow' },
    { title: 'Spending rises after payday', detail: '~34% increase in the 3 days after salary credit.', effect_ratio: 1.34, driver: 'days_since_payday' },
  ] },
  recommendation: { suggestions: Object.entries({ Food: 10, Groceries: 10, Transport: 10, Shopping: 25, Entertainment: 20, Other: 10 }).map(([category, suggested_cut_percent]) => ({ category, suggested_cut_percent })) },
  // Actual totals match monthly_totals above; the misses are the medians of the three months shown.
  twin_history: { day: 15, twin_miss_pct: 11.6, usual_miss_pct: 18.8, note: null, months: [
    { month: '2026-08', predicted: 55200, actual: 48000, error_pct: 15 },
    { month: '2026-09', predicted: 61900, actual: 70000, error_pct: -11.6 },
    { month: '2026-10', predicted: 66800, actual: 65000, error_pct: 2.8 },
  ] },
};
export const demoModel: ModelStatus = { user_corrections: 16, cv_accuracy: .92, by_source: { model: 56, rule: 18, imported: 10, user: 16 } };
