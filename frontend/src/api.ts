import type { Transaction } from './data';

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

export async function api<T>(path: string, token: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.body && !(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      ...options.headers,
    },
  }).catch(() => { throw new ApiError('Could not reach the backend. Check that it is running.', 0); });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = Array.isArray(body?.detail) ? body.detail[0]?.msg : body?.detail;
    throw new ApiError(typeof detail === 'string' ? detail : `Request failed (${response.status}). Check that the backend is running.`, response.status);
  }
  return response.json();
}

const PAGE_SIZE = 500;

/** The API returns at most 500 rows per request, so keep asking until every row has arrived. */
export async function fetchAllTransactions(token: string): Promise<Transaction[]> {
  const items: Transaction[] = [];
  for (;;) {
    const page = await api<{ total: number; items: Transaction[] }>(`/transactions?limit=${PAGE_SIZE}&offset=${items.length}`, token);
    items.push(...page.items);
    if (!page.items.length || items.length >= page.total) return items;
  }
}
