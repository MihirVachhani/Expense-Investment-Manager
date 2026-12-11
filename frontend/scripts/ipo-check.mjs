import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({ executablePath: process.env.TRACKER_BROWSER, headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1150, height: 900 } });
  page.setDefaultTimeout(10000);
  const origin = process.env.TRACKER_ORIGIN,
    head = { Origin: origin };
  const session = await page.request.post(`${origin}/api/v1/setup`, {
    headers: head,
    data: {
      username: 'ipo.owner',
      password: randomBytes(24).toString('hex'),
      setup_token: process.env.TEST_SETUP_PROOF,
    },
  });
  assert.equal(session.status(), 201);
  head['X-CSRF-Token'] = (await session.json()).csrf_token;
  const opening = await page.request.post(`${origin}/api/v1/accounts/setup`, {
    headers: { ...head, 'Idempotency-Key': randomUUID() },
    data: {
      currency: 'INR',
      opening_date: '2020-01-01',
      wallet_opening: '0',
      banks: [1, 2, 3].map((i) => ({
        name: `Bank ${i}`,
        bank_name: `Bank ${i}`,
        nickname: `Bank ${i}`,
        opening_balance: '30000',
      })),
    },
  });
  assert.equal(opening.status(), 200);
  const button = (name) => page.getByRole('button', { name, exact: true }),
    label = (name) => page.getByLabel(name, { exact: true });
  const fill = (name, v) => label(name).fill(v);
  async function submit(name, path, status = 200) {
    const [r] = await Promise.all([
      page.waitForResponse(
        (r) => r.url() === `${origin}/api/v1/${path}` && r.request().method() === 'POST',
      ),
      button(name).click(),
    ]);
    assert.equal(r.status(), status, await r.text());
    return r.json();
  }
  const report = async () => (await page.request.get(`${origin}/api/v1/dashboards/ipo`)).json();
  await page.goto(`${origin}/app/ipo`);
  await button('Issues & applications').click();
  await fill('IPO name', 'Example issue');
  await fill('Stock symbol', 'EXAMPLE');
  await fill('Opening date', '2024-01-01');
  await fill('Closing date', '2024-01-03');
  await fill('Scheduled allotment date', '2024-01-04');
  await fill('Scheduled listing date', '2024-01-08');
  await fill('Price band low per share', '190');
  await fill('Price band high per share', '197');
  await fill('Shares per lot', '38');
  await submit('Create issue', 'ipos', 201);
  await label('Applicant and ownership').selectOption('friend_receivable');
  await fill('Friend name', 'Example friend');
  await fill('Friend applying Demat alias', 'External Demat');
  await fill('Friend subscription payment account', 'External bank');
  await label('Owner bank sending advance').selectOption('1');
  await label('Subscription funding rail').selectOption('lien');
  await fill('Application date', '2024-01-02');
  await fill('Applied lots', '2');
  await fill('IPO Price — total application amount', '14972');
  await fill('Value — original rounded advance', '15000');
  await fill('Application reference', 'application-1');
  await submit('Save original application', 'ipo-applications');
  await button('Application ledger').click();
  async function event(k, ref, fields = {}, choice) {
    await label('Settlement event').selectOption(k);
    await fill('Event date', '2024-01-04');
    await fill('Event statement reference', ref);
    if (choice) await label('Allotment status').selectOption(choice);
    for (const [name, value] of Object.entries(fields)) await fill(name, value);
    await submit('Post IPO event', 'ipo-applications/1/events');
    await button('Review latest and clear event draft').click();
  }
  await event('advance', 'advance-1', { 'Movement amount': '15000' });
  await event('fund', 'hold-1', { 'Movement amount': '14972' });
  await event('outcome', 'result-1', {}, 'Not Allotted');
  await event('refund', 'unblock-1', { 'Movement amount': '14972' });
  await button('Friend receipts & fills').click();
  await label('Settlement person').selectOption('Example friend');
  async function payment(ref, total, p, g, agree, final) {
    await fill('Settlement date', '2024-01-10');
    await fill('Settlement statement reference', ref);
    await label('Receiving owner bank').selectOption('2');
    await fill('Actual total cash received', total);
    await fill('Principal returned #1', p);
    await fill('Profit received #1', g);
    if (agree) await fill('Cumulative profit agreement #1', agree);
    if (final) await label('Final agreement #1').check();
  }
  await payment('receipt-1', '6500', '6000', '500', '3000', true);
  // The first reply is lost after commit. Recover the receipt before submitting another installment.
  await page.route(
    '**/api/v1/ipo-receipts',
    async (route) => {
      const r = await route.fetch();
      assert.equal(r.status(), 200);
      await route.abort('failed');
    },
    { times: 1 },
  );
  await button('Post split receipt').click();
  await button('Check submission receipt').click();
  await button('Acknowledge receipt and clear drafts').click();
  const first = (await report()).applications[0];
  assert.equal(first.outstanding_principal, '9000.00');
  assert.equal(first.outstanding_profit, '2500.00');
  await button('Friend receipts & fills').click();
  await label('Settlement person').selectOption('Example friend');
  await payment('receipt-2', '11500', '9000', '2500', null, false);
  await submit('Post split receipt', 'ipo-receipts');
  await button('Application ledger').click();
  await page.locator('dd').getByText('Completed', { exact: true }).waitFor();
  const settled = (await report()).applications[0];
  assert.deepEqual(
    [
      settled.ipo_price,
      settled.value,
      settled.principal_returned,
      settled.profit_received,
      settled.outstanding_principal,
      settled.settlement_status,
    ],
    ['14972.00', '15000.00', '15000.00', '3000.00', '0.00', 'Completed'],
  );
  assert.equal(settled.history.filter((e) => e.action === 'Principal / profit received').length, 2);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2),
    'Phone layout overflows the viewport',
  );
} finally {
  await browser.close();
}
