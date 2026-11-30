import { expect, test } from '@playwright/test';
import type { Page } from '@playwright/test';

const PASSWORD = 'secret123';
const shot = (page: Page, name: string) => page.screenshot({ path: `screenshots/${name}.png`, fullPage: true });
const menu = async (page: Page, item: string) => {
  await page.getByRole('button', { name: 'More options' }).click();
  await page.locator('#account-menu').getByRole('button', { name: item }).click();
};
const createAccount = async (page: Page, email: string) => {
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'New here? Create an account' }).click();
  await dialog.getByLabel('Email').fill(email);
  await dialog.getByLabel('Password').fill(PASSWORD);
  await dialog.getByRole('button', { name: 'Create account', exact: true }).click();
};
const emptyHeading = (page: Page) => page.getByRole('heading', { name: 'Your twin has no data yet' });
const rows = (page: Page) => page.locator('.transactions-table tbody tr');

let pageErrors: string[] = [];
test.beforeEach(({ page }) => {
  pageErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));
});
test.afterEach(() => expect(pageErrors).toEqual([]));

test('the demo works without an account', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Spending this month' })).toBeVisible();
  await shot(page, '01-demo-overview');
  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  await page.getByRole('button', { name: 'Apply suggested cuts' }).click();
  await expect(rows(page)).toHaveCount(5);
  await page.getByLabel('Category for SWIGGY ORDER').selectOption('Education');
  await expect(page.getByLabel('Category for SWIGGY ORDER')).toHaveValue('Education');
  await shot(page, '02-demo-plan');
});

test('new account: empty state, sample data, corrections, budget and sign-out', async ({ page }) => {
  await page.goto('/');
  await menu(page, 'Connect to backend');
  await createAccount(page, 'flow@example.com');
  await expect(emptyHeading(page)).toBeVisible();
  await expect(page.getByText('Data up to')).toHaveCount(0);
  await shot(page, '03-empty-account');

  await page.getByRole('button', { name: 'Try sample data' }).click();
  await expect(page.getByText('Data up to 14 Nov 2026')).toBeVisible();
  await expect(page.locator('.insight-card')).not.toHaveCount(0);
  await expect(page.locator('.unusual-table tbody tr')).not.toHaveCount(0);
  await shot(page, '04-account-overview');
  for (const panel of ['.insights-panel', '.categories-panel']) {
    const hidden = await page.locator(panel).evaluate(element => element.scrollHeight - element.clientHeight);
    expect(hidden, `${panel} cuts off its content`).toBeLessThanOrEqual(1);
  }
  const amount = (await page.locator('.stat-card', { hasText: 'Budget' }).locator('.stat-value').evaluate(element => {
    const range = document.createRange();
    range.selectNodeContents(element);
    return range.getBoundingClientRect().toJSON();
  }));
  const pencil = (await page.locator('.edit-budget').boundingBox())!;
  const overlaps = pencil.x < amount.right && pencil.x + pencil.width > amount.left && pencil.y < amount.bottom && pencil.y + pencil.height > amount.top;
  expect(overlaps, 'the edit button covers the budget amount').toBe(false);

  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  await expect(page.getByText('Showing 100 of 347 transactions')).toBeVisible();
  await expect(rows(page)).toHaveCount(100);
  await page.getByRole('button', { name: 'Show more' }).click();
  await expect(rows(page)).toHaveCount(200);

  const select = rows(page).locator('select').first();
  await expect(select.locator('option', { hasText: 'Education' })).toHaveCount(1);
  await select.selectOption('Education');
  await expect(page.locator('.twin-stats div', { hasText: 'Corrected by you' }).locator('strong')).toHaveText('1');
  await expect(select).toHaveValue('Education');
  await shot(page, '05-account-plan');

  await menu(page, 'Edit monthly budget');
  await page.getByRole('dialog').getByLabel('Monthly budget (₹)').fill('40000');
  await page.getByRole('button', { name: 'Save budget' }).click();
  await expect(page.getByRole('dialog')).toBeHidden();
  await page.getByRole('tab', { name: 'Overview' }).click();
  await expect(page.getByText('Will exceed')).toBeVisible();

  await page.reload();
  await expect(page.getByText('Will exceed')).toBeVisible();
  await expect(page.getByText('₹40,000').first()).toBeVisible();

  await menu(page, 'Sign out · show demo');
  await expect(page.getByText('Data up to 14 Nov 2026')).toBeVisible();
  await page.getByRole('button', { name: 'More options' }).click();
  await expect(page.locator('.menu-caption')).toHaveText('Reference demo');
});

test('a file chosen before signing in is imported, and all of it is searchable', async ({ page }) => {
  const lines = Array.from({ length: 620 }, (_, i) =>
    i === 0 ? '2026-01-01,OLDEST CORNER SHOP,111' : `2026-${String(2 + (i % 8)).padStart(2, '0')}-${String(1 + (i % 28)).padStart(2, '0')},SWIGGY ${i},${100 + (i % 50)}`);
  await page.goto('/');
  await page.getByRole('button', { name: 'Upload data' }).click();
  await page.locator('input[type=file]').setInputFiles({ name: 'big.csv', mimeType: 'text/csv', buffer: Buffer.from(['Date,Description,Amount', ...lines].join('\n')) });
  await page.getByRole('button', { name: 'Continue to sign in' }).click();
  await createAccount(page, 'big@example.com');
  await expect(page.getByRole('dialog').getByText('big.csv')).toBeVisible();
  await page.getByRole('button', { name: 'Import transactions' }).click();
  await expect(page.getByRole('dialog')).toBeHidden();

  await page.getByRole('tab', { name: 'Plan & Adapt' }).click();
  await expect(page.getByText('Showing 100 of 620 transactions')).toBeVisible();
  await page.getByLabel('Search transactions').fill('oldest');
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page).first()).toContainText('OLDEST CORNER SHOP');
});

test('a wrong password is reported', async ({ page }) => {
  await page.goto('/');
  await menu(page, 'Connect to backend');
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Email').fill('nobody@example.com');
  await dialog.getByLabel('Password').fill(PASSWORD);
  await dialog.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(dialog.getByRole('alert')).toHaveText('Wrong email or password');
});

test('an expired session signs out and asks to sign in again', async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('doppel-token', 'expired'));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Connect your account' })).toBeVisible();
  await expect(page.getByRole('status')).toContainText('Your session expired');
});

test('an unreachable backend shows an error that can be retried', async ({ page }) => {
  await page.goto('/');
  await menu(page, 'Connect to backend');
  await createAccount(page, 'retry@example.com');
  await expect(emptyHeading(page)).toBeVisible();

  await page.route('**/api/dashboard', route => route.abort());
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Could not load your data' })).toBeVisible();
  await page.unroute('**/api/dashboard');
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(emptyHeading(page)).toBeVisible();
});

test('the layout fits a phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await menu(page, 'Connect to backend');
  await createAccount(page, 'phone@example.com');
  await expect(emptyHeading(page)).toBeVisible();
  await shot(page, '06-phone-empty');
  await page.getByRole('button', { name: 'Try sample data' }).click();
  await expect(page.getByRole('heading', { name: 'Spending this month' })).toBeVisible();
  await shot(page, '07-phone-overview');
});
