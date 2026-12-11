import { useState } from 'react';
import { Notice } from '../components';
import type { Session } from '../api';
import { query, useRead } from '../personal/state';
import { ProductPage, Pick, type ProductProps, type S } from './shared';
import {
  PeriodControls,
  initialPeriod,
  periodArgs,
  periodProblem,
  reportLink,
} from '../reports/controls';
import '../reports/reports.css';
import { ApplicationAction, ApplyForm, IssueForm, type IProps } from './IPOForms';
import { Receipts } from './IPOReceipts';

const metrics: Record<string, string> = {
  refunded: 'Total refunded / unblocked to date',
  blocked: 'Confirmed liens',
  owned_blocked: 'Owner bank liens',
  external_blocked: 'External friend liens',
  in_transit: 'Pre-debited in transit',
  principal_due: 'Outstanding principal',
  profit_due: 'Confirmed profit outstanding',
};
function Timeline({ a }: { a: S['ApplicationView'] }) {
  return (
    <>
      <p>{a.description}</p>
      <dl className="ipo-details">
        {Object.entries({
          'Apply Account': a.apply_account,
          'Payment Account': a.payment_account,
          'Original application date': a.application_date,
          'Allotment date': a.allotment_date,
          'Listing date': a.listing_date,
          'Applied lots': a.applied_lots,
          'Allotted lots': a.allotted_lots,
          'Allotted quantity': a.allotted_quantity,
          'Remaining quantity': a.remaining_quantity,
          'IPO Price (original)': a.ipo_price,
          'Value (original)': a.value,
          'Actual advances': a.advanced,
          'Original Value less disbursed': a.value_difference,
          'Confirmed funded': a.funded,
          'Lien still blocked': a.blocked,
          'Subscription still in transit': a.in_transit,
          'Unpaid allotment': a.unpaid_allotment,
          'Refund amount': a.refund_amount,
          'Listing price': a.listing_price,
          'Weighted actual selling price': a.selling_price,
          'Profit (last realized fill)': a.profit,
          'Total Profit (realized at issue cost)': a.total_profit,
          'Portfolio profit (pooled cost)': a.portfolio_profit,
          'Principal returned': a.principal_returned,
          'Principal outstanding': a.outstanding_principal,
          'Profit received': a.profit_received,
          'Agreed profit outstanding': a.outstanding_profit,
          'Settlement status': a.settlement_status,
        }).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v ?? '—'}</dd>
          </div>
        ))}
      </dl>
      <div className="table-scroll">
        <table>
          <caption>Settlement components · one bank receipt may contain principal and profit</caption>
          <thead>
            <tr>
              <th>Event / date</th>
              <th>Component</th>
              <th>Amount</th>
              <th>Principal due after event</th>
              <th>Profit due after event</th>
            </tr>
          </thead>
          <tbody>
            {a.history.flatMap((h) =>
              Object.entries(h.settlement_components).map(([name, n]) => (
                <tr key={`${h.event_id}-${name}`}>
                  <td>
                    #{h.event_id} · {h.date}
                  </td>
                  <td>
                    {h.action.startsWith('Reverse:') ? 'Reverse: ' : ''}
                    {name}
                  </td>
                  <td>{n}</td>
                  <td>{h.principal_due_after}</td>
                  <td>{h.profit_due_after}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
      <div className="table-scroll" role="region" aria-label="IPO settlement history" tabIndex={0}>
        <table>
          <caption>Event history · actual share fills, statement references and journal lines</caption>
          <thead>
            <tr>
              {[
                'Event / date',
                'Movement',
                'Reference',
                'Amount',
                'Principal',
                'Profit received',
                'Agreed target',
                'Units',
                'Unit price',
                'Charges',
                'Profit (issue cost)',
                'Pooled P&L',
                'Journal detail',
              ].map((k) => (
                <th key={k}>{k}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {a.history.map((h) => (
              <tr key={h.event_id}>
                <td>
                  #{h.event_id} · {h.date}
                  {h.linked_id && <small>Links #{h.linked_id}</small>}
                </td>
                <td>{h.action}</td>
                <td>{h.reference}</td>
                <td>{h.amount}</td>
                <td>{h.principal}</td>
                <td>{h.profit}</td>
                <td>
                  {h.entitlement ?? '—'}
                  {h.final ? ' · final' : ''}
                </td>
                <td>{h.quantity}</td>
                <td>{h.unit_price ?? '—'}</td>
                <td>{h.fees}</td>
                <td>{h.deal_profit ?? '—'}</td>
                <td>{h.pooled_profit ?? '—'}</td>
                <td>
                  {h.pooled_profit !== null ? (
                    <a href={`/app/investments?event=${h.event_id}`}>Broker fill #{h.event_id}</a>
                  ) : (
                    <details>
                      <summary>Lines / note</summary>
                      {Object.entries(h.cash_lines).map(([k, n]) => (
                        <p key={k}>
                          {k}: {n}
                        </p>
                      ))}
                      {!Object.keys(h.cash_lines).length && <p>Memo only.</p>}
                      <p>{h.description}</p>
                    </details>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function Summary({
  v,
  currency,
  open,
  offer,
  applicant,
}: {
  v: S['IPODashboard'];
  currency: string;
  open: (id: number) => void;
  offer: string;
  applicant: string;
}) {
  const shown = v.applications;
  const filters = { section: 'ipo', offer_id: offer, applicant, start: v.activity_from, end: v.as_of };
  return (
    <>
      <section className="panel">
        <h2>IPO dashboard</h2>
        <p>
          Through {v.as_of} · {v.counts.applications ?? 0} applications · {v.counts.ipos ?? 0} tracked
          registered IPOs in scope · {v.counts.opened_ipos ?? 0} opened by this date
        </p>
        <div className="metrics">
          {['Pending', 'Allotted', 'Not Allotted', 'Cancelled'].map((s) => (
            <div key={s}>
              <span>{s}</span>
              <strong>{v.counts[s] ?? 0}</strong>
            </div>
          ))}
          {Object.entries(metrics).map(([k, label]) => (
            <div key={k}>
              <span>{label}</span>
              <strong>
                {currency} {v.totals[k]}
              </strong>
            </div>
          ))}
        </div>
        <h3>
          Activity · {v.activity_from ?? 'Since opening'} through {v.as_of}
        </h3>
        <div className="metrics">
          {Object.entries({
            applied: 'Applied amount',
            advanced: 'Total advanced',
            released: 'Liens unblocked',
            cash_refunded: 'Cash refunds',
            principal_returned: 'Principal returned',
            profit_received: 'Profit received',
            agreed: 'Change in agreed owner profit',
            deal_profit: 'Realized IPO deal P&L',
            portfolio_profit: 'Owned share sales: pooled P&L',
          }).map(([key, label]) => (
            <div key={key}>
              <span>{label}</span>
              <strong>
                {currency} {v.period_activity[key]}
              </strong>
            </div>
          ))}
        </div>
        <div className="report-links">
          <a href={reportLink(filters)}>IPO-wise history for this selection</a>
          <a href={reportLink({ ...filters, transaction_type: 'receipt' })}>
            Settlement receipts report
          </a>
        </div>
        <p>
          IPO deal profit uses issue cost. Owner portfolio P&amp;L uses broker weighted average. Friend
          profit receipts settle the agreed entitlement; these measures are not additive.
        </p>
        <h3>IPO-wise history through {v.as_of}</h3>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>IPO</th>
                <th>Applications</th>
                <th>Applied lots</th>
                <th>Total money applied</th>
                <th>Deal profit</th>
              </tr>
            </thead>
            <tbody>
              {v.issue_summaries.map((row) => (
                <tr key={row.offer_id}>
                  <td>
                    <a href={reportLink({ ...filters, start: null, offer_id: row.offer_id })}>
                      {row.name}
                    </a>
                  </td>
                  <td>{row.applications}</td>
                  <td>{row.lots}</td>
                  <td>{row.applied}</td>
                  <td>{row.profit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <h3>Person-wise summaries through {v.as_of}</h3>
        <p>
          These amounts are owed to the owner. A friend’s external account is not an owner bank balance.
        </p>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Applicant</th>
                <th>Applications</th>
                <th>Allotted</th>
                <th>Settlements complete</th>
                <th>Advanced</th>
                <th>Released / refunded</th>
                <th>Profit received</th>
                <th>Principal owed</th>
                <th>Confirmed profit owed</th>
              </tr>
            </thead>
            <tbody>
              {v.people.map((person) => (
                <tr key={person.key}>
                  <td>
                    <a href={reportLink({ ...filters, start: null, applicant: person.key })}>
                      {person.name}
                    </a>
                  </td>
                  <td>{person.applications}</td>
                  <td>{person.allotted}</td>
                  <td>{person.completed}</td>
                  <td>{person.advanced}</td>
                  <td>{person.refunded}</td>
                  <td>{person.profit_received}</td>
                  <td>{person.principal_due}</td>
                  <td>{person.profit_due}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <h3>Owner payment accounts · {v.as_of}</h3>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Account</th>
                <th>Total statement balance</th>
                <th>Blocked amount</th>
                <th>Available balance</th>
              </tr>
            </thead>
            <tbody>
              {v.payment_banks.map((b) => (
                <tr key={b.id}>
                  <td>{b.nickname}</td>
                  <td>{b.balance}</td>
                  <td>{b.blocked}</td>
                  <td>{b.available}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="panel">
        <h2>Applications and outcomes</h2>
        <p>Application originals and resulting balances through {v.as_of}.</p>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {[
                  'IPO / application',
                  'Applicant',
                  'IPO Price',
                  'Value',
                  'Apply Account',
                  'Payment Account',
                  'Allotment status',
                  'Refund amount',
                  'Outstanding principal',
                  'Profit received',
                  'Total Profit',
                  'Settlement status',
                ].map((k) => (
                  <th key={k}>{k}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((a) => (
                <tr key={a.id}>
                  <td>
                    <button className="row-link" onClick={() => open(a.id)}>
                      #{a.id} · {a.ipo_name}
                    </button>
                  </td>
                  <td>{a.applicant}</td>
                  <td>{a.ipo_price}</td>
                  <td>{a.value ?? '—'}</td>
                  <td>{a.apply_account}</td>
                  <td>{a.payment_account}</td>
                  <td>{a.allotment_status}</td>
                  <td>{a.refund_amount}</td>
                  <td>{a.outstanding_principal}</td>
                  <td>{a.profit_received}</td>
                  <td>{a.total_profit}</td>
                  <td>{a.settlement_status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!shown.length && <p>No matching applications.</p>}
      </section>
    </>
  );
}

function Manager(p: ProductProps<S['IPODashboard']>) {
  const brokers = useRead<S['BrokerDashboard']>('dashboards/investments', p.revision, p.expired);
  const [tab, setTab] = useState('Dashboard'),
    [id, setId] = useState(0),
    [period, setPeriod] = useState(() => initialPeriod(p.data.today)),
    [offer, setOffer] = useState(''),
    [applicant, setApplicant] = useState(''),
    [datedDetail, setDatedDetail] = useState(false);
  const current =
    period.mode === 'range' && !period.start && period.end === p.data.today && !offer && !applicant;
  const invalid = periodProblem(period, p.data.today);
  const past = useRead<S['IPODashboard']>(
    current || invalid
      ? null
      : query('dashboards/ipo', { ...periodArgs(period, 'as_of'), offer_id: offer, applicant }),
    p.revision,
    p.expired,
  );
  const v = current ? p.data : past?.data;
  const day = v?.as_of ?? period.end;
  if (!brokers?.data)
    return <Notice error={!!brokers?.error}>{brokers?.error ?? 'Loading custody accounts…'}</Notice>;
  const props: IProps = { ...p, brokers: brokers.data.brokers, instruments: brokers.data.instruments };
  const source = datedDetail ? (v?.applications ?? []) : p.data.applications;
  const active = id ? source.find((a) => a.id === id) : source[0];
  return (
    <>
      <div className="action-row">
        {['Dashboard', 'Issues & applications', 'Application ledger', 'Friend receipts & fills'].map(
          (s) => (
            <button
              key={s}
              aria-pressed={tab === s}
              onClick={() => {
                setDatedDetail(false);
                if (s === 'Application ledger' && !id) setId(p.data.applications[0]?.id ?? 0);
                setTab(s);
              }}
            >
              {s}
            </button>
          ),
        )}
      </div>
      {tab === 'Dashboard' ? (
        <>
          <section className="panel">
            <h2>IPO filters</h2>
            <div className="report-filters">
              <PeriodControls
                value={period}
                onChange={setPeriod}
                today={p.data.today}
                from="IPO activity from"
                through="IPO dashboard as of"
              />
              <Pick label="Filter issue" value={offer} onChange={(e) => setOffer(e.target.value)}>
                <option value="">All IPOs</option>
                {p.data.offers.map((o) => (
                  <option key={o.id} value={o.id}>
                    {o.name}
                  </option>
                ))}
              </Pick>
              <Pick
                label="Filter applicant"
                value={applicant}
                onChange={(e) => setApplicant(e.target.value)}
              >
                <option value="">Everyone</option>
                {[
                  ...new Map(
                    p.data.applications.map((a) => [
                      a.friend_id ? `friend:${a.friend_id}` : 'owner',
                      a.friend_id ? `Friend · ${a.applicant}` : 'Owner',
                    ]),
                  ).entries(),
                ].map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </Pick>
            </div>
          </section>
          {invalid ? (
            <Notice error>{invalid}</Notice>
          ) : v ? (
            <Summary
              v={v}
              currency={p.currency}
              offer={offer}
              applicant={applicant}
              open={(n) => {
                setId(n);
                setDatedDetail(Boolean(day && day !== p.data.today));
                setTab('Application ledger');
              }}
            />
          ) : (
            <Notice>{past?.error ?? 'Loading dated totals…'}</Notice>
          )}
        </>
      ) : tab === 'Issues & applications' ? (
        <>
          <IssueForm {...props} />
          <section className="panel">
            <h2>Issue register</h2>
            {p.data.offers.map((o) => (
              <details key={o.id}>
                <summary>
                  {o.name} · {o.symbol}
                </summary>
                <p>
                  {o.open_date} → {o.close_date}; allotment {o.allotment_date ?? 'unscheduled'}; listing{' '}
                  {o.listing_date ?? 'unscheduled'}. Band {o.band_low}–{o.band_high}; {o.lot_size} shares
                  per lot.
                </p>
                <p>
                  {o.issue_details} {o.description}
                </p>
              </details>
            ))}
          </section>
          <ApplyForm {...props} />
        </>
      ) : tab === 'Friend receipts & fills' ? (
        <Receipts {...props} />
      ) : (
        <>
          <section className="panel">
            <h2>{datedDetail ? `Application ledger through ${day}` : 'Current application ledger'}</h2>
            <Pick
              label="Select application"
              value={active?.id ?? ''}
              onChange={(e) => setId(Number(e.target.value))}
            >
              {source.map((a) => (
                <option key={a.id} value={a.id}>
                  #{a.id} · {a.ipo_name} · {a.applicant} · {a.reference}
                </option>
              ))}
            </Pick>
            {active ? <Timeline a={active} /> : <p>Record an application first.</p>}
          </section>
          {datedDetail ? (
            <button onClick={() => setDatedDetail(false)}>
              Open current application to post an event
            </button>
          ) : (
            active && <ApplicationAction key={active.id} a={active} p={props} />
          )}
        </>
      )}
    </>
  );
}
export function IPOManager({ session, expired }: { session: Session; expired: () => void }) {
  return (
    <ProductPage<S['IPODashboard']>
      path="dashboards/ipo"
      scope="ipo"
      session={session}
      expired={expired}
    >
      {(p) => <Manager {...p} />}
    </ProductPage>
  );
}
