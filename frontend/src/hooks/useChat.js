import { useEffect, useRef, useState } from 'react'
import { get, post, patch, del, streamChat } from '../api.js'

/* AI 对话：会话列表（置顶/重命名/删除） / 当前会话消息 / 发送流式消息 / 重新生成 / 草稿与待发图片接力 */
export default function useChat({ pid, settings, expertId, kbId }) {
  const [convs, setConvs] = useState([])
  const [cid, setCidState] = useState('')
  const [msgs, setMsgs] = useState([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [err, setErr] = useState('')
  const [info, setInfo] = useState('')
  const [imgs, setImgs] = useState([])
  const [sugLoading, setSugLoading] = useState(false)
  const boxRef = useRef(null)
  const sendingRef = useRef(false)
  const cidRef = useRef('')
  const listSeqRef = useRef(0)
  const cidMapRef = useRef((() => {
    try { return JSON.parse(localStorage.getItem('aistudio_cid_map') || '{}') || {} } catch (e) { return {} }
  })())

  const scopeKey = kbId ? ('kb:' + kbId) : ('proj:' + (pid || ''))
  const scopeRef = useRef(scopeKey)
  scopeRef.current = scopeKey

  const persistCidMap = () => {
    try { localStorage.setItem('aistudio_cid_map', JSON.stringify(cidMapRef.current)) } catch (e) {}
  }
  // 只把 cid 应用到指定 scope；仅当该 scope 仍是当前激活 scope 时才更新当前会话状态
  const applyCidForScope = (id, sk, remember) => {
    const val = id || ''
    if (remember) {
      if (val) cidMapRef.current[sk] = val
      else delete cidMapRef.current[sk]
      persistCidMap()
    }
    if (sk === scopeRef.current) {
      cidRef.current = val
      setCidState(val)
    }
  }

  const setCid = (id) => {
    applyCidForScope(id, scopeRef.current, true)
  }

  const kbRef = useRef(kbId || '')
  kbRef.current = kbId || ''
  const CONV_PAGE = 30
  const MSG_PAGE = 50
  const [convHasMore, setConvHasMore] = useState(false)
  const [convLoadingMore, setConvLoadingMore] = useState(false)
  const convCursorRef = useRef(null)
  const [msgHasMore, setMsgHasMore] = useState(false)
  const [msgLoadingMore, setMsgLoadingMore] = useState(false)
  const msgLoadingRef = useRef(false)
  const fetchConvs = async (kb, cursor, lim) => {
    if (!pid) return { items: [], has_more: false, next_cursor: null, total: 0 }
    const q = `kb_id=${encodeURIComponent(kb || '')}&limit=${lim || CONV_PAGE}` + (cursor ? `&cursor=${encodeURIComponent(cursor)}` : '')
    const r = await get(`/api/projects/${pid}/conversations?${q}`)
    if (Array.isArray(r)) return { items: r, has_more: false, next_cursor: null, total: r.length }
    return { items: Array.isArray(r && r.items) ? r.items : [], has_more: !!(r && r.has_more), next_cursor: (r && r.next_cursor) || null, total: (r && r.total) || 0 }
  }
  const loadConvs = async () => {
    if (!pid) return
    const callScope = scopeRef.current
    try {
      const lim = Math.min(200, Math.max(CONV_PAGE, convs.length || CONV_PAGE))
      const r = await fetchConvs(kbId || '', null, lim)
      if (scopeRef.current !== callScope) return
      setConvs(r.items)
      convCursorRef.current = r.next_cursor || null
      setConvHasMore(!!r.has_more)
    } catch (e) {}
  }
  const loadMoreConvs = async () => {
    if (!pid || convLoadingMore || !convHasMore) return
    setConvLoadingMore(true)
    try {
      const r = await fetchConvs(kbId || '', convCursorRef.current, CONV_PAGE)
      setConvs(prev => {
        const seen = new Set(prev.map(c => c.id))
        const add = r.items.filter(c => !seen.has(c.id))
        return add.length ? [...prev, ...add] : prev
      })
      convCursorRef.current = r.next_cursor || null
      setConvHasMore(!!r.has_more)
    } catch (e) {}
    setConvLoadingMore(false)
  }
  useEffect(() => {
    let alive = true
    const seq = ++listSeqRef.current
    const sk = scopeKey
    const kb = kbId || ''
    // 切换项目库/项目：立即同步切断旧会话与旧消息，杜绝异步加载窗口期携带旧 cid 发送
    cidRef.current = ''
    setCidState('')
    setMsgs([])
    setMsgHasMore(false)
    setConvs([])
    sendingRef.current = false
    setSending(false)
    ;(async () => {
      if (!pid) return
      try {
        const r = await fetchConvs(kb, null, CONV_PAGE)
        if (!alive || seq !== listSeqRef.current || scopeRef.current !== sk) return
        setConvs(r.items)
        convCursorRef.current = r.next_cursor || null
        setConvHasMore(!!r.has_more)
        // 优先回到该项目库上次激活的会话；没有则进入该库最近一条会话（均属当前项目库）
        const remembered = cidMapRef.current[sk]
        const chosen = (remembered && r.items.some(c => c.id === remembered)) ? remembered : (r.items[0] ? r.items[0].id : '')
        cidRef.current = chosen
        setCidState(chosen)
        if (chosen) cidMapRef.current[sk] = chosen
        persistCidMap()
      } catch (e) {}
    })()
    return () => { alive = false }
  }, [pid, kbId])
  const firstCidRef = useRef(true)
  useEffect(() => {
    let alive = true
    if (!cid) { if (!firstCidRef.current) setMsgs([]); firstCidRef.current = false; setMsgHasMore(false); return }
    firstCidRef.current = false
    if (sendingRef.current) return
    setMsgs([])
    setMsgHasMore(false)
    msgLoadingRef.current = false
    setMsgLoadingMore(false)
    get(`/api/conversations/${cid}/messages?limit=${MSG_PAGE}`).then(r => {
      if (!alive) return
      const rawList = Array.isArray(r) ? r : (r && r.items) || []
      const kbNow = kbRef.current || ''
      const list = rawList.filter(m => {
        if (m.role !== 'user') return true
        const mk = (m.meta && m.meta.kb_id) || ''
        return mk === kbNow
      })
      const more = !Array.isArray(r) && !!(r && r.has_more)
      setMsgs(list)
      setMsgHasMore(more)
      const last = [...(list || [])].reverse().find(m => m.role === 'assistant' && m.content)
      const cached = last && last.meta && Array.isArray(last.meta.suggestions) ? last.meta.suggestions : null
      if (last && !(cached && cached.length)) fetchSuggest(cid)
    }).catch(() => {})
    return () => { alive = false }
  }, [cid])
  /* 向上翻看更早的历史消息（每页 50 条） */
  const loadOlderMsgs = async () => {
    if (!cid || msgLoadingRef.current || !msgHasMore) return
    const first = msgs.find(m => m._rid != null)
    if (!first) { setMsgHasMore(false); return }
    msgLoadingRef.current = true
    setMsgLoadingMore(true)
    try {
      const r = await get(`/api/conversations/${cid}/messages?limit=${MSG_PAGE}&before=${first._rid}`)
      const items = Array.isArray(r) ? r : (r && r.items) || []
      setMsgs(prev => {
        const seen = new Set(prev.map(x => x._rid != null ? x._rid : x.id))
        const add = items.filter(x => !seen.has(x._rid != null ? x._rid : x.id))
        return add.length ? [...add, ...prev] : prev
      })
      setMsgHasMore(Array.isArray(r) ? false : !!(r && r.has_more))
    } catch (e) {}
    msgLoadingRef.current = false
    setMsgLoadingMore(false)
  }

  const newConv = async () => {
    const sk = scopeRef.current
    const c = await post(`/api/projects/${pid}/conversations`, { kb_id: kbId || '' })
    if (scopeRef.current !== sk) return
    await loadConvs()
    applyCidForScope(c.id, sk, true)
    setMsgs([]); setMsgHasMore(false); setErr(''); setInfo('')
  }
  const removeConv = async (c) => {
    await del('/api/conversations/' + c.id)
    if (cid === c.id) { setCid(''); setMsgs([]); setMsgHasMore(false) }
    await loadConvs()
  }
  const renameConv = async (c, title) => {
    const t = (title || '').trim()
    if (!t) return
    await patch('/api/conversations/' + encodeURIComponent(c.id), { title: t })
    await loadConvs()
  }
  const togglePinConv = async (c) => {
    await patch('/api/conversations/' + encodeURIComponent(c.id), { pinned: c.pinned ? 0 : 1 })
    await loadConvs()
  }

  /* AGENT 统一走「接口配置 → AGENT 模式通用接口」（仅 API 模型）；不再使用旧的本机模型覆盖 */
  const agentOv = () => {
    try { localStorage.removeItem('aistudio_agent_model') } catch (e) {}
    return {}
  }

  /* 对话页的「专家 / 项目库」选择：随请求一起发给后端 */
  const pickRef = useRef({ expertId: expertId || '', kbId: kbId || '' })
  pickRef.current = { expertId: expertId || '', kbId: kbId || '' }
  const pickOv = () => {
    const o = {}
    if (pickRef.current.expertId) o.expert_id = pickRef.current.expertId
    if (pickRef.current.kbId) o.kb_id = pickRef.current.kbId
    return o
  }

  /* 根据当前对话自动生成 3 条后续推荐（后端缓存到助手消息 meta） */
  const fetchSuggest = async (convId, skArg) => {
    if (!convId) return
    const sk = skArg || scopeRef.current
    setSugLoading(true)
    try {
      const r = await post('/api/chat/suggest', { conversation_id: convId, ...agentOv() })
      const list = (r && Array.isArray(r.suggestions)) ? r.suggestions.filter(Boolean).slice(0, 3) : []
      if (list.length && cidRef.current === convId && scopeRef.current === sk) {
        setMsgs(m => {
          let idx = -1
          for (let i = m.length - 1; i >= 0; i--) { if (m[i].role === 'assistant' && m[i].content) { idx = i; break } }
          if (idx < 0) return m
          const c = [...m]
          c[idx] = { ...c[idx], suggestions: list, meta: { ...(c[idx].meta || {}), suggestions: list } }
          return c
        })
      }
    } catch (e) {}
    setSugLoading(false)
  }

  const finishStream = (ev, d, targetScope) => {
    const ts = targetScope || scopeRef.current
    const isCur = scopeRef.current === ts
    if (ev === 'start' && d.conversation_id) {
      // 会话 id 记录到发起时的作用域；只有用户仍停留在该作用域时才切换当前激活会话
      applyCidForScope(d.conversation_id, ts, true)
    }
    if (!isCur) return
    if (ev === 'delta') setMsgs(m => { const c = [...m]; const last = c[c.length - 1]; if (!last || last.role !== 'assistant') return m; c[c.length - 1] = { ...last, content: last.content + d.text }; return c })
    if (ev === 'reasoning') setMsgs(m => { const c = [...m]; const last = c[c.length - 1]; if (!last || last.role !== 'assistant') return m; c[c.length - 1] = { ...last, _reasoning: (last._reasoning || '') + (d.text || '') }; return c })
    if (ev === 'error') setErr(d.message)
    if (ev === 'info') setInfo(d.message)
  }

  const send = async (textArg, quoteArg, imagesArg) => {
    const fromArg = typeof textArg === 'string'
    const text = (fromArg ? textArg : input).trim()
    if (!text || sendingRef.current) return
    const sendScope = scopeRef.current
    const sendPid = pid
    const sendKb = kbId || ''
    const sendExpert = expertId || ''
    const sendCid = cidRef.current || undefined
    const pickSnapshot = {}
    if (sendExpert) pickSnapshot.expert_id = sendExpert
    if (sendKb) pickSnapshot.kb_id = sendKb
    setErr(''); setInfo(''); if (!fromArg) setInput(''); setSending(true)
    const sendImgs = Array.isArray(imagesArg) ? imagesArg : imgs
    const quote = (quoteArg && quoteArg.content ? String(quoteArg.content) : '').trim()
    setImgs([])
    setMsgs(m => [...m, { role: 'user', content: text, _tmp: true, meta: { quote: quote || undefined, kb_id: sendKb } }, { role: 'assistant', content: '', _reasoning: '', _stream: true }])
    sendingRef.current = true
    try {
      await streamChat({ project_id: sendPid, conversation_id: sendCid, content: text, quote: quote || undefined, images: sendImgs.length ? sendImgs : undefined, ...agentOv(), ...pickSnapshot }, (ev, d) => finishStream(ev, d, sendScope))
    } catch (e) { if (scopeRef.current === sendScope) setErr(e.message) }
    if (scopeRef.current !== sendScope) { sendingRef.current = false; return }
    sendingRef.current = false
    setMsgs(m => m.map(x => x._stream ? { ...x, _stream: false } : x))
    setSending(false)
    loadConvs()
    if (cidRef.current) fetchSuggest(cidRef.current, sendScope)
  }

  /* 重新生成最后一条回复：保留到最后一个用户消息，清掉其后的助手回复再请求 */
  const regen = async (target) => {
    const regCid = cidRef.current
    if (sendingRef.current || !regCid) return
    const regScope = scopeRef.current
    const list = msgs
    // 指定某条助手消息重新生成：保留到它前面的用户消息，之后的回复全部重来
    let cut = list.length - 1
    let fromId = ''
    if (target && target.role === 'assistant') {
      const ti = list.findIndex(x => x === target || (target.id && x.id === target.id))
      if (ti >= 0) { cut = ti; fromId = target.id || '' }
    }
    let u = -1
    for (let i = cut; i >= 0; i--) { if (list[i].role === 'user') { u = i; break } }
    if (u < 0) return
    const userMsg = list[u]
    setErr(''); setInfo(''); setSending(true)
    setMsgs([...list.slice(0, u + 1), { role: 'assistant', content: '', _reasoning: '', _stream: true }])
    sendingRef.current = true
    try {
      await streamChat({ project_id: pid, conversation_id: regCid, content: userMsg.content || '重新生成', regenerate: true, from_message_id: fromId || undefined, ...agentOv(), ...pickOv() }, (ev, d) => finishStream(ev, d, regScope))
    } catch (e) { if (scopeRef.current === regScope) setErr(e.message) }
    if (scopeRef.current !== regScope) return
    sendingRef.current = false
    setMsgs(m => m.map(x => x._stream ? { ...x, _stream: false } : x))
    setSending(false)
    loadConvs()
    if (cidRef.current) fetchSuggest(cidRef.current, regScope)
  }

  /* 删除单条消息（不影响整个会话）；本地临时消息先回源查 id */
  const removeMsg = async (m) => {
    let id = m.id
    let list = null
    if (!id && cid) {
      list = await get(`/api/conversations/${cid}/messages`)
      const cand = [...(list || [])].reverse().find(x => x.role === m.role && (x.content || '') === (m.content || ''))
      if (cand) id = cand.id
    }
    if (!id) return false
    await del('/api/messages/' + encodeURIComponent(id))
    if (list) setMsgs(list.filter(x => x.id !== id))
    else setMsgs(m0 => m0.filter(x => x.id !== m.id))
    return true
  }

  /* 生成任务卡片消息（图片/视频/音乐/音频模式） */
  const addTaskMsg = async (payload) => {
    const r = await post('/api/chat/task', { ...payload, kb_id: pickRef.current.kbId || '' })
    if (r && r.conversation_id) {
      if (!cid) setCid(r.conversation_id)
      else setMsgs(await get('/api/conversations/' + r.conversation_id + '/messages'))
    }
    await loadConvs()
    return r
  }

  return { convs, cid, setCid, msgs, input, setInput, sending, sugLoading, fetchSuggest, err, info, imgs, setImgs, boxRef, newConv, removeConv, renameConv, togglePinConv, send, regen, removeMsg, addTaskMsg, settings, convHasMore, convLoadingMore, loadMoreConvs, msgHasMore, msgLoadingMore, loadOlderMsgs }
}
