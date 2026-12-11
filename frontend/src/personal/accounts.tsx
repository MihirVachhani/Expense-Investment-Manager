import type { FormEvent } from 'react';
import { Field } from '../components';
import { dateLabel, useFinance, type S } from './state';

export function Onboarding() {
  const { book, draftCurrency, submit, busy } = useFinance();
  async function setup(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const get = (k: string) => String(data.get(k) ?? '').trim();
    await submit({
      setup: {
        opening_date: get('day'),
        currency: draftCurrency,
        wallet_opening: get('wallet'),
        banks: [1, 2, 3].map((i) => ({
          name: get(`name${i}`),
          bank_name: get(`bank${i}`),
          nickname: get(`nick${i}`),
          opening_balance: get(`amount${i}`),
          active: get(`status${i}`) === 'active',
        })),
      },
    });
  }
  return (
    <section className="panel">
      <p className="eyebrow">FIRST FINANCIAL ENTRY</p>
      <h2>Set up banks and cash</h2>
      <p>
        Enter the balances at the start of your ledger in {draftCurrency}. Enter zero explicitly where
        appropriate. Later corrections are separate transactions. To use a different currency, visit{' '}
        <a href="/app/settings">Settings</a> before saving these openings.
      </p>
      <form onSubmit={setup}>
        <fieldset disabled={busy} className="plain-fields">
          <Field label="Opening date">
            {(p) => (
              <input {...p} name="day" type="date" required max={book.today} defaultValue={book.today} />
            )}
          </Field>
          {[1, 2, 3].map((i) => (
            <fieldset key={i} className="bank-opening">
              <legend>Bank {i}</legend>
              <div className="fields-grid">
                <Field label="Account name">
                  {(p) => <input {...p} name={`name${i}`} required maxLength={80} />}
                </Field>
                <Field label="Bank name">
                  {(p) => <input {...p} name={`bank${i}`} required maxLength={80} />}
                </Field>
                <Field label="Nickname">
                  {(p) => <input {...p} name={`nick${i}`} required maxLength={80} />}
                </Field>
                <Field label="Opening balance">
                  {(p) => (
                    <input {...p} name={`amount${i}`} required inputMode="decimal" maxLength={21} />
                  )}
                </Field>
                <Field label="Account status">
                  {(p) => (
                    <select {...p} name={`status${i}`}>
                      <option value="active">Active</option>
                      <option value="inactive">Inactive</option>
                    </select>
                  )}
                </Field>
              </div>
            </fieldset>
          ))}
          <Field
            label="Common wallet opening balance"
            hint="One shared cash wallet for all three banks."
          >
            {(p) => <input {...p} name="wallet" required inputMode="decimal" maxLength={21} />}
          </Field>
          <button className="primary">Save opening balances</button>
        </fieldset>
      </form>
    </section>
  );
}

export function AccountCards({
  accounts,
  currency,
  onStatement,
}: {
  accounts: S['AccountView'][];
  currency: string;
  onStatement: (id: number) => void;
}) {
  const { session } = useFinance();
  return (
    <div className="balance-cards">
      {accounts.map((a) => (
        <article className="balance-card" key={a.id}>
          <p className="eyebrow">
            {a.kind === 'wallet' ? 'COMMON CASH WALLET' : a.bank_name} ·{' '}
            {a.active ? 'Active' : 'Inactive'}
          </p>
          <h3>{a.nickname}</h3>
          <strong>
            {currency} {a.balance}
          </strong>
          <p>
            {a.name}
            {a.kind === 'bank' && (
              <>
                <br />
                Available {a.available} · Blocked {a.blocked}
              </>
            )}
            <br />
            Opening {a.opening_balance} · {dateLabel(a.opening_date, session.preferences.date_format)}
          </p>
          <button
            onClick={() => {
              onStatement(a.id);
              document.getElementById('daily-spend')?.scrollIntoView();
            }}
          >
            View statement
          </button>
        </article>
      ))}
    </div>
  );
}

function EditBank({ bank }: { bank: S['AccountView'] }) {
  const { update, busy } = useFinance();
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const d = new FormData(e.currentTarget);
    await update(`accounts/${bank.id}`, 'PATCH', {
      name: String(d.get('name')),
      bank_name: String(d.get('bank')),
      nickname: String(d.get('nickname')),
      active: d.get('status') === 'active',
    });
  }
  return (
    <details className="edit-bank">
      <summary>Edit {bank.nickname}</summary>
      <form onSubmit={save}>
        <div className="fields-grid">
          <Field label="Account name">
            {(p) => <input {...p} name="name" defaultValue={bank.name} maxLength={80} required />}
          </Field>
          <Field label="Bank name">
            {(p) => <input {...p} name="bank" defaultValue={bank.bank_name} maxLength={80} required />}
          </Field>
          <Field label="Nickname">
            {(p) => (
              <input {...p} name="nickname" defaultValue={bank.nickname} maxLength={80} required />
            )}
          </Field>
          <Field label="Account status">
            {(p) => (
              <select {...p} name="status" defaultValue={bank.active ? 'active' : 'inactive'}>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            )}
          </Field>
        </div>
        <button disabled={busy}>Save bank details</button>
      </form>
    </details>
  );
}
export function Accounts({ onStatement }: { onStatement: (id: number) => void }) {
  const { book } = useFinance();
  return (
    <section className="panel">
      <p className="eyebrow">AVAILABLE FUNDS · {book.as_of}</p>
      <h2>Bank balances and shared cash</h2>
      <AccountCards accounts={book.accounts} currency={book.currency} onStatement={onStatement} />
      <p>
        Transfers in transit:{' '}
        <b>
          {book.currency} {book.transfer_in_transit}
        </b>{' '}
        · Investment funding awaiting broker reconciliation:{' '}
        <b>
          {book.currency} {book.investment_funding}
        </b>
      </p>
      {book.accounts
        .filter((a) => a.kind === 'bank')
        .map((a) => (
          <EditBank key={`${a.id}:${a.name}:${a.bank_name}:${a.nickname}:${a.active}`} bank={a} />
        ))}
    </section>
  );
}
