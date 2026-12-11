import { useEffect, useState, type FormEvent } from 'react';
import { Field, Notice } from '../components';
import { dateLabel, query, useFinance, useRead, type Command, type S } from './state';

function Audit({ id, select }: { id: number; select: (id: number | null) => void }) {
  const { revision, expired, book, draftCurrency, session, submit, busy } = useFinance();
  const result = useRead<S['EventDetail']>(`transactions/${id}`, revision, expired);
  const [kind, setKind] = useState(''),
    [amount, setAmount] = useState(''),
    [reason, setReason] = useState(''),
    [reference, setReference] = useState(''),
    [date, setDate] = useState(book.today),
    [source, setSource] = useState('');
  if (!result) return <Notice>Loading journal entry…</Notice>;
  if (!result.data) return <Notice error>{result.error}</Notice>;
  const d = result.data,
    row = d.event,
    actions: string[] = [];
  if (d.remaining && !/^0(?:\.0+)?$/.test(d.remaining))
    actions.push(row.kind === 'expense' ? 'refund' : 'confirmation');
  if (d.can_reverse) actions.push('reversal');
  const chosen = actions.includes(kind) ? kind : actions[0];
  const active = book.accounts.filter((a) => a.active);
  async function record(e: FormEvent) {
    e.preventDefault();
    const base = { currency: draftCurrency, date, linked_id: id, description: reason };
    let command: Command;
    if (chosen === 'refund')
      command = {
        ...base,
        kind: 'refund',
        source_id: Number(source || active[0]?.id),
        amount,
        reference: reference.trim() || null,
      };
    else if (chosen === 'confirmation')
      command = { ...base, kind: 'confirmation', amount, reference: reference.trim() || null };
    else if (chosen === 'reversal') command = { ...base, kind: 'reversal' };
    else return;
    if (await submit({ command })) {
      setAmount('');
      setReason('');
      setReference('');
    }
  }
  return (
    <section className="audit-sheet" aria-label="Transaction detail">
      <div className="section-head">
        <h3>Transaction #{id}</h3>
        <button onClick={() => select(null)}>Close detail</button>
      </div>
      <p>
        {row.kind} · {dateLabel(row.date, session.preferences.date_format)} · {row.account}
        {row.destination ? ` → ${row.destination}` : ''}
        <br />
        {row.description}
      </p>
      <p>
        Entered {d.recorded_at} · {row.currency} {row.amount}
        {row.reference ? ` · Reference: ${row.reference}` : ''}
      </p>
      <table>
        <caption>Signed journal lines · debit positive</caption>
        <thead>
          <tr>
            <th>Ledger account</th>
            <th>Signed amount</th>
          </tr>
        </thead>
        <tbody>
          {d.lines.map((l) => (
            <tr key={l.code}>
              <td>{l.account}</td>
              <td className="money">{l.signed_amount}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!d.lines.length && <p>Explicit zero opening; there are no cash legs.</p>}
      <div className="action-row">
        {row.broker_account && (
          <a href={`/app/investments?event=${row.id}`}>
            Open {row.broker_account} ledger entry #{row.id}
          </a>
        )}
        {row.linked_id && (
          <button onClick={() => select(row.linked_id)}>Original #{row.linked_id}</button>
        )}
        {row.reversed_by && (
          <button onClick={() => select(row.reversed_by)}>Reversed by #{row.reversed_by}</button>
        )}
        {d.related.map((n) => (
          <button key={n} onClick={() => select(n)}>
            Linked #{n}
          </button>
        ))}
      </div>
      {d.remaining !== null && (
        <p>
          {row.kind === 'expense' ? 'Remaining refundable' : 'Awaiting destination credit'}:{' '}
          <strong>
            {row.currency} {d.remaining}
          </strong>
        </p>
      )}
      {actions.length > 0 && (
        <form onSubmit={record} aria-label="Linked action">
          <fieldset className="plain-fields" disabled={busy}>
            <div className="fields-grid">
              <Field label="Linked action">
                {(p) => (
                  <select {...p} value={chosen} onChange={(e) => setKind(e.target.value)}>
                    {actions.map((a) => (
                      <option key={a} value={a}>
                        {a === 'refund'
                          ? 'Record refund'
                          : a === 'confirmation'
                            ? 'Confirm destination credit'
                            : 'Reverse entry'}
                      </option>
                    ))}
                  </select>
                )}
              </Field>
              <Field label="Action date">
                {(p) => (
                  <input
                    {...p}
                    type="date"
                    min={row.date}
                    max={book.today}
                    required
                    value={date}
                    onChange={(e) => setDate(e.target.value)}
                  />
                )}
              </Field>
              {chosen !== 'reversal' && (
                <Field label="Linked amount">
                  {(p) => (
                    <input
                      {...p}
                      required
                      inputMode="decimal"
                      maxLength={21}
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                    />
                  )}
                </Field>
              )}
              {chosen === 'refund' && (
                <Field label="Refund received into">
                  {(p) => (
                    <select
                      {...p}
                      required
                      value={source || active[0]?.id || ''}
                      onChange={(e) => setSource(e.target.value)}
                    >
                      {active.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.nickname}
                        </option>
                      ))}
                    </select>
                  )}
                </Field>
              )}
              <Field label={chosen === 'reversal' ? 'Reversal reason' : 'Action note'}>
                {(p) => (
                  <input
                    {...p}
                    required={chosen === 'reversal'}
                    value={reason}
                    maxLength={500}
                    onChange={(e) => setReason(e.target.value)}
                  />
                )}
              </Field>
              {chosen !== 'reversal' && (
                <Field
                  label="Receipt reference"
                  hint="Optional unique reference on the receiving account."
                >
                  {(p) => (
                    <input
                      {...p}
                      maxLength={80}
                      value={reference}
                      onChange={(e) => setReference(e.target.value)}
                    />
                  )}
                </Field>
              )}
            </div>
            <button>
              {chosen === 'refund'
                ? 'Post refund'
                : chosen === 'confirmation'
                  ? 'Post confirmation'
                  : 'Post reversal'}
            </button>
          </fieldset>
        </form>
      )}
    </section>
  );
}

export type StatementFilter = { account: string; start: string; end: string };

export function DailySpend({
  filter,
  setFilter,
  selected,
  select,
}: {
  filter: StatementFilter;
  setFilter: (filter: StatementFilter) => void;
  selected: number | null;
  select: (id: number | null) => void;
}) {
  const { book, session, revision, expired } = useFinance();
  const { account, start, end } = filter;
  const [cursor, setCursor] = useState<number | null>(null);
  useEffect(() => {
    setCursor(null);
  }, [account, start, end, revision]);
  const result = useRead<S['SpendPage']>(
    query('daily-spend', { source_id: account, start, end, cursor, limit: 40 }),
    revision,
    expired,
  );
  return (
    <section className="panel" id="daily-spend">
      <p className="eyebrow">TRANSACTION HISTORY</p>
      <h2>Daily Spend</h2>
      <div className="finance-filters">
        <Field label="Statement account">
          {(p) => (
            <select
              {...p}
              value={account}
              onChange={(e) => setFilter({ ...filter, account: e.target.value })}
            >
              <option value="">All accounts</option>
              {book.accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.nickname}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Ledger from">
          {(p) => (
            <input
              {...p}
              type="date"
              value={start}
              onChange={(e) => setFilter({ ...filter, start: e.target.value })}
            />
          )}
        </Field>
        <Field label="Ledger through">
          {(p) => (
            <input
              {...p}
              type="date"
              value={end}
              onChange={(e) => setFilter({ ...filter, end: e.target.value })}
            />
          )}
        </Field>
      </div>
      {result?.error ? (
        <Notice error>{result.error}</Notice>
      ) : !result?.data ? (
        <Notice>Loading transactions…</Notice>
      ) : (
        <>
          <div className="table-scroll" role="region" aria-label="Daily Spend table" tabIndex={0}>
            <table>
              <caption>Latest first · select a date to inspect or correct its entry</caption>
              <thead>
                <tr>
                  {[
                    'Date',
                    'Day',
                    'Month',
                    'Year',
                    'Transaction Type',
                    'Category',
                    'Subcategory',
                    'Payment Mode',
                    'Account / Wallet',
                    'Amount',
                    'Description',
                    ...(account ? ['Account change'] : []),
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.data.items.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <button
                        className="row-link"
                        onClick={() => select(r.id)}
                        aria-label={`Open transaction ${r.id}`}
                      >
                        {dateLabel(r.date, session.preferences.date_format)}
                        <small>#{r.id}</small>
                      </button>
                    </td>
                    <td>{r.day}</td>
                    <td>{r.month}</td>
                    <td>{r.year}</td>
                    <td>
                      {r.transaction_type}
                      <small>
                        {r.broker_action ?? r.kind}
                        {r.reversed_by ? ' · reversed' : ''}
                      </small>
                    </td>
                    <td>{r.category || '—'}</td>
                    <td>{r.subcategory || '—'}</td>
                    <td>{r.mode || '—'}</td>
                    <td>
                      {r.account}
                      {r.broker_account && <small>Broker: {r.broker_account}</small>}
                      {r.destination && <small>→ {r.destination}</small>}
                    </td>
                    <td className="money">
                      {r.currency} {r.amount}
                      {!/^[-+]?0(?:\.0+)?$/.test(r.fee) && <small>Fee {r.fee}</small>}
                    </td>
                    <td>{r.description || '—'}</td>
                    {account && <td className="money">{r.account_change ?? '—'}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!result.data.items.length && <p>No entries match these filters.</p>}
          <div className="action-row">
            {cursor !== null && <button onClick={() => setCursor(null)}>Newest entries</button>}
            {result.data.next_cursor !== null && (
              <button onClick={() => setCursor(result.data!.next_cursor)}>Older entries</button>
            )}
          </div>
        </>
      )}
      {selected !== null && <Audit key={selected} id={selected} select={select} />}
    </section>
  );
}
