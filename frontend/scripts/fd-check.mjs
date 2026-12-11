import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { chromium } from 'playwright-core';
const browser = await chromium.launch({ executablePath: process.env.TRACKER_BROWSER, headless: true });
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(9000);
  const origin = process.env.TRACKER_ORIGIN,
    headers = { Origin: origin };
  async function seed(path, v, status = 200) {
    const r = await page.request.post(`${origin}/api/v1/${path}`, {
      headers: { ...headers, 'Idempotency-Key': randomUUID() },
      data: v,
    });
    assert.equal(r.status(), status, await r.text());
    return r.json();
  }
  const owner = await seed(
    'setup',
    {
      username: 'fd.owner',
      password: randomBytes(24).toString('hex'),
      setup_token: process.env.TEST_SETUP_PROOF,
    },
    201,
  );
  headers['X-CSRF-Token'] = owner.csrf_token;
  await seed('accounts/setup', {
    currency: 'INR',
    opening_date: '2020-01-01',
    wallet_opening: '0',
    banks: [1, 2, 3].map((i) => ({
      name: `Bank ${i}`,
      bank_name: `Bank ${i}`,
      nickname: `Bank ${i}`,
      opening_balance: '20000',
    })),
  });
  await page.goto(`${origin}/app/deposits`);
  const label = (s) => page.getByLabel(s, { exact: true });
  await label('FD name').fill('Annual deposit');
  await label('FD reference').fill('FD-A');
  await label('Issuing bank').fill('Issuer A');
  await label('Linked bank account').selectOption('1');
  await label('Principal (INR)').fill('10000');
  await label('Annual interest rate (%)').fill('8');
  await label('Start date').fill('2023-01-01');
  await label('Maturity date').fill('2024-01-01');
  await page.getByRole('button', { name: 'Record FD opening' }).click();
  await page.getByText('Annual deposit · FD-A · Due', { exact: true }).click();
  await label('FD action').selectOption('mature');
  await label('Statement date').fill('2024-01-01');
  await label('Statement reference').fill('redeemed');
  await label('New verified interest not previously booked').fill('790');
  await label('Actual bank cash received').fill('10780');
  await label('Documented withholding amount').fill('10');
  await label('Withholding treatment').selectOption('recoverable');
  await page.getByRole('button', { name: 'Record FD event' }).click();
  await page.getByText('Annual deposit · FD-A · Settled', { exact: true }).waitFor();
  const report = await (await page.request.get(`${origin}/api/v1/fixed-deposits`)).json();
  assert.equal(report.earned, '790.00');
  assert.equal(report.deposits[0].actual_maturity, '10780.00');
  assert.equal(report.deposits[0].original_estimate, '10800.00');
  const personal = await (
    await page.request.get(`${origin}/api/v1/dashboards/personal?start=2023-01-01`)
  ).json();
  assert.equal(personal.expense, '0.00');
  assert.equal(personal.income, '0.00');
  assert.equal(personal.book.accounts[0].balance, '20780.00');
} finally {
  await browser.close();
}
