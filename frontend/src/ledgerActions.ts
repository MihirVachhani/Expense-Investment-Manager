import { useLayoutEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError, formProblem, request, type FormProblem, type Session } from './api';
import type { components } from './contracts';

type Receipt = components['schemas']['Receipt'];

/** A tab stores only an opaque intent key. A late reply cannot acknowledge another mounted form. */
export function useLedgerActions(
  storageKey: string,
  session: Session,
  expired: () => void,
  refresh: () => void,
  onRecovered: (id: number) => void,
) {
  const [notice, setNotice] = useState(''),
    [problem, setProblem] = useState<FormProblem | null>(null);
  const [busy, setBusy] = useState(false),
    gate = useRef(false),
    mounted = useRef(false);
  const [pending, setPending] = useState(() => !!sessionStorage.getItem(storageKey));
  const formRef = useRef<HTMLFormElement | null>(null);
  const owned = useRef<{ key: string; form: HTMLFormElement | null; payload: string } | null>(null);
  const [missing, setMissing] = useState(false);
  const resumeKey = useRef<string | null>(null);
  function capture(e: FormEvent) {
    if (e.target instanceof HTMLFormElement) formRef.current = e.target;
  }
  const [found, setFound] = useState<{ key: string; id: number } | null>(null),
    [version, reset] = useState(0);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  async function act(work: () => Promise<void>) {
    if (gate.current) return false;
    gate.current = true;
    setBusy(true);
    setNotice('');
    setProblem(null);
    try {
      await work();
      return mounted.current;
    } catch (e) {
      if (mounted.current) {
        if (e instanceof ApiError && e.status === 401) expired();
        else setProblem(formProblem(e));
      }
      return false;
    } finally {
      gate.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  function send(path: string, body: unknown, success: (id: number) => string, guard?: string) {
    return act(async () => {
      if (found)
        throw new ApiError(409, 'review_receipt', 'Review and acknowledge the earlier receipt first.');
      if (guard) throw new ApiError(409, 'draft_changed', guard);
      const existing = sessionStorage.getItem(storageKey),
        key = existing ?? crypto.randomUUID();
      const form = formRef.current,
        payload = JSON.stringify([path, body]);
      if (
        existing &&
        resumeKey.current !== key &&
        !(owned.current?.key === key && owned.current.form === form && owned.current.payload === payload)
      )
        throw new ApiError(
          409,
          'unresolved_intent',
          'Check the earlier submission receipt before posting from a new or changed form.',
        );
      owned.current = { key, form, payload };
      resumeKey.current = null;
      setMissing(false);
      sessionStorage.setItem(storageKey, key);
      setPending(true);
      let receipt: Receipt;
      try {
        receipt = await request<Receipt>(path, 'POST', body, session.csrf_token, key);
      } catch (e) {
        if (
          !existing &&
          e instanceof ApiError &&
          e.status >= 400 &&
          e.status < 500 &&
          e.code !== 'key_reused' &&
          mounted.current &&
          sessionStorage.getItem(storageKey) === key
        ) {
          sessionStorage.removeItem(storageKey);
          owned.current = null;
          setPending(false);
        }
        throw e;
      }
      if (!mounted.current || (form && !form.isConnected) || sessionStorage.getItem(storageKey) !== key)
        return;
      sessionStorage.removeItem(storageKey);
      owned.current = null;
      setPending(false);
      setNotice(success(receipt.event_id));
      refresh();
    });
  }
  function update(path: string, method: 'POST' | 'PATCH', body: unknown) {
    return act(async () => {
      await request(path, method, body, session.csrf_token);
      if (mounted.current) {
        setNotice('Changes saved.');
        refresh();
      }
    });
  }
  function recover() {
    return act(async () => {
      const key = sessionStorage.getItem(storageKey);
      if (!key) return;
      const r = await request<Receipt | null>(`commands/${encodeURIComponent(key)}`);
      if (!mounted.current || sessionStorage.getItem(storageKey) !== key) return;
      if (!r) {
        setMissing(true);
        setNotice(
          'No committed receipt yet. To resume the original submission, review its details and retain the same key.',
        );
        return;
      }
      setFound({ key, id: r.event_id });
      setMissing(false);
      onRecovered(r.event_id);
      setNotice(
        `Earlier submission is already recorded as #${r.event_id}. Review it before entering another.`,
      );
      refresh();
    });
  }
  function acknowledge() {
    if (!found || sessionStorage.getItem(storageKey) !== found.key) return;
    sessionStorage.removeItem(storageKey);
    setPending(false);
    setFound(null);
    owned.current = null;
    resumeKey.current = null;
    setMissing(false);
    reset((v) => v + 1);
    setNotice(`Receipt #${found.id} acknowledged. Posting drafts cleared.`);
  }
  return {
    busy,
    problem,
    notice,
    pending,
    found,
    version,
    send,
    update,
    recover,
    acknowledge,
    capture,
    missing,
    resume: () => {
      resumeKey.current = sessionStorage.getItem(storageKey);
      setMissing(false);
      setNotice('Original key retained. Submit the reviewed original request to resolve it.');
    },
    resetDrafts: () => reset((v) => v + 1),
  };
}
