import React, { useEffect, useState } from 'react'
import ChatRoom from '../components/ChatRoom.jsx'
import useChat from '../hooks/useChat.js'
import useHome from '../hooks/useHome.js'
import { get } from '../api.js'
import { toast } from '../ui.js'

const readLs = (k) => { try { return localStorage.getItem(k) || '' } catch (e) { return '' } }
const writeLs = (k, v) => { try { if (v) localStorage.setItem(k, v); else localStorage.removeItem(k) } catch (e) {} }

export default function Chat(P) {
  const { pid, settings, ensureProject, now } = P
  const [experts, setExperts] = useState([])
  const [expertId, setExpertId] = useState(() => readLs('aistudio_chat_expert'))
  const [kbs, setKbs] = useState([])
  const [kbId, setKbId] = useState(() => readLs('aistudio_chat_kb'))
  const [projects, setProjects] = useState([])

  const loadExperts = async () => {
    try {
      const list = (await get('/api/experts')) || []
      setExperts(list)
      setExpertId(id => {
        if (id && !list.some(e => e.id === id)) { writeLs('aistudio_chat_expert', ''); return '' }
        return id
      })
    } catch (e) {}
  }
  const loadKbs = async () => {
    try {
      const raw = (await get('/api/kb')) || []
      // 当前项目联动的项目库排前面，其余保持原顺序
      const list = raw.slice().sort((a, b) => {
        const ap = (a.project_id && a.project_id === pid) ? 0 : 1
        const bp = (b.project_id && b.project_id === pid) ? 0 : 1
        return ap - bp
      })
      setKbs(list)
      setKbId(id => {
        // 项目库与项目解耦：可自由选择任意项目库，只清理已不存在的库
        const cur = list.find(k => k.id === id)
        if (id && !cur) { writeLs('aistudio_chat_kb', ''); return '' }
        return id
      })
    } catch (e) {}
  }
  useEffect(() => { loadExperts(); loadKbs(); get('/api/projects').then(r => setProjects(Array.isArray(r) ? r : [])).catch(() => {}) }, [pid])

  const pickExpert = (id) => { setExpertId(id || ''); writeLs('aistudio_chat_expert', id || '') }
  const pickKb = (id) => {
    const v = id || ''
    if (v !== kbId) {
      toast(v ? '已切换项目库，后续对话将不再使用切换前的上下文' : '已关闭项目库，后续对话将不再使用切换前的上下文')
    }
    setKbId(v); writeLs('aistudio_chat_kb', v)
  }

  // 有效项目：选中项目库且该库有真实存在的所属项目时，所有素材/生成/剧本操作都归属该项目，否则归属当前项目
  const curKb = kbs.find(k => k.id === kbId) || null
  // 选库时严格只用该库归属项目（库无有效项目则为空，不回落借用全局项目）；未选库时归属当前项目用于记录与手动 @ 候选
  const effectivePid = curKb
    ? ((curKb.project_id && (!projects.length || projects.some(p => p.id === curKb.project_id))) ? curKb.project_id : '')
    : pid
  const chatEnsureProject = async () => effectivePid || await ensureProject()
  const chat = useChat({ pid: effectivePid, settings, expertId, kbId })
  const home = useHome({ pid: effectivePid, settings, ensureProject: chatEnsureProject, now, strictPid: true })
  if (!pid) return <div className="page"><div className="empty-tip">先在左侧新建或选择一个项目</div></div>
  return (
    <ChatRoom {...chat} pid={effectivePid} home={home} chatPickers={{
      experts, expertId, kbs, kbId, curPid: pid, kbScopePid: effectivePid, pickExpert, pickKb, refreshExperts: loadExperts, refreshKbs: loadKbs,
    }} />
  )
}
