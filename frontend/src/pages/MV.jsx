import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { get, post } from '../api.js'
import { toast, uiConfirm, uiPrompt } from '../ui.js'
import '../mvStudio.css'

const fmtTime = (s) => {
  s = Math.max(0, Number(s) || 0)
  const m = Math.floor(s / 60)
  return String(m).padStart(2, '0') + ':' + String(Math.floor(s - m * 60)).padStart(2, '0')
}
const fmtSec = (s) => (Number(s) || 0).toFixed(1) + 's'

const STYLE_PRESETS = [
  { name: '电影胶片叙事', style: '电影感真人写实、35mm 胶片颗粒、自然光影与浅景深、克制的情绪叙事', desc: '质感大片 · 情绪故事', grad: 'linear-gradient(120deg,#2d3a5f,#8f7a6b,#e0b882)' },
  { name: '赛博霓虹未来', style: '赛博都市夜景、青紫霓虹灯管、雨幕反光、未来感冷峻电影光影', desc: '都市夜色 · 潮流张力', grad: 'linear-gradient(120deg,#1b1f4b,#7a2ff7,#00e5ff)' },
  { name: '东方诗意国风', style: '东方山水与古建筑留白意境、汉服古典美学、云雾与花瓣光影流动', desc: '古典美学 · 山水留白', grad: 'linear-gradient(120deg,#26473f,#7aa390,#e8dec5)' },
  { name: '复古港风胶片', style: '90 年代港式怀旧色调、暖黄钨丝灯与红绿对比、老街巷霓虹招牌颗粒感', desc: '怀旧复古 · 浓烈胶片', grad: 'linear-gradient(120deg,#3b1618,#c2452d,#f3b355)' },
  { name: '日系清新空气感', style: '日系清新空气感、海边公路、蓝天微风与逆光发丝、通透浅蓝米白色调', desc: '清透自然 · 青春治愈', grad: 'linear-gradient(120deg,#5fa8d3,#b8e3f4,#fff3d6)' },
  { name: '暗黑史诗氛围', style: '暗黑史诗光影、强烈明暗对比、烟雾体积光与冷冽蓝黑金色调、宏大空间感', desc: '戏剧光影 · 强烈冲击', grad: 'linear-gradient(120deg,#0d0f17,#2c3550,#c89b52)' },
  { name: '梦幻超现实', style: '超现实梦境视觉、漂浮光影粒子、柔和粉紫与极光渐变色、梦幻反射镜面', desc: '意识流 · 唯美空灵', grad: 'linear-gradient(120deg,#5b2c83,#d86ec8,#8be9fd)' },
  { name: '极简高级时装', style: '高级时装广告质感、极简纯色建筑空间、利落几何阴影、克制的高级灰与黑白对比', desc: '极简构图 · 广告大片', grad: 'linear-gradient(120deg,#171717,#5c5c5c,#d8d8d8)' },
]

const COLORS = ['#7c6bff', '#48d7f7', '#a66bff', '#35d79b', '#f5b84b', '#f46fb2']
const ROLE_GUESS = (i, n) => (i === 0 ? '前奏开场' : i === n - 1 ? '尾奏余韵' : '音乐段落')

function authFetch(url, opts = {}) {
  const h = { ...(opts.headers || {}) }
  try {
    const t = localStorage.getItem('miseva_auth_token')
    if (t) h.Authorization = 'Bearer ' + t
  } catch (e) {}
  return fetch(url, { credentials: 'same-origin', ...opts, headers: h })
}

async function uploadFile(file, kind, projectId, name) {
  const fd = new FormData()
  fd.append('file', file)
  fd.append('kind', kind)
  fd.append('project_id', projectId || '')
  fd.append('name', name || file.name)
  const r = await authFetch('/api/assets/upload', { method: 'POST', body: fd })
  const j = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(j.detail || '上传失败')
  return j.asset || j
}

function WaveCanvas({ peaks, duration, segments, selIdx, playhead, onPick, ratio }) {
  const ref = useRef(null)
  const draw = useCallback(() => {
    const cv = ref.current
    if (!cv) return
    const dpr = window.devicePixelRatio || 1
    const W = cv.clientWidth || 900
    const H = cv.clientHeight || 168
    if (cv.width !== W * dpr || cv.height !== H * dpr) {
      cv.width = W * dpr
      cv.height = H * dpr
    }
    const ctx = cv.getContext('2d')
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, W, H)
    const padL = 6, padR = 6, topH = 26, botH = 18
    const innerW = W - padL - padR
    const waveTop = topH + 6, waveH = H - topH - botH - 12
    const mid = waveTop + waveH / 2

    ctx.fillStyle = 'rgba(139,122,255,0.04)'
    ctx.fillRect(padL, waveTop - 6, innerW, waveH + 12)

    // 段落色带与边界
    ;(segments || []).forEach((s, i) => {
      const x1 = padL + (Number(s.start || 0) / Math.max(1, duration)) * innerW
      const x2 = padL + (Number(s.end || 0) / Math.max(1, duration)) * innerW
      const c = COLORS[i % COLORS.length]
      ctx.fillStyle = i === selIdx ? 'rgba(139,122,255,0.20)' : (s.energy > 0.68 ? 'rgba(244,111,178,0.075)' : 'rgba(72,215,247,0.045)')
      ctx.fillRect(x1, waveTop - 6, Math.max(1, x2 - x1), waveH + 12)
      ctx.fillStyle = i === selIdx ? '#d8d2ff' : '#cfd6ff'
      ctx.font = '600 10px sans-serif'
      ctx.fillText(String(i + 1).padStart(2, '0') + (s.role ? ' ' + String(s.role).slice(0, 4) : ''), x1 + 5, 16)
      ctx.fillStyle = i === selIdx ? '#a594ff' : 'rgba(139,122,255,0.35)'
      ctx.fillRect(x1, waveTop - 4, i === selIdx ? 2 : 1, waveH + 10)
    })

    // 波形条
    if (peaks && peaks.length) {
      const cols = Math.max(60, Math.floor(innerW / 3))
      const bw = innerW / cols
      for (let c = 0; c < cols; c++) {
        const pi = Math.min(peaks.length - 1, Math.floor((c / cols) * peaks.length))
        const v = Math.max(0.03, Number(peaks[pi]) || 0)
        const bh = v * waveH
        const g = ctx.createLinearGradient(0, waveTop, 0, waveTop + waveH)
        g.addColorStop(0, '#7c6bff')
        g.addColorStop(0.5, '#48d7f7')
        g.addColorStop(1, '#7c6bff')
        ctx.fillStyle = g
        ctx.globalAlpha = 0.78
        ctx.fillRect(padL + c * bw + 0.5, mid - bh / 2, Math.max(1, bw - 1.2), bh)
      }
      ctx.globalAlpha = 1
    }

    // 时间刻度
    ctx.fillStyle = 'rgba(170,180,215,0.55)'
    ctx.font = '10px sans-serif'
    const ticks = 8
    for (let k = 0; k <= ticks; k++) {
      const t = (duration * k) / ticks
      const x = padL + (innerW * k) / ticks
      ctx.fillText(fmtTime(t), Math.min(W - 42, Math.max(2, x - 14)), H - 3)
    }

    // 播放头
    const px = padL + (Math.min(duration, Math.max(0, playhead || 0)) / Math.max(1, duration)) * innerW
    ctx.fillStyle = '#ffffff'
    ctx.shadowColor = '#48d7f7'
    ctx.shadowBlur = 8
    ctx.fillRect(px - 1, topH - 4, 2, waveH + 12)
    ctx.beginPath()
    ctx.arc(px, topH - 2, 4.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.shadowBlur = 0
  }, [peaks, duration, segments, selIdx, playhead])

  useEffect(() => {
    draw()
    const fn = () => draw()
    window.addEventListener('resize', fn)
    return () => window.removeEventListener('resize', fn)
  }, [draw])

  return (
    <canvas
      ref={ref}
      className="mvs-wave-canvas"
      onClick={e => {
        const rect = e.currentTarget.getBoundingClientRect()
        const x = Math.max(0, Math.min(rect.width - 12, e.clientX - rect.left - 6))
        const t = (x / Math.max(1, rect.width - 12)) * (duration || 0)
        onPick(t)
      }}
    />
  )
}

const MV_STEPS_META = [
  { title: '选曲与卡点分段', sub: '真实波形 · 乐句节奏切点', tip: '小贴士：在第 1 步选曲或上传歌曲后，可直接框选波形只听副歌，也可以手动添加/删除分段切点微调卡点。' },
  { title: '视觉圣经画风', sub: '风格预设 · 锁主角形象 · 引擎', tip: '小贴士：先设定好画风与主角参考图，再点生成视觉圣经与分段构想，能最大程度避免全片角色换脸跳戏。' },
  { title: '分镜画面与出片', sub: '首帧定画面 · 视频生成 · 多版本', tip: '小贴士：建议先批量把各段首帧图出好，挑出满意的画面后再批量图生视频（I2V），出片率最高最省算力。' },
  { title: '混音成片与导出', sub: '原曲精准铺底 · MP4 放映下载', tip: '小贴士：成片会自动按每段原曲时间码精确裁切你的视频并铺回原曲，导出后可直接下载发布到抖音/红果。' },
]

export default function MV({ pid, project, setProject, ensureProject, now }) {
  const [audios, setAudios] = useState([])
  const [assetId, setAssetId] = useState('')
  const [audioUrl, setAudioUrl] = useState('')
  const [peaks, setPeaks] = useState([])
  const [dur, setDur] = useState(0)
  const [targetLen, setTargetLen] = useState(12)
  const [segMode, setSegMode] = useState('smart')
  const [draftSegs, setDraftSegs] = useState([])
  const [selSeg, setSelSeg] = useState(0)
  const [playhead, setPlayhead] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [loopSeg, setLoopSeg] = useState(false)
  const [rate, setRate] = useState(1)
  const audioRef = useRef(null)

  const [mv, setMv] = useState(null)
  const [form, setForm] = useState({
    name: '', concept: '', style: STYLE_PRESETS[0].style, lyrics: '', bible: '',
    ratio: '16:9', endpoint: 'local', workflowId: 'cinecore-v24', gen_seconds: 10,
    out_mode: 'first_frame', ref_asset_id: '', ref_desc: '', denoise: 0.72, use_ref_image: true,
    imgModelKey: 'auto',
  })
  const setF = (k, v) => setForm(f => ({ ...f, [k]: v }))

  const [vWfs, setVWfs] = useState([])
  const [imgModels, setImgModels] = useState({ local: [], api: [], comfy: {} })
  const [busy, setBusy] = useState('')
  const [activeTask, setActiveTask] = useState(null)
  const [checked, setChecked] = useState({})
  const [filter, setFilter] = useState('all')
  const [shotView, setShotView] = useState({}) // shotId -> { mode: 'img'|'video', url, takeId }
  const [openPrompt, setOpenPrompt] = useState({})
  const [lightboxIdx, setLightboxIdx] = useState(null)
  const [pickRef, setPickRef] = useState(false)
  const [imgLib, setImgLib] = useState([])
  const [showLyrics, setShowLyrics] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [quality, setQuality] = useState('720p')
  const [allowPartial, setAllowPartial] = useState(false)
  const [watchUrl, setWatchUrl] = useState('')
  const hydratedPidRef = useRef('')
  const [mvsStep, setMvsStep] = useState(0)
  const mvsRootRef = useRef(null)
  const switchMvStep = (s) => {
    const next = Math.max(0, Math.min(MV_STEPS_META.length - 1, s))
    setMvsStep(next)
    setTimeout(() => {
      try {
        if (mvsRootRef.current) {
          mvsRootRef.current.querySelectorAll('.mvs-step-hidden video').forEach(v => { try { v.pause() } catch (e) {} })
          window.scrollTo({ top: 0, behavior: 'smooth' })
        }
      } catch (e) {}
    }, 50)
  }


  const shots = (mv && (mv.shots || mv.items)) || []
  const scriptId = (mv && mv.script_id) || (mv && mv.mv && mv.mv.script_id) || ''
  const hasMv = !!(mv && mv.exists && shots.length)
  const lastRender = mv && mv.last_render
  const activePlayUrl = watchUrl || (lastRender && lastRender.url) || ''

  const loadAudios = async () => {
    try {
      const r = await get('/api/mv/audios')
      const items = r.items || []
      setAudios(items)
      return items
    } catch (e) { return [] }
  }

  const loadMetaOptions = async () => {
    try { const r = await get('/api/director/models'); setVWfs(r.workflows || []) } catch (e) {}
    try { const r = await get('/api/images/models'); setImgModels(r || { local: [], api: [] }) } catch (e) {}
  }

  const loadMv = useCallback(async () => {
    if (!pid) { setMv(null); hydratedPidRef.current = ''; return }
    try {
      const r = await get('/api/mv/projects/' + pid)
      setMv(r)
      if (r && r.exists && hydratedPidRef.current !== pid + ':' + (r.script_id || '')) {
        hydratedPidRef.current = pid + ':' + (r.script_id || '')
        setAssetId(r.asset_id || '')
        setAudioUrl(r.audio_url || '')
        setDur(r.duration || 0)
        setDraftSegs((r.segments || []).map(s => ({ ...s })))
        setShowLyrics(!!r.lyrics)
        setForm(f => ({
          ...f,
          name: r.title || '',
          concept: r.concept || '',
          style: r.style || f.style,
          lyrics: r.lyrics || '',
          bible: r.bible || '',
          ratio: r.ratio || '16:9',
          endpoint: r.endpoint || 'local',
          workflowId: r.workflowId || 'cinecore-v24',
          gen_seconds: r.gen_seconds || 10,
          ref_asset_id: r.ref_asset_id || '',
          ref_desc: r.ref_desc || '',
          denoise: (r.img_cfg && r.img_cfg.denoise) || 0.72,
          use_ref_image: r.img_cfg && r.img_cfg.use_ref_image !== undefined ? !!r.img_cfg.use_ref_image : true,
          imgModelKey: r.img_cfg ? buildKeyFromImgCfg(r.img_cfg) : f.imgModelKey,
        }))
        // 为已有 MV 补拉真实波形（缓存命中时毫秒级）
        if (r.asset_id) {
          get('/api/mv/waveform?asset_id=' + encodeURIComponent(r.asset_id)).then(w => {
            if (w && w.peaks) { setPeaks(w.peaks); setDur(w.duration || r.duration) }
          }).catch(() => {})
        }
      }
    } catch (e) { setMv(null) }
  }, [pid])

  function buildKeyFromImgCfg(cfg) {
    if (cfg.img_mode === 'local') return 'local:' + (cfg.img_local_model || 'qwen')
    if (cfg.img_mode === 'api' && cfg.img_provider_id) return 'api:' + cfg.img_provider_id + '|' + (cfg.img_model || '')
    return 'auto'
  }

  const decodeImgKey = (key) => {
    if (key && key.startsWith('local:')) return { img_mode: 'local', img_local_model: key.slice(6) }
    if (key && key.startsWith('api:')) {
      const rest = key.slice(4), i = rest.indexOf('|')
      return { img_mode: 'api', img_provider_id: i >= 0 ? rest.slice(0, i) : rest, img_model: i >= 0 ? rest.slice(i + 1) : '' }
    }
    return { img_mode: 'auto' }
  }

  useEffect(() => { loadAudios(); loadMetaOptions() }, [])
  useEffect(() => { hydratedPidRef.current = ''; loadMv() }, [pid, loadMv])

  // 若当前项目有正在跑的 MV 后台任务，自动接管轮询进度
  useEffect(() => {
    if (activeTask && activeTask.id) return
    const jobs = (mv && mv.progress && mv.progress.active_jobs) || []
    if (jobs.length) {
      const j = jobs[0]
      setActiveTask({ id: j.id, label: jobLabel(j.type), status: j.status, progress: j.progress, info: j.info || {} })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mv && mv.progress && mv.progress.active_jobs && mv.progress.active_jobs.length])

  // 任务进度轮询
  useEffect(() => {
    if (!activeTask || !activeTask.id || (activeTask.status !== 'running' && activeTask.status !== 'pending')) return
    let stop = false
    const tick = async () => {
      try {
        const list = await get('/api/tasks' + (pid ? '?project_id=' + encodeURIComponent(pid) : ''))
        if (stop) return
        const t = (list || []).find(x => x.id === activeTask.id)
        if (!t) return
        const info = (t.result && typeof t.result === 'object') ? t.result : {}
        setActiveTask(prev => prev && prev.id === t.id ? { ...prev, status: t.status, progress: t.progress || 0, info } : prev)
        if (t.status === 'done' || t.status === 'failed' || t.status === 'cancelled') {
          loadMv()
          now && now()
          if (t.status === 'done') {
            toast(info.message || (activeTask.label + '完成'))
            if (info.url) setWatchUrl(info.url)
          } else if (t.status === 'failed') {
            toast((info.message || activeTask.label + '失败'))
          }
        } else {
          // 生成中每 8 秒顺便刷新分镜首帧/take 状态
          if (Math.random() < 0.28) loadMv()
        }
      } catch (e) {}
    }
    tick()
    const timer = setInterval(tick, 2500)
    return () => { stop = true; clearInterval(timer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTask && activeTask.id, activeTask && activeTask.status])

  // 音频播放进度与循环段监听
  useEffect(() => {
    const a = audioRef.current
    if (!a) return
    a.playbackRate = rate
  }, [rate, audioUrl])

  useEffect(() => {
    let raf = null
    const loop = () => {
      const a = audioRef.current
      if (a && !a.paused) {
        let ct = a.currentTime || 0
        if (loopSeg && draftSegs[selSeg]) {
          const s = draftSegs[selSeg]
          if (ct >= s.end - 0.04) { a.currentTime = s.start; ct = s.start }
        }
        setPlayhead(ct)
      }
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [loopSeg, selSeg, draftSegs])

  const selectAudio = async (id, autoAnalyze = true) => {
    setAssetId(id)
    const a = audios.find(x => x.id === id)
    setAudioUrl(a ? (a.url || ('/media/' + a.path)) : '')
    setPeaks([])
    if (id && autoAnalyze) analyzeMusic(id, targetLen, segMode)
    else if (id) {
      try { const w = await get('/api/mv/waveform?asset_id=' + encodeURIComponent(id)); setPeaks(w.peaks || []); setDur(w.duration || 0) } catch (e) {}
    }
  }

  const mvFromMusicDoneRef = useRef(false)
  useEffect(() => {
    if (mvFromMusicDoneRef.current) return
    let target = ''
    try { target = localStorage.getItem('music_to_mv_asset_id') || '' } catch (e) {}
    if (!target || !audios.length) return
    if (!audios.some(a => a.id === target)) return
    mvFromMusicDoneRef.current = true
    try { localStorage.removeItem('music_to_mv_asset_id') } catch (e) {}
    selectAudio(target, false)
    toast('已从音乐工作室载入歌曲，可点击分析歌曲与节奏开始分镜')
    setTimeout(() => { try { window.scrollTo({ top: 0, behavior: 'smooth' }) } catch (e) {} }, 120)
  }, [audios])

  const analyzeMusic = async (id = assetId, tlen = targetLen, m = segMode) => {
    if (!id) { toast('请先选择或上传一首歌曲'); return }
    setBusy('analyze')
    try {
      const r = await post('/api/mv/analyze', { asset_id: id, target_len: tlen, mode: m })
      setPeaks(r.peaks || [])
      setDur(r.duration || 0)
      const segs = (r.segments || []).map(s => ({ ...s }))
      setDraftSegs(segs)
      setSelSeg(0)
      toast(`音乐分析完成：${fmtTime(r.duration)} · ${segs.length} 个卡点段落`)
    } catch (e) { toast('分析失败：' + (e.message || e)) }
    setBusy('')
  }

  const onUploadSong = async (file) => {
    if (!file) return
    setBusy('uploadAudio')
    try {
      toast('正在上传歌曲…')
      const asset = await uploadFile(file, 'AUD', pid || '', file.name.replace(/\.[^.]+$/, ''))
      const items = await loadAudios()
      const aid = asset.id || (asset.asset && asset.asset.id)
      const found = (items || []).find(x => x.id === aid)
      if (found) setAssetId(aid)
      else setAssetId(aid)
      await selectAudio(aid, false)
      await analyzeMusic(aid, targetLen, segMode)
      toast('歌曲上传成功，已自动完成卡点分析')
    } catch (e) { toast('上传失败：' + (e.message || e)) }
    setBusy('')
  }

  const buildMetaPayload = (targetPid) => ({
    project_id: targetPid,
    bible: form.bible, lyrics: form.lyrics, concept: form.concept, style: form.style,
    ratio: form.ratio, endpoint: form.endpoint, workflowId: form.workflowId, gen_seconds: form.gen_seconds,
    ref_asset_id: form.ref_asset_id, ref_desc: form.ref_desc, denoise: form.denoise, use_ref_image: form.use_ref_image,
    ...decodeImgKey(form.imgModelKey),
  })

  const saveMetaQuiet = async () => {
    if (!pid || !hasMv) return
    try { await post('/api/mv/meta', buildMetaPayload(pid)) } catch (e) {}
  }

  const createSegments = async () => {
    if (!assetId) { toast('请先选择或上传歌曲'); return }
    if (!draftSegs.length) { toast('请先分析音频或添加段落'); return }
    if (hasMv) {
      const ok = await uiConfirm('将按当前波形分段新建一版 MV 分镜。原有的分镜、首帧图和已生成视频都会完整保留，不会被删除。', '新建分镜', '取消')
      if (!ok) return
    }
    setBusy('create')
    try {
      const usePid = (pid || (ensureProject && (await ensureProject()))) || ''
      const r = await post('/api/mv/projects', {
        project_id: usePid, asset_id: assetId, name: form.name || undefined, concept: form.concept, style: form.style,
        segments: draftSegs, target_len: targetLen, mode: segMode, ratio: form.ratio, endpoint: form.endpoint,
        workflowId: form.workflowId, out_mode: form.out_mode, gen_seconds: form.gen_seconds,
        bible: form.bible, lyrics: form.lyrics, ref_asset_id: form.ref_asset_id, ref_desc: form.ref_desc,
        denoise: form.denoise, use_ref_image: form.use_ref_image, ...decodeImgKey(form.imgModelKey),
      })
      if (r.project_id && r.project_id !== pid && setProject) setProject(r.project_id)
      hydratedPidRef.current = ''
      if (r.project_id === pid) {
        setMv(null)
        await new Promise(res => setTimeout(res, 80))
        await loadMv()
      }
      now && now()
      toast(`已创建 ${r.count} 段 MV 分镜！下一步：生成视觉分镜文案或直接一键出片`)
    } catch (e) { toast('创建失败：' + (e.message || e)) }
    setBusy('')
  }

  const ensureProjectId = async () => {
    let usePid = pid
    if (!usePid && ensureProject) usePid = await ensureProject()
    return usePid || ''
  }

  // 波形手动编辑：切一刀 / 合并下段 / 删除段
  const cutAt = (t) => {
    const list = draftSegs.map(s => ({ ...s }))
    const idx = list.findIndex(s => t > s.start + 1.2 && t < s.end - 1.2)
    if (idx < 0) { toast('请在当前段的内部位置（距两端至少 1.2 秒）下刀'); return }
    const left = { ...list[idx], end: Number(t.toFixed(2)), duration: Number((t - list[idx].start).toFixed(2)) }
    const right = { ...list[idx], start: Number(t.toFixed(2)), duration: Number((list[idx].end - t).toFixed(2)), role: '副段' }
    list.splice(idx, 1, left, right)
    renumber(list)
    setSelSeg(idx + 1)
    toast('已在 ' + fmtTime(t) + ' 处切开')
  }
  const mergeWithNext = (idx = selSeg) => {
    if (draftSegs.length < 2 || idx >= draftSegs.length - 1) { toast('请选择后面还有相邻段落的段落进行合并'); return }
    const list = draftSegs.map(s => ({ ...s }))
    list[idx] = { ...list[idx], end: list[idx + 1].end, duration: Number((list[idx + 1].end - list[idx].start).toFixed(2)) }
    list.splice(idx + 1, 1)
    renumber(list)
    toast('已合并相邻段落')
  }
  const renumber = (list) => {
    list.forEach((s, i) => { s.idx = i + 1; s.duration = Number((s.end - s.start).toFixed(2)) })
    setDraftSegs(list)
  }
  const updateDraftBound = (idx, key, val) => {
    const v = Number(val) || 0
    setDraftSegs(list => {
      const next = list.map(s => ({ ...s }))
      if (key === 'start' && idx > 0) {
        next[idx].start = Math.max(next[idx - 1].start + 1, Math.min(next[idx].end - 1, v))
        next[idx - 1].end = next[idx].start
      } else if (key === 'end' && idx < next.length - 1) {
        next[idx].end = Math.min(next[idx + 1].end - 1, Math.max(next[idx].start + 1, v))
        next[idx + 1].start = next[idx].end
      }
      next[idx].duration = Number((next[idx].end - next[idx].start).toFixed(2))
      if (idx < next.length - 1) next[idx].duration = Number((next[idx].end - next[idx].start).toFixed(2))
      if (idx > 0) next[idx - 1].duration = Number((next[idx - 1].end - next[idx - 1].start).toFixed(2))
      return next
    })
  }

  // 播放控制
  const togglePlay = () => {
    const a = audioRef.current
    if (!a || !audioUrl) { toast('请先选择或上传歌曲'); return }
    if (a.paused) a.play().catch(() => {})
    else a.pause()
  }
  const jumpTo = (t) => {
    const a = audioRef.current
    if (a) { a.currentTime = t; if (a.paused) a.play().catch(() => {}) }
    setPlayhead(t)
    if (draftSegs.length) {
      const idx = draftSegs.findIndex(s => t >= s.start && t < s.end)
      if (idx >= 0) setSelSeg(idx)
    }
  }

  // 后台任务启动封装
  const startJob = async (url, body, label) => {
    try {
      await saveMetaQuiet()
      const r = await post(url, body)
      if (r.task_id) {
        setActiveTask({ id: r.task_id, label, status: 'pending', progress: 0, info: { message: '任务已提交，正在排队…' } })
        toast(label + '已启动，进度见顶部横幅（可边做别的事边等待）')
      }
      return r
    } catch (e) { toast(label + '启动失败：' + (e.message || e)); return null }
  }

  const cancelJob = async () => {
    if (!activeTask) return
    try {
      await post('/api/mv/cancel', { task_id: activeTask.id })
      setActiveTask(prev => prev ? { ...prev, status: 'cancelled' } : null)
      toast('已发送取消指令（当前正在执行的单个子任务完成后停止后续步骤）')
    } catch (e) { toast('取消失败：' + (e.message || e)) }
  }

  // AI 文案分镜
  const genPrompts = async (shotIds = null) => {
    if (!hasMv) { toast('请先创建 MV 分镜段落'); return }
    setBusy('prompt')
    try {
      await saveMetaQuiet()
      const r = await post('/api/mv/prompt', {
        project_id: pid, shot_ids: shotIds || undefined,
        direction: form.direction || '',
      })
      if (r.bible) setF('bible', r.bible)
      toast(`AI 分镜文案完成：更新 ${r.updated} 段（含中文构想、段落定位与统一英文提示词）`)
      await loadMv()
    } catch (e) { toast('AI 分镜失败：' + (e.message || e)) }
    setBusy('')
  }

  // 一键全流程
  const startPipeline = async () => {
    if (!hasMv) { toast('请先创建 MV 分镜'); return }
    const missPrompt = shots.filter(s => !String(s.prompt || '').trim()).length
    const ok = await uiConfirm(
      `一键全流程将自动执行：${missPrompt ? 'AI 补齐缺失分镜文案 → ' : ''}首帧定画面 → 图生视频 → 按原曲时间点精准混音合成完整 MV。\n\n当前共 ${shots.length} 段（待补文案 ${missPrompt} 段，将只补缺失的首帧和视频避免重复消耗）。任务在后台运行，可切换页面。`,
      '开始一键生成', '取消',
    )
    if (!ok) return
    const onlyMissingForV = !(shots.every(s => !s.has_done_video))
    startJob('/api/mv/pipeline', {
      project_id: pid, out_mode: form.out_mode, endpoint: form.endpoint, workflowId: form.workflowId,
      ratio: form.ratio, gen_seconds: form.gen_seconds, direction: form.direction || '',
      ...decodeImgKey(form.imgModelKey), denoise: form.denoise, use_ref_image: form.use_ref_image,
      auto_prompt: true, auto_render: true,
    }, '一键全流程')
  }

  // 精确混音渲染
  const renderMv = async (partialOverride = null) => {
    if (!hasMv) return
    const partial = partialOverride !== null ? partialOverride : allowPartial
    const r = await startJob('/api/mv/render', {
      project_id: pid, script_id: scriptId, ratio: form.ratio || mv.ratio || '16:9', quality,
      allow_partial: partial,
    }, partial ? 'MV 小样混音' : 'MV 成片合成')
    if (r && r.task_id) setWatchUrl('')
  }

  // 单段编辑保存
  const saveShot = async (s, patch, quiet = true) => {
    try {
      await post('/api/mv/shot/update', { shot_id: s.id, ...patch })
      setMv(prev => {
        if (!prev) return prev
        const arr = (prev.shots || prev.items || []).map(x => {
          if (x.id !== s.id) return x
          const nx = { ...x, ...patch }
          if (patch.prompt !== undefined) nx.prompt = patch.prompt
          if (patch.zh !== undefined) nx.zh = patch.zh
          if (patch.role !== undefined) nx.role = patch.role
          if (patch.start !== undefined) nx.start = Number(patch.start)
          if (patch.end !== undefined) nx.end = Number(patch.end)
          return nx
        })
        return { ...prev, shots: arr, items: arr }
      })
      if (!quiet) toast('段落已保存')
    } catch (e) { toast('保存失败：' + (e.message || e)) }
  }

  const refineOne = async (s) => {
    const ins = await uiPrompt('这段画面想怎么调整？（留空则由 AI 自由提升电影感）', '')
    if (ins === null || ins === false) return
    setBusy('refine_' + s.id)
    try {
      await post('/api/mv/shot/refine', { shot_id: s.id, instruction: ins || '' })
      toast('第 ' + s.idx + ' 段画面文案已优化')
      await loadMv()
    } catch (e) { toast('润色失败：' + (e.message || e)) }
    setBusy('')
  }

  const adoptTake = async (s, takeId) => {
    try {
      await post(`/api/shots/${s.id}/takes/${takeId}/adopt`, {})
      toast('已采用版本 ' + takeId.slice(0, 6) + '（合成 MV 将使用该版本）')
      await loadMv()
    } catch (e) { toast('采用失败：' + (e.message || e)) }
  }

  const uploadShotImage = async (s, file) => {
    if (!file) return
    setBusy('upimg_' + s.id)
    try {
      const asset = await uploadFile(file, 'IMG', pid || '', '首帧_' + s.idx)
      const aid = asset.id || (asset.asset && asset.asset.id)
      await saveShot(s, { img_asset_id: aid }, true)
      setShotView(v => ({ ...v, [s.id]: { mode: 'img' } }))
      toast('已上传并设为本段首帧图')
      await loadMv()
    } catch (e) { toast('上传首帧失败：' + (e.message || e)) }
    setBusy('')
  }

  const openRefPicker = async () => {
    setPickRef(true)
    try {
      const r = await get('/api/assets')
      setImgLib((r || []).filter(a => a.kind === 'IMG' && a.path).slice(0, 120))
    } catch (e) { setImgLib([]) }
  }

  const downloadEngineering = async (fmt) => {
    if (!pid || !scriptId) return
    try {
      toast('正在生成剪辑工程文件…')
      const r = await authFetch(`/api/projects/${encodeURIComponent(pid)}/delivery/export?format=${fmt}&script_id=${encodeURIComponent(scriptId)}&accepted_only=0`)
      if (!r.ok) {
        const j = await r.json().catch(() => ({}))
        throw new Error(j.detail || '导出失败')
      }
      const blob = await r.blob()
      const ext = fmt === 'edl' ? 'edl' : 'xml'
      const u = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = u
      a.download = `MV_剪辑时间线_${scriptId.slice(0, 6)}.${ext}`
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(u), 2000)
    } catch (e) { toast('导出工程失败：' + (e.message || e) + '（请先到「采用」按钮把要用的视频设为采用版本）') }
  }

  // 视频工作流候选列表
  const filteredWfs = useMemo(() => {
    const list = (vWfs || []).filter(w => {
      const reqImgs = Number((w.required && w.required.images) || 0)
      const reqAud = Number((w.required && w.required.audios) || 0)
      const reqVid = Number((w.required && w.required.videos) || 0)
      if (reqVid > 0 || reqAud > 0) return false
      if (form.out_mode === 't2v') return reqImgs === 0
      return reqImgs >= 1 || reqImgs === 0 // I2V 工作流优先，但保留部分兼容文生工作流供自选
    })
    // I2V 模式下把需要参考图的工作流排在前面
    return list.sort((a, b) => {
      const ra = Number((a.required && a.required.images) || 0)
      const rb = Number((b.required && b.required.images) || 0)
      return form.out_mode === 't2v' ? 0 : rb - ra
    })
  }, [vWfs, form.out_mode])

  useEffect(() => {
    if (!filteredWfs.length) return
    if (!filteredWfs.some(w => w.id === form.workflowId)) {
      setF('workflowId', filteredWfs[0].id)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filteredWfs])

  // 过滤分镜
  const filteredShots = shots.filter(s => {
    if (filter === 'noframe') return !s.image_url
    if (filter === 'novideo') return !s.has_done_video
    if (filter === 'done') return !!s.has_done_video
    return true
  })
  const checkedIds = Object.keys(checked).filter(k => checked[k] && shots.some(s => s.id === k))
  const targetIds = checkedIds.length ? checkedIds : null

  const progress = (mv && mv.progress) || { total: shots.length, frames: 0, videos: 0 }
  const pct = progress.total ? Math.round((progress.videos / progress.total) * 100) : 0

  return (
    <div ref={mvsRootRef} className={'mvs-root' + (document.body.classList.contains('light') ? ' mvs-light' : '')}>
      {/* 顶部 Hero */}
      <section className="mvs-hero">
        <div className="mvs-hero-row">
          <div style={{ flex: 1, minWidth: 280 }}>
            <div className="mvs-eyebrow">♪ MISEVA MUSIC VIDEO STUDIO · 专业音乐视觉导演台</div>
            <h1>MV 工作室</h1>
            <p className="mvs-hero-sub">上传一首歌曲，从真实波形卡点、统一主角视觉圣经，到首帧定画面、图生视频与原曲毫秒级混音成片，一站完成。</p>
            <div className="mvs-feature-pills">
              <span>真实音频波形与乐句卡点</span>
              <span>全片视觉圣经防跳戏</span>
              <span>主角参考图锁形象</span>
              <span>首帧 / 尾帧 / 文生三模式</span>
              <span>原曲时间码精准混音</span>
            </div>
          </div>
          <div className="mvs-hero-right">
            <div className="mvs-ring-wrap">
              <div className="mvs-ring">
                <svg width="68" height="68" viewBox="0 0 68 68">
                  <circle cx="34" cy="34" r="28" fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="6" />
                  <circle cx="34" cy="34" r="28" fill="none" stroke="url(#mvsgrad)" strokeWidth="6" strokeLinecap="round"
                    strokeDasharray={175.9} strokeDashoffset={175.9 - (175.9 * pct) / 100} transform="rotate(-90 34 34)" />
                  <defs><linearGradient id="mvsgrad" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stopColor="#7c6bff" /><stop offset="100%" stopColor="#48d7f7" /></linearGradient></defs>
                </svg>
                <div className="mvs-ring-center">{pct}%</div>
              </div>
              <div className="mvs-hero-stats">
                <span>总段落 <b>{progress.total || 0}</b></span>
                <span>首帧完成 <b>{progress.frames || 0}</b></span>
                <span>视频完成 <b>{progress.videos || 0}</b></span>
              </div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <button className="mvs-btn mvs-btn-primary mvs-btn-lg" disabled={!hasMv || !!(activeTask && (activeTask.status === 'running' || activeTask.status === 'pending'))} onClick={startPipeline}>
                ✨ 一键生成完整 MV
              </button>
              <div className="mvs-row" style={{ justifyContent: 'flex-end' }}>
                <button className="mvs-btn mvs-btn-sm" onClick={() => { loadAudios(); loadMv() }}>刷新</button>
                {pid && <span className="mvs-hint">项目：{project?.name || '暂无项目'}</span>}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 任务运行横幅 */}
      {activeTask && (
        <div className="mvs-job-banner">
          <div style={{ flex: 1, minWidth: 220 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13.5, fontWeight: 700 }}>
              {(activeTask.status === 'running' || activeTask.status === 'pending') && <span className="mvs-spinner" />}
              <span>{activeTask.label}</span>
              <span style={{ opacity: 0.7, fontSize: 12 }}>{activeTask.status === 'done' ? '已完成' : activeTask.status === 'failed' ? '失败' : activeTask.status === 'cancelled' ? '已取消' : '进行中'}</span>
            </div>
            <div style={{ fontSize: 12, color: '#a9b8d8', marginTop: 4 }}>{activeTask.info?.message || '任务执行中…'}</div>
          </div>
          <div className="mvs-row">
            <div className="mvs-bar"><i style={{ width: (activeTask.progress || 0) + '%' }} /></div>
            <b style={{ fontSize: 13, minWidth: 38 }}>{activeTask.progress || 0}%</b>
            {(activeTask.status === 'running' || activeTask.status === 'pending') ? (
              <button className="mvs-btn mvs-btn-sm mvs-btn-danger" onClick={cancelJob}>取消任务</button>
            ) : (
              <button className="mvs-btn mvs-btn-sm mvs-btn-ghost" onClick={() => setActiveTask(null)}>收起</button>
            )}
          </div>
        </div>
      )}

      {/* 多页面步骤导航（一次只看当前一步） */}
      <div className="mvs-stepper">
        {MV_STEPS_META.map((st, i) => {
          const done = i === 0 ? !!assetId : i === 1 ? !!(form.bible && form.bible.trim()) : i === 2 ? (shots.length > 0 && (progress.videos || 0) > 0) : !!activePlayUrl
          return (
            <button key={st.title} type="button" className={'mvs-step-btn' + (mvsStep === i ? ' mvs-on' : '')} onClick={() => switchMvStep(i)}>
              <div className="mvs-stp-num">{mvsStep === i ? '▶' : i + 1}</div>
              <div style={{ minWidth: 0 }}>
                <div className="mvs-stp-tt">{st.title}{done && <span className="mvs-dot-ok" title="本步已有成果" />}</div>
                <div className="mvs-stp-sub">{st.sub}</div>
              </div>
            </button>
          )
        })}
      </div>

      {/* 第 1 步：歌曲与波形分镜台 */}
      <section className={'mvs-card mvs-step-panel' + (mvsStep !== 0 ? ' mvs-step-hidden' : '')}>
        <div className="mvs-card-head">
          <div className="mvs-step-title">
            <div className="mvs-step-num">1</div>
            <div>
              <h2>选曲与波形卡点分镜台</h2>
              <div className="mvs-step-sub">直接上传歌曲或选素材库音乐，按音乐能量乐句呼吸点智能分段；点击波形跳转播放，支持循环试听与手动切点微调</div>
            </div>
          </div>
          <div className="mvs-row">
            <button className="mvs-btn mvs-btn-sm" disabled={busy === 'analyze' || !assetId} onClick={() => analyzeMusic()}>
              {busy === 'analyze' ? <><span className="mvs-spinner" /> 分析中</> : '↻ 重新分析卡点'}
            </button>
            <button className="mvs-btn mvs-btn-primary" disabled={busy === 'create' || !assetId || !draftSegs.length} onClick={createSegments}>
              {busy === 'create' ? '创建中…' : (hasMv ? `应用为新分镜版本（${draftSegs.length} 段）` : `应用到分镜（${draftSegs.length} 段）`)}
            </button>
          </div>
        </div>
        <div className="mvs-card-body">
          <audio ref={audioRef} src={audioUrl || undefined} preload="metadata" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} style={{ display: 'none' }} />

          <div className="mvs-grid-2" style={{ alignItems: 'start' }}>
            <div>
              <div className="mvs-audio-bar">
                <span style={{ fontSize: 20 }}>🎵</span>
                <div style={{ flex: 1, minWidth: 180 }}>
                  <div className="mvs-audio-name">{audios.find(a => a.id === assetId)?.name || (mv && mv.audio_name) || '尚未选择歌曲'}</div>
                  <div className="mvs-hint">{dur ? `歌曲全长 ${fmtTime(dur)}（${dur.toFixed(1)}s）` : '支持 MP3 / WAV / M4A / FLAC / OGG'}</div>
                </div>
                <select style={{ width: 250 }} value={assetId} onChange={e => selectAudio(e.target.value, true)}>
                  <option value="">从素材库选择歌曲…</option>
                  {audios.map(a => <option key={a.id} value={a.id}>{a.name}（{Math.round(a.duration || 0)}s）</option>)}
                </select>
                <label className="mvs-btn mvs-btn-cyan" style={{ margin: 0 }}>
                  {busy === 'uploadAudio' ? '上传中…' : '⬆ 上传歌曲'}
                  <input type="file" accept="audio/*,.mp3,.wav,.m4a,.flac,.ogg" hidden onChange={e => onUploadSong(e.target.files?.[0])} />
                </label>
              </div>

              <div
                className={'mvs-wave-box' + (dragOver ? ' mvs-drag' : '')}
                onDragOver={e => { e.preventDefault(); setDragOver(true) }}
                onDragLeave={() => setDragOver(false)}
                onDrop={e => { e.preventDefault(); setDragOver(false); const f = e.dataTransfer.files?.[0]; if (f) onUploadSong(f) }}
              >
                {peaks.length ? (
                  <WaveCanvas peaks={peaks} duration={dur} segments={draftSegs} selIdx={selSeg} playhead={playhead} onPick={jumpTo} />
                ) : (
                  <div style={{ height: 168, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: '#8d95b8', gap: 10 }}>
                    <div style={{ fontSize: 32 }}>🎧</div>
                    <div>{busy === 'analyze' ? '正在解码音轨与绘制波形…' : '拖拽歌曲文件到此处，或点击右上角「上传歌曲」立即开始'}</div>
                  </div>
                )}
              </div>

              <div className="mvs-wave-ctrl">
                <div className="mvs-row">
                  <button className="mvs-btn mvs-btn-sm" onClick={togglePlay} disabled={!audioUrl}>{playing ? '⏸ 暂停' : '▶ 播放'}</button>
                  <span className="mvs-time-mono">{fmtTime(playhead)} / {fmtTime(dur)}</span>
                  <button className="mvs-btn mvs-btn-sm" onClick={() => setRate(r => (r === 1 ? 1.25 : r === 1.25 ? 1.5 : r === 1.5 ? 0.8 : 1))}>倍速 {rate}x</button>
                  <label style={{ fontSize: 12, color: 'var(--mvs-sub)', display: 'flex', alignItems: 'center', gap: 5 }}>
                    <input type="checkbox" checked={loopSeg} onChange={e => setLoopSeg(e.target.checked)} />循环试听本段
                  </label>
                </div>
                <div className="mvs-row">
                  <button className="mvs-btn mvs-btn-sm" disabled={!draftSegs.length} onClick={() => cutAt(playhead)}>✂ 在播放位置切一刀</button>
                  <button className="mvs-btn mvs-btn-sm" disabled={draftSegs.length < 2} onClick={() => mergeWithNext(selSeg)}>⊕ 合并选中与下段</button>
                </div>
              </div>

              {draftSegs.length > 0 && (
                <div className="mvs-seg-chips">
                  {draftSegs.map((s, i) => (
                    <button key={i} className={'mvs-seg-chip' + (selSeg === i ? ' mvs-on' : '')} onClick={() => { setSelSeg(i); jumpTo(s.start + 0.05) }}>
                      <span className="mvs-dot" style={{ background: COLORS[i % COLORS.length] }} />
                      <span>{String(i + 1).padStart(2, '0')} {s.role || '段落'}</span>
                      <span style={{ opacity: 0.7 }}>{s.duration.toFixed(1)}s</span>
                    </button>
                  ))}
                </div>
              )}

              {draftSegs[selSeg] && (
                <div className="mvs-row" style={{ marginTop: 10, padding: 10, background: 'var(--mvs-soft)', borderRadius: 11 }}>
                  <span className="mvs-hint">选中第 {selSeg + 1} 段</span>
                  <input style={{ width: 130 }} value={draftSegs[selSeg].role || ''} placeholder="段落角色如 副歌" onChange={e => setDraftSegs(list => list.map((s, i) => i === selSeg ? { ...s, role: e.target.value } : s))} />
                  <span className="mvs-hint">起点(s)</span>
                  <input style={{ width: 80 }} type="number" step="0.1" value={Number(draftSegs[selSeg].start.toFixed(2))} onChange={e => updateDraftBound(selSeg, 'start', e.target.value)} />
                  <span className="mvs-hint">终点(s)</span>
                  <input style={{ width: 80 }} type="number" step="0.1" value={Number(draftSegs[selSeg].end.toFixed(2))} onChange={e => updateDraftBound(selSeg, 'end', e.target.value)} />
                </div>
              )}
            </div>

            <div>
              <div className="mvs-field">
                <div className="mvs-field-label">分段节奏方式</div>
                <div className="mvs-pills">
                  {[['smart', '智能乐句能量卡点'], ['silence', '静音停顿切分'], ['even', '按时长均分']].map(([k, label]) => (
                    <button key={k} className={'mvs-pill' + (segMode === k ? ' mvs-on' : '')} onClick={() => { setSegMode(k); if (assetId) analyzeMusic(assetId, targetLen, k) }}>{label}</button>
                  ))}
                </div>
              </div>
              <div className="mvs-field" style={{ marginTop: 14 }}>
                <div className="mvs-field-label"><span>目标单段时长（智能卡点会自动贴合附近乐句间隙）</span><b>{targetLen}s · 预计约 {Math.max(1, Math.round((dur || 180) / targetLen))} 段</b></div>
                <input type="range" min="5" max="25" step="1" value={targetLen} onChange={e => setTargetLen(Number(e.target.value))} onMouseUp={() => assetId && segMode !== 'silence' && analyzeMusic(assetId, targetLen, segMode)} onTouchEnd={() => assetId && segMode !== 'silence' && analyzeMusic(assetId, targetLen, segMode)} />
                <div className="mvs-hint">MV 单镜头建议 8~15 秒（节奏快、说唱或电音建议 6~10s；抒情慢歌建议 12~18s），生成视频后会按段落原曲时长精确裁切对齐。</div>
              </div>

              <div className="mvs-divider" />

              <div className="mvs-grid-2" style={{ gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <label className="mvs-field"><span className="mvs-field-label">MV 名称</span><input value={form.name} onChange={e => setF('name', e.target.value)} placeholder="如：雨夜独白 MV" /></label>
                <label className="mvs-field"><span className="mvs-field-label">画幅比例</span>
                  <select value={form.ratio} onChange={e => setF('ratio', e.target.value)}>
                    <option value="16:9">16:9 横屏（宽银幕）</option>
                    <option value="9:16">9:16 竖屏（短视频平台）</option>
                  </select>
                </label>
              </div>
              <label className="mvs-field" style={{ marginTop: 12 }}><span className="mvs-field-label">整曲主题与故事概念</span>
                <textarea rows={3} value={form.concept} onChange={e => setF('concept', e.target.value)} placeholder="例如：失恋后的雨夜城市漫步，从孤独压抑到迎着晨光释怀；主角始终为同一人" />
              </label>
            </div>
          </div>
        </div>
      </section>

      {/* 第 2 步：视觉圣经与出片引擎 */}
      <section className={'mvs-card mvs-step-panel' + (mvsStep !== 1 ? ' mvs-step-hidden' : '')}>
        <div className="mvs-card-head">
          <div className="mvs-step-title">
            <div className="mvs-step-num">2</div>
            <div>
              <h2>视觉圣经 · 主角形象与出片引擎</h2>
              <div className="mvs-step-sub">统一全片主角造型、色调与视觉母题；支持主角参考图垫图锁形象，三种出片链路自由切换</div>
            </div>
          </div>
          {hasMv && (
            <button className="mvs-btn mvs-btn-sm" onClick={async () => { await saveMetaQuiet(); toast('视觉设定已保存到当前 MV') }}>保存视觉设定</button>
          )}
        </div>
        <div className="mvs-card-body">
          <div className="mvs-field-label" style={{ marginBottom: 8 }}>画面风格预设（点击一键应用，也可自定义）</div>
          <div className="mvs-styles">
            {STYLE_PRESETS.map(sp => (
              <div key={sp.name} className={'mvs-style-card' + (form.style === sp.style ? ' mvs-on' : '')} onClick={() => setF('style', sp.style)}>
                <div className="mvs-style-art" style={{ background: sp.grad }} />
                <div>
                  <div className="mvs-style-name">{sp.name}</div>
                  <div className="mvs-style-desc">{sp.desc}</div>
                </div>
              </div>
            ))}
          </div>
          <label className="mvs-field"><span className="mvs-field-label">自定义画面风格提示词</span><input value={form.style} onChange={e => setF('style', e.target.value)} placeholder="电影感真人写实 / 胶片质感 / 光影色调…" /></label>

          <div className="mvs-divider" />
          <div className="mvs-grid-2">
            <div>
              <div className="mvs-field">
                <div className="mvs-field-label">
                  <span>视觉圣经（全片统一的灵魂锚点：主角长相/发型/服装 + 世界观场景 + 主色调与视觉意象）</span>
                  {hasMv && <button className="mvs-btn mvs-btn-sm mvs-btn-cyan" disabled={busy === 'prompt'} onClick={() => genPrompts(null)}>{busy === 'prompt' ? <><span className="mvs-spinner" /> AI 构思中…</> : '✨ AI 生成全曲分镜+圣经'}</button>}
                </div>
                <textarea rows={4} value={form.bible} onChange={e => setF('bible', e.target.value)} placeholder="可手填，也可点击右上角「AI 生成全曲分镜+圣经」根据歌曲主题与歌词自动创作。AI 生成分镜时会把这段圣经逐字融入每一段提示词，防止人物换脸换装。" />
                <div className="mvs-hint">{hasMv ? '提示：上方按钮会一次性生成视觉圣经与全部分段的中英文构想；改完圣经后建议再点一次让提示词同步，或单独润色某几段。' : '提示：先点「应用到分镜」创建段落后，即可点击 AI 生成全曲视觉圣经与分镜。'}</div>
              </div>
              <div className="mvs-row" style={{ marginTop: 10, justifyContent: 'space-between' }}>
                <button className="mvs-btn mvs-btn-sm mvs-btn-ghost" onClick={() => setShowLyrics(v => !v)}>{showLyrics ? '▾ 收起歌词对齐（可选）' : '▸ 粘贴歌词让画面贴合意境（可选）'}</button>
                {hasMv && <span className="mvs-hint">附加导演要求：<input style={{ width: 210, padding: '5px 9px', marginLeft: 6 }} placeholder="如：多手持跟拍、雨景冷调" value={form.direction || ''} onChange={e => setF('direction', e.target.value)} /></span>}
              </div>
              {showLyrics && (
                <textarea style={{ marginTop: 8 }} rows={5} value={form.lyrics} onChange={e => setF('lyrics', e.target.value)} placeholder="粘贴完整歌词文本（可按行或分段），AI 会理解歌词情绪弧线并匹配各时间段的画面意境。" />
              )}
            </div>

            <div>
              <div className="mvs-field-label" style={{ marginBottom: 8 }}>主角参考图（可选 · 首帧垫图锁脸锁造型）</div>
              <div className="mvs-ref-box">
                {form.ref_asset_id && mv?.ref_image_url ? (
                  <img className="mvs-ref-thumb" src={mv.ref_image_url} alt="主角参考" />
                ) : (
                  <div className="mvs-ref-empty" onClick={openRefPicker}><span style={{ fontSize: 22 }}>＋</span><span>选主角图</span></div>
                )}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div className="mvs-row" style={{ marginBottom: 8 }}>
                    <button className="mvs-btn mvs-btn-sm" onClick={openRefPicker}>{form.ref_asset_id ? '更换参考图' : '从素材库选图 / 上传'}</button>
                    {form.ref_asset_id && <button className="mvs-btn mvs-btn-sm mvs-btn-ghost" onClick={() => setF('ref_asset_id', '')}>清除</button>}
                  </div>
                  <label style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 6, color: 'var(--mvs-sub)' }}>
                    <input type="checkbox" checked={form.use_ref_image} onChange={e => setF('use_ref_image', e.target.checked)} />生成首帧时垫入此参考图保持角色形象
                  </label>
                </div>
              </div>
              {form.ref_asset_id && (
                <div style={{ marginTop: 10 }}>
                  <input value={form.ref_desc} onChange={e => setF('ref_desc', e.target.value)} placeholder="补充主角外貌特征（如：银白长发少年，黑金劲装，冷峻眼神）" />
                  <div className="mvs-row" style={{ marginTop: 8, fontSize: 12, color: 'var(--mvs-sub)' }}>
                    <span>参考图自由度</span>
                    <input style={{ flex: 1 }} type="range" min="0.45" max="0.9" step="0.05" value={form.denoise} onChange={e => setF('denoise', Number(e.target.value))} />
                    <b>{Math.round((1 - form.denoise) * 100)}% 贴合</b>
                  </div>
                  <div className="mvs-hint">「贴合」越高越保留参考图原构图；「自由度」建议 0.65~0.8，让人物脸部特征保留但场景与动作按分镜变化。</div>
                </div>
              )}

              <div className="mvs-field" style={{ marginTop: 14 }}>
                <div className="mvs-field-label">首帧生图通道</div>
                <select value={form.imgModelKey} onChange={e => setF('imgModelKey', e.target.value)}>
                  <option value="auto">自动（跟随系统当前默认生图通道）</option>
                  {(imgModels.local || []).map(m => <option key={'l:' + m.id} value={'local:' + m.id}>本地 ComfyUI · {m.name}</option>)}
                  {(imgModels.api || []).map(p => (p.models || []).map(m => <option key={'a:' + p.provider_id + '|' + m} value={'api:' + p.provider_id + '|' + m}>云端 API · {p.provider_name} / {m}</option>))}
                </select>
              </div>
            </div>
          </div>

          <div className="mvs-divider" />

          <div className="mvs-field-label" style={{ marginBottom: 8 }}>出片链路模式</div>
          <div className="mvs-modes">
            {[
              ['first_frame', '首帧定画面 → 图生视频（推荐）', '每段先生成高质量首帧，确认画面满意再出视频，构图可控、人物最稳、成本最省'],
              ['tail_chain', '尾帧接龙一镜到底', '上段视频最后一帧作为下一段首帧，镜头无缝衔接长镜头感（串行生成，耗时较长）'],
              ['t2v', '纯文本直接文生视频', '不生成首帧图直接文生视频，速度最快但角色一致性依赖提示词，适合抽象/风景流'],
            ].map(([k, t, d]) => (
              <div key={k} className={'mvs-mode-card' + (form.out_mode === k ? ' mvs-on' : '')} onClick={() => setF('out_mode', k)}>
                <div className="mvs-mode-t">{t}</div>
                <div className="mvs-mode-d">{d}</div>
              </div>
            ))}
          </div>

          <div className="mvs-grid-3" style={{ marginTop: 14 }}>
            <label className="mvs-field"><span className="mvs-field-label">视频生成通道</span>
              <select value={form.endpoint} onChange={e => setF('endpoint', e.target.value)}>
                <option value="local">本地 ComfyUI（走实例算力）</option>
                <option value="cloud">云端视频 API（需已配置视频接口）</option>
              </select>
            </label>
            <label className="mvs-field"><span className="mvs-field-label">视频工作流（已过滤不需要素材或匹配当前模式的 20 套工作流）</span>
              <select value={form.workflowId} onChange={e => setF('workflowId', e.target.value)}>
                {filteredWfs.length ? filteredWfs.map(w => (
                  <option key={w.id} value={w.id}>{w.name || w.id}{w.required && w.required.images >= 1 ? '（吃首帧图）' : ''}</option>
                )) : <option value={form.workflowId}>{form.workflowId}</option>}
              </select>
            </label>
            <label className="mvs-field"><span className="mvs-field-label">单次生成时长档位</span>
              <select value={form.gen_seconds} onChange={e => setF('gen_seconds', Number(e.target.value))}>
                <option value={5}>5 秒 · 出片最快</option>
                <option value={8}>8 秒 · 均衡</option>
                <option value={10}>10 秒 · 标准推荐</option>
                <option value={15}>15 秒 · 长镜头</option>
              </select>
              <div className="mvs-hint">合成时自动按段落音乐时长精确裁切/循环补齐，不影响卡点精度。</div>
            </label>
          </div>
        </div>
      </section>

      {/* 第 3 步：分镜画廊 */}
      <section className={'mvs-card mvs-step-panel' + (mvsStep !== 2 ? ' mvs-step-hidden' : '')}>
        <div className="mvs-card-head">
          <div className="mvs-step-title">
            <div className="mvs-step-num">3</div>
            <div>
              <h2>分镜画面与视频画廊 <span className="mvs-hint" style={{ fontWeight: 400, marginLeft: 6 }}>共 {shots.length} 段</span></h2>
              <div className="mvs-step-sub">每张卡可直接预览首帧、播放视频、修改中英文提示词、重出首帧/出片、切换并采用多版本 take</div>
            </div>
          </div>
        </div>
        <div className="mvs-card-body">
          {!hasMv ? (
            <div style={{ textAlign: 'center', padding: '36px 20px', color: 'var(--mvs-dim)' }}>
              <div style={{ fontSize: 40, marginBottom: 10 }}>🎬</div>
              <p>还没有 MV 分镜段落。请先在第 1 步选好歌曲并点「应用到分镜」，几秒钟就能建好整曲时间轴。</p>
            </div>
          ) : (
            <>
              <div className="mvs-toolbar">
                <div className="mvs-row">
                  <div className="mvs-pills">
                    {[['all', `全部 ${shots.length}`], ['noframe', '待首帧'], ['novideo', '待出片'], ['done', '已出片']].map(([k, label]) => (
                      <button key={k} className={'mvs-pill' + (filter === k ? ' mvs-on' : '')} onClick={() => setFilter(k)}>{label}</button>
                    ))}
                  </div>
                  <button className="mvs-btn mvs-btn-sm" onClick={() => {
                    const allOn = shots.every(s => checked[s.id])
                    const next = {}
                    if (!allOn) shots.forEach(s => { next[s.id] = true })
                    setChecked(next)
                  }}>{shots.every(s => checked[s.id]) ? '取消全选' : '勾选全部'}</button>
                  {checkedIds.length > 0 && <span className="mvs-hint">已勾选 {checkedIds.length} 段（批量操作只作用于勾选段）</span>}
                </div>
                <div className="mvs-row">
                  <button className="mvs-btn mvs-btn-sm" disabled={busy === 'prompt'} onClick={() => genPrompts(targetIds)}>🪄 AI 写分镜文案{targetIds ? `（${targetIds.length}）` : '（全曲）'}</button>
                  {form.out_mode !== 't2v' && (
                    <button className="mvs-btn mvs-btn-sm" onClick={() => startJob('/api/mv/frames', {
                      project_id: pid, shot_ids: targetIds || undefined, only_missing: true,
                      ratio: form.ratio, ...decodeImgKey(form.imgModelKey), denoise: form.denoise,
                      ref_asset_id: form.ref_asset_id, use_ref_image: form.use_ref_image,
                    }, '首帧画面生成')}>🖼 补齐缺失首帧{targetIds ? `（${targetIds.length}）` : ''}</button>
                  )}
                  <button className="mvs-btn mvs-btn-sm" onClick={() => startJob('/api/mv/videos', {
                    project_id: pid, shot_ids: targetIds || undefined, only_missing: true, out_mode: form.out_mode,
                    endpoint: form.endpoint, workflowId: form.workflowId, ratio: form.ratio, gen_seconds: form.gen_seconds,
                  }, '批量视频生成')}>🎬 批量出片{targetIds ? `（${targetIds.length}）` : ''}</button>
                  <button className="mvs-btn mvs-btn-sm mvs-btn-cyan" onClick={() => renderMv(true)}>⚡ 先合成已出片小样</button>
                </div>
              </div>

              <div className="mvs-gallery">
                {filteredShots.map(s => {
                  const sv = shotView[s.id] || {}
                  const shownImg = sv.takeUrl || s.image_url
                  const shownVid = sv.takeUrl || s.video_url
                  const isVideo = sv.mode === 'video' && shownVid
                  const hasPrompt = String(s.prompt || '').trim().length > 0
                  const statusBadge = s.has_running_video ? <span className="mvs-badge mvs-badge-run"><span className="mvs-spinner" />视频生成中</span>
                    : s.has_done_video ? <span className="mvs-badge mvs-badge-ok">✓ 已出成片</span>
                      : s.image_url ? <span className="mvs-badge mvs-badge-warn">首帧就绪 · 待出片</span>
                        : <span className="mvs-badge mvs-badge-dim">{hasPrompt ? '待首帧' : '待文案'}</span>

                  return (
                    <div key={s.id} className={'mvs-shot-card' + (checked[s.id] ? ' mvs-checked' : '')}>
                      <div className="mvs-shot-top">
                        <div className="mvs-row" style={{ gap: 7 }}>
                          <input type="checkbox" checked={!!checked[s.id]} onChange={e => setChecked(c => ({ ...c, [s.id]: e.target.checked }))} />
                          <b style={{ fontSize: 14 }}>{String(s.idx).padStart(2, '0')}</b>
                          <input style={{ width: 104, padding: '4px 8px', fontSize: 12 }} defaultValue={s.role || ''} placeholder="角色标签" key={s.id + ':' + s.role} onBlur={e => { if (e.target.value !== s.role) saveShot(s, { role: e.target.value }) }} />
                        </div>
                        {statusBadge}
                      </div>

                      <div className={'mvs-shot-visual' + (form.ratio === '9:16' || mv.ratio === '9:16' ? ' mvs-r916' : '')}>
                        {isVideo ? (
                          <video src={shownVid} controls autoPlay loop playsInline />
                        ) : shownImg ? (
                          <img src={shownImg} alt={s.title} loading="lazy" onClick={() => setLightboxIdx(shots.findIndex(x => x.id === s.id))} style={{ cursor: 'pointer' }} />
                        ) : (
                          <div className="mvs-visual-empty">
                            <div className="mvs-visual-empty-b">{String(s.idx).padStart(2, '0')}</div>
                            <div style={{ fontSize: 13, fontWeight: 600, color: '#c5cbf0', marginTop: 4 }}>{s.zh || s.mood || '等待画面生成'}</div>
                            <div style={{ fontSize: 11.5, marginTop: 6 }}>{s.start.toFixed(1)}s – {s.end.toFixed(1)}s · 时长 {(s.end - s.start).toFixed(1)}s</div>
                          </div>
                        )}
                        <div className="mvs-visual-overlay">
                          <div className="mvs-mini-tabs">
                            {form.out_mode !== 't2v' && <button className={!isVideo ? 'mvs-on' : ''} onClick={() => setShotView(v => ({ ...v, [s.id]: { ...v[s.id], mode: 'img', takeUrl: '' } }))}>首帧</button>}
                            {s.video_url && <button className={isVideo ? 'mvs-on' : ''} onClick={() => setShotView(v => ({ ...v, [s.id]: { ...v[s.id], mode: 'video' } }))}>▶ 成片</button>}
                          </div>
                          <button className="mvs-zoom-btn" onClick={() => setLightboxIdx(shots.findIndex(x => x.id === s.id))}>⤢ 放大</button>
                        </div>
                      </div>

                      <div className="mvs-shot-body">
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, color: 'var(--mvs-dim)' }}>
                          <span>{fmtTime(s.start)} – {fmtTime(s.end)}（{(s.end - s.start).toFixed(1)}s）</span>
                          {s.mood && <span>情绪：{s.mood}</span>}
                        </div>
                        <textarea
                          className="mvs-zh-input" rows={2} placeholder="中文画面构想（点击可直接修改）"
                          defaultValue={s.zh || ''} key={s.id + ':zh:' + (s.zh || '').length}
                          onBlur={e => { if (e.target.value !== (s.zh || '')) saveShot(s, { zh: e.target.value }) }}
                        />
                        <div className="mvs-en-box">
                          <button className="mvs-en-toggle" onClick={() => setOpenPrompt(o => ({ ...o, [s.id]: !o[s.id] }))}>
                            <span>英文投喂提示词（{hasPrompt ? s.prompt.length + ' 字符' : '未生成'}）</span>
                            <span>{openPrompt[s.id] ? '收起 ▴' : '编辑 ▾'}</span>
                          </button>
                          {openPrompt[s.id] ? (
                            <div style={{ marginTop: 6 }}>
                              <textarea rows={4} defaultValue={s.prompt || ''} key={s.id + ':pr:' + (s.prompt || '').length} id={'mvs-pr-' + s.id} />
                              <div className="mvs-row" style={{ marginTop: 6, justifyContent: 'flex-end' }}>
                                <button className="mvs-btn mvs-btn-sm mvs-btn-primary" onClick={() => {
                                  const v = document.getElementById('mvs-pr-' + s.id)?.value || ''
                                  saveShot(s, { prompt: v }, false)
                                }}>保存提示词</button>
                              </div>
                            </div>
                          ) : (
                            <div className="mvs-en-text" onClick={() => setOpenPrompt(o => ({ ...o, [s.id]: true }))} style={{ cursor: 'pointer' }}>
                              {hasPrompt ? (s.prompt.length > 110 ? s.prompt.slice(0, 110) + '…' : s.prompt) : '点击展开手写，或点下方「AI 写文案」自动生成'}
                            </div>
                          )}
                        </div>

                        {(s.takes || []).length > 0 && (
                          <div className="mvs-takes">
                            <span className="mvs-hint">版本：</span>
                            {s.takes.filter(t => t.url || t.status === 'done').slice(0, 6).map(t => {
                              const isCur = sv.takeId === t.id
                              return (
                                <span key={t.id} className={'mvs-take-chip' + (t.chosen || t.id === s.chosen_take_id ? ' mvs-chosen' : '') + (isCur ? ' mvs-playing' : '')}>
                                  <span style={{ cursor: 'pointer' }} onClick={() => {
                                    if (t.status === 'done' && t.url) setShotView(v => ({ ...v, [s.id]: { mode: 'video', takeUrl: t.url, takeId: t.id } }))
                                    else toast('版本 T' + t.number + ' 当前状态：' + t.status + (t.error ? '（' + t.error.slice(0, 40) + '）' : ''))
                                  }}>T{t.number}</span>
                                  {t.status === 'done' && !(t.chosen || t.id === s.chosen_take_id) && (
                                    <span style={{ cursor: 'pointer', marginLeft: 2 }} title="采用此版本" onClick={() => adoptTake(s, t.id)}>✓</span>
                                  )}
                                  {t.status !== 'done' && <span title={t.error || t.status}>·</span>}
                                </span>
                              )
                            })}
                          </div>
                        )}
                      </div>

                      <div className="mvs-shot-foot">
                        <button className="mvs-btn mvs-btn-sm" disabled={busy === 'refine_' + s.id} onClick={() => refineOne(s)}>✨ AI 润色</button>
                        {form.out_mode !== 't2v' && (
                          <button className="mvs-btn mvs-btn-sm" onClick={() => startJob('/api/mv/frames', {
                            project_id: pid, shot_ids: [s.id], only_missing: false, ratio: form.ratio,
                            ...decodeImgKey(form.imgModelKey), denoise: form.denoise, ref_asset_id: form.ref_asset_id, use_ref_image: form.use_ref_image,
                          }, '单段首帧重绘')}>重出首帧</button>
                        )}
                        <label className="mvs-btn mvs-btn-sm" title="上传一张本地图片作为本段首帧">
                          传图
                          <input type="file" accept="image/*" hidden onChange={e => uploadShotImage(s, e.target.files?.[0])} />
                        </label>
                        <button className="mvs-btn mvs-btn-sm mvs-btn-cyan" style={{ marginLeft: 'auto' }} onClick={() => startJob('/api/mv/videos', {
                          project_id: pid, shot_ids: [s.id], only_missing: false, force: true, out_mode: form.out_mode,
                          endpoint: form.endpoint, workflowId: form.workflowId, ratio: form.ratio, gen_seconds: form.gen_seconds,
                        }, '单段视频出片')}>{s.has_done_video ? '重出视频' : '出片'}</button>
                      </div>
                    </div>
                  )
                })}
              </div>
            </>
          )}
        </div>
      </section>

      {/* 第 4 步：成片混音放映室 */}
      <section className={'mvs-card mvs-step-panel' + (mvsStep !== 3 ? ' mvs-step-hidden' : '')}>
        <div className="mvs-card-head">
          <div className="mvs-step-title">
            <div className="mvs-step-num">4</div>
            <div>
              <h2>音画混音与成片放映室</h2>
              <div className="mvs-step-sub">抛弃模型自带杂音，按每段原曲起止时间码精准裁切原声铺底、片尾淡出，输出可直接发布的 H.264 MP4</div>
            </div>
          </div>
        </div>
        <div className="mvs-card-body">
          <div className="mvs-master-grid">
            <div>
              <div className="mvs-player-box">
                {activePlayUrl ? (
                  <video key={activePlayUrl} src={activePlayUrl} controls playsInline poster="" />
                ) : (
                  <div className="mvs-empty-screen">
                    <div style={{ fontSize: 42 }}>🎞</div>
                    <div style={{ fontWeight: 700, fontSize: 15, color: '#dfe4ff' }}>成片放映厅</div>
                    <p style={{ fontSize: 12.5, maxWidth: 420, lineHeight: 1.7 }}>当各段视频出片完成后，点击右侧「合成完整 MV」即可把画面与这首歌精准对齐成片。也可以随时点「先合成小样预览」提前检查节奏。</p>
                  </div>
                )}
              </div>
              {activePlayUrl && (
                <div className="mvs-row" style={{ marginTop: 12 }}>
                  <a href={activePlayUrl} download className="mvs-btn mvs-btn-primary mvs-btn-sm" style={{ textDecoration: 'none' }}>⬇ 下载 MP4 成片</a>
                  {lastRender && <span className="mvs-hint">当前成片时长 {lastRender.duration}s · 由 {lastRender.count} 段混音而成，已自动存入项目素材库</span>}
                </div>
              )}
            </div>

            <div>
              <div className="mvs-grid-2" style={{ gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <label className="mvs-field"><span className="mvs-field-label">成片分辨率</span>
                  <select value={quality} onChange={e => setQuality(e.target.value)}>
                    <option value="720p">720p（合成快 · 预览推荐）</option>
                    <option value="1080p">1080p（发布高清）</option>
                  </select>
                </label>
                <label className="mvs-field"><span className="mvs-field-label">画幅</span>
                  <input value={(form.ratio === '9:16' ? '9:16 竖屏' : '16:9 横屏')} disabled />
                </label>
              </div>
              <label style={{ display: 'flex', alignItems: 'flex-start', gap: 7, fontSize: 12, color: 'var(--mvs-sub)', marginTop: 12, lineHeight: 1.5 }}>
                <input type="checkbox" checked={allowPartial} onChange={e => setAllowPartial(e.target.checked)} style={{ marginTop: 2 }} />
                <span>允许跳过尚未出成片的段落（只拼接已有视频的段落，音轨仍按各段对应的原曲时间点切取；全片正式交付建议取消勾选）</span>
              </label>
              <div className="mvs-row" style={{ marginTop: 14 }}>
                <button className="mvs-btn mvs-btn-primary mvs-btn-lg" disabled={!hasMv} onClick={() => renderMv(allowPartial)}>🎬 合成 MV 成片</button>
                <button className="mvs-btn" disabled={!hasMv} onClick={() => renderMv(true)}>⚡ 合成已出片小样</button>
              </div>

              <div className="mvs-divider" />
              <div className="mvs-field-label">剪辑工程与外部精修</div>
              <div className="mvs-hint" style={{ marginBottom: 10 }}>需要到剪映 / Premiere 里加歌词字幕、转场或精修节奏？直接下载本集时间线工程文件（含各镜头时长）。</div>
              <div className="mvs-row">
                <button className="mvs-btn mvs-btn-sm" disabled={!scriptId} onClick={() => downloadEngineering('fcpxml')}>下载剪辑工程 XML（PR/剪映）</button>
                <button className="mvs-btn mvs-btn-sm" disabled={!scriptId} onClick={() => downloadEngineering('edl')}>下载 EDL</button>
              </div>
              <div className="mvs-row" style={{ marginTop: 10 }}>
                <button className="mvs-btn mvs-btn-sm mvs-btn-ghost" onClick={() => { location.hash = '#/project?mod=script' }}>去导演台微调镜头 →</button>
                <button className="mvs-btn mvs-btn-sm mvs-btn-ghost" onClick={() => { location.hash = '#/scripts' }}>去短剧工作室 →</button>
                <button className="mvs-btn mvs-btn-sm mvs-btn-ghost" onClick={() => { location.hash = '#/assets' }}>去素材库 →</button>
              </div>

              {(mv?.render_history || []).length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <div className="mvs-field-label">历史合成版本</div>
                  {mv.render_history.map(h => (
                    <div key={h.url} className={'mvs-render-item' + (h.url === activePlayUrl ? ' mvs-on' : '')}>
                      <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }}>
                        <div style={{ fontWeight: 600 }}>{h.name || 'MV 成片'}</div>
                        <div className="mvs-hint">{h.count} 段 · {h.duration}s</div>
                      </div>
                      <button className="mvs-btn mvs-btn-sm" onClick={() => setWatchUrl(h.url)}>播放</button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* 底部步骤切换栏 */}
      <div className="mvs-step-foot">
        <div className="mvs-foot-hint">{MV_STEPS_META[mvsStep].tip}</div>
        <div className="mvs-row" style={{ flexWrap: 'nowrap' }}>
          <button type="button" className="mvs-btn" disabled={mvsStep === 0} onClick={() => switchMvStep(mvsStep - 1)}>← 上一步</button>
          {mvsStep < MV_STEPS_META.length - 1 ? (
            <button type="button" className="mvs-btn mvs-btn-primary" onClick={() => switchMvStep(mvsStep + 1)}>下一步：{MV_STEPS_META[mvsStep + 1].title} →</button>
          ) : (
            <button type="button" className="mvs-btn mvs-btn-primary" onClick={() => switchMvStep(0)}>↻ 回到第 1 步</button>
          )}
        </div>
      </div>

      {/* 放大预览 Lightbox */}
      {lightboxIdx !== null && shots[lightboxIdx] && (
        <div className="mvs-modal-mask" onClick={() => setLightboxIdx(null)}>
          <div className="mvs-modal" onClick={e => e.stopPropagation()}>
            <div className="mvs-modal-head">
              <div>
                <b style={{ fontSize: 16 }}>{shots[lightboxIdx].title}</b>
                <span className="mvs-hint" style={{ marginLeft: 12 }}>{shots[lightboxIdx].start}s – {shots[lightboxIdx].end}s</span>
              </div>
              <div className="mvs-row">
                <button className="mvs-btn mvs-btn-sm" disabled={lightboxIdx === 0} onClick={() => setLightboxIdx(i => Math.max(0, i - 1))}>← 上一段</button>
                <button className="mvs-btn mvs-btn-sm" disabled={lightboxIdx >= shots.length - 1} onClick={() => setLightboxIdx(i => Math.min(shots.length - 1, i + 1))}>下一段 →</button>
                <button className="mvs-btn mvs-btn-sm" onClick={() => setLightboxIdx(null)}>关闭 ✕</button>
              </div>
            </div>
            <div className="mvs-modal-body">
              {(() => {
                const s = shots[lightboxIdx]
                const sv = shotView[s.id] || {}
                const vid = sv.takeUrl || s.video_url
                return (
                  <>
                    <div style={{ background: '#060810', borderRadius: 12, overflow: 'hidden', textAlign: 'center' }}>
                      {sv.mode === 'video' && vid ? (
                        <video key={vid} src={vid} controls autoPlay loop style={{ width: '100%', maxHeight: '62vh' }} />
                      ) : s.image_url ? (
                        <img src={s.image_url} alt="" style={{ maxWidth: '100%', maxHeight: '62vh', objectFit: 'contain' }} />
                      ) : <div style={{ padding: 60, color: '#7e87ad' }}>本段暂无首帧图或视频</div>}
                    </div>
                    <div className="mvs-row" style={{ marginTop: 14, justifyContent: 'space-between' }}>
                      <div className="mvs-mini-tabs" style={{ background: 'rgba(255,255,255,0.06)', padding: 4 }}>
                        <button className={sv.mode !== 'video' ? 'mvs-on' : ''} onClick={() => setShotView(v => ({ ...v, [s.id]: { ...v[s.id], mode: 'img', takeUrl: '' } }))}>首帧画面</button>
                        {vid && <button className={sv.mode === 'video' ? 'mvs-on' : ''} onClick={() => setShotView(v => ({ ...v, [s.id]: { ...v[s.id], mode: 'video', takeUrl: '' } }))}>▶ 播放采用版视频</button>}
                      </div>
                      <div className="mvs-takes">
                        {(s.takes || []).map(t => (
                          <span key={t.id} className={'mvs-take-chip' + (t.chosen || t.id === s.chosen_take_id ? ' mvs-chosen' : '')}>
                            <span style={{ cursor: 'pointer', padding: '0 4px' }} onClick={() => setShotView(v => ({ ...v, [s.id]: { mode: 'video', takeUrl: t.url, takeId: t.id } }))}>T{t.number}（{t.status === 'done' ? '完成' : t.status}）</span>
                            {t.status === 'done' && <button className="mvs-btn mvs-btn-sm" style={{ padding: '1px 6px' }} onClick={() => adoptTake(s, t.id)}>采用</button>}
                          </span>
                        ))}
                      </div>
                    </div>
                    <p style={{ marginTop: 14, fontSize: 13.5, lineHeight: 1.7, color: '#d4d9f5' }}><b>中文构想：</b>{s.zh || '暂无'}</p>
                    <p style={{ marginTop: 8, fontSize: 12, lineHeight: 1.65, color: '#98a1c7' }}>{s.prompt}</p>
                  </>
                )
              })()}
            </div>
          </div>
        </div>
      )}

      {/* 主角参考图选择弹窗 */}
      {pickRef && (
        <div className="mvs-modal-mask" onClick={() => setPickRef(false)}>
          <div className="mvs-modal" style={{ maxWidth: 860 }} onClick={e => e.stopPropagation()}>
            <div className="mvs-modal-head">
              <b>选择主角参考图（锁形象/锁脸）</b>
              <div className="mvs-row">
                <label className="mvs-btn mvs-btn-sm mvs-btn-primary" style={{ margin: 0 }}>
                  ⬆ 上传新图片
                  <input type="file" accept="image/*" hidden onChange={async e => {
                    const f = e.target.files?.[0]
                    if (!f) return
                    try {
                      const asset = await uploadFile(f, 'IMG', pid || '', '主角参考_' + f.name)
                      const aid = asset.id || (asset.asset && asset.asset.id)
                      setF('ref_asset_id', aid)
                      setF('use_ref_image', true)
                      setMv(prev => prev ? { ...prev, ref_image_url: URL.createObjectURL(f) } : prev)
                      setPickRef(false)
                      toast('主角参考图已上传并绑定')
                    } catch (err) { toast('上传图片失败：' + (err.message || err)) }
                  }} />
                </label>
                <button className="mvs-btn mvs-btn-sm" onClick={() => setPickRef(false)}>关闭</button>
              </div>
            </div>
            <div className="mvs-modal-body">
              {imgLib.length ? (
                <div className="mvs-pick-grid">
                  {imgLib.map(im => {
                    const url = im.url || ('/media/' + im.path)
                    return (
                      <div key={im.id} className={'mvs-pick-item' + (form.ref_asset_id === im.id ? ' mvs-on' : '')} onClick={() => {
                        setF('ref_asset_id', im.id)
                        setF('use_ref_image', true)
                        setMv(prev => prev ? { ...prev, ref_image_url: url } : prev)
                        setPickRef(false)
                      }}>
                        <img src={url} alt={im.name || ''} loading="lazy" />
                      </div>
                    )
                  })}
                </div>
              ) : <p style={{ color: '#98a1c7' }}>素材库暂无图片，点击右上角「上传新图片」直接上传主角定妆照或三视图。</p>}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function jobLabel(kind) {
  if (kind === 'mv_pipeline') return '一键全流程生成 MV'
  if (kind === 'mv_render') return 'MV 成片合成'
  if (kind === 'mv_frames') return '首帧画面生成'
  if (kind === 'mv_videos') return '批量视频出片'
  return 'MV 后台任务'
}
