import { useEffect, useState } from 'react';
import { useBookRefresh } from '../bookRefresh';
import type { Session } from '../api';
import { Notice } from '../components';
import { useLedgerActions } from '../ledgerActions';
import { useRead } from '../personal/state';
import { DeskContext, type S, type Command } from './desk';
import { BrokerSetup, Configuration } from './configuration';
import { Dashboard } from './dashboard';
import { TradeForm } from './trades';
import { CashForm } from './cash';
import { BrokerDetail, History } from './history';
import '../personal/personal.css';
import './investments.css';

const tabs = ['Dashboard', 'Buy & sell', 'Funds & settlements', 'History', 'Configuration'] as const;
type Tab = (typeof tabs)[number];
export function InvestmentWorkspace({ session, expired }: { session: Session; expired: () => void }) {
  const initialEvent = Number(new URLSearchParams(location.search).get('event')) || null;
  const [tab, setTab] = useState<Tab>(initialEvent ? 'History' : 'Dashboard');
  const [filter, setFilter] = useState({
    broker: '',
    instrument: '',
    through: '',
    event: initialEvent as number | null,
  });
  const { revision, refresh, syncError } = useBookRefresh(expired);
  const dashboard = useRead<S['BrokerDashboard']>('dashboards/investments', revision, expired),
    book = useRead<S['AccountBook']>('accounts', revision, expired);
  const live = dashboard?.data?.currency;
  const [currency, setCurrency] = useState<typeof live>();
  useEffect(() => {
    if (live && !currency) setCurrency(live);
  }, [live, currency]);
  function openHistory(broker?: number, instrument?: number, event?: number, through = '') {
    setFilter({
      broker: broker ? String(broker) : '',
      instrument: instrument ? String(instrument) : '',
      through,
      event: event ?? null,
    });
    setTab('History');
  }
  const [recovered, setRecovered] = useState<number | null>(null);
  const io = useLedgerActions('tracker.broker.pending-key', session, expired, refresh, setRecovered);
  if (dashboard?.error || book?.error)
    return (
      <>
        <Notice error>{dashboard?.error || book?.error}</Notice>
        <button onClick={refresh}>Retry ledger</button>
      </>
    );
  if (!dashboard?.data || !book?.data || !currency) return <Notice>Loading investment ledger…</Notice>;
  const data = dashboard.data,
    banks = book.data.accounts.filter((a) => a.kind === 'bank');
  if (!data.banks_ready)
    return (
      <section className="panel">
        <h2>Start with your linked banks</h2>
        <p>Complete the bank and shared wallet openings before configuring a broker.</p>
        <a href="/app/accounts">Open Bank Accounts &amp; Cash</a>
      </section>
    );
  const guard = currency !== live ? 'Review the changed book currency before posting.' : undefined;
  function post(v: Command) {
    return io.send('investments/commands', v, (id) => `Broker event #${id} recorded.`, guard);
  }
  function setup(v: S['BrokerSetup']) {
    return io.send('demat/setup', v, () => 'Both broker accounts are ready.', guard);
  }
  return (
    <DeskContext.Provider
      value={{
        data,
        banks,
        session,
        currency,
        busy: io.busy || !!guard,
        revision,
        expired,
        problem: io.problem,
        post,
        setup,
        update: io.update,
        openHistory,
      }}
    >
      <div className="finance investment-desk" onSubmitCapture={io.capture}>
        {syncError && (
          <Notice error>Live updates are unavailable. Refresh to check the latest book.</Notice>
        )}
        <div className="section-head">
          <p className="eyebrow">INVESTMENT LEDGER · {data.currency}</p>
          <button onClick={refresh} disabled={io.busy}>
            Refresh investments
          </button>
        </div>
        {io.notice && <Notice>{io.notice}</Notice>}
        {io.problem && <Notice error>{io.problem.message}</Notice>}
        {guard && (
          <div className="recovery-note" role="alert">
            Current drafts are in {currency}; the book now uses {live}.{' '}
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
                Earlier event #{io.found.id} is recorded.{' '}
                <button onClick={io.acknowledge}>Acknowledge broker receipt and clear drafts</button>
              </>
            ) : (
              <>
                The previous submission key is retained.{' '}
                <button onClick={io.recover}>Check broker receipt</button>
                {io.missing && <button onClick={io.resume}>Resume original submission</button>}
              </>
            )}
          </div>
        )}
        {io.found && recovered !== null && (
          <BrokerDetail id={recovered} select={setRecovered} readOnly />
        )}
        {!data.brokers.length ? (
          <BrokerSetup key={io.version} />
        ) : (
          <>
            <div className="broker-tabs" aria-label="Investment sections">
              {tabs.map((t) => (
                <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>
                  {t}
                </button>
              ))}
            </div>
            <div key={`${tab}-${io.version}`}>
              {tab === 'Dashboard' ? (
                <Dashboard />
              ) : tab === 'Buy & sell' ? (
                <TradeForm />
              ) : tab === 'Funds & settlements' ? (
                <CashForm />
              ) : tab === 'Configuration' ? (
                <Configuration />
              ) : (
                <History filter={filter} setFilter={setFilter} />
              )}
            </div>
          </>
        )}
      </div>
    </DeskContext.Provider>
  );
}
