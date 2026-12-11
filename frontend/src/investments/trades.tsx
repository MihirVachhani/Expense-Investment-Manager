import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError, message, request } from '../api';
import { Notice } from '../components';
import { Input, Select, chargeNames, instrumentName, readText, useDesk, type S } from './desk';

export function TradeForm() {
  const { data, currency, busy, revision, session, expired, post } = useDesk();
  const [side, setSide] = useState<'buy' | 'sell'>('buy'),
    [broker, setBroker] = useState(1),
    [instrument, setInstrument] = useState(data.instruments[0]?.id ?? 0);
  const [preview, setPreview] = useState<S['FillPreview'] | null>(null),
    [error, setError] = useState(''),
    [calculating, setCalculating] = useState(false);
  const serial = useRef(0);
  const [assigned, setAssigned] = useState<Record<number, string>>({});
  function invalidate() {
    serial.current++;
    setPreview(null);
    setError('');
    setCalculating(false);
  }
  useEffect(() => {
    invalidate();
    return () => {
      serial.current++;
    };
  }, [revision]);
  const ins = data.instruments.find((i) => i.id === instrument),
    position = data.positions.find((p) => p.broker_id === broker && p.instrument.id === instrument);
  const unavailable = Object.entries(assigned).filter(
    ([id, q]) =>
      q.trim() &&
      !position?.acquisitions.some((a) => a.event_id === Number(id) && a.status !== 'Closed'),
  );
  if (!data.instruments.length)
    return (
      <section className="panel">
        <h2>Buy and sell</h2>
        <p>Add a stock or ETF in Configuration before entering a fill.</p>
      </section>
    );
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      d = new FormData(form);
    const intent = ((e.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value;
    if ((intent !== 'post' && intent !== 'preview') || (side === 'sell' && unavailable.length)) return;
    const base = {
      broker_id: broker,
      instrument_id: instrument,
      currency,
      date: readText(d, 'date'),
      quantity: readText(d, 'quantity'),
      price: readText(d, 'price'),
      charges: Object.fromEntries(
        Object.keys(chargeNames).map((k) => [k, readText(d, k) || '0']),
      ) as S['Charges'],
      description: readText(d, 'description'),
      reference: readText(d, 'reference') || null,
    };
    const fill: S['Buy'] | S['Sell'] =
      side === 'buy'
        ? { ...base, kind: 'buy' }
        : {
            ...base,
            kind: 'sell',
            timing: readText(d, 'timing') as S['Sell']['timing'],
            sources: Object.entries(assigned).flatMap(([id, q]) =>
              q.trim() ? [{ acquisition_id: Number(id), quantity: q.trim() }] : [],
            ),
          };
    if (intent === 'preview') {
      const id = ++serial.current;
      setCalculating(true);
      setError('');
      setPreview(null);
      try {
        const result = await request<S['FillPreview']>(
          'investments/preview',
          'POST',
          fill,
          session.csrf_token,
        );
        if (id === serial.current) setPreview(result);
      } catch (err) {
        if (id === serial.current) {
          if (err instanceof ApiError && err.status === 401) expired();
          else setError(message(err));
        }
      } finally {
        if (id === serial.current) setCalculating(false);
      }
      return;
    }
    if (await post(fill)) {
      form.reset();
      setAssigned({});
      invalidate();
    }
  }
  return (
    <section className="panel">
      <p className="eyebrow">MANUAL EXECUTION</p>
      <h2>Buy and sell</h2>
      <p>
        Enter the actual execution price and statement charges. Cost is pooled separately in each broker
        and instrument.
      </p>
      <form onSubmit={submit} onChange={invalidate}>
        <fieldset disabled={busy} className="plain-fields">
          <div className="fields-grid">
            <Select
              label="Trade side"
              value={side}
              onChange={(e) => {
                setSide(e.target.value as typeof side);
                setAssigned({});
              }}
            >
              <option value="buy">Buy</option>
              <option value="sell">Sell</option>
            </Select>
            <Select
              label="Trade broker"
              value={broker}
              onChange={(e) => {
                setBroker(Number(e.target.value));
                setAssigned({});
              }}
            >
              {data.brokers.map((b) => (
                <option value={b.id} key={b.id}>
                  {b.nickname}
                </option>
              ))}
            </Select>
            <Select
              label="Trade instrument"
              value={instrument}
              onChange={(e) => {
                setInstrument(Number(e.target.value));
                setAssigned({});
              }}
            >
              {data.instruments.map((i) => (
                <option value={i.id} key={i.id}>
                  {instrumentName(i)}
                </option>
              ))}
            </Select>
            <Input
              label="Execution date"
              type="date"
              name="date"
              defaultValue={data.today}
              max={data.today}
              required
            />
            <Input
              label="Quantity"
              name="quantity"
              inputMode="decimal"
              maxLength={21}
              required
              hint={`${ins?.quantity_scale ?? 0} decimal places. Remaining here: ${position?.remaining_quantity ?? '0'}`}
            />
            <Input
              label="Execution price per unit"
              name="price"
              inputMode="decimal"
              maxLength={21}
              required
              hint={`${currency}; up to ${ins?.price_scale ?? 0} decimal places.`}
            />
            {side === 'sell' && (
              <Select label="Sale proceeds" name="timing" defaultValue="" required>
                <option value="">Choose actual availability</option>
                <option value="available">Available at execution</option>
                <option value="pending">Pending broker release</option>
              </Select>
            )}
            <Input label="Broker fill reference" name="reference" maxLength={80} />
            <Input label="Trade note" name="description" maxLength={500} />
          </div>
          <fieldset className="bank-opening">
            <legend>Execution charges · {currency}</legend>
            <div className="fields-grid">
              {Object.entries(chargeNames).map(([k, label]) => (
                <Input
                  key={k}
                  label={label}
                  name={k}
                  inputMode="decimal"
                  maxLength={21}
                  defaultValue="0"
                />
              ))}
            </div>
          </fieldset>
          {side === 'sell' && position && (
            <details className="allocation">
              <summary>Assign sale to original acquisitions</summary>
              <p>
                Leave blank for oldest available quantities. To select purchases yourself, enter
                quantities adding up to the sale. Pricing still uses the pooled basis.
              </p>
              {position.acquisitions
                .filter((a) => a.status !== 'Closed')
                .map((a) => (
                  <Input
                    label={`Units from #${a.event_id}`}
                    key={a.event_id}
                    name={`source-${a.event_id}`}
                    value={assigned[a.event_id] ?? ''}
                    onChange={(e) => setAssigned((old) => ({ ...old, [a.event_id]: e.target.value }))}
                    hint={`${a.date} · ${a.remaining} remaining`}
                    inputMode="decimal"
                    maxLength={21}
                  />
                ))}
            </details>
          )}
          {unavailable.length > 0 && (
            <div className="recovery-note" role="alert">
              Selected acquisition quantities are no longer available:{' '}
              {unavailable.map(([id, q]) => `#${id}: ${q}`).join(', ')}.{' '}
              <button
                type="button"
                onClick={() => {
                  setAssigned({});
                  invalidate();
                }}
              >
                Clear source selection and review sale
              </button>
            </div>
          )}
          <div className="action-row">
            <button type="submit" value="preview" disabled={calculating || !!unavailable.length}>
              Preview fill
            </button>
            <button className="primary" type="submit" value="post" disabled={!!unavailable.length}>
              {side === 'buy' ? 'Record purchase' : 'Record sale'}
            </button>
          </div>
        </fieldset>
      </form>
      {error && <Notice error>{error}</Notice>}
      {preview && (
        <section className="posting-preview" aria-label="Fill preview">
          <h3>Fill preview · {currency}</h3>
          <p>
            Gross {preview.gross} · Charges {preview.charges}
          </p>
          {preview.purchase_cost !== null ? (
            <strong>Total purchase cost: {preview.purchase_cost}</strong>
          ) : (
            <p>
              Net proceeds: {preview.net_proceeds} · Released basis: {preview.released_basis} · Realized
              P&amp;L: {preview.realized} · Return:{' '}
              {preview.return_percent === null ? '—' : `${preview.return_percent}%`}
            </p>
          )}
          <small>Funds and quantities are checked again when posting.</small>
        </section>
      )}
    </section>
  );
}
