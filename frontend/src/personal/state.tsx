import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { ApiError, message, request, type FormProblem, type Session } from '../api';
import type { components } from '../contracts';

export type S = components['schemas'];
export type Book = S['AccountBook'];
export type Category = S['CategoryView'];
export type Command =
  | S['Spend']
  | S['Transfer']
  | S['Adjustment']
  | S['Funding']
  | S['Refund']
  | S['Confirmation']
  | S['Reversal'];
export type Submission = { setup: S['AccountSetup'] } | { command: Command };

export type FinanceState = {
  book: Book;
  draftCurrency: Book['currency'];
  categories: Category[];
  session: Session;
  revision: number;
  busy: boolean;
  problem: FormProblem | null;
  expired: () => void;
  submit: (submission: Submission) => Promise<boolean>;
  update: (
    path: string,
    method: 'POST' | 'PATCH',
    body: S['BankInfo'] | S['CategoryEdit'],
  ) => Promise<boolean>;
};
export const FinanceContext = createContext<FinanceState | null>(null);
export function useFinance() {
  const state = useContext(FinanceContext);
  if (!state) throw Error('Personal book context required');
  return state;
}

export function query(path: string, fields: Record<string, string | number | null>) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(fields)) if (v !== null && v !== '') params.set(k, String(v));
  return `${path}?${params}`;
}

export function useRead<T>(path: string | null, version: number, expired: () => void) {
  const [state, set] = useState<{ path: string; data?: T; error?: string; version: number }>();
  const last = useRef<{ path: string; version: number } | null>(null);
  useEffect(() => {
    if (path === null) return;
    let current = true;
    const passive =
      version < 0 && (!last.current || last.current.path === path || last.current.version !== version);
    last.current = { path, version };
    request<T>(path, 'GET', undefined, undefined, undefined, passive)
      .then((data) => {
        if (current) set({ path, data, version });
      })
      .catch((e) => {
        if (!current) return;
        if (e instanceof ApiError && e.status === 401) expired();
        else set({ path, error: message(e), version });
      });
    return () => {
      current = false;
    };
  }, [path, version, expired]);
  return state?.path === path ? state : undefined;
}

export function dateLabel(iso: string, format: string) {
  const [year = '', month = '', day = ''] = iso.split('-');
  return format.replace('YYYY', year).replace('MM', month).replace('DD', day);
}
