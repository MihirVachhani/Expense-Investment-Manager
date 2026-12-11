import { useState } from 'react';
import { Notice } from '../components';
import { query, useRead } from '../personal/state';
import { actions, chargeNames, instrumentName, useDesk, type S } from './desk';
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

function Holdings({
  kind,
  rows,
  through,
}: {
  kind: 'Stock' | 'ETF';
  rows: S['PositionView'][];
  through: string;
}) {
  const { data, openHistory } = useDesk();
  const holdings = rows.filter((p) => p.instrument.kind === kind);
  return (
    <section className="panel">
      <h2>{kind === 'Stock' ? 'Stock holdings' : 'ETF holdings'}</h2>
      {holdings.length ? (
        <div className="table-scroll" tabIndex={0} role="region" aria-label={`${kind} holdings table`}>
          <table>
            <caption>Book cost and realized results by broker and instrument</caption>
            <thead>
              <tr>
                {[
                  'Instrument',
                  'Broker',
                  'Status',
                  'Opening units',
                  'IPO units',
                  'Bought',
                  'Sold',
                  'Remaining',
                  'Avg purchase cost / unit',
                  'Remaining cost / unit',
                  'Remaining basis',
                  'Purchase cost',
                  'Net proceeds',
                  'Realized P&L',
                  'Return',
                ].map((c) => (
                  <th key={c}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {holdings.map((p) => (
                <tr key={`${p.broker_id}-${p.instrument.id}`}>
                  <td>
                    <button
                      className="row-link"
                      onClick={() => openHistory(p.broker_id, p.instrument.id, undefined, through)}
                    >
                      {p.instrument.symbol}
                    </button>
                    <small>{p.instrument.exchange}</small>
                  </td>
                  <td>{data.brokers.find((b) => b.id === p.broker_id)?.nickname}</td>
                  <td>{p.status}</td>
                  <td>{p.opened_quantity}</td>
                  <td>{p.ipo_quantity}</td>
                  <td>{p.purchased_quantity}</td>
                  <td>{p.sold_quantity}</td>
                  <td>{p.remaining_quantity}</td>
                  <td>{p.average_purchase_cost ?? '—'}</td>
                  <td>{p.average_cost ?? '—'}</td>
                  <td>{p.remaining_cost}</td>
                  <td>{p.performance.purchase_cost}</td>
                  <td>{p.performance.net_sales}</td>
                  <td>{p.performance.realized}</td>
                  <td>
                    {p.performance.return_percent === null ? '—' : `${p.performance.return_percent}%`}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted">No {kind.toLowerCase()} holdings recorded by this date.</p>
      )}
      {holdings.map((p) => (
        <details key={`${p.broker_id}:${p.instrument.id}`} className="allocation">
          <summary>
            {p.instrument.symbol} · {data.brokers.find((b) => b.id === p.broker_id)?.nickname} · original
            acquisitions
          </summary>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  {[
                    'Acquisition',
                    'Original cost',
                    'Units',
                    'Sold',
                    'Remaining',
                    'Attributed net sales',
                    'Pooled basis released',
                    'Realized',
                    'Status',
                    'Sales',
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {p.acquisitions.map((a) => (
                  <tr key={a.event_id}>
                    <td>
                      <button
                        className="row-link"
                        onClick={() => openHistory(p.broker_id, p.instrument.id, a.event_id, through)}
                      >
                        #{a.event_id} · {a.date}
                      </button>
                    </td>
                    <td>{a.original_cost}</td>
                    <td>{a.quantity}</td>
                    <td>{a.sold_quantity}</td>
                    <td>{a.remaining}</td>
                    <td>{a.net_sales}</td>
                    <td>{a.allocated_basis}</td>
                    <td>{a.realized}</td>
                    <td>{a.status}</td>
                    <td>
                      {a.sale_ids.map((id) => (
                        <button
                          key={id}
                          className="row-link"
                          onClick={() => openHistory(p.broker_id, p.instrument.id, id, through)}
                        >
                          #{id}{' '}
                        </button>
                      ))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      ))}
    </section>
  );
}
function Recent({
  kind,
  view,
  broker,
  instrument,
}: {
  kind: 'Stock' | 'ETF';
  view: S['BrokerDashboard'];
  broker: string;
  instrument: string;
}) {
  const { revision, expired } = useDesk();
  const fields = {
    start: view.performance_from,
    end: view.as_of,
    broker_id: broker,
    instrument_id: instrument,
    asset_class: kind,
  };
  const r = useRead<S['BrokerPage']>(
    query('investments/history', { ...fields, limit: 5 }),
    revision,
    expired,
  );
  const link = {
    section: 'investments',
    start: view.performance_from,
    end: view.as_of,
    account: broker ? `demat:${broker}` : '',
    instrument_id: instrument,
    asset_class: kind,
  };
  return (
    <section className="panel">
      <h2>{kind} transaction history</h2>
      <p>
        Latest position movements in the selected period ·{' '}
        <a href={reportLink(link)}>Full {kind} activity report</a>
      </p>
      {r?.data ? (
        r.data.items.length ? (
          <div className="table-scroll" role="region" aria-label={`${kind} transactions`} tabIndex={0}>
            <table>
              <thead>
                <tr>
                  {[
                    'Source',
                    'Date',
                    'Demat',
                    'Instrument',
                    'Movement',
                    'Units',
                    'Execution price',
                    'Trade charges',
                    'Net sale',
                    'Realized P&L',
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {r.data.items.map((x) => (
                  <tr key={x.event_id}>
                    <td>
                      <a href={reportLink({ ...link, event: x.event_id })}>#{x.event_id}</a>
                    </td>
                    <td>{x.date}</td>
                    <td>{x.broker}</td>
                    <td>{x.symbol}</td>
                    <td>
                      {x.reverses_action ? 'Reverse: ' : ''}
                      {actions[x.reverses_action ?? x.action]}
                    </td>
                    <td>{x.quantity}</td>
                    <td>{x.price ?? '—'}</td>
                    <td>{x.charges ? x.trade_charge_total : '—'}</td>
                    <td>{(x.reverses_action ?? x.action) === 'sell' ? x.net : '—'}</td>
                    <td>{(x.reverses_action ?? x.action) === 'sell' ? x.realized : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p>No {kind} transactions match this period.</p>
        )
      ) : (
        <Notice error={!!r?.error}>{r?.error ?? 'Loading transactions…'}</Notice>
      )}
    </section>
  );
}
function Summary({
  view,
  broker,
  instrument,
  status,
  setStatus,
}: {
  view: S['BrokerDashboard'];
  broker: string;
  instrument: string;
  status: string;
  setStatus: (s: string) => void;
}) {
  const { banks, openHistory } = useDesk();
  const p = view.performance;
  return (
    <>
      <section className="panel">
        <p className="eyebrow">INVESTMENT DASHBOARD · {view.currency}</p>
        <h2>Trading position through {view.as_of}</h2>
        <p>
          Execution activity: {view.performance_from ?? 'since opening'} through {view.as_of}. Trading
          cash is the end-date balance of the selected Demat accounts, across all instruments.
        </p>
        <div className="metrics">
          {[
            ['Total purchase cost', p.purchase_cost],
            ['Gross sales', p.gross_sales],
            ['Net sale proceeds', p.net_sales],
            ['Realized P&L', p.realized],
            ['Available trading funds', view.available_funds],
            ['Pending sale proceeds', view.pending_proceeds],
            ['Trade charges paid', p.total_charges],
          ].map(([k, v]) => (
            <div key={k}>
              <span>{k}</span>
              <strong>
                {view.currency} {v}
              </strong>
            </div>
          ))}
        </div>
        <p>
          Realized return: {p.return_percent === null ? '— (no released basis)' : `${p.return_percent}%`}{' '}
          · Released cost basis: {p.released_basis}.
        </p>
        <details>
          <summary>Charges by type</summary>
          <dl className="fee-list">
            {Object.entries(chargeNames).map(([k, label]) => (
              <div key={k}>
                <dt>{label}</dt>
                <dd>{p.charges[k as keyof typeof chargeNames]}</dd>
              </div>
            ))}
            <div>
              <dt>Separate bank remittance fees</dt>
              <dd>{p.bank_fees}</dd>
            </div>
            <div>
              <dt>Separate broker remittance fees</dt>
              <dd>{p.broker_fees}</dd>
            </div>
          </dl>
        </details>
      </section>
      <section className="panel">
        <h2>Demat accounts</h2>
        <div className="balance-cards">
          {view.brokers.map((b) => (
            <article className="balance-card" key={b.id}>
              <p className="eyebrow">
                {b.broker_name} · Demat {b.id}
              </p>
              <h3>{b.nickname}</h3>
              <strong>
                Available {view.currency} {b.available}
              </strong>
              <p>
                Pending {b.pending} · Opening {b.opening_funds} on {b.opening_date}
                <br />
                Current linked bank: {banks.find((a) => a.id === b.bank_id)?.nickname}
              </p>
              <dl className="fee-list">
                {[
                  ['Purchase cost', b.performance.purchase_cost],
                  ['Net sales', b.performance.net_sales],
                  ['Realized P&L', b.performance.realized],
                  ['Trade charges', b.performance.total_charges],
                  [
                    'Realized return',
                    b.performance.return_percent === null ? '—' : `${b.performance.return_percent}%`,
                  ],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
              <button onClick={() => openHistory(b.id, undefined, undefined, view.as_of)}>
                View {b.nickname} history
              </button>
            </article>
          ))}
        </div>
      </section>
      <section className="panel">
        <h2>Position status · {view.as_of}</h2>
        <p>
          Counts and remaining basis reflect every prior movement. The holdings tables show lifetime
          position history.
        </p>
        <div className="metrics">
          {['Open', 'Partially Sold', 'Closed'].map((s) => (
            <div key={s}>
              <span>{s} positions</span>
              <strong>{view.positions.filter((p) => p.status === s).length}</strong>
            </div>
          ))}
        </div>
        <SelectFilter
          label="Holdings status"
          value={status}
          onChange={setStatus}
          choices={choices({ Open: 'Open', 'Partially Sold': 'Partially Sold', Closed: 'Closed' })}
        />
        <a
          href={reportLink({
            section: 'positions',
            end: view.as_of,
            account: broker ? `demat:${broker}` : '',
            instrument_id: instrument,
            position_status: status,
          })}
        >
          Inspect end-date positions →
        </a>
      </section>
      <Holdings
        kind="Stock"
        rows={view.positions.filter((p) => !status || p.status === status)}
        through={view.as_of}
      />
      <Holdings
        kind="ETF"
        rows={view.positions.filter((p) => !status || p.status === status)}
        through={view.as_of}
      />
      <Recent kind="Stock" view={view} broker={broker} instrument={instrument} />
      <Recent kind="ETF" view={view} broker={broker} instrument={instrument} />
    </>
  );
}
export function Dashboard() {
  const { data, revision, expired } = useDesk();
  const [period, setPeriod] = useState(() => initialPeriod(data.today)),
    [broker, setBroker] = useState(''),
    [instrument, setInstrument] = useState(''),
    [status, setStatus] = useState('');
  const invalid = periodProblem(period, data.today);
  const current =
    period.mode === 'range' && !period.start && period.end === data.today && !broker && !instrument;
  const r = useRead<S['BrokerDashboard']>(
      current || invalid
        ? null
        : query('dashboards/investments', {
            ...periodArgs(period, 'as_of'),
            broker_id: broker,
            instrument_id: instrument,
          }),
      revision,
      expired,
    ),
    view = current ? data : r?.data;
  return (
    <>
      <section className="panel">
        <h2>Investment filters</h2>
        <div className="report-filters">
          <PeriodControls
            value={period}
            onChange={setPeriod}
            today={data.today}
            from="Investment activity from"
            through="Investment balances as of"
          />
          <SelectFilter
            label="Dashboard Demat"
            value={broker}
            onChange={setBroker}
            choices={data.brokers.map((b) => ({ value: String(b.id), label: b.nickname }))}
          />
          <SelectFilter
            label="Dashboard instrument"
            value={instrument}
            onChange={setInstrument}
            choices={data.instruments.map((i) => ({ value: String(i.id), label: instrumentName(i) }))}
          />
        </div>
      </section>
      {invalid || r?.error ? (
        <Notice error>{invalid || r?.error}</Notice>
      ) : view ? (
        <Summary
          view={view}
          broker={broker}
          instrument={instrument}
          status={status}
          setStatus={setStatus}
        />
      ) : (
        <Notice>Loading dated positions…</Notice>
      )}
    </>
  );
}
