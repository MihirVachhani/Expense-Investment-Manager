import { useCallback, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { api, ApiError, type Session } from './api';
import { AuthForm } from './AuthForm';
import { Brand, Notice } from './components';
import { Workspace } from './Workspace';
import { currentPage, resumeWorkspace } from './pages';
import './styles.css';

function StatusPage() {
  const [state, setState] = useState('Checking'),
    [version, setVersion] = useState(0);
  const check = useCallback(async () => {
    setState('Checking');
    try {
      const r = await fetch('/api/health', { cache: 'no-store', signal: AbortSignal.timeout(8000) });
      if (!r.ok) throw Error();
      const data = await r.json();
      if (data.status !== 'ready' || !Number.isInteger(data.schema_version)) throw Error();
      setVersion(data.schema_version);
      setState('Ready');
    } catch {
      setState('Unavailable');
    }
  }, []);
  useEffect(() => {
    void check();
  }, [check]);
  return (
    <main className="standalone">
      <Brand />
      <h1>Instance status</h1>
      <section className="panel">
        <h2>Database readiness</h2>
        <p role="status" data-state={state.toLowerCase()}>
          {state}
        </p>
        <p>
          {state === 'Ready'
            ? `Connected to schema ${version}.`
            : state === 'Unavailable'
              ? 'The service could not verify the database. Check the server and try again.'
              : 'Checking the local book and its migration history.'}
        </p>
        <button onClick={check} disabled={state === 'Checking'}>
          Check again
        </button>
      </section>
      <a href="/">Back to workspace</a>
    </main>
  );
}

function App() {
  const [gate, setGate] = useState<'loading' | 'setup' | 'login' | 'unavailable'>('loading');
  const [session, setSession] = useState<Session | null>(null);
  const load = useCallback(async () => {
    setGate('loading');
    try {
      if ((await api.setupState()).required) {
        setGate('setup');
        return;
      }
      const active = await api.session();
      setSession(active);
      if (location.pathname === '/') resumeWorkspace();
    } catch (e) {
      setGate(e instanceof ApiError && e.status === 401 ? 'login' : 'unavailable');
    }
  }, []);
  useEffect(() => {
    void load();
    const restored = (e: PageTransitionEvent) => {
      if (e.persisted) location.reload();
    };
    window.addEventListener('pageshow', restored);
    return () => window.removeEventListener('pageshow', restored);
  }, [load]);
  const leave = useCallback((resume = false) => {
    history.replaceState(null, '', resume ? `/?next=${currentPage().id}` : '/');
    delete document.documentElement.dataset.theme;
    document.title = 'Tracker · Owner access';
    setSession(null);
    setGate('login');
  }, []);
  if (session) return <Workspace session={session} setSession={setSession} leave={leave} />;
  if (gate === 'setup' || gate === 'login')
    return (
      <AuthForm
        key={gate}
        setup={gate === 'setup'}
        onRefresh={load}
        onSignedIn={(s) => {
          resumeWorkspace(gate === 'setup');
          setSession(s);
        }}
      />
    );
  return (
    <main className="standalone">
      <Brand />
      <h1>{gate === 'loading' ? 'Opening your workspace…' : 'Workspace unavailable'}</h1>
      {gate === 'unavailable' && (
        <>
          <Notice error>Check the local server and database, then try again.</Notice>
          <button onClick={load}>Retry connection</button> <a href="/status">Instance status</a>
        </>
      )}
    </main>
  );
}

createRoot(document.getElementById('root')!).render(
  location.pathname === '/status' ? <StatusPage /> : <App />,
);
