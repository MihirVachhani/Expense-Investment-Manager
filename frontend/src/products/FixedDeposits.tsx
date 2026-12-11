import { useState, type FormEvent } from 'react';
import type { Session } from '../api';
import { Notice } from '../components';
import { useRead } from '../personal/state';
import { ProductPage, Text, Pick, txt, type S, type ProductProps } from './shared';

type Props = ProductProps<S['FDDashboard']>;
function Create({ data, banks, currency, busy, send }: Props) {
  const [mode, setMode] = useState('simple');
  const scheduled = mode === 'compound' || mode === 'payout';
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      d = new FormData(form);
    const v: S['FDTerms'] = {
      currency,
      name: txt(d, 'name'),
      reference: txt(d, 'ref'),
      bank: txt(d, 'issuer'),
      bank_id: Number(d.get('bank')),
      description: txt(d, 'note'),
      principal: txt(d, 'principal'),
      start_date: txt(d, 'start'),
      maturity_date: txt(d, 'end'),
      rate: txt(d, 'rate') || null,
      interest_type: mode === 'payout' ? 'simple' : (mode as 'simple' | 'compound' | 'manual'),
      treatment:
        mode === 'simple'
          ? 'at_maturity'
          : mode === 'payout'
            ? 'periodic_payout'
            : mode === 'compound'
              ? 'reinvest'
              : 'unknown',
      day_count: mode === 'manual' ? 'unknown' : mode === 'compound' ? 'scheduled' : 'ACT/365F',
      frequency:
        scheduled && ['1', '2', '4', '12'].includes(txt(d, 'frequency'))
          ? (Number(d.get('frequency')) as 1 | 2 | 4 | 12)
          : null,
      anchor: (txt(d, 'anchor') || 'unknown') as S['FDTerms']['anchor'],
      stub: (txt(d, 'stub') || 'unknown') as S['FDTerms']['stub'],
      rounding: (scheduled
        ? txt(d, 'rounding')
        : mode === 'simple'
          ? 'final'
          : 'unknown') as S['FDTerms']['rounding'],
      quote: txt(d, 'quote') || null,
      quote_basis: txt(d, 'quote') ? (txt(d, 'basis') as S['FDTerms']['quote_basis']) : null,
    };
    if (await send('fixed-deposits', v)) form.reset();
  }
  return (
    <section className="panel">
      <h2>Open a fixed deposit</h2>
      <p>Principal moves from your bank into the deposit at cost. Estimates do not post interest.</p>
      <form onSubmit={save}>
        <fieldset className="plain-fields" disabled={busy}>
          <div className="fields-grid">
            <Text label="FD name" name="name" required />
            <Text label="FD reference" name="ref" required />
            <Text label="Issuing bank" name="issuer" required />
            <Pick label="Linked bank account" name="bank" defaultValue="" required>
              <option value="">Select bank</option>
              {banks
                .filter((b) => b.active)
                .map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.nickname}
                  </option>
                ))}
            </Pick>
            <Text label={`Principal (${currency})`} name="principal" inputMode="decimal" required />
            <Text
              label="Annual interest rate (%)"
              name="rate"
              inputMode="decimal"
              required={mode !== 'manual'}
            />
            <Text
              label="Start date"
              name="start"
              type="date"
              max={data.today}
              defaultValue={data.today}
              required
            />
            <Text label="Maturity date" name="end" type="date" required />
            <Pick label="Interest terms" value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="simple">Simple · ACT/365 Fixed · pay at maturity · final rounding</option>
              <option value="payout">Simple · ACT/365 Fixed · periodic payouts</option>
              <option value="compound">Compound · nominal scheduled reinvestment</option>
              <option value="manual">Other / unknown · bank quote only</option>
            </Pick>
            {scheduled && (
              <>
                <Pick label="Contract frequency" name="frequency" defaultValue="" required>
                  <option value="" disabled>
                    Choose schedule
                  </option>
                  {[1, 2, 4, 12].map((n) => (
                    <option key={n} value={n}>
                      {n} times per year
                    </option>
                  ))}
                  <option value="unknown">Unknown (no estimate)</option>
                </Pick>
                <Pick label="Schedule anchor" name="anchor" defaultValue="" required>
                  <option value="" disabled>
                    Choose anchor
                  </option>
                  <option value="same_day">Original day, clamp short months</option>
                  <option value="month_end">Last calendar day</option>
                  <option value="unknown">Unknown</option>
                </Pick>
                <Pick label="Partial-period convention" name="stub" defaultValue="" required>
                  <option value="" disabled>
                    Choose convention
                  </option>
                  <option value="proportional">Proportional actual days</option>
                  <option value="unknown">Unknown</option>
                </Pick>
                <Pick label="Rounding convention" name="rounding" defaultValue="" required>
                  <option value="" disabled>
                    Choose rounding
                  </option>
                  <option value="final">Half-even at final value</option>
                  <option value="each_period">Half-even each coupon</option>
                  <option value="unknown">Unknown</option>
                </Pick>
              </>
            )}
            <Text label="Bank-quoted maturity amount" name="quote" inputMode="decimal" />
            <Pick label="Quote basis" name="basis" defaultValue="unknown">
              <option value="unknown">Not specified by bank</option>
              <option value="gross">Gross</option>
              <option value="net">Net</option>
            </Pick>
            <Text label="Description" name="note" />
          </div>
          <button className="primary">Record FD opening</button>
        </fieldset>
      </form>
    </section>
  );
}

function Contract({ fd, p }: { fd: S['FDView']; p: Props }) {
  const [action, setAction] = useState<S['FDCommand']['action']>('quote');
  const [reviewed, setReviewed] = useState(fd);
  const stale = fd.revision !== reviewed.revision;
  const target = reviewed.history.find((a) => a.can_reverse);
  const payout = action === 'payout' || action === 'mature';
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (stale) return;
    const form = e.currentTarget,
      d = new FormData(form);
    const v: S['FDCommand'] = {
      action,
      currency: p.currency,
      date: txt(d, 'date'),
      reference: txt(d, 'ref'),
      description: txt(d, 'note'),
      gross: txt(d, 'gross') || '0',
      new_interest: txt(d, 'fresh') || '0',
      allocations: Object.keys(reviewed.open_accruals).flatMap((key) =>
        txt(d, `ac-${key}`) ? [{ accrual_id: Number(key), amount: txt(d, `ac-${key}`) }] : [],
      ),
      cash: txt(d, 'cash') || '0',
      withheld: txt(d, 'tax') || '0',
      tax_kind: (txt(d, 'tax_kind') || 'none') as S['FDCommand']['tax_kind'],
      quote: txt(d, 'quote') || null,
      quote_basis: action === 'quote' ? (txt(d, 'basis') as S['FDCommand']['quote_basis']) : null,
      period_start: txt(d, 'lo') || null,
      period_end: txt(d, 'hi') || null,
      linked_id: action === 'reverse' ? target?.event_id : null,
      expected_last_event: reviewed.revision,
    };
    if (await p.send(`fixed-deposits/${fd.id}/events`, v)) form.reset();
  }
  return (
    <details className="panel">
      <summary>
        {fd.terms.name} · {fd.terms.reference} · {fd.status}
      </summary>
      <p>
        {fd.terms.bank} · {fd.terms.start_date} → {fd.terms.maturity_date} · {fd.terms.interest_type} ·{' '}
        {fd.terms.rate ?? 'Unknown'}% · {fd.days_remaining} days remaining
      </p>
      <p>{fd.terms.description}</p>
      <dl>
        {Object.entries({
          'Original principal': fd.terms.principal,
          'Linked bank account': p.banks.find((b) => b.id === fd.terms.bank_id)?.nickname,
          'Interest treatment': fd.terms.treatment,
          'Day count': fd.terms.day_count,
          'Payments or capitalizations per year': fd.terms.frequency,
          'Schedule anchor': fd.terms.anchor,
          'Partial-period rule': fd.terms.stub,
          Rounding: fd.terms.rounding,
          'Carrying principal': fd.carrying_principal,
          'Estimated lifetime interest': fd.estimated_interest,
          'Estimated accrued': fd.estimated_accrued,
          'Confirmed earned': fd.earned,
          'Confirmed unpaid': fd.unpaid_interest,
          'Original estimated maturity': fd.original_estimate,
          'Estimated cash at maturity': fd.estimated_maturity,
          'Bank quote': fd.quoted_maturity,
          'Quote basis': fd.quote_basis,
          'Actual maturity cash': fd.actual_maturity,
        }).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v ?? 'Unavailable'}</dd>
          </div>
        ))}
      </dl>
      <div className="table-scroll">
        <table>
          <caption>FD statement history · original events retained</caption>
          <thead>
            <tr>
              {[
                'Event',
                'Date',
                'Action',
                'Reference',
                'Cash',
                'Interest component',
                'Withholding',
                'Allocation and journal',
              ].map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {fd.history.map((a) => (
              <tr key={a.event_id}>
                <td>
                  #{a.event_id}
                  {a.linked_id && ` → #${a.linked_id}`}
                </td>
                <td>{a.date}</td>
                <td>{a.action}</td>
                <td>{a.reference}</td>
                <td>{a.cash}</td>
                <td>{a.gross}</td>
                <td>
                  {a.withheld} · {a.tax_kind}
                </td>
                <td>
                  <details>
                    <summary>Inspect #{a.event_id}</summary>
                    <p>
                      {a.description}{' '}
                      {a.period_start && `${a.period_start} → ${a.period_end} (exclusive)`}
                    </p>
                    <p>New interest component: {a.action === 'mature' ? a.gross : a.new_interest}</p>
                    {Object.entries(a.allocations).map(([id, n]) => (
                      <p key={id}>
                        Clears accrual #{id}: {n}
                      </p>
                    ))}
                    {Object.entries(a.lines).map(([code, n]) => (
                      <p key={code}>
                        {code}: {n}
                      </p>
                    ))}
                  </details>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {stale && (
        <p role="status">
          FD activity changed.{' '}
          <button onClick={() => setReviewed(fd)}>Review latest FD and clear statement draft</button>
        </p>
      )}
      {fd.status !== 'Voided' && (
        <form key={`${action}-${reviewed.revision}`} onSubmit={save}>
          <fieldset disabled={p.busy || stale} className="plain-fields">
            <div className="fields-grid">
              <Pick
                label="FD action"
                value={action}
                onChange={(e) => setAction(e.target.value as typeof action)}
              >
                {['quote', 'evidence', 'accrue', 'payout', 'capitalize', 'mature', 'reverse'].map(
                  (k) => (
                    <option key={k} value={k}>
                      {k === 'evidence' ? 'Unreconciled net maturity receipt' : k}
                    </option>
                  ),
                )}
              </Pick>
              <Text
                label="Statement date"
                name="date"
                type="date"
                defaultValue={p.data.today}
                max={p.data.today}
                required
              />
              <Text label="Statement reference" name="ref" required />
              {action === 'quote' && (
                <>
                  <Text label="Quoted maturity amount" name="quote" required inputMode="decimal" />
                  <Pick label="Quoted amount basis" name="basis" defaultValue="unknown">
                    <option value="unknown">Unreconciled / unknown</option>
                    <option value="gross">Gross</option>
                    <option value="net">Net</option>
                  </Pick>
                </>
              )}
              {action === 'accrue' && (
                <>
                  <Text label="Accrual period from" type="date" name="lo" required />
                  <Text label="Accrual period end (exclusive)" type="date" name="hi" required />
                </>
              )}
              {!['quote', 'evidence', 'reverse'].includes(action) && (
                <Text
                  label={
                    action === 'mature'
                      ? 'New verified interest not previously booked'
                      : 'Gross interest component'
                  }
                  name="gross"
                  inputMode="decimal"
                  required
                />
              )}
              {(action === 'payout' || action === 'capitalize') && (
                <>
                  <Text
                    label="Of gross, newly confirmed interest"
                    name="fresh"
                    required
                    inputMode="decimal"
                  />
                  {Object.entries(reviewed.open_accruals).map(([key, v]) => (
                    <Text
                      key={key}
                      label={`Clear accrual #${key} (open ${v})`}
                      name={`ac-${key}`}
                      inputMode="decimal"
                    />
                  ))}
                </>
              )}
              {(payout || action === 'evidence') && (
                <Text label="Actual bank cash received" name="cash" required inputMode="decimal" />
              )}
              {(payout || action === 'capitalize') && (
                <>
                  <Text label="Documented withholding amount" name="tax" required inputMode="decimal" />
                  <Pick label="Withholding treatment" name="tax_kind" defaultValue="" required>
                    <option value="" disabled>
                      Choose statement treatment
                    </option>
                    <option value="none">None withheld</option>
                    <option value="recoverable">Recoverable tax asset</option>
                    <option value="expense">Tax expense</option>
                  </Pick>
                </>
              )}
              <Text
                label="Statement note or correction reason"
                name="note"
                required={action === 'reverse'}
              />
            </div>
            {action === 'reverse' && <p>Reverses latest effective event #{target?.event_id}.</p>}
            <button>Record FD event</button>
          </fieldset>
        </form>
      )}
    </details>
  );
}

function Panel(p: Props) {
  const [day, setDay] = useState(p.data.today);
  const read = useRead<S['FDDashboard']>(
    day && day !== p.data.today ? `fixed-deposits?as_of=${encodeURIComponent(day)}` : null,
    p.revision,
    p.expired,
  );
  const v = !day || day === p.data.today ? p.data : read?.data;
  return (
    <>
      <section className="panel">
        <h2>Fixed deposit dashboard</h2>
        <Text
          label="FD balances as of"
          type="date"
          value={day}
          max={p.data.today}
          onChange={(e) => setDay(e.target.value)}
        />
        {v ? (
          <>
            <div className="metrics">
              {Object.entries({
                'Active original principal': v.total_principal,
                'Carrying principal': v.carrying_principal,
                'Estimated maturity cash': v.estimated_maturity,
                'Estimated accrued (active)': v.estimated_accrued,
                'Confirmed earned (lifetime)': v.earned,
              }).map(([k, n]) => (
                <div key={k}>
                  <span>{k}</span>
                  <strong>{n === null ? 'Unavailable' : `${v.currency} ${n}`}</strong>
                </div>
              ))}
            </div>
            <p>{v.unknown_estimates} active contracts without a maturity estimate.</p>
            <h3>Bank-wise distribution · carrying principal</h3>
            <ul>
              {Object.entries(v.bank_distribution).map(([b, n]) => (
                <li key={b}>
                  {b}: {n}
                </li>
              ))}
            </ul>
            <h3>Upcoming and overdue maturities · 90 days</h3>
            {v.upcoming.length ? (
              <ul>
                {v.deposits
                  .filter((d) => v.upcoming.includes(d.id))
                  .map((d) => (
                    <li key={d.id}>
                      {d.terms.name} · {d.terms.maturity_date} · {d.status}
                    </li>
                  ))}
              </ul>
            ) : (
              <p>None due in this window.</p>
            )}
          </>
        ) : (
          <Notice>{read?.error ?? 'Loading dated balances…'}</Notice>
        )}
      </section>
      <Create {...p} />
      <h2>Contracts and statements · current</h2>
      {!p.data.deposits.length && <p>No fixed deposits recorded.</p>}
      {p.data.deposits.map((fd) => (
        <Contract key={fd.id} fd={fd} p={p} />
      ))}
    </>
  );
}
export function FixedDeposits({ session, expired }: { session: Session; expired: () => void }) {
  return (
    <ProductPage<S['FDDashboard']> path="fixed-deposits" scope="fd" session={session} expired={expired}>
      {(p) => <Panel {...p} />}
    </ProductPage>
  );
}
