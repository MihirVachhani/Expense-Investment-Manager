import { useId, type ReactNode } from 'react';
import type { Preferences } from './api';

export function Brand() {
  return (
    <div className="brand">
      <span aria-hidden="true" className="monogram">
        T
      </span>
      <span>
        Tracker<small>Personal finance</small>
      </span>
    </div>
  );
}

type FieldControl = { id: string; 'aria-describedby'?: string; 'aria-invalid'?: true };

export function Field({
  label,
  children,
  hint,
  error,
}: {
  label: string;
  children: (control: FieldControl) => ReactNode;
  hint?: string;
  error?: string;
}) {
  const id = useId();
  const describedBy = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ');
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({
        id,
        'aria-describedby': describedBy || undefined,
        'aria-invalid': error ? true : undefined,
      })}
      {hint && <small id={`${id}-hint`}>{hint}</small>}
      {error && (
        <small id={`${id}-error`} className="field-error" role="alert">
          {error}
        </small>
      )}
    </div>
  );
}

export function Notice({ children, error = false }: { children: ReactNode; error?: boolean }) {
  return (
    <p className={error ? 'notice error' : 'notice'} role={error ? 'alert' : 'status'}>
      {children}
    </p>
  );
}

export function bookDate(prefs: Preferences, date = new Date()) {
  let parts: Intl.DateTimeFormatPart[],
    fallback = false;
  const format = (timeZone: string) =>
    new Intl.DateTimeFormat('en-GB', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(date);
  try {
    parts = format(prefs.timezone);
  } catch {
    parts = format('UTC');
    fallback = true;
  }
  const part = (name: string) => parts.find((p) => p.type === name)?.value ?? '';
  return (
    prefs.date_format
      .replace('YYYY', part('year'))
      .replace('MM', part('month'))
      .replace('DD', part('day')) + (fallback ? ' (UTC fallback)' : '')
  );
}
