import { useState, type FormEvent } from 'react';
import { Input, Select, instrumentName, readText, useDesk, type S } from './desk';

export function BrokerSetup() {
  const { data, banks, currency, setup, busy } = useDesk();
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    await setup({
      currency,
      date: readText(f, 'date'),
      brokers: [1, 2].map((i) => ({
        nickname: readText(f, `nick${i}`),
        broker_name: readText(f, `name${i}`),
        bank_id: Number(f.get(`bank${i}`)),
        opening_balance: readText(f, `opening${i}`),
      })),
    });
  }
  return (
    <section className="panel">
      <p className="eyebrow">BROKER ONBOARDING</p>
      <h2>Set up two Demat accounts</h2>
      <p>
        Enter spendable opening cash in {currency}, excluding any bank advances you intend to match
        separately. Enter zero explicitly for an empty account.
      </p>
      <form onSubmit={save}>
        <fieldset disabled={busy} className="plain-fields">
          <Input
            label="Broker opening date"
            type="date"
            name="date"
            defaultValue={data.today}
            max={data.today}
            required
          />
          {[1, 2].map((i) => (
            <fieldset className="bank-opening" key={i}>
              <legend>Demat account {i}</legend>
              <div className="fields-grid">
                <Input label="Account nickname" name={`nick${i}`} required maxLength={80} />
                <Input label="Broker name" name={`name${i}`} maxLength={80} required />
                <Select label="Linked bank" name={`bank${i}`} required defaultValue="">
                  <option value="">Choose bank</option>
                  {banks
                    .filter((b) => b.active)
                    .map((b) => (
                      <option value={b.id} key={b.id}>
                        {b.nickname}
                      </option>
                    ))}
                </Select>
                <Input
                  label="Opening available funds"
                  name={`opening${i}`}
                  inputMode="decimal"
                  required
                  maxLength={21}
                />
              </div>
            </fieldset>
          ))}
          <button className="primary">Save broker openings</button>
        </fieldset>
      </form>
    </section>
  );
}

function Edit({ b }: { b: S['BrokerView'] }) {
  const { banks, busy, update } = useDesk();
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    await update(`demat/${b.id}`, 'PATCH', {
      nickname: readText(f, 'nickname'),
      broker_name: readText(f, 'broker_name'),
      bank_id: Number(f.get('bank_id')),
    });
  }
  return (
    <details className="edit-bank">
      <summary>Edit {b.nickname}</summary>
      <form onSubmit={save}>
        <div className="fields-grid">
          <Input
            label="Account nickname"
            name="nickname"
            defaultValue={b.nickname}
            required
            maxLength={80}
          />
          <Input
            label="Broker name"
            name="broker_name"
            defaultValue={b.broker_name}
            required
            maxLength={80}
          />
          <Select label="Linked bank" name="bank_id" defaultValue={b.bank_id}>
            {banks
              .filter((x) => x.active || x.id === b.bank_id)
              .map((x) => (
                <option value={x.id} key={x.id}>
                  {x.nickname}
                </option>
              ))}
          </Select>
        </div>
        <button disabled={busy}>Save broker details</button>
      </form>
    </details>
  );
}

export function Configuration() {
  const { data, update, post, currency, busy } = useDesk();
  const [kind, setKind] = useState<'Stock' | 'ETF'>('Stock');
  async function instrument(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      f = new FormData(form);
    const value: S['InstrumentInput'] = {
      kind,
      name: readText(f, 'name'),
      symbol: readText(f, 'symbol'),
      exchange: readText(f, 'exchange'),
      quantity_scale: Number(f.get('quantity_scale')),
      price_scale: Number(f.get('price_scale')),
    };
    if (await update('instruments', 'POST', value)) form.reset();
  }
  async function holding(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget,
      f = new FormData(form);
    if (
      await post({
        kind: 'opening_holding',
        currency,
        broker_id: Number(f.get('broker_id')),
        instrument_id: Number(f.get('instrument_id')),
        date: readText(f, 'date'),
        quantity: readText(f, 'quantity'),
        carrying_cost: readText(f, 'cost'),
        description: readText(f, 'description'),
      })
    )
      form.reset();
  }
  return (
    <>
      <section className="panel">
        <h2>Broker configuration</h2>
        {data.brokers.map((b) => (
          <Edit key={`${b.id}-${b.nickname}-${b.broker_name}-${b.bank_id}`} b={b} />
        ))}
      </section>
      <section className="panel">
        <h2>Add an instrument</h2>
        <p>
          Use the execution precision on your statement. The identity and scales are retained with the
          book.
        </p>
        <form onSubmit={instrument}>
          <fieldset className="plain-fields" disabled={busy}>
            <div className="fields-grid">
              <Input label="Instrument name" name="name" maxLength={80} required />
              <Input label="Symbol" name="symbol" maxLength={32} required />
              <Select
                label="Instrument type"
                value={kind}
                onChange={(e) => setKind(e.target.value as typeof kind)}
              >
                <option>Stock</option>
                <option>ETF</option>
              </Select>
              <Input label="Exchange (optional)" name="exchange" maxLength={32} />
              <Input
                label="Quantity decimal places"
                name="quantity_scale"
                type="number"
                min={0}
                max={9}
                defaultValue={0}
                required
              />
              <Input
                label="Price decimal places"
                name="price_scale"
                type="number"
                min={0}
                max={9}
                defaultValue={4}
                required
              />
            </div>
            <button>Add instrument</button>
          </fieldset>
        </form>
        {data.instruments.length > 0 && (
          <ul>
            {data.instruments.map((i) => (
              <li key={i.id}>
                {instrumentName(i)} · {i.kind} · units {i.quantity_scale} dp / price {i.price_scale} dp
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="panel">
        <h2>Record an existing holding</h2>
        <p>
          Before this position's first trade, enter its actual units and known total historical cost.
          This does not debit a bank or the broker's available funds.
        </p>
        {data.instruments.length ? (
          <form onSubmit={holding}>
            <fieldset className="plain-fields" disabled={busy}>
              <div className="fields-grid">
                <Select label="Holding broker" name="broker_id">
                  {data.brokers.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.nickname}
                    </option>
                  ))}
                </Select>
                <Select label="Holding instrument" name="instrument_id">
                  {data.instruments.map((i) => (
                    <option key={i.id} value={i.id}>
                      {instrumentName(i)}
                    </option>
                  ))}
                </Select>
                <Input
                  label="Holding date"
                  name="date"
                  type="date"
                  defaultValue={data.today}
                  max={data.today}
                  required
                />
                <Input
                  label="Opening quantity"
                  name="quantity"
                  inputMode="decimal"
                  maxLength={21}
                  required
                />
                <Input
                  label="Total historical cost"
                  name="cost"
                  inputMode="decimal"
                  maxLength={21}
                  required
                />
                <Input label="Holding note" name="description" maxLength={500} />
              </div>
              <button>Record opening holding</button>
            </fieldset>
          </form>
        ) : (
          <p>Add an instrument above first.</p>
        )}
      </section>
    </>
  );
}
