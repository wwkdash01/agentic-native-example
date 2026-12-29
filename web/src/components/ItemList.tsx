import { ClipboardList, ListChecks } from 'lucide-react'
import type { Item } from '../workspace/api'

export function ItemList({ items, current }: { items: Item[]; current?: string }) {
  return (
    <section className="panel items">
      <h2><ListChecks />我的条目 <span className="count">{items.length}</span></h2>
      {items.length === 0 ? (
        <div className="empty"><ClipboardList /><p>清单还是空的</p><span>手动填写或让 Agent 创建第一条记录。</span></div>
      ) : (
        <ul>{items.map(item => (
          <li key={item.id} className={current === item.operation_id ? 'changed' : ''}>
            <div><strong>{item.title}</strong>{current === item.operation_id && <small>已核实</small>}</div>
            {item.note && <p>{item.note}</p>}
            <details><summary>记录信息</summary>
              <span>记录 ID <code>{item.id}</code></span>
              <span>操作号 <code>{item.operation_id}</code></span>
            </details>
          </li>
        ))}</ul>
      )}
    </section>
  )
}
