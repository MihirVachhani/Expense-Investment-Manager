import { useState } from 'react';
import { Bar, BarChart, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from 'recharts';
import { Notice } from '../components';
import {
  PeriodControls,
  SelectFilter,
  choices,
  initialPeriod,
  periodArgs,
  periodProblem,
  reportLink,
} from '../reports/controls';
import '../reports/reports.css';
import { AccountCards } from './accounts';
import { query, useFinance, useRead, type S } from './state';

function Breakdown({ name, rows, currency }: { name: string; rows: S['Bucket'][]; currency: string }) {
  return (
    <section>
      <h3>{name}</h3>
      {rows.length ? (
        <div className="table-scroll breakdown">
          <table>
            <thead>
              <tr>
                <th scope="col">{name === 'Daily spending' ? 'Date' : 'Group'}</th>
                <th scope="col">{currency}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={`${i}:${r.label}`}>
                  <td>{r.label}</td>
                  <td className="money">{r.amount}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted">No spending in this period.</p>
      )}
    </section>
  );
}

export function Dashboard({
  onStatement,
}: {
  onStatement: (id: number, start?: string, end?: string) => void;
}) {
  const { book, categories, revision, expired } = useFinance();
  const [period, setPeriod] = useState(() => initialPeriod(book.today, true)),
    [source, setSource] = useState(''),
    [category, setCategory] = useState(''),
    [type, setType] = useState('');
  const periodError = periodProblem(period, book.today);
  const params = {
    ...periodArgs(period),
    source_id: source,
    category_id: category,
    transaction_type: type,
    from_opening: period.mode === 'range' && !period.start ? 'true' : '',
  };
  const { data, error } =
    useRead<S['PersonalDashboard']>(
      periodError ? null : query('dashboards/personal', params),
      revision,
      expired,
    ) ?? {};
  const currency = data?.book.currency ?? book.currency;
  return (
    <section className="panel">
      <p className="eyebrow">PERSONAL DASHBOARD</p>
      <h2>Income and spending</h2>
      <div className="finance-filters">
        <PeriodControls value={period} onChange={setPeriod} today={book.today} />
        <SelectFilter
          label="Dashboard account"
          value={source}
          onChange={setSource}
          choices={book.accounts.map((a) => ({ value: String(a.id), label: a.nickname }))}
        />
        <SelectFilter
          label="Dashboard category"
          value={category}
          onChange={setCategory}
          choices={categories.map((c) => ({ value: String(c.id), label: c.name }))}
        />
        <SelectFilter
          label="Activity to include"
          value={type}
          onChange={setType}
          choices={choices({
            income: 'Income',
            expense: 'Expense',
            refund: 'Refund',
            transfer: 'Transfer',
            investment: 'Investment funding',
            bank_fee: 'Broker funding fee',
            adjustment: 'Adjustment',
            confirmation: 'Transfer confirmation',
            reversal: 'Reversals only',
          })}
        />
      </div>
      {error || periodError ? (
        <Notice error>{error || periodError}</Notice>
      ) : !data ? (
        <Notice>Loading dashboard…</Notice>
      ) : (
        <>
          <div className="metrics">
            {[
              ['Income', data.income],
              ['Net expenses', data.expense],
              ['Net savings', data.net_savings],
            ].map(([label, value]) => (
              <div key={label}>
                <span>{label}</span>
                <strong>
                  {currency} {value}
                </strong>
              </div>
            ))}
          </div>
          <a
            href={reportLink({
              section: 'personal',
              start: data.start,
              end: data.end,
              account: source ? `cash:${source}` : '',
              category_id: category,
              transaction_type: type,
            })}
          >
            Inspect personal activity for this selection →
          </a>
          <h3>Bank balances and cash · as of {data.end}</h3>
          <p className="muted">
            Balances include all postings through this date, independent of spending filters.
          </p>
          <AccountCards
            accounts={data.book.accounts.filter(
              (a) => (!source || a.id === Number(source)) && a.opening_date <= data.end,
            )}
            currency={currency}
            onStatement={(id) => onStatement(id, '', data.end)}
          />
          <h3>Monthly income vs expense</h3>
          {data.monthly.length ? (
            <>
              {data.monthly.reduce(
                (n, m) => n + Number(m.plot_income !== 0) + Number(m.plot_expense !== 0),
                0,
              ) >= 2 && (
                <>
                  <p className="series-key">
                    <span>Income</span>
                    <span>Net expenses</span>
                  </p>
                  <div className="monthly-chart" aria-hidden="true">
                    <ResponsiveContainer width="100%" height={160}>
                      <BarChart data={data.monthly}>
                        <XAxis dataKey="month" tick={{ fontSize: 12 }} />
                        <YAxis
                          hide
                          domain={[
                            data.monthly.some((m) => m.plot_expense < 0 || m.plot_income < 0)
                              ? -1000
                              : 0,
                            data.monthly.some((m) => m.plot_expense > 0 || m.plot_income > 0) ? 1000 : 0,
                          ]}
                        />
                        <ReferenceLine y={0} stroke="var(--muted)" />
                        <Bar
                          dataKey="plot_income"
                          isAnimationActive={false}
                          fill="var(--accent)"
                          maxBarSize={36}
                        />
                        <Bar
                          dataKey="plot_expense"
                          isAnimationActive={false}
                          fill="var(--alert)"
                          maxBarSize={54}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </>
              )}
              <div className="table-scroll">
                <table>
                  <caption>
                    Monthly activity in {currency} · both series share a scale. Expense change compares
                    consecutive full months with activity.
                  </caption>
                  <thead>
                    <tr>
                      <th>Month</th>
                      <th>Income</th>
                      <th>Expenses</th>
                      <th>Net savings</th>
                      <th>Expense change</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.monthly.map((m) => (
                      <tr key={m.month}>
                        <td>{m.month}</td>
                        <td>{m.income}</td>
                        <td>{m.expense}</td>
                        <td>{m.savings}</td>
                        <td>{m.expense_change ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <p className="muted">No personal income or expense entries in this period.</p>
          )}
          <div className="breakdown-grid">
            <Breakdown name="Category breakdown" rows={data.categories} currency={currency} />
            <Breakdown name="Payment mode distribution" rows={data.payment_modes} currency={currency} />
            <Breakdown name="Daily spending" rows={data.daily} currency={currency} />
          </div>
          <h3>Account-wise transactions</h3>
          <div className="table-scroll">
            <table>
              <caption>
                Period cash movement excludes openings; spending follows the original expense account.
              </caption>
              <thead>
                <tr>
                  {['Account', 'Transactions', 'Received', 'Paid', 'Net expenses'].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.activity.map((a) => (
                  <tr key={a.source_id}>
                    <td>
                      <button
                        className="row-link"
                        onClick={() => {
                          onStatement(a.source_id, data.start, data.end);
                          document.getElementById('daily-spend')?.scrollIntoView();
                        }}
                      >
                        {a.account}
                      </button>
                    </td>
                    <td>{a.count}</td>
                    <td>{a.received}</td>
                    <td>{a.paid}</td>
                    <td>{a.expense}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
