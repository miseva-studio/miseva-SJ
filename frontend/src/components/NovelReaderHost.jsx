import React, { useEffect, useRef, useState, useCallback } from 'react'
import { get } from '../api.js'
import { toast } from '../ui.js'
import '../novelReader.css'

export const openNovelReader = (detail) => {
  window.dispatchEvent(new CustomEvent('novel-reader-open', { detail }))
}

export default function NovelReaderHost() {
  const [session, setSession] = useState(false)
  const [open, setOpen] = useState(false)
  const [bookTitle, setBookTitle] = useState('')
  const [meta, setMeta] = useState([])
  const [ci, setCi] = useState(0)
  const [curContent, setCurContent] = useState('')
  const [loadingCh, setLoadingCh] = useState(false)

  // 播放状态：mode = '' | 'tts' | 'scroll'，paused 表示会话激活但暂停中
  const [mode, setMode] = useState('')
  const [paused, setPaused] = useState(false)
  const [speakIdx, setSpeakIdx] = useState(0)
  const [ttsRate, setTtsRate] = useState(1.05)
  const [scrollSpd, setScrollSpd] = useState(2.0)
  const [paper, setPaper] = useState('paper')
  const [fontSize, setFontSize] = useState(20)
  const [voices, setVoices] = useState([])
  const [voiceURI, setVoiceURI] = useState('')

  const stRef = useRef({})
  const scrollRef = useRef(null)
  const cacheRef = useRef({})
  const tokenRef = useRef(0)
  const lastModeRef = useRef('tts')
  const missingRef = useRef(new Set())
  const bookIdRef = useRef('')
  const paras = curContent.split(/\n+/).map(s => s.trim()).filter(Boolean)

  Object.assign(stRef.current, {
    session, open, meta, ci, curContent, mode, paused, speakIdx,
    ttsRate, scrollSpd, voiceURI, paras,
  })

  // 加载系统语音列表
  useEffect(() => {
    const loadV = () => {
      if (typeof window === 'undefined' || !('speechSynthesis' in window)) return
      const vs = window.speechSynthesis.getVoices() || []
      setVoices(vs)
      setVoiceURI(prev => prev || ((vs.find(v => /zh[-_]CN/i.test(v.lang)) || vs.find(v => /zh/i.test(v.lang)) || vs[0])?.voiceURI || ''))
    }
    loadV()
    if ('speechSynthesis' in window) {
      window.speechSynthesis.addEventListener?.('voiceschanged', loadV)
      return () => window.speechSynthesis.removeEventListener?.('voiceschanged', loadV)
    }
  }, [])

  // 卸载时彻底停止朗读
  useEffect(() => {
    return () => {
      tokenRef.current++
      try { window.speechSynthesis?.cancel() } catch (e) {}
    }
  }, [])

  const ensureChapter = async (index) => {
    const list = stRef.current.meta
    if (!list[index]) return ''
    const m = list[index]
    if (missingRef.current.has(m.id)) { const err = new Error('该章节已被删除'); err.status = 404; throw err }
    if (cacheRef.current[m.id] != null) return cacheRef.current[m.id]
    try {
      const d = await get('/api/novel/chapters/' + encodeURIComponent(m.id))
      const txt = d.content || ''
      cacheRef.current[m.id] = txt
      return txt
    } catch (e) {
      if (e && (e.status === 404 || e.message === '章节不存在' || e.message === '该章节已被删除')) {
        missingRef.current.add(m.id)
        const err = new Error('该章节已被删除'); err.status = 404; err.deleted = true
        throw err
      }
      throw e
    }
  }

  // 从指定集指定段开始连续朗读（递归排队下一段，token 防竞态）
  const speakFrom = useCallback(async (chapterIdx, paraIdx, myToken) => {
    const st = stRef.current
    if (myToken !== tokenRef.current) return
    if (!st.session || st.mode !== 'tts' || st.paused) return
    if (chapterIdx >= st.meta.length) {
      // 全书朗读完毕
      try { window.speechSynthesis?.cancel() } catch (e) {}
      setMode(''); setPaused(true)
      toast('🎉 全书已朗读完毕')
      return
    }
    let txt = ''
    try {
      txt = await ensureChapter(chapterIdx)
    } catch (e) {
      toast((e && e.status === 404) ? '该章节已被删除，已暂停朗读' : ('章节加载失败：' + (e.message || e)))
      setMode(''); setPaused(true)
      return
    }
    if (myToken !== tokenRef.current || stRef.current.mode !== 'tts' || stRef.current.paused) return
    const ps = txt.split(/\n+/).map(s => s.trim()).filter(Boolean)
    if (chapterIdx !== stRef.current.ci || cacheRef.current[stRef.current.meta[chapterIdx]?.id] !== stRef.current.curContent) {
      // 同步当前展示的集与正文
      setCi(chapterIdx)
      setCurContent(txt)
    }
    if (paraIdx >= ps.length) {
      if (chapterIdx + 1 < stRef.current.meta.length) {
        await goChapter(chapterIdx + 1, false)
        speakFrom(chapterIdx + 1, 0, myToken)
      } else {
        setMode(''); setPaused(true)
        toast('🎉 全书已朗读完毕')
      }
      return
    }
    if (!('speechSynthesis' in window)) {
      setMode('scroll'); setPaused(false)
      return
    }
    try { window.speechSynthesis.cancel() } catch (e) {}
    const u = new SpeechSynthesisUtterance(ps[paraIdx])
    u.lang = 'zh-CN'
    u.rate = Number(stRef.current.ttsRate) || 1.05
    const v = voices.find(x => x.voiceURI === stRef.current.voiceURI)
    if (v) u.voice = v
    u.onend = () => {
      if (myToken !== tokenRef.current || stRef.current.mode !== 'tts' || stRef.current.paused) return
      setSpeakIdx(paraIdx + 1)
      speakFrom(chapterIdx, paraIdx + 1, myToken)
    }
    u.onerror = (ev) => {
      if (myToken !== tokenRef.current || stRef.current.mode !== 'tts' || stRef.current.paused) return
      if (ev && (ev.error === 'canceled' || ev.error === 'interrupted')) return
      // 单段异常跳过继续，避免卡死
      setSpeakIdx(paraIdx + 1)
      speakFrom(chapterIdx, paraIdx + 1, myToken)
    }
    window.speechSynthesis.speak(u)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [voices])

  const goChapter = async (index, resetScroll = true) => {
    setLoadingCh(true)
    try {
      if (index < 0 || index >= (stRef.current.meta || []).length) return false
      let cur = index
      const list = stRef.current.meta || []
      // 自动跳过已被删除的章节，最多连续跳 50 章防止极端目录下死循环
      for (let hop = 0; hop < 50; hop++) {
        if (!list[cur]) return false
        try {
          const txt = await ensureChapter(cur)
          setCi(cur); setCurContent(txt); setSpeakIdx(0)
          stRef.current.ci = cur; stRef.current.curContent = txt
          if (resetScroll && scrollRef.current) requestAnimationFrame(() => { if (scrollRef.current) scrollRef.current.scrollTop = 0 })
          return true
        } catch (e) {
          if (e && e.status === 404) {
            if (cur + 1 < list.length) { cur = cur + 1; continue }
            setMode(''); setPaused(true)
            toast('后续章节已被删除，预览已结束')
            return false
          }
          throw e
        }
      }
      toast('后续章节已被删除')
      return false
    } catch (e) {
      toast('加载章节失败：' + (e.message || e))
      return false
    } finally { setLoadingCh(false) }
  }

  // 开启/继续 TTS
  const startTts = useCallback(() => {
    const st = stRef.current
    if (!st.session) return
    tokenRef.current++
    lastModeRef.current = 'tts'
    try { window.speechSynthesis?.cancel() } catch (e) {}
    if (!('speechSynthesis' in window)) {
      toast('当前浏览器不支持系统语音朗读，已切换为自动浏览模式')
      setMode('scroll'); setPaused(false)
      return
    }
    const vs = window.speechSynthesis.getVoices() || []
    if (!vs.length && !stRef.current.voicesLoadedOnce) {
      // 某些浏览器异步才给 voices，先尝试播报，失败会走 onerror
      stRef.current.voicesLoadedOnce = true
    }
    setMode('tts'); setPaused(false)
    speakFrom(st.ci, st.speakIdx || 0, tokenRef.current)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [speakFrom])

  const pauseAll = useCallback(() => {
    if (stRef.current.mode) lastModeRef.current = stRef.current.mode
    tokenRef.current++
    try { window.speechSynthesis?.cancel() } catch (e) {}
    setPaused(true)
  }, [])

  const togglePlayPause = () => {
    if (mode && !paused) { pauseAll(); return }
    // 恢复播放
    if (lastModeRef.current === 'tts' || mode === 'tts') startTts()
    else { lastModeRef.current = 'scroll'; setMode('scroll'); setPaused(false) }
  }

  const startAutoScroll = () => {
    tokenRef.current++
    try { window.speechSynthesis?.cancel() } catch (e) {}
    lastModeRef.current = 'scroll'
    setMode('scroll'); setPaused(false)
  }

  // 自动浏览滚动循环（requestAnimationFrame）
  useEffect(() => {
    if (!session || mode !== 'scroll' || paused) return
    let raf = 0
    let lastT = performance.now()
    const step = (now) => {
      const dt = Math.min(0.1, (now - lastT) / 1000)
      lastT = now
      const el = scrollRef.current
      if (el && stRef.current.open) {
        el.scrollTop += (45 * stRef.current.scrollSpd) * dt
        if (el.scrollTop + el.clientHeight >= el.scrollHeight - 6) {
          // 到本集底部，自动翻页下一集
          const nextIdx = stRef.current.ci + 1
          if (nextIdx < stRef.current.meta.length) {
            goChapter(nextIdx, true)
          } else {
            pauseAll()
            toast('🎉 全书自动浏览完毕')
            return
          }
        }
      }
      raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, mode, paused, ci])

  // 朗读当前段高亮并自动滚动到视口中间
  useEffect(() => {
    if (mode !== 'tts' || !open) return
    const root = scrollRef.current
    if (!root) return
    const node = root.querySelector(`[data-pidx="${speakIdx}"]`)
    if (node) node.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [speakIdx, ci, mode, open, curContent])

  // 收到打开预览事件：启动全局会话（切换其他页面不中断）
  useEffect(() => {
    const onOpen = async (ev) => {
      const d = (ev && ev.detail) || {}
      if (!d.bookId) return
      // 若同书已有会话直接切到对应章并展开；不同书先停旧的
      const sameBook = session && bookIdRef.current === d.bookId
      tokenRef.current++
      try { window.speechSynthesis?.cancel() } catch (e) {}
      setMode(''); setPaused(false); setSpeakIdx(0)
      try {
        const detail = await get('/api/novel/books/' + encodeURIComponent(d.bookId))
        const chs = detail.chapters || []
        if (!chs.length) { toast('这本书还没有章节内容，先写一集再预览吧'); return }
        bookIdRef.current = d.bookId
        setBookTitle(detail.title || d.bookTitle || '')
        setMeta(chs)
        stRef.current.meta = chs
        let startIdx = chs.findIndex(c => c.id === d.startChapterId)
        if (startIdx < 0) startIdx = 0
        const txt = await ensureChapter(startIdx)
        setCi(startIdx); setCurContent(txt)
        stRef.current.ci = startIdx; stRef.current.curContent = txt
        cacheRef.current = { ...cacheRef.current }
        setSession(true); setOpen(true)
        setTimeout(() => { if (scrollRef.current) scrollRef.current.scrollTop = 0 }, 60)
      } catch (e) {
        toast('打开预览失败：' + (e.message || e))
      }
    }
    window.addEventListener('novel-reader-open', onOpen)
    return () => window.removeEventListener('novel-reader-open', onOpen)
  }, [session])

  const closeSession = () => {
    tokenRef.current++
    try { window.speechSynthesis?.cancel() } catch (e) {}
    setMode(''); setPaused(false); setSession(false); setOpen(false)
  }

  const collapseToMini = () => {
    setOpen(false)
    if (mode && !paused) {
      toast('已在后台继续，可在右下角悬浮条暂停或继续')
    }
  }

  const changeRate = (v) => {
    setTtsRate(v)
    if (mode === 'tts' && !paused) {
      // 语速即时生效：从当前段重新播报
      tokenRef.current++
      startTts()
    }
  }

  const manualGo = async (nextIdx) => {
    const wasTts = mode === 'tts' && !paused
    if (wasTts) { tokenRef.current++; try { window.speechSynthesis?.cancel() } catch (e) {} }
    setSpeakIdx(0)
    const ok = await goChapter(nextIdx, true)
    if (ok && wasTts) {
      // 等 state 更新后从新集第 0 段播
      setTimeout(() => { startTts() }, 60)
    }
  }

  if (!session) return null
  const chObj = meta[ci] || {}
  const playingNow = mode && !paused

  const controlsBar = (compact) => (
    <div className={compact ? 'nr-mini-btns' : 'nr-ctrl-btns'}>
      <button type="button" className={'nr-btn-main' + (playingNow ? ' active' : '')} onClick={togglePlayPause} title={playingNow ? '暂停' : '继续播放'}>
        {playingNow ? '⏸ 暂停' : '▶ 继续'}
      </button>
      <button type="button" className="nr-btn" disabled={ci <= 0} onClick={() => manualGo(ci - 1)} title="上一集">⏮</button>
      <button type="button" className="nr-btn" disabled={ci >= meta.length - 1} onClick={() => manualGo(ci + 1)} title="下一集">⏭</button>
    </div>
  )

  return (
    <>
      {open && (
        <div className="nr-mask" onClick={(e) => { if (e.target === e.currentTarget) collapseToMini() }}>
          <div className={'nr-shell paper-' + paper}>
            <div className="nr-top">
              <div className="nr-top-l">
                <span className="nr-logo">📖</span>
                <div>
                  <div className="nr-book-t">《{bookTitle}》</div>
                  <div className="nr-sub-t">第 {ci + 1} / {meta.length} 集 · 第 {chObj.num} 集</div>
                </div>
              </div>
              <div className="nr-top-r">
                {mode === 'tts' && !paused && <span className="nr-status-pill">🔊 正在朗读 · 第 {speakIdx + 1} 段</span>}
                {mode === 'scroll' && !paused && <span className="nr-status-pill">📖 自动浏览中</span>}
                {paused && <span className="nr-status-pill muted">⏸ 已暂停</span>}
                <button type="button" className="nr-btn" onClick={collapseToMini} title="收起窗口到右下角，朗读/浏览继续在后台进行">— 收起后台</button>
                <button type="button" className="nr-btn danger-h" onClick={closeSession} title="停止并关闭阅读器">✕</button>
              </div>
            </div>

            <div className="nr-toolbar">
              <div className="nr-tb-group nr-modes">
                <button type="button" className={'nr-tbtn' + (mode === 'tts' && !paused ? ' active' : '')} onClick={startTts} title="有声朗读并自动逐段翻页">🔊 有声朗读</button>
                <button type="button" className={'nr-tbtn' + (mode === 'scroll' && !paused ? ' active' : '')} onClick={startAutoScroll} title="自动滚动浏览，到页底自动翻下一集">📖 自动浏览</button>
              </div>

              {mode === 'tts' ? (
                <>
                  <div className="nr-tb-group">
                    <span className="nr-lb">语速</span>
                    <input type="range" min="0.6" max="2" step="0.05" value={ttsRate} onChange={e => changeRate(Number(e.target.value))} />
                    <span className="nr-val">{ttsRate.toFixed(2)}x</span>
                  </div>
                  <div className="nr-tb-group">
                    <select className="nr-select" value={voiceURI} onChange={e => { setVoiceURI(e.target.value); setTimeout(startTts, 30) }} title="选择朗读音色（使用系统本地语音）">
                      {!voices.length && <option value="">系统默认音色</option>}
                      {voices.map(v => <option key={v.voiceURI} value={v.voiceURI}>{v.lang.startsWith('zh') ? '🇨🇳 ' : ''}{v.name.slice(0, 18)}</option>)}
                    </select>
                  </div>
                </>
              ) : (
                <div className="nr-tb-group">
                  <span className="nr-lb">速度</span>
                  <input type="range" min="0.5" max="8" step="0.5" value={scrollSpd} onChange={e => setScrollSpd(Number(e.target.value))} />
                  <span className="nr-val">{scrollSpd.toFixed(1)}x</span>
                </div>
              )}

              <div className="nr-tb-group nr-right-tools">
                <div className="nr-papers" title="阅读背景">
                  <button type="button" className={'nr-paper-dot p-paper' + (paper === 'paper' ? ' on' : '')} onClick={() => setPaper('paper')} />
                  <button type="button" className={'nr-paper-dot p-dark' + (paper === 'dark' ? ' on' : '')} onClick={() => setPaper('dark')} />
                  <button type="button" className={'nr-paper-dot p-light' + (paper === 'light' ? ' on' : '')} onClick={() => setPaper('light')} />
                </div>
                <button type="button" className="nr-tbtn xs" onClick={() => setFontSize(s => Math.max(15, s - 1))}>A-</button>
                <button type="button" className="nr-tbtn xs" onClick={() => setFontSize(s => Math.min(28, s + 1))}>A+</button>
              </div>
            </div>

            <div className="nr-book-wrap" ref={scrollRef}>
              <div className="nr-page">
                <div className="nr-ch-title">{chObj.title && /第\s*\d+\s*[集章]/.test(chObj.title) ? chObj.title : `第${chObj.num}集${chObj.title ? ' ' + chObj.title : ''}`}</div>
                {loadingCh && <div className="nr-loading">正在翻页…</div>}
                {!loadingCh && paras.length === 0 && <div className="nr-empty-ch">本集还没有正文内容</div>}
                {paras.map((p, i) => (
                  <p key={i} data-pidx={i} style={{ fontSize: fontSize + 'px' }} className={'nr-p' + (mode === 'tts' && speakIdx === i ? ' speaking' : '')}>{p}</p>
                ))}
                <div className="nr-page-foot">
                  <button type="button" className="nr-btn" disabled={ci <= 0} onClick={() => manualGo(ci - 1)}>← 上一集</button>
                  <span>第 {ci + 1} / {meta.length} 集 · 本集共 {curContent.length} 字</span>
                  {ci < meta.length - 1
                    ? <button type="button" className="nr-btn" onClick={() => manualGo(ci + 1)}>下一集 →</button>
                    : <span className="nr-end-tag">（已是最后一集）</span>}
                </div>
              </div>
            </div>
            <div className="nr-bottom-bar">
              <span>切到其他页面朗读/浏览不会中断 · 点「收起后台」最小化到右下角控制条</span>
              {controlsBar(false)}
            </div>
          </div>
        </div>
      )}

      {!open && (
        <div className="nr-mini-bar">
          <div className="nr-mini-info" onClick={() => setOpen(true)} title="点击展开阅读器">
            <span className={'nr-mini-ic' + (playingNow ? ' pulse' : '')}>{mode === 'tts' && playingNow ? '🔊' : (mode === 'scroll' && playingNow ? '📖' : '⏸')}</span>
            <div>
              <div className="nr-mini-t">《{bookTitle}》</div>
              <div className="nr-mini-s">第{chObj.num}集 · {mode === 'tts' && playingNow ? `朗读第 ${speakIdx + 1} 段` : (mode === 'scroll' && playingNow ? '自动浏览中' : '已暂停')}</div>
            </div>
          </div>
          {controlsBar(true)}
          <button type="button" className="nr-btn nr-mini-x" onClick={() => setOpen(true)} title="展开阅读器">⤢</button>
          <button type="button" className="nr-btn nr-mini-x danger-h" onClick={closeSession} title="停止并关闭">✕</button>
        </div>
      )}
    </>
  )
}
