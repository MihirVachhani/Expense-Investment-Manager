import { Field } from '../components';
import type { S } from '../personal/state';

export type Period = {
  mode: 'range' | 'month' | 'year';
  start: string;
  end: string;
  month: string;
  year: string;
};
export function initialPeriod(today: string, ytd = false): Period {
  return {
    mode: 'range',
    start: ytd ? `${today.slice(0, 4)}-01-01` : '',
    end: today,
    month: today.slice(0, 7),
    year: today.slice(0, 4),
  };
}
export function periodArgs(p: Period, endKey = 'end'): Record<string, string> {
  return p.mode === 'range'
    ? { start: p.start, [endKey]: p.end }
    : p.mode === 'month'
      ? { month: p.month }
      : { year: p.year };
}
export function periodProblem(p: Period, today: string) {
  if (p.mode === 'month' && (!/^\d{4}-(0[1-9]|1[0-2])$/.test(p.month) || p.month > today.slice(0, 7)))
    return 'Choose a calendar month that has begun.';
  if (p.mode === 'year' && (!/^\d{4}$/.test(p.year) || p.year === '0000' || p.year > today.slice(0, 4)))
    return 'Choose a valid year through the current year.';
  if (p.mode === 'range' && (!p.end || p.end > today || (p.start && p.start > p.end)))
    return 'Choose a valid through date, on or after the start and no later than today.';
  return '';
}
export function SelectFilter({
  label,
  value,
  onChange,
  choices,
  all = 'All',
  required = false,
}: {
  label: string;
  value: string;
  onChange: (s: string) => void;
  choices: S['Choice'][];
  all?: string;
  required?: boolean;
}) {
  return (
    <Field label={label}>
      {(p) => (
        <select {...p} value={value} onChange={(e) => onChange(e.target.value)}>
          {!required && <option value="">{all}</option>}
          {choices.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}
export function choices(labels: Record<string, string>) {
  return Object.entries(labels).map(([value, label]) => ({ value, label }));
}
export function PeriodControls({
  value: p,
  onChange,
  today,
  from = 'Report from',
  through = 'Report through',
}: {
  value: Period;
  onChange: (v: Period) => void;
  today: string;
  from?: string;
  through?: string;
}) {
  const set = (k: keyof Period, v: string) => onChange({ ...p, [k]: v });
  return (
    <>
      <SelectFilter
        label="Period selection"
        required
        value={p.mode}
        choices={choices({ range: 'Date range', month: 'Calendar month', year: 'Calendar year' })}
        onChange={(v) => set('mode', v)}
      />
      {p.mode === 'range' ? (
        <>
          <Field label={from}>
            {(a) => (
              <input
                {...a}
                type="date"
                value={p.start}
                max={p.end || today}
                onChange={(e) => set('start', e.target.value)}
              />
            )}
          </Field>
          <Field label={through}>
            {(a) => (
              <input
                {...a}
                type="date"
                value={p.end}
                max={today}
                onChange={(e) => set('end', e.target.value)}
              />
            )}
          </Field>
        </>
      ) : p.mode === 'month' ? (
        <Field label="Report month">
          {(a) => (
            <input
              {...a}
              type="month"
              value={p.month}
              max={today.slice(0, 7)}
              onChange={(e) => set('month', e.target.value)}
            />
          )}
        </Field>
      ) : (
        <Field label="Report year">
          {(a) => (
            <input
              {...a}
              type="number"
              min="1"
              max={today.slice(0, 4)}
              value={p.year}
              onChange={(e) => set('year', e.target.value)}
            />
          )}
        </Field>
      )}
    </>
  );
}
export function searchString(params: Record<string, string | number | undefined | null>) {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params))
    if (v !== undefined && v !== null && v !== '') s.set(k, String(v));
  return s.toString();
}
export function reportLink(params: Record<string, string | number | undefined | null>) {
  return `/app/reports?${searchString(params)}`;
}
