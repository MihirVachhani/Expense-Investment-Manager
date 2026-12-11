import { useState } from 'react';
import { Field, Notice } from '../components';
import { useBookRefresh } from '../bookRefresh';
import { useRead, type S } from '../personal/state';
import { reportLink } from './controls';
import '../personal/personal.css';
import './reports.css';

export function Overview({ expired }: { expired: () => void }) {
  const { revision, refresh, syncError } = useBookRefresh(expired);
  const [day, setDay] = useState(() => new URLSearchParams(location.search).get('as_of') ?? '');
  const read = useRead<S['Overview']>(
      `dashboards/overview${day ? `?as_of=${encodeURIComponent(day)}` : ''}`,
      revision,
      expired,
    ),
    v = read?.data;
  function change(value: string) {
    setDay(value);
    history.replaceState(null, '', `/app/overview${value ? `?as_of=${encodeURIComponent(value)}` : ''}`);
  }
  const link = (component: string, code?: string) =>
    reportLink({ section: 'balances', component, ledger_code: code, end: v?.as_of });
  return (
    <div className="finance analytics">
      {syncError && (
        <Notice error>
          Live updates are unavailable. The last successful balance sheet may be out of date.
        </Notice>
      )}
      <header className="report-header">
        <div>
          <p className="eyebrow">CONSOLIDATED POSITION</p>
          <h2>Your book at cost</h2>
          <p>Owned assets and recorded obligations at the close of the selected date.</p>
        </div>
        <div className="report-tools">
          <Field label="Overview as of">
            {(p) => (
              <input
                {...p}
                type="date"
                value={day || v?.as_of || ''}
                max={v?.today}
                onChange={(e) => change(e.target.value)}
              />
            )}
          </Field>
          <button onClick={refresh}>Refresh overview</button>
        </div>
      </header>
      {read?.error ? (
        <Notice error>{read.error}</Notice>
      ) : !v ? (
        <Notice>Reading the balance sheet…</Notice>
      ) : (
        <>
          <div className="metrics headline-metrics" aria-label="Balance sheet totals">
            {[
              ['Financial assets', v.financial_assets],
              ['Outstanding liabilities', v.outstanding_liabilities],
              ['Net worth', v.net_worth],
            ].map(([label, n]) => (
              <div key={label}>
                <span>{label}</span>
                <strong>
                  {v.currency} {n}
                </strong>
              </div>
            ))}
          </div>
          {!v.posted_events && (
            <Notice>
              No journal entries through {v.as_of}.{' '}
              <a href="/app/accounts">Open Bank Accounts &amp; Cash</a> to record opening balances.
            </Notice>
          )}
          <section className="panel">
            <p className="eyebrow">BALANCE SHEET · {v.as_of}</p>
            <h2>What contributes to net worth</h2>
            <p>
              Net worth equals financial assets less outstanding liabilities. Select a component to
              inspect its postings.
            </p>
            <div className="table-scroll" role="region" aria-label="Balance components" tabIndex={0}>
              <table>
                <caption>Disjoint book balances · {v.currency}</caption>
                <thead>
                  <tr>
                    <th>Component</th>
                    <th>Definition / accounts</th>
                    <th>Balance</th>
                    {v.components.some((c) => c.asset_share_bps !== null) && <th>Share of assets</th>}
                  </tr>
                </thead>
                <tbody>
                  {v.components.map((c) => (
                    <tr key={c.key}>
                      <th scope="row">
                        <a href={link(c.key)}>{c.label}</a>
                      </th>
                      <td>
                        {c.definition}
                        {c.accounts.length > 0 && (
                          <details>
                            <summary>Contributing ledgers ({c.accounts.length})</summary>
                            <ul className="source-list">
                              {c.accounts.map((a) => (
                                <li key={a.code}>
                                  <a href={link(c.key, a.code)}>{a.label}</a>
                                  <span>{a.amount}</span>
                                </li>
                              ))}
                            </ul>
                          </details>
                        )}
                      </td>
                      <td className="money">{c.amount}</td>
                      {v.components.some((x) => x.asset_share_bps !== null) && (
                        <td>
                          {c.asset_share_bps === null ? (
                            '—'
                          ) : (
                            <>
                              <meter
                                aria-label={`${c.label} share of financial assets`}
                                min={0}
                                max={10000}
                                value={c.asset_share_bps}
                              />
                              <small>{c.asset_share_percent}%</small>
                            </>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="panel">
            <h2>Bank balances</h2>
            <p>Liens are already in the statement balance. Only available funds can be spent.</p>
            {v.banks.length ? (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Bank account</th>
                      <th>Available</th>
                      <th>Held</th>
                      <th>Statement balance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {v.banks.map((b) => (
                      <tr key={b.id}>
                        <th scope="row">
                          <a
                            href={reportLink({
                              section: 'balances',
                              component: 'banks',
                              account: `cash:${b.id}`,
                              end: v.as_of,
                            })}
                          >
                            {b.nickname}
                          </a>
                        </th>
                        <td>{b.available}</td>
                        <td>{b.blocked}</td>
                        <td>{b.balance}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p>No bank accounts opened by this date.</p>
            )}
          </section>
          <details className="panel">
            <summary>Reconcile net worth to posted equity and earnings</summary>
            <p>These explain the same net worth; they are not additional assets.</p>
            <dl className="bridge">
              {Object.entries(v.equity_bridge).map(([k, n]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>
                    {v.currency} {n}
                  </dd>
                </div>
              ))}
            </dl>
          </details>
          <nav className="panel" aria-label="Dashboard workspaces">
            <h2>Your dashboards</h2>
            <div className="report-links">
              {[
                ['personal', 'Personal Expense'],
                ['investments', 'Demat & Investments'],
                ['ipo', 'IPO Manager'],
                ['deposits', 'Fixed Deposits'],
                ['reports', 'Reports & Analytics'],
              ].map(([id, label]) => (
                <a key={id} href={`/app/${id}`}>
                  {label} →
                </a>
              ))}
            </div>
          </nav>
        </>
      )}
    </div>
  );
}
