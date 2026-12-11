import { useEffect, useState } from 'react';
import { useBookRefresh } from '../bookRefresh';
import type { Session } from '../api';
import { useLedgerActions } from '../ledgerActions';
import { Notice } from '../components';
import { Accounts, Onboarding } from './accounts';
import { Dashboard } from './dashboard';
import { EntryForm, Categories } from './entry';
import { DailySpend, type StatementFilter } from './history';
import { FinanceContext, useRead, type S, type Submission, type FinanceState } from './state';
import './personal.css';

const PENDING_KEY = 'tracker.personal.pending-key'; // opaque retry key only; never amounts/drafts/session tokens

export function FinanceWorkspace({
  area,
  session,
  expired,
}: {
  area: 'personal' | 'accounts';
  session: Session;
  expired: () => void;
}) {
  const { revision, refresh, syncError } = useBookRefresh(expired);
  const bookRead = useRead<S['AccountBook']>('accounts', revision, expired);
  const liveCurrency = bookRead?.data?.currency;
  const [draftCurrency, setDraftCurrency] = useState<S['AccountBook']['currency']>();
  useEffect(() => {
    if (liveCurrency && !draftCurrency) setDraftCurrency(liveCurrency);
  }, [liveCurrency, draftCurrency]);
  const catsRead = useRead<S['CategoryView'][]>('categories', revision, expired);
  const [filter, setFilter] = useState<StatementFilter>({ account: '', start: '', end: '' });
  function openStatement(id: number, start = '', end = '') {
    setFilter({ account: String(id), start, end });
  }
  const [selected, setSelected] = useState<number | null>(
    () => Number(new URLSearchParams(location.search).get('event')) || null,
  );
  const {
    notice,
    problem,
    busy,
    pending,
    found,
    version: draftVersion,
    send,
    update,
    recover,
    acknowledge,
    capture,
    missing,
    resume,
    resetDrafts,
  } = useLedgerActions(PENDING_KEY, session, expired, refresh, setSelected);
  const submit = (s: Submission) =>
    send(
      'setup' in s ? 'accounts/setup' : 'transactions',
      'setup' in s ? s.setup : s.command,
      (id) =>
        'setup' in s
          ? 'Opening balances saved. Your personal book is ready.'
          : `Transaction #${id} recorded.`,
      draftCurrency !== liveCurrency ? 'Review the changed book currency before posting.' : undefined,
    );
  const book = bookRead?.data,
    categories = catsRead?.data,
    loadError = bookRead?.error || catsRead?.error;
  if (loadError)
    return (
      <>
        <Notice error>{loadError}</Notice>
        <button onClick={refresh}>Retry loading book</button>
      </>
    );
  if (!book || !categories || !draftCurrency) return <Notice>Opening your personal book…</Notice>;
  const staleCurrency = draftCurrency !== book.currency;
  const state: FinanceState = {
    book,
    draftCurrency,
    categories,
    session,
    revision,
    busy: busy || staleCurrency,
    problem,
    expired,
    submit,
    update,
  };
  return (
    <FinanceContext.Provider value={state}>
      <div className="finance" onSubmitCapture={capture}>
        {syncError && (
          <Notice error>Live updates are unavailable. Refresh to check the latest book.</Notice>
        )}
        <div className="action-row">
          <button type="button" onClick={refresh} disabled={busy}>
            Refresh book
          </button>
        </div>
        {notice && <Notice>{notice}</Notice>}
        {problem && <Notice error>{problem.message}</Notice>}
        {staleCurrency && (
          <div className="recovery-note" role="alert">
            The book currency changed from {draftCurrency} to {book.currency}. Unsent amounts are still
            in {draftCurrency}.{' '}
            <button
              onClick={() => {
                setDraftCurrency(book.currency);
                resetDrafts();
              }}
            >
              Clear posting drafts and use {book.currency}
            </button>
          </div>
        )}
        {pending && !busy && (
          <div className="recovery-note">
            {found ? (
              <>
                Receipt #{found.id} is already posted. Acknowledging it clears any unsent posting draft.{' '}
                <button onClick={acknowledge}>Acknowledge receipt and clear drafts</button>
              </>
            ) : (
              <>
                An earlier submission key is being retained for safe retries.{' '}
                <button onClick={recover}>Check submission receipt</button>
                {missing && <button onClick={resume}>Resume original submission</button>}
              </>
            )}
          </div>
        )}
        {book.accounts.length === 0 ? (
          <Onboarding key={`setup-${draftVersion}`} />
        ) : (
          <>
            {area === 'accounts' ? (
              <Accounts onStatement={openStatement} />
            ) : (
              <Dashboard onStatement={openStatement} />
            )}
            <EntryForm
              key={`entry-${draftVersion}`}
              initial={area === 'accounts' ? 'transfer' : 'expense'}
            />
            <DailySpend
              key={`history-${draftVersion}`}
              filter={filter}
              setFilter={setFilter}
              selected={selected}
              select={setSelected}
            />
            {area === 'personal' && <Categories />}
          </>
        )}
      </div>
    </FinanceContext.Provider>
  );
}
