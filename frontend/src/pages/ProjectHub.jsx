import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { get, post, patch, del, req } from '../api.js'
import { uiTypeConfirm } from '../ui.js'
import { sendProjectToCanvas } from '../projectCanvas.js'
import { cvEnsure, cvOpen } from '../canvasStore.js'
import DeliveryCenter from '../components/DeliveryCenter.jsx'
import '../projectHub.css'

const EP_PREFIX_RE = /^第\s*[0-9一二三四五六七八九十百千]+\s*[集话章]\s*[·\-—_.:：、\s]*/
const stripEpPrefix = (t) => String(t || '').replace(EP_PREFIX_RE, '').trim()
const formatEpNoTitle = (n, t) => `第${n}集` + (stripEpPrefix(t) ? ' ' + stripEpPrefix(t) : '')

const TABS = [
  { key: 'overview', icon: '◈', label: '项目总览', sub: '一眼看清当前项目的剧集、分镜出图、素材和画布进度，告诉你下一步该做什么。' },
  { key: 'episodes', icon: '✎', label: '剧集与剧本', sub: '按集管理剧本档案（集数编号固定，可改副标题与正文并自动保留历史版本）；精细打磨可一键去短剧工作室。' },
  { key: 'shots', icon: '▦', label: '分镜镜头', sub: '片段卡片 + 大预览播放器 + 底部胶片条一体工作台：改提示词、出画面、批量生成、预排连播（带台词字幕）。' },
  { key: 'assets', icon: '▧', label: '素材总库', sub: '汇总当前项目所有角色、场景、道具和图片视频素材，方便查找、重命名和整理提示词。' },
  { key: 'canvas', icon: '❖', label: '画布与发送', sub: '全站唯一「发送到画布」入口就在这里：把项目剧本与分镜同步成画布，或新建独立自由画布。' },
  { key: 'history', icon: '↺', label: '历史与交付', sub: '查看剧本历史版本（可安全恢复）与方案版本，打开发行交付中心导出成片工程。' },
]

const MOD_MAP = {
  outline: 'episodes', script: 'episodes', links: 'episodes', segments: 'episodes',
  storyboard: 'shots', assets: 'assets', edit: 'history', deliver: 'history', history: 'history',
  canvas: 'canvas', overview: 'overview', episodes: 'episodes', shots: 'shots',
}

const SENSITIVE_TOOLS = new Set(['delete_episodes', 'delete_shots', 'batch_generate_shots', 'send_project_to_canvas'])

const TOOL_LABELS = {
  get_project_stats: '统计项目数据',
  list_episodes: '列出剧集',
  read_episode: '读取剧集正文',
  list_shots: '读取分镜列表',
  create_episode: '新建剧集',
  update_episode: '修改剧集',
  create_shots: '追加分镜镜头',
  update_shots: '修改分镜提示词/参数',
  rename_asset: '素材重命名',
  update_asset_prompt: '修改素材提示词',
  create_free_canvas: '新建自由画布',
  delete_episodes: '删除剧集（敏感）',
  delete_shots: '删除分镜（敏感）',
  batch_generate_shots: '批量生成画面（敏感）',
  send_project_to_canvas: '发送到画布（敏感）',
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
  { icon: '◈', title: '分析项目进度', desc: '看看哪些剧集没分镜、哪些还没出图', prompt: '帮我分析一下当前项目整体进度：多少集了、每集分镜数和出图情况、哪些地方最需要先补，给我一个简洁清单。' },
  { icon: '✎', title: '写一集并拆镜头', desc: '新建剧集正文并追加多个分镜', prompt: '帮我在当前项目写一集新剧情的完整剧本（题材你来定一个精彩的悬念片段，300字左右），存好后再拆成 4 个分镜镜头并写好画面提示词。' },
  { icon: '▦', title: '优化分镜提示词', desc: '润色当前项目的分镜画面描述', prompt: '请先列出当前项目分镜，挑前 3 个分镜把它们的画面提示词润色得更有电影镜头感（写光影、景别、构图细节），然后直接修改保存到分镜里。' },
  { icon: '❖', title: '发送画布并建草稿画', desc: '同步项目画布并新建自由草稿画布', prompt: '帮我把当前项目发送到画布（先不用打开跳转，只同步保存），然后新建一张叫「分镜灵感草稿」的自由画布。' },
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
      const cvList = Array.isArray(cv) ? cv : []
      setCanvases(cvList.filter(c =>
        c.project_id === pid || c.id === `cv_root_${pid}` || c.id === `cv_tree_${pid}` ||
        (c.id || '').startsWith('cv_ep_') && sids.has(c.id.slice(6))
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
      const modParam = { episodes: 'script', shots: 'storyboard', assets: 'assets', history: 'history', canvas: 'canvas', overview: 'overview' }[t] || 'overview'
      if ((location.hash || '').includes('#/project')) {
        const next = `#/project?mod=${modParam}`
        if (location.hash !== next) window.history.replaceState(null, '', next)
      }
    } catch (e) {}
  }

  const goScripts = () => { location.hash = '#/scripts' }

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
        const openAfter = args.open_canvas !== false
        const cid = await doSendToCanvas(args.scope === 'episode' ? 'episode' : 'project', args.script_id ? resolveScriptIdLocal(args.script_id) : '', openAfter)
        return { ok: true, canvas_id: cid, opened: openAfter, message: '项目已同步到画布' + (openAfter ? '并跳转打开' : '') }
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
        return `把当前项目同步发送到画布（${a.scope === 'episode' ? '指定某一集' : '整个项目'}），${a.open_canvas === false ? '只同步保存不跳转' : '同步后自动打开画布'}`
      default: return call.tool
    }
  }

  const buildAiContext = () => {
    const per = scripts.map(s => ({
      id: s.id, title: s.title, chars: s.chars || 0,
      shots: shots.filter(x => x.script_id === s.id).length,
      done: shots.filter(x => x.script_id === s.id && shotStatus(x, assetsMap).key === 'done').length,
    }))
    const shotBrief = shots.slice(0, 60).map(s => ({ id: s.id, ep: scriptsMap[s.script_id]?.title || '', idx: s.idx, dur: s.duration, status: shotStatus(s, assetsMap).key, prompt: String(s.prompt || '').slice(0, 90) }))
    return JSON.stringify({
      当前项目: { id: pid, 名称: project?.name || '' },
      当前所在页签: TABS.find(t => t.key === tab)?.label || tab,
      剧集列表: per,
      分镜摘要_前60个: shotBrief,
      素材总数: assets.length,
      项目关联画布数: canvases.length,
      当前工作台选中: { 剧集筛选: shotEpFilter === 'all' ? '全部' : (scriptsMap[shotEpFilter]?.title || ''), 选中分镜id: curShot?.id || '' },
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
          history = [...history, { role: 'assistant', content: txt }, { role: 'user', content: `[系统提示] 无需向用户索要参数。刚建好的剧集 script_id 是 ${lastCreatedScriptIdRef.current}（也可填 last_created），请立即继续用 create_shots 把剩余分镜镜头追加完成。` }]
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
            <div className="phub-hero-sub">项目系统是项目级的档案库、分镜镜头工作台与画布发送中心；你的短剧工作室完全独立不受影响。</div>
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
        <button className="phub-btn primary sm" onClick={() => setSendOpen(true)}>📤 发送到画布</button>
        <button className="phub-btn sm" onClick={goScripts}>短剧工作室 →</button>
        <button className={'phub-btn sm' + (aiOpen ? ' primary' : '')} onClick={() => {
          const next = !aiOpen
          setAiOpen(next)
          if (next && !aiSteps.length) pushStep({ kind: 'msg', role: 'ai', text: '你好，我是项目专属 Agent。可以帮你写剧集、拆分镜、润色提示词、整理素材和发送画布。' })
        }}>✦ 项目 AGENT</button>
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
      {/* 1. 项目总览 */}
      {tab === 'overview' && (
        <div className="phub-tab-page">
          <div className="phub-stats">
            <div className="phub-stat" onClick={() => switchTab('episodes')}>
              <div className="phub-stat-v">{scripts.length}</div>
              <div className="phub-stat-l">剧集总数 · 共 {scripts.reduce((n, s) => n + (s.chars || 0), 0).toLocaleString()} 字</div>
            </div>
            <div className="phub-stat" onClick={() => switchTab('shots')}>
              <div className="phub-stat-v">{doneShots} <span style={{ fontSize: 16, color: 'rgba(232,234,242,.5)' }}>/ {shots.length}</span></div>
              <div className="phub-stat-l">分镜已出画面 · {shots.length ? Math.round(doneShots / shots.length * 100) : 0}%</div>
            </div>
            <div className="phub-stat" onClick={() => switchTab('assets')}>
              <div className="phub-stat-v">{assets.length}</div>
              <div className="phub-stat-l">项目素材数</div>
            </div>
            <div className="phub-stat" onClick={() => switchTab('canvas')}>
              <div className="phub-stat-v">{canvases.length}</div>
              <div className="phub-stat-l">项目关联画布</div>
            </div>
          </div>
          <div className="phub-grid2">
            <div className="phub-card">
              <div className="phub-card-t">下一步该做什么</div>
              <div className="phub-list">
                {!scripts.length && <div className="phub-row"><span>还没有剧集，先写第一集剧本</span><button className="phub-btn sm primary" onClick={() => switchTab('episodes')}>去写剧集</button></div>}
                {scripts.some(s => !shots.some(x => x.script_id === s.id)) && (
                  <div className="phub-row"><span>{scripts.filter(s => !shots.some(x => x.script_id === s.id)).length} 集还没分镜</span><button className="phub-btn sm" onClick={() => { setAiOpen(true); sendAi('请查看当前还没分镜的剧集，帮我为其中一集拆 4 个分镜镜头并写好提示词（先告诉我拆哪集再执行）') }}>让 AGENT 帮拆</button></div>
                )}
                {shots.length - doneShots > 0 && (
                  <div className="phub-row"><span>还有 {shots.length - doneShots} 个镜头未出画面</span><button className="phub-btn sm primary" onClick={() => switchTab('shots')}>去镜头工作台</button></div>
                )}
                <div className="phub-row"><span>把整项目剧本分镜发送到画布编排</span><button className="phub-btn sm" onClick={() => setSendOpen(true)}>发送到画布</button></div>
                <div className="phub-row"><span>交付前体检、导出剪辑工程</span><button className="phub-btn sm" onClick={() => setDcOpen(true)}>打开交付中心</button></div>
              </div>
            </div>
            <div className="phub-card">
              <div className="phub-card-t">项目创作方案 {plan && <span className="phub-pill mut">版本 v{plan.version || 1}</span>}</div>
              {plan ? (
                <div style={{ fontSize: 12.5, color: 'rgba(232,234,242,.78)', lineHeight: 1.8 }}>
                  {['genre', 'aspect', 'style', 'tone', 'logline', 'visual_style', 'art_style'].some(k => plan[k]) ? (
                    Object.entries(plan).filter(([k, v]) => typeof v === 'string' && v && ['genre', 'aspect', 'style', 'tone', 'logline', 'visual_style', 'art_style', 'ratio'].includes(k)).slice(0, 5).map(([k, v]) => (
                      <div key={k}><span className="phub-pill mut" style={{ marginRight: 8 }}>{({ genre: '类型', aspect: '画幅', ratio: '画幅', style: '风格', tone: '基调', logline: '一句话故事', visual_style: '画风', art_style: '美术风格' })[k] || k}</span>{v}</div>
                    ))
                  ) : (
                    <div style={{ color: 'rgba(232,234,242,.55)' }}>方案已记录 {Object.keys(plan).filter(k => plan[k] && typeof plan[k] === 'string').length} 项字段，完整方案可在短剧工作室查看编辑。</div>
                  )}
                </div>
              ) : (
                <p className="phub-card-p">暂未填写创作方案或正在读取中。短剧工作室与本项目系统共用同一份项目数据。</p>
              )}
              <button className="phub-btn sm" onClick={goScripts}>去短剧工作室编辑方案 →</button>
            </div>
          </div>
          <div className="phub-card phub-grow-card">
            <div className="phub-card-t">剧集进度速览 <button className="phub-btn sm" onClick={() => switchTab('episodes')}>全部剧集 →</button></div>
            {scripts.length ? (
              <div className="phub-list">
                {scripts.map((s, i) => {
                  const ss = shots.filter(x => x.script_id === s.id)
                  const dn = ss.filter(x => shotStatus(x, assetsMap).key === 'done').length
                  return (
                    <div key={s.id} className="phub-row">
                      <span><b>{s.title || `第${i + 1}集`}</b> <span style={{ color: 'rgba(232,234,242,.5)', marginLeft: 8 }}>{s.chars || 0} 字</span></span>
                      <span style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                        <span className="phub-pill mut">分镜 {ss.length}</span>
                        <span className={'phub-pill ' + (ss.length && dn === ss.length ? 'ok' : 'mut')}>出图 {dn}/{ss.length}</span>
                        <button className="phub-btn sm" onClick={() => { setShotEpFilter(s.id); switchTab('shots') }}>镜头</button>
                      </span>
                    </div>
                  )
                })}
              </div>
            ) : <p className="phub-card-p">{loading ? '加载中…' : '暂无剧集'}</p>}
          </div>
        </div>
      )}
      {/* 2. 剧集与剧本 */}
      {tab === 'episodes' && (
        <div className="phub-ep-layout phub-fill-h">
          <div className="phub-card phub-flex-col">
            <div className="phub-card-t">剧集列表 <button className="phub-btn sm primary" onClick={() => setEpCreateOpen(true)}>＋ 新建剧集</button></div>
            <div className="phub-ep-items">
              {scripts.map(s => (
                <div key={s.id} className={'phub-ep-item' + (s.id === epId ? ' on' : '')} onClick={() => setEpId(s.id)}>
                  <div className="phub-ep-item-t">{s.title || '未命名剧集'}</div>
                  <div className="phub-ep-item-m"><span>{s.chars || 0} 字</span><span>分镜 {shots.filter(x => x.script_id === s.id).length}</span></div>
                </div>
              ))}
              {!scripts.length && (
                <div className="phub-empty-fill">
                  <div style={{ fontSize: 30, marginBottom: 8 }}>✎</div>
                  <div style={{ fontWeight: 600, marginBottom: 4 }}>还没有剧集</div>
                  <p className="phub-card-p">新建第一集剧本，开始你的项目创作</p>
                  <button className="phub-btn primary sm" onClick={() => setEpCreateOpen(true)}>＋ 新建第一集</button>
                </div>
              )}
            </div>
          </div>
          <div className="phub-card phub-flex-col">
            {epFull ? (
              <>
                <div className="phub-toolbar" style={{ marginBottom: 10, flexWrap: 'wrap' }}>
                  <span className="phub-pill" title="集数按当前剧集顺序自动编号，不可修改" style={{ fontSize: 13, padding: '5px 11px', whiteSpace: 'nowrap' }}>第{epNoCur}集</span>
                  <input className="phub-input" title="仅可修改本集副标题，集数编号固定不可改" style={{ fontWeight: 700, fontSize: 14, flex: 1, minWidth: 140 }} value={stripEpPrefix(epTitle)} onChange={e => { setEpTitle(formatEpNoTitle(epNoCur, e.target.value)); setEpDirty(true) }} placeholder="本集副标题（可选）" />
                  <span className="phub-pill mut">{epBody.length} 字</span>
                  {epDirty && <span className="phub-pill warn">未保存</span>}
                  <button className="phub-btn primary sm" disabled={epSaving || !epDirty} onClick={saveEpisode}>{epSaving ? '保存中…' : '保存修改'}</button>
                  <button className="phub-btn danger sm" onClick={() => deleteEpisodeUI({ id: epId, title: epTitle })}>删除</button>
                  <button className="phub-btn sm" onClick={goScripts}>去短剧工作室 →</button>
                </div>
                <textarea className="phub-textarea phub-ep-body-input" value={epBody} onChange={e => { setEpBody(e.target.value); setEpDirty(true) }} />
              </>
            ) : (
              <div className="phub-empty-fill">
                <div style={{ fontSize: 30, marginBottom: 8 }}>✎</div>
                <div style={{ fontWeight: 600, marginBottom: 4 }}>选择左侧剧集查看与编辑</div>
                <p className="phub-card-p">修改保存后会自动写入历史版本，随时可以恢复</p>
                {!scripts.length && <button className="phub-btn primary" onClick={() => setEpCreateOpen(true)}>＋ 新建第一集剧集</button>}
              </div>
            )}
          </div>
        </div>
      )}

      {/* 3. 分镜镜头工作台（图一参考并升级） */}
      {tab === 'shots' && (
        <div className="phub-studio">
          {/* 单行紧凑工具条 */}
          <div className="phub-studio-bar">
            <span className="phub-pill">片段 {curShot ? String(filteredShots.findIndex(s => s.id === curShot.id) + 1).padStart(2, '0') : '01'} / {filteredShots.length}</span>
            <select className="phub-select" style={{ width: 168, flexShrink: 0 }} value={shotEpFilter} onChange={e => { setShotEpFilter(e.target.value); setPlaying(false) }}>
              <option value="all">全部剧集（{shots.length} 镜）</option>
              {scripts.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}
            </select>
            <input className="phub-input" style={{ flex: 1, minWidth: 100 }} placeholder="搜索镜头标题 / 提示词…" value={shotSearch} onChange={e => setShotSearch(e.target.value)} />
            <button className="phub-btn primary sm" onClick={startBatchGenerate}>▦ 批量生成画面</button>
            <button className="phub-btn sm" onClick={open3DPreview}>◈ 3D 预演</button>
            <button className="phub-btn sm" onClick={() => setShotCreateOpen(true)}>＋ 新增镜头</button>
          </div>

          {!filteredShots.length ? (
            <div className="phub-card" style={{ textAlign: 'center', padding: 30, flex: 1 }}>
              <p className="phub-card-p" style={{ fontSize: 13 }}>{scripts.length ? '当前筛选条件下没有分镜镜头，可手动新增或让项目 AGENT 帮你拆分。' : '还没有剧集和分镜，先让项目 AGENT 帮你写并拆镜头吧。'}</p>
              <div style={{ display: 'flex', gap: 8, justifyContent: 'center', flexWrap: 'wrap' }}>
                <button className="phub-btn primary sm" onClick={() => setShotCreateOpen(true)} disabled={!scripts.length}>＋ 新增一个镜头</button>
                <button className="phub-btn sm" onClick={() => { setAiOpen(true); sendAi('帮我查看当前项目剧集，选第一集按剧情节奏追加 6 个分镜镜头（每个 3-5 秒，写好电影感画面提示词）') }}>✦ 让 AGENT 帮我拆分镜</button>
              </div>
            </div>
          ) : (
            <>
              <div className="phub-studio-body">
                {/* 左侧片段卡片列表（内部滚动） */}
                <div className="phub-shot-list">
                  {filteredShots.map((s, i) => {
                    const st = shotStatus(s, assetsMap)
                    const d = shotDraft[s.id] || {}
                    const isOn = curShot?.id === s.id
                    return (
                      <div key={s.id} className={'phub-shot-item' + (isOn ? ' on' : '')} onClick={() => { if (!isOn) { setPlaying(false); setPlayProgress(0) } setSelShotId(s.id) }}>
                        <div className="phub-shot-head" style={{ marginBottom: 5 }}>
                          <input type="checkbox" checked={!!checked[s.id]} onClick={e => e.stopPropagation()} onChange={e => setChecked(p => ({ ...p, [s.id]: e.target.checked }))} title="勾选用于批量生成" />
                          <span className="phub-shot-title">{s.title || `镜头 ${i + 1}`}</span>
                          <span className={'phub-pill ' + st.cls} style={{ fontSize: 10.5, padding: '2px 7px' }}>{st.label}</span>
                        </div>
                        <div style={{ display: 'flex', gap: 5, alignItems: 'center', marginBottom: 5 }}>
                          {s.shot_size && <span className="phub-pill mut" style={{ fontSize: 10.5, padding: '1px 7px' }}>{s.shot_size}</span>}
                          {shotEpFilter === 'all' && scriptsMap[s.script_id] && <span className="phub-pill mut" style={{ fontSize: 10.5, padding: '1px 7px' }}>{scriptsMap[s.script_id].title}</span>}
                          <label style={{ fontSize: 11, color: 'rgba(160,168,195,.8)', marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                            ⏱ <input className="phub-input" style={{ width: 42, padding: '2px 5px', fontSize: 11.5 }} value={d.duration !== undefined ? d.duration : (s.duration || '')} onClick={e => e.stopPropagation()} onChange={e => setShotDraft(p => ({ ...p, [s.id]: { ...p[s.id], duration: e.target.value } }))} onBlur={() => saveShotDraft(s)} /> s
                          </label>
                        </div>
                        <textarea className="phub-textarea" style={{ fontSize: 12, minHeight: 46, padding: '6px 8px', background: 'rgba(0,0,0,.2)' }} rows={2}
                          placeholder="画面提示词…"
                          value={d.prompt !== undefined ? d.prompt : (s.prompt || '')}
                          onClick={e => e.stopPropagation()}
                          onChange={e => setShotDraft(p => ({ ...p, [s.id]: { ...p[s.id], prompt: e.target.value } }))}
                          onBlur={() => saveShotDraft(s)} />
                        <div style={{ display: 'flex', gap: 6, marginTop: 6, alignItems: 'center' }} onClick={e => e.stopPropagation()}>
                          <button className="phub-btn sm" style={{ padding: '3px 8px', fontSize: 11 }} disabled={!!genBusy[s.id] || st.key === 'generating' || !(String(d.prompt !== undefined ? d.prompt : (s.prompt || '')).trim())} title="需先填写或生成画面提示词（提示词为空不可生成）" onClick={() => genOneShot(s)}>{st.key === 'generating' ? '生成中…' : '生成画面'}</button>
                          {s.dialogue && <span title={s.dialogue} style={{ fontSize: 11, color: 'rgba(160,168,195,.75)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>台词：{s.dialogue}</span>}
                          <div className="phub-spacer" />
                          <button className="phub-btn sm" style={{ padding: '3px 7px' }} onClick={() => moveShot(s, -1)} title="镜头前移">↑</button>
                          <button className="phub-btn sm" style={{ padding: '3px 7px' }} onClick={() => moveShot(s, 1)} title="镜头后移">↓</button>
                        </div>
                      </div>
                    )
                  })}
                </div>

                {/* 右侧大预览播放器（弹性舞台撑满剩余空间） */}
                <div className="phub-preview-panel">
                  <div className="phub-preview-bar">
                    <span className={'phub-pill ' + curInfo.cls}>{curInfo.label}</span>
                    <span className="phub-preview-title">{curShot.title || '当前镜头'}</span>
                    <div className="phub-spacer" />
                    <button className="phub-btn sm" onClick={() => setStageFull(true)}>⛶ 放大预览</button>
                    <button className="phub-btn primary sm" disabled={!!genBusy[curShot.id] || curInfo.key === 'generating' || !(String(shotDraft[curShot.id]?.prompt ?? curShot.prompt ?? '').trim())} title="需先填写或生成画面提示词（提示词为空不可生成）" onClick={() => genOneShot(curShot)}>
                      {curInfo.key === 'generating' ? '生成中…' : (curInfo.key === 'done' ? '重新生成画面' : '生成画面')}
                    </button>
                  </div>
                  <div className="phub-stage phub-stage-flex">
                    {curInfo.url ? (
                      curInfo.isVideo ? (
                        <video ref={videoRef} src={curInfo.url} controls={!playing} autoPlay={playing} onEnded={advanceShot} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
                      ) : (
                        <img src={curInfo.url} className={playing ? 'phub-stage-ken' : ''} alt={curShot.title || ''} />
                      )
                    ) : curInfo.key === 'generating' ? (
                      <div className="phub-stage-ctr" style={{ color: '#fff' }}>
                        <div style={{ fontSize: 24, marginBottom: 8 }}>◌</div>
                        <div>画面生成中，完成后自动显示…</div>
                      </div>
                    ) : (
                      <div className="phub-stage-ctr">
                        <div style={{ color: curInfo.key === 'failed' ? '#ff8d9d' : 'rgba(255,255,255,.6)', marginBottom: 12, fontSize: 12.5 }}>
                          {curInfo.key === 'failed' ? '上次生成失败' : (!(String(shotDraft[curShot.id]?.prompt ?? curShot.prompt ?? '').trim()) ? '画面提示词为空，请先填写或生成提示词' : '当前镜头还没有画面，可直接出图')}
                        </div>
                        <button className="wbtn" disabled={!(String(shotDraft[curShot.id]?.prompt ?? curShot.prompt ?? '').trim())} title="画面提示词为空不可生成" onClick={() => genOneShot(curShot)}>生成画面</button>
                      </div>
                    )}
                    {showCap && curShot.dialogue && <div className="phub-stage-cap">{curShot.dialogue}</div>}
                    <div className="phub-stage-badge">{curShot.shot_size || '分镜镜头'} · {curDur}s</div>
                  </div>
                  <div className="phub-playbar">
                    <button className="phub-btn sm" title="按每个镜头秒数自动顺序预排连播" onClick={() => { if (!playing && curInfo.isVideo && videoRef.current) { videoRef.current.play().catch(() => {}) } setPlaying(p => !p) }}>{playing ? '⏸ 暂停' : '▶ 播放'}</button>
                    <button className="phub-btn sm" onClick={() => { setPlaying(false); setPlayProgress(0); advanceShot() }} title="下一镜头">⏭</button>
                    <input type="range" min="0" max="1000" value={Math.round(playProgress * 1000)} onChange={e => {
                      const v = Number(e.target.value) / 1000
                      setPlayProgress(v)
                      if (curInfo.isVideo && videoRef.current && videoRef.current.duration) videoRef.current.currentTime = v * videoRef.current.duration
                    }} />
                    <span>{fmtClock(playProgress * curDur)} / {fmtClock(curDur)}</span>
                    <button className={'phub-btn sm' + (showCap ? ' primary' : '')} onClick={() => setShowCap(v => !v)}>字幕 {showCap ? '开' : '关'}</button>
                  </div>
                </div>
              </div>

              {/* 底部胶片片段条（固定在首屏内） */}
              <div className="phub-filmstrip">
                <div className="phub-film-tools">
                  <span>已选 {checkedIdsCount(checked)} 项</span>
                  {checkedIdsCount(checked) > 0 && <button className="phub-btn sm" style={{ padding: '2px 8px', fontSize: 11 }} onClick={() => setChecked({})}>取消勾选</button>}
                  <div className="phub-spacer" />
                  <button className="phub-btn sm" style={{ padding: '3px 9px', fontSize: 11.5 }} onClick={() => { if (filteredShots[0]) setSelShotId(filteredShots[0].id); setPlayProgress(0); setPlaying(true) }}>✦ 从头预排连播</button>
                  <button className="phub-btn sm" style={{ padding: '3px 9px', fontSize: 11.5 }} onClick={() => switchTab('canvas')}>画布与发送 →</button>
                </div>
                <div className="phub-film-strip">
                  {filteredShots.map((s, i) => {
                    const st = shotStatus(s, assetsMap)
                    return (
                      <div key={s.id} className={'phub-film-card' + (curShot?.id === s.id ? ' on' : '')} onClick={() => { setPlaying(false); setPlayProgress(0); setSelShotId(s.id) }}>
                        <div className="phub-film-thumb" style={st.url && !st.isVideo ? { backgroundImage: `url(${st.url})` } : {}}>{st.isVideo ? '▶' : (!st.url ? '▷' : '')}</div>
                        <div className="phub-film-meta">
                          <span style={{ fontWeight: 600 }}>片段 {String(i + 1).padStart(2, '0')} · {s.duration || 3}s</span>
                          <span className={st.cls === 'ok' ? 'phub-fm-ok' : st.cls === 'bad' ? 'phub-fm-bad' : st.cls === 'warn' ? 'phub-fm-warn' : 'phub-fm-mut'} style={{ float: 'right' }}>{st.label.replace('上次生成', '')}</span>
                        </div>
                      </div>
                    )
                  })}
                  <div className="phub-film-add" onClick={() => { setNewShotForm(f => ({ ...f, script_id: shotEpFilter !== 'all' ? shotEpFilter : (curShot?.script_id || '') })); setShotCreateOpen(true) }}>＋</div>
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {/* 4. 素材总库 */}
      {tab === 'assets' && (
        <div className="phub-card phub-fill-card">
          <div className="phub-toolbar">
            {[['all', '全部'], ['character', '角色'], ['scene', '场景'], ['prop', '道具'], ['other', '其他']].map(([k, l]) => (
              <button key={k} className={'phub-btn sm' + (assetKind === k ? ' primary' : '')} onClick={() => setAssetKind(k)}>{l}</button>
            ))}
            <input className="phub-input" placeholder="搜索素材名称 / 提示词" value={assetSearch} onChange={e => setAssetSearch(e.target.value)} />
            <div className="phub-spacer" />
            <span className="phub-pill mut">共 {filteredAssets.length} 项</span>
            <button className="phub-btn sm" onClick={() => location.hash = '#/assets'}>去全局素材库上传 →</button>
          </div>
          {filteredAssets.length ? (
            <div className="phub-assets-grid">
              {filteredAssets.map(a => {
                const u = a.url && a.exists !== false ? a.url : ''
                return (
                  <div key={a.id} className="phub-asset-card">
                    <div className="phub-asset-thumb" style={u && !/\.(mp4|webm|mp3|wav)(\?|$)/i.test(u) ? { backgroundImage: `url(${u})` } : {}}>
                      {!u && '▧'}
                    </div>
                    <div className="phub-asset-body">
                      <div className="phub-asset-name" title={a.name}>{a.name || '未命名素材'}</div>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                        <span className="phub-pill mut" style={{ fontSize: 10.5 }}>{a.kind || a.category || '素材'}</span>
                        <div style={{ display: 'flex', gap: 4 }}>
                          <button className="phub-btn sm" style={{ padding: '2px 7px', fontSize: 11 }} onClick={() => renameAssetUI(a)}>改名</button>
                        </div>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          ) : (
            <div className="phub-empty-fill">
              <div style={{ fontSize: 34, marginBottom: 10 }}>▧</div>
              <div style={{ fontSize: 14, fontWeight: 700, color: '#fff', marginBottom: 6 }}>{assets.length ? '没有符合筛选条件的素材' : '当前项目还没有素材'}</div>
              <p className="phub-card-p" style={{ maxWidth: 420, textAlign: 'center' }}>去短剧工作室生成角色/场景/分镜画面，或去全局素材库上传图片视频，素材会自动汇总到这里。</p>
              <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
                <button className="phub-btn sm primary" onClick={() => switchTab('shots')}>去分镜镜头出图</button>
                <button className="phub-btn sm" onClick={() => location.hash = '#/assets'}>去全局素材库上传</button>
              </div>
            </div>
          )}
        </div>
      )}


      {/* 5. 画布与发送 */}
      {tab === 'canvas' && (
        <div className="phub-tab-page">
          <div className="phub-grid2">
            <div className="phub-card">
              <div className="phub-card-t">📤 发送到画布 <span className="phub-pill ok">项目系统专属</span></div>
              <p className="phub-card-p">「发送到画布」已统一收归项目系统：会把项目目录、各集剧本、分段与分镜自动排成项目联动画布。画布上你自己手动添加的节点不会被删除。</p>
              <div className="phub-list">
                <div className="phub-row">
                  <span>同步整个项目（项目目录画布 + 各集画布）</span>
                  <button className="phub-btn sm primary" disabled={sendingCv} onClick={async () => { await doSendToCanvas('project', '', false); toast('已同步！') }}>仅同步</button>
                </div>
                <div className="phub-row">
                  <span>同步后立即打开项目画布</span>
                  <button className="phub-btn sm primary" disabled={sendingCv} onClick={async () => { await doSendToCanvas('project', '', true) }}>发送并打开</button>
                </div>
                <div className="phub-row" style={{ flexWrap: 'wrap' }}>
                  <select className="phub-select" style={{ flex: 1, minWidth: 150 }} value={sendSid || scripts[0]?.id || ''} onChange={e => setSendSid(e.target.value)}>
                    {scripts.map(s => <option key={s.id} value={s.id}>{s.title}</option>)}
                  </select>
                  <button className="phub-btn sm" disabled={sendingCv || !scripts.length} onClick={() => doSendToCanvas('episode', sendSid || scripts[0]?.id, true)}>同步并打开某一集画布</button>
                </div>
              </div>
            </div>
            <div className="phub-card">
              <div className="phub-card-t">❖ 新建自由画布</div>
              <p className="phub-card-p">自由画布不属于自动同步结构，适合随手排灵感、拼参考图、拉情绪板。里面同样可以用「画布专属 AI 对话」帮你生成和排布节点。</p>
              <div style={{ display: 'flex', gap: 8 }}>
                <input id="phub-newcv-input" className="phub-input" style={{ flex: 1 }} placeholder="输入自由画布名称，如：第二集分镜草稿" />
                <button className="phub-btn primary" onClick={async () => {
                  const inp = document.getElementById('phub-newcv-input')
                  try {
                    const cid = await createFreeCanvas(inp.value)
                    toast('自由画布已创建，正在打开…')
                    setTimeout(() => cvOpen(cid), 300)
                  } catch (e) { toast('创建失败：' + (e?.message || e)) }
                }}>创建并打开</button>
              </div>
            </div>
          </div>
          <div className="phub-card phub-grow-card" style={{ marginBottom: 0 }}>
            <div className="phub-card-t">当前项目关联的画布（{canvases.length}） <button className="phub-btn sm" onClick={() => loadAll(true)}>刷新</button></div>
            {canvases.length ? (
              <div className="phub-list">
                {canvases.map(c => {
                  const isRoot = c.id === `cv_root_${pid}`
                  const isEp = (c.id || '').startsWith('cv_ep_')
                  return (
                    <div key={c.id} className="phub-row">
                      <div>
                        <div style={{ fontWeight: 600 }}>{c.title || '未命名画布'}</div>
                        <div style={{ fontSize: 11.5, color: 'rgba(232,234,242,.5)', marginTop: 3 }}>{c.nodes_count != null ? `${c.nodes_count} 个节点` : ''} · 更新于 {fmtTime(c.updated_at)}</div>
                      </div>
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                        <span className="phub-pill mut">{isRoot ? '项目总画布' : isEp ? '单集画布' : (c.source_type === 'hub_free' ? '自由画布' : '项目画布')}</span>
                        <button className="phub-btn sm" onClick={() => { cvEnsure(c.id, c.title, c.source_type || '', c.source_id || '', pid); cvOpen(c.id) }}>打开画布</button>
                      </div>
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="phub-empty-fill">
                <div style={{ fontSize: 32, marginBottom: 8 }}>❖</div>
                <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 6, color: '#fff' }}>还没有关联画布</div>
                <p className="phub-card-p">点上方「发送并打开」把项目同步到画布，或「创建并打开」一张自由草稿画布；画布页里的已有画布不会被动删除。</p>
                <button className="phub-btn primary sm" disabled={sendingCv} onClick={() => doSendToCanvas('project', '', true)}>一键发送并打开项目画布</button>
              </div>
            )}
          </div>
        </div>
      )}


      {/* 6. 历史与交付 */}
      {tab === 'history' && (
        <div className="phub-grid2 phub-fill-h" style={{ marginBottom: 0 }}>
          <div className="phub-card phub-flex-col">
            <div className="phub-card-t">历史时间轴</div>
            <p className="phub-card-p">包含剧本每次保存的历史版本和创作方案版本。恢复剧本时当前正文也会先自动备份。</p>
            {historyRows.length ? (
              <div className="phub-list" style={{ flex: 1, overflowY: 'auto' }}>
                {historyRows.map(h => (
                  <div key={h.id} className="phub-row">
                    <div>
                      <div style={{ fontWeight: 600 }}>{h.title || '未命名剧集'} <span className="phub-pill mut" style={{ marginLeft: 6 }}>正文 {(h.content || '').length} 字</span></div>
                      <div style={{ fontSize: 11.5, color: 'rgba(232,234,242,.5)', marginTop: 3 }}>{fmtTime(h.created_at)} · {scriptsMap[h.script_id]?.title || '历史剧集'}</div>
                    </div>
                    <button className="phub-btn sm" onClick={() => restoreHistory(h)}>恢复此版</button>
                  </div>
                ))}
              </div>
            ) : <div className="phub-empty-fill"><div style={{ fontSize: 28, marginBottom: 8 }}>↺</div><div style={{ fontWeight: 600, marginBottom: 4 }}>暂无剧本历史记录</div><p className="phub-card-p">在「剧集与剧本」或短剧工作室里保存剧集修改后，历史版本会自动出现在这里。</p><button className="phub-btn sm" onClick={() => switchTab('episodes')}>去剧集页编辑保存</button></div>}
            {!!planVers.length && (
              <div style={{ marginTop: 14 }}>
                <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 8, color: '#fff' }}>方案版本记录</div>
                {planVers.slice().reverse().slice(0, 8).map((v, i) => (
                  <div key={i} className="phub-row" style={{ marginBottom: 6 }}><span>方案 v{v.version} · {v.note || '更新'}</span><span style={{ fontSize: 11.5, color: 'rgba(232,234,242,.5)' }}>{fmtTime(v.at)}</span></div>
                ))}
              </div>
            )}
          </div>
          <div className="phub-card phub-flex-col">
            <div className="phub-card-t">交付中心与导出 <span className="phub-pill ok">真实联动</span></div>
            <p className="phub-card-p">直接读取当前项目数据做交付前体检与剪辑工程导出。</p>
            <div className="phub-dc-stats">
              <div className="phub-dc-stat"><b>{scripts.length}</b><span>剧集数</span></div>
              <div className="phub-dc-stat"><b>{doneShots}/{shots.length}</b><span>已出画面镜头</span></div>
              <div className="phub-dc-stat"><b>{assets.length}</b><span>素材数</span></div>
              <div className="phub-dc-stat"><b>{canvases.length}</b><span>关联画布</span></div>
            </div>
            <div className="phub-dc-feats">
              <div className="phub-dc-feat"><span className="phub-pill">体检</span><div><b>交付体检与开工门禁</b><div className="phub-dc-sub">G1–G7 门禁逐项检查，标出未完成的素材、镜头与配音缺口</div></div></div>
              <div className="phub-dc-feat"><span className="phub-pill">时间线</span><div><b>时间线预览</b><div className="phub-dc-sub">按分段与镜头顺序查看成片时长与画面衔接</div></div></div>
              <div className="phub-dc-feat"><span className="phub-pill">导出</span><div><b>剪辑工程导出</b><div className="phub-dc-sub">支持 EDL / FCPXML / 剪辑草稿，交给专业剪辑软件继续精剪</div></div></div>
            </div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 'auto', paddingTop: 14 }}>
              <button className="phub-btn primary" onClick={() => setDcOpen(true)}>打开交付中心</button>
              <button className="phub-btn" onClick={() => switchTab('shots')}>去分镜镜头批量出图</button>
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
              <div className="phub-ai-title"><span className="phub-ai-ava">✦</span> 项目专属 AGENT</div>
              <div style={{ display: 'flex', gap: 4 }}>
                <button className="phub-ai-x" title="清空当前对话记录（不改已保存的数据）" onClick={() => { if (!aiBusy) { setAiSteps([]); aiHistoryRef.current = []; pendingRef.current = null } }} style={{ fontSize: 13 }}>清屏</button>
                <button className="phub-ai-x" title="收起" onClick={() => setAiOpen(false)}>×</button>
              </div>
            </div>
          </div>

          <div className="phub-ai-body" ref={aiScrollRef}>
            {aiSteps.length <= 1 && (
              <div className="phub-ai-hero">
                <div className="phub-ai-hero-t">掌管当前项目的档案与分镜</div>
                <div className="phub-ai-hero-p">写剧集、拆分镜、润色画面提示词、整理素材、同步画布，一句话交给我。</div>
                <div className="phub-ai-skills">
                  {AI_SKILLS.map((s, i) => (
                    <button key={i} className="phub-ai-skill" disabled={aiBusy} onClick={() => { setAiInput(s.prompt) }}>
                      <div className="phub-ai-skill-t">{s.icon} {s.title}</div>
                      <div className="phub-ai-skill-d">{s.desc}</div>
                    </button>
                  ))}
                </div>
              </div>
            )}
            {aiSteps.map(it => {
              if (it.kind === 'msg') return <div key={it._id} className={'phub-ai-msg ' + (it.role === 'user' ? 'user' : it.role === 'sys' ? 'sys' : 'ai')}>{it.text}</div>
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
            {aiBusy && <div className="phub-ai-msg ai" style={{ fontSize: 12, color: 'rgba(232,234,242,.65)' }}>项目 Agent 正在思考与执行…</div>}
          </div>

          <div className="phub-ai-ft">
            <div className="phub-ai-box">
              <textarea className="phub-ai-ta" placeholder="例如：帮我写一集雨夜重逢的剧本并拆 5 个镜头…" value={aiInput}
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
