import React, { useEffect, useMemo, useRef, useState } from 'react'
import { get, post, patch, del } from '../api.js'
import { toast, uiConfirm } from '../ui.js'
import AssetLightbox from './AssetLightbox.jsx'
import SmartMenu from './SmartMenu.jsx'
import ChrVariantsModal from './ChrVariantsModal.jsx'

/* 短剧工作室 · 制作素材（项目资产）：按当前集提取资产清单（LLM 素材清单分析）/ 优化提示词 / 生成资产图 */
const CATS = [['all', '全部'], ['CHR', '人物'], ['SCN', '场景'], ['PRP', '道具'], ['VFX', '视觉特效'], ['AUD', '音色素材'], ['OTHER', '其他']]
const CAT_LABEL = { CHR: '人物', SCN: '场景', PRP: '道具', VFX: '视觉特效', AUD: '音色素材', OTHER: '其他' }
const GEN_KINDS = ['CHR', 'SCN', 'PRP', 'VFX']
const LAYOUT_OPTS = ['四视图', '三视图', '多视图', '半身像', '表情组']

const catOf = (a) => {
  const k = String((a && a.kind) || '').toUpperCase()
  if (k === 'CHR' || k === 'SCN' || k === 'PRP' || k === 'VFX') return k
  if (['AUD', 'SND', 'AUDIO', 'MUSIC', 'VOICE'].includes(k)) return 'AUD'
  const p = String((a && (a.path || a.name)) || '').toLowerCase()
  if (/\.(mp3|wav|m4a|flac|ogg)$/.test(p)) return 'AUD'
  return 'OTHER'
}
const mediaOf = (a) => {
  const k = String((a && a.kind) || '').toLowerCase()
  const p = String((a && (a.path || a.name)) || '').toLowerCase()
  if (['audio', 'aud', 'snd', 'music', 'voice'].includes(k) || /\.(mp3|wav|m4a|flac|ogg)$/.test(p)) return 'audio'
  if (k === 'video' || /\.(mp4|mov|mkv|webm)$/.test(p)) return 'video'
  return 'image'
}
const isImgAsset = (a) => !!(a && a.path && !/\.(mp4|mov|mkv|webm|mp3|wav|m4a|flac|ogg|pdf|docx?|xlsx?)$/i.test(a.path || ''))
const isReady = (a) => {
  const st = (a.meta && a.meta.status) || ''
  if (st === 'generating') return false
  if (GEN_KINDS.includes(catOf(a))) return isImgAsset(a) && a.exists !== false
  return !!(a.path && a.exists !== false)
}
const readLS = (k, d) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d } catch (e) { return d } }
const writeLS = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch (e) {} }

const ImgIcon = () => (
  <svg viewBox="0 0 24 24" width="34" height="34" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="3" y="4" width="18" height="16" rx="2.5" />
    <circle cx="8.5" cy="9.5" r="1.6" />
    <path d="M4 17l5-4.5 4 3.5 3-2.5 4 3.5" />
  </svg>
)
const LockIcon = ({ open }) => (
  <svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="5" y="11" width="14" height="9" rx="2" />
    {open ? <path d="M8 11V8a4 4 0 0 1 7.5-2" /> : <path d="M8 11V8a4 4 0 0 1 8 0v3" />}
  </svg>
)
const AudioIcon = () => (
  <svg viewBox="0 0 24 24" width="34" height="34" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M9 18V6l10-2v12" />
    <circle cx="6.5" cy="18" r="2.5" />
    <circle cx="16.5" cy="16" r="2.5" />
  </svg>
)
const VideoIcon = () => (
  <svg viewBox="0 0 24 24" width="34" height="34" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="3" y="5" width="14" height="14" rx="2.5" />
    <path d="M17 10.5l4-2.5v8l-4-2.5z" />
  </svg>
)

export default function StudioAssets({ pid, cur, shots, assets, reload, setTab }) {
  const list = Array.isArray(assets) ? assets : []
  const [cat, setCat] = useState('all')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(() => new Set())
  const seenRef = useRef(new Set())
  const [busy, setBusy] = useState('')
  const [optTargets, setOptTargets] = useState([])
  const [optProg, setOptProg] = useState(null)
  const [optTick, setOptTick] = useState(0)
  const [optDoneIds, setOptDoneIds] = useState({})
  const [menuId, setMenuId] = useState('')
  const [menuAnchor, setMenuAnchor] = useState(null)
  const [variantsFor, setVariantsFor] = useState(null)
  const [edit, setEdit] = useState(null)
  const [edName, setEdName] = useState('')
  const [edPrompt, setEdPrompt] = useState('')
  const [edDesc, setEdDesc] = useState('')
  const [edNeg, setEdNeg] = useState('')
  const [edAspect, setEdAspect] = useState('follow')
  const [edPropSpec, setEdPropSpec] = useState({ mode: '', ratio: '', view: '' })
  const [propPreviews, setPropPreviews] = useState({})
  const [planAspect, setPlanAspect] = useState('')
  const [preview, setPreview] = useState(null)
  const [viewer, setViewer] = useState(null)      // { kind: 'prompt' | 'intro' | 'profile', asset }
  const [voiceFor, setVoiceFor] = useState(null)  // 选音色弹窗
  const [layoutFor, setLayoutFor] = useState(null)// 角色卡版式弹窗
  const [versionFor, setVersionFor] = useState(null)// 资产版本弹窗
  const [voiceGenFor, setVoiceGenFor] = useState(null) // 音色生成弹窗目标资产
  const [voiceText, setVoiceText] = useState('')        // 音色试听合成文本
  const [ttsReady, setTtsReady] = useState(false)       // 云端 TTS 接口是否配齐（密钥/地址/模型/音色）
  const [ttsChecked, setTtsChecked] = useState(false)
  const [localTtsCount, setLocalTtsCount] = useState(0) // 本机可运行配音工作流数
  const [localWfList, setLocalWfList] = useState([])    // 可运行的本机配音工作流列表
  const [localWfId, setLocalWfId] = useState('')
  const [voiceEngine, setVoiceEngine] = useState('auto') // cloud | local | none
  const [voiceRefOther, setVoiceRefOther] = useState('') // 本机克隆选用的其它参考音频 URL
  const [playingId, setPlayingId] = useState('')
  const audioRef = useRef(null)
  const voiceFileRef = useRef(null)
  const [voiceUpFor, setVoiceUpFor] = useState('')
  const [replaceFor, setReplaceFor] = useState(null)
  const fileRef = useRef(null)
  const reloadRef = useRef(reload)
  reloadRef.current = reload

  const toggleLock = async (a) => {
    const cur = !!((a.meta || {}).locked)
    try {
      await patch('/api/assets/' + a.id, { locked: !cur })
      toast(!cur ? `已锁定「${a.name || '资产'}」当前图（重新生成不会替换）` : `已解除锁定「${a.name || '资产'}」`)
      if (reload) await reload()
    } catch (e) { toast('操作失败：' + (e.message || e)) }
  }
  const setVoice = async (a, voiceName, voiceId) => {
    try {
      await patch('/api/assets/' + a.id, { voice: voiceName || '', voiceId: voiceId || '' })
      setVoiceFor(null)
      toast(voiceName ? `已为「${a.name || '角色'}」绑定音色：${voiceName}` : `已清除「${a.name || '角色'}」的音色`)
      if (reload) await reload()
    } catch (e) { toast('设置失败：' + (e.message || e)) }
  }
  const setLayout = async (a, label) => {
    try {
      await patch('/api/assets/' + a.id, { layout: label })
      setLayoutFor(null)
      toast(`已设置「${a.name || '角色'}」角色卡版式：${label}`)
      if (reload) await reload()
    } catch (e) { toast('设置失败：' + (e.message || e)) }
  }
  const makeVariant = async (a) => {
    setMenuId('')
    try {
      const r = await post('/api/assets/' + a.id + '/variant', {})
      toast(`已创建叙事变体：${(r && r.name) || ''}`)
      if (reload) await reload()
    } catch (e) { toast('创建变体失败：' + (e.message || e)) }
  }

  /* 新出现的资产默认勾选；已删除的取消勾选 */
  useEffect(() => {
    setSel(prev => {
      const ids = new Set(list.map(a => a.id))
      const next = new Set([...prev].filter(id => ids.has(id)))
      const seen = seenRef.current
      list.forEach(a => {
        if (!seen.has(a.id)) { seen.add(a.id); next.add(a.id) }
      })
      return next
    })
  }, [assets])

  useEffect(() => {
    if (!pid) { setPlanAspect(''); return }
    get('/api/projects/' + encodeURIComponent(pid) + '/plan/effective')
      .then(r => { const pa = ((r && r.plan && (r.plan.aspect || (r.plan.aspects && r.plan.aspects[0]))) || ''); setPlanAspect(String(pa || '')) })
      .catch(() => setPlanAspect(''))
  }, [pid])
  useEffect(() => {
    get('/api/creator/config').then(r => { setTtsReady(!!(r && r.tts && r.tts.ready)); setTtsChecked(true) }).catch(() => setTtsChecked(true))
    get('/api/post/tts-workflows').then(r => {
      const ws = ((r && r.workflows) || []).filter(w => w && w.runnable)
      setLocalWfList(ws)
      setLocalTtsCount(ws.length)
      const def = ws.find(w => w.id === 'idxtts-clone') || ws[0]
      if (def) setLocalWfId(def.id)
    }).catch(() => {})
  }, [])
  useEffect(() => () => { try { if (audioRef.current) { audioRef.current.pause(); audioRef.current = null } } catch (e) {} }, [])

  /* 有任务在生成中：定时刷新列表 */
  const anyGen = list.some(a => (a.meta && a.meta.status) === 'generating')
  useEffect(() => {
    if (!anyGen) return
    const t = setInterval(() => { if (reloadRef.current) reloadRef.current() }, 2600)
    return () => clearInterval(t)
  }, [anyGen])

  useEffect(() => {
    if (!menuId) return
    const close = (e) => { if (!(e.target.closest && e.target.closest('.sta-menu, .sta-more-wrap, .sta-fbtn.more'))) setMenuId('') }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [menuId])

  const counts = useMemo(() => {
    const m = { all: list.length }
    list.forEach(a => { const c = catOf(a); m[c] = (m[c] || 0) + 1 })
    return m
  }, [assets])

  const kw = q.trim().toLowerCase()
  const shown = list.filter(a => {
    if (cat !== 'all' && catOf(a) !== cat) return false
    if (!kw) return true
    const m = a.meta || {}
    return [a.name, m.desc, a.prompt, m.ep].some(s => String(s || '').toLowerCase().includes(kw))
  })

  const readyN = list.filter(isReady).length
  const genKinds = list.filter(a => GEN_KINDS.includes(catOf(a)))
  const pendingN = genKinds.filter(a => !isReady(a)).length
  const failedList = list.filter(a => (a.meta && a.meta.status) === 'failed' && GEN_KINDS.includes(catOf(a)))
  const audList = list.filter(a => catOf(a) === 'AUD')
  const audN = audList.length
  const selCount = list.filter(a => sel.has(a.id)).length
  const curTitle = cur ? String(cur.title || '').trim() : ''

  const toggleSel = (id) => setSel(prev => { const n = new Set(prev); if (n.has(id)) n.delete(id); else n.add(id); return n })

  const doExtract = async () => {
    if (!cur || !cur.id) { toast('请先选择当前集'); return }
    setBusy('extract')
    try {
      const r = await post(`/api/projects/${pid}/assets/extract`, { script_id: cur.id })
      toast(`已提取资产清单：新增 ${r.added} 项，更新 ${r.updated} 项`)
      if (reload) await reload()
    } catch (e) { toast(e.message || '提取失败') }
    finally { setBusy('') }
  }

  useEffect(() => {
    const isOpting = busy === 'optimize' || (typeof busy === 'string' && busy.startsWith('opt:'))
    if (!isOpting) return
    const tickTimer = setInterval(() => setOptTick(t => t + 1), 1000)
    const poll = async () => {
      try { const d = await get(`/api/projects/${pid}/assets/optimize-progress`); if (d) setOptProg(d) } catch (e) {}
    }
    poll()
    const pollTimer = setInterval(poll, 1000)
    return () => { clearInterval(tickTimer); clearInterval(pollTimer) }
  }, [busy, pid])

  const doOptimize = async () => {
    if (busy) { toast('已有优化任务正在运行，请稍候…'); return }
    const ids = list.filter(a => sel.has(a.id) && GEN_KINDS.includes(catOf(a))).map(a => a.id)
    const targets = ids.length ? ids : genKinds.map(a => a.id)
    if (!targets.length) { toast('还没有可优化的资产，请先提取资产清单'); return }
    setOptTargets(targets)
    setOptDoneIds({})
    setOptProg(null)
    setOptTick(0)
    setBusy('optimize')
    try {
      const r = await post(`/api/projects/${pid}/assets/optimize`, { ids: targets, script_id: cur?.id || '' })
      toast(`已优化 ${r.updated} 项资产提示词（图片未自动重画，点「生成/重生成」即可用新提示词出图）`)
      const flashMap = {}
      targets.forEach(id => { flashMap[id] = Date.now() })
      setOptDoneIds(flashMap)
      setTimeout(() => setOptDoneIds({}), 5000)
      if (reload) await reload()
    } catch (e) { toast(e.message || '优化失败') }
    finally { setBusy(''); setOptTargets([]); setOptProg(null) }
  }

  const optOne = async (a) => {
    setMenuId('')
    if (busy) { toast('已有优化任务正在运行，请稍候…'); return }
    setOptTargets([a.id])
    setOptDoneIds({})
    setOptProg(null)
    setOptTick(0)
    setBusy('opt:' + a.id)
    try {
      const r = await post(`/api/projects/${pid}/assets/optimize`, { ids: [a.id], script_id: cur?.id || a.meta?.script_id || '' })
      toast(`已优化「${a.name || '资产'}」的提示词（图片未自动重画，点「重生成」即可用新提示词出图）`)
      setOptDoneIds({ [a.id]: Date.now() })
      setTimeout(() => setOptDoneIds({}), 5000)
      if (reload) await reload()
    } catch (e) { toast(e.message || '优化失败') }
    finally { setBusy(''); setOptTargets([]); setOptProg(null) }
  }

  const submitGen = async (arr, tag) => {
    const todo = (arr || []).filter(a => GEN_KINDS.includes(catOf(a)) && !((a.meta && a.meta.status) === 'generating'))
    if (!todo.length) { toast('没有需要生成的资产'); return }
    setBusy(tag)
    let ok = 0, firstErr = ''
    for (const a of todo) {
      try { await post(`/api/projects/${pid}/assets/${a.id}/generate`, {}); ok += 1 }
      catch (e) { if (!firstErr) firstErr = e.message || '' }
    }
    setBusy('')
    if (ok) toast(`已提交 ${ok} 项资产生成任务`)
    if (firstErr) toast('生成失败：' + firstErr)
    if (reload) await reload()
  }
  const genAll = () => submitGen(genKinds, 'genAll')
  const genSel = () => {
    const arr = list.filter(a => sel.has(a.id))
    if (!arr.length) { toast('请先勾选要生成的资产'); return }
    submitGen(arr, 'genSel')
  }
  const retryFailed = () => submitGen(failedList, 'retry')

  const oneGen = async (a) => {
    try {
      await post(`/api/projects/${pid}/assets/${a.id}/generate`, {})
      toast(`已提交「${a.name || '资产'}」生成任务`)
      if (reload) await reload()
    } catch (e) { toast(e.message || '生成失败') }
  }

  const openEdit = (a) => {
    setMenuId('')
    setEdit(a)
    setEdName(a.name || '')
    setEdPrompt(a.prompt || '')
    setEdDesc((a.meta && a.meta.desc) || '')
    setEdNeg((a.meta && a.meta.negative) || '')
    setEdAspect((a.meta && a.meta.manual_aspect && a.meta.aspect) ? a.meta.aspect : 'follow')
    const _pi = (a.meta && a.meta.propImage) || {}
    setEdPropSpec({ mode: _pi.mode || '', ratio: _pi.ratio || '', view: _pi.view || '' })
  }
  const openPromptView = async (a) => {
    setMenuId('')
    setViewer({ kind: 'prompt', asset: a })
    if (catOf(a) === 'PRP') {
      try {
        const r = await get('/api/assets/' + encodeURIComponent(a.id) + '/prop-card-preview')
        setPropPreviews(m => ({ ...m, [a.id]: r }))
      } catch (e) { /* 预览失败不影响查看卡片原提示词 */ }
    }
  }
  const saveEdit = async () => {
    if (!edit) return
    try {
      const body = { name: edName, prompt: edPrompt, desc: edDesc, negative: edNeg }
      if (GEN_KINDS.includes(catOf(edit))) {
        if (edAspect === 'follow') body.follow_plan = true
        else body.aspect = edAspect
      }
      if (catOf(edit) === 'PRP') {
        body.prop_image = edPropSpec
        if (edAspect === 'follow') body.prop_follow_aspect = true
      }
      await patch('/api/assets/' + edit.id, body)
      toast('已保存')
      setEdit(null)
      if (reload) await reload()
    } catch (e) { toast('保存失败：' + (e.message || '')) }
  }
  const removeAsset = async (a) => {
    setMenuId('')
    const ok = await uiConfirm(`确定把资产「${a.name || '未命名'}」移出清单吗？`, '移出清单')
    if (!ok) return
    try { await del('/api/assets/' + a.id); toast('已移出清单'); if (reload) await reload() } catch (e) { toast('移出失败：' + (e.message || '')) }
  }

  const togglePlayVoice = (a) => {
    if (!a || !a.url) { toast('这张音色卡还没有绑定声音文件，可先「生成音色」或「上传」音色音频'); return }
    try {
      let au = audioRef.current
      if (!au) {
        au = new Audio(); audioRef.current = au
        au.onended = () => setPlayingId('')
        au.onerror = () => { setPlayingId('') }
      }
      if (playingId === a.id && !au.paused) { au.pause(); setPlayingId(''); return }
      au.src = a.url
      au.currentTime = 0
      const pr = au.play()
      if (pr && pr.catch) pr.catch(() => setPlayingId(''))
      setPlayingId(a.id)
    } catch (e) { toast('音频播放失败：' + (e.message || e)) }
  }
  const openVoiceGen = (a) => {
    setMenuId('')
    setVoiceGenFor(a)
    const eng = ttsReady ? 'cloud' : (localTtsCount ? 'local' : 'none')
    setVoiceEngine(eng)
    const audios = list.filter(x => x && x.path && x.exists !== false && (catOf(x) === 'AUD' || mediaOf(x) === 'audio'))
    const other = audios.find(x => x.id !== a.id)
    setVoiceRefOther(other ? other.url : '')
    const clean = String(a.name || '角色').replace(/音色$/, '').trim() || '角色'
    setVoiceText(`这世道风大雨急，你若信我，就跟我走这一遭。`)
  }
  const pickVoiceUpload = (a) => {
    setMenuId('')
    setVoiceUpFor(a.id)
    setTimeout(() => { if (voiceFileRef.current) { voiceFileRef.current.value = ''; voiceFileRef.current.click() } }, 0)
  }
  const onVoiceUpFile = async (e) => {
    const f = e.target.files && e.target.files[0]
    const aid = voiceUpFor
    setVoiceUpFor('')
    if (!f || !aid) return
    if (!/\.(mp3|wav|m4a|flac|ogg)$/i.test(f.name || '')) { toast('请选择音频文件（MP3 / WAV / M4A / FLAC / OGG）'); return }
    setBusy('vaudup:' + aid)
    try {
      const fd = new FormData()
      fd.append('file', f)
      const r = await fetch('/api/assets/' + encodeURIComponent(aid) + '/replace-file', { method: 'POST', body: fd })
      if (!r.ok) {
        let msg = r.statusText
        try { const j = await r.json(); msg = j.detail || msg } catch (err) {}
        throw new Error(msg)
      }
      const row = await r.json()
      toast('音色音频已上传并绑定到这张音色卡')
      setVoiceGenFor(null)
      if (reload) await reload()
      if (row && row.url) setTimeout(() => togglePlayVoice({ id: aid, url: row.url }), 250)
    } catch (err) { toast('上传失败：' + (err.message || err)) }
    finally { setBusy('') }
  }
  const genVoiceDo = async () => {
    const a = voiceGenFor
    if (!a) return
    if (!(voiceText || '').trim()) { toast('请先填写一句用于合成试听的声音文本'); return }
    setBusy('vgen:' + a.id)
    try {
      const body = { text: voiceText.trim(), engine: voiceEngine }
      if (voiceEngine === 'local') {
        body.workflow_id = localWfId || undefined
        const vaCur = list.find(x => x.id === a.id) || a
        if (vaCur.path && vaCur.exists !== false) body.ref_url = vaCur.url
        else if (voiceRefOther) body.ref_url = voiceRefOther
      }
      const row = await post('/api/assets/' + encodeURIComponent(a.id) + '/gen-voice', body)
      setVoiceGenFor(null)
      toast('音色已合成并绑定到这张卡，正在为你播放试听')
      if (reload) await reload()
      if (row && row.url) setTimeout(() => togglePlayVoice({ id: a.id, url: row.url }), 250)
    } catch (e) { toast('生成失败：' + (e.message || e)) }
    finally { setBusy('') }
  }
  const unbindVoice = async (a) => {
    setMenuId('')
    const ok = await uiConfirm(`确定解除音色卡「${a.name || '未命名'}」当前绑定的声音文件吗？（不会删除磁盘音频，历史版本仍可在「选择资产版本」里找回）`, '解除绑定声音')
    if (!ok) return
    try { await post('/api/assets/' + a.id + '/unbind-audio', {}); toast('已解除绑定，卡片回到未绑定声音状态'); if (reload) await reload() } catch (e) { toast('操作失败：' + (e.message || e)) }
  }

  const pickReplace = (a) => {
    setMenuId('')
    setReplaceFor(a.id)
    setTimeout(() => { if (fileRef.current) { fileRef.current.value = ''; fileRef.current.click() } }, 0)
  }
  const onReplaceFile = async (e) => {
    const f = e.target.files && e.target.files[0]
    const aid = replaceFor
    setReplaceFor(null)
    if (!f || !aid) return
    const a = list.find(x => x.id === aid)
    if (!a) return
    setBusy('replace:' + aid)
    try {
      const fd = new FormData()
      fd.append('file', f)
      const r = await fetch('/api/assets/' + encodeURIComponent(aid) + '/replace-file', { method: 'POST', body: fd })
      if (!r.ok) {
        let msg = r.statusText
        try { const j = await r.json(); msg = j.detail || msg } catch (err) {}
        throw new Error(msg)
      }
      toast(`已替换「${a.name || '资产'}」素材（原卡 / 提示词 / 镜位关联保留）`)
      if (reload) await reload()
    } catch (err) { toast('替换失败：' + (err.message || err)) }
    finally { setBusy('') }
  }

  return (
    <div className="sta-wrap">
      <div className="sta-top">
        <div className="sta-top-row">
          <div className="sta-title">项目资产</div>
          <div className="sta-counts">就绪 {readyN} · 待生成 {pendingN} · 共 {list.length} 项{audN ? `（含 ${audN} 项音色素材）` : ''}</div>
          <div className="sta-actions">
            <button className="sta-btn primary" disabled={busy === 'extract' || !cur} onClick={doExtract} title="用「接口配置 → 写作与分镜 → 素材清单分析」配置的模型分析当前集剧本/分镜，提取人物、场景、道具、特效、音色清单">
              {busy === 'extract' ? '分析中…' : '① 提取资产清单（当前集）'}
            </button>
            <button className="sta-btn" disabled={busy === 'optimize'} onClick={doOptimize} title="用「提示词优化与修正」配置的模型优化资产卡提示词">
              {busy === 'optimize' ? `优化中 ${(optProg && optProg.total) ? (Math.min(optProg.done || 0, optProg.total) + '/' + optProg.total) : (optTargets.length + '项')}…` : '② 优化资产卡提示词'}
            </button>
            <button className="sta-btn accent" disabled={busy === 'genAll'} onClick={genAll}>
              {busy === 'genAll' ? '提交中…' : '③ 生成所有资产'}
            </button>
            <button className="sta-btn" disabled={!failedList.length} onClick={retryFailed}>重试失败项{failedList.length ? `（${failedList.length}）` : ''}</button>
            <span className="sta-ratio" title="素材生成画幅默认严格跟随「创作方案」的影视画幅设置">方案画幅 {planAspect || '未设'} · 素材默认跟随</span>
            <button className="sta-btn" onClick={() => { try { localStorage.setItem('aistudio_step_assets_ack_' + pid, '1') } catch (e) {} if (setTab) setTab('director') }}>进入导演台按段生成 →</button>
          </div>
        </div>
        <div className="sta-subbar">
          <span>{readyN}/{list.length} 项就绪 · 待生成 {pendingN} 项</span>
          <span className="sta-sep" />
          <span>按需生成 · 已选 {selCount} 项</span>
          <button className="sta-mini" disabled={busy === 'genSel'} onClick={genSel}>{busy === 'genSel' ? '提交中…' : '生成所选'}</button>
          <span className="sta-cur">当前集：{curTitle || '未选择'}{curTitle ? ` · ${(shots || []).length} 镜` : ''}</span>
        </div>
      </div>

      <input ref={fileRef} type="file" accept="image/*" style={{ display: 'none' }} onChange={onReplaceFile} />
      <input ref={voiceFileRef} type="file" accept=".mp3,.wav,.m4a,.flac,.ogg,audio/*" style={{ display: 'none' }} onChange={onVoiceUpFile} />

      <div className="sta-body">
        <aside className="sta-side">
          <input className="sta-search" placeholder="搜索素材名称" value={q} onChange={e => setQ(e.target.value)} />
          {CATS.map(([k, label]) => {
            const n = k === 'all' ? counts.all : (counts[k] || 0)
            if (k !== 'all' && !n) return null
            return (
              <button key={k} className={'sta-cat' + (cat === k ? ' on' : '')} onClick={() => setCat(k)}>
                <span>{label}</span><span className="sta-cat-n">{n}</span>
              </button>
            )
          })}
        </aside>

        <div className="sta-main">
          {cat === 'AUD' ? (
            <div className={'aud-bar' + ((ttsReady || localTtsCount) ? ' ok' : '')}>
              <span className={'aud-dot' + ((ttsReady || localTtsCount) ? ' ok' : '')} />
              <div className="aud-bar-txt">
                {(ttsReady || localTtsCount)
                  ? (ttsReady ? '云端语音合成（TTS）已就绪，' : '') + (localTtsCount ? `已检测到你配置的本机配音工作流（${localWfList.map(w => w.name).slice(0, 2).join(' / ') || localTtsCount + ' 套'}）可直接生成音色` : '') + '。点卡片下方「✦ 生成音色」即可合成试听，也可直接「⇪ 上传」绑定现成音色音频。'
                  : '音色卡的「未绑定声音」是指卡片还没有绑定声音文件，不代表你的接口没配。可点「生成音色」查看云端/本机配音配置状态，或直接点「⇪ 上传」绑定本地音色音频。'}
              </div>
              {!(ttsReady || localTtsCount) ? <button className="sta-mini" onClick={() => { window.location.hash = '#/settings' }}>去检查配音接口</button> : null}
            </div>
          ) : null}
          {!shown.length ? (
            <div className="sta-empty">
              {list.length ? '没有符合筛选条件的资产' : (<>这个项目还没有资产清单<br />选择当前集后点击右上「① 提取资产清单（当前集）」，会自动分析本集需要的人物 / 场景 / 道具 / 视觉特效 / 音色素材</>)}
            </div>
          ) : (
            <div className="sta-grid">
              {shown.map(a => {
                const c = catOf(a)
                const m = a.meta || {}
                const ready = isReady(a)
                const st = m.status || ''
                const img = isImgAsset(a) && a.url
                const isChr = c === 'CHR'
                const isAud = c === 'AUD'
                const voiceName = m.voice || ''
                const voiceLabel = (() => { const t = String(voiceName || '').trim().replace(/\s*音色$/, '').trim(); return t || String(voiceName || '').trim() })()
                const isLocked = !!m.locked
                const layoutChosen = m.layout || ''
                const moreItems = (
                  <>
                    {isAud ? <button onClick={() => openVoiceGen(a)}>✦ 生成 / 重新生成音色</button> : null}
                    {isAud ? <button onClick={() => pickVoiceUpload(a)}>⇪ 上传 / 替换音色音频</button> : null}
                    {isAud && ready ? <button onClick={() => { setMenuId(''); togglePlayVoice(a) }}>{playingId === a.id ? '⏸ 暂停试听' : '▶ 试听当前声音'}</button> : null}
                    {isAud ? <button onClick={() => openEdit(a)}>编辑声线描述与名称</button> : null}
                    {isAud && a.path ? <button onClick={() => unbindVoice(a)}>解除绑定声音文件</button> : null}
                    <button onClick={() => openPromptView(a)}>查看提示词</button>
                    <button onClick={() => { setMenuId(''); setViewer({ kind: 'intro', asset: a }) }}>素材介绍</button>
                    {GEN_KINDS.includes(c) ? <button disabled={!!busy} onClick={() => optOne(a)}>{busy === 'opt:' + a.id ? '正在优化…' : (busy === 'optimize' ? '批量优化中…' : '优化描述')}</button> : null}
                    {isChr ? <button onClick={() => { setMenuId(''); setVariantsFor(a) }}>造型与服饰管理（多套造型）</button> : null}
                    {isChr ? <button onClick={() => { setMenuId(''); setViewer({ kind: 'profile', asset: a }) }}>角色档案</button> : null}
                    {isChr ? <button onClick={() => { setMenuId(''); setLayoutFor(a) }}>角色卡版式{layoutChosen ? ` · ${layoutChosen}` : ''}</button> : null}
                    {GEN_KINDS.includes(c) ? <button onClick={() => pickReplace(a)}>替换素材</button> : null}
                    {GEN_KINDS.includes(c) && (ready || isLocked) ? <button onClick={() => { setMenuId(''); toggleLock(a) }}>{isLocked ? '解除锁定（恢复可重新生成）' : '锁定当前图（防误重新生成）'}</button> : null}
                    <button onClick={() => { setMenuId(''); setVersionFor(a) }}>选择资产版本{(Array.isArray(m.versions) && m.versions.length) ? `（${m.versions.length} 个历史）` : ''}</button>
                    {isChr ? <button onClick={() => makeVariant(a)}>叙事变体（复制为新变体）</button> : null}
                    <button className="danger" onClick={() => removeAsset(a)}>移出清单</button>
                  </>
                )
                const _curOptIds = (optProg && optProg.running && Array.isArray(optProg.cur_ids)) ? optProg.cur_ids : []
                const _isOptRunning = optTargets.includes(a.id) && (_curOptIds.length ? _curOptIds.includes(a.id) : true)
                const _pendOptIds = (optProg && optProg.running && Array.isArray(optProg.pending_ids)) ? optProg.pending_ids : []
                const _isOptQueued = !_isOptRunning && optTargets.includes(a.id)
                const _qNum = _isOptQueued ? ((_pendOptIds.indexOf(a.id) >= 0 ? _pendOptIds.indexOf(a.id) + 1 : optTargets.indexOf(a.id) + 1)) : 0
                const _optFlashOn = !!optDoneIds[a.id]
                return (
                  <div key={a.id} data-aid={a.id} className={'sta-card cat-' + c + (sel.has(a.id) ? ' on' : '') + (_optFlashOn ? ' opt-flash' : '')}>
                    <div className="sta-card-h">
                      {!isAud ? <input type="checkbox" checked={sel.has(a.id)} onChange={() => toggleSel(a.id)} title="选择用于按需生成" /> : null}
                      <span className="sta-card-t" title={a.name}>{CAT_LABEL[c]} | {a.name || '未命名'} | {m.version || 'v1'}</span>
                    </div>
                    <div className="sta-tags">
                      {isAud && st !== 'generating' && st !== 'failed' ? (
                        <span className={'sta-tag ' + (ready ? 'ok' : 'warn')} title={ready ? '已绑定声音文件，可直接试听或供角色选用' : '这张音色卡尚未绑定声音文件（可点下方生成或上传），与接口是否已配置无关'}>{ready ? '声音就绪' : '未绑定声音'}</span>
                      ) : st === 'generating' ? <span className="sta-tag warn">生成中…</span>
                        : st === 'failed' ? <span className="sta-tag err">生成失败</span>
                        : (!ready && GEN_KINDS.includes(c)) ? <span className="sta-tag warn">缺卡</span> : null}
                      {GEN_KINDS.includes(c) && m.optimized ? (
                        ready ? <span className="sta-tag warn" title="提示词已修改/优化，但当前图片仍是按旧提示词生成的；点下方「重生成」即可同步">图未更新</span>
                          : <span className="sta-tag" title="提示词已按创作方案与预设规则优化，尚未生成图片">已优化</span>
                      ) : null}
                      {GEN_KINDS.includes(c) && m.manual_aspect ? <span className="sta-tag aspect warn" title="本卡手动指定画幅（不随创作方案自动变化），可在编辑资产里改回跟随方案">画幅 {m.aspect} · 手动</span> : null}
                    </div>
                    <div className="sta-thumb">
                      {isAud ? (
                        <div className="sta-aud-box" onClick={() => { if (ready) togglePlayVoice(a) }} title={ready ? '点击播放 / 暂停试听' : '尚未绑定声音文件，可生成或上传音色音频'}>
                          {ready ? <div className={'sta-aud-play' + (playingId === a.id ? ' playing' : '')}>{playingId === a.id ? '❚❚' : '▶'}</div>
                            : <div className="sta-aud-mic"><AudioIcon /></div>}
                          <div className="sta-aud-desc">{(m.desc || a.prompt || '尚未填写声线特征描述，可点「更多 → 编辑声线描述与名称」补充').trim()}</div>
                          <div className="sta-aud-sub">{playingId === a.id ? '正在播放 · 点击暂停' : (ready ? '已绑定声音 · 点击试听' : '可生成音色或上传本地音频')}</div>
                        </div>
                      ) : img ? <img src={a.url} alt="" loading="lazy" onClick={() => setPreview(a)} title="点击查看大图" />
                        : <span className={'sta-noimg md-' + mediaOf(a)}>{mediaOf(a) === 'audio' ? <AudioIcon /> : (mediaOf(a) === 'video' ? <VideoIcon /> : <ImgIcon />)}</span>}
                      {st === 'generating' ? <div className="sta-genmask">生成中…</div> : null}
                      {_isOptRunning && st !== 'generating' ? (
                        <div className="sta-optmask" role="status">
                          <div className="sta-opt-spin" />
                          <div className="sta-opt-title">正在优化提示词…</div>
                          <div className="sta-opt-sub">按创作方案与预设扩写细节 · 已用 {optTick} 秒</div>
                          <div className="sta-opt-note">仅优化文字，图片暂不变化</div>
                        </div>
                      ) : _isOptQueued && st !== 'generating' ? (
                        <div className="sta-optmask queued">
                          <div className="sta-opt-queue-ico">⏳</div>
                          <div className="sta-opt-title">排队等待优化</div>
                          <div className="sta-opt-sub">队列第 {_qNum} 位 · 轮到自动开始</div>
                        </div>
                      ) : null}
                      {_optFlashOn ? <div className="sta-optdone-bar">✓ 提示词已更新，点下方「生成/重生成」同步到图片</div> : null}
                      {ready && GEN_KINDS.includes(c) ? (
                        <button className={'sta-lock' + (isLocked ? ' on' : '')} onClick={e => { e.stopPropagation(); toggleLock(a) }} title={isLocked ? '已锁定（版本固定）：重新生成/清空/替换会先要求解锁，点击解除' : '锁定当前图（版本固定，防止被重新生成替换）'}>
                          <LockIcon open={isLocked} />
                        </button>
                      ) : null}
                    </div>
                    <div className="sta-card-f">
                      {isAud ? (
                        <div className="sta-aud-foot">
                          <div className="sta-aud-foot-r1">
                            {ready ? <button className="sta-fbtn gen" onClick={() => togglePlayVoice(a)}>{playingId === a.id ? '暂停' : '试听'}</button>
                              : <button className="sta-fbtn gen" onClick={() => openVoiceGen(a)} title="生成音色：用云端接口或本机配音工作流合成试听声音">生成音色</button>}
                            <button className={'sta-fbtn sta-mid-voice' + (ready ? ' has-voice' : '')} disabled={busy === 'vaudup:' + a.id} onClick={() => pickVoiceUpload(a)} title="上传本地 MP3/WAV 等音色音频绑定到这张卡">{busy === 'vaudup:' + a.id ? '上传中…' : (ready ? '替换音频' : '上传音频')}</button>
                            <button className="sta-fbtn more" onClick={(e) => { if (menuId === a.id) { setMenuId(''); setMenuAnchor(null) } else { setMenuAnchor(e.currentTarget.getBoundingClientRect()); setMenuId(a.id) } }}>更多</button>
                          </div>
                          {menuId === a.id && <SmartMenu anchor={menuAnchor} className="sta-menu sta-aud-menu" onClose={() => setMenuId('')}>{moreItems}</SmartMenu>}
                        </div>
                      ) : GEN_KINDS.includes(c) ? (
                        <div className="sta-aud-foot">
                          <div className="sta-aud-foot-r1">
                            <button className="sta-fbtn gen" disabled={st === 'generating'} onClick={() => oneGen(a)}>
                              {st === 'generating' ? '生成中…' : (ready ? '重生成' : '生成')}
                            </button>
                            {isChr ? <button className={'sta-fbtn sta-mid-voice' + (voiceName ? ' has-voice' : '')} onClick={() => setVoiceFor(a)} title={voiceName ? `当前音色：${voiceName}（点击更换或清除）` : '为角色选择音色素材'}>{voiceName ? `♪ ${voiceLabel}` : '♪ 选音色'}</button> : null}
                            <button className="sta-fbtn more" onClick={(e) => { if (menuId === a.id) { setMenuId(''); setMenuAnchor(null) } else { setMenuAnchor(e.currentTarget.getBoundingClientRect()); setMenuId(a.id) } }}>更多</button>
                          </div>
                          {menuId === a.id && <SmartMenu anchor={menuAnchor} className="sta-menu sta-aud-menu" onClose={() => setMenuId('')}>{moreItems}</SmartMenu>}
                        </div>
                      ) : (
                        <span className="sta-fbtn-static">其它素材</span>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>

      {/* 提示词 / 素材介绍 / 角色档案 查看弹窗 */}
      {viewer && (
        <>
          <div className="sta-modal-mask" onClick={() => setViewer(null)} />
          <div className="sta-modal">
            <div className="sta-modal-t">
              {viewer.kind === 'prompt' ? '查看提示词' : viewer.kind === 'intro' ? '素材介绍' : '角色档案'} · {CAT_LABEL[catOf(viewer.asset)]}｜{viewer.asset.name || ''}
            </div>
            {viewer.kind === 'prompt' ? (
              <>
              <div className="sta-view-pre">{(viewer.asset.prompt || '').trim() || '（暂无提示词，可先点「优化描述」或在「编辑提示词」里生成）'}</div>
              {catOf(viewer.asset) === 'PRP' ? (
                <div style={{ marginTop: 12 }}>
                  <div style={{ fontSize: 12, opacity: 0.75, marginBottom: 6 }}>实际出图提示词（出图前自动去尺寸/比例尺、去人物佩戴分句，并套用道具设定卡版式；上方素材卡原文保持不变）</div>
                  {propPreviews[viewer.asset.id] ? (
                    <>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 6 }}>
                        <span className="sta-tag">模式：{{ single: '单件', pair: '成对', set: '成套' }[propPreviews[viewer.asset.id].spec.mode] || propPreviews[viewer.asset.id].spec.mode}</span>
                        <span className="sta-tag">视图：{{ four: '四视图2×2', 'main-detail': '主视图+细节', single: '单主视图' }[propPreviews[viewer.asset.id].spec.view] || propPreviews[viewer.asset.id].spec.view}</span>
                        <span className="sta-tag">画幅：{propPreviews[viewer.asset.id].aspect}（{propPreviews[viewer.asset.id].width}×{propPreviews[viewer.asset.id].height}）</span>
                      </div>
                      <div className="sta-view-pre" data-testid="prop-final-prompt">{propPreviews[viewer.asset.id].prompt}</div>
                    </>
                  ) : <div className="sta-view-pre">正在按道具出图规则计算…</div>}
                </div>
              ) : null}
              </>
            ) : viewer.kind === 'intro' ? (
              <div className="sta-view-pre">{((viewer.asset.meta || {}).desc || '').trim() || '（暂无素材介绍/描述）'}</div>
            ) : (
              <div className="sta-view-list">
                <div><b>名称</b><span>{viewer.asset.name || '—'}</span></div>
                <div><b>版本</b><span>{(viewer.asset.meta || {}).version || 'v1'}</span></div>
                <div><b>描述</b><span>{((viewer.asset.meta || {}).desc || '—')}</span></div>
                <div><b>音色</b><span>{((viewer.asset.meta || {}).voice || '未选择')}</span></div>
                <div><b>角色卡版式</b><span>{((viewer.asset.meta || {}).layout || '默认四视图')}</span></div>
                <div><b>出图提示词</b><span className="pre">{(viewer.asset.prompt || '—')}</span></div>
              </div>
            )}
            <div className="sta-modal-foot">
              {viewer.kind === 'prompt' ? <button className="sta-btn" onClick={() => { try { navigator.clipboard.writeText(viewer.asset.prompt || ''); toast('已复制提示词') } catch (e) { toast('复制失败') } }}>复制提示词</button> : null}
              {viewer.kind === 'prompt' && catOf(viewer.asset) === 'PRP' && propPreviews[viewer.asset.id] ? <button className="sta-btn" onClick={() => { try { navigator.clipboard.writeText(propPreviews[viewer.asset.id].prompt || ''); toast('已复制实际出图提示词') } catch (e) { toast('复制失败') } }}>复制出图提示词</button> : null}
              <button className="sta-btn accent" onClick={() => setViewer(null)}>关闭</button>
            </div>
          </div>
        </>
      )}

      {/* 选音色弹窗 */}
      {voiceFor && (
        <>
          <div className="sta-modal-mask" onClick={() => setVoiceFor(null)} />
          <div className="sta-modal">
            <div className="sta-modal-t">选音色 · {voiceFor.name || '角色'}</div>
            {audN ? (
              <div className="sta-voice-list">
                {audList.map(v => {
                  const curV = ((voiceFor.meta || {}).voice || '') === v.name
                  return (
                    <button key={v.id} className={'sta-voice-item' + (curV ? ' on' : '')} onClick={() => setVoice(voiceFor, v.name, v.id)}>
                      <span className="sta-voice-n">♪ {v.name || '音色'}</span>
                      <span className="sta-voice-d">{v.prompt || (v.meta && v.meta.desc) || ''}</span>
                      {v.path && v.exists !== false ? <span className="sta-voice-play" onClick={e => { e.stopPropagation(); togglePlayVoice(v) }}>{playingId === v.id ? '⏸ 暂停' : '▶ 试听'}</span> : null}
                    </button>
                  )
                })}
              </div>
            ) : (
              <div className="sta-empty" style={{ padding: '18px 10px' }}>项目里还没有音色素材（先在「① 提取资产清单」里生成，或到素材库添加音色文件）</div>
            )}
            <div className="sta-modal-foot">
              {((voiceFor.meta || {}).voice) ? <button className="sta-btn" onClick={() => setVoice(voiceFor, '', '')}>清除已选音色</button> : null}
              <button className="sta-btn accent" onClick={() => setVoiceFor(null)}>关闭</button>
            </div>
          </div>
        </>
      )}

      {/* 生成音色弹窗 */}
      {voiceGenFor && (() => {
        const va = list.find(x => x && x.id === voiceGenFor.id) || voiceGenFor
        const vdesc = ((va.meta || {}).desc || va.prompt || '').trim()
        const vready = !!(va.path && va.exists !== false)
        const otherAuds = list.filter(x => x && x.id !== va.id && x.path && x.exists !== false && (catOf(x) === 'AUD' || mediaOf(x) === 'audio'))
        return (
          <>
            <div className="sta-modal-mask" onClick={() => busy !== 'vgen:' + va.id && setVoiceGenFor(null)} />
            <div className="sta-modal">
              <div className="sta-modal-t">生成音色 · {va.name || '未命名音色'}</div>
              <div className="sta-vdesc-box">
                <div className="sta-vdesc-h">声线特征描述 <button className="sta-mini" onClick={() => { setVoiceGenFor(null); openEdit(va) }}>修改声线描述</button></div>
                <div className="sta-vdesc-c">{vdesc || '（暂无描述，点右上「修改声线描述」填写声线年龄感、冷暖、语速等特征）'}</div>
              </div>

              {/* 引擎选择 Tab */}
              <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                {ttsReady ? <button className={'sta-btn' + (voiceEngine === 'cloud' ? ' accent' : '')} onClick={() => setVoiceEngine('cloud')}>云端接口一键合成</button> : null}
                {localTtsCount ? <button className={'sta-btn' + (voiceEngine === 'local' ? ' accent' : '')} onClick={() => setVoiceEngine('local')}>本机配音克隆生成（已就绪）</button> : null}
              </div>

              {voiceEngine === 'cloud' && ttsReady ? (
                <div className="sta-fld" style={{ marginTop: 12 }}>
                  <label>试听合成文本（用已配置的云端语音合成接口生成并自动绑定）</label>
                  <textarea className="sta-ta" rows={3} value={voiceText} onChange={e => setVoiceText(e.target.value)} placeholder="输入一句贴合该角色声线的台词，用于生成试听声音" />
                </div>
              ) : null}

              {voiceEngine === 'local' && localTtsCount ? (
                <div style={{ marginTop: 12, display: 'flex', flexDirection: 'column', gap: 9 }}>
                  <div className="sta-aud-tip" style={{ marginTop: 0, background: 'rgba(16,185,129,.05)', borderColor: 'rgba(16,185,129,.22)' }}>
                    已接入你配置好的<b>本机配音克隆工作流</b>。这类工作流靠「参考人声」克隆音色——参考哪段声音，生成出来就是哪个声线。
                  </div>
                  <div className="sta-fld" style={{ margin: 0 }}>
                    <label>配音工作流（本机可运行）</label>
                    <select className="sta-in" value={localWfId} onChange={e => setLocalWfId(e.target.value)}>
                      {localWfList.map(w => <option key={w.id} value={w.id}>{w.name || w.id}</option>)}
                    </select>
                  </div>
                  {vready ? (
                    <div className="sta-fld" style={{ margin: 0 }}>
                      <label style={{ color: '#34d399' }}>✓ 参考人声：将用这张音色卡当前绑定的音频作为参考声线（点下方可换一段）</label>
                    </div>
                  ) : null}
                  <div className="sta-fld" style={{ margin: 0 }}>
                    <label>参考人声来源（{vready ? '可选换其它参考' : '必选一个参考人声'}）</label>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <select className="sta-in" style={{ flex: 1, minWidth: 160 }} value={voiceRefOther} onChange={e => setVoiceRefOther(e.target.value)}>
                        <option value="">-- 选择项目内已有音色音频作参考 --</option>
                        {otherAuds.map(x => <option key={x.id} value={x.url}>{x.name || x.id}</option>)}
                      </select>
                      <button className="sta-btn" disabled={busy === 'vaudup:' + va.id} onClick={() => pickVoiceUpload(va)} title="上传一段 3~15 秒清晰人声样本到这张音色卡作为参考（会绑定到本卡）">⇪ 上传参考样本到本卡</button>
                    </div>
                    {vready && !voiceRefOther ? <div style={{ fontSize: 11, color: '#34d399', marginTop: 4 }}>将默认使用本卡已绑定的音频作参考。</div> : null}
                    {!vready && !voiceRefOther ? <div style={{ fontSize: 11, color: '#fbbf24', marginTop: 4 }}>本卡还没有音频：请从上方选一个已有音色音频，或点「上传参考样本到本卡」传一段清晰人声（MP3/WAV）。</div> : null}
                  </div>
                  <div className="sta-fld" style={{ margin: 0 }}>
                    <label>要让这个声线朗读的试听文本</label>
                    <textarea className="sta-ta" rows={3} value={voiceText} onChange={e => setVoiceText(e.target.value)} placeholder="输入想让这个音色说的一段话" />
                  </div>
                </div>
              ) : null}

              {voiceEngine === 'none' || (!ttsReady && !localTtsCount) ? (
                <div className="sta-aud-tip">
                  <div style={{ fontWeight: 600, color: '#fbbf24', marginBottom: 6 }}>音色卡的「未绑定声音」只代表卡片还没有声音文件，与接口是否配置无关</div>
                  <div>当前未检测到可直接调用的云端 TTS（需在「服务与接口 → 密钥配置 → 配音语音」把密钥、接口地址、模型、默认音色四项填齐），也未检测到可运行的本机配音工作流（可能正在加载节点或缺模型）。</div>
                  <div style={{ marginTop: 6 }}>如果你已经有音色样本音频（WAV / MP3），直接点下方「⇪ 上传本地音色音频」绑定即可立即试听，并在人物卡「选音色」中使用。</div>
                </div>
              ) : null}

              <div className="sta-modal-foot" style={{ flexWrap: 'wrap', gap: 8 }}>
                {voiceEngine === 'cloud' && ttsReady ? (
                  <button className="sta-btn accent" disabled={busy === 'vgen:' + va.id} onClick={genVoiceDo}>{busy === 'vgen:' + va.id ? '合成中…' : '✦ 生成并绑定声音'}</button>
                ) : voiceEngine === 'local' && localTtsCount ? (
                  <button className="sta-btn accent" disabled={busy === 'vgen:' + va.id} onClick={genVoiceDo}>{busy === 'vgen:' + va.id ? '本机克隆合成中（约 10-40 秒）…' : '✦ 用本机工作流合成音色'}</button>
                ) : (
                  <button className="sta-btn accent" disabled={busy === 'vaudup:' + va.id} onClick={() => pickVoiceUpload(va)}>{busy === 'vaudup:' + va.id ? '上传中…' : '⇪ 上传本地音色音频'}</button>
                )}
                {(!ttsReady && !localTtsCount) ? <button className="sta-btn" onClick={() => { window.location.hash = '#/settings' }}>去检查配音接口</button> : null}
                {vready ? <button className="sta-btn" onClick={() => togglePlayVoice(va)}>{playingId === va.id ? '⏸ 暂停试听' : '▶ 试听当前声音'}</button> : null}
                <button className="sta-btn" disabled={busy === 'vgen:' + va.id} onClick={() => setVoiceGenFor(null)}>关闭</button>
              </div>
            </div>
          </>
        )
      })()}

      {/* 角色卡版式弹窗 */}
      {layoutFor && (
        <>
          <div className="sta-modal-mask" onClick={() => setLayoutFor(null)} />
          <div className="sta-modal">
            <div className="sta-modal-t">角色卡版式 · {layoutFor.name || '角色'}</div>
            <div className="sta-voice-list">
              {LAYOUT_OPTS.map(op => (
                <button key={op} className={'sta-voice-item' + (((layoutFor.meta || {}).layout || '') === op ? ' on' : '')} onClick={() => setLayout(layoutFor, op)}>
                  <span className="sta-voice-n">{op}</span>
                  <span className="sta-voice-d">{op === '四视图' ? '左正面胸像特写 + 右正/侧/背全身三视图' : op === '三视图' ? '四视图版式（正/侧/背全身）' : op === '多视图' ? '含表情与细节视角' : op === '半身像' ? '近景半身定妆' : '表情组：喜 / 怒 / 哀 / 惊'}</span>
                </button>
              ))}
            </div>
            <div className="sta-modal-foot">
              <button className="sta-btn accent" onClick={() => setLayoutFor(null)}>关闭</button>
            </div>
          </div>
        </>
      )}

      {/* 资产版本弹窗 */}
      {versionFor && (() => {
        const vf = list.find(x => x && x.id === versionFor.id) || versionFor
        const vm = vf.meta || {}
        const vers = Array.isArray(vm.versions) ? vm.versions.filter(v => v && v.path) : []
        const lockedV = !!vm.locked
        const switchTo = async (p) => {
          try {
            await post('/api/assets/' + encodeURIComponent(vf.id) + '/switch-version', { path: p })
            toast('已切换资产卡版本；用到它的段已标记提示词待更新')
            setVersionFor(null)
            if (reload) await reload()
          } catch (e) { toast('切换失败：' + (e.message || e)) }
        }
        return (
          <>
            <div className="sta-modal-mask" onClick={() => setVersionFor(null)} />
            <div className="sta-modal">
              <div className="sta-modal-t">资产版本 · {vf.name || ''}</div>
              {lockedV ? <div className="sta-empty" style={{ padding: '6px 0 10px' }}>该资产卡已锁定（版本固定），解除锁定后才能切换版本</div> : null}
              <div className="sta-voice-list">
                <div className="sta-voice-item on">
                  <span className="sta-voice-n">当前图 · {vm.version || 'v1'}{vm.model ? ' · ' + vm.model : ''}</span>
                  <span className="sta-voice-d">{(vf.path || '').split('/').pop() || '（无图）'}</span>
                </div>
                {vers.map((v, i) => (
                  <button key={(v.path || '') + i} className="sta-voice-item" disabled={lockedV} onClick={() => switchTo(v.path)} title="切换为这个历史版本">
                    <span className="sta-voice-n">历史版本 {i + 1}{v.model ? ' · ' + v.model : ''}</span>
                    <span className="sta-voice-d">{(v.path || '').split('/').pop() || ''} · 点击切换</span>
                  </button>
                ))}
                {!vers.length && <div className="sta-empty" style={{ padding: '10px 4px' }}>还没有历史版本（重新生成或替换素材后，旧图会自动保留为历史版本）</div>}
              </div>
              <div className="sta-modal-foot">
                <button className="sta-btn accent" onClick={() => setVersionFor(null)}>关闭</button>
              </div>
            </div>
          </>
        )
      })()}

      {edit && (
        <>
          <div className="sta-modal-mask" onClick={() => setEdit(null)} />
          <div className="sta-modal">
            <div className="sta-modal-t">编辑资产 · {CAT_LABEL[catOf(edit)]}｜{edit.name || ''}</div>
            <div className="sta-fld"><label>名称</label><input className="sta-in" value={edName} onChange={e => setEdName(e.target.value)} /></div>
            <div className="sta-fld"><label>描述</label><input className="sta-in" value={edDesc} onChange={e => setEdDesc(e.target.value)} /></div>
            {GEN_KINDS.includes(catOf(edit)) ? (
              <div className="sta-fld"><label>{catOf(edit) === 'PRP' ? '生成画幅（选跟随时按道具规格自动判定：细长横放16:9 / 普通1:1）' : '生成画幅（默认严格跟随创作方案）'}</label>
                <select className="sta-in" value={edAspect} onChange={e => setEdAspect(e.target.value)}>
                  <option value="follow">{catOf(edit) === 'PRP' ? '跟随道具规格自动判定（推荐）' : `跟随创作方案（当前 ${planAspect || '未设'}）`}</option>
                  <option value="16:9">16:9 横屏</option>
                  <option value="9:16">9:16 竖屏</option>
                  <option value="3:4">3:4 竖图</option>
                  <option value="4:3">4:3 横图</option>
                  <option value="1:1">1:1 方图</option>
                  <option value="21:9">21:9 宽银幕</option>
                </select>
              </div>
            ) : null}
            {catOf(edit) === 'PRP' ? (
              <div className="sta-fld"><label>道具出图规格（默认自动按描述与官方预置判定，手动选择优先）</label>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8 }}>
                  <select className="sta-in" value={edPropSpec.mode} onChange={e => setEdPropSpec(s => ({ ...s, mode: e.target.value }))}>
                    <option value="">模式：自动</option><option value="single">单件 single</option><option value="pair">成对 pair</option><option value="set">成套 set</option>
                  </select>
                  <select className="sta-in" value={edPropSpec.ratio} onChange={e => setEdPropSpec(s => ({ ...s, ratio: e.target.value }))}>
                    <option value="">规格比例：自动</option><option value="1:1">1:1</option><option value="16:9">16:9</option><option value="9:16">9:16</option><option value="4:3">4:3</option><option value="3:4">3:4</option>
                  </select>
                  <select className="sta-in" value={edPropSpec.view} onChange={e => setEdPropSpec(s => ({ ...s, view: e.target.value }))}>
                    <option value="">视图：自动</option><option value="four">四视图 2×2</option><option value="main-detail">主视图+细节</option><option value="single">单主视图</option>
                  </select>
                </div>
              </div>
            ) : null}
            <div className="sta-fld"><label>{catOf(edit) === 'AUD' ? '声线提示词 / 补充描述' : '出图提示词'}</label><textarea className="sta-ta" rows={5} value={edPrompt} onChange={e => setEdPrompt(e.target.value)} placeholder={catOf(edit) === 'AUD' ? '声线年龄感、音色冷暖、语速、口音、情绪基线等' : ''} /></div>
            {catOf(edit) !== 'AUD' ? <div className="sta-fld"><label>负面提示词（可选）</label><textarea className="sta-ta" rows={2} value={edNeg} onChange={e => setEdNeg(e.target.value)} placeholder="不想要的内容 / 画质瑕疵，如：deformed hands, blurry" /></div> : null}
            <div className="sta-modal-foot">
              <button className="sta-btn" onClick={() => setEdit(null)}>取消</button>
              <button className="sta-btn accent" onClick={saveEdit}>保存</button>
            </div>
          </div>
</>
      )}

      {preview && (
        <AssetLightbox asset={preview} onClose={() => setPreview(null)} onRegen={() => { const p = preview; setPreview(null); oneGen(p) }} />
      )}
      {variantsFor ? (
        <ChrVariantsModal
          asset={variantsFor}
          onClose={() => setVariantsFor(null)}
          onChanged={async () => { if (reload) await reload() }}
        />
      ) : null}

    </div>
  )
}
