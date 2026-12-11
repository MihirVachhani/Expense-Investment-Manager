import {
  useEffect,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
} from 'react';
import { Field, Notice } from '../components';
import { useBookRefresh } from '../bookRefresh';
import type { Session } from '../api';
import { useLedgerActions } from '../ledgerActions';
import { useRead, type S } from '../personal/state';
import '../personal/personal.css';
import './products.css';

export type { S };
export type Currency = Session['preferences']['currency'];
export function Text({
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <Field label={label} hint={hint}>
      {(p) => <input {...props} {...p} />}
    </Field>
  );
}
export function Pick({
  label,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string }) {
  return (
    <Field label={label}>
      {(p) => (
        <select {...props} {...p}>
          {children}
        </select>
      )}
    </Field>
  );
}
export const txt = (d: FormData, k: string) => String(d.get(k) ?? '').trim();
export type ProductProps<T> = {
  data: T;
  banks: S['AccountView'][];
  currency: Currency;
  busy: boolean;
  revision: number;
  refresh: () => void;
  expired: () => void;
  send: (path: string, value: unknown) => Promise<boolean>;
  update: (path: string, value: unknown) => Promise<boolean>;
};
export function ProductPage<T extends { currency: Currency; today: string }>({
  path,
  scope,
  session,
  expired,
  children,
}: {
  path: string;
  scope: string;
  session: Session;
  expired: () => void;
  children: (p: ProductProps<T>) => ReactNode;
}) {
  const { revision: rev, refresh, syncError } = useBookRefresh(expired);
  const q = useRead<T>(path, rev, expired),
    a = useRead<S['AccountBook']>('accounts', rev, expired);
  const live = q?.data?.currency;
  const [currency, setCurrency] = useState<Currency>();
  useEffect(() => {
    if (live && !currency) setCurrency(live);
  }, [live, currency]);
  const io = useLedgerActions(`tracker.${scope}.pending-key`, session, expired, refresh, () => {});
  if (q?.error || a?.error)
    return (
      <>
        <Notice error>{q?.error || a?.error}</Notice>
        <button onClick={refresh}>Retry</button>
      </>
    );
  if (!q?.data || !a?.data || !currency) return <Notice>Loading ledger…</Notice>;
  const banks = a.data.accounts.filter((b) => b.kind === 'bank');
  if (!banks.length)
    return (
      <section className="panel">
        <h2>Set up your linked banks</h2>
        <a href="/app/accounts">Open Bank Accounts &amp; Cash</a>
      </section>
    );
  const stale = currency !== live;
  return (
    <div className="finance product-ledger" onSubmitCapture={io.capture}>
      {syncError && (
        <Notice error>Live updates are unavailable. Refresh to check the latest book.</Notice>
      )}
      <button onClick={refresh} disabled={io.busy}>
        Refresh ledger
      </button>
      {io.notice && <Notice>{io.notice}</Notice>}
      {io.problem && (
        <Notice error>
          {io.problem.message} {Object.keys(io.problem.fields).join(', ')}
        </Notice>
      )}
      {stale && (
        <div role="alert">
          Book currency changed from {currency} to {live}.{' '}
          <button
            onClick={() => {
              setCurrency(live);
              io.resetDrafts();
            }}
          >
            Clear drafts and use {live}
          </button>
        </div>
      )}
      {io.pending && !io.busy && (
        <div className="recovery-note">
          {io.found ? (
            <>
              Previously posted event #{io.found.id}.{' '}
              <button onClick={io.acknowledge}>Acknowledge receipt and clear drafts</button>
            </>
          ) : (
            <>
              <button onClick={io.recover}>Check submission receipt</button>
              {io.missing && <button onClick={io.resume}>Resume original submission</button>}
            </>
          )}
        </div>
      )}
      <div key={io.version}>
        {children({
          data: q.data,
          banks,
          currency,
          busy: io.busy || stale,
          revision: rev,
          refresh,
          expired,
          send: (url, v) =>
            io.send(
              url,
              v,
              (id) => `Ledger event #${id} recorded.`,
              stale ? 'Review the changed currency.' : undefined,
            ),
          update: (url, v) => io.update(url, 'POST', v),
        })}
      </div>
    </div>
  );
}
