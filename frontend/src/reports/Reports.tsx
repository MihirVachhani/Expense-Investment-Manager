import { useState, type FormEvent } from 'react';
import { Notice } from '../components';
import { useBookRefresh } from '../bookRefresh';
import { useRead, type S } from '../personal/state';
import {
  choices,
  initialPeriod,
  periodArgs,
  periodProblem,
  PeriodControls,
  reportLink,
  searchString,
  SelectFilter,
  type Period,
} from './controls';
import '../personal/personal.css';
import './reports.css';

type Section = S['ReportPage']['section'];
const names: Record<Section, string> = {
  personal: 'Personal activity',
  investments: 'Investment activity',
  positions: 'Owned positions',
  ipo: 'IPO settlements and sales',
  deposits: 'Fixed deposit activity',
  balances: 'Balance ledger',
};
const definitions: Record<Section, string> = {
  personal:
    'Income and net expenses follow their reporting account, including refunds and bank-paid fees. Transfers contribute no principal to savings.',
  investments:
    'Actual broker activity. Purchases include buy charges; net sale proceeds are after selling charges. Corrections offset the original economics on the correction date.',
  positions:
    'A position is one owned broker and instrument. Quantities, status and remaining cost use all movements through the end date, regardless of the start date.',
  ipo: 'One row per event and application. A split receipt or execution contributes only its allocation. Principal and agreed profit outstanding are end-date balances; deal and portfolio gains are separate measures.',
  deposits:
    'Confirmed earnings, actual cash and documented withholding are separate. Quotes and net-only evidence have no posted income or cash. Carrying amounts are balances through the end date.',
  balances:
    'One signed movement per component ledger. The balance before the period plus period changes equals the closing balance. Liabilities are shown as positive amounts owed.',
};
type Dim =
  | 'account'
  | 'category_id'
  | 'instrument_id'
  | 'offer_id'
  | 'applicant'
  | 'transaction_type'
  | 'asset_class'
  | 'position_status'
  | 'component'
  | 'ledger_code';
const dims: Record<Section, Dim[]> = {
  personal: ['account', 'category_id', 'transaction_type'],
  investments: ['account', 'instrument_id', 'asset_class', 'transaction_type'],
  positions: ['account', 'instrument_id', 'asset_class', 'position_status'],
  ipo: ['account', 'offer_id', 'applicant', 'instrument_id', 'transaction_type'],
  deposits: ['account', 'transaction_type'],
  balances: ['component', 'account', 'ledger_code'],
};
type Filters = { section: Section; period: Period; fields: Partial<Record<Dim, string>> };
function fromUrl(today: string): Filters {
  const q = new URLSearchParams(location.search);
  const raw = q.get('section') ?? '';
  const section = Object.hasOwn(names, raw) ? (raw as Section) : 'personal';
  const p = initialPeriod(today);
  p.start = q.get('start') ?? '';
  p.end = q.get('end') ?? today;
  if (q.has('month')) {
    p.mode = 'month';
    p.month = q.get('month')!;
  } else if (q.has('year')) {
    p.mode = 'year';
    p.year = q.get('year')!;
  }
  return {
    section,
    period: p,
    fields: Object.fromEntries(dims[section].filter((k) => q.has(k)).map((k) => [k, q.get(k)!])),
  };
}
function query(f: Filters) {
  return searchString({
    section: f.section,
    ...periodArgs(f.period),
    ...f.fields,
    ...(f.section === 'balances' && !f.fields.component ? { component: 'banks' } : {}),
  });
}

function Source({
  id,
  through,
  revision,
  expired,
  select,
}: {
  id: number;
  through: string;
  revision: number;
  expired: () => void;
  select: (n: number | null) => void;
}) {
  const r = useRead<S['ReportEvent']>(`reports/events/${id}?as_of=${through}`, revision, expired);
  const v = r?.data;
  return (
    <section className="audit-sheet" aria-label="Report source event">
      <div className="section-head">
        <h3>Source event #{id}</h3>
        <button onClick={() => select(null)}>Close source</button>
      </div>
      {v ? (
        <>
          <p>
            {v.date} · {v.domain} / {v.action} · {v.description}
            <br />
            Recorded {v.recorded_at}
            {v.references.length > 0 && ` · ${v.references.join(', ')}`}
          </p>
          {v.subjects.length > 0 && <p>{v.subjects.join(' · ')}</p>}
          {v.lines.length ? (
            <div className="table-scroll">
              <table>
                <caption>
                  Entire posted event, including other allocations · debit positive · {v.currency}
                </caption>
                <thead>
                  <tr>
                    <th>Ledger</th>
                    <th>Signed amount</th>
                  </tr>
                </thead>
                <tbody>
                  {v.lines.map((l) => (
                    <tr key={l.code}>
                      <td>
                        {l.label}
                        <small>{l.code}</small>
                      </td>
                      <td>{l.signed_amount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>No cash or cost legs on this event.</p>
          )}
          <div className="action-row">
            {v.original && <button onClick={() => select(v.original)}>Original #{v.original}</button>}
            {v.reversed_by && (
              <button onClick={() => select(v.reversed_by)}>Reversal #{v.reversed_by}</button>
            )}
          </div>
        </>
      ) : (
        <Notice error={!!r?.error}>{r?.error ?? 'Reading source event…'}</Notice>
      )}
    </section>
  );
}

function Desk({
  opt,
  revision,
  refresh,
  expired,
}: {
  opt: S['ReportOptions'];
  revision: number;
  refresh: () => void;
  expired: () => void;
}) {
  const [applied, setApplied] = useState(() => fromUrl(opt.today)),
    [draft, setDraft] = useState(applied),
    [selected, select] = useState<number | null>(() => {
      const id = Number(new URLSearchParams(location.search).get('event'));
      return Number.isSafeInteger(id) && id > 0 ? id : null;
    });
  const [paging, setPaging] = useState<{ base: string; revision: number; trail: string[] }>({
    base: '',
    revision: -1,
    trail: [],
  });
  const base = query(applied),
    trail = paging.base === base && paging.revision === revision ? paging.trail : [];
  const r = useRead<S['ReportPage']>(
      `reports?${base}${trail.length ? `&cursor=${encodeURIComponent(trail.at(-1) ?? '')}` : ''}`,
      revision,
      expired,
    ),
    v = r?.data;
  const d = draft.section,
    f = draft.fields;
  const problem = periodProblem(draft.period, opt.today);
  function apply(e: FormEvent) {
    e.preventDefault();
    if (problem) return;
    setApplied(draft);
    select(null);
    setPaging({ base: '', revision: -1, trail: [] });
    history.replaceState(null, '', `/app/reports?${query(draft)}`);
  }
  function update(k: Dim, s: string) {
    const fields = { ...f, [k]: s };
    if (k === 'component') delete fields.ledger_code;
    if (k === 'component') delete fields.account;
    if (k === 'account' && d === 'balances') delete fields.ledger_code;
    setDraft({ ...draft, fields });
  }
  const ledgerOptions = opt.ledgers[f.component || 'banks'] ?? [];
  const accountOptions = opt.accounts.filter((c) =>
    d === 'balances'
      ? ledgerOptions.some((l) => l.account === c.value)
      : d === 'ipo'
        ? c.value !== 'cash:4'
        : d === 'personal'
          ? c.value.startsWith('cash:')
          : d === 'deposits'
            ? c.value.startsWith('cash:') && c.value !== 'cash:4'
            : c.value.startsWith('demat:'),
  );
  const lists: Record<Dim, [string, S['Choice'][]]> = {
    account: [
      d === 'ipo'
        ? 'Application funding bank / applying Demat'
        : d === 'personal'
          ? 'Attributed account'
          : 'Account',
      accountOptions,
    ],
    category_id: ['Category', opt.categories],
    instrument_id: ['Instrument', opt.instruments],
    offer_id: ['IPO', opt.offers],
    applicant: ['Applicant', opt.applicants],
    transaction_type: ['Transaction type', choices(opt.types[d] ?? {})],
    asset_class: ['Asset class', choices({ Stock: 'Stock', ETF: 'ETF' })],
    position_status: [
      'Position status',
      choices({ Open: 'Open', 'Partially Sold': 'Partially Sold', Closed: 'Closed' }),
    ],
    component: ['Balance component', opt.components],
    ledger_code: [
      'Component ledger',
      ledgerOptions.filter((l) => !f.account || l.account === f.account),
    ],
  };
  return (
    <div className="finance analytics">
      <header className="report-header">
        <div>
          <p className="eyebrow">REPORT LIBRARY</p>
          <h2>Explore the journal</h2>
          <p>Choose a report and trace each result to its posted source.</p>
        </div>
        <button onClick={refresh}>Refresh reports</button>
      </header>
      <form className="panel" onSubmit={apply}>
        <h2>Report filters</h2>
        <div className="report-filters">
          <SelectFilter
            required
            label="Report"
            value={d}
            onChange={(s) => setDraft({ ...draft, section: s as Section, fields: {} })}
            choices={choices(names)}
          />
          <PeriodControls
            value={draft.period}
            onChange={(period) => setDraft({ ...draft, period })}
            today={opt.today}
          />
          {dims[d]
            .filter((k) => d !== 'balances' || k !== 'account' || accountOptions.length > 0)
            .map((k) => (
              <SelectFilter
                key={k}
                label={lists[k][0]}
                choices={lists[k][1]}
                value={f[k] ?? (k === 'component' ? 'banks' : '')}
                onChange={(s) => update(k, s)}
                required={k === 'component'}
              />
            ))}
        </div>
        <div className="action-row">
          <button className="primary" disabled={!!problem}>
            Apply filters
          </button>
          <button
            type="button"
            onClick={() => {
              const clean = { section: d, period: initialPeriod(opt.today), fields: {} };
              setDraft(clean);
              setApplied(clean);
              select(null);
              setPaging({ base: '', revision: -1, trail: [] });
              history.replaceState(null, '', `/app/reports?${query(clean)}`);
            }}
          >
            Clear filters
          </button>
          {problem ? (
            <span role="alert">{problem}</span>
          ) : (
            base !== query(draft) && <span className="muted">Apply to update results.</span>
          )}
        </div>
      </form>
      {r?.error ? (
        <>
          <Notice error>{r.error}</Notice>
          <button
            onClick={() => {
              setPaging({ base: '', revision: -1, trail: [] });
              refresh();
            }}
          >
            Reload first page
          </button>
        </>
      ) : !v ? (
        <Notice>Reading report…</Notice>
      ) : (
        <section className="panel">
          <p className="eyebrow">
            {v.currency} · {v.start ?? 'Since opening'} → {v.end}
          </p>
          <h2>{names[v.section]}</h2>
          <p>{definitions[v.section]}</p>
          <div className="metrics">
            {v.metrics.map((m) => (
              <div key={m.key}>
                <span>{m.label}</span>
                <strong>
                  {m.unit === 'money' ? `${v.currency} ` : ''}
                  {m.value}
                </strong>
                <small>
                  {m.key === 'opening'
                    ? 'Before the period'
                    : m.basis === 'as_of'
                      ? `Through ${v.end}`
                      : 'Selected period'}
                </small>
              </div>
            ))}
          </div>
          {selected !== null && (
            <Source
              id={selected}
              through={v.end}
              revision={revision}
              expired={expired}
              select={select}
            />
          )}
          {v.rows.length ? (
            <div className="table-scroll" role="region" tabIndex={0} aria-label="Filtered report rows">
              <table>
                <caption>
                  Rows {v.offset + 1}–{v.offset + v.rows.length} of {v.total_rows} · totals cover all
                  matching records
                </caption>
                <thead>
                  <tr>
                    <th>Source</th>
                    {v.columns.map((k) => (
                      <th key={k}>{k}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {v.rows.map((row, i) => (
                    <tr key={`${row.event_id}:${i}`}>
                      <td>
                        {row.event_id !== null && (
                          <button className="row-link" onClick={() => select(row.event_id)}>
                            #{row.event_id}
                          </button>
                        )}
                        {row.drill && (
                          <a className="row-drill" href={reportLink(row.drill)}>
                            Position history
                          </a>
                        )}
                      </td>
                      {row.cells.map((cell, j) => (
                        <td key={j}>{cell}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="empty-report">
              No records match these filters. Any balance shown still includes qualifying earlier
              postings.
            </p>
          )}
          <div className="action-row">
            {trail.length > 0 && (
              <button
                onClick={() => {
                  setPaging({ base, revision, trail: trail.slice(0, -1) });
                  select(null);
                }}
              >
                Previous page
              </button>
            )}
            {v.next_cursor && (
              <button
                onClick={() => {
                  setPaging({ base, revision, trail: [...trail, v.next_cursor!] });
                  select(null);
                }}
              >
                Next page
              </button>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
export function Reports({ expired }: { expired: () => void }) {
  const { revision, refresh, syncError } = useBookRefresh(expired);
  const opt = useRead<S['ReportOptions']>('reports/options', revision, expired);
  return opt?.data ? (
    <>
      {syncError && (
        <Notice error>Live updates are unavailable. Refresh to check the latest report.</Notice>
      )}
      <Desk opt={opt.data} revision={revision} refresh={refresh} expired={expired} />
    </>
  ) : (
    <>
      <Notice error={!!opt?.error}>{opt?.error ?? 'Loading report filters…'}</Notice>
      {opt?.error && <button onClick={refresh}>Retry reports</button>}
    </>
  );
}
