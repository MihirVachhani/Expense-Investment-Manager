import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type MouseEvent,
} from 'react';
import { api, ApiError, message, type Session } from './api';
import { Brand, bookDate, Notice } from './components';
import { pages, currentPage, type Page } from './pages';
import { SettingsPanel } from './SettingsPanel';

const FinanceWorkspace = lazy(() =>
  import('./personal/FinanceWorkspace').then((m) => ({ default: m.FinanceWorkspace })),
);
const InvestmentWorkspace = lazy(() =>
  import('./investments/InvestmentWorkspace').then((m) => ({ default: m.InvestmentWorkspace })),
);
const FixedDeposits = lazy(() =>
  import('./products/FixedDeposits').then((m) => ({ default: m.FixedDeposits })),
);
const IPOManager = lazy(() => import('./products/IPOManager').then((m) => ({ default: m.IPOManager })));
const Overview = lazy(() => import('./reports/Overview').then((m) => ({ default: m.Overview })));
const Reports = lazy(() => import('./reports/Reports').then((m) => ({ default: m.Reports })));

export function Workspace({
  session,
  setSession,
  leave,
}: {
  session: Session;
  setSession: (s: Session) => void;
  leave: (resume?: boolean) => void;
}) {
  const [page, setPage] = useState<Page>(currentPage);
  const [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const menu = useRef<HTMLDialogElement>(null),
    heading = useRef<HTMLHeadingElement>(null);
  const channel = useRef<BroadcastChannel | null>(null);
  const mounted = useRef(false),
    signingOut = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const expired = useCallback(() => leave(true), [leave]);
  const validate = useCallback(async () => {
    try {
      const current = await api.session();
      if (!mounted.current || signingOut.current) return false;
      setSession(current);
      setError('');
      return true;
    } catch (e) {
      if (!mounted.current || signingOut.current) return false;
      if (e instanceof ApiError && e.status === 401) leave(true);
      else setError(message(e));
      return false;
    }
  }, [leave, setSession]);
  useEffect(() => {
    const back = async () => {
      if (await validate()) setPage(currentPage());
      menu.current?.close();
    };
    window.addEventListener('focus', validate);
    window.addEventListener('popstate', back);
    const bus = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('tracker-owner');
    channel.current = bus;
    if (bus)
      bus.onmessage = (e) => {
        if (e.data === 'signed-out') void validate();
      };
    return () => {
      bus?.close();
      channel.current = null;
      window.removeEventListener('focus', validate);
      window.removeEventListener('popstate', back);
    };
  }, [validate]);
  useEffect(() => {
    document.title = `${page.title} · Tracker`;
  }, [page]);
  useEffect(() => {
    document.documentElement.dataset.theme = session.preferences.theme;
  }, [session.preferences.theme]);
  async function navigate(e: MouseEvent<HTMLAnchorElement>, next: Page) {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (!(await validate())) return;
    menu.current?.close();
    if (page.id !== next.id) history.pushState(null, '', `/app/${next.id}`);
    setPage(next);
    window.scrollTo(0, 0);
    requestAnimationFrame(() => heading.current?.focus());
  }
  async function logout() {
    signingOut.current = true;
    setBusy(true);
    setError('');
    try {
      await api.logout(session.csrf_token);
      channel.current?.postMessage('signed-out');
      leave();
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) leave();
      else setError(message(e));
    } finally {
      signingOut.current = false;
      setBusy(false);
    }
  }
  const nav = (
    <nav aria-label="Workspace">
      {pages.map((p, i) => (
        <a
          key={p.id}
          href={`/app/${p.id}`}
          aria-current={p.id === page.id ? 'page' : undefined}
          onClick={(e) => navigate(e, p)}
        >
          <span className="nav-number" aria-hidden="true">
            {String(i + 1).padStart(2, '0')}
          </span>
          {p.title}
        </a>
      ))}
    </nav>
  );
  return (
    <div className="shell">
      <a className="skip" href="#content">
        Skip navigation
      </a>
      <aside className="sidebar">
        <Brand />
        <p className="nav-label">WORKSPACE</p>
        {nav}
        <div className="sidebar-bottom">
          <span className="dot" /> Local installation
        </div>
      </aside>
      <dialog ref={menu} className="drawer" aria-label="Navigation">
        <div className="drawer-head">
          <Brand />
          <button onClick={() => menu.current?.close()}>Close</button>
        </div>
        {nav}
      </dialog>
      <div className="workspace">
        <header className="topbar">
          <button className="menu-button" onClick={() => menu.current?.showModal()}>
            Menu
          </button>
          <span className="dateline">{bookDate(session.preferences)}</span>
          <div className="owner">
            <span className="avatar" aria-hidden="true">
              {session.username.slice(0, 1).toUpperCase()}
            </span>
            <span>{session.username}</span>
            <button className="text" onClick={logout} disabled={busy}>
              Sign out
            </button>
          </div>
        </header>
        <main id="content" className="content">
          <p className="eyebrow">PRIVATE WORKSPACE &nbsp; / &nbsp; {session.preferences.currency}</p>
          <h1 tabIndex={-1} ref={heading}>
            {page.title}
          </h1>
          {error && <Notice error>{error}</Notice>}
          {page.id === 'settings' ? (
            <SettingsPanel
              session={session}
              saved={(preferences) => {
                if (mounted.current && !signingOut.current) setSession({ ...session, preferences });
              }}
              expired={() => leave(true)}
            />
          ) : page.id === 'ipo' ? (
            <Suspense fallback={<Notice>Opening IPO ledger…</Notice>}>
              <IPOManager session={session} expired={expired} />
            </Suspense>
          ) : page.id === 'deposits' ? (
            <Suspense fallback={<Notice>Opening deposits…</Notice>}>
              <FixedDeposits session={session} expired={expired} />
            </Suspense>
          ) : page.id === 'investments' ? (
            <Suspense fallback={<Notice>Opening investment ledger…</Notice>}>
              <InvestmentWorkspace session={session} expired={expired} />
            </Suspense>
          ) : page.id === 'accounts' || page.id === 'personal' ? (
            <Suspense fallback={<Notice>Opening personal finance…</Notice>}>
              <FinanceWorkspace key={page.id} area={page.id} session={session} expired={expired} />
            </Suspense>
          ) : (
            <Suspense fallback={<Notice>Opening reports…</Notice>}>
              {page.id === 'overview' ? <Overview expired={expired} /> : <Reports expired={expired} />}
            </Suspense>
          )}
        </main>
        <footer className="footnote">Tracker &nbsp; / &nbsp; Personal finance &amp; investments</footer>
      </div>
    </div>
  );
}
