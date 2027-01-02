import React, { useEffect, useRef, useState } from 'react'
import { get, post } from '../api.js'
import { toast, uiConfirm } from '../ui.js'
import { useGlobalTasks } from '../TaskContext.jsx'
import '../genTaskFloat.css'

/* 全局模型生成右下角小弹窗：
   覆盖全系统模型媒体生成任务（视频、图片、音乐、配音/音频、ComfyUI 工作流、画布 AI 生成等）。
   数据复用全局 TaskProvider 任务列表 + /api/comfy/live 实时步数/预览帧，不另起任务列表轮询。 */

const MEDIA_TYPES = {
  video: '视频', image: '图片', music: '音乐', music_ai_song: '音乐', audio: '音频', tts: '配音', voice: '配音',
  sound: '音效', workflow: '工作流', model3d: '3D 模型', digital: '数字人', motion: '动作', upscale: '超分',
  lora: '模型', canvas: '画布生成', creator_studio: 'AI 创作',
}

function isModelGenTask(t) {
  if (!t || !t.type) return false
  if (t.type === 'asset') {
    const k = (t.payload || {}).kind
    return k !== 'asset_extract' && k !== 'asset_optimize'
  }
  if (MEDIA_TYPES[t.type]) return true
  const f = (t.payload || {}).feature || (t.payload || {}).mv_job
  return !!f
}

function taskKindLabel(t) {
  if (t.virtualLive) return t.kindLabel || '本机渲染'
  const k = (t.payload || {}).kind || (t.payload || {}).feature || (t.payload || {}).op || ''
  if (t.type === 'workflow') {
    if (k === 'voice_asset_gen' || k === 'post_voice') return '配音'
    if (k === 'post_audio') return '音效'
    return '工作流'
  }
  if (t.type === 'canvas') {
    if ((t.payload || {}).op === 'concat' || k === 'post_mix' || k === 'deliver_concat') return '视频合成'
    return '画布生成'
  }
  return MEDIA_TYPES[t.type] || '模型生成'
}

function cleanText(s) {
  return String(s || '').replace(/\s+/g, ' ').trim()
}

function taskTitle(t, liveDesc) {
  const p = t.payload || {}, r = t.result || {}
  if (t.type === 'video' && p.prompt) return cleanText(p.prompt).slice(0, 38)
  const nm = p.name || p.title || p.label
  if (nm) return cleanText(nm).slice(0, 34)
  if (p.prompt) return cleanText(p.prompt).slice(0, 34)
  if (liveDesc) return cleanText(liveDesc).slice(0, 34)
  if (r.prompt) return cleanText(r.prompt).slice(0, 34)
  return taskKindLabel(t)
}

function fmtDur(sec) {
  sec = Math.max(0, Math.floor(Number(sec) || 0))
  if (sec < 60) return sec + '秒'
  const m = Math.floor(sec / 60), s = sec % 60
  if (m >= 60) return Math.floor(m / 60) + '时' + (m % 60) + '分'
  return s ? `${m}分${s}秒` : `${m}分钟`
}

function vramColor(pct) {
  if (pct >= 88) return '#fb7185'
  if (pct >= 65) return '#f59e0b'
  return '#34d399'
}

export default function GenTaskFloat({ onOpenDrawer }) {
  const tasks = useGlobalTasks()
  const [live, setLive] = useState(null)
  const [gpu, setGpu] = useState(null)
  const [mode, setMode] = useState('open') // open | mini | closed
  const [bottomOff, setBottomOff] = useState(42)
  const [nowSec, setNowSec] = useState(() => Math.floor(Date.now() / 1000))
  const [results, setResults] = useState([]) // { id, ok, text, ts }
  const [busyId, setBusyId] = useState('')
  const prevStatusRef = useRef({})
  const pctTrackRef = useRef({})
  const prevActiveIdsRef = useRef(new Set())
  const modeRef = useRef('open')
  modeRef.current = mode

  // 贴合底部状态栏上沿（避开右下角遮挡 footer）
  useEffect(() => {
    const calc = () => {
      const f = document.querySelector('.footer')
      if (f && f.offsetParent !== null) {
        const r = f.getBoundingClientRect()
        const off = Math.round(window.innerHeight - r.top + 10)
        setBottomOff(Math.max(12, off))
      } else setBottomOff(14)
    }
    calc()
    window.addEventListener('resize', calc)
    const t = setInterval(calc, 3000)
    return () => { window.removeEventListener('resize', calc); clearInterval(t) }
  }, [])

  // ComfyUI 实时步数/预览帧（1.8s 轮询，轻量）
  useEffect(() => {
    let alive = true
    const pull = async () => {
      try {
        const d = await get('/api/comfy/live')
        if (alive) setLive(d)
      } catch (e) {}
    }
    pull()
    const tm = setInterval(pull, 1800)
    return () => { alive = false; clearInterval(tm) }
  }, [])

  const activeTasks = (Array.isArray(tasks) ? tasks : []).filter(t => isModelGenTask(t) && (t.status === 'running' || t.status === 'pending'))
  const comfyRunning = !!(live && live.active && (live.running_count || live.pending_count || live.progress_max || live.node))

  // 构建展示条目：DB 任务为主；若 DB 无活跃模型任务但 ComfyUI 本地队列在跑（外部提交等）则用 live 兜底
  const items = activeTasks.map(t => ({ ...t, _live: comfyRunning && t.status === 'running' && (t.type !== 'video' || (t.payload || {}).endpoint !== 'cloud') }))
  if (!items.length && live && live.active) {
    const lb = live.kind === 'video' ? '视频' : live.kind === 'audio' ? '音频' : '图片'
    items.push({
      id: '__comfy_live__', virtualLive: true, type: live.kind === 'video' ? 'video' : 'image',
      status: live.running_count ? 'running' : 'pending', kindLabel: lb,
      created_at: Math.floor(Date.now() / 1000), _live: true,
    })
  }

  // 检测新任务自动弹出；检测完成/失败生成结果提示（10 秒自动消失）
  useEffect(() => {
    const nowIds = new Set(activeTasks.map(t => t.id))
    let hasNew = false
    for (const id of nowIds) if (!prevActiveIdsRef.current.has(id)) { hasNew = true; break }
    prevActiveIdsRef.current = nowIds

    const nextResults = []
    const now = Date.now()
    for (const r of results) {
      if (now - r.ts < 10000) nextResults.push(r)
    }
    for (const t of (Array.isArray(tasks) ? tasks : [])) {
      if (!isModelGenTask(t)) continue
      const prev = prevStatusRef.current[t.id]
      if ((prev === 'running' || prev === 'pending') && (t.status === 'done' || t.status === 'failed' || t.status === 'cancelled')) {
        if (!nextResults.some(x => x.id === t.id)) {
          nextResults.push({
            id: t.id, ok: t.status === 'done',
            text: t.status === 'done'
              ? `${taskKindLabel(t)}「${taskTitle(t, '').slice(0, 20)}」已完成`
              : t.status === 'failed'
                ? `${taskKindLabel(t)}生成失败：${cleanText(t.error || '未知错误').slice(0, 40)}`
                : `${taskKindLabel(t)}任务已停止`,
            ts: now,
          })
        }
      }
    }
    prevStatusRef.current = {}
    for (const t of (Array.isArray(tasks) ? tasks : [])) prevStatusRef.current[t.id] = t.status

    if (hasNew && modeRef.current === 'closed') setMode('open')
    if (hasNew) {
      // 有新任务提交时立即拉一次任务列表，保证状态最新
      try { window.dispatchEvent(new Event('aistudio:refresh-tasks')) } catch (e) {}
    }
    try { const keep = new Set(activeTasks.map(x => x.id)); for (const k of Object.keys(pctTrackRef.current)) { if (!keep.has(k)) delete pctTrackRef.current[k] } } catch (e) {}
    setResults(nextResults.slice(-4))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tasks])

  // 有结果提示时的过期清理定时器
  useEffect(() => {
    if (!results.length || items.length) return
    const t = setTimeout(() => setResults(rs => rs.filter(r => Date.now() - r.ts < 10000)), 1200)
    return () => clearTimeout(t)
  }, [results, items.length])

  // 已运行秒数每秒跳动 + 显存占用
  const hasActive = items.length > 0
  useEffect(() => {
    if (!hasActive) return
    const t = setInterval(() => setNowSec(Math.floor(Date.now() / 1000)), 1000)
    return () => clearInterval(t)
  }, [hasActive])
  useEffect(() => {
    if (!hasActive || mode === 'closed') return
    let alive = true
    const pull = async () => {
      try {
        const s = await get('/api/system/status')
        if (alive && s && s.gpu) setGpu(s.gpu)
      } catch (e) {}
    }
    pull()
    const tm = setInterval(pull, 4000)
    return () => { alive = false; clearInterval(tm) }
  }, [hasActive, mode])

  if (!items.length && !results.length) return null
  if (mode === 'closed') return null

  const vUsed = gpu && typeof gpu.used_gb === 'number' ? gpu.used_gb : null
  const vTotal = gpu && typeof gpu.total_gb === 'number' ? gpu.total_gb : null
  const vPct = vUsed != null && vTotal > 0 ? Math.min(100, Math.max(0, Math.round((vUsed / vTotal) * 100))) : null

  const renderResultRows = () => results.map(r => (
    <div key={r.id} className={'gtf-res ' + (r.ok ? 'ok' : 'err')} onClick={() => onOpenDrawer && onOpenDrawer(r.ok ? 'done' : 'failed')}>
      <span className="gtf-res-ic">{r.ok ? '✓' : '✕'}</span>
      <span className="gtf-res-txt" title={r.text}>{r.text}</span>
      <button type="button" className="gtf-res-x" onClick={(e) => { e.stopPropagation(); setResults(rs => rs.filter(x => x.id !== r.id)) }}>×</button>
    </div>
  ))

  // 最小化胶囊
  if (mode === 'mini') {
    if (!items.length) return <div className="gtf-pill-wrap" style={{ bottom: bottomOff }}>{renderResultRows()}</div>
    const first = items[0]
    const ftp0 = (live && live.task_progress && live.task_progress[first.id]) || null
    const lp = (ftp0 && ftp0.pct != null) ? Math.min(99, Math.max(0, ftp0.pct)) : (first._live && live && live.progress_max >= 2 ? Math.min(100, Math.round((live.progress / live.progress_max) * 100)) : null)
    return (
      <div className="gtf-pill-wrap" style={{ bottom: bottomOff }}>
        {results.length ? renderResultRows() : null}
        <div className="gtf-pill">
          <button type="button" className="gtf-pill-main" onClick={() => setMode('open')} title="点击展开生成任务浮窗">
            <span className="gtf-dot" />
            <b>{items.length > 1 ? `生成中 · ${items.length}` : '生成中'}</b>
            <span className={'gtf-mini-track' + (lp == null ? ' indet' : '')}><i style={lp != null ? { width: Math.max(4, lp) + '%' } : undefined} /></span>
            <em>{lp != null ? lp + '%' : '渲染中'}</em>
          </button>
          <button type="button" className="gtf-pill-x" onClick={() => setMode('closed')} title="本次隐藏（有新任务提交时自动弹出）">×</button>
        </div>
      </div>
    )
  }

  const cancelTask = async (t) => {
    if (t.virtualLive || busyId) return
    const ok = await uiConfirm('确认停止这条生成任务？当前已进行的采样进度将作废。', '停止生成')
    if (!ok) return
    setBusyId(t.id)
    try {
      await post('/api/tasks/' + encodeURIComponent(t.id) + '/cancel', {})
      toast('已发送停止指令')
      window.dispatchEvent(new Event('aistudio:refresh-tasks'))
    } catch (e) { toast('停止失败：' + (e.message || e)) }
    finally { setBusyId('') }
  }

  const shown = items.slice(0, 4)
  const moreN = Math.max(0, items.length - shown.length)
  const showPreviewImg = !!(live && live.image && items.some(it => it._live && it.type !== 'video'))

  return (
    <div className="gtf-box" style={{ bottom: bottomOff }} role="status" aria-live="polite">
      <div className="gtf-topline" />
      <div className="gtf-head">
        <span className="gtf-title"><i className="gtf-dot" />{items.length ? `模型生成中 · ${items.length}` : '生成结果'}</span>
        <div className="gtf-hbtns">
          <button type="button" className="gtf-link" onClick={() => onOpenDrawer && onOpenDrawer(items.length ? 'running' : 'all')}>详情</button>
          {items.length > 0 && <button type="button" className="gtf-ic" title="最小化为右下角胶囊" onClick={() => setMode('mini')}>—</button>}
          <button type="button" className="gtf-ic" title="关闭浮窗（有新任务时自动再弹出）" onClick={() => setMode('closed')}>×</button>
        </div>
      </div>

      {showPreviewImg && !(live && live.task_progress && Object.keys(live.task_progress).length) ? (
        <div className="gtf-preview-strip">
          <img src={live.image} alt="实时生成预览" />
          {live.progress_max > 0 && <span className="gtf-preview-tag">{live.progress}/{live.progress_max} 步</span>}
        </div>
      ) : null}

      <div className="gtf-list">
        {shown.map((t) => {
          const lv = (t._live && live) ? live : null
          const tp = (live && live.task_progress && live.task_progress[t.id]) || null
          const isPend = t.status === 'pending' || (tp && tp.phase === 'queue')
          let step = 0, mx = 0, pct = null, stage = '', imgPrev = ''
          if (tp) {
            step = tp.max_step >= 2 ? Number(tp.step || 0) : 0
            mx = Number(tp.max_step || 0)
            pct = tp.pct != null ? Math.max(0, Math.min(99, Number(tp.pct))) : null
            stage = tp.stage || ''
            imgPrev = tp.image || ''
          } else if (lv) {
            if (lv.progress_max >= 2) { step = Number(lv.progress || 0); mx = Number(lv.progress_max || 0) }
            pct = mx ? Math.min(100, Math.round((step / mx) * 100)) : (t.progress > 0 && t.progress < 100 ? Number(t.progress) : null)
            imgPrev = t._live ? (lv.image || '') : ''
          } else if (t.progress > 0 && t.progress < 100) {
            pct = Number(t.progress)
          }
          // 排队时百分比清零；运行中做单调递增保护避免阶段切换数字倒退
          if (isPend) { pct = 0 } else if (pct != null) {
            const prevP = Number(pctTrackRef.current[t.id] || 0)
            pct = Math.max(prevP, Math.min(99, Math.round(pct)))
            pctTrackRef.current[t.id] = pct
          }
          const elapsed = t.virtualLive ? 0 : Math.max(0, nowSec - (Number(t.created_at) || nowSec))
          const statusTxt = isPend
            ? (tp && tp.queue_pos ? `排队 第${tp.queue_pos}位` : '排队等待')
            : (step && mx ? `渲染 ${step}/${mx} 步` : (stage || '渲染中'))
          const subStage = isPend
            ? (tp && tp.queue_pos ? `渲染引擎队列第 ${tp.queue_pos} 位，轮到自动开始` : '等待调度分配渲染资源')
            : (stage || (step && mx ? '模型正在逐帧渲染中' : '模型正在处理中'))
          return (
            <div key={t.id} className={'gtf-item ' + (isPend ? 'pend' : '')}>
              <div className="gtf-item-r1">
                <span className={'gtf-badge t-' + (t.type || 'workflow')}>{taskKindLabel(t)}</span>
                <span className="gtf-item-name" title={taskTitle(t, '')}>{taskTitle(t, '')}</span>
                <span className="gtf-item-st">{statusTxt}</span>
              </div>
              <div className="gtf-bar-line">
                <div className={'gtf-track' + (pct == null ? ' indet' : '')}>
                  <i style={pct != null ? { width: Math.max(2, pct) + '%' } : undefined} />
                </div>
                <span className="gtf-pct-num">{pct != null ? pct + '%' : '···'}</span>
              </div>
              <div className="gtf-item-r3">
                <span className="gtf-meta" title={subStage}>
                  {subStage}{!isPend && !t.virtualLive ? ' · 已运行 ' + fmtDur(elapsed) : ''}
                </span>
                {!t.virtualLive && (
                  <button type="button" className="gtf-stop" disabled={busyId === t.id} onClick={() => cancelTask(t)}>{busyId === t.id ? '停止中…' : '停止'}</button>
                )}
              </div>
              {imgPrev && !isPend ? (
                <div className="gtf-item-preview">
                  <img src={imgPrev} alt="实时渲染预览" />
                  <span className="gtf-preview-tag">{step && mx ? `实时预览 ${step}/${mx} 步` : '实时渲染预览'}</span>
                </div>
              ) : null}
            </div>
          )
        })}
        {moreN > 0 && (
          <button type="button" className="gtf-more" onClick={() => onOpenDrawer && onOpenDrawer('running')}>还有 {moreN} 个任务排队/进行中，点击查看全部 →</button>
        )}
      </div>

      {results.length > 0 && <div className="gtf-res-wrap">{renderResultRows()}</div>}

      {items.length > 0 && (
        <div className="gtf-foot">
          <div className="gtf-vram" title="显存实时占用">
            <span>显存</span>
            <div className="gtf-vram-track"><i style={{ width: (vPct != null ? Math.max(3, vPct) : 0) + '%', background: vramColor(vPct || 0) }} /></div>
            <b style={{ color: vramColor(vPct || 0) }}>{vPct != null ? vPct + '%' : '—'}</b>
          </div>
          <span className="gtf-foot-tip">可切换页面，后台继续生成</span>
        </div>
      )}
    </div>
  )
}
