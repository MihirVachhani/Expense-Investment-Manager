// Regression: a refreshed source, an old settlement draft, and a new same-amount fill are distinct intents.
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { chromium } from 'playwright-core';
const browser = await chromium.launch({ executablePath: process.env.TRACKER_BROWSER, headless: true });
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(9000);
  const origin = process.env.TRACKER_ORIGIN;
  const headers = { Origin: origin };
  async function send(path, data, status = 200) {
    const r = await page.request.post(`${origin}/api/v1/${path}`, {
      headers: { ...headers, 'Idempotency-Key': randomUUID() },
      data,
    });
    assert.equal(r.status(), status, await r.text());
    return r.json();
  }
  const owner = await send(
    'setup',
    {
      username: 'draft.owner',
      password: randomBytes(24).toString('hex'),
      setup_token: process.env.TEST_SETUP_PROOF,
    },
    201,
  );
  headers['X-CSRF-Token'] = owner.csrf_token;
  await send('accounts/setup', {
    opening_date: '2024-01-01',
    currency: 'INR',
    wallet_opening: '0',
    banks: [1, 2, 3].map((i) => ({
      name: `Bank ${i}`,
      bank_name: `Bank ${i}`,
      nickname: `Bank ${i}`,
      opening_balance: '1000',
    })),
  });
  await send('demat/setup', {
    date: '2024-01-01',
    currency: 'INR',
    brokers: [1, 2].map((i) => ({
      nickname: `Desk ${i}`,
      broker_name: `Broker ${i}`,
      bank_id: i,
      opening_balance: '1000',
    })),
  });
  const ins = await send(
    'instruments',
    { name: 'Draft stock', symbol: 'DRFT', kind: 'Stock', quantity_scale: 0, price_scale: 2 },
    201,
  );
  const base = { currency: 'INR', broker_id: 1, date: '2024-01-02' };
  const book = (cmd) => send('investments/commands', { ...base, ...cmd });
  const first = await book({
    kind: 'buy',
    instrument_id: ins.id,
    quantity: '1',
    price: '10',
    charges: {},
  });
  await book({ kind: 'buy', instrument_id: ins.id, quantity: '1', price: '20', charges: {} });
  const transfer = await book({ kind: 'ras', bank_id: 1, amount: '100', timing: 'pending' });
  const button = (name) => page.getByRole('button', { name, exact: true }),
    label = (name) => page.getByLabel(name, { exact: true });
  await page.goto(`${origin}/app/investments`);
  await button('Buy & sell').click();
  await label('Trade side').selectOption('sell');
  await label('Quantity').fill('1');
  await label('Execution price per unit').fill('25');
  await label('Sale proceeds').selectOption('available');
  await page.getByText('Assign sale to original acquisitions', { exact: true }).click();
  await label(`Units from #${first.event_id}`).fill('1');
  await book({
    kind: 'sell',
    instrument_id: ins.id,
    quantity: '1',
    price: '25',
    charges: {},
    timing: 'available',
    sources: [{ acquisition_id: first.event_id, quantity: '1' }],
  });
  await button('Refresh investments').click();
  await button('Clear source selection and review sale').waitFor();
  assert.ok(await button('Record sale').isDisabled());
  await button('Clear source selection and review sale').click();
  await button('Funds & settlements').click();
  await label('Cash operation').selectOption('confirmation');
  await label('Outstanding movement').selectOption(String(transfer.event_id));
  await label('Principal amount').fill('40');
  await label('Bank statement reference').fill('unused-draft');
  await book({
    kind: 'confirmation',
    linked_id: transfer.event_id,
    amount: '40',
    expected_remaining: '100',
  });
  await button('Refresh investments').click();
  await page.getByText('Outstanding amounts changed.', { exact: false }).waitFor();
  assert.ok(await button('Record cash movement').isDisabled());
  assert.equal(await label('Principal amount').inputValue(), '40');
  await button('Reload outstanding amounts and clear settlement draft').click();
  await label('Outstanding movement').selectOption(String(transfer.event_id));
  assert.equal(await label('Principal amount').inputValue(), '');
  assert.equal(await label('Bank statement reference').inputValue(), '');
  await button('Buy & sell').click();
  async function draft() {
    await label('Quantity').fill('1');
    await label('Execution price per unit').fill('10');
  }
  await draft();
  let count = 0;
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().endsWith('/investments/commands')) count++;
  });
  await button('Record purchase').evaluate((b) => b.form.requestSubmit());
  assert.equal(count, 0);
  let existing;
  await page.route(
    '**/investments/commands',
    async (route) => {
      const r = await route.fetch();
      assert.equal(r.status(), 200);
      existing = (await r.json()).event_id;
      await route.abort('failed');
    },
    { times: 1 },
  );
  await button('Record purchase').click();
  await button('Check broker receipt').waitFor();
  await button('History').click();
  await button('Buy & sell').click();
  await draft();
  const already = count;
  await button('Record purchase').click();
  await page
    .getByText('Check the earlier submission receipt before posting from a new or changed form.')
    .waitFor();
  assert.equal(count, already);
  await button('Check broker receipt').click();
  await page.getByRole('heading', { name: `Broker event #${existing}`, exact: true }).waitFor();
  assert.equal(await label('Quantity').inputValue(), '1');
  await button('Acknowledge broker receipt and clear drafts').click();
  assert.equal(await label('Quantity').inputValue(), '');
  await draft();
  const posted = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/investments/commands'),
  );
  await button('Record purchase').click();
  const second = await posted;
  assert.equal(second.status(), 200);
  assert.notEqual((await second.json()).event_id, existing);
} finally {
  await browser.close();
}
