import { useCallback, useEffect, useRef, useState } from 'react'
import { request, type Snapshot, type User } from './api'

const channelName = 'personal-checklist:identity'

// The cookie is shared by tabs. Cross-tab messages invalidate the view but never
// carry records or grant access. The server always selects the current identity.
export function useWorkspace() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [online, setOnline] = useState(false)
  const [error, setError] = useState('')
  const channel = useRef<BroadcastChannel | null>(null)
  const events = useRef<EventSource | null>(null)
  const sequence = useRef(0)

  const refresh = useCallback(async () => {
    const ticket = ++sequence.current
    try {
      const current = await request<Snapshot>('/state')
      if (ticket !== sequence.current) return
      setSnapshot(current)
      setError('')
    } catch {
      if (ticket === sequence.current) setError('暂时无法读取清单。请检查服务后重试。')
    }
  }, [])

  const invalidate = useCallback(() => {
    ++sequence.current
    events.current?.close()
    setOnline(false)
    setSnapshot(null)
    setError('')
  }, [])

  useEffect(() => {
    const bus = new BroadcastChannel(channelName)
    channel.current = bus
    bus.onmessage = () => {
      invalidate()
      void refresh()
    }
    const onFocus = () => void refresh()
    window.addEventListener('focus', onFocus)
    void refresh()
    return () => {
      ++sequence.current
      bus.close()
      window.removeEventListener('focus', onFocus)
    }
  }, [invalidate, refresh])

  const user = snapshot?.user
  useEffect(() => {
    if (!user) return
    const stream = new EventSource('/api/events')
    events.current = stream
    stream.onmessage = event => {
      if (stream.readyState !== EventSource.OPEN) return
      const next: Snapshot = JSON.parse(event.data)
      if (next.user !== user) {
        invalidate()
        void refresh()
        return
      }
      ++sequence.current
      setSnapshot(next)
      setOnline(true)
      setError('')
    }
    stream.onerror = () => {
      setOnline(false)
      void refresh()
    }
    return () => stream.close()
  }, [user, invalidate, refresh])

  async function switchUser(next: User) {
    if (!user || next === user) return
    invalidate()
    try {
      await request('/switch', user, { user: next })
    } catch {
      // A missing response does not tell us whether the cookie changed.
    } finally {
      channel.current?.postMessage('reload')
      await refresh()
    }
  }

  return { snapshot, online, error, refresh, switchUser }
}
