import { useState, type FormEvent } from 'react';
import { api, formProblem, type FormProblem, type Session } from './api';
import { Brand, Field, Notice } from './components';

export function AuthForm({
  setup,
  onSignedIn,
  onRefresh,
}: {
  setup: boolean;
  onSignedIn: (s: Session) => void;
  onRefresh: () => void;
}) {
  const [problem, setProblem] = useState<FormProblem | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const username = String(data.get('username')).trim(),
      password = String(data.get('password'));
    setBusy(true);
    setProblem(null);
    try {
      const session = setup
        ? await api.setup({ username, password, setup_token: String(data.get('token')).trim() })
        : await api.login({ username, password });
      onSignedIn(session);
    } catch (e) {
      setProblem(formProblem(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="gateway">
      <aside className="identity">
        <Brand />
        <div>
          <p className="eyebrow">THE PRIVATE LEDGER</p>
          <h2>
            Your book.
            <br />
            Your device.
          </h2>
          <p>A personal workspace for spending, savings and investments, hosted on your own computer.</p>
        </div>
        <span className="identity-foot">SELF-HOSTED &ensp; / &ensp; SINGLE OWNER</span>
      </aside>
      <section className="entry-panel">
        <p className="eyebrow">{setup ? 'FIRST RUN' : 'OWNER ACCESS'}</p>
        <h1>{setup ? 'Create your owner account' : 'Welcome back'}</h1>
        <p className="muted">
          {setup
            ? 'The setup token connects this first account to your local installation.'
            : 'Sign in to open your private workspace.'}
        </p>
        <form onSubmit={submit} onChange={() => setProblem(null)}>
          {setup && (
            <Field
              label="Setup token"
              error={problem?.fields.setup_token}
              hint="Run python -m backend setup-token on the server. The token lasts 15 minutes."
            >
              {(control) => (
                <input
                  {...control}
                  name="token"
                  type="password"
                  required
                  autoComplete="off"
                  maxLength={128}
                />
              )}
            </Field>
          )}
          <Field
            label="Username"
            error={problem?.fields.username}
            hint={setup ? '3–64 letters, numbers, dots, underscores or hyphens.' : undefined}
          >
            {(control) => (
              <input
                {...control}
                name="username"
                autoComplete="username"
                required
                minLength={3}
                maxLength={64}
                pattern="[A-Za-z0-9_.\-]+"
              />
            )}
          </Field>
          <Field
            label="Password"
            hint={setup ? 'Use at least 12 characters.' : undefined}
            error={problem?.fields.password}
          >
            {(control) => (
              <input
                {...control}
                name="password"
                type="password"
                autoComplete={setup ? 'new-password' : 'current-password'}
                minLength={setup ? 12 : 1}
                maxLength={128}
                required
              />
            )}
          </Field>
          {problem?.message && <Notice error>{problem.message}</Notice>}
          <button className="primary" disabled={busy}>
            {busy ? 'Please wait…' : setup ? 'Create owner account' : 'Sign in'}
          </button>
        </form>
        <div className="entry-footer">
          <a href="/status">Instance status</a>
          {setup && (
            <button className="text" onClick={onRefresh}>
              Refresh setup state
            </button>
          )}
        </div>
      </section>
    </main>
  );
}
