import { Hand, PencilLine, Save, Check } from 'lucide-react'
import type { Draft, Operation } from '../workspace/api'

type Props = {
  draft: Draft
  preview: Operation | null
  taking: boolean
  blocked: boolean
  disabled: boolean
  onChange: (draft: Draft) => void
  onSave: () => void
  onTake: () => void
  onCancel: () => void
}

export function Editor({ draft, preview, taking, blocked, disabled, onChange, onSave, onTake, onCancel }: Props) {
  const locked = !!preview && !taking
  const label = taking ? '接管编辑' : locked ? '确认新条目' : '新建条目'
  return (
    <section className="panel editor">
      <h2><PencilLine/>{label}</h2>
      <form onSubmit={event => { event.preventDefault(); if (!disabled && !blocked) onSave() }}>
        {preview && <div className="preview">
          <strong>{taking ? '已由本窗口接管' : 'Agent 建议新增 1 条记录'}</strong>
          <p>{taking ? '已填内容保留，修改后由你保存。' : '核对以下内容，确认前不会写入清单。'}</p>
          <small>操作号 <code>{preview.operation_id}</code> · 版本 {preview.version}</small>
        </div>}
        <label htmlFor="title">标题 <span>必填</span></label>
        <input id="title" maxLength={120} value={draft.title} required readOnly={locked} disabled={disabled}
          placeholder="输入条目标题" onChange={e => onChange({ ...draft, title: e.target.value })}/>
        <label htmlFor="note">备注 <span>选填</span></label>
        <textarea id="note" maxLength={500} value={draft.note} readOnly={locked} disabled={disabled}
          rows={4} placeholder="补充相关信息" onChange={e => onChange({ ...draft, note: e.target.value })}/>
        <div className="buttons">
          <button className="primary" type="submit" disabled={disabled || blocked || !draft.title.trim()}>
            {locked ? <Check/> : <Save/>}{locked ? '确认创建' : '保存'}
          </button>
          {locked && <button type="button" onClick={onTake} disabled={disabled}><Hand/>接管编辑</button>}
          {preview && <button type="button" className="text" disabled={disabled} onClick={onCancel}>取消代办</button>}
          {!preview && <button type="button" className="text" disabled={disabled || (!draft.title && !draft.note)}
            onClick={() => onChange({ title: '', note: '' })}>清空</button>}
        </div>
      </form>
    </section>
  )
}
