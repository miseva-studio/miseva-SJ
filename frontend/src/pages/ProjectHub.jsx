import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { get, post, patch, del, req } from '../api.js'
import { uiTypeConfirm } from '../ui.js'
import { sendProjectToCanvas } from '../projectCanvas.js'
import { cvEnsure, cvOpen, cvList as cvListApi } from '../canvasStore.js'
import DeliveryCenter from '../components/DeliveryCenter.jsx'
import HubBlueprint from '../components/HubBlueprint.jsx'
import HubSequel from '../components/HubSequel.jsx'
import { getSequelStatus, linkBookToProject, runConvertBatch, runWriteBatch } from '../sequelRunner.js'
import HubCanvasCenter from '../components/HubCanvasCenter.jsx'
import '../projectHub.css'

const EP_PREFIX_RE = /^第\s*[0-9一二三四五六七八九十百千]+\s*[集话章]\s*[·\-—_.:：、\s]*/
const stripEpPrefix = (t) => String(t || '').replace(EP_PREFIX_RE, '').trim()
const formatEpNoTitle = (n, t) => `第${n}集` + (stripEpPrefix(t) ? ' ' + stripEpPrefix(t) : '')

const TABS = [
  { key: 'overview', icon: '◈', label: '制片总览', sub: '项目全链路驾驶舱：企划、蓝图、小说、项目库与画布联动状态及卡点待办。' },
  { key: 'blueprint', icon: '✎', label: '季集蓝图与大纲', sub: '只管季集规划与每集梗概钩子，不占集数、不写正文；一键落初稿去短剧工作室扩写。' },
  { key: 'sequel', icon: '↻', label: '剧本续写', sub: '双向对齐小说与剧本集数：谁多出就把超出的扩写/改编成另一方；齐平后按方案方向续写下一集或多集。' },
  { key: 'canvas', icon: '❖', label: '画布中心', sub: '把项目按四层结构发送到画布并增量同步；管理项目画布家族与自由草稿画布。' },
  { key: 'links', icon: '🔗', label: '项目联动', sub: '小说关联、项目库绑定同步、素材与故事档案齐套检查、历史与交付入口总控。' },
]

const MOD_MAP = {
  overview: 'overview', home: 'overview',
  script: 'blueprint', episodes: 'blueprint', segments: 'blueprint', links: 'blueprint', outline: 'blueprint', blueprint: 'blueprint',
  sequel: 'sequel', continue: 'sequel',
  canvas: 'canvas', send: 'canvas',
  assets: 'links', deliver: 'links', history: 'links', bible: 'links', plan: 'links',
  storyboard: 'overview', director: 'overview', shots: 'overview',
}

const SENSITIVE_TOOLS = new Set(['send_project_to_canvas'])

const TOOL_LABELS = {
  get_project_stats: '获取项目进度统计',
  list_episodes: '列出正式剧集',
  read_episode: '读取剧集正文（只读）',
  list_shots: '查看分镜摘要（只读）',
  get_blueprint: '读取季集蓝图',
  create_blueprint_items: '新增分集大纲条目',
  save_episode_outline: '修改分集大纲',
  materialize_outline: '大纲落为正式剧集初稿',
  sync_project_kb: '同步内容到项目库',
  create_free_canvas: '新建自由画布',
  send_project_to_canvas: '发送到画布（需确认）',
  handoff_to_script_doctor: '生成剧本医生转交卡',
  get_sequel_status: '查询小说/剧本集数对齐状态',
  sequel_convert_missing: '补齐超出的小说或剧本',
  sequel_write_next: '按方案方向续写下一集/多集',
}


function fmtTime(ts) {
  const n = Number(ts || 0)
  if (!n) return '—'
  const d = new Date(n > 1e11 ? n : n * 1000)
  return d.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
}
function fmtClock(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0))
  return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0')
}
function shotStatus(s, assetsMap) {
  const a = s && s.asset_id ? assetsMap[s.asset_id] : null
  const url = (a && (a.url || a.path)) || ''
  const isVideo = !!url && (/\.(mp4|webm|mov)(\?|$)/i.test(url) || a?.kind === 'video')
  if (s?.status === 'generating') return { key: 'generating', label: '生成中', cls: 'warn' }
  if (s?.status === 'failed') return { key: 'failed', label: '上次生成失败', cls: 'bad' }
  if (s?.status === 'done' && url) return { key: 'done', label: isVideo ? '已出视频' : '已出画面', cls: 'ok', url, isVideo }
  if (url) return { key: 'done', label: '已有画面', cls: 'ok', url, isVideo }
  return { key: 'todo', label: '待生成', cls: 'mut', url: '', isVideo: false }
}

const AI_SKILLS = [
  { icon: '✎', title: '规划本季分集大纲', desc: '按季集规划生成分集梗概与钩子（只写大纲）', prompt: '请作为制片统筹助理，为当前项目第 1 季规划 8 集分集大纲：先调 get_project_stats 和 get_blueprint 了解已有剧集，再按悬疑/逆袭节奏写每集梗概和结尾钩子，调用 create_blueprint_items 写入蓝图（不要直接创建正式剧本正文）。' },
  { icon: '◈', title: '盘点进度与联动卡点', desc: '检查剧本、项目库、画布同步哪里掉队了', prompt: '帮我盘点当前项目的整体进度：正式剧集与分集大纲各有多少、项目库绑定与同步情况、画布是否已发送。列出最值得马上处理的 3 个卡点与建议动作。' },
  { icon: '❖', title: '发送到画布并建草稿', desc: '同步四层项目画布，新建一张灵感自由画布', prompt: '帮我把当前项目按增量合并方式发送到画布（先不同步跳转页面，open_canvas 填 false），完成后告诉我画布同步结果，再新建一张叫「制片灵感草稿」的自由画布。' },
  { icon: '🩺', title: '剧情问题转交剧本医生', desc: '把修改需求整理成一键转交卡片', prompt: '用户需要修改剧本正文：请先调 list_episodes 看看当前剧集结构，然后告诉我你建议先改哪一集、为什么，并通过 handoff_to_script_doctor 工具生成一张转交卡片，让我一键去短剧工作室找剧本医生处理。' },
]

const SEQUEL_AI_SKILLS_BOTH = [
  { icon: '⚖', title: '检查差距并一键对齐', desc: '谁集数多就把超出的转给另一方', prompt: '请先调用 get_sequel_status 检查当前项目剧本与小说的集数差异。如果剧本比小说多，调用 sequel_convert_missing（direction=script_to_novel）把超出的剧本扩写转换成小说；如果小说比剧本多，调用 sequel_convert_missing（direction=novel_to_script）把超出的章节改编成剧本。如果已齐平，直接告诉我当前共同进度。' },
  { icon: '✦', title: '按方案续写 1 集（双方同步）', desc: '同时产出第 N+1 集剧本与对应小说', prompt: '请先调 get_sequel_status 确认两边集数是否齐平：若已齐平，调用 sequel_write_next（target=both, count=1）按创作方案方向续写下一集剧本并同步扩写为对应小说；若还没齐平，先调 sequel_convert_missing 把超出的补齐。' },
  { icon: '↻', title: '连续续写 3 集新剧情', desc: '按创作方案方向连续推进 3 集', prompt: '请调 get_sequel_status 检查对齐状态，然后在两边齐平的基础上调用 sequel_write_next（target=both, count=3, hint=""）连续续写 3 集新剧情并同步小说，注意集与集之间的剧情衔接和结尾钩子。' },
  { icon: '📖', title: '只续写小说或剧本（单边）', desc: '自定义只推进其中一边', prompt: '我想单独续写其中一方：请先调 get_sequel_status 看看当前状态，然后告诉我怎么分别续写剧本或小说（单用 sequel_write_next 的 target=script 或 target=novel），并问我这次想先写哪一方、写几集。' },
]

const SEQUEL_AI_SKILLS_SCRIPT = [
  { icon: '✦', title: '按方案续写 1 集剧本', desc: '无需小说，直接按方案写下一集', prompt: '当前是纯剧本模式（不绑定小说）。请直接调用 sequel_write_next（target=script, count=1）按创作方案方向续写下一集剧本，写完后简要说明这一集的剧情亮点与结尾钩子。' },
  { icon: '↻', title: '连续续写 3 集剧本', desc: '连续推进 3 集，注意剧情衔接', prompt: '当前是纯剧本模式（不绑定小说）。请调用 sequel_write_next（target=script, count=3）连续续写 3 集新剧本，注意集与集之间的剧情衔接和每集结尾钩子，不需要关联小说。' },
  { icon: '📋', title: '盘点现有剧本再续写', desc: '先看已有集数与进度，再续写下一集', prompt: '请先调用 list_episodes 或 get_sequel_status 看看当前项目剧本写到第几集、方案方向是什么，然后用 sequel_write_next（target=script, count=1）续写下一集剧本。当前是纯剧本模式，不要要求关联小说。' },
  { icon: '💡', title: '带指定方向续写下一集', desc: '在输入框补充你想要的剧情方向', prompt: '我想补充一个方向来续写下一集剧本（当前是纯剧本模式，只写剧本 target=script，不碰小说）：请问我这次想加入什么剧情冲突或发展方向，然后调用 sequel_write_next（target=script, count=1, hint=我的方向）来续写。' },
]


export default function ProjectHub({ pid, project, projects, setProject, query }) {
  const [tab, setTab] = useState(() => {
    try { return MOD_MAP[new URLSearchParams(query || '').get('mod')] || 'overview' } catch (e) { return 'overview' }
  })
  useEffect(() => {
    try {
      const m = new URLSearchParams(query || '').get('mod')
      if (m && MOD_MAP[m]) setTab(MOD_MAP[m])
    } catch (e) {}
  }, [query])

  const [scripts, setScripts] = useState([])
  const [shots, setShots] = useState([])
  const [assets, setAssets] = useState([])
  const [canvases, setCanvases] = useState([])
  const [plan, setPlan] = useState(null)
  const [historyRows, setHistoryRows] = useState([])
  const [loading, setLoading] = useState(false)
  const [toastMsg, setToastMsg] = useState('')

  const toast = useCallback((msg) => {
    setToastMsg(String(msg || ''))
    clearTimeout(toast._t)
    toast._t = setTimeout(() => setToastMsg(''), 3200)
  }, [])

  const assetsMap = useMemo(() => {
    const m = {}
    assets.forEach(a => { m[a.id] = a })
    return m
  }, [assets])
  const scriptsMap = useMemo(() => {
    const m = {}
    scripts.forEach(s => { m[s.id] = s })
    return m
  }, [scripts])

  const loadAll = useCallback(async (silent) => {
    if (!pid) return
    if (!silent) setLoading(true)
    try {
      const [sc, sh, as, cv] = await Promise.all([
        get(`/api/projects/${pid}/scripts?light=1`).catch(() => []),
        get(`/api/projects/${pid}/shots`).catch(() => []),
        get(`/api/assets?project_id=${encodeURIComponent(pid)}`).catch(() => []),
        get('/api/canvases?light=1').catch(() => []),
      ])
      const scList = Array.isArray(sc) ? sc : []
      const sids = new Set(scList.map(s => s.id))
      setScripts(scList)
      setShots(Array.isArray(sh) ? sh.filter(x => !x.project_id || x.project_id === pid) : [])
      setAssets(Array.isArray(as) ? as.filter(a => !a.project_id || a.project_id === pid) : [])
      const serverCvs = Array.isArray(cv) ? cv : []
      let localCvs = []
      try {
        localCvs = (cvListApi() || []).filter(x => x && (
          x.project_id === pid || x.id === `cv_root_${pid}` || x.id === `cv_tree_${pid}` ||
          ((x.id || '').startsWith('cv_ep_') && sids.has(x.id.slice(6)))
        ))
      } catch (e) {}
      const mergedMap = {}
      serverCvs.forEach(x => { if (x && x.id) mergedMap[x.id] = x })
      localCvs.forEach(x => { mergedMap[x.id] = { ...(mergedMap[x.id] || {}), ...x } })
      setCanvases(Object.values(mergedMap).filter(x =>
        x.project_id === pid || x.id === `cv_root_${pid}` || x.id === `cv_tree_${pid}` ||
        ((x.id || '').startsWith('cv_ep_') && sids.has(x.id.slice(6)))
      ))
    } finally {
      if (!silent) setLoading(false)
    }
  }, [pid])

  useEffect(() => {
    setPlan(null); setHistoryRows([]); setShotDraft({}); setSelShotId(''); setChecked({}); setEpId('')
    loadAll()
    if (!pid) return
    get(`/api/projects/${pid}/plan`).then(setPlan).catch(() => {})
    get(`/api/projects/${pid}/script-history`).then(r => setHistoryRows(Array.isArray(r) ? r : [])).catch(() => {})
  }, [pid, loadAll])

  // 有分镜生成中时自动轮询刷新
  const anyGenerating = useMemo(() => shots.some(s => s.status === 'generating'), [shots])
  useEffect(() => {
    if (!anyGenerating) return
    const t = setInterval(() => loadAll(true), 3000)
    return () => clearInterval(t)
  }, [anyGenerating, loadAll])

  const switchTab = (t) => {
    setTab(t)
    try {
      const modParam = { blueprint: 'blueprint', sequel: 'sequel', canvas: 'canvas', links: 'links', overview: 'overview' }[t] || 'overview'
      if ((location.hash || '').includes('#/project')) {
        const next = `#/project?mod=${modParam}`
        if (location.hash !== next) window.history.replaceState(null, '', next)
      }
    } catch (e) {}
  }

  const goScripts = () => { location.hash = '#/scripts' }

  /* ---------------- 制片总控台：蓝图 / 联动状态 ---------------- */
  const [blueprint, setBlueprint] = useState({})
  const [kbInfo, setKbInfo] = useState(null)
  const [novelLink, setNovelLink] = useState(null)
  const [segmentsAll, setSegmentsAll] = useState([])
  const [bibleInfo, setBibleInfo] = useState(null)
  const [kbSyncBusy, setKbSyncBusy] = useState(false)

  useEffect(() => {
    if (!pid) return
    let alive = true
    get(`/api/projects/${encodeURIComponent(pid)}/blueprint`).then(r => { if (alive) setBlueprint(r && typeof r === 'object' ? r : {}) }).catch(() => { if (alive) setBlueprint({}) })
    get('/api/kb').then(r => { if (alive) { const arr = Array.isArray(r) ? r : []; setKbInfo(arr.find(k => k.project_id === pid) || null) } }).catch(() => {})
    get('/api/novel/books').then(r => {
      if (!alive) return
      const arr = Array.isArray(r) ? r : ((r && (r.items || r.books)) || [])
      setNovelLink(arr.find(b => b && (b.link_spid === pid || b.drama_pid === pid)) || null)
    }).catch(() => {})
    get(`/api/projects/${encodeURIComponent(pid)}/segments`).then(r => { if (alive) setSegmentsAll(Array.isArray(r) ? r : ((r && r.segments) || [])) }).catch(() => {})
    get(`/api/projects/${encodeURIComponent(pid)}/bible`).then(r => { if (alive) setBibleInfo(r && typeof r === 'object' ? (r.bible || r) : null) }).catch(() => {})
    return () => { alive = false }
  }, [pid])

  const saveBlueprint = async (nextBp) => {
    const saved = await post(`/api/projects/${encodeURIComponent(pid)}/blueprint`, nextBp)
    setBlueprint(saved || nextBp)
    return saved || nextBp
  }

  const reloadScriptsOnly = useCallback(async () => {
    if (!pid) return
    const sc = await get(`/api/projects/${encodeURIComponent(pid)}/scripts?light=1`).catch(() => [])
    if (Array.isArray(sc)) setScripts(sc)
    loadAll(true)
  }, [pid, loadAll])

  /* 跳短剧工作室剧本页：切到指定集（可选预填剧本医生输入框，不自动发送） */
  const goStudioWithHandoff = (scriptId, text, menu = 'script') => {
    try {
      sessionStorage.setItem('miseva_doctor_handoff', JSON.stringify({ scriptId: scriptId || '', text: text || '', ts: Date.now() }))
      window.dispatchEvent(new CustomEvent('miseva-doctor-handoff'))
    } catch (e) {}
    location.hash = '#/scripts?tab=' + encodeURIComponent(menu || 'script')
  }

  const syncProjectKbUI = async () => {
    if (!kbInfo) { toast('当前项目还没绑定项目库'); return }
    setKbSyncBusy(true)
    try {
      await post(`/api/projects/${encodeURIComponent(pid)}/kb-sync`, {})
      toast('已同步项目最新内容到项目库')
      const r = await get('/api/kb').catch(() => [])
      if (Array.isArray(r)) setKbInfo(r.find(k => k.project_id === pid) || null)
    } catch (e) { toast('同步失败：' + (e?.message || e)) } finally { setKbSyncBusy(false) }
  }

  /* ---------------- 发送到画布 ---------------- */
  const [sendOpen, setSendOpen] = useState(false)
  const [sendScope, setSendScope] = useState('project')
  const [sendSid, setSendSid] = useState('')
  const [sendOpenAfter, setSendOpenAfter] = useState(true)
  const [sendingCv, setSendingCv] = useState(false)

  const doSendToCanvas = async (scope = sendScope, sid = sendSid, openAfter = sendOpenAfter) => {
    if (!pid) { toast('请先选择一个项目'); return '' }
    setSendingCv(true)
    try {
      const rootId = await sendProjectToCanvas(pid, { projectName: project?.name || '' })
      const targetId = (scope === 'episode' && sid) ? `cv_ep_${sid}` : (rootId || `cv_root_${pid}`)
      cvEnsure(targetId, scope === 'episode' && sid ? `${project?.name || ''}·${scriptsMap[sid]?.title || '单集'}画布` : `${project?.name || ''} · 项目画布`, 'project', pid, pid)
      toast('已发送到画布' + (openAfter ? '，正在打开…' : '！'))
      if (openAfter) setTimeout(() => cvOpen(targetId), 350)
      loadAll(true)
      return targetId
    } catch (e) {
      toast('发送画布失败：' + (e?.message || e))
      return ''
    } finally {
      setSendingCv(false)
    }
  }

  const createFreeCanvas = async (title) => {
    const t = (title || '').trim() || `自由画布 ${canvases.filter(c => !String(c.id).startsWith('cv_')).length + 1}`
    const cid = 'c' + Date.now() + Math.floor(Math.random() * 900)
    const nodes = [{
      id: 'n_welcome_' + Date.now(), type: 'text', x: 120, y: 110, w: 340, h: 190,
      text: '从这里开始搭建你的画面草稿…\n\n提示：右键空白处可新建图片/文本/视频节点；点右下角「✦ 与 AI 对话」可让画布专属助手帮你排版和生成。',
    }]
    cvEnsure(cid, t, 'hub_free', pid, pid)
    try { localStorage.setItem(`aistudio_canvas_nodes_${cid}`, JSON.stringify(nodes)); localStorage.setItem(`aistudio_canvas_edges_${cid}`, '[]') } catch (e) {}
    await req(`/api/canvases/${encodeURIComponent(cid)}`, {
      method: 'PUT',
      body: JSON.stringify({ title: t, project_id: pid, source_type: 'hub_free', source_id: pid, nodes, edges: [] }),
    })
    loadAll(true)
    return cid
  }

  /* ---------------- 剧集与剧本 ---------------- */
  const [epId, setEpId] = useState('')
  const [epFull, setEpFull] = useState(null)
  const [epTitle, setEpTitle] = useState('')
  const [epBody, setEpBody] = useState('')
  const [epDirty, setEpDirty] = useState(false)
  const [epSaving, setEpSaving] = useState(false)
  const [epCreateOpen, setEpCreateOpen] = useState(false)
  const [newEpTitle, setNewEpTitle] = useState('')
  const [newEpBody, setNewEpBody] = useState('')

  useEffect(() => {
    if (tab !== 'episodes' || !pid) return
    const targetId = epId && scripts.some(s => s.id === epId) ? epId : (scripts[0]?.id || '')
    if (!targetId) { setEpFull(null); setEpTitle(''); setEpBody(''); return }
    if (targetId !== epId) setEpId(targetId)
    let alive = true
    get(`/api/scripts/${targetId}`).then(r => {
      if (!alive || !r) return
      setEpFull(r); setEpTitle(r.title || ''); setEpBody(r.content || ''); setEpDirty(false)
    }).catch(() => {})
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, epId, scripts, pid])

  const epIdxCur = scripts.findIndex(s => s.id === epId)
  const epNoCur = epIdxCur >= 0 ? epIdxCur + 1 : 1

  const saveEpisode = async () => {
    if (!epId || !epFull) return
    if (!epBody.trim()) { toast('正文不能为空'); return }
    setEpSaving(true)
    try {
      await patch(`/api/scripts/${epId}`, { title: formatEpNoTitle(epNoCur, epTitle), content: epBody })
      setEpDirty(false)
      toast('剧集已保存，已自动记入历史版本')
      await loadAll(true)
      get(`/api/projects/${pid}/script-history`).then(r => setHistoryRows(Array.isArray(r) ? r : [])).catch(() => {})
    } catch (e) { toast('保存失败：' + (e?.message || e)) } finally { setEpSaving(false) }
  }

  const createEpisodeUI = async () => {
    const title = newEpTitle.trim() || `第${scripts.length + 1}集`
    if (!newEpBody.trim()) { toast('请输入剧集正文（不能为空）'); return }
    try {
      const row = await post(`/api/projects/${pid}/scripts`, { title, content: newEpBody })
      setNewEpTitle(''); setNewEpBody(''); setEpCreateOpen(false)
      await loadAll(true)
      if (row?.id) setEpId(row.id)
      toast('已新建剧集《' + title + '》')
    } catch (e) { toast('新建失败：' + (e?.message || e)) }
  }

  const deleteEpisodeUI = async (s) => {
    const fullTitle = s.title || '未命名'
    if (!(await uiTypeConfirm(`永久删除剧集《${fullTitle}》吗？该集的分镜、生成素材（含文件）及历史记录都会一并彻底删除，不可恢复。请输入完整剧集名称确认：`, fullTitle, '永久删除'))) return
    try {
      await del(`/api/scripts/${s.id}?confirm_name=${encodeURIComponent(fullTitle)}`)
      toast('已永久删除《' + fullTitle + '》')
      await loadAll(true)
    } catch (e) { toast('删除失败：' + (e?.message || e)) }
  }

  /* ---------------- 分镜镜头工作台 ---------------- */
  const [shotEpFilter, setShotEpFilter] = useState('all')
  const [shotSearch, setShotSearch] = useState('')
  const [selShotId, setSelShotId] = useState('')
  const [checked, setChecked] = useState({})
  const [shotDraft, setShotDraft] = useState({}) // id -> {prompt, duration}
  const [genBusy, setGenBusy] = useState({})
  const [batchConfirm, setBatchConfirm] = useState(null)
  const [shotCreateOpen, setShotCreateOpen] = useState(false)
  const [newShotForm, setNewShotForm] = useState({ script_id: '', title: '', prompt: '', duration: 4 })
  const [showCap, setShowCap] = useState(true)
  const [playing, setPlaying] = useState(false)
  const [playProgress, setPlayProgress] = useState(0)
  const [stageFull, setStageFull] = useState(false)
  const videoRef = useRef(null)

  const filteredShots = useMemo(() => {
    const kw = shotSearch.trim().toLowerCase()
    return shots.filter(s => {
      if (shotEpFilter !== 'all' && s.script_id !== shotEpFilter) return false
      if (kw && !`${s.title || ''} ${s.prompt || ''} ${s.description || ''} ${s.scene || ''}`.toLowerCase().includes(kw)) return false
      return true
    })
  }, [shots, shotEpFilter, shotSearch])

  const curShot = useMemo(() => {
    if (!filteredShots.length) return null
    return filteredShots.find(s => s.id === selShotId) || filteredShots[0]
  }, [filteredShots, selShotId])

  useEffect(() => {
    if (curShot && curShot.id !== selShotId) { setSelShotId(curShot.id); setPlayProgress(0) }
  }, [curShot, selShotId])

  const curInfo = curShot ? shotStatus(curShot, assetsMap) : { label: '', url: '', isVideo: false, cls: 'mut', key: 'todo' }
  const curDur = Math.max(1, Number(curShot?.duration) || 3)

  // 播放计时器：有视频时跟随 video 进度，无视频/图片时按镜头时长轮播（预排连播）
  useEffect(() => {
    if (!playing || !curShot) return
    let last = performance.now()
    const t = setInterval(() => {
      const now = performance.now()
      const dt = (now - last) / 1000
      last = now
      const v = videoRef.current
      if (curInfo.isVideo && v && v.duration) {
        const p = v.currentTime / v.duration
        setPlayProgress(Math.min(1, p))
        if (v.ended) advanceShot()
        return
      }
      setPlayProgress(prev => {
        const next = prev + dt / curDur
        if (next >= 1) {
          setTimeout(() => advanceShot(), 0)
          return 1
        }
        return next
      })
    }, 80)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, curShot?.id, curDur, curInfo.isVideo])

  const advanceShot = () => {
    const idx = filteredShots.findIndex(s => s.id === curShot?.id)
    if (idx < 0) return
    if (idx + 1 < filteredShots.length) {
      setSelShotId(filteredShots[idx + 1].id)
      setPlayProgress(0)
    } else {
      setPlayProgress(1)
      setPlaying(false)
      toast('预排连播已播放完本轮全部镜头')
    }
  }

  const moveShot = async (s, dir) => {
    const list = shots.filter(x => x.script_id === s.script_id).slice().sort((a, b) => (Number(a.idx) || 0) - (Number(b.idx) || 0))
    const i = list.findIndex(x => x.id === s.id)
    const j = i + dir
    if (i < 0 || j < 0 || j >= list.length) { toast('已经在' + (dir < 0 ? '最前' : '最后') + '了'); return }
    try {
      await patch(`/api/shots/${s.id}`, { idx: Number(list[j].idx) || (j + 1) })
      await patch(`/api/shots/${list[j].id}`, { idx: Number(s.idx) || (i + 1) })
      await loadAll(true)
      toast('镜头顺序已调整')
    } catch (e) { toast('调整失败：' + (e?.message || e)) }
  }

  const saveShotDraft = async (s) => {
    const d = shotDraft[s.id]
    if (!d) return
    const body = {}
    if (d.prompt !== undefined && d.prompt !== (s.prompt || '')) body.prompt = d.prompt
    if (d.duration !== undefined && String(d.duration) !== String(s.duration || '')) {
      const n = Number(d.duration)
      if (n > 0 && n <= 600) body.duration = String(Math.round(n))
    }
    if (!Object.keys(body).length) return
    try {
      await patch(`/api/shots/${s.id}`, body)
      setShots(prev => prev.map(x => x.id === s.id ? { ...x, ...body } : x))
      setShotDraft(prev => { const n = { ...prev }; delete n[s.id]; return n })
      toast('镜头已保存')
    } catch (e) { toast('保存失败：' + (e?.message || e)) }
  }

  const genOneShot = async (s) => {
    if (!s) return
    setGenBusy(p => ({ ...p, [s.id]: true }))
    try {
      const pr = String(shotDraft[s.id]?.prompt ?? s.prompt ?? '').trim()
      if (!pr) { toast('画面提示词为空，请先填写或生成提示词后再出图'); return }
      if (pr !== (s.prompt || '')) {
        await patch(`/api/shots/${s.id}`, { prompt: pr })
      }
      await post(`/api/shots/${s.id}/generate`, { prompt: pr })
      toast('已提交出图任务，生成完成后会自动显示')
      await loadAll(true)
    } catch (e) {
      toast('提交失败：' + (e?.message || e))
    } finally {
      setGenBusy(p => { const n = { ...p }; delete n[s.id]; return n })
    }
  }

  const startBatchGenerate = () => {
    const checkedIds = Object.keys(checked).filter(k => checked[k])
    let targets = checkedIds.length ? shots.filter(s => checkedIds.includes(s.id)) : filteredShots.filter(s => s.status !== 'done' && s.status !== 'generating')
    const beforeN = targets.length
    targets = targets.filter(s => String(shotDraft[s.id]?.prompt ?? s.prompt ?? '').trim()).slice(0, 15)
    if (!targets.length) { toast('没有可提交的镜头：画面提示词为空不可生成，请先填写或生成提示词'); return }
    if (targets.length < beforeN) toast(`已自动跳过 ${beforeN - targets.length} 个无画面提示词的镜头`)
    setBatchConfirm(targets)
  }

  const runBatchGenerate = async () => {
    const targets = batchConfirm || []
    setBatchConfirm(null)
    let ok = 0, fail = 0
    for (const s of targets) {
      try {
        const pr = String(shotDraft[s.id]?.prompt ?? s.prompt ?? '').trim()
        if (!pr) { fail++; continue }
        await post(`/api/shots/${s.id}/generate`, { prompt: pr })
        ok++
      } catch (e) { fail++ }
    }
    toast(`批量出图已提交 ${ok} 个${fail ? '，失败 ' + fail + ' 个' : ''}，完成后自动刷新画面`)
    await loadAll(true)
  }

  const createShotUI = async () => {
    const sid = newShotForm.script_id || (shotEpFilter !== 'all' ? shotEpFilter : scripts[0]?.id)
    if (!sid) { toast('请先创建至少一集剧集'); return }
    if (!newShotForm.prompt.trim()) { toast('请填写画面提示词'); return }
    try {
      const r = await post('/api/project-hub/shots/batch', {
        project_id: pid, script_id: sid,
        items: [{ title: newShotForm.title || '新镜头', prompt: newShotForm.prompt.trim(), description: newShotForm.prompt.trim(), duration: newShotForm.duration || 4 }],
      })
      setShotCreateOpen(false)
      setNewShotForm({ script_id: '', title: '', prompt: '', duration: 4 })
      await loadAll(true)
      if (r?.shots?.[0]?.id) { setSelShotId(r.shots[0].id); setShotEpFilter('all') }
      toast('已新增分镜镜头')
    } catch (e) { toast('新增失败：' + (e?.message || e)) }
  }

  const open3DPreview = async () => {
    try {
      toast('已同步并打开项目画布，在画布工具栏点「3D 导演台」即可进行 3D 预演')
      await doSendToCanvas('project', '', false)
      cvOpen(`cv_root_${pid}`)
    } catch (e) { toast('打开失败：' + (e?.message || e)) }
  }

  /* ---------------- 素材总库 ---------------- */
  const [assetKind, setAssetKind] = useState('all')
  const [assetSearch, setAssetSearch] = useState('')
  const filteredAssets = useMemo(() => {
    const kw = assetSearch.trim().toLowerCase()
    return assets.filter(a => {
      if (assetKind !== 'all') {
        const k = String(a.kind || '') + ' ' + String(a.category || '')
        if (assetKind === 'character' && !/角色|character|人物|角色参考/.test(k)) return false
        if (assetKind === 'scene' && !/场景|scene|背景|场景参考/.test(k)) return false
        if (assetKind === 'prop' && !/道具|prop/.test(k)) return false
        if (assetKind === 'other' && /角色|character|人物|场景|scene|背景|道具|prop/.test(k)) return false
      }
      if (kw && !`${a.name || ''} ${a.prompt || ''}`.toLowerCase().includes(kw)) return false
      return true
    })
  }, [assets, assetKind, assetSearch])

  const renameAssetUI = async (a) => {
    const name = window.prompt('修改素材名称：', a.name || '')
    if (!name || !name.trim() || name.trim() === a.name) return
    try {
      await patch(`/api/assets/${a.id}`, { name: name.trim() })
      setAssets(prev => prev.map(x => x.id === a.id ? { ...x, name: name.trim() } : x))
      toast('素材已重命名')
    } catch (e) { toast('重命名失败：' + (e?.message || e)) }
  }

  /* ---------------- 历史与交付 ---------------- */
  const [dcOpen, setDcOpen] = useState(false)
  const [planVers, setPlanVers] = useState([])
  useEffect(() => {
    if (tab !== 'history' || !pid) return
    get(`/api/projects/${pid}/script-history`).then(r => setHistoryRows(Array.isArray(r) ? r : [])).catch(() => {})
    get(`/api/projects/${pid}/plan/versions`).then(r => setPlanVers(Array.isArray(r?.versions) ? r.versions : [])).catch(() => {})
  }, [tab, pid])
  const restoreHistory = async (h) => {
    if (!window.confirm(`确定把《${h.title}》在 ${fmtTime(h.created_at)} 的版本恢复为当前正文吗？当前正文会先自动备份到历史里，可再次恢复。`)) return
    try {
      await patch(`/api/scripts/${h.script_id}`, { title: h.title, content: h.content })
      toast('已恢复该历史版本（原正文已自动备份）')
      await loadAll(true)
      get(`/api/projects/${pid}/script-history`).then(r => setHistoryRows(Array.isArray(r) ? r : [])).catch(() => {})
    } catch (e) { toast('恢复失败：' + (e?.message || e)) }
  }

  /* ---------------- 项目专属 Agent ---------------- */
  const [aiOpen, setAiOpen] = useState(false)
  const [aiInput, setAiInput] = useState('')
  const [aiBusy, setAiBusy] = useState(false)
  const [aiSteps, setAiSteps] = useState([]) // {kind:'msg'|'trace'|'confirm', ...}
  const [seqStatus, setSeqStatus] = useState(null)
  const [seqTick, setSeqTick] = useState(0)
  const [seqMode, setSeqModeState] = useState(() => {
    try { const v = localStorage.getItem('miseva_seq_mode_' + pid); if (v === 'script' || v === 'both') return v } catch (e) {}
    return 'script'
  })
  const seqWelcomedRef = useRef('')
  // 未手动记忆模式时，跟随项目是否已关联小说智能默认
  useEffect(() => {
    let saved = ''
    try { saved = localStorage.getItem('miseva_seq_mode_' + pid) || '' } catch (e) {}
    if (saved !== 'script' && saved !== 'both') setSeqModeState(novelLink ? 'both' : 'script')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid, novelLink ? novelLink.id : ''])
  const setSeqMode = (m) => {
    const nm = m === 'both' ? 'both' : 'script'
    setSeqModeState(nm)
    try { localStorage.setItem('miseva_seq_mode_' + pid, nm) } catch (e) {}
  }
  /* 切入「剧本续写」页或切换模式时，右侧 AGENT 默认打开并给出对应模式说明 */
  useEffect(() => {
    if (tab !== 'sequel') return
    setAiOpen(true)
    const key = String(pid) + ':' + seqMode
    if (seqWelcomedRef.current === key) return
    seqWelcomedRef.current = key
    const txt = seqMode === 'script'
      ? '你好，我是剧本续写统筹助理（当前：🎬 纯剧本模式，无需关联小说）。\n我会直接按「创作方案方向 + 蓝图大纲 + 已有剧本剧情」帮你续写下一集或多集剧本，绝不创建或修改小说内容，也不要求你关联小说。\n直接告诉我续写几集、或补充想加的剧情方向即可。'
      : '你好，我是剧本续写统筹助理（当前：📖 双向联动模式）。\n规则如下：① 剧本比小说多，我把超出的剧本扩写转换成小说；② 小说比剧本多，我把超出的章节改编成剧本；③ 两边集数一样，我按创作方案方向帮你续写下一集或多集（默认双方同步推进）。\n直接告诉我你的要求即可。'
    setAiSteps(prev => prev.length ? [...prev.slice(-30), { kind: 'msg', _id: 'seq_sw_' + Date.now(), role: 'ai', text: txt }] : [{ kind: 'msg', _id: 'seq_w_' + Date.now(), role: 'ai', text: txt }])
  }, [tab, seqMode, pid])

  const reportSeqToolDetail = (detailText) => {
    setAiSteps(prev => {
      let targetId = null
      for (let i = prev.length - 1; i >= 0; i--) {
        if (prev[i].kind === 'trace' && prev[i].running) { targetId = prev[i]._id; break }
      }
      if (!targetId) return prev
      return prev.map(it => it._id === targetId ? { ...it, items: it.items.map((x, idx) => idx === it.items.length - 1 ? { ...x, detail: String(detailText || '').slice(0, 120) } : x) } : it)
    })
  }
  const [aiTraceOpen, setAiTraceOpen] = useState({})
  const aiHistoryRef = useRef([]) // [{role, content}]
  const lastCreatedScriptIdRef = useRef('')
  const pendingRef = useRef(null) // { sensitive: [...], priorReceipts: [...] }
  const aiScrollRef = useRef(null)

  useEffect(() => {
    if (aiScrollRef.current) aiScrollRef.current.scrollTop = aiScrollRef.current.scrollHeight
  }, [aiSteps, aiOpen])

  const pushStep = (item) => {
    const id = 'it_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6)
    setAiSteps(prev => [...prev, { ...item, _id: id }])
    return id
  }

  const resolveScriptIdLocal = (val) => {
    const s = String(val || '').trim()
    if (!s || s === 'last_created' || s === 'last' || s === '当前剧集' || s === '新剧集') return lastCreatedScriptIdRef.current || ''
    if (!s) return ''
    const byId = scripts.find(x => x.id === s)
    if (byId) return byId.id
    const byTitle = scripts.find(x => (x.title || '').trim() === s)
    if (byTitle) return byTitle.id
    const byPart = scripts.find(x => (x.title || '').includes(s) || s.includes(x.title || '###'))
    return byPart ? byPart.id : ''
  }

  // 前端权限执行器：全部强制校验属于当前 pid
  const execHubTool = async (name, rawArgs) => {
    const args = rawArgs && typeof rawArgs === 'object' ? rawArgs : {}
    if (!pid) return { ok: false, error: '当前未选择项目' }
      const HUB_ALLOWED = new Set(['get_project_stats', 'list_episodes', 'read_episode', 'list_shots', 'get_blueprint', 'create_blueprint_items', 'save_episode_outline', 'materialize_outline', 'sync_project_kb', 'create_free_canvas', 'send_project_to_canvas', 'handoff_to_script_doctor', 'get_sequel_status', 'sequel_convert_missing', 'sequel_write_next'])
      if (!HUB_ALLOWED.has(name)) return { ok: false, error: `工具 ${name} 已收归短剧工作室（制片统筹助理不直接改正文/分镜/素材）。如需改剧本正文或分镜，请调用 handoff_to_script_doctor 生成转交卡。` }
    switch (name) {

      case 'get_project_stats': {
        const per = scripts.map(s => {
          const ss = shots.filter(x => x.script_id === s.id)
          return { script_id: s.id, title: s.title, chars: s.chars || 0, shots: ss.length, done: ss.filter(x => shotStatus(x, assetsMap).key === 'done').length }
        })
        const kinds = {}
        assets.forEach(a => { const k = a.kind || a.category || '其他'; kinds[k] = (kinds[k] || 0) + 1 })
        return { ok: true, project: project?.name, episodes: scripts.length, shots_total: shots.length, shots_done: shots.filter(s => shotStatus(s, assetsMap).key === 'done').length, asset_kinds: kinds, per_episode: per }
      }
      case 'get_sequel_status': {
        const st = await getSequelStatus(pid)
        setSeqStatus(st)
        return {
          ok: true, seq_mode: seqMode === 'script' ? 'script_only（纯剧本模式，只续剧本，不要求关联小说）' : 'both（双向联动模式）',
          linked: st.linked, book: seqMode === 'script' ? null : st.book, script_count: st.script_count, script_max_ep: st.script_max_ep,
          novel_written_count: st.novel_written_count, novel_max_written_num: st.novel_max_written_num,
          to_make_chapters: st.to_make_chapters, to_make_scripts: st.to_make_scripts, plan_guide: st.plan_guide,
        }
      }
      case 'sequel_convert_missing': {
        if (seqMode === 'script') return { ok: false, error: '当前是「纯剧本续写」模式（不绑定小说），无需小说↔剧本转换。请改用 sequel_write_next（target=script）续写下一集剧本。' }
        const st = await getSequelStatus(pid)
        if (!st.linked || !st.book) return { ok: false, error: '当前项目还没有关联小说，无法双向转换。请提醒用户在「剧本续写」页上方选择一本小说并点击「关联到本项目」。' }
        let dir = String(args.direction || '').trim()
        if (dir !== 'script_to_novel' && dir !== 'novel_to_script') {
          dir = st.to_make_chapters.length >= st.to_make_scripts.length ? 'script_to_novel' : 'novel_to_script'
        }
        let eps = dir === 'script_to_novel' ? (st.to_make_chapters || []) : (st.to_make_scripts || [])
        if (!eps.length) return { ok: true, done: 0, failed: 0, message: '当前没有需要补齐的超出集，两边对应进度已齐平。' }
        const mx = Number(args.max_eps) || 0
        if (mx > 0) eps = eps.slice(0, Math.max(1, mx))
        if (!st.book.link_spid_ok) await linkBookToProject(st.book.id, pid)
        const r = await runConvertBatch(pid, st.book.id, dir, eps, (p) => reportSeqToolDetail(p.label))
        setSeqTick(x => x + 1)
        loadAll(true)
        return { ok: r.ok, direction: dir, done: r.done, failed: r.failed, total: r.total, summary: r.message, items: r.results.map(x => ({ ep: x.ep_num, ok: x.ok, chars: x.chars || 0, error: x.error || '' })) }
      }
      case 'sequel_write_next': {
        const st = await getSequelStatus(pid)
        const target = seqMode === 'script' ? 'script' : (['both', 'script', 'novel'].includes(String(args.target)) ? String(args.target) : 'both')
        const count = Math.max(1, Math.min(10, Number(args.count) || 1))
        if (target !== 'script' && (!st.linked || !st.book)) {
          return { ok: false, error: '双向模式续写小说需先关联小说（或改用 target=script 只写剧本，或在页面顶部切换到「纯剧本续写」模式）。' }
        }
        const bookId = seqMode === 'script' ? '' : (st?.book?.id || '')
        if (bookId && st.book && !st.book.link_spid_ok) await linkBookToProject(bookId, pid)
        const r = await runWriteBatch(pid, { target, count, hint: String(args.hint || ''), bookId, pureScript: seqMode === 'script' }, (p) => reportSeqToolDetail(p.label))
        setSeqTick(x => x + 1)
        loadAll(true)
        return { ok: true, target: r.target, count: r.items.length, summary: r.message, items: r.items.map(it => ({ ep_num: it.ep_num, title: it.title, script_chars: it.scriptSynced ? it.chars : 0, novel_synced: it.novelSynced, novel_chars: it.novelChars || (target === 'novel' ? it.chars : 0) })) }
      }
      case 'get_blueprint': {
        const bp = await get(`/api/projects/${encodeURIComponent(pid)}/blueprint`).catch(() => ({})) || {}
        return { ok: true, seasons: bp.seasons || {}, items: (Array.isArray(bp.items) ? bp.items : []).map(it => ({ id: it.id, season: it.season, title: it.title, outline: it.outline, hook: it.hook, script_id: it.script_id })) }
      }
      case 'create_blueprint_items': {
        const cur = await get(`/api/projects/${encodeURIComponent(pid)}/blueprint`).catch(() => ({})) || {}
        const items0 = Array.isArray(cur.items) ? cur.items : []
        const sn = Math.max(1, Number(args.season) || 1)
        const raw = Array.isArray(args.items) ? args.items.slice(0, 20) : []
        const added = []
        raw.forEach((x, i) => {
          if (!x || typeof x !== 'object') return
          const ol = String(x.outline || x.summary || '').trim()
          if (!ol) return
          added.push({
            id: 'bp_' + Date.now().toString(36) + '_' + i + '_' + Math.random().toString(36).slice(2, 5),
            season: sn, title: String(x.title || '').trim().slice(0, 40), outline: ol.slice(0, 2000), hook: String(x.hook || '').trim().slice(0, 500), script_id: '',
          })
        })
        if (!added.length) return { ok: false, error: 'items 里没有有效的 outline（剧情梗概）内容' }
        const nextBp = { ...cur, inited: true, seasons: { ...(cur.seasons || {}), [sn]: (cur.seasons && cur.seasons[sn]) || { theme: '' } }, items: [...items0, ...added] }
        await saveBlueprint(nextBp)
        return { ok: true, season: sn, added: added.length, items: added.map(a => ({ id: a.id, title: a.title, outline: a.outline, hook: a.hook })), message: '已写入分集蓝图（纯规划，尚未占用正式集数编号）' }
      }
      case 'save_episode_outline': {
        const cur = await get(`/api/projects/${encodeURIComponent(pid)}/blueprint`).catch(() => ({})) || {}
        const items0 = Array.isArray(cur.items) ? cur.items : []
        const iid = String(args.item_id || '').trim()
        const target = items0.find(x => x.id === iid) || items0.find(x => x.script_id && x.script_id === iid)
        if (!target) return { ok: false, error: '找不到大纲条目 ' + iid + '，请先调 get_blueprint 获取真实 item_id' }
        const nextItems = items0.map(x => x.id === target.id ? {
          ...x,
          title: args.title !== undefined ? String(args.title).trim().slice(0, 40) : x.title,
          outline: args.outline !== undefined ? String(args.outline).trim().slice(0, 2000) : x.outline,
          hook: args.hook !== undefined ? String(args.hook).trim().slice(0, 500) : x.hook,
        } : x)
        await saveBlueprint({ ...cur, inited: true, items: nextItems })
        return { ok: true, item_id: target.id, message: '大纲已更新' }
      }
      case 'materialize_outline': {
        const cur = await get(`/api/projects/${encodeURIComponent(pid)}/blueprint`).catch(() => ({})) || {}
        const items0 = Array.isArray(cur.items) ? cur.items : []
        const iid = String(args.item_id || '').trim()
        const target = items0.find(x => x.id === iid)
        if (!target) return { ok: false, error: '找不到大纲条目 ' + iid }
        if (target.script_id && scripts.some(sc => sc.id === target.script_id)) {
          return { ok: true, script_id: target.script_id, already: true, message: '该大纲已关联正式剧本，无需重复落稿' }
        }
        if (!String(target.outline || '').trim()) return { ok: false, error: '该大纲还没有填写剧情梗概，请先 save_episode_outline 补充后再落稿' }
        const sn = Number(target.season) || 1
        const snList = items0.filter(x => (Number(x.season) || 1) === sn)
        const noInS = Math.max(1, snList.findIndex(x => x.id === target.id) + 1)
        const title = `第${noInS}集` + (target.title ? ' ' + target.title : '')
        const row = await post(`/api/projects/${encodeURIComponent(pid)}/scripts`, { title, content: String(target.outline).trim() })
        if (!row?.id) return { ok: false, error: '创建剧集未成功' }
        const nextItems = items0.map(x => x.id === target.id ? { ...x, script_id: row.id } : x)
        await saveBlueprint({ ...cur, inited: true, items: nextItems })
        await loadAll(true)
        return { ok: true, script_id: row.id, title, message: '已落为正式剧集初稿（正文为梗概底稿），如需精修正文请调用 handoff_to_script_doctor 转交剧本医生扩写' }
      }
      case 'sync_project_kb': {
        const list = await get('/api/kb').catch(() => [])
        const kb = (Array.isArray(list) ? list : []).find(k => k.project_id === pid)
        if (!kb) return { ok: false, error: '当前项目尚未绑定项目库，可先到「项目联动」页关联项目库' }
        await post(`/api/projects/${encodeURIComponent(pid)}/kb-sync`, {})
        const refreshed = await get('/api/kb').catch(() => [])
        if (Array.isArray(refreshed)) setKbInfo(refreshed.find(k => k.project_id === pid) || kb)
        return { ok: true, kb_name: kb.name, message: '已把项目最新剧本与故事档案同步到项目库「' + kb.name + '」' }
      }
      case 'handoff_to_script_doctor': {
        const msg = String(args.message || '').trim()
        if (!msg) return { ok: false, error: 'message（交给剧本医生的修改要求）不能为空' }
        const sid = args.script_id ? resolveScriptIdLocal(args.script_id) : ''
        const sc = sid ? scripts.find(x => x.id === sid) : null
        const menu = ['script', 'bible', 'plan', 'director'].includes(args.menu) ? args.menu : 'script'
        return {
          ok: true, queued_handoff_card: true,
          handoff: { scriptId: sid || '', scriptTitle: sc ? sc.title : '', menu, text: msg },
          message: '已为用户生成「一键转交剧本医生」卡片（本工具未修改任何剧本内容）。请提醒用户点击下方卡片按钮去短剧工作室确认处理。',
        }
      }
      case 'list_episodes':
        return { ok: true, episodes: scripts.map(s => ({ id: s.id, title: s.title, chars: s.chars || 0, shots: shots.filter(x => x.script_id === s.id).length })) }
      case 'read_episode': {
        const sid = resolveScriptIdLocal(args.script_id)
        if (!sid) return { ok: false, error: `找不到剧集「${args.script_id || ''}」，请先调 list_episodes 看真实标题` }
        const row = await get(`/api/scripts/${sid}`)
        if (!row || row.project_id !== pid) return { ok: false, error: '目标剧集不属于当前项目，已拒绝访问' }
        return { ok: true, id: sid, title: row.title, content: row.content, shots: shots.filter(x => x.script_id === sid).map(s => ({ id: s.id, idx: s.idx, title: s.title, prompt: s.prompt, duration: s.duration, status: s.status })) }
      }
      case 'list_shots': {
        let list = shots
        if (args.script_id) {
          const sid = resolveScriptIdLocal(args.script_id)
          if (!sid) return { ok: false, error: '找不到指定剧集' }
          list = list.filter(s => s.script_id === sid)
        }
        return { ok: true, count: list.length, shots: list.slice(0, 120).map(s => ({ id: s.id, script_id: s.script_id, episode: scriptsMap[s.script_id]?.title || '', idx: s.idx, title: s.title, shot_size: s.shot_size, duration: s.duration, prompt: s.prompt, status: s.status })) }
      }
      case 'create_episode': {
        const title = String(args.title || '').trim() || `第${scripts.length + 1}集`
        const content = String(args.content || '').trim()
        if (!content) return { ok: false, error: 'content 不能为空，请把完整剧本正文填入 content 后再调 create_episode' }
        const row = await post(`/api/projects/${pid}/scripts`, { title, content })
        if (row?.id) lastCreatedScriptIdRef.current = row.id
        await loadAll(true)
        return { ok: true, id: row?.id || '', title, message: '剧集已创建（如需继续拆镜头，script_id 填 ' + (row?.id || '') + ' 或 last_created 即可）' }
      }
      case 'update_episode': {
        const sid = resolveScriptIdLocal(args.script_id)
        if (!sid) return { ok: false, error: '找不到目标剧集' }
        const cur = await get(`/api/scripts/${sid}`)
        if (!cur || cur.project_id !== pid) return { ok: false, error: '目标不属于当前项目，已拒绝修改' }
        const body = { title: args.title ? String(args.title).slice(0, 80) : cur.title, content: args.content !== undefined ? String(args.content) : (cur.content || '') }
        if (!body.content.trim()) return { ok: false, error: '正文不能为空' }
        await patch(`/api/scripts/${sid}`, body)
        await loadAll(true)
        return { ok: true, id: sid, message: '剧集已更新并自动保存历史版本' }
      }
      case 'create_shots': {
        const sid = resolveScriptIdLocal(args.script_id) || lastCreatedScriptIdRef.current || epId
        if (!sid) return { ok: false, error: `找不到剧集「${args.script_id || ''}」，请使用剧集真实 id 或准确标题` }
        const items = Array.isArray(args.items) ? args.items.filter(x => x && typeof x === 'object').slice(0, 20) : []
        if (!items.length) return { ok: false, error: 'items 数组不能为空' }
        const r = await post('/api/project-hub/shots/batch', { project_id: pid, script_id: sid, items })
        await loadAll(true)
        return { ok: true, count: r?.count || 0, shots: (r?.shots || []).map(s => ({ id: s.id, title: s.title, duration: s.duration })) }
      }
      case 'update_shots': {
        const updates = Array.isArray(args.updates) ? args.updates : []
        const valid = []
        updates.forEach(u => {
          if (!u || !u.id) return
          const own = shots.find(s => s.id === String(u.id) && (s.project_id === pid || s.project_id === '' || s.project_id == null))
          if (own) valid.push({ u, own })
        })
        let ok = 0; const errs = []
        const allow = ['prompt', 'description', 'shot_size', 'duration', 'dialogue', 'title', 'scene']
        for (const { u, own } of valid.slice(0, 40)) {
          const body = {}
          allow.forEach(k => { if (u[k] !== undefined) body[k] = k === 'duration' ? String(u[k]) : String(u[k]) })
          if (!Object.keys(body).length) continue
          try { await patch(`/api/shots/${own.id}`, body); ok++ } catch (e) { errs.push({ id: own.id, error: e?.message || String(e) }) }
        }
        await loadAll(true)
        return { ok: true, updated: ok, not_found_or_skipped: updates.length - valid.length, errors: errs, message: '修改结果已同步到镜头工作台与分镜数据' }
      }
      case 'rename_asset': {
        const a = assets.find(x => x.id === args.asset_id)
        if (!a) return { ok: false, error: '素材不存在或不属于当前项目，已拒绝' }
        await patch(`/api/assets/${a.id}`, { name: String(args.name || '').slice(0, 60) })
        await loadAll(true)
        return { ok: true }
      }
      case 'update_asset_prompt': {
        const a = assets.find(x => x.id === args.asset_id)
        if (!a) return { ok: false, error: '素材不存在或不属于当前项目，已拒绝' }
        await patch(`/api/assets/${a.id}`, { prompt: String(args.prompt || '').slice(0, 2000) })
        await loadAll(true)
        return { ok: true }
      }
      case 'create_free_canvas': {
        const cid = await createFreeCanvas(args.title)
        return { ok: true, canvas_id: cid, title: args.title || '自由画布', message: '自由画布已创建并保存到当前项目' }
      }
      case 'delete_episodes': {
        const ids = (args.script_ids || []).map(resolveScriptIdLocal).filter(Boolean)
        const ownedRows = scripts.filter(s => ids.includes(s.id))
        if (!ownedRows.length) return { ok: false, error: '未找到可删除的剧集' }
        const okDel = await uiTypeConfirm(`AGENT 请求永久删除 ${ownedRows.length} 集剧本：${ownedRows.map(x => x.title || '未命名').join('、')}。该操作会连同分镜、生成素材一并彻底删除。请输入当前项目完整名称确认：`, project?.name || '当前项目', '确认永久删除')
        if (!okDel) return { ok: false, cancelled: true, error: '用户取消了删除操作' }
        let n = 0
        for (const row of ownedRows) { try { await del(`/api/scripts/${row.id}?confirm_name=${encodeURIComponent(row.title || '未命名')}`); n++ } catch (e) {} }
        await loadAll(true)
        return { ok: true, deleted_episodes: n }
      }
      case 'delete_shots': {
        const ids = (args.shot_ids || []).filter(id => shots.some(s => s.id === id))
        const r = await post('/api/project-hub/shots/delete', { project_id: pid, ids })
        await loadAll(true)
        return { ok: true, deleted_shots: r?.deleted || 0 }
      }
      case 'batch_generate_shots': {
        let pool = shots.slice()
        if (args.script_id) {
          const sid = resolveScriptIdLocal(args.script_id)
          if (!sid) return { ok: false, error: '找不到指定剧集' }
          pool = pool.filter(s => s.script_id === sid)
        }
        if (args.scope !== 'all') pool = pool.filter(s => s.status !== 'done' && s.status !== 'generating')
        pool = pool.filter(s => String(s.prompt || '').trim())
        const limit = Math.min(15, Math.max(1, Number(args.limit) || 8))
        pool = pool.slice(0, limit)
        let ok = 0, fail = 0
        for (const s of pool) {
          try { await post(`/api/shots/${s.id}/generate`, {}); ok++ } catch (e) { fail++ }
        }
        await loadAll(true)
        return { ok: true, submitted: ok, failed: fail, message: '出图任务后台进行中，画面完成后会自动显示在分镜大预览里' }
      }
      case 'send_project_to_canvas': {
        const scopeArg = String(args.scope || 'project')
        const sid = scopeArg === 'episode' && args.script_id ? resolveScriptIdLocal(args.script_id) : ''
        const realScope = scopeArg === 'root' ? 'root' : (scopeArg === 'episode' ? 'episode' : 'project')
        if (realScope === 'episode' && !sid) return { ok: false, error: '按单集发送时需提供有效的 script_id' }
        const rootId = await sendProjectToCanvas(pid, {
          projectName: project?.name || '', scope: realScope, scriptIds: sid ? [sid] : undefined,
          syncMode: args.sync_mode === 'fill' ? 'fill' : 'merge',
        })
        const openAfter = args.open_canvas === true || args.open_canvas === 'true'
        const targetId = (realScope === 'episode' && sid) ? `cv_ep_${sid}` : (rootId || `cv_root_${pid}`)
        if (openAfter) setTimeout(() => cvOpen(targetId), 350)
        loadAll(true)
        return { ok: true, canvas_id: targetId, scope: realScope, sync_mode: args.sync_mode === 'fill' ? 'fill' : 'merge', opened: openAfter, message: openAfter ? '画布已同步并打开' : '画布已同步保存（未跳转页面）' }
      }
      default:
        return { ok: false, error: '工具不在项目系统白名单内，已拒绝执行' }
    }
  }

  const describeConfirm = (call) => {
    const a = call.args || {}
    switch (call.tool) {
      case 'delete_episodes': {
        const ids = (a.script_ids || []).map(resolveScriptIdLocal).filter(Boolean)
        const titles = ids.map(id => `《${scriptsMap[id]?.title || id}》`).join('、')
        return `删除 ${ids.length || (a.script_ids || []).length} 个剧集（含其下分镜）：${titles || '未指定'}`
      }
      case 'delete_shots': {
        const ids = (a.shot_ids || []).filter(id => shots.some(s => s.id === id))
        return `删除 ${ids.length} 个分镜镜头（不可恢复）`
      }
      case 'batch_generate_shots':
        return `批量提交分镜出图任务（消耗生成额度），范围：${a.script_id ? '指定剧集' : '整个项目'}，规则：${a.scope === 'all' ? '全部重新生成' : '只生成未出图/失败的'}，最多 ${Math.min(15, Number(a.limit) || 8)} 个`
      case 'send_project_to_canvas':
        return `把项目发送到画布（${a.scope === 'root' ? '仅根画布与目录' : a.scope === 'episode' ? '指定某一集' : '整个项目四层'}），同步方式：${a.sync_mode === 'fill' ? '只补缺不覆盖' : '增量合并保留手动位置'}，${a.open_canvas ? '同步后自动打开画布' : '只同步保存不跳转'}`
      default: return call.tool
    }
  }

  const buildAiContext = () => {
    const per = scripts.map(s => ({
      id: s.id, title: s.title, chars: s.chars || 0,
      shots: shots.filter(x => x.script_id === s.id).length,
    }))
    const bpItems = (blueprint && Array.isArray(blueprint.items)) ? blueprint.items.slice(0, 80) : []
    const rootCv = (canvases || []).find(c => c.id === `cv_root_${pid}`)
    return JSON.stringify({
      当前项目: { id: pid, 名称: project?.name || '', 规划方案: plan ? { seasonCount: plan.seasonCount, episodesPerSeason: plan.episodesPerSeason, aspect: plan.aspect } : null },
      当前所在页签: TABS.find(t => t.key === tab)?.label || tab,
      正式剧集列表: per,
      分集大纲蓝图摘要: { 季主题: (blueprint && blueprint.seasons) || {}, 大纲条数: bpItems.length, 条目: bpItems.slice(0, 40) },
      项目库绑定: kbInfo ? { 名称: kbInfo.name, 文档数: kbInfo.docs } : null,
      关联小说: novelLink ? { 书名: novelLink.title || novelLink.name } : null,
      画布状态: { 已生成总画布: !!rootCv, 关联画布总数: canvases.length },
      续写对齐状态: (tab === 'sequel' ? { 续写模式: seqMode === 'script' ? 'script_only（纯剧本模式：只能用 target=script 续写剧本，禁止要求关联小说或转换小说）' : 'both（双向联动模式）', ...(seqStatus ? { 剧本集数: seqStatus.script_count, 小说已写章数: seqStatus.novel_written_count, 待补小说集号: seqMode === 'script' ? [] : seqStatus.to_make_chapters, 待补剧本集号: seqMode === 'script' ? [] : seqStatus.to_make_scripts } : { 状态: '读取中' }) } : undefined),
      只读素材统计: { 总数: assets.length, 类型数: Object.keys(assets.reduce((m, a) => { const k = a.kind || '其他'; m[k] = 1; return m }, {})).length },
    })
  }

  const runModelLoop = async (baseHistory, maxRounds = 6) => {
    lastCreatedScriptIdRef.current = ''
    let history = baseHistory.slice()
    let autoFixRetried = false
    let traceId = null
    const appendTraceItem = (st, status, detail) => {
      setAiSteps(prev => prev.map(it => {
        if (it._id !== traceId) return it
        const items = it.items.map((x, i) => i === it.items.length - 1 && x.name === st && x.status === 'run' ? { ...x, status, detail: detail || x.detail } : x)
        return { ...it, items }
      }))
    }
    const setLastTraceRunning = (running) => {
      setAiSteps(prev => prev.map(it => it._id === traceId ? { ...it, running } : it))
    }
    const addTraceStep = (name) => {
      const rId = 'it_' + Date.now() + '_' + Math.random().toString(36).slice(2, 5)
      if (!traceId) {
        traceId = rId
        setAiSteps(prev => [...prev, { kind: 'trace', _id: traceId, title: '执行详情', running: true, items: [{ name, status: 'run', detail: TOOL_LABELS[name] || name }] }])
      } else {
        setAiSteps(prev => prev.map(it => it._id === traceId ? { ...it, items: [...it.items, { name, status: 'run', detail: TOOL_LABELS[name] || name }] } : it))
      }
      void rId
    }

    for (let round = 0; round < maxRounds; round++) {
      const r = await post('/api/project-hub-agent/turn', { history: history.slice(-20), context_text: buildAiContext() })
      if (!r || !r.ok) {
        setLastTraceRunning(false)
        pushStep({ kind: 'msg', role: 'ai', text: '⚠ ' + (r?.message || '模型暂时不可用，请稍后重试。') })
        aiHistoryRef.current = history
        return
      }
      const calls = Array.isArray(r.calls) ? r.calls : []
      if (!calls.length) {
        const txt = (r.content || r.say || '已完成处理。').trim()
        if (!autoFixRetried && (txt.includes('请提供') || txt.includes('无法') || txt.includes('缺少')) && lastCreatedScriptIdRef.current && (txt.includes('id') || txt.includes('剧集'))) {
          autoFixRetried = true
          history = [...history, { role: 'assistant', content: txt }, { role: 'user', content: `[系统提示] 无需向用户索要参数。刚建好的剧集 script_id 是 ${lastCreatedScriptIdRef.current}（也可填 last_created），请立即继续完成用户要求的下一步统筹操作。` }]
          continue
        }
        setLastTraceRunning(false)
        pushStep({ kind: 'msg', role: 'ai', text: txt })
        history = [...history, { role: 'assistant', content: txt }]
        aiHistoryRef.current = history
        return
      }
      const normal = calls.filter(c => !SENSITIVE_TOOLS.has(c.tool))
      const sensitive = calls.filter(c => SENSITIVE_TOOLS.has(c.tool))
      const receipts = []
      if (r.say) receipts.push('助手说明：' + r.say)
      let hadFail = false
      for (const c of normal) {
        addTraceStep(c.tool)
        const t0 = performance.now()
        try {
          const adjArgs = { ...(c.args || {}) }
          if (['create_shots', 'update_episode', 'read_episode', 'list_shots'].includes(c.tool) && (!adjArgs.script_id || adjArgs.script_id === 'last_created') && lastCreatedScriptIdRef.current) {
            adjArgs.script_id = lastCreatedScriptIdRef.current
          }
          const res = await execHubTool(c.tool, adjArgs)
          if (res?.ok === false) hadFail = true
          if (res && res.handoff) {
            pushStep({ kind: 'handoff', scriptId: res.handoff.scriptId || '', scriptTitle: res.handoff.scriptTitle || '', menu: res.handoff.menu || 'script', text: res.handoff.text || '' })
          }
          const dt = ((performance.now() - t0) / 1000).toFixed(1)
          appendTraceItem(c.tool, res?.ok === false ? 'err' : 'ok', `${TOOL_LABELS[c.tool] || c.tool} · ${dt}s${res?.error ? ' · ' + res.error : ''}`)
          receipts.push(`工具 ${c.tool} 执行结果：${JSON.stringify(res).slice(0, 6000)}`)
        } catch (e) {
          appendTraceItem(c.tool, 'err', `${TOOL_LABELS[c.tool] || c.tool} 出错：${String(e?.message || e).slice(0, 80)}`)
          receipts.push(`工具 ${c.tool} 执行失败：${String(e?.message || e).slice(0, 200)}`)
        }
      }
      if (sensitive.length) {
        setLastTraceRunning(false)
        const cid = pushStep({ kind: 'confirm', calls: sensitive, state: 'pending' })
        pendingRef.current = { cid, history, receipts, sensitive }
        aiHistoryRef.current = history
        return
      }
      const receiptMsg = '[项目工具执行回执]\n' + receipts.join('\n')
      history = [...history, { role: 'assistant', content: `<hub_plan>${JSON.stringify({ say: r.say || '', calls })}</hub_plan>` }, { role: 'user', content: receiptMsg }]
    }
    setLastTraceRunning(false)
    pushStep({ kind: 'msg', role: 'ai', text: '这一轮协作已达到最大步数（已执行的内容都已保存）。你可以接着跟我说下一步。' })
    aiHistoryRef.current = history
  }

  const confirmSensitive = async (cid, approved) => {
    const p = pendingRef.current
    if (!p || p.cid !== cid) return
    pendingRef.current = null
    setAiSteps(prev => prev.map(it => it._id === cid ? { ...it, state: approved ? 'confirmed' : 'cancelled' } : it))
    if (!approved) {
      pushStep({ kind: 'msg', role: 'ai', text: '好的，已取消这组敏感操作，没有改动任何数据。' })
      aiHistoryRef.current = p.history
      return
    }
    setAiBusy(true)
    try {
      const receipts = p.receipts.slice()
      for (const c of p.sensitive) {
        const id = pushStep({ kind: 'trace', title: '用户确认后执行', running: true, items: [{ name: c.tool, status: 'run', detail: TOOL_LABELS[c.tool] }] })
        try {
          const res = await execHubTool(c.tool, c.args)
          setAiSteps(prev => prev.map(it => it._id === id ? { ...it, running: false, items: it.items.map(x => ({ ...x, status: res?.ok === false ? 'err' : 'ok' })) } : it))
          receipts.push(`已获用户确认的敏感工具 ${c.tool} 执行结果：${JSON.stringify(res).slice(0, 4000)}`)
        } catch (e) {
          setAiSteps(prev => prev.map(it => it._id === id ? { ...it, running: false, items: it.items.map(x => ({ ...x, status: 'err' })) } : it))
          receipts.push(`敏感工具 ${c.tool} 执行异常：${String(e?.message || e).slice(0, 200)}`)
        }
      }
      const nextHist = [...p.history, { role: 'assistant', content: '<hub_plan>已执行敏感操作</hub_plan>' }, { role: 'user', content: '[项目工具执行回执]\n' + receipts.join('\n') }]
      await runModelLoop(nextHist, 4)
    } finally {
      setAiBusy(false)
    }
  }

  const sendAi = async (preset) => {
    const text = (preset || aiInput || '').trim()
    if (!text || aiBusy) return
    if (!pid) { toast('请先选择一个项目'); return }
    if (pendingRef.current) { toast('请先处理上方的确认卡（确认或取消），再继续对话'); return }
    if (!preset) setAiInput('')
    pushStep({ kind: 'msg', role: 'user', text })
    const hist = [...aiHistoryRef.current.slice(-16), { role: 'user', content: text }]
    aiHistoryRef.current = hist
    setAiBusy(true)
    try { await runModelLoop(hist, 6) } catch (e) {
      pushStep({ kind: 'msg', role: 'ai', text: '执行出错：' + String(e?.message || e).slice(0, 160) })
    } finally { setAiBusy(false) }
  }

  /* ---------------- 渲染 ---------------- */
  if (!pid || !project) {
    return (
      <div className="phub-root">
        <div className="phub-hero">
          <div className="phub-hero-l">
            <div className="phub-hero-kicker">PROJECT COMMAND CENTER</div>
            <h2 className="phub-hero-t">选择一个项目进入项目总控台</h2>
            <div className="phub-hero-sub">项目是整部剧的制片总控台：管季集蓝图、跨库联动与四层画布发送；具体剧本与镜头生产在短剧工作室完成，互不重复。</div>
          </div>
        </div>
        <div className="phub-grid3">
          {(projects || []).map(p => (
            <div key={p.id} className="phub-card" style={{ cursor: 'pointer' }} onClick={() => setProject(p.id)}>
              <div className="phub-card-t">🎬 {p.name}</div>
              <p className="phub-card-p">点击进入项目系统总控</p>
            </div>
          ))}
        </div>
      </div>
    )
  }

  const doneShots = shots.filter(s => shotStatus(s, assetsMap).key === 'done').length
  const activeTabMeta = TABS.find(t => t.key === tab) || TABS[0]

  return (
    <div className={'phub-root' + (aiOpen ? ' phub-ai-isopen' : '')}>
      {toastMsg && <div className="phub-toast">{toastMsg}</div>}

      {/* 紧凑顶栏（单行，不再放 AGENT 悬浮按钮） */}
      <div className="phub-topbar">
        <span className="phub-topbar-brand">◈ 项目总控台</span>
        <select className="phub-select phub-topbar-select" value={pid} onChange={e => setProject(e.target.value)} title="切换项目">
          {(projects || []).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <div className="phub-spacer" />
        <button className="phub-btn primary sm" onClick={() => switchTab('canvas')}>📤 发送到画布</button>
        <button className="phub-btn sm" onClick={goScripts}>短剧工作室 →</button>
        <button className={'phub-btn sm' + (aiOpen ? ' primary' : '')} onClick={() => {
          const next = !aiOpen
          setAiOpen(next)
          if (next && !aiSteps.length) pushStep({ kind: 'msg', role: 'ai', text: '你好，我是本项目的制片统筹助理。我可以帮你规划季集大纲、盘点进度卡点、发送到画布、同步项目库；需要修改剧本正文或分镜时，我会给你一键转交「剧本医生」的卡片。' })
        }}>{tab === 'sequel' ? '✦ 续写 AGENT' : '✦ 制片助理'}</button>
      </div>

      <div className="phub-shell">
        {/* 左侧竖向一级菜单 + 底部常驻项目 AGENT 入口 */}
        <aside className="phub-sidenav">
          <div className="phub-sidenav-list">
            {TABS.map(t => (
              <button key={t.key} title={t.sub} className={'phub-nav-item' + (tab === t.key ? ' active' : '')} onClick={() => switchTab(t.key)}>
                <span className="phub-nav-ic">{t.icon}</span><span>{t.label}</span>
              </button>
            ))}
          </div>
        </aside>

        {/* 右侧主内容区（AGENT 打开时自动让位，不被遮挡） */}
        <div className="phub-main">
      {/* 1. 制片总览：全链路驾驶舱与卡点待办 */}
      {tab === 'overview' && (() => {
        const bpItems = (blueprint && Array.isArray(blueprint.items)) ? blueprint.items : []
        const bpWithOutline = bpItems.filter(x => String(x.outline || '').trim()).length
        const bpPendingMat = bpItems.filter(x => x.outline && (!x.script_id || !scripts.some(s => s.id === x.script_id))).length
        const writtenN = scripts.filter(s => (Number(s.chars) || 0) > 0).length
        const doneShotN = shots.filter(s => shotStatus(s, assetsMap).key === 'done').length
        const rootCv = (canvases || []).find(c => c.id === `cv_root_${pid}`)
        const epCvCnt = scripts.filter(sc => (canvases || []).some(c => c.id === `cv_ep_${sc.id}`)).length
        const bibleKeys = ['people', 'relations', 'locations', 'props', 'worldRules', 'threads', 'knows', 'events']
        const bibleCnt = bibleInfo ? bibleKeys.reduce((n, k) => n + (Array.isArray(bibleInfo[k]) ? bibleInfo[k].length : 0), 0) : 0
        const planReady = !!(plan && (plan.aspect || plan.workType || plan.aesthetic))
        const todos = []
        if (!bpItems.length && !scripts.length) todos.push({ t: '项目还没有剧集与分集大纲，先去「季集蓝图与大纲」规划本剧集数与主线', btn: '去蓝图规划', act: () => switchTab('blueprint') })
        if (bpPendingMat > 0) todos.push({ t: `蓝图里有 ${bpPendingMat} 条大纲已写好梗概但还没落成正式剧集`, btn: '去落初稿', act: () => switchTab('blueprint') })
        if (scripts.length > writtenN) todos.push({ t: `有 ${scripts.length - writtenN} 集正式剧本还是空/待补内容，需去短剧工作室完成正文`, btn: '去写正文', act: () => goStudioWithHandoff('', '') })
        if (!rootCv && scripts.length > 0) todos.push({ t: '项目尚未发送到画布（项目总画布为空），可一键按四层结构生成', btn: '去画布中心', act: () => switchTab('canvas') })
        if (rootCv && epCvCnt < scripts.length) todos.push({ t: `画布中只同步了 ${epCvCnt}/${scripts.length} 集的单集画布，可能有新增剧集未同步`, btn: '增量补齐画布', act: () => switchTab('canvas') })
        if (!kbInfo) todos.push({ t: '项目尚未绑定项目库，故事档案与剧本文档还不会自动汇入项目库', btn: '查看项目联动', act: () => switchTab('links') })
        if (!bibleCnt) todos.push({ t: '故事档案目前为空（世界规则/人物/伏笔未整理），建议到短剧工作室「故事档案」完善', btn: '去故事档案', act: () => { location.hash = '#/scripts?tab=bible' } })

        return (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="phub-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10 }}>
                <div>
                  <div style={{ fontSize: 18, fontWeight: 700 }}>{project?.name || '未命名项目'} <span className="phub-pill" style={{ fontSize: 11, marginLeft: 6 }}>制片总控台</span></div>
                  <div className="phub-card-p" style={{ marginTop: 4 }}>这里管「立项蓝图、外部联动与画布总控」；写剧本正文、拆镜头出画面请去「短剧工作室」，两边不重复。</div>
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button className="phub-btn sm" onClick={() => { location.hash = '#/scripts?tab=plan' }}>去创作方案 →</button>
                  <button className="phub-btn primary sm" onClick={() => switchTab('blueprint')}>季集蓝图与大纲 →</button>
                </div>
              </div>
            </div>

            <div className="phub-grid3">
              <div className="phub-card phub-flex-col">
                <div className="phub-card-t">✎ 季集大纲蓝图 <span className={'phub-pill ' + (bpItems.length ? 'ok' : 'warn')}>{bpItems.length ? '已建蓝图' : '未建'}</span></div>
                <div className="phub-kv-mini"><span>蓝图大纲条目：<b>{bpItems.length}</b> 条（已填梗概 {bpWithOutline} 条）</span></div>
                <div className="phub-kv-mini"><span>正式剧本剧集：<b>{scripts.length}</b> 集 · 已写正文 {writtenN} 集</span></div>
                <div className="phub-kv-mini"><span>方案规划：{plan?.seasonCount ? `${plan.seasonCount} 季` : '未设季数'} / {plan?.episodesPerSeason ? `每季 ${plan.episodesPerSeason} 集` : '未设集数'} · 画幅 {plan?.aspect || '未定'}</span></div>
                <div style={{ marginTop: 'auto' }}><button className="phub-btn sm" onClick={() => switchTab('blueprint')}>打开蓝图 →</button></div>
              </div>

              <div className="phub-card phub-flex-col">
                <div className="phub-card-t">❖ 画布发送与同步 <span className={'phub-pill ' + (rootCv ? 'ok' : 'mut')}>{rootCv ? '已发送' : '未发送'}</span></div>
                <div className="phub-kv-mini"><span>项目总画布：{rootCv ? '已生成' : '未生成'} · 单集画布已覆盖 <b>{epCvCnt}</b>/{scripts.length} 集</span></div>
                <div className="phub-kv-mini"><span>项目关联画布总数：<b>{(canvases || []).length}</b> 张（含分段与自由画布）</span></div>
                <div className="phub-kv-mini"><span>四层结构自动同步，保留你在画布手动摆放的位置</span></div>
                <div style={{ marginTop: 'auto' }}><button className="phub-btn primary sm" onClick={() => switchTab('canvas')}>去画布中心 →</button></div>
              </div>

              <div className="phub-card phub-flex-col">
                <div className="phub-card-t">📚 项目库与故事档案 <span className={'phub-pill ' + (kbInfo ? 'ok' : 'mut')}>{kbInfo ? '已绑定' : '未绑定'}</span></div>
                <div className="phub-kv-mini"><span>绑定项目库：{kbInfo ? `${kbInfo.name}（${kbInfo.docs || 0} 篇文档）` : '未绑定（名称与联动可在项目联动页查看）'}</span></div>
                <div className="phub-kv-mini"><span>故事档案已收录条目：<b>{bibleCnt}</b> 条</span></div>
                <div className="phub-kv-mini"><span>关联剧本期间项目库名称自动锁定，防同步错乱</span></div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 'auto' }}>
                  {kbInfo && <button className="phub-btn sm primary" disabled={kbSyncBusy} onClick={syncProjectKbUI}>{kbSyncBusy ? '同步中…' : '同步到项目库'}</button>}
                  <button className="phub-btn sm" onClick={() => switchTab('links')}>项目联动详情 →</button>
                </div>
              </div>

              <div className="phub-card phub-flex-col">
                <div className="phub-card-t">📖 小说与剧本关联 <span className={'phub-pill ' + (novelLink ? 'ok' : 'mut')}>{novelLink ? '已关联' : '未关联'}</span></div>
                <div className="phub-kv-mini"><span>{novelLink ? `关联小说：《${novelLink.title || novelLink.name || '未命名'}》` : '当前项目未关联小说系统的书籍'}</span></div>
                <div className="phub-kv-mini"><span>小说与剧本正文相互独立保护，不会因同名互删</span></div>
                <div style={{ marginTop: 'auto' }}><button className="phub-btn sm" onClick={() => { location.hash = '#/novel' }}>去小说系统 →</button></div>
              </div>

              <div className="phub-card phub-flex-col">
                <div className="phub-card-t">▦ 剧本与镜头生产进度 <span className="phub-pill mut">生产车间</span></div>
                <div className="phub-kv-mini"><span>正式剧本：<b>{writtenN}</b> / {scripts.length} 集已写正文 · 分镜 <b>{shots.length}</b> 镜</span></div>
                <div className="phub-kv-mini"><span>已出画面分镜：<b>{doneShotN}</b> / {shots.length} 镜</span></div>
                <div className="phub-kv-mini"><span>创作方案：{planReady ? '已配置基础视听参数' : '尚未完整配置'}</span></div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 'auto' }}>
                  <button className="phub-btn sm" onClick={() => goScripts()}>去短剧工作室 →</button>
                  <button className="phub-btn sm" onClick={() => { location.hash = '#/scripts?tab=overview' }}>看全剧概览</button>
                </div>
              </div>

              <div className="phub-card phub-flex-col">
                <div className="phub-card-t">🩺 剧情与分镜修改去向</div>
                <div className="phub-card-p">改剧本台词、润色正文、拆分镜提示词请交给短剧工作室的「剧本医生」，权限隔离且改动前需你确认。</div>
                <div className="phub-card-p" style={{ fontSize: 11.5 }}>右侧「制片统筹助理」可帮你排大纲、发画布、同步项目库；对它提改剧情它会自动给你转交卡片。</div>
                <div style={{ marginTop: 'auto' }}><button className="phub-btn sm primary" onClick={() => { location.hash = '#/scripts?tab=overview' }}>去剧本医生统筹全剧 →</button></div>
              </div>
            </div>

            <div className="phub-card">
              <div className="phub-card-t">🧭 当前卡点与待办清单 <em style={{ fontStyle: 'normal', fontSize: 12, color: 'var(--muted)', fontWeight: 400 }}>点击按钮直达对应处理位置</em></div>
              {todos.length ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginTop: 6 }}>
                  {todos.map((t, i) => (
                    <div key={i} className="phub-todo-row">
                      <span style={{ flex: 1, fontSize: 13 }}>• {t.t}</span>
                      <button className="phub-btn sm" onClick={t.act}>{t.btn} →</button>
                    </div>
                  ))}
                </div>
              ) : <div className="phub-card-p" style={{ marginTop: 6, color: '#3ee0a0' }}>✓ 项目各环节联动状态良好，暂未发现明显卡点。</div>}
            </div>
          </div>
        )
      })()}

      {/* 2. 季集蓝图与大纲 */}
      {tab === 'blueprint' && (
        <HubBlueprint pid={pid} scripts={scripts} plan={plan} blueprint={blueprint}
          onSaveBlueprint={saveBlueprint} onReloadScripts={reloadScriptsOnly}
          onGoWrite={(sid) => goStudioWithHandoff(sid, '', 'script')}
          onExpandWithDoctor={(sid, text) => goStudioWithHandoff(sid, text, 'script')}
          onAskAgent={(p) => { setAiOpen(true); sendAi(p) }} onToast={toast} />
      )}

      {tab === 'sequel' && (
        <HubSequel pid={pid} project={project} refreshTick={seqTick} onStatusChange={setSeqStatus} onDataChanged={() => loadAll(true)} seqMode={seqMode} setSeqMode={setSeqMode} />
      )}

      {/* 3. 画布中心 */}
      {tab === 'canvas' && (
        <HubCanvasCenter pid={pid} project={project} scripts={scripts} segments={segmentsAll} canvases={canvases}
          onReloadCanvases={() => loadAll(true)} onCreateFree={createFreeCanvas} onToast={toast} />
      )}

      {/* 4. 项目联动：小说 / 项目库 / 故事档案与素材 / 历史交付入口 */}
      {tab === 'links' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="phub-grid3">
            <div className="phub-card phub-flex-col">
              <div className="phub-card-t">📖 小说关联</div>
              <div className="phub-kv-mini"><span>当前关联状态：{novelLink ? '已关联小说系统书籍' : '未关联小说'}</span></div>
              {novelLink && (
                <>
                  <div className="phub-kv-mini"><span>书籍名称：<b>{novelLink.title || novelLink.name || '未命名'}</b></span></div>
                  <div className="phub-kv-mini"><span>联动模式：{novelLink.mode || '默认'} · 删除保护已开启</span></div>
                </>
              )}
              <div className="phub-card-p">小说与剧本的关联、导入、解除关联统一在小说系统进行，避免两边重复操作。</div>
              <div style={{ display: 'flex', gap: 8, marginTop: 'auto' }}>
                <button className="phub-btn primary sm" onClick={() => { location.hash = '#/novel' }}>打开小说系统 →</button>
              </div>
            </div>

            <div className="phub-card phub-flex-col">
              <div className="phub-card-t">📚 项目库绑定 <span className={'phub-pill ' + (kbInfo ? 'ok' : 'mut')}>{kbInfo ? '项目联动中' : '未绑定'}</span></div>
              {kbInfo ? (
                <>
                  <div className="phub-kv-mini"><span>绑定项目库：<b>{kbInfo.name}</b></span></div>
                  <div className="phub-kv-mini"><span>库内文档数：{kbInfo.docs || 0} 篇（含「剧本档案 / 故事档案.md」自动同步）</span></div>
                  <div className="phub-kv-mini"><span>名称保护：关联期间不可重命名，防同步错乱</span></div>
                </>
              ) : <div className="phub-card-p">当前项目还没有绑定项目库。绑定后项目剧本、故事档案会自动同步到项目库，且绑定后项目库名称锁定不可改。</div>}
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 'auto' }}>
                {kbInfo && <button className="phub-btn primary sm" disabled={kbSyncBusy} onClick={syncProjectKbUI}>{kbSyncBusy ? '同步中…' : '立即同步到项目库'}</button>}
                <button className="phub-btn sm" onClick={() => { location.hash = kbInfo ? ('#/knowledge?kb=' + encodeURIComponent(kbInfo.id)) : '#/knowledge' }}>打开项目库 →</button>
              </div>
            </div>

            <div className="phub-card phub-flex-col">
              <div className="phub-card-t">🧩 故事档案与素材齐套（只读）</div>
              {(() => {
                const kinds = {}
                assets.forEach(a => { const k = a.kind || a.category || '其他'; kinds[k] = (kinds[k] || 0) + 1 })
                const kindEntries = Object.entries(kinds).slice(0, 8)
                return (
                  <>
                    <div className="phub-kv-mini"><span>项目素材总数：<b>{assets.length}</b> 项</span></div>
                    <div className="ov-chips" style={{ display: 'flex', gap: 5, flexWrap: 'wrap', margin: '4px 0' }}>
                      {kindEntries.length ? kindEntries.map(([k, n]) => <span key={k} className="phub-pill mut">{k} {n}</span>) : <span style={{ fontSize: 12, color: 'var(--muted)' }}>还没有素材</span>}
                    </div>
                    <div className="phub-kv-mini"><span>故事档案条目：人物 {Array.isArray(bibleInfo?.people) ? bibleInfo.people.length : 0} · 伏笔 {Array.isArray(bibleInfo?.threads) ? bibleInfo.threads.length : 0} · 地点 {Array.isArray(bibleInfo?.locations) ? bibleInfo.locations.length : 0}</span></div>
                  </>
                )
              })()}
              <div className="phub-card-p">素材生成、提示词调整与档案修改统一在短剧工作室进行，此处只做家底盘点。</div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 'auto' }}>
                <button className="phub-btn sm" onClick={() => { location.hash = '#/scripts?tab=assets' }}>去工作室素材 →</button>
                <button className="phub-btn sm" onClick={() => { location.hash = '#/scripts?tab=bible' }}>去故事档案 →</button>
              </div>
            </div>
          </div>

          <div className="phub-card">
            <div className="phub-card-t">🗂 历史版本与成片交付入口</div>
            <div className="phub-card-p">为避免数据不一致，剧本修改历史恢复、方案版本与成片打包导出统一收归「短剧工作室」执行。项目系统不再重复摆放恢复与导出面板。</div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8 }}>
              <button className="phub-btn sm" onClick={() => goStudioWithHandoff('', '', 'script')}>去短剧工作室管理剧本与历史 →</button>
              <button className="phub-btn primary sm" onClick={() => { location.hash = '#/scripts?tab=deliver' }}>去短剧工作室 · 交付 →</button>
            </div>
          </div>
        </div>
      )}

      {/* 新建剧集弹窗 */}
      {epCreateOpen && (
        <div className="phub-modal-mask" onClick={() => setEpCreateOpen(false)}>
          <div className="phub-modal" onClick={e => e.stopPropagation()}>
            <div className="phub-modal-t">新建剧集</div>
            <div className="phub-field"><label>剧集标题</label><input className="phub-input" style={{ width: '100%', boxSizing: 'border-box' }} placeholder={`第${scripts.length + 1}集`} value={newEpTitle} onChange={e => setNewEpTitle(e.target.value)} /></div>
            <div className="phub-field"><label>剧本正文（不能为空）</label><textarea className="phub-textarea" rows={10} placeholder="把这一集的剧情正文粘贴或写在这里…" value={newEpBody} onChange={e => setNewEpBody(e.target.value)} /></div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button className="phub-btn" onClick={() => setEpCreateOpen(false)}>取消</button>
              <button className="phub-btn primary" onClick={createEpisodeUI}>创建</button>
            </div>
          </div>
        </div>
      )}

      {/* 新增分镜弹窗 */}
      {shotCreateOpen && (
        <div className="phub-modal-mask" onClick={() => setShotCreateOpen(false)}>
          <div className="phub-modal" onClick={e => e.stopPropagation()}>
            <div className="phub-modal-t">新增分镜镜头（追加，不会覆盖已有分镜）</div>
            <div className="phub-field"><label>所属剧集</label>
              <select className="phub-select" style={{ width: '100%' }} value={newShotForm.script_id || (shotEpFilter !== 'all' ? shotEpFilter : (scripts[0]?.id || ''))} onChange={e => setNewShotForm(f => ({ ...f, script_id: e.target.value }))}>
                {scripts.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}
              </select>
            </div>
            <div className="phub-field"><label>镜头标题（可选）</label><input className="phub-input" style={{ width: '100%', boxSizing: 'border-box' }} placeholder="如：雨夜巷口对峙" value={newShotForm.title} onChange={e => setNewShotForm(f => ({ ...f, title: e.target.value }))} /></div>
            <div className="phub-field"><label>画面提示词</label><textarea className="phub-textarea" rows={4} placeholder="描述画面构图、光线、人物动作、镜头景别…" value={newShotForm.prompt} onChange={e => setNewShotForm(f => ({ ...f, prompt: e.target.value }))} /></div>
            <div className="phub-field"><label>时长（秒）</label><input className="phub-input" type="number" min="1" max="60" value={newShotForm.duration} onChange={e => setNewShotForm(f => ({ ...f, duration: e.target.value }))} /></div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button className="phub-btn" onClick={() => setShotCreateOpen(false)}>取消</button>
              <button className="phub-btn primary" onClick={createShotUI}>添加镜头</button>
            </div>
          </div>
        </div>
      )}

      {/* 发送到画布弹窗 */}
      {sendOpen && (
        <div className="phub-modal-mask" onClick={() => !sendingCv && setSendOpen(false)}>
          <div className="phub-modal" onClick={e => e.stopPropagation()}>
            <div className="phub-modal-t">📤 发送到画布</div>
            <p className="phub-card-p" style={{ color: 'rgba(232,234,242,.75)' }}>把「{project.name}」的剧集与分镜同步到画布。短剧工作室不再出现发送画布按钮，统一在这里操作；你在画布上手动添加的节点不会被清掉。</p>
            <div className="phub-field">
              <label>发送范围</label>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="radio" checked={sendScope === 'project'} onChange={() => setSendScope('project')} />整个项目（推荐）</label>
                <label style={{ display: 'flex', gap: 6, alignItems: 'center' }}><input type="radio" checked={sendScope === 'episode'} onChange={() => setSendScope('episode')} />仅指定某一集</label>
              </div>
            </div>
            {sendScope === 'episode' && (
              <div className="phub-field"><label>选择剧集</label>
                <select className="phub-select" style={{ width: '100%' }} value={sendSid || scripts[0]?.id || ''} onChange={e => setSendSid(e.target.value)}>
                  {scripts.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}
                </select>
              </div>
            )}
            <div className="phub-field">
              <label style={{ display: 'flex', gap: 8, alignItems: 'center', cursor: 'pointer' }}><input type="checkbox" checked={sendOpenAfter} onChange={e => setSendOpenAfter(e.target.checked)} />发送完成后立即打开画布</label>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button className="phub-btn" disabled={sendingCv} onClick={() => setSendOpen(false)}>取消</button>
              <button className="phub-btn primary" disabled={sendingCv} onClick={async () => { const cid = await doSendToCanvas(sendScope, sendSid || scripts[0]?.id || '', sendOpenAfter); if (cid) setSendOpen(false) }}>{sendingCv ? '正在发送…' : '确认发送'}</button>
            </div>
          </div>
        </div>
      )}

      {/* 批量生成确认弹窗 */}
      {batchConfirm && (
        <div className="phub-modal-mask" onClick={() => setBatchConfirm(null)}>
          <div className="phub-modal" onClick={e => e.stopPropagation()}>
            <div className="phub-modal-t">确认批量生成画面？</div>
            <p className="phub-card-p">即将为以下 {batchConfirm.length} 个镜头提交出图任务（会消耗出图额度）：</p>
            <div className="phub-list" style={{ maxHeight: 260, overflowY: 'auto' }}>
              {batchConfirm.map(s => <div key={s.id} className="phub-row"><span>{s.title || '镜头'}</span><span className="phub-pill mut">{s.duration || 3}s</span></div>)}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16 }}>
              <button className="phub-btn" onClick={() => setBatchConfirm(null)}>取消</button>
              <button className="phub-btn primary" onClick={runBatchGenerate}>确认生成</button>
            </div>
          </div>
        </div>
      )}

      {/* 放大预览播放器 */}
      {stageFull && curShot && (
        <div className="phub-modal-mask" style={{ background: 'rgba(0,0,0,.92)', zIndex: 380 }} onClick={() => { setStageFull(false); setPlaying(false) }}>
          <div style={{ width: 'min(1100px, 96vw)' }} onClick={e => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', color: '#fff', marginBottom: 10, alignItems: 'center' }}>
              <span style={{ fontWeight: 700 }}>{curShot.title || '镜头预览'} · {curShot.shot_size || ''}</span>
              <button className="phub-btn sm" onClick={() => { setStageFull(false); setPlaying(false) }}>关闭 Esc</button>
            </div>
            <div className="phub-stage" style={{ maxHeight: '75vh' }}>
              {curInfo.url ? (curInfo.isVideo ? <video ref={videoRef} src={curInfo.url} controls autoPlay /> : <img src={curInfo.url} className={playing ? 'phub-stage-ken' : ''} alt="" />) : (
                <div className="phub-stage-ctr" style={{ color: '#fff' }}>当前镜头还没有画面，可先点下方播放看文字预排</div>
              )}
              {showCap && curShot.dialogue && <div className="phub-stage-cap" style={{ fontSize: 20 }}>{curShot.dialogue}</div>}
            </div>
            <div className="phub-playbar">
              <button className="phub-btn sm primary" onClick={() => { setPlayProgress(0); setPlaying(true) }}>▶ 从当前连播</button>
              <button className="phub-btn sm" onClick={() => setPlaying(p => !p)}>{playing ? '暂停' : '播放'}</button>
              <span>进度 {Math.round(playProgress * 100)}%</span>
              <div className="phub-spacer" />
              <button className="phub-btn sm" onClick={() => setShowCap(v => !v)}>字幕 {showCap ? '开' : '关'}</button>
            </div>
          </div>
        </div>
      )}

        </div>

      {/* 右侧内嵌停靠 AGENT 面板（与主内容并排，绝不遮挡页面与底部状态栏） */}
      {aiOpen && (
        <aside className="phub-ai-dock">
          <div className="phub-ai-hd">
            <div className="phub-ai-hd-top">
              <div className="phub-ai-title"><span className="phub-ai-ava">✦</span> 制片统筹助理</div>
              <div style={{ display: 'flex', gap: 4 }}>
                <button className="phub-ai-x" title="清空当前对话记录（不改已保存的数据）" onClick={() => { if (!aiBusy) { setAiSteps([]); aiHistoryRef.current = []; pendingRef.current = null } }} style={{ fontSize: 13 }}>清屏</button>
                <button className="phub-ai-x" title="收起" onClick={() => setAiOpen(false)}>×</button>
              </div>
            </div>
          </div>

          <div className="phub-ai-body" ref={aiScrollRef}>
            {aiSteps.length <= 1 && (
              <div className="phub-ai-hero">
                <div className="phub-ai-hero-t">{tab === 'sequel' ? (seqMode === 'script' ? '纯剧本续写引擎（无需小说）' : '双向小说 ↔ 剧本续写引擎') : '制片总控台统筹助手'}</div>
                <div className="phub-ai-hero-p">{tab === 'sequel' ? (seqMode === 'script' ? '不绑定小说，直接按创作方案与已有剧本剧情续写下一集或多集。' : '自动按规则对齐剧本与小说集数；集数齐平后按方案方向续写下一集或多集。') : '规划季集蓝图、盘点进度卡点、发送同步画布、同步项目库，一句话交给我。'}</div>
                <div className="phub-ai-skills">
                  {(tab === 'sequel' ? (seqMode === 'script' ? SEQUEL_AI_SKILLS_SCRIPT : SEQUEL_AI_SKILLS_BOTH) : AI_SKILLS).map((s, i) => (
                    <button key={i} className="phub-ai-skill" disabled={aiBusy} onClick={() => { setAiInput(s.prompt) }}>
                      <div className="phub-ai-skill-t">{s.icon} {s.title}</div>
                      <div className="phub-ai-skill-d">{s.desc}</div>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {tab === 'sequel' && aiSteps.length > 1 && (
              <div className="phub-seq-quickbar">
                {(seqMode === 'script' ? SEQUEL_AI_SKILLS_SCRIPT : SEQUEL_AI_SKILLS_BOTH).map((s, i) => (
                  <button key={i} type="button" className="phub-btn sm" disabled={aiBusy} title={s.desc} onClick={() => sendAi(s.prompt)}>{s.icon} {s.title}</button>
                ))}
              </div>
            )}
            {aiSteps.map(it => {
              if (it.kind === 'msg') return <div key={it._id} className={'phub-ai-msg ' + (it.role === 'user' ? 'user' : it.role === 'sys' ? 'sys' : 'ai')}>{it.text}</div>
              if (it.kind === 'handoff') return (
                <div key={it._id} className="phub-ai-confirm" style={{ borderColor: 'rgba(124,92,255,.45)', background: 'rgba(124,92,255,.08)' }}>
                  <div className="phub-ai-confirm-t">🩺 转交剧本医生处理</div>
                  <div style={{ fontSize: 12, color: 'var(--muted)', lineHeight: 1.55, margin: '4px 0 10px', whiteSpace: 'pre-wrap' }}>
                    {it.scriptTitle ? `目标：${it.scriptTitle} ｜ ` : '范围：整体（由医生判断） ｜ '}{it.text}
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                    <button type="button" className="phub-btn sm primary" onClick={() => {
                      const menu = ['script', 'bible', 'plan', 'director'].includes(it.menu) ? it.menu : 'script'
                      goStudioWithHandoff(it.scriptId || '', it.text || '', menu)
                    }}>一键转交剧本医生（带话过去）→</button>
                  </div>
                </div>
              )
              if (it.kind === 'trace') {
                const okCnt = it.items.filter(x => x.status === 'ok').length
                const open = it.running || aiTraceOpen[it._id] !== false
                return (
                  <div key={it._id} className="phub-ai-trace">
                    <div className="phub-ai-trace-hd" onClick={() => setAiTraceOpen(p => ({ ...p, [it._id]: !open }))}>
                      <span>{it.running ? '⏳' : '✓'} {it.title}（{okCnt}/{it.items.length} 步完成）</span>
                      <span>{open ? '收起' : '展开'}</span>
                    </div>
                    {open && (
                      <div className="phub-ai-trace-bd">
                        {it.items.map((x, i) => (
                          <div key={i} className={'phub-ai-step ' + x.status}>
                            <span className="phub-ai-step-ic">{x.status === 'ok' ? '✓' : x.status === 'err' ? '✕' : '•'}</span>
                            <span>{x.detail}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )
              }
              if (it.kind === 'confirm') return (
                <div key={it._id} className="phub-ai-confirm" style={it.state !== 'pending' ? { opacity: .65, borderColor: 'rgba(255,255,255,.15)' } : {}}>
                  <div className="phub-ai-confirm-t">{it.state === 'pending' ? '⚠ 操作确认' : it.state === 'confirmed' ? '✓ 已确认并执行' : '已取消'}</div>
                  <ul className="phub-ai-confirm-list">
                    {it.calls.map((c, i) => <li key={i}>{describeConfirm(c)}</li>)}
                  </ul>
                  {it.state === 'pending' && (
                    <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                      <button className="phub-btn sm" disabled={aiBusy} onClick={() => confirmSensitive(it._id, false)}>取消</button>
                      <button className="phub-btn sm primary" disabled={aiBusy} onClick={() => confirmSensitive(it._id, true)}>确认执行</button>
                    </div>
                  )}
                </div>
              )
              return null
            })}
            {aiBusy && <div className="phub-ai-msg ai" style={{ fontSize: 12, color: 'rgba(232,234,242,.65)' }}>制片统筹助理正在思考与执行…</div>}
          </div>

          <div className="phub-ai-ft">
            <div className="phub-ai-box">
              <textarea className="phub-ai-ta" placeholder={tab === 'sequel' ? (seqMode === 'script' ? '例如：按方案续写 1 集剧本 / 连续续写 3 集，下一集让主角陷入绝境…' : '例如：把超出的剧本转成小说 / 按方案续写 3 集（双方同步）/ 只续写 2 章小说…') : '例如：帮我规划第 2 季大纲 / 同步项目到画布 / 我想改第 3 集结尾（生成转交卡）…'} value={aiInput}
                onChange={e => setAiInput(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendAi() } }} />
              <div className="phub-ai-ft-bar">
                <span className="phub-ai-ft-hint">Enter 发送 · Shift+Enter 换行</span>
                <button className="phub-ai-send" disabled={aiBusy || !aiInput.trim()} onClick={() => sendAi()}>↑</button>
              </div>
            </div>
          </div>
        </aside>
      )}
      </div>

      {dcOpen && <DeliveryCenter pid={pid} scriptId="" open={dcOpen} onClose={() => setDcOpen(false)} />}
    </div>
  )
}

function checkedIdsCount(c) {
  return Object.keys(c || {}).filter(k => c[k]).length
}
