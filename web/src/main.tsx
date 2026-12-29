import { createRoot } from 'react-dom/client'
import { Checklist } from './workspace/Checklist'
import { useWorkspace } from './workspace/useWorkspace'
import './styles.css'

function App() {
  const { snapshot, error, ...workspace } = useWorkspace()
  return <>
    {error && <div className="notice" role="alert">{error}<button onClick={workspace.refresh}>重新读取</button></div>}
    {snapshot ? <Checklist key={snapshot.user} state={snapshot} {...workspace}/> :
      !error && <p className="empty">正在读取清单…</p>}
  </>
}

createRoot(document.getElementById('root')!).render(<App/>)
