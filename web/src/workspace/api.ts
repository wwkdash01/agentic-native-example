export type User = 'alice' | 'bob'
export type Draft = { title: string; note: string }
export type Item = Draft & { id: string | number; operation_id: string }
export type Operation = Draft & {
  operation_id: string
  status: 'pending' | 'taken'
  version: number
}
export type Snapshot = { user: User; items: Item[]; pending: Operation | null }
export type Receipt = { status: string; operation_id: string; item?: Item }
export type Demo = 'query' | 'preview' | 'create'

export class RequestError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export async function request<T>(path: string, user?: User, body?: object, discardReceipt = false): Promise<T> {
  const response = await fetch('/api' + path, {
    cache: 'no-store',
    credentials: 'same-origin',
    headers: {
      ...(user ? { 'X-Demo-User': user } : {}),
      ...(body ? { 'Content-Type': 'application/json' } : {}),
    },
    method: body ? 'POST' : 'GET',
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  })
  // Consume no success payload in this fault mode. Only a read by operation ID
  // can tell the UI whether the original write committed.
  if (discardReceipt && response.ok) {
    await response.body?.cancel()
    throw new Error('回执已丢弃')
  }
  const text = await response.text()
  const data = text && JSON.parse(text)
  if (!response.ok) {
    const detail = typeof data?.detail === 'string' ? data.detail : '请求失败，请检查输入或刷新状态。'
    throw new RequestError(response.status, detail)
  }
  return data as T
}
