import { useState, type FormEvent } from 'react';
import { api, ApiError, formProblem, type FormProblem, type Preferences, type Session } from './api';
import { bookDate, Field, Notice } from './components';

const currencies = ['INR', 'USD', 'EUR', 'GBP', 'JPY', 'KWD'] as const;
const dateFormats = ['DD/MM/YYYY', 'MM/DD/YYYY', 'YYYY-MM-DD'] as const;

function canonicalTimeZone(input: string) {
  const zone = new Intl.DateTimeFormat('en', { timeZone: input.trim() }).resolvedOptions().timeZone;
  // Some ICU versions still return the historical alias for this IANA identifier.
  return zone === 'Asia/Calcutta' ? 'Asia/Kolkata' : zone;
}

export function SettingsPanel({
  session,
  saved,
  expired,
}: {
  session: Session;
  saved: (p: Preferences) => void;
  expired: () => void;
}) {
  const [draft, setDraft] = useState(session.preferences);
  const [baseline, setBaseline] = useState(session.preferences);
  const [feedback, setFeedback] = useState(''),
    [problem, setProblem] = useState<FormProblem | null>(null),
    [busy, setBusy] = useState(false);
  function change<K extends keyof Preferences>(key: K, value: Preferences[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }));
    setFeedback('');
    setProblem(null);
  }
  const changes: Partial<Preferences> = Object.fromEntries(
    Object.entries(draft).filter(
      ([k, v]) =>
        !(k === 'currency' && session.currency_locked) && baseline[k as keyof Preferences] !== v,
    ),
  );
  async function save(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    setFeedback('');
    const patch = { ...changes };
    if (patch.timezone !== undefined) {
      try {
        patch.timezone = canonicalTimeZone(patch.timezone);
      } catch {
        setProblem({
          message: '',
          fields: { timezone: 'Enter a valid time zone, such as Asia/Kolkata or UTC.' },
        });
        return;
      }
      if (patch.timezone === baseline.timezone) delete patch.timezone;
    }
    if (!Object.keys(patch).length) {
      setDraft(session.preferences);
      setBaseline(session.preferences);
      setFeedback('Preferences are already up to date.');
      return;
    }
    setBusy(true);
    try {
      const prefs = await api.save(patch, session.csrf_token);
      saved(prefs);
      setDraft(prefs);
      setBaseline(prefs);
      setFeedback('Preferences saved.');
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) expired();
      else setProblem(formProblem(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <section className="panel">
        <p className="eyebrow">BOOK CONFIGURATION</p>
        <h2>Workspace preferences</h2>
        <p className="muted">Saved to this installation and shared across your devices.</p>
        <form onSubmit={save}>
          <div className="fields-grid">
            <Field
              label="Book currency"
              hint={
                session.currency_locked
                  ? 'Locked by financial postings in this book.'
                  : 'Locks when the first nonzero financial posting is recorded.'
              }
              error={problem?.fields.currency}
            >
              {(control) => (
                <select
                  {...control}
                  disabled={session.currency_locked}
                  value={session.currency_locked ? session.preferences.currency : draft.currency}
                  onChange={(e) => change('currency', e.target.value as Preferences['currency'])}
                >
                  {currencies.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Date format" error={problem?.fields.date_format}>
              {(control) => (
                <select
                  {...control}
                  value={draft.date_format}
                  onChange={(e) => change('date_format', e.target.value as Preferences['date_format'])}
                >
                  {dateFormats.map((f) => (
                    <option key={f}>{f}</option>
                  ))}
                </select>
              )}
            </Field>
            <Field
              label="Time zone"
              hint="Use an IANA zone such as Asia/Kolkata or UTC."
              error={problem?.fields.timezone}
            >
              {(control) => (
                <input
                  {...control}
                  value={draft.timezone}
                  required
                  maxLength={64}
                  list="zones"
                  onChange={(e) => change('timezone', e.target.value)}
                />
              )}
            </Field>
            <datalist id="zones">
              {['Asia/Kolkata', 'UTC', 'Europe/London', 'America/New_York', 'Asia/Tokyo'].map((z) => (
                <option key={z}>{z}</option>
              ))}
            </datalist>
            <Field label="Appearance" error={problem?.fields.theme}>
              {(control) => (
                <select
                  {...control}
                  value={draft.theme}
                  onChange={(e) => change('theme', e.target.value as Preferences['theme'])}
                >
                  <option value="light">Light</option>
                  <option value="dark">Dark</option>
                </select>
              )}
            </Field>
          </div>
          <p className="muted">
            Current book date: <strong>{bookDate(session.preferences)}</strong>
          </p>
          <button className="primary" disabled={busy || !Object.keys(changes).length}>
            {busy ? 'Saving…' : 'Save preferences'}
          </button>
          {feedback && <Notice>{feedback}</Notice>}
          {problem?.message && <Notice error>{problem.message}</Notice>}
        </form>
      </section>
      <section className="panel">
        <p className="eyebrow">RECOVERY</p>
        <h2>Local backups</h2>
        <p>Native installation — save a verified snapshot to a new filename:</p>
        <code>python -m backend backup backups/book-01.sqlite3</code>
        <p>Docker Compose — save into the persistent volume:</p>
        <code>docker compose exec app python -m backend backup /data/snapshots/book-01.sqlite3</code>
        <p className="muted">
          Restore to a new path using the operating guide. The interactive backup manager is planned for
          Phase 7.
        </p>
      </section>
    </>
  );
}
