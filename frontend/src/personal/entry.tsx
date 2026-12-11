import { useState, type FormEvent } from 'react';
import { Field } from '../components';
import { useFinance, type Command } from './state';

type Kind = 'income' | 'expense' | 'transfer' | 'investment' | 'adjustment';
const labels: Record<Kind, string> = {
  income: 'Income / cash received',
  expense: 'Expense / cash spent',
  transfer: 'Transfer / cash withdrawal',
  investment: 'Investment funding reference',
  adjustment: 'Balance adjustment',
};

export function EntryForm({ initial }: { initial: Kind }) {
  const { book, draftCurrency, categories, submit, busy, problem } = useFinance();
  const [kind, setKind] = useState<Kind>(initial),
    [source, setSource] = useState(book.accounts.find((a) => a.active)?.id ?? 4);
  const [to, setTo] = useState(4),
    [category, setCategory] = useState(categories.find((c) => c.active)?.id ?? 0);
  const [method, setMethod] = useState<'UPI' | 'Debit Card'>('UPI'),
    [amount, setAmount] = useState(''),
    [fee, setFee] = useState('0');
  const [date, setDate] = useState(book.today),
    [description, setDescription] = useState(''),
    [reference, setReference] = useState(''),
    [delayed, setDelayed] = useState(false),
    [sub, setSub] = useState('');
  const available = book.accounts.filter(
    (a) => a.active && (kind !== 'investment' || a.kind === 'bank'),
  );
  const from = available.some((a) => a.id === source) ? source : available[0]?.id;
  const targets = book.accounts.filter((a) => a.active && a.id !== from);
  const destination = targets.some((a) => a.id === to) ? to : targets[0]?.id;
  const cat = categories.find((c) => c.id === category && c.active) ?? categories.find((c) => c.active);
  const retail = kind === 'income' || kind === 'expense';
  const error = (key: string) => problem?.fields[key];
  async function record(e: FormEvent) {
    e.preventDefault();
    if (!from) return;
    const base = { currency: draftCurrency, date, description, source_id: from, amount: amount.trim() };
    let command: Command;
    if (kind === 'income' || kind === 'expense') {
      if (!cat) return;
      command = {
        ...base,
        kind,
        category_id: cat.id,
        subcategory_id: sub ? Number(sub) : null,
        mode: from === 4 ? 'Cash' : method,
        reference: reference.trim() || null,
      };
    } else if (kind === 'transfer') {
      if (!destination) return;
      command = {
        ...base,
        kind,
        destination_id: destination,
        fee: fee.trim() || '0',
        delayed,
        reference: reference.trim() || null,
      };
    } else if (kind === 'investment') command = { ...base, kind, reference: reference.trim() };
    else command = { ...base, kind };
    if (await submit({ command })) {
      setAmount('');
      setFee('0');
      setDescription('');
      setReference('');
      setDelayed(false);
    }
  }
  return (
    <section className="panel">
      <p className="eyebrow">JOURNAL</p>
      <h2>Record a transaction</h2>
      <form onSubmit={record}>
        <fieldset disabled={busy} className="plain-fields">
          <div className="fields-grid">
            <Field label="Transaction type">
              {(p) => (
                <select {...p} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
                  {Object.entries(labels).map(([v, s]) => (
                    <option key={v} value={v}>
                      {s}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Transaction date" error={error('date')}>
              {(p) => (
                <input
                  {...p}
                  type="date"
                  value={date}
                  max={book.today}
                  min={book.accounts[0]?.opening_date}
                  required
                  onChange={(e) => setDate(e.target.value)}
                />
              )}
            </Field>
            <Field label="Account / wallet" error={error('source_id')}>
              {(p) => (
                <select
                  {...p}
                  value={from ?? ''}
                  required
                  onChange={(e) => setSource(Number(e.target.value))}
                >
                  {available.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.nickname}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field
              label={kind === 'adjustment' ? 'Signed adjustment' : 'Amount'}
              error={error('amount')}
              hint={
                kind === 'adjustment'
                  ? 'Enter the difference, with a minus sign to reduce the balance.'
                  : `In ${draftCurrency}, as written on the receipt.`
              }
            >
              {(p) => (
                <input
                  {...p}
                  value={amount}
                  required
                  maxLength={21}
                  inputMode="decimal"
                  onChange={(e) => setAmount(e.target.value)}
                />
              )}
            </Field>
            {retail && (
              <>
                <Field label="Category" error={error('category_id')}>
                  {(p) => (
                    <select
                      {...p}
                      required
                      value={cat?.id ?? ''}
                      onChange={(e) => {
                        setCategory(Number(e.target.value));
                        setSub('');
                      }}
                    >
                      {categories
                        .filter((c) => c.active)
                        .map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.name}
                          </option>
                        ))}
                    </select>
                  )}
                </Field>
                <Field label="Subcategory" error={error('subcategory_id')}>
                  {(p) => (
                    <select {...p} value={sub} onChange={(e) => setSub(e.target.value)}>
                      <option value="">None</option>
                      {cat?.subcategories
                        .filter((s) => s.active)
                        .map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.name}
                          </option>
                        ))}
                    </select>
                  )}
                </Field>
                <Field label="Payment mode" error={error('mode')}>
                  {(p) => (
                    <select
                      {...p}
                      value={from === 4 ? 'Cash' : method}
                      onChange={(e) => setMethod(e.target.value as typeof method)}
                    >
                      {(from === 4 ? ['Cash'] : ['UPI', 'Debit Card']).map((m) => (
                        <option key={m}>{m}</option>
                      ))}
                    </select>
                  )}
                </Field>
              </>
            )}
            {kind === 'transfer' && (
              <>
                <Field label="Destination" error={error('destination_id')}>
                  {(p) => (
                    <select
                      {...p}
                      value={destination ?? ''}
                      required
                      onChange={(e) => setTo(Number(e.target.value))}
                    >
                      {targets.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.nickname}
                        </option>
                      ))}
                    </select>
                  )}
                </Field>
                <Field label="Transfer fee" error={error('fee')}>
                  {(p) => (
                    <input
                      {...p}
                      inputMode="decimal"
                      value={fee}
                      maxLength={21}
                      onChange={(e) => setFee(e.target.value)}
                    />
                  )}
                </Field>
                <Field label="Destination credit">
                  {(p) => (
                    <select
                      {...p}
                      value={delayed ? 'later' : 'now'}
                      onChange={(e) => setDelayed(e.target.value === 'later')}
                    >
                      <option value="now">Confirmed on this date</option>
                      <option value="later">Pending — confirm from transaction details</option>
                    </select>
                  )}
                </Field>
              </>
            )}
            {kind !== 'adjustment' && (
              <Field
                label="Statement reference"
                error={error('reference')}
                hint={
                  kind === 'investment'
                    ? 'Required; this actual bank outflow is held as investment funding.'
                    : 'Optional unique reference from this account’s statement.'
                }
              >
                {(p) => (
                  <input
                    {...p}
                    value={reference}
                    required={kind === 'investment'}
                    maxLength={80}
                    onChange={(e) => setReference(e.target.value)}
                  />
                )}
              </Field>
            )}
            <Field
              label={kind === 'adjustment' ? 'Reason for adjustment' : 'Description'}
              error={error('description')}
            >
              {(p) => (
                <input
                  {...p}
                  value={description}
                  required={kind === 'adjustment'}
                  maxLength={500}
                  onChange={(e) => setDescription(e.target.value)}
                />
              )}
            </Field>
          </div>
          {kind === 'transfer' && (
            <p className="posting-preview">
              {book.accounts.find((a) => a.id === from)?.nickname} →{' '}
              {book.accounts.find((a) => a.id === destination)?.nickname ?? 'Select a destination'}:{' '}
              {book.currency} {amount || '—'}
              {delayed ? ' in transit' : ''}. Separate spending: {book.currency} {fee || '0'} in fees.
            </p>
          )}
          {kind === 'adjustment' && (
            <p className="posting-preview">
              Current posted balance: {book.currency} {book.accounts.find((a) => a.id === from)?.balance}
              . Proposed signed correction: {amount || '—'}. This is recorded against adjustment equity,
              separately from income and spending.
            </p>
          )}
          <button
            className="primary"
            disabled={!from || (kind === 'transfer' && !destination) || (retail && !cat)}
          >
            Post transaction
          </button>
        </fieldset>
      </form>
    </section>
  );
}

export function Categories() {
  const { categories, update, busy } = useFinance();
  const [selection, setSelection] = useState('new'),
    [parent, setParent] = useState(''),
    [name, setName] = useState(''),
    [active, setActive] = useState(true);
  const items = categories.flatMap((c) => [
    { key: `c:${c.id}`, label: c.name, item: c },
    ...c.subcategories.map((s) => ({ key: `s:${s.id}`, label: `${c.name} / ${s.name}`, item: s })),
  ]);
  function choose(key: string) {
    setSelection(key);
    const item = items.find((i) => i.key === key)?.item;
    setName(item?.name ?? '');
    setActive(item?.active ?? true);
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    const [kind, id] = selection.split(':');
    const fresh = selection === 'new';
    const path = fresh
      ? parent
        ? `categories/${parent}/subcategories`
        : 'categories'
      : `${kind === 'c' ? 'categories' : 'subcategories'}/${id}`;
    if (await update(path, fresh ? 'POST' : 'PATCH', { name, active })) choose('new');
  }
  return (
    <details className="panel category-manager">
      <summary>Manage categories and subcategories</summary>
      <p>Archive a label to stop using it for new entries. Posted rows preserve the original label.</p>
      <form onSubmit={save}>
        <div className="fields-grid">
          <Field label="Category action">
            {(p) => (
              <select {...p} value={selection} onChange={(e) => choose(e.target.value)}>
                <option value="new">Create a label</option>
                {items.map((i) => (
                  <option key={i.key} value={i.key}>
                    {i.label}
                    {i.item.active ? '' : ' (inactive)'}
                  </option>
                ))}
              </select>
            )}
          </Field>
          {selection === 'new' && (
            <Field label="Parent category">
              {(p) => (
                <select {...p} value={parent} onChange={(e) => setParent(e.target.value)}>
                  <option value="">Top-level category</option>
                  {categories
                    .filter((c) => c.active)
                    .map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                </select>
              )}
            </Field>
          )}
          <Field label="Label name">
            {(p) => (
              <input
                {...p}
                required
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            )}
          </Field>
          <Field label="Label status">
            {(p) => (
              <select
                {...p}
                value={active ? 'active' : 'inactive'}
                onChange={(e) => setActive(e.target.value === 'active')}
              >
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            )}
          </Field>
        </div>
        <button disabled={busy}>Save label</button>
      </form>
    </details>
  );
}
