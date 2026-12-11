import type { components } from './contracts';
import { notifyBookChange } from './bookSignals';

type Schema = components['schemas'];
export type Session = Schema['OwnerSession'];
export type Preferences = Schema['Preferences'];
type FieldErrors = NonNullable<Schema['Problem']['field_errors']>;

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public readonly field_errors: FieldErrors = {},
  ) {
    super(message);
  }
}

export async function request<T>(
  path: string,
  method = 'GET',
  data?: unknown,
  csrf?: string,
  key?: string,
  passive = false,
): Promise<T> {
  const response = await fetch(`/api/v1/${path}`, {
    method,
    credentials: 'same-origin',
    cache: 'no-store',
    signal: AbortSignal.timeout(15000),
    headers: {
      ...(data !== undefined && { 'Content-Type': 'application/json' }),
      ...(csrf && { 'X-CSRF-Token': csrf }),
      ...(key && { 'Idempotency-Key': key }),
      ...(passive && method === 'GET' && { 'X-Tracker-Refresh': 'background' }),
    },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (!response.ok) {
    const err: Partial<Schema['Problem']> = await response.json().catch(() => ({}));
    throw new ApiError(
      response.status,
      err.code ?? 'unavailable',
      err.message ?? 'Could not reach the workspace.',
      err.field_errors ?? {},
    );
  }
  const value = response.status === 204 ? undefined : await response.json();
  if (method !== 'GET' && !['session', 'setup', 'investments/preview'].includes(path))
    notifyBookChange();
  return value as T;
}

export const api = {
  setupState: () => request<Schema['SetupState']>('setup'),
  setup: (data: Schema['OwnerSetup']) => request<Session>('setup', 'POST', data),
  login: (data: Schema['Credentials']) => request<Session>('session', 'POST', data),
  session: () => request<Session>('session'),
  logout: (csrf: string) => request<void>('session', 'DELETE', undefined, csrf),
  save: (data: Partial<Preferences>, csrf: string) =>
    request<Preferences>('settings', 'PATCH', data, csrf),
};

export function message(error: unknown) {
  return error instanceof ApiError
    ? error.message
    : 'The server could not be reached. Check your connection and try again.';
}

export type FormProblem = { message: string; fields: FieldErrors };

export function formProblem(error: unknown): FormProblem {
  return {
    message: message(error),
    fields: error instanceof ApiError && error.status === 422 ? error.field_errors : {},
  };
}
