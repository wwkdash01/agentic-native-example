import { useEffect, useState } from 'react'
import { Bot, ClipboardCheck, Search, FilePlus2, CircleCheck, WifiOff, ListPlus, ChevronDown, ExternalLink } from 'lucide-react'
import { request, RequestError, type Receipt, type Snapshot, type Draft, type Demo, type User } from './api'
import { ItemList } from '../components/ItemList'
import { Editor } from '../components/Editor'

const empty: Draft = { title: '', note: '' }
const modes = [
  ['query', '查询清单', Search],
  ['preview', '预览创建', ClipboardCheck],
  ['create', '直接创建', FilePlus2],
] as const
const route = (id: string) => '/operations/' + encodeURIComponent(id)
type Props = { state: Snapshot; online: boolean; refresh: () => Promise<void>; switchUser: (next: User) => void }

export function Checklist({ state, online, refresh, switchUser }: Props) {
  const { user, items, pending } = state
  const [draft, setDraft] = useState(empty)
  // Remember only the operation ID in this tab. A reload can resume the original
  // preview; unsaved edits are never copied into another window or identity.
  const ownerKey = 'checklist:takeover:' + user
  const [takeover, setTakeover] = useState<{ id: string; draft: Draft } | undefined>(() =>
    pending?.status === 'taken' && sessionStorage.getItem(ownerKey) === pending.operation_id
      ? { id: pending.operation_id, draft: { title: pending.title, note: pending.note } }
      : undefined)
  const [abandon, setAbandon] = useState('')
  const [show, setShow] = useState('')
  const [busy, setBusy] = useState(false)
  const [simulate, setSimulate] = useState(false)
  const [message, setMessage] = useState('选择一项操作，由演示客户端通过 MCP 调用清单工具。')
  const [proposed, setProposed] = useState('')
  const [verified, setVerified] = useState('')
  const [unknown, setUnknown] = useState<{ id: string; manual: boolean }>()
  const dirty = !!(draft.title || draft.note)
  const own = !!pending && pending.status === 'taken' && takeover?.id === pending.operation_id
  const elsewhere = !!pending && pending.status === 'taken' && !own
  const protectedDraft = !!pending && !elsewhere && dirty && show !== pending.operation_id
  const preview = protectedDraft || elsewhere ? null : pending
  const disabled = busy || !!unknown

  useEffect(() => {
    if (takeover && !busy && takeover.id !== pending?.operation_id) {
      if (!items.some(item => item.operation_id === takeover.id)) {
        setMessage('代办已在其他窗口取消，原提交资格已失效。')
      }
      sessionStorage.removeItem(ownerKey)
      setTakeover(undefined)
    }
  }, [busy, items, ownerKey, pending, takeover])

  function accept(result: Receipt, id: string, manual: boolean, recovered = false) {
    if (result.status !== 'committed' || result.item?.operation_id !== id) {
      throw new Error('缺少本次操作的提交回执')
    }
    setVerified(id)
    setMessage((recovered ? '回执丢失，已按原操作号核实。' : '') + '已保存「' + result.item.title + '」。')
    if (manual) setDraft(empty)
    setUnknown(undefined)
  }

  async function verify(id: string, manual: boolean) {
    setBusy(true)
    try {
      const result = await request<Receipt>(route(id), user)
      if (result.status === 'cancelled') {
        setUnknown(undefined)
        setMessage('已查证原代办已取消，未创建记录。')
      } else {
        accept(result, id, manual, true)
      }
    } catch {
      setMessage('未能核实保存结果，请稍后按原操作号查询。')
    } finally {
      await refresh()
      setBusy(false)
    }
  }

  async function perform(action: Demo | 'save' | 'takeover' | 'cancel') {
    if (disabled) return
    const target = action === 'cancel' ? pending : preview
    const id = (action === 'query' ? null : target?.operation_id) ?? crypto.randomUUID()
    const manual = action === 'save' && !preview
    const writesItem = action === 'save' || action === 'create'
    setBusy(true)
    setVerified('')
    setProposed('')
    try {
      if (action === 'takeover' || action === 'cancel') {
        if (!target) return
        await request(route(id) + '/' + action, user, { version: target.version })
        if (action === 'takeover') {
          sessionStorage.setItem(ownerKey, id)
          setTakeover({ id, draft: { title: target.title, note: target.note } })
          setMessage('本窗口已接管，请核对内容并手动保存。')
        } else {
          sessionStorage.removeItem(ownerKey)
          setTakeover(undefined)
          setAbandon('')
          setMessage('已取消代办，未创建记录。')
        }
      } else if (action === 'save') {
        const result = preview && !own
          ? await request<Receipt>(route(id) + '/confirm', user, { version: preview.version }, simulate)
          : await request<Receipt>('/items', user, {
              operation_id: id, ...(own ? takeover!.draft : draft), version: preview?.version,
            }, simulate)
        accept(result, id, manual)
      } else {
        const result = await request<{ message: string }>('/demo', user, {
          mode: action, operation_id: id,
        }, writesItem && simulate)
        if (action === 'preview') setProposed(id)
        setMessage(result.message)
        if (action === 'create') setVerified(id)
      }
    } catch (e) {
      if (writesItem && (!(e instanceof RequestError) || e.status >= 500)) {
        setUnknown({ id, manual })
        setSimulate(false)
        await verify(id, manual)
      } else {
        setMessage(e instanceof RequestError ? e.message : '请求未获确认，请核对当前状态。')
      }
    } finally {
      await refresh()
      setBusy(false)
    }
  }

  // A second window may finish the preview while this one is idle.
  const statusText = proposed && pending?.operation_id !== proposed
    ? (items.some(item => item.operation_id === proposed)
        ? '代办已在其他窗口保存。' : '预览已结束，请核对清单。')
    : proposed && elsewhere ? '代办正在其他窗口编辑。' : message

  return (
    <>
      <header><div className="wrap toolbar">
        <div className="brand"><ListPlus/><h1>个人清单</h1></div>
        <div className="tools">
          <span className={'sync ' + (online ? 'online' : '')}>{online ? '实时同步' : '正在重连'}</span>
          <a className="window" href="/" target="_blank" rel="noopener noreferrer"><ExternalLink/>新窗口</a>
          <label className="account">
            <select aria-label="演示身份" value={user} disabled={busy} onChange={e => switchUser(e.target.value as User)}>
              <option value="alice">Alice</option><option value="bob">Bob</option>
            </select><ChevronDown/>
          </label>
        </div>
      </div></header>
      <main className="wrap">
        <section className="panel demo">
          <div className="heading"><h2><Bot/>Agent 操作演示</h2>
            <label className="simulate"><input type="checkbox" checked={simulate} disabled={disabled}
              onChange={e => setSimulate(e.target.checked)}/>模拟回执丢失</label>
          </div>
          <div className="buttons">{modes.map(([mode, title, Icon]) =>
            <button key={mode} disabled={disabled || (mode !== 'query' && !!pending)}
              onClick={() => perform(mode)}><Icon/>{title}</button>)}</div>
          <div className="status" role="status">
            {unknown ? <WifiOff/> : verified ? <CircleCheck/> : null}
            <span>{busy ? '处理中…' : statusText}</span>
            {unknown && !busy && <><code>{unknown.id}</code>
              <button onClick={() => verify(unknown.id, unknown.manual)}>核对结果</button></>}
          </div>
        </section>
        {(protectedDraft || elsewhere) && <div className="notice">
          {elsewhere ? abandon === pending?.operation_id ? <>
            取消后接管窗口将不能保存这笔代办。
            <button disabled={disabled} onClick={() => perform('cancel')}>确认取消</button>
            <button onClick={() => setAbandon('')}>返回</button>
          </> : <>
            另一窗口已接管，本窗口已停止代办。
            <button disabled={disabled} onClick={() => setAbandon(pending!.operation_id)}>取消悬置代办</button>
          </> :
            <>当前草稿已保留，有一项待确认的代办。<button onClick={() => setShow(pending!.operation_id)}>暂存并查看</button></>}
        </div>}
        <div className="workspace">
          <ItemList items={items} current={verified}/>
          <Editor draft={own ? takeover!.draft : preview ?? draft}
            preview={preview} taking={own} blocked={!!pending && !preview} disabled={disabled}
            onChange={value => own ? setTakeover({id: pending!.operation_id, draft: value}) : setDraft(value)}
            onSave={() => perform('save')} onTake={() => perform('takeover')} onCancel={() => perform('cancel')}/>
        </div>
      </main>
    </>
  )
}
