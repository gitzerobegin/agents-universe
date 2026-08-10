import { withApi } from '@/utils/basePath'

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
    public deletionId?: string,
    public retryable?: boolean,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export async function apiFetch<T>(url: string, options?: RequestInit, expectedStatus?: number): Promise<T> {
  const headers: Record<string, string> = { ...options?.headers as Record<string, string> }
  if (options?.body && !(options.body instanceof FormData)
      && !headers['Content-Type'] && !headers['content-type']) {
    headers['Content-Type'] = 'application/json'
  }
  const res = await fetch(withApi(url), {
    ...options,
    credentials: 'include',
    headers,
  })

  if (!res.ok || (expectedStatus !== undefined && res.status !== expectedStatus)) {
    let payload: unknown
    try { payload = await res.json() } catch { /* empty or non-JSON error */ }
    const body = payload && typeof payload === 'object' ? payload as Record<string, unknown> : undefined
    const detail = body?.detail
    const detailObject = detail && typeof detail === 'object' ? detail as Record<string, unknown> : undefined
    const source = detailObject ?? body
    const message = typeof detail === 'string'
      ? detail
      : typeof source?.message === 'string'
        ? source.message
        : `${res.status} ${res.statusText}`
    throw new ApiError(
      res.status,
      message,
      typeof source?.code === 'string' ? source.code : undefined,
      typeof source?.deletion_id === 'string' ? source.deletion_id : undefined,
      typeof source?.retryable === 'boolean' ? source.retryable : undefined,
    )
  }

  // 204 No Content
  if (res.status === 204) return undefined as T

  return res.json() as Promise<T>
}
