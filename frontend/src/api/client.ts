/** A thin, typed fetch wrapper. Errors carry the server's own message when it
 *  sends one ({"error": "..."}), so the UI can show what actually went wrong. */

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** Sent on every request. The server refuses a write without it (T-001): a
 *  page on another site can't send a custom header without a CORS preflight,
 *  and the server never approves one. */
export const WRITE_HEADERS = { 'Content-Type': 'application/json', 'X-Swagperf': '1' } as const

/** The path the pages are served under, without its trailing slash: '' on the
 *  laptop, '/swagperf' in the hosted copy, whose image builds them with
 *  `vite build --base=/swagperf/` (SPEC-PAY-0089). */
export const basePath = (base: string = import.meta.env.BASE_URL) => base.replace(/\/+$/, '')

/** Whether these pages are the hosted copy's: its image builds them with
 *  VITE_SWAGPERF_MODE=hosted. The hosted copy captures nothing and calls no model. */
export const isHosted = (env: Record<string, unknown> = import.meta.env) => env.VITE_SWAGPERF_MODE === 'hosted'

/** An API path, under the base path. */
export const apiUrl = (path: string, base?: string) => `${basePath(base)}${path}`

/** The hosted copy's sign-in, returning to `pathname` (a full path, base included). */
export function signInUrl(pathname: string, base?: string): string {
  const b = basePath(base)
  const next = pathname.startsWith(b) ? pathname.slice(b.length) || '/' : pathname
  return `${b}/signin?next=${encodeURIComponent(next)}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), {
    ...init,
    headers: { ...WRITE_HEADERS, ...(init?.headers ?? {}) },
  })
  const body: unknown = await res.json().catch(() => null)
  if (!res.ok) {
    const b = body && typeof body === 'object' ? (body as { error?: unknown; message?: unknown }) : {}
    const code = b.error != null ? String(b.error) : res.statusText
    // The hosted copy's sign-in has lapsed: sign in again and come back here.
    if (res.status === 401 && code === 'sign_in_required') {
      window.location.assign(signInUrl(window.location.pathname + window.location.search))
    }
    // An answer with words for the reader as well as a code shows the words.
    throw new ApiError(res.status, typeof b.message === 'string' ? b.message : code)
  }
  return body as T
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, data: unknown = {}) => request<T>(path, { method: 'POST', body: JSON.stringify(data) }),
}
