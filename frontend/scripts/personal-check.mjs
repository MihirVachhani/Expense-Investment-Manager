// Full browser workflow against the disposable, real server created by unittest.
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { chromium } from 'playwright-core';

const browser = await chromium.launch({ executablePath: process.env.TRACKER_BROWSER, headless: true });
try {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.setDefaultTimeout(10000);
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const origin = process.env.TRACKER_ORIGIN;
  await page.goto(origin);
  await page.getByLabel('Setup token').fill(process.env.TEST_SETUP_PROOF);
  await page.getByLabel('Username').fill('cash.owner');
  await page.getByLabel('Password').fill(randomBytes(24).toString('hex'));
  await page.getByRole('button', { name: 'Create owner account' }).click();
  const nav = page.getByRole('navigation', { name: 'Workspace' });
  await page.getByRole('heading', { name: 'Set up banks and cash' }).waitFor();
  // A second client changes currency before any posting. Keep the original draft
  // visible and block submission until the owner explicitly starts fresh.
  const session = await (await page.request.get(`${origin}/api/v1/session`)).json();
  const walletOpening = page.getByLabel('Common wallet opening balance');
  await walletOpening.fill('325.50');
  for (const currency of ['USD', 'INR']) {
    const change = await page.request.patch(`${origin}/api/v1/settings`, {
      headers: { Origin: origin, 'X-CSRF-Token': session.csrf_token },
      data: { currency },
    });
    assert.equal(change.status(), 200);
    await page.getByRole('button', { name: 'Refresh book' }).click();
    const clear = page.getByRole('button', { name: `Clear posting drafts and use ${currency}` });
    await clear.waitFor();
    assert.ok(await page.getByRole('button', { name: 'Save opening balances' }).isDisabled());
    if (currency === 'USD') assert.equal(await walletOpening.inputValue(), '325.50');
    await clear.click();
    assert.equal(await walletOpening.inputValue(), '');
  }
  for (const [index, balance] of ['1000', '200', '0'].entries()) {
    const group = page.getByRole('group', { name: `Bank ${index + 1}`, exact: true });
    await group.getByLabel('Account name').fill(`Account ${index + 1}`);
    await group.getByLabel('Bank name').fill(`Institution ${index + 1}`);
    await group.getByLabel('Nickname').fill(`Bank ${index + 1}`);
    await group.getByLabel('Opening balance').fill(balance);
  }
  await page.getByLabel('Common wallet opening balance').fill('100');
  await page.getByRole('button', { name: 'Save opening balances' }).click();
  await page.getByText('Opening balances saved. Your personal book is ready.').waitFor();
  const postButton = page.getByRole('button', { name: 'Post transaction', exact: true });
  async function post(button = postButton) {
    const wait = page.waitForResponse(
      (r) => r.request().method() === 'POST' && new URL(r.url()).pathname === '/api/v1/transactions',
    );
    await button.click();
    const response = await wait;
    assert.equal(response.status(), 200, await response.text());
    const { event_id } = await response.json();
    await page.getByText(`Transaction #${event_id} recorded.`, { exact: true }).waitFor();
    return event_id;
  }
  await page.getByLabel('Account / wallet').selectOption('1');
  await page.getByLabel('Destination', { exact: true }).selectOption('2');
  await page.getByLabel('Amount', { exact: true }).fill('100');
  await page.getByLabel('Transfer fee').fill('1');
  await page.getByLabel('Statement reference').fill('BANK-REF-01');
  let committed, firstKey;
  await page.route(
    '**/api/v1/transactions',
    async (route) => {
      firstKey = route.request().headers()['idempotency-key'];
      const response = await route.fetch();
      assert.equal(response.status(), 200);
      committed = (await response.json()).event_id;
      await route.abort('failed');
    },
    { times: 1 },
  );
  await postButton.click();
  await page.getByRole('button', { name: 'Check submission receipt' }).waitFor();
  const retry = page.waitForRequest(
    (r) => r.method() === 'POST' && new URL(r.url()).pathname === '/api/v1/transactions',
  );
  assert.equal(await post(), committed);
  assert.equal((await retry).headers()['idempotency-key'], firstKey);
  await page.getByLabel('Destination', { exact: true }).selectOption('4');
  await page.getByLabel('Amount', { exact: true }).fill('200');
  await post();
  await nav.getByRole('link', { name: 'Personal Expense' }).click();
  await page.getByText('Manage categories and subcategories', { exact: true }).click();
  await page.getByLabel('Parent category').selectOption({ label: 'Food' });
  await page.getByLabel('Label name').fill('Lunch');
  await page.getByRole('button', { name: 'Save label' }).click();
  await page.getByText('Changes saved.', { exact: true }).waitFor();
  await page.getByLabel('Transaction type').selectOption('income');
  await page.getByLabel('Account / wallet').selectOption('1');
  await page.getByLabel('Category', { exact: true }).selectOption({ label: 'Other' });
  await page.getByLabel('Amount', { exact: true }).fill('500');
  await post();
  await page.getByLabel('Transaction type').selectOption('expense');
  await page.getByLabel('Account / wallet').selectOption('4');
  await page.getByLabel('Category', { exact: true }).selectOption({ label: 'Food' });
  await page.getByLabel('Subcategory', { exact: true }).selectOption({ label: 'Lunch' });
  await page.getByLabel('Amount', { exact: true }).fill('120');
  await page.getByLabel('Description', { exact: true }).fill('Lunch receipt');
  const expense = await post();
  await page.getByRole('button', { name: `Open transaction ${expense}`, exact: true }).click();
  const audit = page.getByRole('region', { name: 'Transaction detail' });
  await audit.getByLabel('Refund received into').selectOption('4');
  await audit.getByLabel('Linked amount').fill('20');
  await post(audit.getByRole('button', { name: 'Post refund' }));
  await page.locator('.metrics').getByText('INR 399.00', { exact: true }).waitFor();
  assert.equal(
    await page
      .locator('.metrics')
      .innerText()
      .then((t) => t.includes('INR 101.00') && t.includes('INR 500.00')),
    true,
  );
  await page.locator('.monthly-chart svg').first().waitFor();
  await page.getByLabel('Statement account').selectOption('4');
  await page.getByRole('columnheader', { name: 'Account change' }).waitFor();
  await page.getByLabel('Daily Spend table').getByText('-120.00', { exact: true }).waitFor();
  await page.reload();
  await page.locator('.metrics').getByText('INR 399.00', { exact: true }).waitFor();
  // Commit on the server, navigate away before the browser receives the reply, then recover the receipt.
  await page.getByLabel('Transaction type').selectOption('transfer');
  await page.getByLabel('Account / wallet').selectOption('1');
  await page.getByLabel('Destination', { exact: true }).selectOption('4');
  await page.getByLabel('Amount', { exact: true }).fill('1');
  let signal, release;
  const serverDone = new Promise((resolve) => {
      signal = resolve;
    }),
    visible = new Promise((resolve) => {
      release = resolve;
    });
  await page.route(
    '**/api/v1/transactions',
    async (route) => {
      const response = await route.fetch();
      assert.equal(response.status(), 200);
      signal((await response.json()).event_id);
      await visible;
      await route.fulfill({ response });
    },
    { times: 1 },
  );
  await postButton.click();
  const lateId = await serverDone;
  await nav.getByRole('link', { name: 'Bank Accounts & Cash' }).click();
  await page.getByRole('heading', { name: 'Bank balances and shared cash' }).waitFor();
  const lateReply = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/transactions'),
  );
  release();
  await lateReply;
  await page.getByLabel('Amount', { exact: true }).fill('7');
  await page.getByRole('button', { name: 'Check submission receipt' }).click();
  await page.getByRole('heading', { name: `Transaction #${lateId}`, exact: true }).waitFor();
  assert.equal(await page.getByLabel('Amount', { exact: true }).inputValue(), '7');
  await page.getByRole('button', { name: 'Acknowledge receipt and clear drafts' }).click();
  assert.equal(await page.getByLabel('Amount', { exact: true }).inputValue(), '');
  await nav.getByRole('link', { name: 'Settings & Backup' }).click();
  assert.ok(await page.getByLabel('Book currency').isDisabled());
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: 'Menu' }).click();
  await page
    .getByRole('dialog', { name: 'Navigation' })
    .getByRole('link', { name: 'Personal Expense' })
    .click();
  await page.getByRole('heading', { name: 'Daily Spend', exact: true }).waitFor();
  await page.locator('.metrics').getByText('INR 399.00', { exact: true }).waitFor();
  assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    'phone layout overflows',
  );
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
