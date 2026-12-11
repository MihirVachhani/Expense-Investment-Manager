import { useState, type FormEvent } from 'react';
import { Input, Select, actions, readText, useDesk, type Command, type S } from './desk';

type Kind = 'deposit' | 'withdrawal' | 'ras' | 'match' | 'confirmation' | 'release' | 'adjustment';
export function CashForm() {
  const { data, banks, currency, busy, post } = useDesk();
  const [bid, setBid] = useState(1),
    [kind, setKind] = useState<Kind>('deposit'),
    [timing, setTiming] = useState('');
  const b = data.brokers.find((v) => v.id === bid)!;
  const direct = kind === 'deposit' || kind === 'withdrawal' || kind === 'ras';
  const available = (k: Kind, id: number) =>
    data.outstanding.filter(
      (o) =>
        o.kind === k &&
        (o.broker_id === id ||
          (!o.broker_id && o.bank_id === data.brokers.find((v) => v.id === id)?.bank_id)),
    );
  const [options, setOptions] = useState<S['Outstanding'][]>([]),
    [epoch, setEpoch] = useState(0);
  const [linked, setLinked] = useState(0);
  const root = options.find((o) => o.event_id === linked);
  const live = available(kind, bid);
  const stale = (kind === 'release' ? options : root ? [root] : []).some(
    (o) => live.find((v) => v.event_id === o.event_id)?.remaining !== o.remaining,
  );
  function review(k: Kind, id: number, selection = 0) {
    setKind(k);
    setBid(id);
    setLinked(selection);
    setOptions(available(k, id));
    setTiming('');
    setEpoch((n) => n + 1);
  }
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (stale) return;
    const form = e.currentTarget,
      d = new FormData(form);
    const base = {
      currency,
      broker_id: bid,
      date: readText(d, 'date'),
      description: readText(d, 'description'),
      reference: readText(d, 'reference') || null,
    };
    const amount = readText(d, 'amount'),
      bank_reference = readText(d, 'bank_reference') || null;
    let cmd: Command;
    if (kind === 'deposit' || kind === 'withdrawal' || kind === 'ras')
      cmd = {
        ...base,
        kind,
        bank_id: Number(d.get('bank_id')),
        amount,
        fee: readText(d, 'fee') || '0',
        timing: timing as 'available' | 'pending',
        bank_reference,
      };
    else if (kind === 'match' || kind === 'confirmation') {
      if (!root) return;
      cmd = {
        ...base,
        kind,
        linked_id: root.event_id,
        amount,
        bank_reference,
        expected_remaining: root.remaining,
      };
    } else if (kind === 'release')
      cmd = {
        ...base,
        kind,
        amount,
        items: options.flatMap((o) => {
          const n = readText(d, `sale-${o.event_id}`);
          return n ? [{ sale_id: o.event_id, amount: n, expected_remaining: o.remaining }] : [];
        }),
      };
    else cmd = { ...base, kind: 'adjustment', amount };
    if (await post(cmd)) {
      form.reset();
      setTiming('');
      if (!direct) {
        setOptions([]);
        setLinked(0);
        setKind('deposit');
      }
    }
  }
  const hasSource = direct || kind === 'adjustment' || options.length > 0;
  return (
    <section className="panel">
      <p className="eyebrow">CASH OPERATIONS</p>
      <h2>Funding and manual settlements</h2>
      <p>
        Deposits, withdrawals and Running Account Settlement move principal between accounts. For an
        existing personal funding debit, select <b>Match funded debit</b> to avoid a second bank debit.
      </p>
      <form key={epoch} onSubmit={save}>
        <fieldset className="plain-fields" disabled={busy}>
          <div className="fields-grid">
            <Select
              label="Cash operation"
              value={kind}
              onChange={(e) => {
                review(e.target.value as Kind, bid);
              }}
            >
              {(
                [
                  'deposit',
                  'withdrawal',
                  'ras',
                  'match',
                  'confirmation',
                  'release',
                  'adjustment',
                ] as const
              ).map((k) => (
                <option key={k} value={k}>
                  {actions[k]}
                </option>
              ))}
            </Select>
            <Select
              label="Cash broker"
              value={bid}
              onChange={(e) => {
                review(kind, Number(e.target.value));
              }}
            >
              {data.brokers.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.nickname}
                </option>
              ))}
            </Select>
            <Input
              label="Posting date"
              name="date"
              type="date"
              defaultValue={data.today}
              max={data.today}
              required
            />
            {direct && (
              <>
                <Select
                  key={`${bid}-${b.bank_id}`}
                  label="Confirm linked bank"
                  name="bank_id"
                  required
                  defaultValue=""
                >
                  <option value="">Choose bank endpoint</option>
                  <option value={b.bank_id}>{banks.find((v) => v.id === b.bank_id)?.nickname}</option>
                </Select>
                <Select
                  label="Destination credit"
                  required
                  value={timing}
                  onChange={(e) => setTiming(e.target.value)}
                >
                  <option value="">Choose based on statement</option>
                  <option value="available">Confirmed on posting date</option>
                  <option value="pending">In transit — confirm later</option>
                </Select>
                <Input
                  label="Source transfer fee"
                  name="fee"
                  inputMode="decimal"
                  defaultValue="0"
                  maxLength={21}
                />
              </>
            )}
            {(kind === 'match' || kind === 'confirmation') && (
              <Select
                label="Outstanding movement"
                value={root?.event_id ?? ''}
                onChange={(e) => review(kind, bid, Number(e.target.value))}
                required
              >
                <option value="">Choose the original movement</option>
                {options.map((o) => (
                  <option key={o.event_id} value={o.event_id}>
                    #{o.event_id} · {o.original_action} · {o.date} · {o.reference ?? 'No reference'} ·{' '}
                    {o.remaining} remaining
                  </option>
                ))}
              </Select>
            )}
            <Input
              label={
                kind === 'adjustment'
                  ? 'Signed cash correction'
                  : kind === 'release'
                    ? 'Statement release total'
                    : 'Principal amount'
              }
              name="amount"
              inputMode="decimal"
              maxLength={21}
              required
            />
            {((direct && (kind === 'deposit' || timing === 'available')) ||
              (kind === 'confirmation' && root && root.original_action !== 'deposit')) && (
              <Input
                label="Bank statement reference"
                name="bank_reference"
                maxLength={80}
                required={kind === 'deposit'}
                hint={
                  kind === 'deposit'
                    ? 'Required unique identifier for the actual new bank debit.'
                    : 'Optional unique reference for the actual bank credit.'
                }
              />
            )}
            <Input label="Broker statement reference" name="reference" maxLength={80} />
            <Input
              label={kind === 'adjustment' ? 'Correction reason' : 'Settlement note'}
              name="description"
              required={kind === 'adjustment'}
              maxLength={500}
            />
          </div>
          {kind === 'release' && (
            <fieldset className="bank-opening">
              <legend>Allocate the release to pending sales</legend>
              <p>Enter the amount made spendable for each sale on this broker’s statement.</p>
              {options.map((o) => (
                <Input
                  key={o.event_id}
                  label={`Release from sale #${o.event_id}`}
                  name={`sale-${o.event_id}`}
                  hint={`${o.remaining} still pending`}
                  inputMode="decimal"
                  maxLength={21}
                />
              ))}
            </fieldset>
          )}
          {!hasSource && <p className="muted">No matching outstanding movements for this broker.</p>}
          {!direct && kind !== 'adjustment' && (
            <div className="action-row">
              {stale && (
                <span role="alert">
                  Outstanding amounts changed. The earlier draft cannot be posted.
                </span>
              )}
              <button type="button" onClick={() => review(kind, bid)}>
                Reload outstanding amounts and clear settlement draft
              </button>
            </div>
          )}
          <p className="posting-preview">
            {b.nickname} · Available {currency} {b.available} · Pending sale proceeds {b.pending}
          </p>
          <button className="primary" disabled={!hasSource || stale}>
            Record cash movement
          </button>
        </fieldset>
      </form>
    </section>
  );
}
