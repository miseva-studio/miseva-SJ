import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { get, post } from '../api.js'
import { toast } from '../ui.js'
import '../musicStudio.css'
import { playTone, previewInstrument } from './musicAudio.js'
import StepCompose from './StepCompose.jsx'
import StepMaster from './StepMaster.jsx'

const STEPS = [
  { title: '灵感作词', sub: 'AI 写词 · 润色 · 押韵改写', icon: '✍️' },
  { title: '曲风配器', sub: '55 种流派 · 唱腔情绪 · 10 种乐器', icon: '🎛️' },
  { title: '作曲编曲', sub: '和弦曲式 · 钢琴卷帘 · 调音台', icon: '🎹' },
  { title: '引擎出歌', sub: 'AI 人声 · SA3配乐/音效 · 编曲', icon: '🎧' },
  { title: '后期剪辑导出', sub: '波形精修 · 混音母带 · 做MV', icon: '🎬' },
]

const fmtDur = (s) => {
  s = Math.max(0, Number(s) || 0)
  const m = Math.floor(s / 60)
  return `${String(m).padStart(2, '0')}:${String(Math.floor(s - m * 60)).padStart(2, '0')}`
}


const VOCAL_OPTIONS = [
  { id: 'f', label: '清亮女声', en: 'female vocal, clear feminine singing voice' },
  { id: 'fa', label: '空灵女声', en: 'ethereal airy female vocal, breathy angelic voice' },
  { id: 'm', label: '深情男声', en: 'male vocal, warm expressive male singing voice' },
  { id: 'mb', label: '磁性低音男声', en: 'deep baritone male vocal, rich resonant low voice' },
  { id: 'duet', label: '男女对唱', en: 'male and female duet vocals, romantic call and response' },
  { id: 'opera', label: '国风戏腔', en: 'chinese opera singing style, dramatic dan role vocals' },
  { id: 'rap', label: '说唱 Rap', en: 'rap vocals, rhythmic hip hop flow' },
  { id: 'choir', label: '合唱圣咏', en: 'choir ensemble vocals, layered angelic harmonies' },
  { id: 'kids', label: '可爱童声', en: 'cute kids children vocal, innocent singing voice' },
]
const MOOD_TAGS = [
  { label: '伤感忧郁', en: 'sad, melancholic, emotional' },
  { label: '热血高燃', en: 'uplifting, anthemic, energetic' },
  { label: '温暖治愈', en: 'warm, healing, comforting' },
  { label: '甜蜜浪漫', en: 'romantic, sweet, dreamy love' },
  { label: '暗黑压迫', en: 'dark, brooding, ominous' },
  { label: '空灵梦幻', en: 'ethereal, atmospheric, spacious reverb' },
  { label: '紧张悬疑', en: 'tense, suspenseful, thriller' },
  { label: '慵懒松弛', en: 'chill, laid-back, relaxed groove' },
  { label: '复古怀旧', en: 'retro, vintage, nostalgic texture' },
  { label: '恢弘史诗', en: 'epic, grand, majestic orchestral' },
]
const INST_TAGS = [
  { label: '竹笛/箫', en: 'dizi bamboo flute, xiao flute' },
  { label: '二胡弦音', en: 'expressive erhu fiddle melody' },
  { label: '琵琶轮指', en: 'pipa chinese lute tremolo' },
  { label: '唢呐高亢', en: 'suona horn brass lead' },
  { label: '马头琴', en: 'morin khuur horsehead fiddle' },
  { label: '电吉他失真', en: 'distorted electric guitar power chords' },
  { label: '铜管号角', en: 'brass fanfare, heroic trumpets' },
  { label: '弦乐断奏', en: 'staccato strings ostinato' },
  { label: '八音盒', en: 'music box celesta chimes' },
  { label: '合成器琶音', en: 'analog synth arpeggio sequence' },
]
const SFX_PRESETS = [
  { label: '🌧️ 雷雨夜雨声', p: 'heavy rain falling on windows and roof at night, distant rolling thunder, raindrops ambience, realistic sound effect' },
  { label: '🌊 海浪沙滩', p: 'ocean waves gently crashing on sandy beach, seagulls in distance, peaceful seaside ambience, realistic sound' },
  { label: '🌲 森林鸟鸣溪流', p: 'morning forest ambience, birds chirping, small stream flowing water, gentle wind through leaves, natural soundscape' },
  { label: '🏙️ 都市街道车流', p: 'busy city street ambience, passing car tires, distant horns, urban crowd murmur, realistic street soundscape' },
  { label: '☕ 咖啡馆人声', p: 'cozy cafe interior ambience, soft chatter of people, coffee machine hiss, ceramic cup clinking, warm room tone' },
  { label: '👠 高跟鞋走廊', p: 'high heels footsteps walking on marble corridor floor, echoing reverb, crisp single footsteps, cinematic foley' },
  { label: '⚔️ 刀剑武侠交锋', p: 'sharp sword clashing metallic impacts, steel blade unsheathing ring, whoosh swings through air, martial arts fight foley' },
  { label: '🔥 篝火噼啪风声', p: 'crackling campfire wood burning, sparks popping, gentle night wind, warm fire ambience loop' },
  { label: '👻 悬疑心跳风声', p: 'ominous deep heartbeat thumps, hollow eerie wind blowing through abandoned room, suspense horror tension ambience' },
  { label: '🤖 科幻机甲启动', p: 'futuristic sci-fi robot power up, servo motors whirring, electronic HUD beeps, hydraulic pistons charging, cinematic sound design' },
  { label: '💥 爆炸冲击波', p: 'massive cinematic explosion boom, debris falling, shockwave sub-bass impact, fire whoosh, action movie sound effect' },
  { label: '🐉 古风集市叫卖', p: 'bustling ancient chinese market ambience, distant vendors calling out, crowd footsteps, wooden carts wheels, lively street atmosphere' },
]

function authFetch(url, opts = {}) {
  const h = { ...(opts.headers || {}) }
  try { const t = localStorage.getItem('miseva_auth_token'); if (t) h['Authorization'] = 'Bearer ' + t } catch (e) {}
  return fetch(url, { credentials: 'same-origin', ...opts, headers: h })
}

export default function MusicStudio({ nav }) {
  const [step, setStep] = useState(0)
  const [hydrated, setHydrated] = useState(false)
  const [overview, setOverview] = useState(null)
  const [arr, setArr] = useState(null)
  const [tracks, setTracks] = useState([])

  // 作词与创作状态
  const [title, setTitle] = useState('')
  const [theme, setTheme] = useState('')
  const [lyrics, setLyrics] = useState('')
  const [language, setLanguage] = useState('中文')
  const [rhymeScheme, setRhymeScheme] = useState('')
  const [genreId, setGenreId] = useState('pop')
  const [tags, setTags] = useState('mandarin pop ballad, emotional piano, lush strings')
  const [instrumental, setInstrumental] = useState(false)
  const [llmProviderId, setLlmProviderId] = useState('')
  const [lyricPreviewMode, setLyricPreviewMode] = useState(false)
  const [snapshots, setSnapshots] = useState([])
  const [lyricBusy, setLyricBusy] = useState('')
  const [autoStyle, setAutoStyle] = useState(true)

  // 出歌与引擎状态
  const [aiSeconds, setAiSeconds] = useState(60)
  const [synthFmt, setSynthFmt] = useState('mp3')
  const [synthName, setSynthName] = useState('')
  const [synthBusy, setSynthBusy] = useState(false)
  const [synthProg, setSynthProg] = useState(0)
  const [aiBusy, setAiBusy] = useState(false)
  const [aiProg, setAiProg] = useState(0)
  const [dlBusy, setDlBusy] = useState(false)
  const [dlProg, setDlProg] = useState(0)
  const [modelTargetRoot, setModelTargetRoot] = useState('')
  const [aceError, setAceError] = useState('')
  const [trackFilter, setTrackFilter] = useState('')
  const [savedTip, setSavedTip] = useState('未编辑 · 输入内容后自动保存草稿')
  const userEditedRef = useRef(false)
  const [titleCands, setTitleCands] = useState([])

  const [genreCat, setGenreCat] = useState('all')
  const [genreQuery, setGenreQuery] = useState('')
  const [localEngines, setLocalEngines] = useState([])
  const [aceSeed, setAceSeed] = useState('')
  const [saSub, setSaSub] = useState('sa3_music')
  const [saPrompt, setSaPrompt] = useState('')
  const [saSeconds, setSaSeconds] = useState(30)
  const [saSeed, setSaSeed] = useState('')
  const [saBusy, setSaBusy] = useState(false)
  const [saProg, setSaProg] = useState(0)
  const [sfxPrompt, setSfxPrompt] = useState('')
  const [sfxSeconds, setSfxSeconds] = useState(8)
  const [sfxSeed, setSfxSeed] = useState('')
  const [sfxBusy, setSfxBusy] = useState(false)
  const [sfxProg, setSfxProg] = useState(0)

  // 共享播放器
  const audioRef = useRef(null)
  const rangeStopRef = useRef(null)
  const [playingInfo, setPlayingInfo] = useState({ id: '', url: '', name: '', playing: false })
  const uploadRef = useRef(null)
  const stepTopRef = useRef(null)

  const genres = overview?.genres || []
  const instruments = overview?.instruments || []
  const progressions = overview?.progressions || []
  const scales = overview?.scales || []
  const curGenre = useMemo(() => genres.find(g => g.id === genreId) || genres[0] || { name: '流行抒情' }, [genres, genreId])
  const engine = overview?.engines?.[0] || null

  const loadTracks = useCallback(async () => {
    try {
      const r = await get('/api/music/tracks')
      setTracks(r.items || [])
    } catch (e) {}
  }, [])

  const loadLocalEngines = useCallback(async () => {
    try {
      const r = await get('/api/music/local-engines')
      if (r && Array.isArray(r.engines)) setLocalEngines(r.engines)
    } catch (e) {}
  }, [])

  const refreshEngine = useCallback(async () => {
    try {
      const r = await get('/api/music/models/status')
      if (r.engine) setOverview(o => o ? { ...o, engines: [r.engine, ...(o.engines || []).slice(1)] } : o)
    } catch (e) {}
    loadLocalEngines()
  }, [loadLocalEngines])

  // 初始化：总览 + 草稿恢复（无草稿则拉取流行曲风初始编曲）
  useEffect(() => {
    let alive = true
    ;(async () => {
      try {
        const ov = await get('/api/music/overview')
        if (!alive) return
        setOverview(ov)
        let restored = false
        try {
          const d = await get('/api/music/draft')
          const draft = d.draft
          if (draft && typeof draft === 'object' && draft.arr && Array.isArray(draft.arr.sections)) {
            setTitle(draft.title || '')
            setTheme(draft.theme || '')
            setLyrics(draft.lyrics || '')
            setLanguage(draft.language || '中文')
            setGenreId(draft.genreId || draft.arr.genre || 'pop')
            setTags(draft.tags || '')
            setInstrumental(!!draft.instrumental)
            setArr(draft.arr)
            restored = true
          }
        } catch (e) {}
        if (!restored) {
          const initG = 'pop'
          const r = await post('/api/music/arrangement/draft', { genre: initG })
          if (!alive) return
          setArr(r.arrangement)
          setTags(r.arrangement.tags || '')
        }
        loadTracks()
        loadLocalEngines()
        setTimeout(() => { if (alive) setHydrated(true) }, 700)
      } catch (e) {
        toast('音乐工作室初始化失败：' + e.message)
        setTimeout(() => { if (alive) setHydrated(true) }, 1200)
      }
    })()
    return () => { alive = false }
  }, [loadTracks, loadLocalEngines])

  // 自动保存草稿（防抖 1.5s）
  useEffect(() => {
    if (!hydrated || !arr) return
    if (!userEditedRef.current) {
      setSavedTip('未编辑 · 输入内容后自动保存草稿')
      return
    }
    setSavedTip('正在编辑…')
    const t = setTimeout(async () => {
      try {
        await post('/api/music/draft', {
          draft: { title, theme, lyrics, language, genreId, tags, instrumental, arr },
        })
        const now = new Date()
        setSavedTip(`✓ 草稿已自动保存 ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}:${String(now.getSeconds()).padStart(2, '0')}`)
      } catch (e) { setSavedTip('草稿暂未保存') }
    }, 1500)
    return () => clearTimeout(t)
  }, [title, theme, lyrics, language, genreId, tags, instrumental, arr, hydrated])

  // 离开页面停止播放
  useEffect(() => {
    return () => {
      try { audioRef.current?.pause() } catch (e) {}
    }
  }, [])

  const playUrl = useCallback((url, name = '', opts = {}) => {
    let a = audioRef.current
    if (!a) {
      a = new Audio()
      audioRef.current = a
      a.addEventListener('play', () => setPlayingInfo(p => ({ ...p, playing: true })))
      a.addEventListener('pause', () => setPlayingInfo(p => ({ ...p, playing: false })))
      a.addEventListener('ended', () => setPlayingInfo(p => ({ ...p, playing: false })))
    }
    if (rangeStopRef.current) {
      a.removeEventListener('timeupdate', rangeStopRef.current)
      rangeStopRef.current = null
    }
    const isSame = playingInfo.url === url
    if (isSame && !opts.startAt && opts.endAt === undefined) {
      if (a.paused) a.play().catch(() => {})
      else a.pause()
      return
    }
    if (!isSame || opts.force) a.src = url
    if (opts.startAt !== undefined || opts.endAt !== undefined) {
      const st = Number(opts.startAt || 0)
      const en = Number(opts.endAt || 0)
      const seekAndPlay = () => { try { a.currentTime = st } catch (e) {} ; a.play().catch(() => {}) }
      if (a.readyState >= 1) seekAndPlay()
      else a.addEventListener('loadedmetadata', seekAndPlay, { once: true })
      if (en > st) {
        const h = () => { if (a.currentTime >= en) { a.pause(); a.removeEventListener('timeupdate', h) } }
        rangeStopRef.current = h
        a.addEventListener('timeupdate', h)
      }
    } else {
      a.play().catch(() => {})
    }
    const matchTrack = tracks.find(t => t.url === url)
    setPlayingInfo({ id: matchTrack ? matchTrack.id : url, url, name: name || url, playing: true })
  }, [tracks, playingInfo.url])

  const pollTask = useCallback(async (tid, onProg) => {
    for (let i = 0; i < 2400; i++) {
      const r = await get('/api/music/tasks/' + encodeURIComponent(tid))
      if (onProg) onProg(r.progress || 0, r)
      if (r.status === 'done') return r
      if (r.status === 'failed') throw new Error(r.error || '任务执行失败')
      await new Promise(res => setTimeout(res, 1300))
    }
    throw new Error('任务等待超时，请稍后刷新曲目库查看结果')
  }, [])

  const goMV = useCallback((assetId) => {
    try { localStorage.setItem('music_to_mv_asset_id', String(assetId)) } catch (e) {}
    if (typeof nav === 'function') nav('mv')
    else window.location.hash = '#/mv'
    toast('已把这首音乐带到 MV 工作室并自动选中，正在打开…')
  }, [nav])

  // ---------------- 作词工具 ----------------
  const pushSnapshot = useCallback((label, textVal) => {
    setSnapshots(ss => [{ label, text: textVal, time: new Date().toLocaleTimeString('zh-CN', { hour12: false }) }, ...ss].slice(0, 18))
  }, [])

  const runLyricsAction = async (action) => {
    if (action !== 'write' && action !== 'tags' && !lyrics.trim()) {
      toast('请先写一段歌词或点「AI 一键写词」生成初稿')
      return
    }
    if (action === 'write' && !theme.trim() && !lyrics.trim()) {
      toast('请在左侧填写歌曲主题或故事灵感（例如：雨夜老街重逢前任）')
      return
    }
    setLyricBusy(action)
    try {
      if (action !== 'tags') pushSnapshot(action === 'write' ? '写词前自动备份' : '修改前备份', lyrics)
      const r = await post('/api/music/lyrics', {
        action,
        text: lyrics,
        theme: theme || title,
        genre: genreId,
        language,
        provider_id: llmProviderId || undefined,
        rhyme_scheme: rhymeScheme,
        extra: instrumental ? 'instrumental' : '',
      })
      if (action === 'tags') {
        const t = String(r.result || '').replace(/["'`]/g, '').replace(/\s*\n\s*/g, ', ')
        setTags(t)
        toast(`已根据歌词提炼曲风 Tags（由 ${r.provider_label} 生成），并同步到第 2 步与出歌引擎`)
      } else if (action === 'title') {
        const cands = String(r.result || '').split('\n').map(s => s.replace(/^[\d一二三四五.、\-\s]+/, '').trim()).filter(Boolean).slice(0, 5)
        setTitleCands(cands.length ? cands : [r.result])
      } else {
        setLyrics(r.result || '')
        toast(`完成 · ${r.provider_label || 'AI 模型'}`)
      }
    } catch (e) { toast('AI 写作失败：' + e.message) }
    setLyricBusy('')
  }

  const insertTagAtCursor = (tag) => {
    const el = document.getElementById('ams-lyric-textarea')
    if (!el) { setLyrics(l => (l ? l + '\n\n' : '') + tag + '\n'); return }
    const s = el.selectionStart ?? lyrics.length
    const e = el.selectionEnd ?? lyrics.length
    const insert = (s > 0 && lyrics[s - 1] !== '\n' ? '\n\n' : '') + tag + '\n'
    const next = lyrics.slice(0, s) + insert + lyrics.slice(e)
    setLyrics(next)
    setTimeout(() => { el.focus(); el.selectionStart = el.selectionEnd = s + insert.length }, 20)
  }

  // ---------------- 曲风与配器联动 ----------------
  const pickGenre = async (g) => {
    setGenreId(g.id)
    setTags(g.tags)
    if (autoStyle) {
      try {
        const r = await post('/api/music/arrangement/draft', { genre: g.id })
        setArr(prev => {
          if (!prev) return r.arrangement
          // 保留段落骨架（段名/小节数），套用新曲风配器、调性、BPM 与和弦，旋律保留并放到同索引段落
          const oldSecs = prev.sections || []
          const newSecs = (r.arrangement.sections || []).map((ns, i) => {
            const keepId = oldSecs[i] ? oldSecs[i].id : ns.id
            return { ...ns, id: keepId, bars: oldSecs[i] ? oldSecs[i].bars : ns.bars, name: oldSecs[i] ? oldSecs[i].name : ns.name }
          })
          return { ...r.arrangement, sections: newSecs, melody: prev.melody || [] }
        })
      } catch (e) {}
      toast(`已切换「${g.name}」并套用推荐 BPM、调式与配器（歌词保持不变）`)
    } else {
      toast(`已选择「${g.name}」风格标签`)
    }
  }

  useEffect(() => {
    const c = localEngines.find(e => e.key === saSub)
    if (c) setSaSeconds(c.default_seconds)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saSub])

  const filteredGenres = useMemo(() => {
    const q = genreQuery.trim().toLowerCase()
    return genres.filter(g => {
      const inCat = q ? true : (genreCat === 'all' || (g.cat || 'pop') === genreCat)
      if (!inCat) return false
      if (!q) return true
      return (String(g.name) + ' ' + String(g.en) + ' ' + String(g.tags || '') + ' ' + String(g.desc || '')).toLowerCase().includes(q)
    })
  }, [genres, genreCat, genreQuery])

  const tagList = (s) => String(s || '').split(',').map(x => x.trim()).filter(Boolean)

  const toggleTagPhrase = (phrase) => {
    const parts = tagList(tags)
    const first = phrase.split(',')[0].trim()
    if (parts.includes(first)) {
      const rest = phrase.split(',').map(x => x.trim())
      setTags(parts.filter(p => !rest.includes(p)).join(', '))
    } else {
      setTags([...parts, ...tagList(phrase)].filter((v, i, a) => a.indexOf(v) === i).join(', '))
    }
  }

  const isTagPhraseOn = (phrase) => {
    const parts = tagList(tags)
    return parts.includes(phrase.split(',')[0].trim())
  }

  const pickVocal = (opt) => {
    const parts = tagList(tags).filter(t => {
      const low = t.toLowerCase()
      return !low.includes('vocal') && !low.includes('singing voice')
    })
    setTags([...parts, ...tagList(opt.en)].join(', '))
    setInstrumental(false)
    toast(`已设置人声唱腔：${opt.label}`)
  }

  const applyProgressionId = async (progId) => {
    try {
      const r = await post('/api/music/arrangement/draft', {
        genre: genreId, progression_id: progId, key: arr.key, scale: arr.scale, bpm: arr.bpm, time_sig: arr.time_sig,
      })
      const ch = r.arrangement.chords || []
      setArr(a => ({ ...a, chords: ch, sections: (a.sections || []).map(s => ({ ...s, chords: ch })) }))
      toast('已套用经典和弦进行')
    } catch (e) { toast(e.message) }
  }

  const applyKeyScaleBpm = () => {
    if (!arr) return
    const k = arr.key, sc = arr.scale
    // 调性变化时更新和弦名（根据当前级数重新走经典进行）
    ;(async () => {
      try {
        const curProg = curGenre?.prog || 'p4536251'
        const r = await post('/api/music/arrangement/draft', { genre: genreId, progression_id: curProg, key: k, scale: sc, bpm: arr.bpm, time_sig: arr.time_sig })
        const ch = r.arrangement.chords || arr.chords
        setArr(a => ({ ...a, chords: ch, sections: (a.sections || []).map(s => ({ ...s, chords: ch })) }))
        toast('已更新调式与和弦走向（可在第 3 步调整）')
      } catch (e) { toast(e.message) }
    })()
  }

  // ---------------- 合成 / 整曲 / 模型下载 ----------------
  const doSynth = async (openStep4 = false) => {
    if (!arr) { toast('编曲尚未就绪，请稍候'); return }
    if (openStep4) setStep(3)
    setSynthBusy(true)
    setSynthProg(3)
    try {
      const nm = (synthName || '').trim() || (title ? `${title}_编曲版` : `${curGenre?.name || '乐理'}编曲_${new Date().toTimeString().slice(0, 5).replace(':', '')}`)
      const r = await post('/api/music/synth', { name: nm, arrangement: arr, format: synthFmt })
      const res = await pollTask(r.task_id, (p) => setSynthProg(Math.max(3, p)))
      await loadTracks()
      if (res.audio) {
        playUrl(res.audio.url, res.audio.name)
        setPlayingInfo({ id: res.audio.id, url: res.audio.url, name: res.audio.name, playing: true })
      }
      toast('🎵 编曲合成完成！已加入下方曲目库并自动播放')
    } catch (e) { toast('合成失败：' + e.message) }
    setSynthBusy(false)
  }

  const doAISong = async () => {
    setAceError('')
    if (!instrumental && !lyrics.trim()) { setAceError('请先在第 1 步准备歌词，或打开「纯音乐（无人声）」开关'); return }
    setAiBusy(true); setAiProg(2)
    try {
      const keyScale = `${arr?.key || 'A'} ${String(arr?.scale || '').includes('minor') ? 'minor' : 'major'}`
      const langCode = ({ 中文: 'zh', 粤语: 'zh', 英文: 'en', 日文: 'ja', 日语: 'ja', 韩语: 'ko', 西班牙语: 'es' })[language] || 'zh'
      const r = await post('/api/music/ai-song', {
        name: title || 'AI 原创歌曲', lyrics, tags: tags || curGenre?.tags || 'pop', seconds: aiSeconds,
        bpm: arr?.bpm || 92, key_scale: keyScale, language: langCode, instrumental,
        seed: aceSeed.trim() !== '' && !Number.isNaN(Number(aceSeed)) ? Math.abs(Math.floor(Number(aceSeed))) : undefined,
      })
      const res = await pollTask(r.task_id, (p) => setAiProg(Math.max(2, p)))
      await loadTracks()
      if (res.audio) playUrl(res.audio.url, res.audio.name)
      toast('🎉 AI 整曲已生成完成！')
    } catch (e) {
      setAceError(e.message)
      toast('AI 生成未完成：' + e.message.slice(0, 60))
    }
    setAiBusy(false)
  }

  const doLocalAudio = async (kind) => {
    const isSfx = kind === 'sfx'
    if (isSfx && !sfxPrompt.trim()) { toast('请先点选上方音效场景预设，或输入你想生成的音效描述'); return }
    const ekey = isSfx ? 'sa3_sfx' : saSub
    const promptText = isSfx ? sfxPrompt.trim() : (saPrompt.trim() || tags || curGenre?.tags || 'cinematic instrumental music')
    const sec = isSfx ? sfxSeconds : saSeconds
    const sdTxt = (isSfx ? sfxSeed : saSeed).trim()
    const sd = sdTxt !== '' && !Number.isNaN(Number(sdTxt)) ? Math.abs(Math.floor(Number(sdTxt))) : undefined
    const nm = isSfx
      ? `音效_${sfxPrompt.trim().replace(/\s+/g, ' ').slice(0, 14)}`
      : (title ? `${title}_${ekey === 'sa3_medium' ? '长配乐' : '配乐'}` : `${curGenre?.name || '纯音乐'}配乐_${sec}s`)
    if (isSfx) { setSfxBusy(true); setSfxProg(3) } else { setSaBusy(true); setSaProg(3) }
    try {
      const r = await post('/api/music/local-audio', { engine: ekey, prompt: promptText, seconds: sec, seed: sd, name: nm })
      const res = await pollTask(r.task_id, (p) => isSfx ? setSfxProg(Math.max(3, p)) : setSaProg(Math.max(3, p)))
      await loadTracks()
      if (res.audio) playUrl(res.audio.url, res.audio.name)
      toast(isSfx ? '🔊 音效已生成完成，加入下方曲目库！' : '🎵 AI 纯音乐配乐已生成完成！')
    } catch (e) {
      toast('生成失败：' + e.message.slice(0, 80))
    } finally {
      if (isSfx) setSfxBusy(false)
      else setSaBusy(false)
    }
  }

  const doDownloadModels = async () => {
    setAceError('')
    const info = engine?.download || {}
    const rootTxt = modelTargetRoot.trim() ? `\n\n模型将下载到外部目录：${modelTargetRoot.trim()}\n（系统会自动软链接到 ComfyUI 模型目录）` : '\n\n模型将直接下载到默认 ComfyUI 模型目录（请确认该目录所在磁盘空间充足）'
    if (!window.confirm(`即将下载 ACE-Step 1.5 全部 4 个模型权重（共约 ${engine?.total_size_gb || 10} GB，走国内镜像）。${rootTxt}\n\n确认现在开始下载吗？`)) return
    setDlBusy(true); setDlProg(0)
    try {
      const r = await post('/api/music/models/download', { target_root: modelTargetRoot.trim() || undefined })
      await pollTask(r.task_id, (p) => setDlProg(p))
      toast('🎉 模型权重下载安装完成！ACE-Step 引擎现在可以出歌了')
      await refreshEngine()
    } catch (e) {
      setAceError(e.message)
    }
    setDlBusy(false)
  }

  const doUploadFile = async (file) => {
    if (!file) return
    const fd = new FormData()
    fd.append('file', file)
    fd.append('name', file.name.replace(/\.[^.]+$/, ''))
    try {
      toast('正在上传并解析音频…')
      const r = await authFetch('/api/music/upload', { method: 'POST', body: fd }).then(async res => {
        const j = await res.json().catch(() => ({}))
        if (!res.ok) throw new Error(j.detail || '上传失败')
        return j
      })
      await loadTracks()
      if (r.asset) { playUrl(r.asset.url, r.asset.name); toast('已导入音轨：' + r.asset.name) }
    } catch (e) { toast('上传失败：' + e.message) }
  }

  // 后期接口封装（供 StepMaster 调用）
  const runEditAndWait = async (body) => {
    const r = await post('/api/music/edit', body)
    const res = await pollTask(r.task_id)
    await loadTracks()
    return res.audio
  }
  const runMixAndWait = async (body) => {
    const r = await post('/api/music/mixdown', body)
    const res = await pollTask(r.task_id)
    await loadTracks()
    return res.audio
  }

  const stepOk = [
    lyrics.trim().length > 0,
    !!genreId && !!arr,
    !!(arr && arr.melody && arr.melody.length > 0),
    tracks.length > 0,
    false,
  ]

  const filteredTracks = useMemo(() => {
    if (!trackFilter) return tracks
    return tracks.filter(t => t.source === trackFilter)
  }, [tracks, trackFilter])

  const sourceLabel = (s) => ({ synth: '本机编曲', ai: 'AI 整曲', sfx: 'AI 音效', edit: '后期精修', mix: '多轨混音', upload: '上传音频', library: '曲库音频' }[s] || s || '音频')

  return (
    <div className="ams-root" onChangeCapture={() => { userEditedRef.current = true }}>
      {/* 顶部 */}
      <div className="ams-topbar">
        <div className="ams-brand">
          <div className="ams-brand-ic">🎼</div>
          <div>
            <h1>AI 音乐工作室</h1>
            <p>作词写歌 · 作曲编曲 · AI 演唱 · 混音母带 —— 一个人的全能音乐厂牌</p>
          </div>
        </div>
        <div className="ams-top-right">
          <span className="ams-save-pill">{savedTip}</span>
          <button type="button" className="ams-btn ams-btn-sm" onClick={() => uploadRef.current?.click()}>📁 导入本地音乐</button>
          <input ref={uploadRef} type="file" accept="audio/*,.mp3,.wav,.flac,.m4a,.ogg" style={{ display: 'none' }} onChange={e => { doUploadFile(e.target.files?.[0]); e.target.value = '' }} />
          {playingInfo.name ? (
            <div className="ams-mini-player">
              <button type="button" className="ams-mini-play-btn" onClick={() => playUrl(playingInfo.url, playingInfo.name)}>{playingInfo.playing ? '⏸' : '▶'}</button>
              <span className="ams-mini-name" title={playingInfo.name}>{playingInfo.name}</span>
            </div>
          ) : (
            <span className="ams-badge ams-badge-green">● 本机编曲引擎在线</span>
          )}
        </div>
      </div>

      {/* 步骤条 */}
      <div className="ams-stepper" ref={stepTopRef}>
        {STEPS.map((s, i) => (
          <button key={s.title} type="button" className={'ams-step-btn' + (step === i ? ' active' : '')} onClick={() => setStep(i)}>
            <div className="ams-step-num">{step === i ? '▶' : i + 1}</div>
            <div style={{ minWidth: 0 }}>
              <div className="ams-step-tt">{s.title}{stepOk[i] && <span className="ams-dot-ok" title="已完成基础准备" />}</div>
              <div className="ams-step-sub">{s.sub}</div>
            </div>
          </button>
        ))}
      </div>

      {/* 主舞台（每次只渲染当前步骤） */}
      <div className="ams-stage">
        {step === 0 && (
          <div>
            <div className="ams-stage-head">
              <div>
                <div className="ams-stage-title">✍️ 第一步 · AI 作词与歌词工坊</div>
                <div className="ams-stage-desc">本机写作大模型直接作词润色，无需配置外部接口；所有 AI 修改前自动备份，改坏可一键回滚。</div>
              </div>
              <div className="ams-row">
                <button type="button" className={'ams-btn ams-btn-sm' + (lyricPreviewMode ? ' ams-pill on' : '')} onClick={() => setLyricPreviewMode(v => !v)}>
                  {lyricPreviewMode ? '✏️ 返回编辑' : '👁 歌词海报预览'}
                </button>
              </div>
            </div>

            <div className="ams-lyric-layout">
              {/* 左栏设定 */}
              <div className="ams-card">
                <div className="ams-card-tt"><span>歌曲灵感设定</span></div>
                <div className="ams-label">歌名</div>
                <div className="ams-row" style={{ flexWrap: 'nowrap' }}>
                  <input type="text" value={title} placeholder="给这首歌起个名字" style={{ flex: 1, minWidth: 0 }} onChange={e => setTitle(e.target.value)} />
                  <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy} onClick={() => runLyricsAction('title')}>AI 起名</button>
                </div>
                {titleCands.length > 0 && (
                  <div className="ams-pill-group mt6">
                    {titleCands.map(t => <button key={t} type="button" className="ams-tag-chip" onClick={() => { setTitle(t); setTitleCands([]); toast('歌名已更新：' + t) }}>{t}</button>)}
                  </div>
                )}
                <div className="ams-label">主题 / 故事画面 / 情绪关键词</div>
                <textarea rows={4} style={{ width: '100%' }} value={theme} placeholder="例如：雨夜的江南老街，灯影摇晃，和多年未见的故人擦肩而过，唱出克制的遗憾与释然" onChange={e => setTheme(e.target.value)} />
                <div className="ams-label">灵感意象一键加入：</div>
                <div className="ams-pill-group">
                  {['月光老街', '江湖侠义', '青春遗憾', '海边晚风', '霓虹雨夜', '热血追梦', '宿命重逢', '温柔陪伴'].map(w => (
                    <button key={w} type="button" className="ams-tag-chip" onClick={() => setTheme(t => (t ? t + '，' : '') + w)}>{w}</button>
                  ))}
                </div>
                <div className="ams-label">歌词语言</div>
                <div className="ams-pill-group">
                  {['中文', '英文', '日文', '粤语', '韩语', '西班牙语'].map(l => <button key={l} type="button" className={'ams-pill' + (language === l ? ' on' : '')} onClick={() => setLanguage(l)}>{l}</button>)}
                </div>
                <div className="ams-label">音乐曲风（与第 2 步同步）</div>
                <select value={genreId} style={{ width: '100%' }} onChange={e => {
                  const g = genres.find(x => x.id === e.target.value)
                  if (g) pickGenre(g)
                }}>
                  {genres.map(g => <option key={g.id} value={g.id}>{g.icon} {g.name}（{g.en}）</option>)}
                </select>
                <div className="ams-label">押韵偏好（可留空由 AI 自选）</div>
                <input type="text" value={rhymeScheme} placeholder="如：ang（江阳辙）/ an / ou" style={{ width: '100%' }} onChange={e => setRhymeScheme(e.target.value)} />
                <div className="ams-label">写作模型</div>
                <select value={llmProviderId} style={{ width: '100%' }} onChange={e => setLlmProviderId(e.target.value)}>
                  <option value="">自动优先本机写作模型</option>
                  {(overview?.llms || []).map((l, i) => <option key={i} value={l.provider_id}>{l.label}</option>)}
                </select>
                <button type="button" className="ams-btn ams-btn-pri mt12" style={{ width: '100%', justifyContent: 'center', padding: 11 }} disabled={!!lyricBusy} onClick={() => runLyricsAction('write')}>
                  {lyricBusy === 'write' ? '✨ AI 正在构思与押韵…' : '✨ AI 一键写完整歌词'}
                </button>
                <div className="ams-hint mt8" style={{ fontSize: 11 }}>自动生成分段标签（[Verse] [Chorus] 等），这些标签在后续 AI 演唱引擎里能帮助区分主歌与副歌。</div>
              </div>

              {/* 中栏编辑台 */}
              <div className="ams-card">
                <div className="ams-row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                  <div className="ams-row">
                    <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy} onClick={() => runLyricsAction('polish')}>💎 AI 润色</button>
                    <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy} onClick={() => runLyricsAction('rhyme')}>🎯 加强押韵</button>
                    <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy} onClick={() => runLyricsAction('expand')}>➕ 扩写补全</button>
                    <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy} onClick={() => runLyricsAction('guofeng')}>🏮 改国风</button>
                    <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy} onClick={() => runLyricsAction('rap')}>🎤 改说唱</button>
                    <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy} onClick={() => runLyricsAction('translate_en')}>🌐 译英文</button>
                  </div>
                  <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy || !lyrics.trim()} onClick={() => runLyricsAction('tags')} title="用 AI 把当前歌词提炼为英文曲风提示词">
                    {lyricBusy === 'tags' ? '提炼中…' : '🏷️ 按歌词生成曲风 Tags'}
                  </button>
                </div>
                <div className="ams-pill-group" style={{ marginBottom: 8 }}>
                  <span className="ams-hint" style={{ fontSize: 11 }}>插入结构标签：</span>
                  {['[Intro]', '[Verse 1]', '[Pre-Chorus]', '[Chorus]', '[Verse 2]', '[Bridge]', '[Final Chorus]', '[Outro]', '[Rap]'].map(t => (
                    <button key={t} type="button" className="ams-pill" onClick={() => insertTagAtCursor(t)}>{t}</button>
                  ))}
                </div>
                {lyricPreviewMode ? (
                  <div className="ams-lyric-preview">
                    <div style={{ textAlign: 'center', fontSize: 20, fontWeight: 800, letterSpacing: 2, marginBottom: 12 }}>{title || '未命名歌曲'}</div>
                    {lyrics.split('\n').map((ln, i) => {
                      const tr = ln.trim()
                      if (!tr) return <div key={i} style={{ height: 8 }} />
                      if (tr.startsWith('[')) return <div key={i} className="lp-tag">{tr}</div>
                      const isChorus = lyrics.slice(0, lyrics.indexOf(ln) >= 0 ? lyrics.indexOf(ln) : 0).lastIndexOf('[Chorus') > lyrics.slice(0, lyrics.indexOf(ln) >= 0 ? lyrics.indexOf(ln) : 0).lastIndexOf('[Verse')
                      return <div key={i} className={'lp-line' + (isChorus ? ' lp-chorus' : '')}>{tr}</div>
                    })}
                  </div>
                ) : (
                  <textarea id="ams-lyric-textarea" className="ams-lyric-editor" value={lyrics} placeholder="在这里输入或粘贴你的歌词……&#10;也可以左侧填主题后点「✨ AI 一键写完整歌词」。&#10;&#10;[Verse 1]&#10;…&#10;&#10;[Chorus]&#10;…" onChange={e => setLyrics(e.target.value)} />
                )}
                <div className="ams-spread mt8">
                  <span className="ams-hint">正文 {lyrics.replace(/\[[^\]]*\]/g, '').replace(/\s/g, '').length} 字 · {lyrics.split('\n').filter(l => l.trim()).length} 行</span>
                  <div className="ams-row">
                    {lyrics && <button type="button" className="ams-btn ams-btn-sm ams-btn-danger" onClick={() => { pushSnapshot('清空歌词前备份', lyrics); setLyrics('') }}>清空</button>}
                    <button type="button" className="ams-btn ams-btn-sm ams-btn-pri" onClick={() => setStep(1)}>下一步：曲风与乐器 →</button>
                  </div>
                </div>
              </div>

              {/* 右栏快照与统计 */}
              <div className="ams-card ams-lyric-snap-col">
                <div className="ams-card-tt"><span>⏪ 历史版本与回滚</span></div>
                <div className="ams-hint" style={{ fontSize: 11, marginBottom: 8 }}>每次 AI 改写或清空前都会自动存档，改不满意一键恢复。</div>
                <div className="ams-snap-list">
                  {snapshots.length === 0 && <div className="ams-hint">暂无历史快照</div>}
                  {snapshots.map((s, i) => (
                    <div key={i} className="ams-snap-item">
                      <div className="ams-spread">
                        <b style={{ fontSize: 11.5 }}>{s.label}</b>
                        <span style={{ color: 'var(--ams-muted)', fontSize: 10 }}>{s.time}</span>
                      </div>
                      <div style={{ color: 'var(--ams-muted)', fontSize: 11, marginTop: 3, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{(s.text || '（空歌词）').slice(0, 30)}</div>
                      <button type="button" className="ams-btn ams-btn-sm mt6" style={{ width: '100%', justifyContent: 'center' }} onClick={() => { pushSnapshot('恢复前备份', lyrics); setLyrics(s.text); toast('已恢复所选版本') }}>恢复这一版</button>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}

        {step === 1 && arr && (
          <div>
            <div className="ams-stage-head">
              <div>
                <div className="ams-stage-title">🎛️ 第二步 · 曲风流派与乐器配器</div>
                <div className="ams-stage-desc">选曲风、挑乐器、定调式与速度。点击乐器卡右上角喇叭可立即试听音色。</div>
              </div>
              <label className="ams-row ams-hint" style={{ cursor: 'pointer' }}>
                <input type="checkbox" checked={autoStyle} onChange={e => setAutoStyle(e.target.checked)} />
                切换曲风时自动套用该流派推荐 BPM / 调式 / 配器（不改动歌词）
              </label>
            </div>

            {/* 曲风分类筛选与搜索 */}
            <div className="ams-card" style={{ marginBottom: 12, padding: '10px 14px' }}>
              <div className="ams-row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
                <div className="ams-pill-group">
                  {(overview?.genre_categories || [{ id: 'all', name: '全部曲风' }]).map(c => (
                    <button key={c.id} type="button" className={'ams-pill' + (genreCat === c.id ? ' on' : '')} onClick={() => setGenreCat(c.id)}>
                      {c.name}{c.id !== 'all' && <span style={{ opacity: 0.65, marginLeft: 4, fontSize: 11 }}>{genres.filter(g => (g.cat || 'pop') === c.id).length}</span>}
                    </button>
                  ))}
                </div>
                <div className="ams-row" style={{ flexWrap: 'nowrap', gap: 8 }}>
                  <input type="text" value={genreQuery} onChange={e => setGenreQuery(e.target.value)} placeholder="🔍 搜索曲风 / 乐器 / 情绪（如 唢呐、悬疑、lofi）" style={{ width: 260 }} />
                  {(genreQuery || genreCat !== 'all') && (
                    <button type="button" className="ams-btn ams-btn-sm" onClick={() => { setGenreQuery(''); setGenreCat('all') }}>重置</button>
                  )}
                </div>
              </div>
              <div className="ams-hint mt8" style={{ fontSize: 11.5 }}>{genreQuery.trim() ? `正在全部 ${genres.length} 种曲风中全局搜索「${genreQuery.trim()}」，找到 ${filteredGenres.length} 个匹配` : `共 ${genres.length} 种曲风流派 · 当前显示 ${filteredGenres.length} 种；切换曲风会自动带入推荐标签与编曲基因`}</div>
            </div>

            <div className="ams-genre-grid">
              {filteredGenres.map(g => (
                <button key={g.id} type="button" className={'ams-genre-card' + (g.id === genreId ? ' on' : '')} style={{ '--gc': g.color }} onClick={() => pickGenre(g)}>
                  {g.id === genreId && <span style={{ position: 'absolute', right: 8, top: 8, color: g.color, fontWeight: 900 }}>✓</span>}
                  <div className="ams-gc-head">
                    <div className="ams-gc-icon" style={{ background: `linear-gradient(135deg, ${g.color}33, transparent)` }}>{g.icon}</div>
                    <div>
                      <div className="ams-gc-name">{g.name}</div>
                      <div className="ams-gc-en">{g.en}</div>
                    </div>
                  </div>
                  <div className="ams-gc-meta mt6">{g.desc}</div>
                  <div className="ams-row mt6" style={{ gap: 5 }}>
                    <span className="ams-badge" style={{ fontSize: 10, padding: '1px 6px' }}>{g.bpm} BPM</span>
                    <span className="ams-hint" style={{ fontSize: 10 }}>{g.key} · {String(g.scale).includes('pent') ? '五声调式' : String(g.scale).includes('minor') ? '小调' : '大调'}</span>
                  </div>
                </button>
              ))}
            </div>

            <div className="ams-grid-3 mt12" style={{ gridTemplateColumns: '300px minmax(0, 1.6fr) minmax(0, 1.1fr)' }}>
              <div className="ams-card">
                <div className="ams-card-tt">🎵 音乐基因参数</div>
                <div className="ams-label">当前速度 BPM：<b style={{ color: '#22d3ee', fontSize: 15 }}>{arr.bpm}</b></div>
                <input type="range" min="50" max="190" value={arr.bpm} style={{ width: '100%' }} onChange={e => setArr(a => ({ ...a, bpm: Number(e.target.value) }))} />
                <div className="ams-label">调性（主音）</div>
                <div className="ams-pill-group">
                  {(overview?.note_names || ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']).map(n => (
                    <button key={n} type="button" className={'ams-pill' + (arr.key === n ? ' on' : '')} onClick={() => setArr(a => ({ ...a, key: n }))}>{n}</button>
                  ))}
                </div>
                <div className="ams-label">调式音阶</div>
                <select value={arr.scale} style={{ width: '100%' }} onChange={e => setArr(a => ({ ...a, scale: e.target.value }))}>
                  {scales.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
                <div className="ams-label">拍号</div>
                <div className="ams-pill-group">
                  {[4, 3, 6].map(ts => <button key={ts} type="button" className={'ams-pill' + (arr.time_sig === ts ? ' on' : '')} onClick={() => setArr(a => ({ ...a, time_sig: ts }))}>{ts}/{ts === 6 ? '8' : '4'}</button>)}
                </div>
                <button type="button" className="ams-btn mt12" style={{ width: '100%', justifyContent: 'center' }} onClick={applyKeyScaleBpm}>把调性/调式应用到和弦进行</button>
              </div>

              <div className="ams-card">
                <div className="ams-card-tt"><span>🎻 乐器配器架（勾选加入默认编曲配器，🔊 立即试听）</span></div>
                <div className="ams-inst-grid">
                  {instruments.map(inst => {
                    const on = (arr.sections || []).some(s => (s.tracks || []).includes(inst.id)) || arr.melody_inst === inst.id
                    return (
                      <div key={inst.id} role="button" tabIndex={0} className={'ams-inst-card' + (on ? ' on' : '')} style={{ '--ic': inst.color, cursor: 'pointer' }}
                        title={inst.desc}
                        onClick={() => {
                          setArr(a => ({
                            ...a,
                            sections: (a.sections || []).map(s => {
                              const cur = s.tracks || []
                              const has = cur.includes(inst.id)
                              return { ...s, tracks: has ? cur.filter(x => x !== inst.id) : [...cur, inst.id] }
                            }),
                          }))
                        }}>
                        <button type="button" className="ams-inst-play" title="试听音色" onClick={e => { e.stopPropagation(); previewInstrument(inst.id) }}>🔊</button>
                        <div style={{ fontSize: 22 }}>{inst.icon}</div>
                        <div style={{ fontWeight: 700, marginTop: 4 }}>{inst.name}</div>
                        <div className="ams-hint" style={{ fontSize: 10.5, marginTop: 2, height: 28, overflow: 'hidden' }}>{inst.desc}</div>
                      </div>
                    )
                  })}
                </div>
                <div className="ams-spread mt10">
                  <div className="ams-row">
                    <span className="ams-hint">主奏旋律乐器（演奏钢琴卷帘里的旋律）：</span>
                    <select value={arr.melody_inst || 'piano'} onChange={e => setArr(a => ({ ...a, melody_inst: e.target.value }))}>
                      {instruments.filter(i => i.id !== 'drums' && i.id !== 'bass').map(i => <option key={i.id} value={i.id}>{i.icon} {i.name}</option>)}
                    </select>
                  </div>
                  <button type="button" className="ams-btn ams-btn-sm" onClick={() => {
                    // 用当前选中的乐器集合重新生成默认段落配器
                    const chosen = instruments.filter(i => {
                      return (arr.sections || []).some(s => (s.tracks || []).includes(i.id))
                    }).map(i => i.id)
                    post('/api/music/arrangement/draft', { genre: genreId, instruments: chosen, key: arr.key, scale: arr.scale, bpm: arr.bpm }).then(r => {
                      setArr(a => ({ ...r.arrangement, sections: r.arrangement.sections.map((ns, idx) => ({ ...ns, id: a.sections[idx]?.id || ns.id })) }))
                      toast('已按当前勾选的乐器更新各段落配器（旋律已保留并需可重新谱写）')
                    }).catch(e => toast(e.message))
                  }}>重排各段配器织体</button>
                </div>
              </div>

              <div className="ams-card">
                <div className="ams-card-tt">🏷️ AI 大模型曲风标签（Tags）</div>
                <div className="ams-hint" style={{ fontSize: 11.5, marginBottom: 8 }}>英文逗号分隔，用于 ACE-Step 等 AI 模型精准控制曲风、乐器与人声类型。</div>
                <textarea rows={4} style={{ width: '100%' }} value={tags} onChange={e => setTags(e.target.value)} />

                <div className="ams-label mt12">🎤 人声唱腔一键设定（切换时自动替换其他人声词）</div>
                <div className="ams-pill-group">
                  {VOCAL_OPTIONS.map(v => (
                    <button key={v.id} type="button" className={'ams-pill' + (isTagPhraseOn(v.en) ? ' on' : '')} disabled={instrumental} title={instrumental ? '纯音乐模式下无需人声标签' : '点击替换当前人声类型'} onClick={() => pickVocal(v)}>{v.label}</button>
                  ))}
                </div>
                <div className="ams-label mt12">✨ 情绪氛围标签（点击叠加 / 再次点击移除）</div>
                <div className="ams-pill-group">
                  {MOOD_TAGS.map(m => (
                    <button key={m.label} type="button" className={'ams-pill' + (isTagPhraseOn(m.en) ? ' on' : '')} onClick={() => toggleTagPhrase(m.en)}>{m.label}</button>
                  ))}
                </div>
                <div className="ams-label mt12">🎻 特色乐器 / 织体补充（点击叠加）</div>
                <div className="ams-pill-group">
                  {INST_TAGS.map(m => (
                    <button key={m.label} type="button" className={'ams-pill' + (isTagPhraseOn(m.en) ? ' on' : '')} onClick={() => toggleTagPhrase(m.en)}>{m.label}</button>
                  ))}
                </div>
                <div className="ams-row mt10">
                  <button type="button" className="ams-btn ams-btn-sm" disabled={!!lyricBusy || (!lyrics.trim() && !theme.trim())} onClick={() => runLyricsAction('tags')}>✨ AI 按歌词提炼 Tags</button>
                  <button type="button" className="ams-btn ams-btn-sm" onClick={() => { if (curGenre?.tags) { setTags(curGenre.tags); toast('已恢复当前曲风推荐 Tags') } }}>恢复推荐</button>
                </div>
                <div className="ams-label mt12">演唱方式</div>
                <div className="ams-pill-group">
                  <button type="button" className={'ams-pill' + (!instrumental ? ' on' : '')} onClick={() => setInstrumental(false)}>🎤 人声演唱（唱歌词）</button>
                  <button type="button" className={'ams-pill' + (instrumental ? ' on' : '')} onClick={() => setInstrumental(true)}>🎼 纯音乐配乐（无人声）</button>
                </div>
                <div className="ams-row mt12">
                  <button type="button" className="ams-btn ams-btn-sm" onClick={() => setStep(0)}>← 去写歌词</button>
                  <button type="button" className="ams-btn ams-btn-sm ams-btn-pri" onClick={() => setStep(2)}>下一步：自己作曲编曲 →</button>
                </div>
              </div>
            </div>
          </div>
        )}

        {step === 2 && arr && (
          <StepCompose
            arr={arr}
            setArr={setArr}
            instruments={instruments}
            progressions={progressions}
            chordPresetsGen={applyProgressionId}
            onReloadArrangement={applyProgressionId}
            onOpenSynthAndPlay={() => doSynth(true)}
          />
        )}

        {step === 3 && arr && (
          <div>
            <div className="ams-stage-head">
              <div>
                <div className="ams-stage-title">🎧 第四步 · 引擎出歌与作品曲目库</div>
                <div className="ams-stage-desc">四路引擎自由选：本机编曲秒出伴奏 · ACE-Step 人声唱词 · SA3 纯音乐配乐 · SA3 音效环境音，覆盖从歌曲到后期拟音全部需求。</div>
              </div>
              <button type="button" className="ams-btn ams-btn-sm" onClick={() => { refreshEngine(); loadTracks() }}>🔄 刷新引擎与曲库状态</button>
            </div>

            <div className="ams-grid-2">
              {/* 本机合成引擎（放左边第一视觉，开箱即用） */}
              <div className="ams-card ams-engine-card ams-engine-local">
                <div className="ams-spread">
                  <div style={{ fontWeight: 800, fontSize: 15 }}>🎹 本机乐理编曲引擎 · 立即可用</div>
                  <span className="ams-badge ams-badge-green">● 就绪 · 零下载</span>
                </div>
                <div className="ams-hint mt6">根据第 2~3 步的调式、和弦、段落与钢琴卷帘旋律，多乐器实时合成完整编曲音频，离线免费、几秒出歌。</div>
                <div className="ams-pill-group mt10">
                  <span className="ams-badge">{curGenre?.name || '流行'}</span>
                  <span className="ams-badge">{arr.bpm} BPM</span>
                  <span className="ams-badge">{(arr.sections || []).length} 个段落</span>
                  <span className="ams-badge">旋律 {(arr.melody || []).length} 音符</span>
                </div>
                <div className="ams-label mt12">导出曲名与格式</div>
                <div className="ams-row" style={{ flexWrap: 'nowrap' }}>
                  <input type="text" value={synthName} placeholder={title ? `${title}_编曲版` : '输入这首编曲的名字'} style={{ flex: 1, minWidth: 0 }} onChange={e => setSynthName(e.target.value)} />
                  <select value={synthFmt} onChange={e => setSynthFmt(e.target.value)}>
                    <option value="mp3">MP3 320k</option>
                    <option value="wav">WAV 无损</option>
                  </select>
                </div>
                <button type="button" className="ams-btn ams-btn-pri mt12" style={{ width: '100%', justifyContent: 'center', padding: 12, fontSize: 14 }} disabled={synthBusy} onClick={() => doSynth(false)}>
                  {synthBusy ? `🎹 正在多轨合成渲染… ${synthProg}%` : '🎵 立即合成完整编曲'}
                </button>
                {synthBusy && <div className="ams-prog-bar"><div className="ams-prog-in" style={{ width: synthProg + '%' }} /></div>}
                <div className="ams-hint mt8" style={{ fontSize: 11 }}>提示：合成出的伴奏可去第 5 步做变速/移调/混响母带，也可以直接一键送去 MV 工作室卡点做 MV。</div>
              </div>

              {/* AI 人声大模型引擎 */}
              <div className="ams-card ams-engine-card ams-engine-ai">
                <div className="ams-spread">
                  <div style={{ fontWeight: 800, fontSize: 15 }}>🎙️ AI 人声整曲引擎 · ACE-Step 1.5</div>
                  {engine?.runnable ? <span className="ams-badge ams-badge-green">● 已就绪 · 可生成</span> : <span className="ams-badge ams-badge-amber">○ 待安装模型权重</span>}
                </div>
                <div className="ams-hint mt6">把第 1 步写好的歌词真正唱出来（支持中/英/日/韩/西语等多语种），曲风、人声唱腔与情绪标签由上方 Tags 驱动；也可生成纯音乐配乐。</div>

                <div className="ams-row mt10" style={{ justifyContent: 'space-between' }}>
                  <label className="ams-row ams-hint" style={{ cursor: 'pointer' }}>
                    <input type="checkbox" checked={instrumental} onChange={e => setInstrumental(e.target.checked)} /> 纯音乐模式（不唱词）
                  </label>
                  <div className="ams-row">
                    <span className="ams-hint">时长 <b style={{ color: '#22d3ee' }}>{aiSeconds}s</b></span>
                    <input type="range" min={engine?.duration_min || 10} max={engine?.duration_max || 240} step="5" value={aiSeconds} onChange={e => setAiSeconds(Number(e.target.value))} style={{ width: 120 }} />
                  </div>
                </div>

                <div className="ams-row mt10" style={{ justifyContent: 'space-between' }}>
                  <span className="ams-hint">随机种子 Seed（固定可复现旋律，留空随机）：</span>
                  <input type="number" min="0" placeholder="随机" value={aceSeed} onChange={e => setAceSeed(e.target.value)} style={{ width: 110 }} />
                </div>

                {!engine?.runnable && (
                  <div className="mt10" style={{ background: 'var(--ams-card3)', borderRadius: 11, padding: 10 }}>
                    <div className="ams-hint" style={{ fontSize: 11.5 }}>
                      权重文件状态（模型盘当前可用 <b style={{ color: '#fbbf24' }}>{engine?.disk_avail_gb ?? '-'} GB</b>，权重共 <b>{engine?.total_size_gb || 10} GiB（约 10 GB）</b>）：
                    </div>
                    {(engine?.files || []).map(f => (
                      <div key={f.target_rel} className="ams-file-row">
                        <span style={{ color: f.exists ? '#34d399' : 'var(--ams-text)', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '78%' }}>{f.exists ? '✓' : '○'} {f.target_rel}</span>
                        <span style={{ color: 'var(--ams-muted)' }}>{f.size_gb} GB</span>
                      </div>
                    ))}
                    <div className="ams-label mt10" style={{ fontSize: 11.5 }}>下载到外置存储目录（留空则直接装默认模型目录）：</div>
                    <input type="text" value={modelTargetRoot} placeholder="例如 AutoDL 挂载的数据盘目录（会自动软链接，不占系统盘）" style={{ width: '100%' }} onChange={e => setModelTargetRoot(e.target.value)} />
                    <button type="button" className="ams-btn ams-btn-sm mt8" style={{ width: '100%', justifyContent: 'center', padding: '8px 10px' }} disabled={dlBusy} onClick={doDownloadModels}>
                      {dlBusy ? `📥 正在下载模型权重… ${dlProg}%` : `📥 一键下载安装模型权重（${engine?.total_size_gb || 10} GiB ≈ 10 GB）`}
                    </button>
                    {dlBusy && <div className="ams-prog-bar"><div className="ams-prog-in" style={{ width: dlProg + '%' }} /></div>}
                  </div>
                )}

                {aceError && <div className="ams-toast-inline">⚠️ {aceError}</div>}

                {engine?.runnable && (
                  <div className="mt12">
                    <div className="ams-hint" style={{ fontSize: 11.5, marginBottom: 6 }}>歌词 {lyrics.replace(/\s/g, '').length} 字 · Tags 已就绪 · 速度 {arr?.bpm} BPM</div>
                    <button type="button" className="ams-btn ams-btn-pri" style={{ width: '100%', justifyContent: 'center', padding: 12, fontSize: 14 }} disabled={aiBusy} onClick={doAISong}>
                      {aiBusy ? `🎙️ AI 正在编曲演唱生成… ${aiProg}%` : '🚀 提交 AI 生成整首歌曲'}
                    </button>
                    {aiBusy && <div className="ams-prog-bar"><div className="ams-prog-in" style={{ width: aiProg + '%' }} /></div>}
                    <div className="ams-hint mt6" style={{ fontSize: 11 }}>大模型首次运行前需先加载权重到显存，耗时约 1~5 分钟属正常现象，请耐心等待进度条。</div>
                  </div>
                )}
              </div>
            </div>

            {/* 新增本地音频工作流双引擎：Stable Audio 3 配乐 + 音效 */}
            <div className="ams-grid-2 mt12">
              <div className="ams-card ams-engine-card" data-testid="sa3-music-card">
                <div className="ams-spread">
                  <div style={{ fontWeight: 800, fontSize: 15 }}>🎼 Stable Audio 3 高保真配乐引擎</div>
                  {(() => {
                    const st = localEngines.find(e => e.key === saSub)
                    if (st && st.runnable) return <span className="ams-badge ams-badge-green">● 模型已就绪</span>
                    if (st && st.exists) return <span className="ams-badge ams-badge-amber">○ 缺模型权重</span>
                    return <span className="ams-badge">检测中…</span>
                  })()}
                </div>
                <div className="ams-hint mt6">专为纯音乐与氛围配乐训练的大模型引擎，音乐质感与真实录音感出色，适合影视背景乐与纯音乐创作。</div>
                <div className="ams-pill-group mt10">
                  {localEngines.filter(e => e.key === 'sa3_music' || e.key === 'sa3_medium').map(e => (
                    <button key={e.key} type="button" className={'ams-pill' + (saSub === e.key ? ' on' : '')} onClick={() => setSaSub(e.key)}>
                      {e.key === 'sa3_music' ? '🎵 短配乐（细腻风格）' : '💎 Medium 长音频（更长更完整）'}
                    </button>
                  ))}
                  {localEngines.length === 0 && <span className="ams-hint">引擎列表加载中…</span>}
                </div>

                <div className="ams-label mt10">配乐提示词（英文或中文描述均可，留空自动使用第 2 步曲风 Tags）</div>
                <textarea rows={3} style={{ width: '100%' }} value={saPrompt} placeholder={tags ? `留空将使用当前曲风 Tags：${tags.slice(0, 80)}…` : '例如：cinematic ambient piano with warm cello and rain sound, emotional and peaceful'} onChange={e => setSaPrompt(e.target.value)} />
                <div className="ams-row mt6" style={{ justifyContent: 'space-between' }}>
                  <button type="button" className="ams-btn ams-btn-sm" onClick={() => { setSaPrompt(tags); toast('已同步当前曲风 Tags 到配乐提示词') }}>⇄ 同步当前曲风 Tags</button>
                  <div className="ams-row">
                    <span className="ams-hint">时长 <b style={{ color: '#22d3ee' }}>{saSeconds}s</b></span>
                    <input type="range" min={localEngines.find(e => e.key === saSub)?.min_seconds || 5} max={saSub === 'sa3_medium' ? 240 : 120} step="5" value={saSeconds} onChange={e => setSaSeconds(Number(e.target.value))} style={{ width: 120 }} />
                  </div>
                </div>
                <div className="ams-row mt8" style={{ justifyContent: 'space-between' }}>
                  <span className="ams-hint">随机种子（可选固定）：</span>
                  <input type="number" min="0" placeholder="随机" value={saSeed} onChange={e => setSaSeed(e.target.value)} style={{ width: 110 }} />
                </div>
                <button type="button" className="ams-btn ams-btn-pri mt12" style={{ width: '100%', justifyContent: 'center', padding: 11 }} disabled={saBusy} onClick={() => doLocalAudio('sa')}>
                  {saBusy ? `🎼 SA3 配乐正在渲染… ${saProg}%` : `🎼 用 ${saSub === 'sa3_medium' ? 'Medium 长音频' : '短配乐'}引擎生成纯音乐`}
                </button>
                {saBusy && <div className="ams-prog-bar"><div className="ams-prog-in" style={{ width: saProg + '%' }} /></div>}
              </div>

              <div className="ams-card ams-engine-card" data-testid="sfx-card">
                <div className="ams-spread">
                  <div style={{ fontWeight: 800, fontSize: 15 }}>🔊 AI 音效与环境音生成引擎</div>
                  {(() => {
                    const st = localEngines.find(e => e.key === 'sa3_sfx')
                    if (st && st.runnable) return <span className="ams-badge ams-badge-green">● 模型已就绪</span>
                    if (st && st.exists) return <span className="ams-badge ams-badge-amber">○ 缺模型权重</span>
                    return <span className="ams-badge">检测中…</span>
                  })()}
                </div>
                <div className="ams-hint mt6">基于 Stable Audio 音效工作流，专门生成短剧后期所需的环境音、动作音效与氛围声，弥补纯音乐引擎做不出拟音的短板。</div>

                <div className="ams-label mt10">常见短剧音效场景一键填入（可再自行修改）</div>
                <div className="ams-pill-group" style={{ maxHeight: 128, overflowY: 'auto' }}>
                  {SFX_PRESETS.map(s => (
                    <button key={s.label} type="button" className="ams-pill" onClick={() => { setSfxPrompt(s.p); if (sfxSeconds < 5) setSfxSeconds(8) }}>{s.label}</button>
                  ))}
                </div>
                <div className="ams-label mt10">音效描述（建议英文细节描述，声音层次更准确）</div>
                <textarea rows={3} style={{ width: '100%' }} value={sfxPrompt} placeholder="点击上方预设一键填入，或自定义如：heavy rain with distant thunder and footsteps on wet pavement" onChange={e => setSfxPrompt(e.target.value)} />
                <div className="ams-row mt8" style={{ justifyContent: 'space-between' }}>
                  <div className="ams-row">
                    <span className="ams-hint">时长 <b style={{ color: '#22d3ee' }}>{sfxSeconds}s</b></span>
                    <input type="range" min={2} max={45} step="1" value={sfxSeconds} onChange={e => setSfxSeconds(Number(e.target.value))} style={{ width: 120 }} />
                  </div>
                  <div className="ams-row">
                    <span className="ams-hint">种子：</span>
                    <input type="number" min="0" placeholder="随机" value={sfxSeed} onChange={e => setSfxSeed(e.target.value)} style={{ width: 100 }} />
                  </div>
                </div>
                <button type="button" className="ams-btn ams-btn-pri mt12" style={{ width: '100%', justifyContent: 'center', padding: 11 }} disabled={sfxBusy} onClick={() => doLocalAudio('sfx')}>
                  {sfxBusy ? `🔊 音效正在生成… ${sfxProg}%` : '🔊 生成音效与环境音'}
                </button>
                {sfxBusy && <div className="ams-prog-bar"><div className="ams-prog-in" style={{ width: sfxProg + '%' }} /></div>}
              </div>
            </div>

            {/* 曲目库 */}
            <div className="ams-card mt12">
              <div className="ams-card-tt">
                <span>🎧 我的音乐作品库（共 {tracks.length} 首）</span>
                <div className="ams-row">
                  <div className="ams-pill-group">
                    {[['', '全部'], ['synth', '本机编曲'], ['ai', 'AI 整曲'], ['sfx', 'AI 音效'], ['edit', '后期成品'], ['mix', '多轨混音'], ['upload', '上传音频']].map(([v, l]) => (
                      <button key={v} type="button" className={'ams-pill' + (trackFilter === v ? ' on' : '')} onClick={() => setTrackFilter(v)}>{l}</button>
                    ))}
                  </div>
                  <button type="button" className="ams-btn ams-btn-sm" onClick={() => uploadRef.current?.click()}>📁 上传音乐</button>
                </div>
              </div>
              <div className="ams-track-list">
                {filteredTracks.length === 0 && (
                  <div className="ams-hint" style={{ padding: 22, textAlign: 'center' }}>暂无曲目。点击上方「🎵 立即合成完整编曲」几秒后即可收获你的第一首完整编曲！</div>
                )}
                {filteredTracks.map(t => {
                  const isCur = playingInfo.id === t.id || playingInfo.url === t.url
                  return (
                    <div key={t.id} className={'ams-track-row' + (isCur ? ' cur' : '')}>
                      <button type="button" className="ams-play-circle" onClick={() => playUrl(t.url, t.name)}>{isCur && playingInfo.playing ? '⏸' : '▶'}</button>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ fontWeight: 700, fontSize: 12.5, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.name}</div>
                        <div className="ams-row" style={{ gap: 8, marginTop: 2 }}>
                          <span className="ams-badge" style={{ fontSize: 10, padding: '0 6px' }}>{sourceLabel(t.source)}</span>
                          <span className="ams-hint" style={{ fontSize: 11 }}>时长 {fmtDur(t.duration)}</span>
                        </div>
                      </div>
                      <div className="ams-row" style={{ flexWrap: 'nowrap' }}>
                        <button type="button" className="ams-btn ams-btn-sm" onClick={() => { playUrl(t.url, t.name); setStep(4) }}>🎚️ 去后期</button>
                        <button type="button" className="ams-btn ams-btn-sm ams-btn-cyan" onClick={() => goMV(t.id)}>🎬 一键做 MV</button>
                        <a className="ams-btn ams-btn-sm" href={t.url} download={t.name} title="下载文件">⬇</a>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        )}

        {step === 4 && (
          <StepMaster
            tracks={tracks}
            selId={tracks.find(t => t.url === playingInfo.url)?.id || tracks[0]?.id || ''}
            setSelId={(id) => {
              const t = tracks.find(x => x.id === id)
              if (t) playUrl(t.url, t.name)
            }}
            playUrl={playUrl}
            currentPlay={playingInfo}
            onGoMV={goMV}
            runEditAndWait={runEditAndWait}
            runMixAndWait={runMixAndWait}
          />
        )}

        {/* 底部步骤切换 */}
        <div className="ams-step-foot">
          <div className="ams-foot-hint">
            {step === 0 && '小贴士：第 1 步写完歌词后，建议点右上角「🏷️ 按歌词生成曲风 Tags」，让 AI 整曲风格更贴合歌词。'}
            {step === 1 && '小贴士：调好曲风与乐器后，点「下一步」可以在钢琴卷帘亲手画旋律，也可以直接让 AI 谱写。'}
            {step === 2 && '小贴士：钢琴卷帘里的旋律会由「主奏旋律乐器」完整演奏；作曲完成后可随时导出标准 MIDI 文件。'}
            {step === 3 && '小贴士：本机合成与 AI 整曲产出的歌曲都会自动进入 MV 工作室的曲库，点「一键做 MV」无缝衔接画面创作。'}
            {step === 4 && '小贴士：每次处理都会生成新文件而不覆盖原音，放心大胆调 EQ、混响与变速，A/B 对比选出最满意的一版。'}
          </div>
          <div className="ams-row" style={{ flexWrap: 'nowrap' }}>
            <button type="button" className="ams-btn" disabled={step === 0} onClick={() => { setStep(s => Math.max(0, s - 1)); stepTopRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }) }}>← 上一步</button>
            {step < 4 ? (
              <button type="button" className="ams-btn ams-btn-pri" onClick={() => { setStep(s => Math.min(4, s + 1)); stepTopRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }) }}>下一步：{STEPS[step + 1].title} →</button>
            ) : (
              <button type="button" className="ams-btn ams-btn-pri" onClick={() => setStep(0)}>↻ 创作下一首新歌</button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
