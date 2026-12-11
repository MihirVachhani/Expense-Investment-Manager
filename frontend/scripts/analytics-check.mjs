// Real owner session, actual postings, two tabs, and an independent HTTP writer on a disposable book.
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({ executablePath: process.env.TRACKER_BROWSER, headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1250, height: 900 } }),
    page = await context.newPage();
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const origin = process.env.TRACKER_ORIGIN,
    head = { Origin: origin };
  async function write(path, data, status = 200) {
    const r = await context.request.post(`${origin}/api/v1/${path}`, {
      headers: { ...head, 'Idempotency-Key': randomUUID() },
      data,
    });
    assert.equal(r.status(), status, await r.text());
    return r.json();
  }
  const owner = await write(
    'setup',
    {
      username: 'analytics.owner',
      password: randomBytes(24).toString('hex'),
      setup_token: process.env.TEST_SETUP_PROOF,
    },
    201,
  );
  head['X-CSRF-Token'] = owner.csrf_token;
  const label = (s, p = page) => p.getByLabel(s, { exact: true }),
    button = (s, p = page) => p.getByRole('button', { name: s, exact: true });
  async function metric(name, value, p = page) {
    await p
      .locator('.metrics > div')
      .filter({ has: p.getByText(name, { exact: true }) })
      .getByText(value, { exact: true })
      .waitFor({ timeout: 22000 });
  }
  await page.goto(`${origin}/app/overview`);
  await metric('Net worth', 'INR 0.00');
  await page.getByText(/No journal entries through/).waitFor();
  await write('accounts/setup', {
    currency: 'INR',
    opening_date: '2024-01-01',
    wallet_opening: '50',
    banks: ['5000', '1000', '2000'].map((n, i) => ({
      name: `Bank ${i + 1}`,
      nickname: `Bank ${i + 1}`,
      bank_name: `Bank ${i + 1}`,
      opening_balance: n,
    })),
  });
  // No click, navigation, direct UI signal or refresh here. Detect a commit made outside the browser app.
  await metric('Net worth', 'INR 8050.00');
  const cash = (kind, date, n, category = 1) =>
    write('transactions', {
      currency: 'INR',
      kind,
      date,
      amount: n,
      category_id: category,
      source_id: 1,
      mode: 'UPI',
    });
  await cash('income', '2024-01-20', '200');
  await cash('expense', '2024-01-21', '100');
  for (let i = 0; i < 31; i++) await cash('expense', '2024-02-01', '1', 2);
  await write('demat/setup', {
    currency: 'INR',
    date: '2024-01-01',
    brokers: ['500', '300'].map((n, i) => ({
      nickname: `Desk ${i + 1}`,
      broker_name: `Broker ${i + 1}`,
      bank_id: i + 1,
      opening_balance: n,
    })),
  });
  const instruments = [];
  for (const [kind, symbol] of [
    ['Stock', 'AAA'],
    ['ETF', 'BBB'],
  ])
    instruments.push(
      await write(
        'instruments',
        { name: `Test ${kind}`, symbol, kind, quantity_scale: 0, price_scale: 2 },
        201,
      ),
    );
  for (const inst of instruments)
    await write('investments/commands', {
      kind: 'buy',
      currency: 'INR',
      date: '2024-01-15',
      broker_id: 1,
      instrument_id: inst.id,
      quantity: '5',
      price: '10',
      charges: { brokerage: '1' },
    });
  const sale = await write('investments/commands', {
    kind: 'sell',
    currency: 'INR',
    date: '2024-02-02',
    broker_id: 1,
    instrument_id: instruments[1].id,
    quantity: '2',
    price: '20',
    charges: { gst: '1' },
    timing: 'pending',
  });
  const offer = await write(
    'ipos',
    {
      name: 'Report issue',
      currency: 'INR',
      instrument_id: instruments[0].id,
      open_date: '2024-01-01',
      close_date: '2024-01-05',
      band_low: '10',
      band_high: '12',
      lot_size: 10,
    },
    201,
  );
  for (const [i, name] of ['First applicant', 'Second applicant'].entries()) {
    await write('ipo-applications', {
      currency: 'INR',
      offer_id: offer.id,
      ownership: 'friend_receivable',
      friend: name,
      apply_account: 'External custody',
      external_payment_account: 'External payment',
      bank_id: 2,
      rail: 'lien',
      date: '2024-01-03',
      applied_lots: 1,
      ipo_price: '120',
      value: '125',
      reference: `A-${i}`,
    });
    await write(`ipo-applications/${i + 1}/events`, {
      currency: 'INR',
      action: 'advance',
      date: '2024-01-03',
      amount: '125',
      reference: `Transfer-${i}`,
    });
  }
  await write('ipo-receipts', {
    currency: 'INR',
    date: '2024-02-03',
    bank_id: 3,
    reference: 'Receipt',
    amount: '52',
    splits: [{ app_id: 1, principal: '50', profit: '2', entitlement: '5' }],
  });
  await page.goto(`${origin}/app/personal`);
  await label('Period selection').selectOption('year');
  await label('Report year').fill('2024');
  await metric('Income', 'INR 200.00');
  await metric('Net expenses', 'INR 131.00');
  await page.locator('.monthly-chart svg').first().waitFor();
  await label('Dashboard category').selectOption('2');
  await metric('Net expenses', 'INR 31.00');
  await page.goto(`${origin}/app/investments`);
  await label('Period selection').selectOption('month');
  await label('Report month').fill('2024-02');
  await label('Dashboard instrument').selectOption(String(instruments[1].id));
  await metric('Realized P&L', 'INR 18.60');
  await page
    .getByRole('region', { name: 'ETF transactions', exact: true })
    .getByText('39.00', { exact: true })
    .waitFor();
  await page.getByRole('link', { name: `#${sale.event_id}`, exact: true }).click();
  await page.getByRole('heading', { name: `Source event #${sale.event_id}` }).waitFor();
  await page.goto(`${origin}/app/ipo`);
  await label('Filter applicant').selectOption('friend:1');
  await label('Period selection').selectOption('month');
  await label('Report month').fill('2024-02');
  await metric('Outstanding principal', 'INR 75.00');
  await metric('Profit received', 'INR 2.00');
  await page.getByRole('link', { name: 'Settlement receipts report' }).click();
  await page
    .getByRole('region', { name: 'Filtered report rows' })
    .getByText('52.00', { exact: true })
    .waitFor();
  assert.equal(new URL(page.url()).searchParams.get('applicant'), 'friend:1');
  await label('Report').selectOption('personal');
  await label('Period selection').selectOption('month');
  await label('Report month').fill('2024-02');
  await label('Attributed account').selectOption('cash:1');
  await label('Category').selectOption('2');
  await label('Transaction type').selectOption('expense');
  await button('Apply filters').click();
  await page.getByText(/Rows 1–30 of 31/).waitFor();
  await metric('Net expenses', 'INR 31.00');
  await button('Next page').click();
  await page.getByText(/Rows 31–31 of 31/).waitFor();
  await button('Previous page').click();
  await page.reload();
  await page.getByText(/Rows 1–30 of 31/).waitFor();
  await page.goto(`${origin}/app/overview?as_of=2024-02-29`);
  await metric('Net worth', 'INR 8942.60');
  await page.getByRole('link', { name: 'IPO receivables', exact: true }).click();
  await metric('Closing balance', 'INR 203.00');
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2));
  // Exercise a real cross-tab commit without navigating or refocusing the reading tab afterward.
  const other = await context.newPage();
  await other.goto(`${origin}/app/personal`);
  await label('Transaction type', other).selectOption('income');
  await label('Account / wallet', other).selectOption('1');
  await label('Category', other).selectOption('1');
  await label('Amount', other).fill('6');
  await page.goto(`${origin}/app/overview`);
  await page.bringToFront();
  await metric('Net worth', 'INR 8942.60');
  const committed = other.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/transactions'),
  );
  await button('Post transaction', other).evaluate((b) => b.form.requestSubmit(b));
  assert.equal((await committed).status(), 200);
  await metric('Net worth', 'INR 8948.60');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2));
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
