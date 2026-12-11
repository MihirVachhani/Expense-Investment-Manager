import { useState, type FormEvent } from 'react';
import { Pick, Text, txt, type S } from './shared';
import type { IProps } from './IPOForms';

export function Receipts(p: IProps) {
  const [person, setPerson] = useState(''),
    [mode, setMode] = useState('receipt'),
    [base, setBase] = useState<S['ApplicationView'][]>([]),
    [version, setVersion] = useState(0);
  function review(name: string, m: string) {
    setPerson(name);
    setMode(m);
    setBase(
      p.data.applications.filter(
        (a) => a.applicant === name && a.friend_id && a.settlement_status !== 'Voided',
      ),
    );
    setVersion((n) => n + 1);
  }
  const stale = base.some(
    (a) => p.data.applications.find((b) => b.id === a.id)?.revision !== a.revision,
  );
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = e.currentTarget,
      d = new FormData(f);
    const common = {
      currency: p.currency,
      date: txt(d, 'date'),
      reference: txt(d, 'ref'),
      description: txt(d, 'note'),
    };
    let ok;
    if (mode === 'receipt') {
      const v: S['FriendReceipt'] = {
        ...common,
        bank_id: Number(d.get('bank')),
        amount: txt(d, 'total'),
        splits: base
          .filter((a) => txt(d, `p${a.id}`) || txt(d, `g${a.id}`))
          .map((a) => ({
            app_id: a.id,
            principal: txt(d, `p${a.id}`) || '0',
            profit: txt(d, `g${a.id}`) || '0',
            entitlement: txt(d, `e${a.id}`) || null,
            final: d.get(`f${a.id}`) === 'on',
            expected_revision: a.revision,
          })),
      };
      ok = await p.send('ipo-receipts', v);
    } else {
      const v: S['ExternalFill'] = {
        ...common,
        unit_price: txt(d, 'px'),
        quantity: txt(d, 'qty'),
        fees: txt(d, 'fees'),
        allocations: base
          .filter((a) => txt(d, `q${a.id}`))
          .map((a) => ({ app_id: a.id, quantity: txt(d, `q${a.id}`), expected_revision: a.revision })),
      };
      ok = await p.send('ipo-external-sales', v);
    }
    if (ok) f.reset();
  }
  return (
    <section className="panel">
      <h2>Friend receipts and external fills</h2>
      <p>
        Record one actual movement and allocate it to the original applications. External share sales do
        not create owner bank cash or owner broker holdings.
      </p>
      <div className="fields-grid">
        <Pick label="Settlement person" value={person} onChange={(e) => review(e.target.value, mode)}>
          <option value="">Select friend</option>
          {p.data.friends.map((n) => (
            <option key={n}>{n}</option>
          ))}
        </Pick>
        <Pick label="Settlement operation" value={mode} onChange={(e) => review(person, e.target.value)}>
          <option value="receipt">Actual owner bank receipt</option>
          <option value="fill">External execution across applications</option>
        </Pick>
      </div>
      {stale && (
        <p role="alert">
          Application activity changed.{' '}
          <button onClick={() => review(person, mode)}>
            Review balances and clear settlement draft
          </button>
        </p>
      )}
      {base.length > 0 && (
        <form key={version} onSubmit={save}>
          <fieldset disabled={p.busy || stale} className="plain-fields">
            <div className="fields-grid">
              <Text
                label="Settlement date"
                name="date"
                type="date"
                max={p.data.today}
                defaultValue={p.data.today}
                required
              />
              <Text label="Settlement statement reference" name="ref" required />
              {mode === 'receipt' ? (
                <>
                  <Pick label="Receiving owner bank" name="bank" required defaultValue="">
                    <option value="">Choose bank</option>
                    {p.banks
                      .filter((b) => b.active)
                      .map((b) => (
                        <option value={b.id} key={b.id}>
                          {b.nickname}
                        </option>
                      ))}
                  </Pick>
                  <Text label="Actual total cash received" name="total" required inputMode="decimal" />
                </>
              ) : (
                <>
                  <Text label="Total external fill quantity" name="qty" required />
                  <Text label="External execution price" name="px" required inputMode="decimal" />
                  <Text
                    label="Total selling charges"
                    name="fees"
                    defaultValue="0"
                    required
                    inputMode="decimal"
                  />
                </>
              )}
              <Text label="Settlement note" name="note" />
            </div>
            {base.map((a) => (
              <fieldset className="bank-opening" key={a.id}>
                <legend>
                  #{a.id} · {a.ipo_name} · {a.reference}
                </legend>
                {mode === 'receipt' ? (
                  <>
                    <p>
                      Principal outstanding {a.outstanding_principal} · Agreed profit due{' '}
                      {a.outstanding_profit}
                    </p>
                    <div className="fields-grid">
                      <Text
                        label={`Principal returned #${a.id}`}
                        name={`p${a.id}`}
                        inputMode="decimal"
                      />
                      <Text label={`Profit received #${a.id}`} name={`g${a.id}`} inputMode="decimal" />
                      <Text
                        label={`Cumulative profit agreement #${a.id}`}
                        name={`e${a.id}`}
                        inputMode="decimal"
                      />
                      <label>
                        <input name={`f${a.id}`} type="checkbox" /> Final agreement #{a.id}
                      </label>
                    </div>
                  </>
                ) : (
                  <Text
                    label={`Fill units from #${a.id}`}
                    name={`q${a.id}`}
                    hint={`${a.apply_account}: ${a.remaining_quantity} units remaining`}
                  />
                )}
              </fieldset>
            ))}
            <button className="primary">
              {mode === 'receipt' ? 'Post split receipt' : 'Record external fill'}
            </button>
          </fieldset>
        </form>
      )}
    </section>
  );
}
