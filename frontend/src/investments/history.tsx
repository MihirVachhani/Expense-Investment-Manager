import { useState, type FormEvent } from 'react';
import { Notice } from '../components';
import { query, useRead } from '../personal/state';
import { Input, Select, actions, chargeNames, instrumentName, readText, useDesk, type S } from './desk';

type Filter = { broker: string; instrument: string; event: number | null; through: string };
export function BrokerDetail({
  id,
  select,
  readOnly = false,
  through,
}: {
  id: number;
  select: (n: number | null) => void;
  readOnly?: boolean;
  through?: string;
}) {
  const { data, banks, currency, revision, expired, busy, post } = useDesk();
  const r = useRead<S['BrokerRow']>(
    `investments/history/${id}${through ? `?as_of=${encodeURIComponent(through)}` : ''}`,
    revision,
    expired,
  );
  const row = r?.data;
  if (!row) return <Notice error={!!r?.error}>{r?.error ?? 'Loading event…'}</Notice>;
  async function undo(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const d = new FormData(e.currentTarget);
    if (row)
      await post({
        kind: 'reverse',
        broker_id: row.broker_id,
        currency,
        date: readText(d, 'date'),
        linked_id: id,
        description: readText(d, 'reason'),
      });
  }
  return (
    <section className="audit-sheet" aria-label="Broker event detail">
      <div className="section-head">
        <h3>Broker event #{id}</h3>
        <button onClick={() => select(null)}>Close detail</button>
      </div>
      <p>
        {actions[row.action]}
        {row.reverses_action ? ` of ${actions[row.reverses_action]}` : ''} · {row.broker} · {row.date}
        <br />
        {row.description}
      </p>
      <p>
        Recorded {row.recorded_at}. Broker reference: {row.reference ?? '—'} · Bank reference:{' '}
        {row.bank_reference ?? '—'}.
      </p>
      {row.charges && (
        <p>
          {Object.entries(chargeNames)
            .map(([k, label]) => `${label}: ${row.charges![k as keyof typeof chargeNames]}`)
            .join(' · ')}
        </p>
      )}
      {row.bank_id && (
        <p>
          Bank endpoint at posting: {banks.find((b) => b.id === row.bank_id)?.nickname} (slot{' '}
          {row.bank_id}). Remittance fee: {row.currency} {row.fee}.
        </p>
      )}
      {(row.reverses_action ?? row.action) === 'sell' && (
        <p>
          Net proceeds {row.net} · Released basis {row.basis} · Realized P&amp;L {row.realized} · Return{' '}
          {row.return_percent === null ? '—' : `${row.return_percent}%`}. Proceeds at execution:{' '}
          {row.pending ? 'pending' : 'available'}.
        </p>
      )}
      <div className="table-scroll">
        <table>
          <caption>Signed journal lines · {row.currency} · debit positive</caption>
          <thead>
            <tr>
              <th>Ledger</th>
              <th>Amount</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(row.lines).map(([k, n]) => (
              <tr key={k}>
                <td>{k}</td>
                <td>{n}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {row.allocations.length > 0 && (
        <div className="table-scroll">
          <table>
            <caption>Acquisition links (weighted-average basis)</caption>
            <thead>
              <tr>
                <th>Acquisition</th>
                <th>Units</th>
                <th>Net proceeds</th>
                <th>Released basis</th>
              </tr>
            </thead>
            <tbody>
              {row.allocations.map((a) => (
                <tr key={a.event_id}>
                  <td>
                    <button className="row-link" onClick={() => select(a.event_id)}>
                      #{a.event_id}
                    </button>
                  </td>
                  <td>{a.quantity}</td>
                  <td>{a.net}</td>
                  <td>{a.basis}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {row.releases.map((a) => (
        <p key={a.sale_id}>
          Release {a.amount} against{' '}
          <button className="row-link" onClick={() => select(a.sale_id)}>
            sale #{a.sale_id}
          </button>
        </p>
      ))}
      <div className="action-row">
        {row.linked_id &&
          (row.action === 'match' ? (
            <a href={`/app/accounts?event=${row.linked_id}`}>Original bank funding #{row.linked_id}</a>
          ) : (
            <button onClick={() => select(row.linked_id)}>Original #{row.linked_id}</button>
          ))}
        {row.reversed_by && (
          <button onClick={() => select(row.reversed_by)}>Reversal #{row.reversed_by}</button>
        )}
      </div>
      {row.action === 'ipo_allotment' && (
        <p>
          Correct this allotment in <a href="/app/ipo">IPO Manager</a> after unwinding dependent sales.
        </p>
      )}
      {!readOnly &&
        !row.reversed_by &&
        !['opening_cash', 'reverse', 'ipo_allotment'].includes(row.action) && (
          <details>
            <summary>Correct this entry</summary>
            <p>
              A reversal appends compensating lines. Unwind later position movements and dependent
              settlements first.
            </p>
            <form onSubmit={undo}>
              <Input
                label="Correction date"
                name="date"
                type="date"
                defaultValue={data.today}
                min={row.date}
                max={data.today}
                required
              />
              <Input label="Reversal reason" name="reason" required maxLength={500} />
              <button disabled={busy}>Post broker reversal</button>
            </form>
          </details>
        )}
    </section>
  );
}

export function History({ filter, setFilter }: { filter: Filter; setFilter: (f: Filter) => void }) {
  const { data, revision, expired } = useDesk();
  const [trades, setTrades] = useState(false),
    [start, setStart] = useState(''),
    [end, setEnd] = useState(filter.through),
    [cursor, setCursor] = useState<number | null>(null);
  const result = useRead<S['BrokerPage']>(
    query('investments/history', {
      broker_id: filter.broker,
      instrument_id: filter.instrument,
      start,
      end,
      trades_only: trades ? 'true' : 'false',
      cursor,
    }),
    revision,
    expired,
  );
  const select = (n: number | null) => setFilter({ ...filter, event: n });
  return (
    <section className="panel">
      <p className="eyebrow">AUDIT TRAIL</p>
      <h2>Investment history</h2>
      <div className="finance-filters">
        <Select
          label="History view"
          value={trades ? 'trades' : 'all'}
          onChange={(e) => {
            setTrades(e.target.value === 'trades');
            setCursor(null);
          }}
        >
          <option value="all">All broker activity</option>
          <option value="trades">Consolidated trade view</option>
        </Select>
        <Select
          label="Filter broker"
          value={filter.broker}
          onChange={(e) => {
            setFilter({ ...filter, broker: e.target.value });
            setCursor(null);
          }}
        >
          <option value="">Both accounts</option>
          {data.brokers.map((b) => (
            <option key={b.id} value={b.id}>
              {b.nickname}
            </option>
          ))}
        </Select>
        <Select
          label="Filter instrument"
          value={filter.instrument}
          onChange={(e) => {
            setFilter({ ...filter, instrument: e.target.value });
            setCursor(null);
          }}
        >
          <option value="">All instruments</option>
          {data.instruments.map((i) => (
            <option key={i.id} value={i.id}>
              {instrumentName(i)}
            </option>
          ))}
        </Select>
        <Input
          label="History from"
          type="date"
          value={start}
          onChange={(e) => {
            setStart(e.target.value);
            setCursor(null);
          }}
        />
        <Input
          label="History through"
          type="date"
          value={end}
          onChange={(e) => {
            setEnd(e.target.value);
            setCursor(null);
          }}
        />
      </div>
      {filter.event !== null && (
        <BrokerDetail
          key={filter.event}
          id={filter.event}
          select={select}
          through={end}
          readOnly={!!end && end < data.today}
        />
      )}
      {result?.error ? (
        <Notice error>{result.error}</Notice>
      ) : !result?.data ? (
        <Notice>Loading history…</Notice>
      ) : (
        <>
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Broker history table">
            <table>
              <caption>Latest first · original and compensating entries are both retained</caption>
              <thead>
                <tr>
                  {[
                    'Date / ID',
                    'Broker',
                    'Action',
                    'Instrument',
                    'Units',
                    'Price',
                    'Gross',
                    'Trade charges',
                    'Event amount',
                    'Released / added basis',
                    'Net sale',
                    'Realized P&L',
                    'Reference',
                  ].map((c) => (
                    <th key={c}>{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.data.items.map((r) => (
                  <tr key={r.event_id}>
                    <td>
                      <button
                        className="row-link"
                        onClick={() => select(r.event_id)}
                        aria-label={`Inspect broker event ${r.event_id}`}
                      >
                        {r.date}
                        <small>#{r.event_id}</small>
                      </button>
                    </td>
                    <td>{r.broker}</td>
                    <td>
                      {actions[r.action]}
                      {r.reverses_action && <small>{actions[r.reverses_action]}</small>}
                      {r.reversed_by && <small>Reversed by #{r.reversed_by}</small>}
                    </td>
                    <td>{r.symbol ?? '—'}</td>
                    <td>{r.quantity ?? '—'}</td>
                    <td>{r.price ?? '—'}</td>
                    <td>{r.charges ? r.gross : '—'}</td>
                    <td>{r.charges ? r.trade_charge_total : '—'}</td>
                    <td>{r.amount}</td>
                    <td>{r.symbol ? r.basis : '—'}</td>
                    <td>{(r.reverses_action ?? r.action) === 'sell' ? r.net : '—'}</td>
                    <td>{(r.reverses_action ?? r.action) === 'sell' ? r.realized : '—'}</td>
                    <td>{r.reference ?? r.bank_reference ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!result.data.items.length && <p>No entries match these filters.</p>}
          <div className="action-row">
            {cursor && <button onClick={() => setCursor(null)}>Newest activity</button>}
            {result.data.next_cursor && (
              <button onClick={() => setCursor(result.data!.next_cursor)}>Older activity</button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
