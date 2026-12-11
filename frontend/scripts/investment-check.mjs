// Real manual-ledger journey. Only the prerequisite personal openings use the authenticated API.
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({ executablePath: process.env.TRACKER_BROWSER, headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
  page.setDefaultTimeout(9000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const origin = process.env.TRACKER_ORIGIN;
  await page.goto(origin);
  await page.getByLabel('Setup token').fill(process.env.TEST_SETUP_PROOF);
  await page.getByLabel('Username').fill('invest.owner');
  await page.getByLabel('Password').fill(randomBytes(24).toString('hex'));
  await page.getByRole('button', { name: 'Create owner account' }).click();
  await page.getByRole('heading', { name: 'Set up banks and cash' }).waitFor();
  const session = await (await page.request.get(`${origin}/api/v1/session`)).json();
  async function seed(path, data) {
    const r = await page.request.post(`${origin}/api/v1/${path}`, {
      headers: {
        Origin: origin,
        'X-CSRF-Token': session.csrf_token,
        'Idempotency-Key': randomBytes(16).toString('hex'),
      },
      data,
    });
    assert.equal(r.status(), 200, await r.text());
    return r.json();
  }
  await seed('accounts/setup', {
    currency: 'INR',
    opening_date: '2024-01-01',
    wallet_opening: '0',
    banks: [1, 2, 3].map((i) => ({
      name: `Bank ${i}`,
      bank_name: `Institution ${i}`,
      nickname: `Bank ${i}`,
      opening_balance: '10000',
    })),
  });
  const legacy = await seed('transactions', {
    currency: 'INR',
    date: '2024-01-02',
    kind: 'investment',
    source_id: 1,
    amount: '200',
    reference: 'legacy-funding',
  });
  const button = (name) => page.getByRole('button', { name, exact: true });
  const label = (name) => page.getByLabel(name, { exact: true });
  await page
    .getByRole('navigation', { name: 'Workspace' })
    .getByRole('link', { name: 'Demat & Investments' })
    .click();
  for (const i of [1, 2]) {
    const g = page.getByRole('group', { name: `Demat account ${i}`, exact: true });
    await g.getByLabel('Account nickname').fill(`Demat ${i}`);
    await g.getByLabel('Broker name').fill(`Broker ${i}`);
    await g.getByLabel('Linked bank').selectOption(String(i));
    await g.getByLabel('Opening available funds').fill(i === 1 ? '12000' : '0');
  }
  await button('Save broker openings').click();
  await page.getByText('Both broker accounts are ready.').waitFor();
  await button('Configuration').click();
  async function addInstrument(name, symbol, type, qs) {
    await label('Instrument name').fill(name);
    await label('Symbol').fill(symbol);
    await label('Instrument type').selectOption(type);
    await label('Exchange (optional)').fill('NSE');
    await label('Quantity decimal places').fill(qs);
    const wait = page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/instruments') && r.request().method() === 'POST',
    );
    await button('Add instrument').click();
    const r = await wait;
    assert.equal(r.status(), 201, await r.text());
    return (await r.json()).id;
  }
  const stock = await addInstrument('Ledger Stock', 'SAMP', 'Stock', '0'),
    etf = await addInstrument('Ledger ETF', 'FUND', 'ETF', '3');
  async function post(name) {
    const wait = page.waitForResponse(
      (r) => r.url().endsWith('/investments/commands') && r.request().method() === 'POST',
    );
    await button(name).click();
    const r = await wait;
    assert.equal(r.status(), 200, await r.text());
    const { event_id } = await r.json();
    await page.getByText(`Broker event #${event_id} recorded.`, { exact: true }).waitFor();
    return event_id;
  }
  await label('Holding broker').selectOption('2');
  await label('Holding instrument').selectOption(String(etf));
  await label('Opening quantity').fill('1.500');
  await label('Total historical cost').fill('15');
  await post('Record opening holding');
  await button('Funds & settlements').click();
  await label('Cash operation').selectOption('match');
  await label('Outstanding movement').selectOption(String(legacy.event_id));
  await label('Principal amount').fill('200');
  await post('Record cash movement');
  for (const [kind, amount] of [
    ['deposit', '1000'],
    ['withdrawal', '300'],
    ['ras', '200'],
  ]) {
    await label('Cash operation').selectOption(kind);
    await label('Confirm linked bank').selectOption('1');
    await label('Destination credit').selectOption('available');
    await label('Principal amount').fill(amount);
    if (kind === 'deposit') await label('Bank statement reference').fill('additional-deposit');
    await post('Record cash movement');
  }
  await button('Buy & sell').click();
  const fill = async (side, q, price, timing) => {
    await label('Trade side').selectOption(side);
    await label('Trade instrument').selectOption(String(stock));
    await label('Quantity').fill(q);
    await label('Execution price per unit').fill(price);
    if (timing) await label('Sale proceeds').selectOption(timing);
  };
  await fill('buy', '20', '500');
  for (const l of ['Brokerage', 'STT', 'GST', 'Stamp duty', 'Other charges']) await label(l).fill('1');
  await button('Preview fill').click();
  await page.getByText('Total purchase cost: 10005.00').waitFor();
  for (const l of ['Brokerage', 'STT', 'GST', 'Stamp duty', 'Other charges']) await label(l).fill('0');
  const buy = await post('Record purchase');
  await fill('sell', '10', '600', 'available');
  await page.getByText('Assign sale to original acquisitions', { exact: true }).click();
  await label(`Units from #${buy}`).fill('10');
  let committed, key;
  await page.route(
    '**/investments/commands',
    async (route) => {
      key = route.request().headers()['idempotency-key'];
      const r = await route.fetch();
      assert.equal(r.status(), 200);
      committed = (await r.json()).event_id;
      await route.abort('failed');
    },
    { times: 1 },
  );
  await button('Record sale').click();
  await button('Check broker receipt').waitFor();
  const retry = page.waitForRequest(
    (r) => r.url().endsWith('/investments/commands') && r.method() === 'POST',
  );
  assert.equal(await post('Record sale'), committed);
  assert.equal((await retry).headers()['idempotency-key'], key);
  await button('Dashboard').click();
  await page
    .getByRole('region', { name: 'Stock holdings table' })
    .getByText('Partially Sold', { exact: true })
    .waitFor();
  await button('Buy & sell').click();
  await fill('sell', '10', '650', 'pending');
  const last = await post('Record sale');
  await button('Funds & settlements').click();
  await label('Cash operation').selectOption('release');
  await label('Statement release total').fill('6500');
  await label(`Release from sale #${last}`).fill('6500');
  await post('Record cash movement');
  await button('Dashboard').click();
  await page.locator('.metrics').getByText('INR 2500.00', { exact: true }).waitFor();
  await page.locator('.metrics').getByText('INR 15200.00', { exact: true }).waitFor();
  await page
    .getByRole('region', { name: 'Stock holdings table' })
    .getByText('Closed', { exact: true })
    .waitFor();
  await page
    .getByRole('region', { name: 'ETF holdings table' })
    .getByText('1.500', { exact: true })
    .first()
    .waitFor();
  await button('History').click();
  await label('History view').selectOption('trades');
  await label('Filter broker').selectOption('1');
  await label('Filter instrument').selectOption(String(stock));
  await button(`Inspect broker event ${last}`).click();
  const detail = page.getByRole('region', { name: 'Broker event detail' });
  await detail.getByText('Acquisition links (weighted-average basis)').waitFor();
  await detail.getByRole('button', { name: `#${buy}`, exact: true }).click();
  await detail.getByRole('heading', { name: `Broker event #${buy}`, exact: true }).waitFor();
  await page.reload();
  await page.locator('.metrics').getByText('INR 2500.00', { exact: true }).waitFor();
  const personal = await (
    await page.request.get(`${origin}/api/v1/dashboards/personal?start=2024-01-01`)
  ).json();
  assert.equal(personal.income, '0.00');
  assert.equal(personal.expense, '0.00');
  assert.equal(personal.book.accounts[0].balance, '9300.00');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('heading', { name: 'Stock holdings', exact: true }).waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
