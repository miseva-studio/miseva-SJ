import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import NovelDoctorPanel from '../components/NovelDoctorPanel.jsx'
import { get, post, patch, del } from '../api.js'
import { uiConfirm, uiAlert, uiTypeConfirm, toast } from '../ui.js'
import '../novelSystem.css'

/* ---------------- 工具函数 ---------------- */
const fmtW = (n) => (n >= 10000 ? (n / 10000).toFixed(1) + '万字' : (n || 0) + '字')
const fmtTime = (t) => { if (!t) return ''; const d = new Date(t * 1000); return `${d.getMonth() + 1}-${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }

function fileToB64(file) {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result || '').split(',')[1] || '')
    r.onerror = () => reject(r.error || new Error('文件读取失败'))
    r.readAsDataURL(file)
  })
}

async function downloadFile(url) {
  const h = {}
  try { const t = localStorage.getItem('miseva_auth_token'); if (t) h['Authorization'] = 'Bearer ' + t } catch (e) {}
  const r = await fetch(url, { credentials: 'same-origin', headers: h })
  if (!r.ok) {
    let m = '下载失败（' + r.status + '）'
    try { const j = await r.json(); m = j.detail || m } catch (e) {}
    throw new Error(m)
  }
  const blob = await r.blob()
  let name = 'export.md'
  const cd = r.headers.get('Content-Disposition') || ''
  const m = cd.match(/filename\*=UTF-8''([^;]+)/i)
  if (m) { try { name = decodeURIComponent(m[1]) } catch (e) {} }
  const u = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = u; a.download = name
  document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(u), 2000)
}

async function streamNovelChat(bid, body, onEvent, signal) {
  const h = { 'Content-Type': 'application/json' }
  try { const t = localStorage.getItem('miseva_auth_token'); if (t) h['Authorization'] = 'Bearer ' + t } catch (e) {}
  const r = await fetch(`/api/novel/books/${encodeURIComponent(bid)}/chat`, { method: 'POST', credentials: 'same-origin', headers: h, body: JSON.stringify(body), signal })
  if (!r.ok) {
    let m = '请求失败（' + r.status + '）'
    try { const j = await r.json(); m = j.detail || m } catch (e) {}
    throw new Error(m)
  }
  const reader = r.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let idx
    while ((idx = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2)
      let ev = 'message', data = ''
      for (const line of chunk.split('\n')) {
        if (line.startsWith('event:')) ev = line.slice(6).trim()
        else if (line.startsWith('data:')) data += line.slice(5).trim()
      }
      try { onEvent(ev, data ? JSON.parse(data) : {}) } catch (e) {}
    }
  }
}

/* 从 AI 回复提取标题与纯正文（兼容首行「第N集 标题」或「# 标题」） */
function extractChapterFromText(text, defaultTitle) {
  let t = String(text || '').trim()
  t = t.replace(/^```(?:markdown|md|text)?\s*/i, '').replace(/\s*```$/, '').trim()
  const lines = t.split('\n')
  const first = (lines[0] || '').trim()
  let title = ''
  let bodyStart = 0
  const m1 = first.match(/^(?:#{1,4}\s*)?(?:【)?(第\s*[0-9一二三四五六七八九十百千万两]+\s*[集章回][^。\n]{0,30})/)
  const m2 = first.match(/^#{1,4}\s+(.{2,40})$/)
  if (m1 && lines.length > 2) { title = m1[1].trim(); bodyStart = 1 }
  else if (m2) { title = m2[1].trim(); bodyStart = 1 }
  const body = lines.slice(bodyStart).join('\n').trim()
  return { title: title || (defaultTitle || '新一集') + ' · 续写', content: body || t }
}

/* ---------------- 通用弹窗外壳 ---------------- */
function Modal({ title, sub, children, onClose, wide, footer }) {
  return (
    <div className="nvs-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className={'nvs-modal' + (wide ? ' wide' : '')} onMouseDown={(e) => e.stopPropagation()}>
        <div className="nvs-modal-h">
          <div><div className="nvs-modal-t">{title}</div>{sub && <div className="nvs-modal-s">{sub}</div>}</div>
          <button type="button" className="nvs-icon-btn" onClick={onClose} title="关闭">✕</button>
        </div>
        <div className="nvs-modal-b">{children}</div>
        {footer && <div className="nvs-modal-f">{footer}</div>}
      </div>
    </div>
  )
}

/* ---------------- 新建 / 书籍设定弹窗 ---------------- */

/* ---------------- 小说 ⇄ 剧本关联询问与双向扩充同步 ---------------- */
function _normBookCmp(t) {
  return String(t || '').toLowerCase().replace(/[《》〈〉「」『』\[\]（）()【】\s·・:：,，.。!！?？—－_-]/g, '').replace(/^第\d+集/, '')
}

function LinkDecisionPanel({ bookTitle, projs, busy, pickedPid, setPickedPid, onLink, onIndependent, onBack }) {
  const tKey = _normBookCmp(bookTitle)
  const sameProj = (projs || []).find(p => _normBookCmp(p.name) === tKey)
  const sorted = useMemo(() => {
    const arr = (projs || []).slice()
    arr.sort((a, b) => {
      const as = _normBookCmp(a.name) === tKey ? 1 : 0
      const bs = _normBookCmp(b.name) === tKey ? 1 : 0
      if (as !== bs) return bs - as
      return (b.script_count || 0) - (a.script_count || 0)
    })
    return arr
  }, [projs, tKey])
  return (
    <div className="nls-panel" data-testid="novel-link-decision">
      <div className="nls-panel-head">
        <span className="nls-ic">🔗</span>
        <div>
          <b>检测到系统中已有剧本项目，是否关联到某某剧本？</b>
          <p>关联后将与所选剧本项目<b>共用同一个项目、同一个项目库</b>（不再另建承载项目）；小说正文自动归档在该项目目录下新建的<b>「小说」文件夹</b>中。</p>
        </div>
      </div>
      {sameProj && <div className="nls-same-hit">⭐ 检测到同名剧本项目：<b>《{sameProj.name}》</b>（现有 {sameProj.script_count} 集剧本），已为你置顶推荐。</div>}
      <label className="nvs-lb">选择要关联的剧本 / 项目</label>
      <select className="nvs-in" data-testid="novel-link-select" value={pickedPid} onChange={e => setPickedPid(e.target.value)}>
        {sorted.map(p => <option key={p.id} value={p.id}>《{p.name}》（{p.script_count} 集剧本）{_normBookCmp(p.name) === tKey ? ' · 同名推荐' : ''}</option>)}
      </select>
      <div className="nls-rule-grid">
        <div className="nls-rule-item"><b>🔗 选择「是，关联」</b><span>共用该项目与项目库；小说 X 集、剧本 Y 集不一致时，可一集一集按多的一方补齐少的一方（小说多了按原文逐集转剧本，剧本多了按剧本逐集补小说正文）。</span></div>
        <div className="nls-rule-item"><b>📖 选择「不关联」</b><span>独立另建项目与项目库，但<b>书名不得与已有剧本项目重名</b>；若当前书名重名，需返回修改名称。</span></div>
      </div>
      <div className="nls-actions">
        <button type="button" data-testid="novel-link-confirm" className="nvs-btn primary" disabled={busy || !pickedPid} onClick={() => onLink(pickedPid)}>是，关联到该项目</button>
        <button type="button" data-testid="novel-link-independent" className="nvs-btn" disabled={busy} onClick={onIndependent}>不关联，独立建项目</button>
        <button type="button" className="nvs-btn ghost" disabled={busy} onClick={onBack}>返回修改名称</button>
      </div>
    </div>
  )
}

function LinkSyncBar({ book, onRefreshBook, onOpenLinkModal }) {
  const [st, setSt] = useState(null)
  const [busy, setBusy] = useState(false)
  const [prog, setProg] = useState(null)
  const [unlinking, setUnlinking] = useState(false)
  const linked = !!(book?.linked_script?.linked)
  const load = useCallback(async () => {
    if (!book?.id) return
    try { setSt(await get(`/api/novel/books/${book.id}/link-sync/status`)) } catch (e) { setSt(null) }
  }, [book?.id])
  useEffect(() => { setProg(null); load() }, [load, book?.chapter_count, book?.linked_script?.project_id])

  const runBatch = async (kind) => {
    if (busy || !st) return
    const toMake = kind === 'script' ? (st.to_make_scripts || []) : (st.to_make_chapters || [])
    if (!toMake.length) return
    setBusy(true)
    const logs = []
    let okN = 0, failN = 0
    setProg({ kind, idx: 0, total: toMake.length, logs })
    for (let i = 0; i < toMake.length; i++) {
      const ep = toMake[i]
      setProg({ kind, idx: i, total: toMake.length, logs: logs.slice(-8) })
      try {
        await post(`/api/novel/books/${book.id}/link-sync/${kind === 'script' ? 'script-from-chapter' : 'chapter-from-script'}`, { ep_no: ep })
        okN++
        logs.push({ ok: true, text: `第${ep}集已完成` })
      } catch (e) {
        failN++
        const msg = String(e.message || e)
        logs.push({ ok: false, text: `第${ep}集失败：${msg}` })
        if (/AGENT|接口|401|鉴权|未设置|Invalid/.test(msg)) {
          logs.push({ ok: false, text: '检测到模型接口未配置或鉴权失败，已提前停止批量任务，请先在「服务与接口」配置可用模型后重试。' })
          setProg({ kind, idx: i + 1, total: toMake.length, logs: logs.slice(-8) })
          break
        }
      }
      setProg({ kind, idx: i + 1, total: toMake.length, logs: logs.slice(-8) })
    }
    setProg(p => (p ? { ...p, logs } : p))
    await load()
    await onRefreshBook()
    setBusy(false)
    toast(`同步结束：成功 ${okN} 集${failN ? `，失败 ${failN} 集` : ''}`)
  }

  const doUnlink = async () => {
    if (unlinking || busy) return
    if (!(await uiConfirm(`确定解除小说《${book.title}》与剧本项目《${st?.project_name || ''}》的关联吗？\n只会解除关联并清理项目库「小说」文件夹中的关联归档，不会删除源剧本项目的任何内容。`, '解除关联', '再想想'))) return
    setUnlinking(true)
    try {
      await post(`/api/novel/books/${book.id}/unlink-script`)
      setProg(null); setSt(null)
      await onRefreshBook()
      toast('已解除关联')
    } catch (e) { uiAlert('解除关联失败：' + (e.message || e)) }
    setUnlinking(false)
  }

  if (!linked) {
    return (
      <div className="nls-bar unlinked" data-testid="novel-link-sync-bar">
        <span className="nls-dot"></span>
        <span className="nls-txt">未关联剧本项目 · 关联后可与已有剧本共用同一项目和项目库，并双向逐集补齐</span>
        <button type="button" className="nvs-btn xs" onClick={onOpenLinkModal}>🔗 关联已有剧本项目</button>
      </div>
    )
  }
  return (
    <div className="nls-bar linked" data-testid="novel-link-sync-bar">
      <div className="nls-main">
        <span className="nls-badge">🔗 已关联剧本项目</span>
        <b className="nls-pname">《{st?.project_name || book.linked_script?.project_name || ''}》</b>
        <span className="nls-cnt">小说已写正文 <b>{st?.novel_written_count ?? 0}</b> 集 · 剧本项目现有 <b>{st?.project_script_count ?? 0}</b> 集</span>
        <div className="nls-btns">
          <button type="button" data-testid="nls-make-scripts-btn" className="nvs-btn xs primary" disabled={busy || !st || !(st.to_make_scripts || []).length}
            onClick={() => runBatch('script')} title="把多出来的小说集按原文一集一集转换成剧本，写入关联剧本项目">
            🎬 按小说补齐剧本{st && st.to_make_scripts?.length ? `（缺 ${st.to_make_scripts.length} 集）` : '（已齐）'}
          </button>
          <button type="button" data-testid="nls-make-chapters-btn" className="nvs-btn xs" disabled={busy || !st || !(st.to_make_chapters || []).length}
            onClick={() => runBatch('chapter')} title="把多出来的剧本集一集一集整理为小说正文，写入小说对应集">
            📖 按剧本补齐小说{st && st.to_make_chapters?.length ? `（缺 ${st.to_make_chapters.length} 集）` : '（已齐）'}
          </button>
          <button type="button" className="nvs-btn xs ghost" disabled={busy} onClick={load} title="重新检查两边集数">刷新进度</button>
          <button type="button" className="nvs-btn xs danger" disabled={busy || unlinking} onClick={doUnlink}>{unlinking ? '解除中…' : '解除关联'}</button>
        </div>
      </div>
      {prog && (
        <div className="nls-prog" data-testid="nls-progress">
          <div className="nls-p-bar"><i style={{ width: `${Math.round((prog.idx / Math.max(1, prog.total)) * 100)}%` }} /></div>
          <div className="nls-p-meta">正在逐集{prog.kind === 'script' ? '按小说原文转换剧本' : '按剧本整理小说正文'}：{prog.idx} / {prog.total}（完成后自动刷新两边集数）</div>
          <div className="nls-p-logs">{prog.logs.map((l, i) => <div key={i} className={l.ok ? 'ok' : 'err'}>{l.text}</div>)}</div>
        </div>
      )}
    </div>
  )
}

function BookFormModal({ book, onClose, onSaved }) {
  const isNew = !book
  const [tab, setTab] = useState('base')
  const [f, setF] = useState({
    title: book?.title || '', author: book?.author || '', md_step: book?.md_step || 10, vol_step: book?.vol_step || 50,
    style: book?.style || '', synopsis: book?.synopsis || '', outline: book?.outline || '', characters: book?.characters || '',
    mode: book?.mode || 'novel',
  })
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  // 关联锁定：新建关联后 locked 为 true，点「取消剧本关联」本地解锁，保存或立即生效
  const [linkedProjName, setLinkedProjName] = useState(book?.linked_script?.linked ? (book.linked_script.project_name || '外部剧本') : '')
  const [isLocked, setIsLocked] = useState(!!book?.linked_script?.linked)
  const [unlinking, setUnlinking] = useState(false)
  // 新建同名剧本冲突并入确认
  const [conflicts, setConflicts] = useState(null)
  const [pickedConflictPid, setPickedConflictPid] = useState('')
  const [linkCands, setLinkCands] = useState(null)
  const [pickedLinkPid, setPickedLinkPid] = useState('')
  const set = (k, v) => setF(s => ({ ...s, [k]: v }))

  const doUnlink = async () => {
    if (unlinking) return
    if (!(await uiConfirm(`确定取消与剧本《${linkedProjName}》的关联吗？\n取消后：简介、大纲、人物、文风立即恢复可自行编辑（现有文字保留供你修改）；项目库中自动同步的外部剧本/分镜镜像将解除，原剧本项目不受影响。`, '取消关联', '再想想'))) return
    setUnlinking(true); setErr('')
    try {
      const r = await post('/api/novel/books/' + book.id + '/unlink-script')
      const nb = r.book
      setLinkedProjName(''); setIsLocked(false)
      setF(s => ({ ...s, synopsis: nb.synopsis || '', style: nb.style || '', outline: nb.outline || '', characters: nb.characters || '' }))
      setTab('story')
      setErr('')
      onSaved(nb, false, true) // 立即刷新父级 book，但不关闭弹窗（由 onSaved 判断 keepOpen）
    } catch (e) { setErr(e.message || '取消关联失败') }
    setUnlinking(false)
  }

  const submit = async (linkSpid = '') => {
    if (!f.title.trim()) { setErr('请填写小说名称'); return }
    if (isNew && linkSpid === '' && !linkCands) {
      try {
        const arr = await get('/api/novel/linkable-projects')
        if (arr && arr.length) {
          const sorted = arr.slice().sort((a, b) => (b.script_count || 0) - (a.script_count || 0))
          const tKey = _normBookCmp(f.title.trim())
          const sameHit = sorted.find(p => _normBookCmp(p.name) === tKey) || sorted.find(p => tKey && (_normBookCmp(p.name).includes(tKey) || tKey.includes(_normBookCmp(p.name))))
          setPickedLinkPid((sameHit || sorted[0]).id)
          setLinkCands(sorted)
          return
        }
      } catch (e) {}
    }
    setBusy(true); setErr('')
    try {
      const payload = { ...f }
      if (isLocked && linkedProjName && linkedProjName !== '外部剧本') payload.title = linkedProjName
      if (linkSpid && linkSpid !== '__independent__') payload.link_spid = linkSpid
      const d = isNew ? await post('/api/novel/books', payload) : await patch('/api/novel/books/' + book.id, payload)
      onSaved(d, isNew)
    } catch (e) { setLinkCands(null); setErr(e.message || '保存失败'); setBusy(false) }
  }

  const chooseIndependentCreate = () => {
    const tKey = _normBookCmp(f.title.trim())
    const hit = (linkCands || []).find(p => _normBookCmp(p.name) === tKey)
    if (hit) {
      setErr(`小说名称与已有剧本项目《${hit.name}》一样。选择不关联时请换一个不同的书名（名字不得一样），或选择关联该项目。`)
      return
    }
    setLinkCands(null)
    submit('__independent__')
  }

  return (
    <Modal title={isNew ? '新建一本小说' : '书籍资料与归档设定'} sub={isNew ? '可关联已有剧本共用项目库（小说归档到其「小说」文件夹），或独立新建专属项目库' : (isLocked ? '已关联剧本：设定以剧本为准；取消关联后可自行修改' : '修改后保存，项目库中的 Markdown 与设定文件会自动同步')} onClose={onClose} wide
      footer={<>
        <div className="nvs-err">{err}</div>
        <div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>取消</button>
        {!linkCands && !conflicts && <button type="button" className="nvs-btn primary" disabled={busy} onClick={() => submit('')}>{busy ? '保存中…' : (isNew ? '创建小说' : '保存修改')}</button>}</div>
      </>}>
      {linkCands ? (
        <LinkDecisionPanel bookTitle={f.title.trim()} projs={linkCands} busy={busy} pickedPid={pickedLinkPid} setPickedPid={setPickedLinkPid}
          onLink={(pid) => submit(pid)} onIndependent={chooseIndependentCreate} onBack={() => { setLinkCands(null); setErr('') }} />
      ) : conflicts ? (
        <div className="nvs-merge-panel">
          <div className="nvs-merge-ic">🔔</div>
          <h3>检测到同名剧本，是否并入关联？</h3>
          <p>系统中已经存在名为「<b>{f.title.trim()}</b>」的剧本项目，与你要新建的小说同名。你可以将它并入关联，两本共用项目库，不改动原剧本分毫。</p>
          {conflicts.length > 1 && (
            <label className="nvs-lb">选择要并入的同名剧本项目
              <select className="nvs-in" value={pickedConflictPid} onChange={e => setPickedConflictPid(e.target.value)}>
                {conflicts.map(c => <option key={c.project_id} value={c.project_id}>{c.project_name}（{c.script_count} 集剧本）</option>)}
              </select>
            </label>
          )}
          {conflicts.length === 1 && <div className="nvs-merge-one">同名剧本项目：《{conflicts[0].project_name}》 · 共 {conflicts[0].script_count} 集剧本</div>}
          <div className="nvs-merge-actions">
            <button type="button" className="nvs-btn primary" disabled={busy} onClick={() => submit(pickedConflictPid || conflicts[0].project_id)}>
              🔗 并入关联同名剧本（共用项目库）
            </button>
            <button type="button" className="nvs-btn" disabled={busy} onClick={() => { const p = pickedConflictPid; setConflicts([]); submit('') }}>
              📖 不并入，作为独立新书创建
            </button>
            <button type="button" className="nvs-btn ghost" onClick={() => setConflicts(null)}>返回改名</button>
          </div>
        </div>
      ) : (
      <>
      <div className="nvs-seg small">
        <button type="button" className={'nvs-seg-btn' + (tab === 'base' ? ' active' : '')} onClick={() => setTab('base')}>基础与归档规则</button>
        <button type="button" className={'nvs-seg-btn' + (tab === 'story' ? ' active' : '')} onClick={() => setTab('story')}>简介 · 大纲 · 人物 · 文风{isLocked ? ' 🔒' : ''}</button>
      </div>
      {tab === 'base' ? (
        <div className="nvs-form">
          <div className="nvs-f-row2">
            <label className="nvs-lb">小说名称 {isLocked ? <span style={{ fontSize: 11, opacity: .7, marginLeft: 6 }}>🔒 已关联剧本，名称自动与剧本一致</span> : <em>*</em>}
              <input className="nvs-in" value={isLocked && linkedProjName && linkedProjName !== '外部剧本' ? linkedProjName : f.title} onChange={e => set('title', e.target.value)} placeholder="例如：雨夜藏锋" maxLength={60} disabled={isLocked} style={isLocked ? { opacity: .78, cursor: 'not-allowed' } : undefined} />
            </label>
            <label className="nvs-lb">作者署名<input className="nvs-in" value={f.author} onChange={e => set('author', e.target.value)} placeholder="选填，导出全本时显示" maxLength={40} /></label>
          </div>
          <div className="nvs-f-row2">
            <label className="nvs-lb">项目库每个 MD 文件包含几集
              <div className="nvs-num-in"><input type="number" min="1" max="200" className="nvs-in" value={f.md_step} onChange={e => set('md_step', Math.max(1, Math.min(200, Number(e.target.value) || 1)))} /><span>集 / 个文件</span></div>
            </label>
            <label className="nvs-lb">目录与导出每卷多少集
              <div className="nvs-num-in"><input type="number" min="2" max="1000" className="nvs-in" value={f.vol_step} onChange={e => set('vol_step', Math.max(2, Math.min(1000, Number(e.target.value) || 2)))} /><span>集 / 卷</span></div>
            </label>
          </div>
          <div className="nvs-tipbox">
            <b>📁 自动归档说明</b>
            <p>例如填「5」：第 1~5 集自动合成一个 <code>.md</code> 文件放进项目库的「小说」文件夹。之后把 5 改成 10，项目库里的旧文件会自动重新合并成每 10 集一个文件，多余旧文件自动清理。</p>
          </div>
          {isNew && (
            <div className="nvs-lb">初始创作模式
              <div className="nvs-mode-pick">
                <div className={'nvs-mode-card' + (f.mode === 'novel' ? ' active' : '')} onClick={() => set('mode', 'novel')}>
                  <b>✒️ 纯小说模式</b><span>只写小说，归档到项目库，其他功能看不到也引用不到</span>
                </div>
                <div className={'nvs-mode-card' + (f.mode === 'drama' ? ' active' : '')} onClick={() => set('mode', 'drama')}>
                  <b>🎬 剧本模式</b><span>开放小说名字与内容供外部引用，未转剧本时可一键转换</span>
                </div>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="nvs-form">
          {isLocked && (
            <div className="nvs-lock-banner">
              <div className="nvs-lock-tx">
                <b>🔒 已关联剧本《{linkedProjName}》· 设定以剧本为主</b>
                <span>当前简介、文风、大纲、人物自动取自剧本内设定，锁定不可手动修改。取消关联后即可恢复自行编辑。</span>
              </div>
              <button type="button" className="nvs-btn xs danger" disabled={unlinking} onClick={doUnlink}>{unlinking ? '处理中…' : '🔗 取消剧本关联'}</button>
            </div>
          )}
          <label className="nvs-lb">作品简介<textarea className="nvs-ta" rows="3" disabled={isLocked} value={f.synopsis} onChange={e => set('synopsis', e.target.value)} placeholder="一句话或一段话概括这本书讲了什么，AGENT 会参考它把握故事方向" /></label>
          <label className="nvs-lb">文风与写作要求<textarea className="nvs-ta" rows="2" disabled={isLocked} value={f.style} onChange={e => set('style', e.target.value)} placeholder="例如：悬疑古风、冷峻短句、多写动作细节、对话带潜台词" /></label>
          <label className="nvs-lb">故事总纲 / 分卷大纲<textarea className="nvs-ta" rows="4" disabled={isLocked} value={f.outline} onChange={e => set('outline', e.target.value)} placeholder="故事主线、起承转合、关键反转节点…" /></label>
          <label className="nvs-lb">人物设定<textarea className="nvs-ta" rows="4" disabled={isLocked} value={f.characters} onChange={e => set('characters', e.target.value)} placeholder="主角 / 配角姓名、性格、外貌、身份、人物关系与目标…" /></label>
        </div>
      )}
      </>
      )}
    </Modal>
  )
}

/* ---------------- 导入小说弹窗 ---------------- */
function ImportNovelModal({ currentBook, onClose, onDone }) {
  const [srcTab, setSrcTab] = useState('file') // file | script
  const [fTitle, setFTitle] = useState('')
  const [fileName, setFileName] = useState('')
  const [chapters, setChapters] = useState([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [targetMode, setTargetMode] = useState(currentBook ? 'append' : 'new') // new | append | insert | replace
  const [afterNum, setAfterNum] = useState(0)
  const [newMode, setNewMode] = useState('novel')
  const fileRef = useRef(null)
  const [conflicts, setConflicts] = useState(null)
  // 关联剧本导入页签状态
  const [linkProjs, setLinkProjs] = useState([])
  const [pickedLp, setPickedLp] = useState('')
  const [linkMode, setLinkMode] = useState('novel')
  const [lpSameNovels, setLpSameNovels] = useState([])
  const [linkPrompt, setLinkPrompt] = useState(false)
  const [pickedLinkPid, setPickedLinkPid] = useState('')

  useEffect(() => {
    get('/api/novel/linkable-projects').then(arr => {
      setLinkProjs(arr || [])
      if (arr && arr.length && !pickedLp) setPickedLp(arr[0].id)
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (srcTab !== 'script' || !pickedLp) { setLpSameNovels([]); return }
    const p = linkProjs.find(x => x.id === pickedLp)
    if (!p) return
    get('/api/novel/name-conflicts?title=' + encodeURIComponent(p.name)).then(r => setLpSameNovels(r.novel_matches || [])).catch(() => setLpSameNovels([]))
  }, [srcTab, pickedLp, linkProjs])

  const curLpProj = linkProjs.find(x => x.id === pickedLp)

  const pickFile = async (file) => {
    if (!file) return
    setBusy(true); setErr('')
    try {
      const b64 = await fileToB64(file)
      const r = await post('/api/novel/parse-file', { name: file.name, data: b64, kind: 'novel' })
      setFileName(file.name)
      setChapters(r.chapters || [])
      setFTitle(file.name.replace(/\.(txt|md|markdown|docx)$/i, ''))
      setConflicts(null)
      setLinkPrompt(false)
    } catch (e) { setErr(e.message || '文件解析失败') }
    setBusy(false)
  }

  // Tab 1：纯本地小说文件导入（导入后设置小说名、位置与模式）
  const doImport = async (chosenLinkSpid = '') => {
    if (!chapters.length) { setErr('请先选择要导入的小说文件'); return }
    const willNew = targetMode === 'new' || !currentBook
    const bookName = fTitle.trim() || '导入的小说'
    const chosenLink = chosenLinkSpid === '__independent__' ? '' : chosenLinkSpid
    if (willNew && !chosenLinkSpid && !linkPrompt) {
      try {
        let pool = linkProjs
        if (!pool || !pool.length) pool = await get('/api/novel/linkable-projects') || []
        if (pool.length) {
          const sorted = pool.slice().sort((a, b) => (b.script_count || 0) - (a.script_count || 0))
          const tKey = _normBookCmp(bookName)
          const sameHit = sorted.find(p => _normBookCmp(p.name) === tKey) || sorted.find(p => tKey && (_normBookCmp(p.name).includes(tKey) || tKey.includes(_normBookCmp(p.name))))
          setPickedLinkPid((sameHit || sorted[0]).id)
          setLinkPrompt(true)
          return
        }
      } catch (e) {}
    }
    setBusy(true); setErr('')
    try {
      let targetBook = currentBook
      if (willNew) {
        const payload = { title: bookName, mode: newMode, chapters }
        if (chosenLink) payload.link_spid = chosenLink
        targetBook = await post('/api/novel/books', payload)
      } else {
        targetBook = await post(`/api/novel/books/${currentBook.id}/import-chapters`, { chapters, mode: targetMode === 'append' ? 'append' : (targetMode === 'insert' ? 'insert' : 'replace'), after_num: afterNum })
      }
      onDone(targetBook, (chosenLink || chosenLinkSpid) ? `已导入本地小说并关联剧本项目，共用同一项目与项目库（已放入该项目「小说」文件夹，共 ${targetBook.chapter_count} 集）` : null)
    } catch (e) { setErr(e.message || '导入失败'); setBusy(false) }
  }

  // Tab 2：关联剧本导入（只关联建空目录不塞剧本原文；下方可选本地小说文件导入为正文）
  const doImportScriptLink = async () => {
    if (!pickedLp || busy) return
    setBusy(true); setErr('')
    try {
      const projName = curLpProj ? curLpProj.name : '关联小说'
      if (chapters.length > 0) {
        // 选了本地小说文件：小说正文全部来自本地导入文件，同时与所选剧本项目关联
        const bookName = (fTitle.trim() || projName)
        let targetBook = null
        let existedId = ''
        if (lpSameNovels.length > 0 && _normBookCmp(bookName) === _normBookCmp(projName)) {
          existedId = lpSameNovels[0].id
        }
        if (existedId) {
          targetBook = await post(`/api/novel/books/${existedId}/import-chapters`, { chapters, mode: 'append', after_num: 0 })
          await post(`/api/novel/books/${existedId}/link-external`, { project_id: pickedLp, fill_prose: false })
          targetBook = await get(`/api/novel/books/${existedId}`)
        } else {
          targetBook = await post('/api/novel/books', { title: bookName, mode: linkMode, chapters, link_spid: pickedLp })
        }
        onDone(targetBook, `已导入本地小说《${targetBook.title}》（${targetBook.chapter_count} 集正文均来自所选文件）并关联剧本《${projName}》，共用同一项目与项目库，未用剧本填充正文`)
        return
      }
      // 未选本地文件：只关联建空目录，绝不填剧本原文进小说
      const bookName = (fTitle.trim() || projName).slice(0, 60)
      let targetBook = null
      if (lpSameNovels.length > 0) {
        const bid = lpSameNovels[0].id
        await post(`/api/novel/books/${bid}/link-external`, { project_id: pickedLp, fill_prose: false })
        targetBook = await get(`/api/novel/books/${bid}`)
        onDone(targetBook, `已将书架同名小说《${targetBook.title}》关联到剧本项目《${projName}》，小说正文保持原样，未把剧本填入正文`)
      } else {
        targetBook = await post('/api/novel/books', { title: bookName, mode: linkMode, link_spid: pickedLp })
        onDone(targetBook, `已关联剧本项目《${projName}》（目录已对齐），小说正文初始为空，可在下方导入本地小说文件或在同步条按需改写补齐`)
      }
    } catch (e) { setErr(e.message || '导入关联失败'); setBusy(false) }
  }

  const uploadBox = (
    <>
      <input ref={fileRef} type="file" accept=".txt,.md,.markdown,.docx" style={{ display: 'none' }} onChange={e => { pickFile(e.target.files[0]); e.target.value = '' }} />
      <div className="nvs-upload-box" onClick={() => fileRef.current?.click()}>
        <div className="nvs-up-ic">📄</div>
        <div><b>{busy && !chapters.length ? '正在解析文件…' : (fileName || '点击选择本地小说文件（txt / md / docx）')}</b><span>{fileName ? `已解析 ${chapters.length} 集 · 点击可重新选择文件` : '上传后立即在下方预览拆出的集数和标题，确认无误再入库'}</span></div>
      </div>
    </>
  )

  const chapterPreview = chapters.length > 0 ? (
    <div className="nvs-preview-list" style={{ marginTop: 10 }}>
      {chapters.slice(0, 60).map(c => (
        <div className="nvs-pv-row" key={c.num}><span className="nvs-pv-num">第{c.num}集</span><span className="nvs-pv-title">{c.title}</span><span className="nvs-pv-w">{fmtW((c.content || '').length)}</span></div>
      ))}
      {chapters.length > 60 && <div className="nvs-pv-more">… 其余 {chapters.length - 60} 集已省略预览，共 {chapters.length} 集</div>}
    </div>
  ) : null

  return (
    <Modal title="导入小说 / 关联剧本" sub="「导入小说文件」纯本地原稿入库；「关联剧本导入」选择与已有剧本共用项目库，可下方导入本地小说作正文，不拿剧本冒充小说" onClose={onClose} wide
      footer={<>
        <div className="nvs-err">{err}</div>
        <div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>取消</button>
        {srcTab === 'file' ? (
          <button type="button" className="nvs-btn primary" disabled={busy || !chapters.length || linkPrompt} onClick={() => doImport('')}>{busy ? '处理中…' : `确认导入 ${chapters.length} 集`}</button>
        ) : (
          <button type="button" data-testid="confirm-import-script-link" className="nvs-btn primary" disabled={busy || !pickedLp} onClick={doImportScriptLink}>
            {busy ? '正在处理…' : (chapters.length ? `导入本地小说 ${chapters.length} 集并关联剧本` : '仅关联剧本（不填小说正文）')}
          </button>
        )}
        </div>
      </>}>
      <div className="nvs-seg small" style={{ marginBottom: 12 }}>
        <button type="button" className={'nvs-seg-btn' + (srcTab === 'file' ? ' active' : '')} onClick={() => { setSrcTab('file'); setErr(''); setLinkPrompt(false) }}>📄 导入小说文件</button>
        <button type="button" data-testid="tab-import-link-script" className={'nvs-seg-btn' + (srcTab === 'script' ? ' active' : '')} onClick={() => { setSrcTab('script'); setErr(''); setLinkPrompt(false) }}>🔗 关联剧本导入</button>
      </div>

      {srcTab === 'script' ? (
        <div className="nvs-form" data-testid="panel-script-link-import">
          <label className="nvs-lb">选择要关联的已有剧本项目
            <select data-testid="script-link-project-select" className="nvs-in" value={pickedLp} onChange={e => setPickedLp(e.target.value)}>
              {!linkProjs.length && <option value="">（暂无可关联的剧本项目）</option>}
              {linkProjs.map(p => <option key={p.id} value={p.id}>{p.name}（{p.script_count} 集剧本）</option>)}
            </select>
          </label>
          <div className="nvs-f-row2">
            <label className="nvs-lb">小说名称（未选文件时默认取剧本项目名）<input data-testid="script-link-book-title" className="nvs-in" value={fTitle} onChange={e => setFTitle(e.target.value)} placeholder={curLpProj ? curLpProj.name : '小说名称'} maxLength={60} /></label>
            <div className="nvs-lb">关联后小说的模式
              <div className="nvs-radio-row">
                <label><input type="radio" checked={linkMode === 'novel'} onChange={() => setLinkMode('novel')} /> 纯小说模式（仅归档项目库）</label>
                <label><input type="radio" checked={linkMode === 'drama'} onChange={() => setLinkMode('drama')} /> 剧本模式（开放外部引用）</label>
              </div>
            </div>
          </div>
          {lpSameNovels.length > 0 && (
            <div className="nvs-mini-note" style={{ color: '#fbbf24' }}>🔔 书架上已有同名小说《{lpSameNovels[0].title}》：{chapters.length ? '本地小说文件将作为新增集数追加到该同名小说并建立关联。' : '确认后将直接关联到这本已有小说，不重复建书、不改动其现有正文。'}</div>
          )}
          <div className="nvs-tipbox">
            <b>🔗 只关联，不把剧本原文变成小说内容</b>
            <p>关联后小说与所选剧本项目<b>共用同一个项目和项目库</b>（小说归档在该项目目录下的「小说」文件夹），小说目录按剧本集数对齐，但<b>正文初始为空，不会把剧本原文直接复制成小说</b>。小说正文请通过下方导入本地小说文件（或在小说界面撰写）获得；后续若需按剧本补写，可在小说顶部同步条按需逐集整理。</p>
          </div>

          <div style={{ marginTop: 14, paddingTop: 12, borderTop: '1px dashed rgba(148,163,184,.28)' }}>
            <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 8 }}>本地小说文件导入（可选：选择本地小说原稿作为小说正文）</div>
            {uploadBox}
            {chapterPreview}
          </div>
        </div>
      ) : (
      <>
      {uploadBox}
      {linkPrompt && (targetMode === 'new' || !currentBook) && chapters.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <LinkDecisionPanel bookTitle={fTitle.trim()} projs={linkProjs} busy={busy} pickedPid={pickedLinkPid} setPickedPid={setPickedLinkPid}
            onLink={(pid) => { setLinkPrompt(false); doImport(pid) }}
            onIndependent={() => {
              const tKey = _normBookCmp(fTitle.trim())
              const hit = (linkProjs || []).find(p => _normBookCmp(p.name) === tKey)
              setLinkPrompt(false)
              if (hit) { setErr(`书名与已有剧本项目《${hit.name}》一样。不关联时请换一个不同的书名（名字不得一样）。`); return }
              doImport('__independent__')
            }}
            onBack={() => { setLinkPrompt(false); setErr('') }} />
        </div>
      )}
      {chapters.length > 0 && (
        <>
          <div className="nvs-f-row2" style={{ marginTop: 12 }}>
            {(targetMode === 'new' || !currentBook) && (
              <label className="nvs-lb">小说名称<input className="nvs-in" value={fTitle} onChange={e => { setFTitle(e.target.value); setConflicts(null) }} /></label>
            )}
            <label className="nvs-lb">导入到哪本书 / 哪个位置
              <select className="nvs-in" value={targetMode} onChange={e => { setTargetMode(e.target.value); setConflicts(null) }}>
                <option value="new">新建一本小说</option>
                {currentBook && <option value="append">追加到《{currentBook.title}》末尾</option>}
                {currentBook && <option value="insert">插入到《{currentBook.title}》第 N 集之后</option>}
                {currentBook && <option value="replace">替换《{currentBook.title}》现有全部目录</option>}
              </select>
            </label>
          </div>
          {(targetMode === 'new' || !currentBook) && (
            <div className="nvs-lb">小说初始模式
              <div className="nvs-radio-row">
                <label><input type="radio" checked={newMode === 'novel'} onChange={() => setNewMode('novel')} /> 纯小说模式（仅归档项目库）</label>
                <label><input type="radio" checked={newMode === 'drama'} onChange={() => setNewMode('drama')} /> 剧本模式（开放外部引用）</label>
              </div>
            </div>
          )}
          {targetMode === 'insert' && currentBook && (
            <label className="nvs-lb">插入在第几集之后（0 表示插到最前面）<input type="number" min="0" max={currentBook.chapter_count} className="nvs-in" style={{ width: 180 }} value={afterNum} onChange={e => setAfterNum(Number(e.target.value) || 0)} /></label>
          )}
          {targetMode === 'replace' && <div className="nvs-warn">⚠ 替换模式会清空当前书现有章节目录，请确认。</div>}
          {chapterPreview}
        </>
      )}
      </>
      )}
    </Modal>
  )
}

/* ---------------- 导入 / 粘贴剧本按集对齐弹窗 ---------------- */
function ScriptImportModal({ book, startEp, tabKind, onClose, onDone }) {
  const [text, setText] = useState('')
  const [fileName, setFileName] = useState('')
  const [items, setItems] = useState([])
  const [hasNums, setHasNums] = useState(false)
  const [defaultStart, setDefaultStart] = useState(startEp || 1)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const fileRef = useRef(null)

  const parseText = async (rawText, fname) => {
    if (!rawText.trim()) return
    setBusy(true); setErr('')
    try {
      const b64 = btoa(unescape(encodeURIComponent(rawText)))
      const r = await post('/api/novel/parse-file', { name: fname || 'paste.txt', data: b64, kind: 'script' })
      setItems(r.items || [])
      setHasNums(!!r.has_ep_numbers)
    } catch (e) { setErr(e.message || '解析失败') }
    setBusy(false)
  }
  const pickFile = async (file) => {
    if (!file) return
    setBusy(true); setErr('')
    try {
      const b64 = await fileToB64(file)
      const r = await post('/api/novel/parse-file', { name: file.name, data: b64, kind: 'script' })
      setFileName(file.name); setText(''); setItems(r.items || []); setHasNums(!!r.has_ep_numbers)
    } catch (e) { setErr(e.message || '文件解析失败') }
    setBusy(false)
  }
  const submit = async () => {
    if (!items.length) { setErr('请先导入文件或粘贴剧本文本并点击解析'); return }
    setBusy(true); setErr('')
    try {
      const r = await post(`/api/novel/books/${book.id}/scripts/apply`, { items, start_ep: defaultStart, source: fileName ? 'import' : 'paste' })
      onDone(r)
    } catch (e) { setErr(e.message || '写入失败'); setBusy(false) }
  }
  const previewEp = (it, i) => (it.ep_num > 0 ? it.ep_num : (defaultStart + i))

  return (
    <Modal title="导入剧本 · 自动按集对齐" sub="识别「第X集」标记自动对应到小说第 X 集；小说目录不足对应集数时会自动补齐占位集，保证剧本与集号严丝合缝" onClose={onClose} wide
      footer={<>
        <div className="nvs-err">{err}</div>
        <div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>取消</button>
        <button type="button" className="nvs-btn primary" disabled={busy || !items.length} onClick={submit}>{busy ? '正在对齐…' : `确认对齐写入 ${items.length} 段剧本`}</button></div>
      </>}>
      <input ref={fileRef} type="file" accept=".txt,.md,.markdown,.docx" style={{ display: 'none' }} onChange={e => { pickFile(e.target.files[0]); e.target.value = '' }} />
      <div className="nvs-toolbar-mini">
        <button type="button" className="nvs-btn sm" onClick={() => fileRef.current?.click()}>📄 选择剧本文件（txt/md/docx）</button>
        <button type="button" className="nvs-btn sm" onClick={() => parseText(text, fileName || 'paste.txt')} disabled={!text.trim() || busy}>🔍 解析下方粘贴文本</button>
        {fileName && <span className="nvs-mini-note">已解析文件：{fileName}</span>}
      </div>
      <textarea className="nvs-ta mono" rows="7" value={text} onChange={e => setText(e.target.value)} placeholder={'也可以直接把剧本粘贴到这里，例如：\n第1集 雨夜重逢\n场1 内景 客厅 夜\n沈孤鸿：你终于回来了。\n\n第2集 对峙\n场1 外景 天台 夜\n△ 雨水顺着刀锋滴落……'} />
      {!hasNums && items.length > 0 && (
        <div className="nvs-warn" style={{ marginTop: 10 }}>
          未识别到「第X集」标题，将按顺序从第 <input type="number" className="nvs-in tiny" min="1" value={defaultStart} onChange={e => setDefaultStart(Math.max(1, Number(e.target.value) || 1))} /> 集开始对齐（当前共 {items.length} 段）。
        </div>
      )}
      {items.length > 0 && (
        <div className="nvs-preview-list" style={{ marginTop: 10 }}>
          {items.map((it, i) => (
            <div className="nvs-pv-row" key={i}><span className="nvs-pv-num script">→ 第{previewEp(it, i)}集</span><span className="nvs-pv-title">{it.title || (it.content || '').slice(0, 24) + '…'}</span><span className="nvs-pv-w">{fmtW((it.content || '').length)}</span></div>
          ))}
        </div>
      )}
    </Modal>
  )
}

/* ---------------- 归档设置弹窗（实时预览 MD 分组） ---------------- */
function ArchiveModal({ book, onClose, onSaved }) {
  const [mdStep, setMdStep] = useState(book.md_step)
  const [volStep, setVolStep] = useState(book.vol_step)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const chs = book.chapters || []
  const preview = useMemo(() => {
    const nonEmpty = chs.filter(c => c.chars > 0)
    const pool = nonEmpty.length ? nonEmpty : chs.slice(0, 1)
    const out = []
    for (let i = 0; i < pool.length; i += mdStep) {
      const g = pool.slice(i, i + mdStep)
      if (g.length) {
        const a = g[0].num, b = g[g.length - 1].num
        const pad = (chs[chs.length - 1]?.num || 99) >= 100 ? 3 : 2
        out.push({ name: `《${book.title}》小说·第${String(a).padStart(pad, '0')}-${String(b).padStart(pad, '0')}集.md`, range: `第 ${a} ~ ${b} 集（${g.length} 集）` })
      }
    }
    return out
  }, [chs, mdStep, book.title])

  const save = async () => {
    setBusy(true); setErr('')
    try {
      await patch('/api/novel/books/' + book.id, { md_step: mdStep, vol_step: volStep })
      onSaved()
    } catch (e) { setErr(e.message); setBusy(false) }
  }
  return (
    <Modal title="项目库自动归档设置" sub={`专属项目库：「${book.kb_name || book.title}」 · 文件夹：小说 / 设定与大纲`} onClose={onClose} wide
      footer={<>
        <div className="nvs-err">{err}</div>
        <div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>取消</button>
        <button type="button" className="nvs-btn primary" disabled={busy} onClick={save}>{busy ? '正在重排同步…' : '保存并立即适配项目库'}</button></div>
      </>}>
      <div className="nvs-f-row2">
        <label className="nvs-lb">每个 Markdown 文件合并几集<input type="number" min="1" max="200" className="nvs-in" value={mdStep} onChange={e => setMdStep(Math.max(1, Math.min(200, Number(e.target.value) || 1)))} /></label>
        <label className="nvs-lb">目录分卷大小（几集一卷）<input type="number" min="2" max="1000" className="nvs-in" value={volStep} onChange={e => setVolStep(Math.max(2, Math.min(1000, Number(e.target.value) || 2)))} /></label>
      </div>
      <div className="nvs-tipbox"><p>修改后项目库会自动适配：不够一组合成也会单独成文件，多余旧分组文件自动移除，历史版本保留可回滚。点击「在项目中查看」可打开项目库页。</p></div>
      <div className="nvs-sub-t">保存后项目库「小说」文件夹将包含 {preview.length} 个 MD 文件：</div>
      <div className="nvs-preview-list tall">
        {preview.map(p => <div className="nvs-pv-row" key={p.name}><span className="nvs-pv-ic">📝</span><span className="nvs-pv-title mono">{p.name}</span><span className="nvs-pv-w">{p.range}</span></div>)}
      </div>
      <div style={{ marginTop: 10 }}><button type="button" className="nvs-btn sm" onClick={() => { location.hash = '#/knowledge' }}>前往「项目库」页面查看 ↗</button></div>
    </Modal>
  )
}

/* ---------------- 导出弹窗 ---------------- */
function ExportModal({ book, onClose }) {
  const maxEp = (book.chapters || []).reduce((m, c) => Math.max(m, c.num), 0) || 1
  const maxVol = Math.max(1, Math.ceil(maxEp / (book.vol_step || 50)))
  const [scope, setScope] = useState('all')
  const [start, setStart] = useState(1)
  const [end, setEnd] = useState(maxEp)
  const [vol, setVol] = useState(1)
  const [fmt, setFmt] = useState('md')
  const [target, setTarget] = useState('novel')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const doExport = async () => {
    setBusy(true); setErr('')
    try {
      await downloadFile(`/api/novel/books/${encodeURIComponent(book.id)}/export?scope=${scope}&start=${start}&end=${end}&vol=${vol}&fmt=${fmt}&target=${target}`)
      onClose()
    } catch (e) { setErr(e.message); setBusy(false) }
  }
  return (
    <Modal title={`导出《${book.title}》`} sub="支持按集、按卷、按全部导出；剧本模式也可直接导出改编剧本" onClose={onClose}
      footer={<><div className="nvs-err">{err}</div><div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>取消</button><button type="button" className="nvs-btn primary" disabled={busy} onClick={doExport}>{busy ? '打包中…' : '⬇ 立即下载'}</button></div></>}>
      <div className="nvs-form">
        <label className="nvs-lb">导出内容范围
          <div className="nvs-radio-row">
            <label><input type="radio" checked={scope === 'all'} onChange={() => setScope('all')} /> 按全部（整本）</label>
            <label><input type="radio" checked={scope === 'volume'} onChange={() => setScope('volume')} /> 按卷</label>
            <label><input type="radio" checked={scope === 'range'} onChange={() => setScope('range')} /> 按集（自选区间）</label>
          </div>
        </label>
        {scope === 'volume' && (
          <label className="nvs-lb">选择第几卷（每卷 {book.vol_step} 集）
            <select className="nvs-in" value={vol} onChange={e => setVol(Number(e.target.value))}>
              {Array.from({ length: maxVol }, (_, i) => i + 1).map(v => <option key={v} value={v}>第 {v} 卷（第 {(v - 1) * book.vol_step + 1} ~ {Math.min(maxEp, v * book.vol_step)} 集）</option>)}
            </select>
          </label>
        )}
        {scope === 'range' && (
          <div className="nvs-f-row2">
            <label className="nvs-lb">起始集（第几集）<input type="number" min="1" max={maxEp} className="nvs-in" value={start} onChange={e => setStart(Math.max(1, Number(e.target.value) || 1))} /></label>
            <label className="nvs-lb">结束集（第几集）<input type="number" min="1" max={maxEp} className="nvs-in" value={end} onChange={e => setEnd(Math.max(1, Number(e.target.value) || 1))} /></label>
          </div>
        )}
        <label className="nvs-lb">文件格式
          <div className="nvs-radio-row">
            <label><input type="radio" checked={fmt === 'md'} onChange={() => setFmt('md')} /> Markdown（.md）</label>
            <label><input type="radio" checked={fmt === 'txt'} onChange={() => setFmt('txt')} /> 纯文本（.txt）</label>
            <label><input type="radio" checked={fmt === 'zip'} onChange={() => setFmt('zip')} /> ZIP 压缩包（分卷/分集多文件）</label>
          </div>
        </label>
      </div>
    </Modal>
  )
}

/* ---------------- 防误删确认弹窗 ---------------- */
function DeleteBookModal({ book, onClose, onDone }) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [preview, setPreview] = useState(null)
  useEffect(() => { get(`/api/novel/books/${book.id}/delete-preview`).then(setPreview).catch(() => {}) }, [book.id])
  const linked = book.linked_script || {}
  const linkedName = linked.linked ? (linked.project_name || '') : ''
  const linkedScripts = linked.linked ? (linked.script_count || 0) : (preview?.script_count || 0)
  const okMatch = name.trim() !== '' && name.trim() === (book.title || '').trim()
  const submit = async () => {
    if (!okMatch || busy) return
    setBusy(true); setErr('')
    try {
      await del(`/api/novel/books/${encodeURIComponent(book.id)}?confirm_name=${encodeURIComponent(name.trim())}&scope=single`)
      onDone('single')
    } catch (e) { setErr(e.message || '删除失败'); setBusy(false) }
  }
  return (
    <Modal title="永久删除小说（不可恢复）" sub="小说与剧本分开删除 · 必须输入完整小说名称 · 直接彻底删除不进入回收站" onClose={onClose} className="nvs-modal-danger"
      footer={<><div className="nvs-err">{err}</div><div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>取消</button><button type="button" data-testid="confirm-delete-book-only" className="nvs-btn danger" disabled={!okMatch || busy} onClick={submit}>{busy ? '正在删除…' : '确认仅删除小说（不影响剧本）'}</button></div></>}>
      <div data-testid="delete-book-scope-hint" style={{ marginBottom: 14, padding: '12px 14px', borderRadius: 10, background: 'rgba(16,185,129,.10)', border: '1px solid rgba(16,185,129,.35)', fontSize: 13, lineHeight: 1.65 }}>
        <div style={{ fontWeight: 600, color: '#34d399', marginBottom: 4 }}>✅ 本次只删除小说《{book.title}》，剧本与项目不受影响</div>
        {linkedName ? (
          <div>该小说当前与剧本项目《<b>{linkedName}</b>》关联{linkedScripts ? `（该项目现有 ${linkedScripts} 集剧本）` : ''}。删除后，<b>剧本项目的项目、全部剧本、分镜、生成素材及项目库均完整保留</b>。如需删除剧本项目或其中某集剧本，请到「项目 / 短剧工作室」中单独操作并输入对应完整名称确认。</div>
        ) : (
          <div>即使书库中存在同名或同项目的剧本/内容，本次也<b>只删除小说本体</b>，项目中的剧本、分镜与素材一律保留。如需删除剧本或项目，请到对应入口单独删除并输入完整名称确认。</div>
        )}
      </div>
      <div className="nvs-warn-box">
        <p><b>本次永久删除的小说范围（不可恢复）：</b></p>
        <ul>
          <li>《{book.title}》全部 <b>{preview ? preview.chapter_count : book.chapter_count}</b> 集小说正文、历史版本快照与作品设定；</li>
          <li>项目库中属于本小说的 MD 归档文件（「小说」文件夹中《{book.title}》系列文档）及小说专属对话记录。</li>
        </ul>
      </div>
      <label className="nvs-field"><span className="nvs-label">请输入完整小说名称「<b>{book.title}</b>」以确认（剧本名称无需填写）</span>
        <input data-testid="delete-book-confirm-input" className="nvs-in" autoFocus value={name} onChange={e => setName(e.target.value)} placeholder={book.title} />
      </label>
    </Modal>
  )
}

function VersionsModal({ chapter, onClose, onRestored }) {
  const [list, setList] = useState([])
  const [viewContent, setViewContent] = useState(null)
  const [busy, setBusy] = useState(false)
  const load = useCallback(() => { get(`/api/novel/chapters/${chapter.id}/versions`).then(d => setList(d.versions || [])).catch(() => {}) }, [chapter.id])
  useEffect(() => { load() }, [load])
  const view = async (v) => { const d = await get(`/api/novel/versions/${v.id}`); setViewContent(d) }
  const rollback = async (v) => {
    if (!(await uiConfirm(`确定把本章恢复到 ${fmtTime(v.created_at)} 的版本吗？当前正文会先自动保存为一个新版本，不会丢失。`))) return
    setBusy(true)
    try { const ch = await post(`/api/novel/versions/${v.id}/restore`); onRestored(ch) } catch (e) { uiAlert(e.message); setBusy(false) }
  }
  return (
    <Modal title={`历史版本 · 第${chapter.num}集`} sub="系统在大幅修改、AI 写入或手动存快照前自动保留旧稿，可随时安全回滚" onClose={onClose} wide
      footer={<div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>关闭</button></div>}>
      {!list.length ? <div className="nvs-empty-mini">暂无历史版本快照（编辑产生大幅改动或点击「存版本快照」后会出现在这里）</div> : (
        <div className="nvs-ver-wrap">
          <div className="nvs-ver-list">
            {list.map(v => (
              <div key={v.id} className={'nvs-ver-item' + (viewContent?.id === v.id ? ' active' : '')} onClick={() => view(v)}>
                <div><b>{fmtTime(v.created_at)}</b><span>{v.source}</span></div>
                <div className="nvs-ver-meta"><span>{v.chars} 字</span><button type="button" className="nvs-btn xs" disabled={busy} onClick={(e) => { e.stopPropagation(); rollback(v) }}>恢复此版</button></div>
              </div>
            ))}
          </div>
          <div className="nvs-ver-view">{viewContent ? viewContent.content : '点击左侧任意版本查看当时的正文内容'}</div>
        </div>
      )}
    </Modal>
  )
}

/* ---------------- 批量生成剧本弹窗 ---------------- */
function BatchGenModal({ book, onClose, onDone }) {
  const maxEp = (book.chapters || []).reduce((m, c) => Math.max(m, c.num), 0) || 1
  const [start, setStart] = useState(1)
  const [end, setEnd] = useState(Math.min(5, maxEp))
  const [overwrite, setOverwrite] = useState(false)
  const [running, setRunning] = useState(false)
  const [logs, setLogs] = useState([])
  const [done, setDone] = useState(0)
  const [total, setTotal] = useState(0)
  const stopRef = useRef(false)

  const run = async () => {
    const a = Math.max(1, Math.min(maxEp, start)), b = Math.max(a, Math.min(maxEp, end))
    const list = []
    for (let n = a; n <= b; n++) {
      if (!overwrite && book.scripts_map && book.scripts_map[String(n)] && book.scripts_map[String(n)].chars > 0) continue
      list.push(n)
    }
    if (!list.length) { toast('所选范围内没有需要生成的集（已勾选跳过已有剧本）'); return }
    setRunning(true); stopRef.current = false; setLogs([]); setDone(0); setTotal(list.length)
    for (let i = 0; i < list.length; i++) {
      if (stopRef.current) break
      const n = list[i]
      setLogs(l => [...l, { ep: n, status: 'run', text: '生成中…' }])
      try {
        await post(`/api/novel/books/${encodeURIComponent(book.id)}/scripts/generate`, { ep_num: n })
        setLogs(l => l.map(x => x.ep === n ? { ...x, status: 'ok', text: '完成' } : x))
      } catch (e) {
        setLogs(l => l.map(x => x.ep === n ? { ...x, status: 'err', text: e.message || '失败' } : x))
      }
      setDone(i + 1)
      await onDone(true)
    }
    setRunning(false)
  }
  return (
    <Modal title="批量一键生成短剧剧本" sub="按小说章节正文逐集改编成短剧剧本，自动按集对齐并同步到短剧工作台" onClose={onClose}
      footer={<div className="nvs-btns-r">{running ? <button type="button" className="nvs-btn" onClick={() => { stopRef.current = true }}>停止后续生成</button> : <button type="button" className="nvs-btn" onClick={onClose}>关闭</button>}<button type="button" className="nvs-btn primary" disabled={running} onClick={run}>{running ? '正在生成…' : '开始生成'}</button></div>}>
      <div className="nvs-f-row2">
        <label className="nvs-lb">从第几集<input type="number" className="nvs-in" min="1" max={maxEp} value={start} onChange={e => setStart(Number(e.target.value) || 1)} /></label>
        <label className="nvs-lb">到第几集<input type="number" className="nvs-in" min="1" max={maxEp} value={end} onChange={e => setEnd(Number(e.target.value) || 1)} /></label>
      </div>
      <label className="nvs-radio-row" style={{ marginBottom: 12 }}><label><input type="checkbox" checked={overwrite} onChange={e => setOverwrite(e.target.checked)} /> 覆盖已经生成过剧本的集</label></label>
      {total > 0 && <div className="nvs-progress"><div className="nvs-progress-bar" style={{ width: Math.round(done / total * 100) + '%' }} /></div>}
      {!!logs.length && <div className="nvs-log-list">{logs.map((l, i) => <div key={i} className={'nvs-log-row ' + l.status}><span>第{l.ep}集</span><span>{l.text}</span></div>)}</div>}
    </Modal>
  )
}

/* ---------------- 模式说明弹窗 ---------------- */
function LinkProjectModal({ book, onClose, onDone }) {
  const [projs, setProjs] = useState([])
  const [pid, setPid] = useState('')
  const [fillEmpty, setFillEmpty] = useState(true)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  useEffect(() => {
    get('/api/novel/linkable-projects').then(arr => { setProjs(arr || []); if (arr && arr.length) setPid(arr[0].id) }).catch(e => setErr(e.message))
  }, [])
  const cur = projs.find(p => p.id === pid)
  const submit = async () => {
    if (!pid || busy) return
    setBusy(true); setErr('')
    try {
      const r = await post(`/api/novel/books/${book.id}/link-external`, { project_id: pid, fill_prose: fillEmpty })
      onDone(`已关联《${r.project_name}》的 ${r.linked_count} 集剧本并自动按集对齐，世界观、人物与分集大纲已同步到作品设定及项目库${r.filled_prose ? `，已为 ${r.filled_prose} 集空白小说填入初稿` : ''}`)
    } catch (e) { setErr(e.message || '关联失败'); setBusy(false) }
  }
  return (
    <Modal title="关联已有短剧项目的剧本" sub="小说直接共用所选剧本项目（不另建项目），项目库在该项目目录下的「小说」文件夹中归档" onClose={onClose} footer={<><div className="nvs-err">{err}</div><div className="nvs-btns-r"><button type="button" className="nvs-btn" onClick={onClose}>取消</button><button type="button" className="nvs-btn primary" disabled={!pid || !cur || busy || !cur.script_count} onClick={submit}>{busy ? '正在关联对齐…' : '确认关联并对齐'}</button></div></>}>
      <label className="nvs-field"><span className="nvs-label">选择已有短剧项目（只读取它的剧本，不会修改源项目内容）</span>
        <select className="nvs-in" value={pid} onChange={e => setPid(e.target.value)}>
          {!projs.length && <option value="">（暂无可关联的短剧项目）</option>}
          {projs.map(p => <option key={p.id} value={p.id}>{p.name}（{p.script_count} 集剧本）</option>)}
        </select>
      </label>
      {cur && !cur.script_count && <div className="nvs-err">所选项目暂无剧本，请先换一个已有剧本的项目</div>}
      <label className="nvs-check-row" style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 12, fontSize: 13, cursor: 'pointer' }}>
        <input type="checkbox" checked={fillEmpty} onChange={e => setFillEmpty(e.target.checked)} />
        <span>同时为尚未写正文的小说集填入剧本整理初稿（已写有正文的小说集绝不覆盖）</span>
      </label>
      <div className="nvs-mini-note" style={{ marginTop: 10 }}>自动对齐规则：剧本标题含「第N集」按集号对齐，无集号按顺序对齐；超出小说现有集数时自动补齐目录位；随后自动把场景世界观、出场人物、分集大纲写入「作品设定」并同步项目库《作品设定.md》。</div>
    </Modal>
  )
}

function ModeHelpModal({ onClose }) {
  return (
    <Modal title="两种模式说明" sub="小说系统始终只展示小说本身，剧本在外部生成与查看" onClose={onClose} footer={<button type="button" className="nvs-btn primary" onClick={onClose}>知道了</button>}>
      <div className="nvs-help-block">
        <h4>✒️ 纯小说模式（默认）</h4>
        <p>完全私密的小说创作状态。小说正文只归档到项目库同名专属库的「小说」文件夹，按你设定的「每几集一个 MD」自动合并打包；外部项目库引用列表、短剧功能都看不到也引用不到这本小说。</p>
        <h4>🎬 剧本模式</h4>
        <p>开放外部引用权限：小说名字与正文可被项目库等外部功能引用。小说系统界面里<strong>仍然看不到剧本</strong>；外部引用后如果还没有剧本，会自动弹出「一键将小说转换成剧本」，在后台一集一集把小说转换成剧本，并把剧本与分镜分别写入项目库的「剧本」「分镜」文件夹。</p>
        <h4>🛡 防误删与删除范围</h4>
        <p>全系统删除都需要输入完整名称。当小说已有剧本时，删除会提供「单方面删除」（只删当前对象）与「整个删除」（连带小说/剧本/分镜/素材一起清）的勾选，彻底防误删。</p>
      </div>
    </Modal>
  )
}

export default function NovelSystem(props) {
  const [books, setBooks] = useState([])
  const [loaded, setLoaded] = useState(false)
  const [book, setBook] = useState(null) // 当前书籍详情
  const [curCid, setCurCid] = useState('')
  const [chapter, setChapter] = useState(null)
  const [draftTitle, setDraftTitle] = useState('')
  const [draftContent, setDraftContent] = useState('')
  const [dirty, setDirty] = useState(false)
  const [saveState, setSaveState] = useState('idle') // idle | saving | saved
  const [autoSave, setAutoSave] = useState(true)
  const [viewTab, setViewTab] = useState('novel') // novel | script
  const [scriptObj, setScriptObj] = useState(null)
  const [scriptDraft, setScriptDraft] = useState('')
  const [scriptDirty, setScriptDirty] = useState(false)
  const [modal, setModal] = useState('')
  const [bookMenuOpen, setBookMenuOpen] = useState(false)
  const [bookSearch, setBookSearch] = useState('')
  const [leftOpen, setLeftOpen] = useState(true)
  const [aiOpen, setAiOpen] = useState(true)
  const [focusMode, setFocusMode] = useState(false)
  const [volCollapsed, setVolCollapsed] = useState({})
  const [chSearch, setChSearch] = useState('')
  const [generating, setGenerating] = useState(false)
  const [modeBusy, setModeBusy] = useState(false)
  const [toastMsg, setToastMsg] = useState('')
  const curCidRef = useRef('')
  const missingChapRef = useRef(new Set())

  // AGENT 状态
  const [msgs, setMsgs] = useState([])
  const [chatInput, setChatInput] = useState('')
  const [sending, setSending] = useState(false)
  const chatAbortRef = useRef(null)
  const chatBoxRef = useRef(null)

  const notify = (m) => { setToastMsg(m); setTimeout(() => setToastMsg(''), 3000) }

  const loadBooks = useCallback(async (keepTrash = true) => {
    const d = await get('/api/novel/books')
    setBooks(d.books || [])
    setLoaded(true)
    return d.books || []
  }, [])

  const loadBookDetail = useCallback(async (bid) => {
    const d = await get('/api/novel/books/' + encodeURIComponent(bid))
    setBook(d)
    return d
  }, [])

  // 初始加载
  useEffect(() => {
    loadBooks().then(list => {
      const saved = localStorage.getItem('aistudio_novel_last_book') || ''
      const target = list.find(b => b.id === saved) || list[0]
      if (target) loadBookDetail(target.id).catch(() => {})
    }).catch(e => toast(e.message || '加载失败'))
  }, [loadBooks, loadBookDetail])

  useEffect(() => { if (book?.id) localStorage.setItem('aistudio_novel_last_book', book.id) }, [book?.id])
  useEffect(() => { curCidRef.current = curCid }, [curCid])

  // 加载当前章节正文 & 当前集剧本
  useEffect(() => {
    if (!book || !book.id) return
    const chs = book.chapters || []
    if (!chs.length) { setChapter(null); setCurCid(''); setDraftTitle(''); setDraftContent(''); setDirty(false); return }
    const available = chs.filter(c => !missingChapRef.current.has(c.id))
    if (!available.length) { setChapter(null); setCurCid(''); setDraftTitle(''); setDraftContent(''); setDirty(false); return }
    let targetId = curCid
    if (!targetId || missingChapRef.current.has(targetId) || !available.some(c => c.id === targetId)) {
      const savedCid = localStorage.getItem('aistudio_novel_last_ch_' + book.id) || ''
      targetId = available.some(c => c.id === savedCid) ? savedCid : available[0].id
    }
    if (targetId !== curCid) setCurCid(targetId)
    let cancelled = false
    Promise.all([
      get('/api/novel/chapters/' + encodeURIComponent(targetId)),
      book.mode === 'drama' ? get(`/api/novel/books/${book.id}/scripts/${chs.find(c => c.id === targetId)?.num || 1}`) : Promise.resolve({ script: null }),
    ]).then(([ch, sr]) => {
      if (cancelled) return
      missingChapRef.current.delete(targetId)
      setChapter(ch); setDraftTitle(ch.title || ''); setDraftContent(ch.content || ''); setDirty(false); setSaveState('idle')
      setScriptObj(sr.script || null); setScriptDraft(sr.script?.content || ''); setScriptDirty(false)
    }).catch(e => {
      if (cancelled) return
      if (e && (e.status === 404 || e.message === '章节不存在')) {
        handleMissingChapterRef.current(targetId, book.id)
      } else {
        toast(e.message || '读取章节失败')
      }
    })
    localStorage.setItem('aistudio_novel_last_ch_' + book.id, targetId)
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [book?.id, curCid])

  // 剧本模式下刷新本集剧本引用（外部生成或批量生成后同步显示）
  useEffect(() => {
    if (book?.mode === 'drama' && viewTab === 'script' && chapter) {
      get(`/api/novel/books/${book.id}/scripts/${chapter.num}`).then(sr => {
        if (!scriptDirty) { setScriptObj(sr.script || null); setScriptDraft(sr.script?.content || '') }
      }).catch(() => {})
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [book?.scripts_map, viewTab])

  // 切书时重置章节指针并拉对话
  const selectBook = async (b) => {
    setBookMenuOpen(false)
    if (dirty && chapter) { await saveChapterNow(true) }
    setCurCid('')
    setViewTab('novel')
    const d = await loadBookDetail(b.id)
    const cid = (d.chapters && d.chapters[0]) ? d.chapters[0].id : ''
    setCurCid(cid)
    const cr = await get(`/api/novel/books/${b.id}/chat`)
    setMsgs(cr.messages || [])
  }

  useEffect(() => {
    if (book?.id) get(`/api/novel/books/${book.id}/chat`).then(cr => setMsgs(cr.messages || [])).catch(() => {})
    else setMsgs([])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [book?.id])

  useEffect(() => {
    if (chatBoxRef.current) chatBoxRef.current.scrollTop = chatBoxRef.current.scrollHeight
  }, [msgs.length, msgs[msgs.length - 1]?.content])

  const handleMissingChapterRef = useRef(() => {})
  const handleMissingChapter = (deletedCid, bookId) => {
    if (!deletedCid) return
    missingChapRef.current.add(deletedCid)
    if (curCidRef.current && curCidRef.current !== deletedCid) return
    if (dirty && chapter && chapter.id === deletedCid) {
      try { sessionStorage.setItem('aistudio_deleted_draft_' + deletedCid, JSON.stringify({ title: draftTitle, content: draftContent, ts: Date.now() })) } catch (e) {}
    }
    setDirty(false)
    setSaveState('idle')
    setChapter(null)
    loadBookDetail(bookId).then(d => {
      const chs = (d && d.chapters) || []
      const avail = chs.filter(c => c.id !== deletedCid && !missingChapRef.current.has(c.id))
      const nextId = avail.length ? avail[0].id : ''
      setCurCid(nextId)
      if (!nextId) { setDraftTitle(''); setDraftContent('') }
      toast(nextId ? '该章节已被删除，已自动切换至其他章节' : '该章节已被删除，本书当前已无其他章节，可点击左侧「新建」添加')
    }).catch(() => {
      setCurCid('')
      setDraftTitle(''); setDraftContent('')
      toast('该章节已被删除')
    })
  }
  handleMissingChapterRef.current = handleMissingChapter

  // 保存当前章（silent 时不弹提示）
  const saveChapterNow = useCallback(async (silent = false) => {
    if (!chapter || missingChapRef.current.has(chapter.id)) return false
    setSaveState('saving')
    try {
      const saved = await patch('/api/novel/chapters/' + chapter.id, { title: draftTitle, content: draftContent, source: 'manual' })
      setChapter(prev => prev && prev.id === saved.id ? { ...prev, title: saved.title, content: saved.content, updated_at: saved.updated_at } : prev)
      setDirty(false)
      setSaveState('saved')
      if (book) loadBookDetail(book.id).then(d => setBook(prev => prev && prev.id === d.id ? { ...prev, chapters: d.chapters, md_preview: d.md_preview, word_count: d.word_count, script_count: d.script_count, chapter_count: d.chapter_count } : prev)).catch(() => {})
      if (!silent) notify('已保存，并同步到项目库 MD')
      return true
    } catch (e) {
      setSaveState('idle')
      if (e && (e.status === 404 || e.message === '章节不存在')) {
        handleMissingChapterRef.current(chapter.id, chapter.book_id || (book && book.id))
      } else {
        uiAlert('保存失败：' + (e.message || e))
      }
      return false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chapter, draftTitle, draftContent, book])

  // 自动保存防抖（2秒）
  useEffect(() => {
    if (!dirty || !autoSave || !chapter) return
    const t = setTimeout(() => { saveChapterNow(true) }, 2000)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty, draftTitle, draftContent, autoSave])

  // Ctrl+S 手动保存
  useEffect(() => {
    const h = (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); if (viewTab === 'novel') saveChapterNow(false); else saveScriptNow(false) } }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saveChapterNow, viewTab, scriptDraft])

  const saveScriptNow = async (silent = false) => {
    if (!book || !chapter || !scriptDraft.trim()) { if (!silent) notify('剧本内容为空，无法保存'); return false }
    try {
      await post(`/api/novel/books/${book.id}/scripts/save`, { ep_num: chapter.num, content: scriptDraft, title: scriptObj?.title || `第${chapter.num}集` })
      setScriptDirty(false); setScriptObj(s => ({ ...(s || {}), content: scriptDraft, ep_num: chapter.num }))
      const d = await loadBookDetail(book.id); setBook(d)
      if (!silent) notify('剧本已保存' + (book.mode === 'drama' ? '并同步到短剧工作台' : ''))
      return true
    } catch (e) { uiAlert(e.message); return false }
  }

  // 切集（先保存未存稿）
  const switchChapter = async (cid) => {
    if (cid === curCid) return
    if (dirty) { const ok = await saveChapterNow(true); if (!ok) return }
    if (scriptDirty) { await saveScriptNow(true) }
    setCurCid(cid)
  }

  const createNewChapter = async () => {
    if (!book) return
    if (dirty) await saveChapterNow(true)
    const afterNum = chapter ? chapter.num : 0
    const ch = await post(`/api/novel/books/${book.id}/chapters`, { title: '', content: '', after_num: afterNum })
    const d = await loadBookDetail(book.id); setBook(d)
    setCurCid(ch.id)
    notify(`已新建第 ${ch.num} 集，并自动同步项目库`)
  }

  const deleteChapter = async (c) => {
    const lbl = (c.title && /第\s*\d+\s*[集章]/.test(c.title)) ? c.title : ('第' + c.num + '集' + (c.title ? ' ' + c.title : ''))
    if (!(await uiTypeConfirm(`永久删除「${lbl}」吗？该集正文、关联剧本与生成素材会一并彻底删除，后续集号自动前移。请输入完整集名称确认：`, lbl, '永久删除该集'))) return
    try {
      await del('/api/novel/chapters/' + c.id + '?confirm_title=' + encodeURIComponent(lbl))
      if (curCid === c.id) setCurCid('')
      const d = await loadBookDetail(book.id); setBook(d)
      notify('已彻底删除该集并重新对齐目录与项目库')
    } catch (e) { uiAlert(e.message) }
  }

  // 切换模式（纯小说 ↔ 短剧）
  const switchMode = async (target) => {
    if (!book || modeBusy || book.mode === target) return
    if (dirty) { const ok = await saveChapterNow(true); if (!ok) return }
    if (target === 'drama') {
      const ok = await uiConfirm('切换到「剧本模式」后：\n1. 本小说的名字与内容将开放给项目库等外部功能引用，外部可一键把小说转换成剧本。\n2. 小说系统界面内只显示小说本身（看不到剧本），剧本请在项目库「剧本」文件夹中查看。\n\n确定切换吗？', '切换到剧本模式')
      if (!ok) return
    } else {
      const ok = await uiConfirm('切回「纯小说模式」后：外部引用权限立即收回，其它功能无法再引用或识别这本小说的名字与内容，外部已挂载的引用全部隐藏。小说正文与项目库归档完整保留。\n\n确定切回纯小说模式吗？', '切回纯小说模式')
      if (!ok) return
    }
    setModeBusy(true)
    try {
      const r = await post(`/api/novel/books/${book.id}/mode`, { mode: target })
      setBook(prev => ({ ...prev, ...r.book }))
      const d = await loadBookDetail(book.id); setBook(d)
      setViewTab('novel')
      notify(target === 'novel' ? '已切到纯小说模式：外部已无法引用这本小说' : '已切到剧本模式：外部现在可以引用这本小说的名字与内容')
    } catch (e) { uiAlert('切换失败：' + (e.message || e)) }
    setModeBusy(false)
  }

  // 一键生成当前集剧本
  const genCurrentScript = async () => {
    if (!book || !chapter || generating) return
    if (dirty) { const ok = await saveChapterNow(true); if (!ok) return }
    if (!(draftContent || '').trim()) { notify('当前集小说正文为空，请先写小说或让 AGENT 帮你写'); return }
    setGenerating(true)
    try {
      const r = await post(`/api/novel/books/${book.id}/scripts/generate`, { ep_num: chapter.num })
      setScriptObj(r.script); setScriptDraft(r.script?.content || ''); setScriptDirty(false); setViewTab('script')
      const d = await loadBookDetail(book.id); setBook(d)
      notify(`第 ${chapter.num} 集剧本已生成` + (book.mode === 'drama' ? '并同步到短剧工作台' : ''))
    } catch (e) { uiAlert('生成剧本失败：' + (e.message || e)) }
    setGenerating(false)
  }

  // 去短剧工作室（带上该书承载项目 id）
  const openInStudio = async () => {
    if (!book) return
    let dpid = book.drama_pid
    if (!dpid || book.mode !== 'drama') {
      const r = await post(`/api/novel/books/${book.id}/mode`, { mode: 'drama' })
      dpid = r.book.drama_pid
      await loadBookDetail(book.id)
    }
    if (props.setProject && dpid) props.setProject(dpid)
    try { localStorage.setItem('aistudio_pid', dpid); localStorage.setItem('aistudio_short_pid', dpid) } catch (e) {}
    location.hash = '#/scripts'
  }

  // AGENT 发送
  const sendChat = async (presetText) => {
    const text = (presetText !== undefined ? presetText : chatInput).trim()
    if (!text || sending || !book) return
    if (presetText === undefined) setChatInput('')
    setSending(true)
    setMsgs(m => [...m, { role: 'user', content: text }, { role: 'assistant', content: '', _stream: true }])
    const ctrl = new AbortController()
    chatAbortRef.current = ctrl
    let acc = ''
    try {
      await streamNovelChat(book.id, { content: text, chapter_id: chapter?.id || '' }, (ev, d) => {
        if (ev === 'delta') {
          acc += d.text || ''
          const copy = acc
          setMsgs(m => { const c = [...m]; const last = c[c.length - 1]; if (last && last.role === 'assistant') c[c.length - 1] = { ...last, content: copy }; return c })
        } else if (ev === 'error') {
          setMsgs(m => { const c = [...m]; const last = c[c.length - 1]; if (last && last.role === 'assistant' && !last.content) c[c.length - 1] = { ...last, content: '⚠ ' + (d.message || '调用失败') }; return c })
        }
      }, ctrl.signal)
    } catch (e) {
      if (e.name !== 'AbortError') {
        setMsgs(m => { const c = [...m]; const last = c[c.length - 1]; if (last && last.role === 'assistant' && !last.content) c[c.length - 1] = { ...last, content: '⚠ ' + (e.message || '请求失败') }; return c })
      }
    }
    setMsgs(m => {
      const c = [...m]
      const last = c[c.length - 1]
      if (last && last.role === 'assistant' && last._stream) {
        const clean = Object.assign({}, last); delete clean._stream; c[c.length - 1] = clean
      }
      return c
    })
    setSending(false)
    chatAbortRef.current = null
  }

  const saveExplicitContent = async (title, content) => {
    if (!chapter) return false
    setSaveState('saving')
    try {
      const saved = await patch('/api/novel/chapters/' + chapter.id, { title, content, source: 'ai', snapshot: true })
      setChapter(saved); setDraftTitle(saved.title || ''); setDraftContent(saved.content || ''); setDirty(false); setSaveState('saved')
      const d = await loadBookDetail(book.id)
      setBook(prev => prev && prev.id === d.id ? { ...prev, chapters: d.chapters, md_preview: d.md_preview, word_count: d.word_count, chapter_count: d.chapter_count } : prev)
      return true
    } catch (e) { uiAlert('自动保存失败：' + e.message); return false }
  }

  const applyAiToChapter = async (text, action) => {
    if (!chapter || !text.trim()) return
    const ex = extractChapterFromText(text, book?.title || '')
    if (action === 'append') {
      const next = (draftContent || '').trim() + (draftContent.trim() ? '\n\n' : '') + ex.content
      setViewTab('novel')
      const ok = await saveExplicitContent(draftTitle, next)
      if (ok) notify('已插入本章末尾并同步到项目库 MD')
    } else if (action === 'replace') {
      if (!(await uiConfirm('确定用这段内容替换当前章正文吗？（原稿会自动存为历史版本，可在「历史版本」找回）', '替换正文'))) return
      setViewTab('novel')
      const ok = await saveExplicitContent(draftTitle, ex.content)
      if (ok) notify('已替换本章正文并同步到项目库 MD')
    } else if (action === 'new') {
      if (dirty) await saveChapterNow(true)
      const cleanTitle = ex.title.replace(/^第\s*\d+\s*[集章]\s*/, '') || ex.title
      const ch = await post(`/api/novel/books/${book.id}/chapters`, { title: cleanTitle, content: ex.content, after_num: chapter.num })
      const d = await loadBookDetail(book.id); setBook(d)
      setCurCid(ch.id); setViewTab('novel')
      notify(`已保存为第 ${ch.num} 集「${ch.title}」并归档到项目库`)
    }
  }

  // 目录分卷与搜索过滤
  const groupedVolumes = useMemo(() => {
    if (!book) return []
    const step = book.vol_step || 50
    const kw = chSearch.trim().toLowerCase()
    const chs = (book.chapters || []).filter(c => !kw || (c.title || '').toLowerCase().includes(kw) || String(c.num) === kw)
    const groups = []
    chs.forEach(c => {
      const vIdx = Math.floor((c.num - 1) / step)
      let g = groups.find(x => x.vIdx === vIdx)
      if (!g) { g = { vIdx, title: `第 ${vIdx + 1} 卷`, range: `第 ${vIdx * step + 1} ~ ${(vIdx + 1) * step} 集`, list: [] }; groups.push(g) }
      g.list.push(c)
    })
    return groups
  }, [book, chSearch])

  const curChs = book?.chapters || []
  const curIdx = curChs.findIndex(c => c.id === curCid)

  // AI 快捷指令
  const quickPrompts = book?.mode === 'drama'
    ? [['✨ 续写本章', '请根据当前章节剧情自然续写 800 字左右的小说正文，保持文风一致，结尾留悬念钩子。'],
      ['🎬 本集改编建议', '请从短剧改编角度分析当前这一集：核心冲突、高光场面、钩子结尾、适合删减或强化的段落。'],
      ['🪝 强化钩子', '请帮我优化本章结尾，给出 3 个更有悬念、让观众想立刻看下一集的结尾方案。'],
      ['👤 润色对白', '请检查并润色当前章人物对话，让台词更符合人物性格、更有潜台词和冲突感。']]
    : [['✨ 续写本章', '请紧接当前章节正文自然续写 800 字左右，保持原有文风与视角，不要重复已有内容。'],
      ['🖋 润色本章', '请帮我润色当前这一章，提升画面感、节奏和代入感，保留剧情走向不变，直接给出润色后的完整正文。'],
      ['🔍 扩写细节', '请针对当前章节中的高光场景做细节扩写建议，补充环境氛围、动作和心理描写。'],
      ['🧭 下集大纲', '根据前文剧情走向，帮我设计下一集的详细剧情大纲（包含开场、冲突升级、转折与结尾钩子）。']]

  return (
    <div className={'nvs-page' + (focusMode ? ' focus' : '')}>
      {toastMsg && <div className="nvs-float-toast">{toastMsg}</div>}

      {/* ---------------- 顶栏 ---------------- */}
      <div className="nvs-top">
        <div className="nvs-top-l">
          <button type="button" className="nvs-icon-btn" title={leftOpen ? '收起目录栏' : '展开目录栏'} onClick={() => setLeftOpen(v => !v)}>☰</button>
          {book ? (
            <div className="nvs-book-switch-wrap">
              <div className="nvs-book-pill" onClick={() => setBookMenuOpen(v => !v)}>
                <span className="nvs-book-emblem">📖</span>
                <div className="nvs-book-meta"><b>{book.title}</b><span>{book.chapter_count} 集 · {fmtW(book.word_count)}{book.author ? ` · ${book.author}` : ''}</span></div>
                <span className="nvs-caret">{bookMenuOpen ? '▴' : '▾'}</span>
              </div>
              {bookMenuOpen && (
                <div className="nvs-book-drop">
                  <div className="nvs-drop-search"><input placeholder="搜索书架上的小说…" value={bookSearch} onChange={e => setBookSearch(e.target.value)} autoFocus /></div>
                  <div className="nvs-drop-list">
                    {books.filter(b => !bookSearch.trim() || b.title.toLowerCase().includes(bookSearch.toLowerCase())).map(b => (
                      <div key={b.id} className={'nvs-drop-item' + (b.id === book.id ? ' active' : '')} onClick={() => selectBook(b)}>
                        <span className="nvs-drop-ic">{b.mode === 'drama' ? '🎬' : '📖'}</span>
                        <div className="nvs-drop-tx"><b>{b.title}</b><span>{b.mode === 'drama' ? '剧本模式' : '纯小说'} · {b.chapter_count} 集</span></div>
                      </div>
                    ))}
                    {!books.length && <div className="nvs-drop-empty">书架还没有小说</div>}
                  </div>
                  <div className="nvs-drop-foot">
                    <button type="button" onClick={() => { setBookMenuOpen(false); setModal('new') }}>＋ 新建小说</button>
                    <button type="button" onClick={() => { setBookMenuOpen(false); setModal('importNovel') }}>📥 导入小说</button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="nvs-top-title">小说系统 <span className="nvs-top-sub">小说创作空间 · 右侧常驻小说医生</span></div>
          )}
        </div>

        {book && (
          <div className="nvs-mode-switch-wrap">
            <div className={'nvs-mode-switch ' + book.mode + (modeBusy ? ' busy' : '')}>
              <button type="button" className={'nvs-ms-btn' + (book.mode === 'novel' ? ' active' : '')} onClick={() => switchMode('novel')}>
                <span className="nvs-ms-ic">✒️</span><div><b>纯小说模式</b><small>只归档项目库</small></div>
              </button>
              <button type="button" className={'nvs-ms-btn' + (book.mode === 'drama' ? ' active' : '')} onClick={() => switchMode('drama')}>
                <span className="nvs-ms-ic">🎬</span><div><b>剧本模式</b><small>开放外部引用</small></div>
              </button>
            </div>
            <button type="button" className="nvs-help-dot" title="两种模式有什么区别？" onClick={() => setModal('modeHelp')}>?</button>
          </div>
        )}

        <div className="nvs-top-r">
          {book && (
            <>
              <button type="button" className="nvs-btn sm ghost-kb" onClick={() => setModal('archive')} title="设置每几集一个 MD，并预览项目库归档"><span className="nvs-dot-live" />项目库 MD：{book.md_preview?.length || 0} 份</button>
              <button type="button" className="nvs-btn sm" onClick={() => setModal('settings')} title="修改书籍资料、大纲、人物设定与归档规则">⚙ 设定</button>
              <button type="button" className="nvs-btn sm" onClick={() => setModal('export')}>⬇ 导出</button>
              <button type="button" className="nvs-icon-btn danger-h" title="删除本小说（输入完整书名确认）" onClick={() => setModal('delete')}>🗑</button>
            </>
          )}
          {!book && loaded && (
            <>
              <button type="button" className="nvs-btn sm" onClick={() => setModal('importNovel')}>📥 导入小说</button>
              <button type="button" className="nvs-btn sm primary" onClick={() => setModal('new')}>＋ 新建小说</button>
            </>
          )}
          <button type="button" className="nvs-icon-btn" title={aiOpen ? '收起小说医生' : '打开小说医生'} onClick={() => setAiOpen(v => !v)}>✦</button>
        </div>
      </div>

      {/* ---------------- 剧本关联与双向同步状态条 ---------------- */}
      {book && <LinkSyncBar book={book} onRefreshBook={async () => { const d = await loadBookDetail(book.id); setBook(d); await loadBooks() }} onOpenLinkModal={() => setModal('linkProject')} />}

      {/* ---------------- 主体（小说系统内只显示小说，不显示剧本） ---------------- */}
      <div className="nvs-stage">
        <div className="nvs-stage-left">
          {loaded && !book ? (
<div className="nvs-welcome">
          <div className="nvs-w-hero">
            <div className="nvs-w-orb">📖</div>
            <h2>小说创作空间</h2>
            <p>纯粹的小说创作空间，右侧常驻「小说医生」。纯小说模式只归档项目库；需要影视化时切换为剧本模式，开放外部引用并一键转换成剧本。</p>
            <div className="nvs-w-actions">
              <button type="button" className="nvs-btn primary lg" onClick={() => setModal('new')}>＋ 新建一本小说</button>
              <button type="button" className="nvs-btn lg" onClick={() => setModal('importNovel')}>📥 导入已有小说（txt / md / docx）</button>
            </div>
          </div>
          <div className="nvs-w-modes">
            <div className="nvs-w-mcard">
              <div className="nvs-w-mtop">✒️ 纯小说模式 <span>纯粹写作 · 隐私归档</span></div>
              <p>只想安安静静写小说？选它。小说医生陪你写大纲、编正文、润色对白，正文只归档进项目库专属库的「小说」文件夹，其他功能看不到也引用不到。</p>
            </div>
            <div className="nvs-w-mcard">
              <div className="nvs-w-mtop">🎬 剧本模式 <span>开放引用 · 外部转剧本</span></div>
              <p>小说准备影视化时切过来。它只开放本小说的名字与正文供外部引用；在项目库里引用后若还没有剧本，可一键在后台把小说逐集转换成剧本。剧本在项目库「剧本」文件夹查看，小说系统里始终只看小说。</p>
            </div>
          </div>
          <div className="nvs-flow-strip">
            <div className="nvs-fs-card"><span className="nvs-fs-n">1</span><div><b>与小说医生对话或直接写作</b><p>在右侧「小说医生」里聊想法让它直接生成一本小说并自动归档，也可以手动新建或导入小说。</p></div></div>
            <div className="nvs-fs-card"><span className="nvs-fs-n">2</span><div><b>自动归档到专属项目库</b><p>自动创建同名项目库，含「小说 / 剧本 / 分镜 / 设定与大纲」文件夹，按你设定的集数合并 MD。</p></div></div>
            <div className="nvs-fs-card"><span className="nvs-fs-n">3</span><div><b>剧本模式开放外部转剧本</b><p>切到剧本模式后外部才可引用；无剧本时项目库弹出提示，后台逐集自动转换成剧本。</p></div></div>
          </div>
          {!!books.length && (
            <div className="nvs-w-shelf">
              <div className="nvs-sub-t">我的书架</div>
              <div className="nvs-shelf-grid">
                {books.map(b => (
                  <div key={b.id} className="nvs-shelf-card" onClick={() => selectBook(b)}>
                    <div className="nvs-shelf-cover"><span>{(b.title || '书').slice(0, 4)}</span></div>
                    <b>{b.title}</b><span>{b.mode === 'drama' ? '🎬 剧本模式' : '✒️ 纯小说'} · {b.chapter_count} 集 · {fmtW(b.word_count)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
          ) : book ? (
            <div className="nvs-body">
          {leftOpen && !focusMode && (
            <aside className="nvs-left">
              <div className="nvs-left-head">
                <input className="nvs-in sm" placeholder="🔍 搜索集号 / 标题…" value={chSearch} onChange={e => setChSearch(e.target.value)} />
                <div className="nvs-left-btns">
                  <button type="button" className="nvs-btn xs primary" onClick={createNewChapter} title="在当前选中的集之后插入新集">＋ 新建一集</button>
                  <button type="button" className="nvs-btn xs" onClick={() => setModal('importNovel')} title="导入整本或多集小说文件">📥 导入</button>
                </div>
              </div>
              <div className="nvs-ch-list">
                {groupedVolumes.map(g => {
                  const collapsed = volCollapsed[g.vIdx]
                  return (
                    <div className="nvs-vol-group" key={g.vIdx}>
                      <div className="nvs-vol-head" onClick={() => setVolCollapsed(s => ({ ...s, [g.vIdx]: !s[g.vIdx] }))}>
                        <span>{collapsed ? '▸' : '▾'} {g.title}</span><em>{g.list.length} 集</em>
                      </div>
                      {!collapsed && g.list.map(c => {
                        return (
                          <div key={c.id} className={'nvs-ch-row' + (c.id === curCid ? ' active' : '')} onClick={() => switchChapter(c.id)}>
                            <span className={'nvs-ch-dot' + (c.chars > 0 ? ' written' : '')} title={c.chars > 0 ? `已写 ${c.chars} 字` : '尚未写正文'} />
                            <div className="nvs-ch-tx">
                              <div className="nvs-ch-name" title={c.title}><span className="nvs-ch-name-t">{(c.title && /第\s*\d+\s*[集章]/.test(c.title)) ? c.title : `第${c.num}集${c.title ? ' ' + c.title : ''}`}</span></div>
                              <div className="nvs-ch-sub">{c.chars ? fmtW(c.chars) : '未写'}</div>
                            </div>
                            <div className="nvs-ch-ops" onClick={e => e.stopPropagation()}>
                              <button type="button" className="del" title="删除该集" onClick={() => deleteChapter(c)}>×</button>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  )
                })}
                {!groupedVolumes.length && <div className="nvs-empty-mini">没有匹配的集</div>}
              </div>
              <div className="nvs-left-foot">共 {book.chapter_count} 集 · 每 {book.md_step} 集打包一个 MD</div>
            </aside>
          )}

              <section className="nvs-center">
                {chapter ? (
                  <>
                    <div className="nvs-c-bar">
                      <div className="nvs-pure-title">📖 小说正文 <span>第 {chapter.num} 集</span></div>
                      <div className="nvs-c-bar-r">
                        <button type="button" className="nvs-btn xs primary" onClick={async () => { await saveChapterNow(true); window.dispatchEvent(new CustomEvent('novel-reader-open', { detail: { bookId: book.id, bookTitle: book.title, startChapterId: chapter.id } })) }} title="以书页视图预览阅读，支持自动翻页与有声朗读">👁 预览</button>
                        <span className={'nvs-save-tag st-' + saveState}>{saveState === 'saving' ? '⏳ 保存中…' : dirty ? '● 有未保存更改' : saveState === 'saved' ? '✓ 已自动保存并同步 MD' : '已同步项目库'}</span>
                        <button type="button" className="nvs-btn xs" onClick={() => saveChapterNow(false)} title="保存正文并立即同步项目库（Ctrl+S）">保存</button>
                        <button type="button" className="nvs-btn xs" onClick={async () => { if (await saveChapterNow(true)) { try { await patch('/api/novel/chapters/' + chapter.id, { snapshot: true }); notify('已存一份历史版本快照') } catch (e) { if (e && e.status === 404) handleMissingChapterRef.current(chapter.id, book && book.id); else toast(e.message || '存快照失败') } } }} title="手动保存一份历史快照">存快照</button>
                        <button type="button" className="nvs-btn xs" onClick={() => setModal('versions')}>历史版本</button>
                        <button type="button" className={'nvs-btn xs' + (focusMode ? ' primary' : '')} onClick={() => setFocusMode(v => !v)}>{focusMode ? '退出专注' : '专注'}</button>
                      </div>
                    </div>
                    <div className="nvs-ed-head">
                      <span className="nvs-ed-ep">第 {chapter.num} 集</span>
                      <input className="nvs-ed-title" value={draftTitle} onChange={e => { setDraftTitle(e.target.value); setDirty(true) }} placeholder="输入这一集的标题…" maxLength={60} />
                      <div className="nvs-ed-stat">{(draftContent || '').length} 字 · <label className="nvs-auto-lb"><input type="checkbox" checked={autoSave} onChange={e => setAutoSave(e.target.checked)} />自动保存</label></div>
                    </div>
                    <textarea className="nvs-ed-body" value={draftContent} onChange={e => { setDraftContent(e.target.value); setDirty(true) }} onKeyDown={e => { if (e.key === 'Tab') { e.preventDefault(); const el = e.target; const s = el.selectionStart, en = el.selectionEnd; const nv = draftContent.slice(0, s) + '　　' + draftContent.slice(en); setDraftContent(nv); setDirty(true); requestAnimationFrame(() => { el.selectionStart = el.selectionEnd = s + 2 }) } }} placeholder="从这里开始写你的小说正文……&#10;&#10;也可以直接在右侧「小说医生」里跟它聊想法、让它续写或对话生成新书。" />
                    <div className="nvs-c-foot">
                      <button type="button" className="nvs-btn xs" disabled={curIdx <= 0} onClick={() => switchChapter(curChs[curIdx - 1].id)}>← 上一集</button>
                      <span className="nvs-c-foot-mid">自动保存至小说库 · 按每 {book.md_step} 集合并归档到项目库「小说」文件夹</span>
                      <button type="button" className="nvs-btn xs" disabled={curIdx < 0 || curIdx >= curChs.length - 1} onClick={() => switchChapter(curChs[curIdx + 1].id)}>下一集 →</button>
                    </div>
                  </>
                ) : (
                  <div className="nvs-script-empty">
                    <div className="nvs-script-eic">📝</div>
                    <h3>还没有章节</h3>
                    <p>新建第一集开始创作，或者直接导入一本完整小说自动分集。</p>
                    <div className="nvs-se-btns"><button type="button" className="nvs-btn primary" onClick={createNewChapter}>＋ 新建第一集</button><button type="button" className="nvs-btn" onClick={() => setModal('importNovel')}>📥 导入小说</button></div>
                  </div>
                )}
              </section>
            </div>
          ) : (
            <div className="nvs-welcome"><div className="nvs-mini-note">正在加载小说系统…</div></div>
          )}
        </div>

        {aiOpen && !focusMode && (
          <NovelDoctorPanel
            book={book}
            books={books}
            chapter={chapter}
            onOpenBook={(bid) => { const t = books.find(x => x.id === bid); if (t) selectBook(t) }}
            onRefreshBooks={async () => { await loadBooks() }}
            onRefreshCurrent={async () => {
              if (!book) return
              const d = await loadBookDetail(book.id); setBook(d)
              if (chapter) {
                const fresh = (d.chapters || []).find(c => c.id === chapter.id)
                if (fresh) { setChapter(fresh); setDraftTitle(fresh.title); setDraftContent(fresh.content || ''); setDirty(false) }
              }
            }}
            onWriteToChapter={async (txt, mode) => {
              if (!book || !chapter) return
              if (dirty) { const ok = await saveChapterNow(true); if (!ok) return }
              try {
                if (mode === 'append') {
                  const sep = draftContent.trim() ? '\n\n' : ''
                  const nv = draftContent.trimEnd() + sep + txt.trim()
                  setDraftContent(nv)
                  await patch('/api/novel/chapters/' + chapter.id, { title: draftTitle, content: nv, snapshot: true })
                  setDirty(false); setSaveState('saved')
                  notify('已把小说医生的建议写入本章末尾并同步项目库')
                } else {
                  const r = await post(`/api/novel/books/${book.id}/chapters`, { title: txt.split('\n')[0].slice(0, 30) || `第${chapter.num + 1}集 新章`, content: txt, after_num: chapter.num })
                  const d = await loadBookDetail(book.id); setBook(d)
                  const target = (d.chapters || []).find(c => c.id === (r.chapter_id || r.id || (r.chapter && r.chapter.id))) || d.chapters?.find(c => c.num === chapter.num + 1)
                  if (target) switchChapter(target.id)
                  await loadBooks()
                  notify('已存为新的一集并同步项目库')
                }
              } catch (e) { uiAlert('写入失败：' + (e.message || e)) }
            }}
          />
        )}
      </div>

      {/* ---------------- 弹窗挂载 ---------------- */}
      {modal === 'new' && <BookFormModal book={null} onClose={() => setModal('')} onSaved={async (b) => { setModal(''); await loadBooks(); await selectBook(b); notify(`小说《${b.title}》已创建，专属项目库已建好`) }} />}
      {modal === 'settings' && book && <BookFormModal key={book.id} book={book} onClose={() => setModal('')} onSaved={async (b, isNew, keepOpen) => { if (!keepOpen) setModal(''); await loadBooks(); const d = await loadBookDetail(b.id); setBook(d); if (!keepOpen) notify(isNew ? '创建成功' : '设定已保存，项目库 MD 已自动适配同步'); else notify('已取消剧本关联，四项设定现已解锁可编辑') }} />}
      {modal === 'importNovel' && <ImportNovelModal currentBook={book} onClose={() => setModal('')} onDone={async (b, customMsg) => { setModal(''); await loadBooks(); await selectBook(b); notify(customMsg || `导入成功！共 ${b.chapter_count} 集，已自动归档项目库`) }} />}
      {(modal === 'importScript' || modal === 'pasteScript') && book && (
        <ScriptImportModal book={book} startEp={chapter?.num || 1} onClose={() => setModal('')} onDone={async () => {
          setModal('')
          const d = await loadBookDetail(book.id); setBook(d)
          if (chapter) { const sr = await get(`/api/novel/books/${book.id}/scripts/${chapter.num}`); setScriptObj(sr.script); setScriptDraft(sr.script?.content || ''); setScriptDirty(false) }
          notify('剧本已按集对齐写入' + (book.mode === 'drama' ? '，并同步到短剧工作台' : '') + '；世界观、人物与分集大纲已自动对齐到作品设定')
        }} />
      )}
      {modal === 'archive' && book && <ArchiveModal book={book} onClose={() => setModal('')} onSaved={async () => { setModal(''); const d = await loadBookDetail(book.id); setBook(d); await loadBooks(); notify(`项目库已自动适配为 ${d.md_preview.length} 个 MD 文件`) }} />}
      {modal === 'export' && book && <ExportModal book={book} onClose={() => setModal('')} />}
      {modal === 'delete' && book && <DeleteBookModal book={book} onClose={() => setModal('')} onDone={async (scope) => { setModal(''); setBook(null); setChapter(null); await loadBooks(); notify(scope === 'single' ? '已单方面删除小说正文，已生成的剧本、分镜与素材已完整保留' : '已整个永久删除小说及其全部剧本、分镜、素材与项目库文档') }} />}
      {modal === 'versions' && chapter && <VersionsModal chapter={chapter} onClose={() => setModal('')} onRestored={(ch) => { setModal(''); setChapter(ch); setDraftTitle(ch.title); setDraftContent(ch.content); setDirty(false); notify('已回滚到所选历史版本，项目库已同步') }} />}
      {modal === 'batchGen' && book && <BatchGenModal book={book} onClose={() => { setModal(''); loadBookDetail(book.id).then(setBook) }} onDone={async (silent) => { const d = await loadBookDetail(book.id); setBook(d); if (chapter) { const sr = await get(`/api/novel/books/${book.id}/scripts/${chapter.num}`); if (!scriptDirty) { setScriptObj(sr.script); setScriptDraft(sr.script?.content || '') } } }} />}
      {modal === 'linkProject' && book && <LinkProjectModal book={book} onClose={() => setModal('')} onDone={async (msg) => { setModal(''); const d = await loadBookDetail(book.id); setBook(d); if (chapter) { const sr = await get(`/api/novel/books/${book.id}/scripts/${chapter.num}`); setScriptObj(sr.script); setScriptDraft(sr.script?.content || ''); setScriptDirty(false) } await loadBooks(); notify(msg) }} />}
      {modal === 'modeHelp' && <ModeHelpModal onClose={() => setModal('')} />}
    </div>
  )
}
