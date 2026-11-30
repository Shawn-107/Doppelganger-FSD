import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

const PASSWORD = 'secret123';
const rupees = (value: number) => `₹${Math.round(value).toLocaleString('en-IN')}`;
const amountOf = (text: string) => Number(text.replace(/[^\d.-]/g, ''));
const rows = (page: Page) => page.locator('.transactions-table tbody tr');
const card = (page: Page, label: string) => page.locator('.stat-card', { hasText: label }).locator('.stat-value');
const summary = (page: Page, label: string) => page.locator('.summary-item', { hasText: label }).locator('strong');
const slider = (page: Page, category: string) => page.getByLabel(`${category} spending cut`);

let counter = 0;
/** Creates an account through the API and opens the app already signed in to it. */
async function signedIn(page: Page, csv?: string) {
  const email = `controls${Date.now()}${counter++}@example.com`;
  const registered = await page.request.post('/api/auth/register', { data: { email, password: PASSWORD } });
  const { token } = await registered.json();
  const headers = { Authorization: `Bearer ${token}` };
  const loaded = csv === undefined
    ? await page.request.post('/api/demo/load?variant=bank', { headers })
    : await page.request.post('/api/transactions/upload', { headers, multipart: { file: { name: 't.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) } } });
  expect(loaded.ok()).toBeTruthy();
  await page.addInitScript(value => sessionStorage.setItem('doppel-token', value), token);
  await page.goto('/');
  return { headers, email };
}

/** Everything on screen must fit: no sideways page scroll, and no panel hiding part of its content. */
async function expectNothingCutOff(page: Page, where: string) {
  const problems = await page.evaluate(() => {
    const found: string[] = [];
    const extra = document.documentElement.scrollWidth - window.innerWidth;
    if (extra > 1) found.push(`page is ${extra}px too wide`);
    for (const panel of document.querySelectorAll<HTMLElement>('.panel, .insight-card, .track-card')) {
      const style = getComputedStyle(panel);
      const tall = panel.scrollHeight - panel.clientHeight;
      const wide = panel.scrollWidth - panel.clientWidth;
      if (style.overflowY === 'hidden' && tall > 2) found.push(`${panel.className}: ${tall}px hidden below`);
      if (style.overflowX === 'hidden' && wide > 2) found.push(`${panel.className}: ${wide}px hidden to the side`);
    }
    for (const value of document.querySelectorAll<HTMLElement>('.stat-value, .summary-item strong, .twin-stats strong')) {
      const box = value.closest<HTMLElement>('.stat-card, .summary-item, .twin-stats > div')!.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(value);
      const over = range.getBoundingClientRect().right - box.right;
      if (over > 1) found.push(`"${value.textContent}" overflows its box by ${Math.round(over)}px`);
    }
    const touches = (a: DOMRect, b: DOMRect) => a.left < b.right - 1 && a.right > b.left + 1 && a.top < b.bottom - 1 && a.bottom > b.top + 1;
    const badge = document.querySelector('.budget-status');
    const figure = badge?.closest('.stat-card')?.querySelector('.stat-value');
    if (badge && figure) {
      const range = document.createRange();
      range.selectNodeContents(figure);
      if (touches(range.getBoundingClientRect(), badge.getBoundingClientRect())) found.push('the budget badge covers the amount');
    }
    const chart = document.querySelector('.spending-chart');
    if (chart && chart.scrollLeft === 0) {
      const edge = chart.closest('.panel')!.getBoundingClientRect().left;
      const clipped = [...chart.querySelectorAll('svg text')].filter(label => label.getBoundingClientRect().left < edge - 1);
      if (clipped.length) found.push(`${clipped.length} chart labels are clipped, e.g. "${clipped[0].textContent}"`);
    }
    for (const input of document.querySelectorAll('.slider-control input')) {
      const box = input.getBoundingClientRect();
      if (box.right > window.innerWidth || box.width < 70) {
        found.push(`a spending slider is unusable: ${Math.round(box.width)}px wide, ending at ${Math.round(box.right)}px`);
        break;
      }
    }
    return found;
  });
  expect(problems, where).toEqual([]);
}

let pageErrors: string[] = [];
test.beforeEach(({ page }) => {
  pageErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  page.on('console', message => { if (message.type() === 'error' && !message.text().startsWith('Failed to load resource')) pageErrors.push(message.text()); });
});
test.afterEach(() => expect(pageErrors).toEqual([]));

test('overview numbers match the API', async ({ page }) => {
  const { headers } = await signedIn(page);
  const d = await (await page.request.get('/api/dashboard', { headers })).json();
  await expect(card(page, 'Spent so far')).toHaveText(rupees(d.forecast.spent_so_far));
  await expect(card(page, 'Forecast month-end')).toHaveText(rupees(d.forecast.forecast_total));
  await expect(card(page, 'Budget')).toHaveText(rupees(d.budget));
  await expect(card(page, 'Safe daily limit')).toHaveText(rupees(d.forecast.suggested_daily_limit));
  await expect(page.locator('.insight-card')).toHaveCount(d.insights.insights.length);
  await expect(page.locator('.unusual-table tbody tr')).toHaveCount(d.anomalies.length);
  await expect(page.locator('.bar-group')).toHaveCount(Math.min(d.monthly_totals.length, 6));
  await expect(page.locator('.category-legend-row')).toHaveCount(d.category_this_month.length);
  await expect(page.locator('.donut-total')).toHaveText(rupees(d.forecast.spent_so_far));
});

test('twin vs you shows each past prediction beside what was spent', async ({ page }) => {
  const { headers } = await signedIn(page);
  const history = (await (await page.request.get('/api/dashboard', { headers })).json()).twin_history;
  expect(history.months.length).toBeGreaterThan(0);
  const table = page.locator('.history-table tbody tr');
  await expect(table).toHaveCount(history.months.length);
  const latest = history.months.at(-1);
  await expect(table.first()).toContainText(rupees(latest.predicted));
  await expect(table.first()).toContainText(rupees(latest.actual));
  await expect(table.first()).toContainText(latest.error_pct > 0 ? 'too high' : 'too low');
  await expect(page.locator('.history-summary')).toContainText(`off by ${Math.round(history.twin_miss_pct)}%`);
  await expect(page.locator('.history-summary')).toContainText('on its 15th');
  await page.locator('.history-panel').screenshot({ path: 'screenshots/twin-account.png' });
});

test('twin vs you waits for enough history', async ({ page }) => {
  await signedIn(page, 'Date,Description,Amount\n2026-07-15,SWIGGY,250\n');
  await expect(page.getByText('three complete months of history')).toBeVisible();
});

test('the demo twin figures follow from its monthly totals', async ({ page }) => {
  await page.goto('/');
  const table = page.locator('.history-table tbody tr');
  await expect(table).toHaveCount(3);
  // Newest first: October, September, August.
  for (const [i, [predicted, actual]] of [[66800, 65000], [61900, 70000], [55200, 48000]].entries()) {
    await expect(table.nth(i)).toContainText(rupees(predicted));
    await expect(table.nth(i)).toContainText(rupees(actual));
  }
  await expect(page.locator('.history-summary')).toContainText('off by 12%');
  await expect(page.locator('.history-summary')).toContainText('off by 19%');
});

test('charts respond to the pointer', async ({ page }) => {
  const { headers } = await signedIn(page);
  const d = await (await page.request.get('/api/dashboard', { headers })).json();
  const chart = page.locator('.spending-chart svg');
  await chart.locator('rect').nth(2).hover();
  await expect(chart.getByText('Day 3', { exact: true })).toBeVisible();
  await expect(chart.locator('.tooltip-value')).toHaveText(rupees(d.forecast.path[2].actual));
  await chart.locator('rect').nth(25).hover();
  await expect(chart.locator('.tooltip-value')).toHaveText(rupees(d.forecast.path[25].projected));
  const first = d.category_this_month[0];
  await page.locator('.category-legend-row').first().hover();
  await expect(page.locator('.donut-total')).toHaveText(rupees(first.amount));
});

test('sliders, suggested cuts and reset agree with the what-if API', async ({ page }) => {
  const { headers } = await signedIn(page);
  await page.request.put('/api/budget', { headers, data: { monthly_budget: 45000 } });
  await page.reload();
  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  const d = await (await page.request.get('/api/dashboard', { headers })).json();

  await page.getByRole('button', { name: 'Reset sliders' }).click();
  await expect(summary(page, 'Total saved')).toHaveText('₹0');
  await expect(summary(page, 'New forecast')).toHaveText(rupees(d.forecast.forecast_total));
  await expect(page.locator('.summary-status')).toHaveText('Over budget');

  await slider(page, 'Food').fill('50');
  await slider(page, 'Shopping').fill('100');
  const what = await (await page.request.post('/api/whatif', { headers, data: { cuts: { Food: 50, Shopping: 100 } } })).json();
  const saved = amountOf(await summary(page, 'Total saved').innerText());
  expect(Math.abs(saved - what.total_saved)).toBeLessThanOrEqual(2);
  const after = amountOf(await summary(page, 'New forecast').innerText());
  expect(Math.abs(after - what.new_forecast_total)).toBeLessThanOrEqual(2);

  await page.getByRole('button', { name: 'Apply suggested cuts' }).click();
  const suggested = amountOf(await summary(page, 'Total saved').innerText());
  expect(Math.abs(suggested - d.recommendation.total_saves)).toBeLessThanOrEqual(3);
  expect(d.recommendation.achievable).toBe(true);
  await expect(page.locator('.summary-status')).toHaveText('Within budget');
});

test('fixed costs cannot be cut', async ({ page }) => {
  await page.goto('/#plan');
  await expect(slider(page, 'Bills')).toBeDisabled();
  await expect(rows(page)).toHaveCount(5);
  await expect(page.locator('.cuts-table tbody tr').last()).toContainText('Fixed cost');
});

test('category filter, search and needs-review narrow the list', async ({ page }) => {
  const { headers } = await signedIn(page);
  const all = (await (await page.request.get('/api/transactions?limit=500', { headers })).json()).items;
  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  await expect(page.getByText(`Showing 100 of ${all.length} transactions`)).toBeVisible();
  const filter = page.getByLabel('Filter transactions by category');

  const food = all.filter((t: any) => t.category === 'Food');
  await filter.selectOption('Food');
  await expect(rows(page)).toHaveCount(Math.min(food.length, 100));
  await page.getByLabel('Search transactions').fill('swiggy');
  await expect(rows(page)).toHaveCount(Math.min(food.filter((t: any) => /swiggy/i.test(t.description)).length, 100));
  await page.getByLabel('Search transactions').fill('nothing matches this');
  await expect(page.getByText('No transactions match your search.')).toBeVisible();

  await page.getByLabel('Search transactions').fill('');
  await filter.selectOption('Income');
  await expect(rows(page)).toHaveCount(all.filter((t: any) => t.kind === 'income').length);
  await filter.selectOption('All categories');

  const unsure = all.filter((t: any) => t.category_source === 'model' && (t.category === 'Other' || t.confidence < .95));
  expect(unsure.length).toBeGreaterThan(0);
  const review = page.getByRole('button', { name: 'Needs review' });
  await review.click();
  await expect(review).toHaveAttribute('aria-pressed', 'true');
  await expect(rows(page)).toHaveCount(Math.min(unsure.length, 100));
  await review.click();
  await expect(rows(page)).toHaveCount(100);
});

test('demo budget and corrections survive a reload', async ({ page }) => {
  await page.goto('/#plan');
  await page.getByLabel('Category for IRCTC').selectOption('Shopping');
  await page.getByRole('button', { name: 'More options' }).click();
  await page.getByRole('button', { name: 'Edit monthly budget' }).click();
  await page.getByLabel('Monthly budget (₹)').fill('60000');
  await page.getByRole('button', { name: 'Save budget' }).click();
  await page.reload();
  await expect(page.getByLabel('Category for IRCTC')).toHaveValue('Shopping');
  await page.getByRole('tab', { name: 'Overview' }).click();
  await expect(card(page, 'Budget')).toHaveText('₹60,000');
});

test('the demo numbers agree with each other', async ({ page }) => {
  await page.goto('/');
  // 75,000 budget - 42,300 spent over the 16 days left; the projected line passes 75,000 on day 29.
  await expect(card(page, 'Safe daily limit')).toHaveText('₹2,044');
  await expect(page.getByText('Expected to cross on day 29')).toBeVisible();
  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  const remaining = await page.locator('.cuts-table tbody tr td:nth-child(2)').allInnerTexts();
  // What is still expected to be spent adds up to the forecast minus what is already spent.
  expect(remaining.reduce((sum, text) => sum + amountOf(text), 0)).toBe(78000 - 42300);
  await expect(page.locator('.twin-stats div', { hasText: 'Corrected by you' }).locator('strong')).toHaveText('16');
});

test('an exceeded budget is described in the past tense', async ({ page }) => {
  const { headers } = await signedIn(page);
  await page.request.put('/api/budget', { headers, data: { monthly_budget: 10000 } });
  await page.reload();
  await expect(page.getByText(/Crossed on day \d+/)).toBeVisible();
  await expect(page.getByText('Over budget', { exact: true })).toBeVisible();
  await expect(card(page, 'Safe daily limit')).toHaveText('₹0');
});

test('menus and dialogs close, and tabs follow the address', async ({ page }) => {
  await page.goto('/');
  const menu = page.locator('#account-menu');
  const more = page.getByRole('button', { name: 'More options' });
  await more.click();
  await page.keyboard.press('Escape');
  await expect(menu).toBeHidden();
  await more.click();
  await page.getByRole('heading', { name: 'Spending this month' }).click();
  await expect(menu).toBeHidden();

  const dialog = page.getByRole('dialog');
  for (const close of [
    () => page.getByRole('button', { name: 'Close dialog' }).click(),
    () => page.keyboard.press('Escape'),
    () => page.mouse.click(5, 5),
  ]) {
    await page.getByRole('button', { name: 'Upload data' }).click();
    await expect(dialog).toBeVisible();
    await close();
    await expect(dialog).toBeHidden();
  }

  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  await expect(page).toHaveURL(/#plan$/);
  await page.goBack();
  await expect(page.getByRole('heading', { name: 'Spending this month' })).toBeVisible();
  await page.goto('/#plan');
  await page.getByRole('link', { name: 'Spending Doppelgänger overview' }).click();
  await expect(page.getByRole('heading', { name: 'Spending this month' })).toBeVisible();
});

test('registration and upload problems are explained', async ({ page }) => {
  const { email } = await signedIn(page);
  await page.getByRole('button', { name: 'Upload data' }).click();
  const dialog = page.getByRole('dialog');
  const file = page.locator('input[type=file]');
  await file.setInputFiles({ name: 'bad.csv', mimeType: 'text/csv', buffer: Buffer.from('Foo,Bar\n1,2\n') });
  await dialog.getByRole('button', { name: 'Import transactions' }).click();
  await expect(dialog.getByRole('alert')).toContainText('No date column');
  await file.setInputFiles({ name: 'huge.csv', mimeType: 'text/csv', buffer: Buffer.alloc(5 * 1024 * 1024 + 1, 'a') });
  await expect(dialog.getByRole('alert')).toContainText('smaller than 5 MB');
  await expect(dialog.getByRole('button', { name: 'Import transactions' })).toBeDisabled();

  await file.setInputFiles({ name: 'ok.csv', mimeType: 'text/csv', buffer: Buffer.from('Date,Description,Amount\n2026-11-13,EXTRA,50\n,broken,1\n') });
  await dialog.getByRole('button', { name: 'Import transactions' }).click();
  await expect(page.getByRole('status')).toContainText('1 transactions imported. 1 rows skipped.');
  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  await expect(page.getByText('Showing 100 of 348 transactions')).toBeVisible();

  await page.getByRole('button', { name: 'Upload data' }).click();
  await file.setInputFiles({ name: 'only.csv', mimeType: 'text/csv', buffer: Buffer.from('Date,Description,Amount\n2026-11-13,ONLY ONE,50\n') });
  await dialog.getByLabel('Replace existing transactions').check();
  await dialog.getByRole('button', { name: 'Import transactions' }).click();
  await expect(rows(page)).toHaveCount(1);

  await page.getByRole('button', { name: 'More options' }).click();
  await page.getByRole('button', { name: 'Sign out · show demo' }).click();
  await page.getByRole('button', { name: 'More options' }).click();
  await page.getByRole('button', { name: 'Connect to backend' }).click();
  await dialog.getByRole('button', { name: 'New here? Create an account' }).click();
  await dialog.getByLabel('Email').fill(email);
  await dialog.getByLabel('Password').fill(PASSWORD);
  await dialog.getByRole('button', { name: 'Create account', exact: true }).click();
  await expect(dialog.getByRole('alert')).toContainText('already exists');
});

test('one account never shows another account’s data', async ({ page }) => {
  await signedIn(page, 'Date,Description,Amount\n2026-07-15,FIRST PERSON SECRET,999\n');
  await page.getByRole('button', { name: 'More options' }).click();
  await page.getByRole('button', { name: 'Sign out · show demo' }).click();
  await page.getByRole('button', { name: 'More options' }).click();
  await page.getByRole('button', { name: 'Connect to backend' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'New here? Create an account' }).click();
  await dialog.getByLabel('Email').fill(`second${Date.now()}@example.com`);
  await dialog.getByLabel('Password').fill(PASSWORD);
  await page.evaluate(() => sessionStorage.clear());
  await dialog.getByRole('button', { name: 'Create account', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your twin has no data yet' })).toBeVisible();
  await expect(page.getByText('FIRST PERSON SECRET')).toHaveCount(0);
});

test('transfers are shown but not counted as spending', async ({ page }) => {
  await signedIn(page, 'Date,Description,Amount,Category\n2026-07-02,SWIGGY,300,Food\n2026-07-03,TO SAVINGS,20000,Savings\n2026-07-04,PAID RAVI,700,Other\n');
  await expect(card(page, 'Spent so far')).toHaveText('₹1,000');
  await expect(page.getByText('Excludes ₹20,000 in transfers')).toBeVisible();
  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  await expect(page.getByLabel('Category for TO SAVINGS')).toHaveValue('Transfers');
  await page.getByLabel('Category for PAID RAVI').selectOption('Transfers');
  await expect(page.getByRole('status')).toContainText('Updated PAID RAVI');
  await page.getByRole('tab', { name: 'Overview' }).click();
  await expect(card(page, 'Spent so far')).toHaveText('₹300');
  await expect(page.getByText('Excludes ₹20,700 in transfers')).toBeVisible();
});

const AWKWARD: Record<string, string> = {
  'only transfers': 'Date,Description,Amount,Category\n2026-07-03,TO SAVINGS,20000,Savings\n',
  'one transaction': 'Date,Description,Amount\n2026-07-15,SWIGGY,250\n',
  'last day of the month': 'Date,Description,Amount\n2026-07-31,SWIGGY,250\n',
  'first day of the month': 'Date,Description,Amount\n2026-07-01,SWIGGY,250\n',
  'very large amounts': 'Date,Description,Amount\n2026-06-15,A,987654321\n2026-07-15,B,987654321\n',
  'long names and many categories': 'Date,Description,Amount,Category\n' + Array.from({ length: 20 }, (_, i) =>
    `2026-07-${String(i + 1).padStart(2, '0')},${'EXTREMELYLONGMERCHANTNAME'.repeat(4)},${100 + i},Household And Utility Services ${i}`).join('\n') + '\n',
};
for (const [name, csv] of Object.entries(AWKWARD)) {
  test(`unusual data renders cleanly: ${name}`, async ({ page }) => {
    await signedIn(page, csv);
    await expect(page.getByRole('heading', { name: 'Spending this month' })).toBeVisible();
    await expect(page.locator('body')).not.toContainText(/NaN|Infinity|undefined/);
    expect(await page.locator('svg [d*="NaN"], svg [cy="NaN"], svg [y="NaN"]').count()).toBe(0);
    await expectNothingCutOff(page, `${name}: overview`);
    await page.screenshot({ path: `screenshots/awkward-${name.replaceAll(' ', '-')}.png`, fullPage: true });
    await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
    await expect(rows(page).first()).toBeVisible();
    await expect(page.locator('body')).not.toContainText(/NaN|Infinity|undefined/);
    await expectNothingCutOff(page, `${name}: plan`);
  });
}

for (const width of [360, 390, 768, 1024, 1280, 1440, 1920]) {
  test(`layout at ${width}px wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/');
    await expectNothingCutOff(page, 'demo overview');
    await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
    await expectNothingCutOff(page, 'demo plan');
    await signedIn(page);
    await page.getByRole('tab', { name: 'Overview' }).click();
    await expect(page.locator('.insight-card').first()).toBeVisible();
    await page.screenshot({ path: `screenshots/width-${width}-overview.png`, fullPage: true });
    const sideways = await page.locator('.history-panel .table-scroll').evaluate(e => e.scrollWidth - e.clientWidth);
    expect(sideways, 'twin table needs sideways scrolling').toBeLessThanOrEqual(1);
    await expectNothingCutOff(page, 'account overview');
    await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
    await expect(rows(page).first()).toBeVisible();
    await page.screenshot({ path: `screenshots/width-${width}-plan.png` });
    await expectNothingCutOff(page, 'account plan');
  });
}
