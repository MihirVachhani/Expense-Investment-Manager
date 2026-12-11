import { createContext, useContext, type InputHTMLAttributes, type SelectHTMLAttributes } from 'react';
import { Field } from '../components';
import type { Session, FormProblem } from '../api';
import type { S } from '../personal/state';

export type { S };
export type Command =
  | S['Buy']
  | S['Sell']
  | S['OpeningHolding']
  | S['Release']
  | S['CashTransfer']
  | S['CashAdjustment']
  | S['LinkedCash']
  | S['BrokerReverse'];
export const chargeNames = {
  brokerage: 'Brokerage',
  stt: 'STT',
  gst: 'GST',
  stamp: 'Stamp duty',
  other: 'Other charges',
} as const;
export const actions: Record<string, string> = {
  opening_cash: 'Opening funds',
  opening_holding: 'Opening holding',
  ipo_allotment: 'IPO allotment',
  buy: 'Purchase',
  sell: 'Sale',
  deposit: 'Bank to Demat',
  withdrawal: 'Demat to bank',
  ras: 'Running Account Settlement',
  match: 'Match funded debit',
  confirmation: 'Transfer confirmation',
  release: 'Release sale proceeds',
  adjustment: 'Cash correction',
  reverse: 'Reversal',
};
type Desk = {
  data: S['BrokerDashboard'];
  banks: S['AccountView'][];
  session: Session;
  currency: Session['preferences']['currency'];
  busy: boolean;
  revision: number;
  expired: () => void;
  problem: FormProblem | null;
  post: (v: Command) => Promise<boolean>;
  setup: (v: S['BrokerSetup']) => Promise<boolean>;
  update: (path: string, method: 'POST' | 'PATCH', v: unknown) => Promise<boolean>;
  openHistory: (broker?: number, instrument?: number, event?: number, through?: string) => void;
};
export const DeskContext = createContext<Desk | null>(null);
export function useDesk() {
  const d = useContext(DeskContext);
  if (!d) throw Error('Investment workspace is required');
  return d;
}
export function Input({
  label,
  hint,
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  const { problem } = useDesk();
  return (
    <Field label={label} hint={hint} error={problem?.fields[props.name ?? '']}>
      {(p) => <input {...props} {...p} />}
    </Field>
  );
}
export function Select({
  label,
  hint,
  children,
  ...props
}: SelectHTMLAttributes<HTMLSelectElement> & { label: string; hint?: string }) {
  const { problem } = useDesk();
  return (
    <Field label={label} hint={hint} error={problem?.fields[props.name ?? '']}>
      {(p) => (
        <select {...props} {...p}>
          {children}
        </select>
      )}
    </Field>
  );
}
export function readText(d: FormData, k: string) {
  return String(d.get(k) ?? '').trim();
}
export function instrumentName(i: S['InstrumentView']) {
  return `${i.symbol}${i.exchange ? ' · ' + i.exchange : ''} — ${i.name}`;
}
