// Disposable local instance supplied by tests/test_service.py; no test credentials in source.
import assert from 'node:assert/strict';
import { randomBytes } from 'node:crypto';
import { chromium } from 'playwright-core';

const origin = process.env.TRACKER_ORIGIN;
const browser = await chromium.launch({ executablePath: process.env.TRACKER_BROWSER, headless: true });
try {
  const desktop = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await desktop.newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', (err) => errors.push(err.message));
  const password = randomBytes(24).toString('base64url');
  await page.goto(origin);
  // The form trims the proof. An all-space proof reaches the real API as an empty field.
  const proofInput = page.getByLabel('Setup token');
  await proofInput.fill('   ');
  await page.getByLabel('Username').fill('browser.owner');
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Create owner account' }).click();
  await page.getByRole('alert').filter({ hasText: 'Invalid value.' }).waitFor();
  assert.equal(await proofInput.getAttribute('aria-invalid'), 'true');
  await proofInput.fill(process.env.TEST_SETUP_PROOF);
  await page.getByRole('button', { name: 'Create owner account' }).click();
  await page.getByRole('heading', { name: 'Set up banks and cash', exact: true }).waitFor();
  const nav = page.getByRole('navigation', { name: 'Workspace' });
  assert.equal(await nav.getByRole('link').count(), 8);
  await nav.getByRole('link', { name: 'Overview Dashboard' }).click();
  await page.getByRole('heading', { name: 'Overview Dashboard', exact: true }).waitFor();
  for (const title of ['Personal Expense', 'Demat & Investments', 'IPO Manager', 'Settings & Backup']) {
    await nav.getByRole('link', { name: title }).click();
    await page.getByRole('heading', { name: title, exact: true }).waitFor();
  }
  await page.getByLabel('Book currency').selectOption('EUR');
  await page.getByLabel('Date format').selectOption('YYYY-MM-DD');
  await page.getByLabel('Time zone').fill('UTC');
  await page.getByLabel('Appearance').selectOption('dark');
  const save = page.getByRole('button', { name: 'Save preferences' });
  const zone = page.getByLabel('Time zone');
  // Supply distinctive server messages to check field association, not just a generic banner.
  await page.route(
    '**/api/v1/settings',
    (route) =>
      route.fulfill({
        status: 422,
        json: {
          code: 'invalid_input',
          message: 'Check the form values and try again.',
          request_id: 'browser-check',
          field_errors: {
            timezone: 'Time zone was not accepted.',
            currency: 'Currency was not accepted.',
          },
        },
      }),
    { times: 1 },
  );
  await save.click();
  for (const [label, detail] of [
    ['Time zone', 'Time zone was not accepted.'],
    ['Book currency', 'Currency was not accepted.'],
  ]) {
    const input = page.getByLabel(label);
    await page.getByRole('alert').filter({ hasText: detail }).waitFor();
    assert.equal(await input.getAttribute('aria-invalid'), 'true');
    const description = await input.getAttribute('aria-describedby');
    assert.ok(
      description.split(' ').includes(await page.getByText(detail, { exact: true }).getAttribute('id')),
    );
  }
  await save.click();
  await page.getByText('Preferences saved.').waitFor();
  await page.reload();
  await page.getByRole('heading', { name: 'Settings & Backup', exact: true }).waitFor();
  assert.equal(await page.getByLabel('Appearance').inputValue(), 'dark');
  assert.match(await page.locator('.dateline').innerText(), /^\d{4}-\d{2}-\d{2}$/);
  await zone.fill('  asia/kolkata  ');
  const isSettingsPatch = (req) =>
    req.method() === 'PATCH' && new URL(req.url()).pathname === '/api/v1/settings';
  const patch = page.waitForRequest(isSettingsPatch);
  await save.click();
  assert.deepEqual((await patch).postDataJSON(), { timezone: 'Asia/Kolkata' });
  await page.getByText('Preferences saved.').waitFor();
  assert.equal(await zone.inputValue(), 'Asia/Kolkata');
  let extraPatches = 0;
  const countPatch = (req) => {
    if (isSettingsPatch(req)) extraPatches++;
  };
  page.on('request', countPatch);
  await zone.fill(' asia/KOLKATA ');
  await save.click();
  await page.getByText('Preferences are already up to date.').waitFor();
  page.off('request', countPatch);
  assert.equal(extraPatches, 0);
  assert.equal(await zone.inputValue(), 'Asia/Kolkata');
  const secondTab = await desktop.newPage();
  await secondTab.goto(`${origin}/app/accounts`);
  await secondTab.getByRole('heading', { name: 'Bank Accounts & Cash', exact: true }).waitFor();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await page.getByRole('button', { name: 'Sign in' }).waitFor();
  await secondTab.getByRole('button', { name: 'Sign in' }).waitFor();

  const phone = await browser.newPage({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 2,
  });
  phone.setDefaultTimeout(8000);
  phone.on('pageerror', (err) => errors.push(err.message));
  await phone.goto(`${origin}/app/settings`);
  await phone.getByLabel('Username').fill('browser.owner');
  await phone.getByLabel('Password').fill(password);
  await phone.getByRole('button', { name: 'Sign in' }).click();
  await phone.getByRole('heading', { name: 'Settings & Backup', exact: true }).waitFor();
  await phone.getByRole('button', { name: 'Menu' }).click();
  const drawer = phone.getByRole('dialog', { name: 'Navigation' });
  assert.equal(await drawer.getByRole('link').count(), 8);
  await drawer.getByRole('link', { name: 'IPO Manager' }).click();
  await phone.getByRole('heading', { name: 'IPO Manager', exact: true }).waitFor();
  await phone.getByRole('button', { name: 'Menu' }).click();
  await drawer.getByRole('link', { name: 'Settings & Backup' }).click();
  await phone.getByRole('heading', { name: 'Settings & Backup', exact: true }).waitFor();
  assert.equal(await phone.getByLabel('Book currency').inputValue(), 'EUR');
  assert.equal(await phone.getByLabel('Time zone').inputValue(), 'Asia/Kolkata');
  assert.ok(await phone.locator('.dateline').isVisible());
  assert.equal(await phone.locator('html').getAttribute('data-theme'), 'dark');
  assert.ok(await phone.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await phone.getByRole('button', { name: 'Sign out' }).click();
  await phone.getByRole('button', { name: 'Sign in' }).waitFor();
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
