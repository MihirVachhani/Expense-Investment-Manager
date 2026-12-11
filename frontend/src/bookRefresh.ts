import { useCallback, useEffect, useState } from 'react';
import { ApiError, request } from './api';
import { listenForBookChanges } from './bookSignals';
import type { components } from './contracts';

// Cross-tab messages contain no book data. Other devices are detected by an authenticated revision read.
export function useBookRefresh(expired: () => void) {
  const [revision, setRevision] = useState(0),
    refresh = useCallback(() => setRevision((n) => Math.abs(n) + 1), []);
  const [syncError, setSyncError] = useState(false);
  useEffect(() => {
    let mounted = true,
      running = false,
      stamp: string | undefined,
      offline = false;
    // Negative versions identify passive re-reads to useRead; a user refresh stays active.
    const passive = () => setRevision((n) => -(Math.abs(n) + 1));
    async function check() {
      if (running || document.visibilityState === 'hidden') return;
      running = true;
      try {
        const r = await request<components['schemas']['ReportRevision']>('reports/revision');
        if (!mounted) return;
        if (stamp !== r.revision || offline) passive();
        stamp = r.revision;
        offline = false;
        setSyncError(false);
      } catch (e) {
        if (mounted) {
          if (e instanceof ApiError && e.status === 401) expired();
          else if (!offline) {
            offline = true;
            setSyncError(true);
          }
        }
      } finally {
        running = false;
      }
    }
    const visible = () => {
      if (document.visibilityState !== 'hidden') {
        refresh();
        void check();
      }
    };
    const stop = listenForBookChanges(passive);
    window.addEventListener('focus', visible);
    document.addEventListener('visibilitychange', visible);
    void check();
    const timer = window.setInterval(check, 12000);
    return () => {
      mounted = false;
      window.clearInterval(timer);
      window.removeEventListener('focus', visible);
      document.removeEventListener('visibilitychange', visible);
      stop();
    };
  }, [expired, refresh]);
  return { revision, refresh, syncError };
}
