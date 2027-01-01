import React, { useEffect, useRef, useState } from 'react'
import { get } from '../api.js'
import '../maintenance.css'

/* 全局生成实时预览：紧贴底部状态栏上沿固定停靠（不再悬空遮挡素材卡片）。
   展开卡片：固定 16:9 预览舞台（无 latent 帧时显示环形进度动画）+ 渐变进度条 + 底部显存实时占用条。
   支持最小化为紧凑胶囊（仍显示进度与显存百分比）。数据来自 /api/comfy/live 与 /api/system/status。 */

function vramColor(pct) {
  if (pct >= 85) return '#fb7185'
  if (pct >= 60) return '#f59e0b'
  return '#34d399'
}

export default function ComfyLivePreview() {
  const [live, setLive] = useState(null)
  const [mode, setMode] = useState('open') // open | mini | hidden
  const [gpu, setGpu] = useState(null)
  const [bottomOff, setBottomOff] = useState(92)
  const [nowTs, setNowTs] = useState(Date.now())
  const startedRef = useRef(0)

  // 动态贴底：精确计算 footer 实际高度，永远贴合底部状态栏上沿（留 8px 呼吸间距），footer 隐藏时贴底 16px
  useEffect(() => {
    let ro = null
    const calc = () => {
      const f = document.querySelector('.footer')
      if (f && f.offsetParent !== null) {
        const r = f.getBoundingClientRect()
        const off = Math.round(window.innerHeight - r.top + 8)
        setBottomOff(Math.max(12, off))
      } else {
        setBottomOff(16)
      }
    }
    calc()
    window.addEventListener('resize', calc)
    const f = document.querySelector('.footer')
    if (typeof ResizeObserver !== 'undefined' && f) {
      ro = new ResizeObserver(calc)
      ro.observe(f)
    }
    const t = setInterval(calc, 2000)
    return () => {
      window.removeEventListener('resize', calc)
      if (ro) ro.disconnect()
      clearInterval(t)
    }
  }, [])

  // 生成实时状态轮询（1.2s）
  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const d = await get('/api/comfy/live')
        if (!alive) return
        if (d && d.active) {
          if (!startedRef.current) startedRef.current = Date.now()
          setLive(d)
        } else {
          startedRef.current = 0
          setLive(prev => (prev ? null : prev))
          setMode(m => (m !== 'open' ? 'open' : m)) // 本次任务结束后重置，下次生成重新展开
        }
      } catch (e) {}
    }
    tick()
    const timer = setInterval(tick, 1200)
    return () => { alive = false; clearInterval(timer) }
  }, [])

  // 显存与计时刷新
  useEffect(() => {
    if (!live || !live.active) return
    let alive = true
    const pullGpu = async () => {
      try {
        const s = await get('/api/system/status')
        if (alive && s && s.gpu) setGpu(s.gpu)
      } catch (e) {}
    }
    pullGpu()
    const gt = setInterval(pullGpu, 3500)
    const nt = setInterval(() => setNowTs(Date.now()), 1000)
    return () => { alive = false; clearInterval(gt); clearInterval(nt) }
  }, [!!(live && live.active)])

  if (!live || !live.active || mode === 'hidden') return null

  const hasStep = live.progress_max > 0
  const pct = hasStep ? Math.max(0, Math.min(100, Math.round((live.progress / live.progress_max) * 100))) : null
  const elapsed = startedRef.current ? Math.max(0, Math.floor((nowTs - startedRef.current) / 1000)) : 0
  const elapsedTxt = elapsed >= 60 ? `${Math.floor(elapsed / 60)}分${elapsed % 60}秒` : `${elapsed}s`
  const vUsed = gpu && typeof gpu.used_gb === 'number' ? gpu.used_gb : null
  const vTotal = gpu && typeof gpu.total_gb === 'number' ? gpu.total_gb : null
  const vPct = vUsed != null && vTotal > 0 ? Math.min(100, Math.max(0, Math.round((vUsed / vTotal) * 100))) : null
  const vColor = vPct != null ? vramColor(vPct) : '#64748b'

  // 最小化胶囊：紧凑显示进度与显存，一键展开
  if (mode === 'mini') {
    return (
      <div className="cl-pill" style={{ bottom: bottomOff }} title="生成进行中（点击展开实时预览）">
        <button type="button" className="cl-pill-main" onClick={() => setMode('open')}>
          <span className="cl-dot" />
          <b>生成中</b>
          <span className="cl-pill-track"><i style={{ width: (pct != null ? Math.max(4, pct) : 35) + '%' }} /></span>
          <em className="cl-pill-pct">{pct != null ? pct + '%' : '渲染'}</em>
          <span className="cl-pill-sep" />
          <span className="cl-pill-vram">显存 <strong style={{ color: vColor }}>{vPct != null ? vPct + '%' : '—'}</strong></span>
          <span className="cl-pill-expand" title="展开预览">▢</span>
        </button>
        <button type="button" className="cl-pill-close" title="本次任务不再显示" aria-label="本次任务不再显示" onClick={() => setMode('hidden')}>×</button>
      </div>
    )
  }

  // 环形 SVG 进度（无 latent 预览帧时的主视觉）
  const ringR = 34
  const ringC = 2 * Math.PI * ringR
  const ringOff = hasStep ? ringC * (1 - pct / 100) : ringC * 0.72

  return (
    <div className="cl-preview" style={{ bottom: bottomOff }} role="status" aria-live="polite">
      <div className="cl-glowline" />
      <div className="cl-head">
        <span className="cl-title"><i className="cl-dot" />素材生成中</span>
        <span className="cl-pct">{pct != null ? pct + '%' : '…'}</span>
        <div className="cl-actions">
          <button type="button" className="cl-icbtn" title="最小化为胶囊（不遮挡素材卡片）" aria-label="最小化预览" onClick={() => setMode('mini')}>—</button>
          <button type="button" className="cl-icbtn close" title="本次任务不再显示（下次生成自动恢复）" aria-label="关闭实时预览" onClick={() => setMode('hidden')}>×</button>
        </div>
      </div>

      <div className="cl-stage">
        {live.image ? (
          <>
            <img src={live.image} alt="实时预览" />
            <span className="cl-stage-tag">实时画面</span>
            {hasStep && <span className="cl-stage-step">第 {live.progress} / {live.progress_max} 步</span>}
          </>
        ) : (
          <div className="cl-stage-idle">
            <div className={'cl-ring-wrap' + (hasStep ? '' : ' spin')}>
              <svg viewBox="0 0 84 84" className="cl-ring-svg">
                <defs>
                  <linearGradient id="clRingGrad" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stopColor="#7c5cff" />
                    <stop offset="100%" stopColor="#38bdf8" />
                  </linearGradient>
                </defs>
                <circle cx="42" cy="42" r={ringR} className="cl-ring-bg" />
                <circle cx="42" cy="42" r={ringR} className="cl-ring-fg" style={{ strokeDasharray: ringC, strokeDashoffset: ringOff }} />
              </svg>
              <b className="cl-ring-txt">{hasStep ? pct + '%' : '✦'}</b>
            </div>
            <div className="cl-idle-title">正在渲染画面</div>
            <div className="cl-idle-sub">{hasStep ? `采样进度 ${live.progress} / ${live.progress_max} 步` : '正在调度模型与采样队列…'}</div>
          </div>
        )}
      </div>

      <div className="cl-prog-area">
        <div className="cl-prog-meta">
          <span>{hasStep ? `采样步数 ${live.progress}/${live.progress_max}` : 'ComfyUI 实时任务'}</span>
          <span className="cl-elapsed">已用 {elapsedTxt}</span>
        </div>
        <div className={'cl-track' + (pct == null ? ' indet' : '')}>
          <i style={pct != null ? { width: Math.max(3, pct) + '%' } : undefined} />
        </div>
      </div>

      <div className="cl-vram">
        <div className="cl-vram-meta">
          <span className="cl-vram-label"><svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 12h10M7 9v6M17 9v6M6 21h12"/></svg>显存占用</span>
          {vPct != null ? (
            <span className="cl-vram-val">{Number(vUsed).toFixed(1)} / {Number(vTotal).toFixed(0)} GB <b style={{ color: vColor }}>{vPct}%</b></span>
          ) : (
            <span className="cl-vram-val">检测中…</span>
          )}
        </div>
        <div className="cl-vram-track">
          <i style={{ width: (vPct != null ? Math.max(2, vPct) : 0) + '%', background: vColor }} />
        </div>
      </div>
    </div>
  )
}
