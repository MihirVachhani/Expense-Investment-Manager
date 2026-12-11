import { useState, type FormEvent } from 'react';
import { Pick, Text, txt, type ProductProps, type S } from './shared';

export type IProps = ProductProps<S['IPODashboard']> & {
  brokers: S['BrokerView'][];
  instruments: S['InstrumentView'][];
};
export function IssueForm(p: IProps) {
  const [existing, setExisting] = useState('');
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = e.currentTarget,
      d = new FormData(f);
    const name = txt(d, 'name');
    const v: S['OfferInput'] = {
      currency: p.currency,
      name,
      instrument_id: existing ? Number(existing) : null,
      instrument: existing
        ? null
        : {
            name,
            symbol: txt(d, 'symbol'),
            kind: 'Stock',
            exchange: txt(d, 'exchange'),
            quantity_scale: 0,
            price_scale: Number(d.get('scale')),
          },
      open_date: txt(d, 'open'),
      close_date: txt(d, 'close'),
      allotment_date: txt(d, 'allot') || null,
      listing_date: txt(d, 'list') || null,
      band_low: txt(d, 'low'),
      band_high: txt(d, 'high'),
      lot_size: Number(d.get('lot')),
      issue_details: txt(d, 'details'),
      description: txt(d, 'note'),
    };
    if (await p.update('ipos', v)) f.reset();
  }
  return (
    <section className="panel">
      <h2>Create IPO master</h2>
      <form onSubmit={save}>
        <fieldset className="plain-fields" disabled={p.busy}>
          <div className="fields-grid">
            <Text label="IPO name" name="name" required />
            <Pick
              label="Listed stock identity"
              value={existing}
              onChange={(e) => setExisting(e.target.value)}
            >
              <option value="">Register new IPO stock</option>
              {p.instruments
                .filter((i) => i.kind === 'Stock')
                .map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.symbol} · {i.exchange} · {i.name}
                  </option>
                ))}
            </Pick>
            {!existing && (
              <>
                <Text label="Stock symbol" name="symbol" required />
                <Text label="Exchange (optional)" name="exchange" />
                <Text
                  label="Quote decimal places"
                  type="number"
                  min={0}
                  max={9}
                  name="scale"
                  defaultValue="2"
                  required
                />
              </>
            )}
            <Text label="Opening date" type="date" name="open" required />
            <Text label="Closing date" type="date" name="close" required />
            <Text label="Scheduled allotment date" type="date" name="allot" />
            <Text label="Scheduled listing date" type="date" name="list" />
            <Text label="Price band low per share" name="low" required inputMode="decimal" />
            <Text label="Price band high per share" name="high" required inputMode="decimal" />
            <Text label="Shares per lot" type="number" min="1" name="lot" required />
            <Text label="Issue details" name="details" />
            <Text label="Issue description" name="note" />
          </div>
          <button>Create issue</button>
        </fieldset>
      </form>
    </section>
  );
}

export function ApplyForm(p: IProps) {
  const [ownership, setOwnership] = useState<'self' | 'friend_receivable'>('self');
  const friend = ownership === 'friend_receivable';
  const [replace, setReplace] = useState('');
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = e.currentTarget,
      d = new FormData(f);
    const v: S['ApplicationInput'] = {
      currency: p.currency,
      ownership,
      offer_id: Number(d.get('issue')),
      broker_id: friend ? null : Number(d.get('broker')),
      friend: friend ? txt(d, 'friend') : null,
      apply_account: friend ? txt(d, 'apply') : null,
      external_payment_account: friend ? txt(d, 'payment') : null,
      bank_id: Number(d.get('bank')),
      rail: txt(d, 'rail') as 'lien' | 'predebit',
      date: txt(d, 'date'),
      applied_lots: Number(d.get('lots')),
      ipo_price: txt(d, 'price'),
      value: txt(d, 'value') || null,
      reference: txt(d, 'ref'),
      description: txt(d, 'note'),
      replaces_id: replace ? Number(replace) : null,
      correction_date: replace ? txt(d, 'correction') : null,
    };
    if (await p.send('ipo-applications', v)) f.reset();
  }
  return (
    <section className="panel">
      <h2>Record an IPO application</h2>
      {!p.data.offers.length ? (
        <p>Create an issue first.</p>
      ) : (
        <form onSubmit={save}>
          <fieldset className="plain-fields" disabled={p.busy}>
            <div className="fields-grid">
              <Pick label="IPO issue" name="issue" required>
                {p.data.offers.map((o) => (
                  <option value={o.id} key={o.id}>
                    {o.name} · {o.open_date}
                  </option>
                ))}
              </Pick>
              <Pick
                label="Applicant and ownership"
                value={ownership}
                onChange={(e) => setOwnership(e.target.value as typeof ownership)}
              >
                <option value="self">Owner — shares belong in my Demat</option>
                <option value="friend_receivable">
                  Friend — external shares; advances are receivables
                </option>
              </Pick>
              {friend ? (
                <>
                  <Text label="Friend name" name="friend" list="friend-aliases" required />
                  <datalist id="friend-aliases">
                    {p.data.friends.map((x) => (
                      <option key={x}>{x}</option>
                    ))}
                  </datalist>
                  <Text label="Friend applying Demat alias" name="apply" required />
                  <Text label="Friend subscription payment account" name="payment" required />
                </>
              ) : (
                <Pick label="Applying Demat account" name="broker" defaultValue="" required>
                  <option value="">Choose owned Demat</option>
                  {p.brokers.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.nickname}
                    </option>
                  ))}
                </Pick>
              )}
              <Pick
                label={friend ? 'Owner bank sending advance' : 'Payment bank account'}
                name="bank"
                required
                defaultValue=""
              >
                <option value="">Choose bank</option>
                {p.banks
                  .filter((b) => b.active)
                  .map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.nickname}
                    </option>
                  ))}
              </Pick>
              <Pick label="Subscription funding rail" name="rail" required defaultValue="">
                <option value="">Choose actual rail</option>
                <option value="lien">Bank lien / ASBA block</option>
                <option value="predebit">Actual subscription debit and cash refund</option>
              </Pick>
              <Text label="Application date" type="date" name="date" max={p.data.today} required />
              <Text label="Applied lots" type="number" name="lots" min="1" required />
              <Text
                label="IPO Price — total application amount"
                name="price"
                inputMode="decimal"
                required
              />
              <Text
                label="Value — original rounded advance"
                name="value"
                inputMode="decimal"
                required={friend}
                hint="Keep the original amount. Record actual money sent separately; self applications may leave Value blank."
              />
              <Text label="Application reference" name="ref" required />
              <Text label="Application description" name="note" />
              <Pick
                label="Replaces voided application"
                value={replace}
                onChange={(e) => setReplace(e.target.value)}
              >
                <option value="">New application</option>
                {p.data.applications
                  .filter((a) => a.settlement_status === 'Voided')
                  .map((a) => (
                    <option key={a.id} value={a.id}>
                      #{a.id} · {a.reference}
                    </option>
                  ))}
              </Pick>
              {replace && (
                <Text
                  label="Correction effective date"
                  type="date"
                  name="correction"
                  required
                  max={p.data.today}
                />
              )}
            </div>
            <button className="primary" disabled={!friend && !p.brokers.length}>
              Save original application
            </button>
            {!friend && !p.brokers.length && (
              <p>Configure your two Demat accounts first, or select external friend custody.</p>
            )}
          </fieldset>
        </form>
      )}
    </section>
  );
}

const names: Record<string, string> = {
  advance: 'Money sent to friend',
  fund: 'Confirm funding / block',
  outcome: 'Record allotment outcome',
  pay: 'Confirm actual allotment debit',
  refund: 'Release unused funds / record refund',
  listing: 'Record listing observation',
  sale: 'Record share sale',
  entitle: 'Confirm owner profit agreement',
  reverse: 'Reverse latest settlement',
};
export function ApplicationAction({ p, a }: { p: IProps; a: S['ApplicationView'] }) {
  const [kind, setKind] = useState<S['IPOCommand']['action']>('fund'),
    [outcome, setOutcome] = useState('Allotted'),
    [review, setReview] = useState(a.revision),
    [reset, setReset] = useState(0);
  const stale = review !== a.revision;
  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (stale) return;
    const f = e.currentTarget,
      d = new FormData(f);
    const v: S['IPOCommand'] = {
      currency: p.currency,
      date: txt(d, 'date'),
      action: kind,
      reference: txt(d, 'ref'),
      broker_reference: txt(d, 'broker_ref') || null,
      description: txt(d, 'note'),
      amount: txt(d, 'amount') || '0',
      outcome: kind === 'outcome' ? (outcome as 'Allotted' | 'Not Allotted' | 'Cancelled') : null,
      lots: Number(d.get('lots') || 0),
      quantity: txt(d, 'quantity') || '0',
      unit_price: txt(d, 'price') || '0',
      fees: txt(d, 'fees') || '0',
      payment_timing: (txt(d, 'payment') as 'confirmed' | 'awaiting_debit') || null,
      sale_timing: (txt(d, 'timing') as 'available' | 'pending') || null,
      entitlement: txt(d, 'entitlement') || null,
      final: d.get('final') === 'on',
      linked_id:
        kind === 'reverse'
          ? a.reversible_event
          : kind === 'sale' && !a.friend_id
            ? a.acquisition_id
            : null,
      expected_revision: review,
    };
    if (await p.send(`ipo-applications/${a.id}/events`, v)) {
      f.reset();
      setReset((n) => n + 1);
    }
  }
  return (
    <section className="panel">
      <h3>Append settlement event · #{a.id}</h3>
      <p>
        For a principal/profit payment use <b>Friend receipts &amp; fills</b>. Actions below retain the
        original IPO Price and Value.
      </p>
      {stale && (
        <p role="status">
          New activity is available.{' '}
          <button
            onClick={() => {
              setReview(a.revision);
              setReset((n) => n + 1);
            }}
          >
            Review latest and clear event draft
          </button>
        </p>
      )}
      <form key={`${kind}-${reset}`} onSubmit={send}>
        <fieldset
          disabled={p.busy || stale || a.settlement_status === 'Voided'}
          className="plain-fields"
        >
          <div className="fields-grid">
            <Pick
              label="Settlement event"
              value={kind}
              onChange={(e) => setKind(e.target.value as typeof kind)}
            >
              {Object.entries(names)
                .filter(([k]) => a.friend_id || !['advance', 'entitle'].includes(k))
                .map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
            </Pick>
            <Text
              label="Event date"
              name="date"
              type="date"
              defaultValue={p.data.today}
              max={p.data.today}
              required
            />
            <Text label="Event statement reference" name="ref" required />
            {['advance', 'fund', 'pay', 'refund'].includes(kind) && (
              <Text label="Movement amount" name="amount" required inputMode="decimal" />
            )}
            {kind === 'outcome' && (
              <Pick
                label="Allotment status"
                value={outcome}
                onChange={(e) => setOutcome(e.target.value)}
              >
                <option>Allotted</option>
                <option>Not Allotted</option>
                <option>Cancelled</option>
              </Pick>
            )}
            {kind === 'outcome' && outcome === 'Allotted' && (
              <>
                <Text label="Allotted lots" name="lots" type="number" min="1" required />
                <Pick label="Payment timing" name="payment" defaultValue="" required>
                  <option value="">Select from statement</option>
                  <option value="confirmed">Consideration already debited</option>
                  {a.rail === 'lien' && (
                    <option value="awaiting_debit">Shares confirmed; debit still pending</option>
                  )}
                </Pick>
                {!a.friend_id && (
                  <Text
                    label="Broker allotment reference"
                    name="broker_ref"
                    hint="If blank, the event statement reference is also claimed at the broker."
                  />
                )}
              </>
            )}
            {(kind === 'sale' || (kind === 'outcome' && outcome === 'Allotted')) && (
              <>
                <Text
                  label={kind === 'sale' ? 'Sale quantity' : 'Allotted quantity'}
                  name="quantity"
                  required
                  inputMode="decimal"
                />
                <Text
                  label={kind === 'sale' ? 'Selling charges' : 'Allotment charges'}
                  name="fees"
                  defaultValue="0"
                  required
                  inputMode="decimal"
                />
              </>
            )}
            {(kind === 'listing' ||
              kind === 'sale' ||
              (kind === 'outcome' && outcome === 'Allotted')) && (
              <Text
                label={
                  kind === 'listing'
                    ? 'Actual listing price'
                    : kind === 'sale'
                      ? 'Actual selling price'
                      : 'Issue price per share'
                }
                name="price"
                required
                inputMode="decimal"
              />
            )}
            {kind === 'sale' && !a.friend_id && (
              <Pick label="Sale proceeds availability" name="timing" required defaultValue="">
                <option value="">Choose availability</option>
                <option value="available">Available immediately</option>
                <option value="pending">Pending broker release</option>
              </Pick>
            )}
            {kind === 'entitle' && (
              <>
                <Text
                  label="Cumulative agreed owner profit"
                  name="entitlement"
                  required
                  inputMode="decimal"
                />
                <label>
                  <input type="checkbox" name="final" /> Final entitlement statement
                </label>
              </>
            )}
            <Text
              label="Event description / reversal reason"
              name="note"
              required={kind === 'reverse'}
            />
          </div>
          <button disabled={kind === 'reverse' && !a.reversible_event}>Post IPO event</button>
        </fieldset>
      </form>
    </section>
  );
}
