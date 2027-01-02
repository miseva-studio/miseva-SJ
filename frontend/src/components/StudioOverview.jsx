import React, { useEffect, useState } from 'react'
import { get } from '../api.js'
import { stripEpTitle } from '../hooks/useScriptsStudio.js'
import '../autoBoard.css'
import '../studioOverview.css'

/* 短剧工作室 · 概览：纯只读展示（不放任何编辑 / 生成 / 解析 / 跳转操作）。
   数据全部来自已有接口：剧本列表 + 全项目分镜 + 段落 + 素材 + 创作方案 / 故事档案 / 项目分工 / 后期概览。 */
const ASTAGES = [
  { k: 'script', t: '剧本' },
  { k: 'assets', t: '素材' },
  { k: 'prompt', t: '提示词' },
  { k: 'video', t: '视频' },
  { k: 'deliver', t: '交付' },
]
const AB_ST_TEXT = { ok: '完成', run: '进行中', warn: '需要看一眼', bad: '失败', idle: '未开始' }
const abParse = (v) => { try { return typeof v === 'string' ? JSON.parse(v || '{}') : (v || {}) } catch (e) { return {} } }

const WORK_TYPES = { domestic: '国内剧', overseas: '海外剧', narration: '解说故事类', other: '其他' }
const LANGS = { zh: '中文普通话', en: '英语', ja: '日语', ko: '韩语', yue: '粤语', inherit: '沿用原文' }
const FORMATS = { t2va: '文生视频 T2VA', i2va: '图生视频 I2VA', fl2va: '首尾帧 FL2VA', ref2va: '图片+音频多参 REF2VA' }
const ACTIONS = { none: '不加动作指导', auto: '按段自动判断', R1: 'R1 写实克制', R2: 'R2 商业高燃', R3: 'R3 玄幻大招' }
const SEAMS = { auto: '智能', hard: '全部硬切', custom: '自定义' }
const BIBLE_ROWS = [['人物', 'people'], ['人物关系', 'relations'], ['地点 / 场景', 'locations'], ['道具', 'props'],
  ['世界规则', 'worldRules'], ['伏笔线索', 'threads'], ['人物认知', 'knows'], ['关键事件', 'events']]
const KIND_GROUP = (k) => {
  const x = String(k || '').toLowerCase()
  if (x === 'video') return 'video'
  if (x === 'audio') return 'audio'
  if (x === 'chr' || x === 'character') return 'chr'
  if (x === 'scn' || x === 'scene') return 'scn'
  if (x === 'prp' || x === 'prop') return 'prp'
  if (x === 'image' || x === 'img') return 'image'
  return 'other'
}
const KIND_LABEL = { image: '图片', chr: '角色卡', scn: '场景卡', prp: '道具卡', video: '视频', audio: '音频', other: '其他' }

const fmtTime = (t) => {
  if (!t) return '—'
  const d = new Date(Number(t) < 1e12 ? Number(t) * 1000 : Number(t))
  const p = (x) => String(x).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}
const parseDur = (s) => { const m = String(s || '').match(/[\d.]+/); return m ? parseFloat(m[0]) : 0 }
const fmtDur = (sec) => {
  const n = Number(sec) || 0
  if (n <= 0) return '—'
  if (n < 60) return (Math.round(n * 10) / 10) + ' 秒'
  return Math.floor(n / 60) + ' 分 ' + Math.round(n % 60) + ' 秒'
}
const wordsOf = (s) => String(s || '').replace(/\s/g, '').length

/* 逐段五阶段状态（与后端数据同源，只读） */
function abCells(seg, shot, assets) {
  const p = shot ? abParse(shot.params) : {}
  const slots = shot ? abParse(shot.slots) : {}
  const out = {}
  out.script = String(seg.content || '').trim() ? { st: 'ok', note: '已有本段正文' } : { st: 'warn', note: '本段还没有正文' }
  const amap = new Map((assets || []).map(a => [a.id, a]))
  const slotIds = [...(slots.img || []), ...(slots.aud || []), ...(slots.vid || [])].filter(Boolean)
  const pool = new Map()
  ;(assets || []).forEach(a => { if (shot && Array.isArray((a.meta || {}).shots) && a.meta.shots.includes(shot.id)) pool.set(a.id, a) })
  slotIds.forEach(id => { const a = amap.get(id); if (a) pool.set(a.id, a) })
  const hasFile = (a) => !!(a && (a.exists || String(a.path || '').trim()))
  const missing = [...pool.values()].filter(a => !hasFile(a))
  const wf = String(p.workflowId || '')
  out.assets = !shot ? { st: 'idle', note: '还没有生成分镜' }
    : (!slotIds.length && !pool.size) ? (/t2va/i.test(wf) ? { st: 'ok', note: '文生视频，不需要参考素材' } : { st: 'idle', note: '还没有匹配或绑定本段素材' })
    : missing.length ? { st: 'warn', note: `${missing.length} 项素材缺或失败：${missing.slice(0, 3).map(a => a.name || a.id).join('、')}${missing.length > 3 ? ' 等' : ''}` }
    : !slotIds.length ? { st: 'warn', note: '素材已就绪，还没放进本段槽位' }
    : { st: 'ok', note: '素材齐全' }
  const pr = shot ? String(shot.prompt || '').trim() : ''
  const _accOk = (p.review || 'pending') === 'accepted'
  out.prompt = _accOk ? { st: 'ok', note: '已通过审核（内容锁定）' }
    : !shot || !pr ? { st: 'idle', note: '还没有提示词' }
    : shot.prompt_stale ? { st: 'warn', note: '提示词待更新：' + shot.prompt_stale }
    : shot.prompt_locked ? { st: 'ok', note: '提示词已锁定' }
    : !String(shot.prompt_cn || '').trim() ? { st: 'warn', note: '有提示词，中文对照还没做' }
    : { st: 'ok', note: '提示词齐全' }
  const st = shot ? String(shot.status || '') : ''
  out.video = _accOk ? { st: 'ok', note: '已通过审核' }
    : !shot ? { st: 'idle', note: '还没出片' }
    : st === 'generating' ? { st: 'run', note: '正在生成视频' }
    : st === 'failed' ? { st: 'bad', note: '视频生成失败' }
    : p.chosenTakeId ? (shot.video_stale ? { st: 'warn', note: '视频需更新（已采用成片）' } : { st: 'ok', note: '已采用成片' })
    : st === 'done' ? (shot.video_stale ? { st: 'warn', note: '视频需更新：' + shot.video_stale } : { st: 'ok', note: '已出片' })
    : shot.video_stale ? { st: 'warn', note: '视频需更新' }
    : { st: 'idle', note: '还没出片' }
  const rv = p.review || 'pending'
  out.deliver = rv === 'accepted' ? { st: 'ok', note: '已通过' }
    : rv === 'rework' ? { st: 'bad', note: '需返工，修改后重新出片' }
    : p.chosenTakeId ? { st: 'warn', note: '成片等你审片' }
    : { st: 'idle', note: '出片后在这里审片' }
  return out
}

const StatRow = ({ lb, ok, total, warn }) => (
  <div className="ov-kv">
    <span className="ov-kv-lb">{lb}</span>
    <b className={'ov-kv-val' + (total > 0 && ok >= total ? ' ok' : '')}>{ok}<i> / {total}</i></b>
    {warn ? <em className="ov-kv-warn" title={warn}>{warn}</em> : null}
  </div>
)

export default function StudioOverview({ pid, project, cur, list = [], myShots = [], allShots = [], segments = [], assets = [], chars = 0, content = '', title = '', flowSteps = [], linkConfirmedByScript = {}, doneShots = 0, pad2, scope = '__all__', onScopeChange, setTab, open }) {
  const isAll = !scope || scope === '__all__'
  const [extra, setExtra] = useState({ plan: null, bible: null, team: null, post: null, loaded: false })
  const [epPost, setEpPost] = useState(null)
  const [only, setOnly] = useState('')
  const [epFilter, setEpFilter] = useState('all')
  const [modalId, setModalId] = useState(null)

  /* 拉取项目级方案 / 档案 / 分工 / 全局后期设置（不依赖当前第几集） */
  useEffect(() => {
    let alive = true
    const safe = async (url) => { try { return await get(url) } catch (e) { return null } }
    ;(async () => {
      const [pl, bb, tm, po] = await Promise.all([
        pid ? safe(`/api/projects/${encodeURIComponent(pid)}/plan`) : null,
        pid ? safe(`/api/projects/${encodeURIComponent(pid)}/bible`) : null,
        pid ? safe(`/api/projects/${encodeURIComponent(pid)}/team`) : null,
        pid ? safe(`/api/projects/${encodeURIComponent(pid)}/post`) : null,
      ])
      if (!alive) return
      setExtra({
        plan: pl && typeof pl === 'object' ? pl : null,
        bible: (bb && bb.bible) || null,
        team: tm || null,
        post: po || null,
        loaded: true,
      })
    })()
    return () => { alive = false }
  }, [pid])

  /* 单集模式才拉该集精确后期数据 */
  useEffect(() => {
    let alive = true
    setEpPost(null)
    if (isAll || !scope) return undefined
    const safe = async (url) => { try { return await get(url) } catch (e) { return null } }
    safe(`/api/scripts/${encodeURIComponent(scope)}/post`).then(r => { if (alive) setEpPost(r) })
    return () => { alive = false }
  }, [pid, scope, isAll])

  useEffect(() => { setOnly('') }, [scope])
  /* 切换项目时关闭旧弹窗并重置筛选 */
  useEffect(() => { setModalId(null); setEpFilter('all') }, [pid])
  useEffect(() => {
    if (modalId && !(list || []).some(x => x && x.id === modalId)) setModalId(null)
  }, [modalId, list])

  const shotsAll = allShots && allShots.length ? allShots : myShots
  const viewEp = !isAll ? ((list || []).find(x => x && x.id === scope) || null) : null
  const viewShots = isAll ? shotsAll : shotsAll.filter(s => s && viewEp && s.script_id === viewEp.id)
  const viewSegs = (isAll ? (segments || []) : (segments || []).filter(g => viewEp && g.script_id === viewEp.id))
    .slice().sort((a, b) => (a.script_id === b.script_id ? (a.idx || 0) - (b.idx || 0) : 0))

  const pct = (a, b) => (b > 0 ? Math.round((a / b) * 100) : 0)

  /* 单集数据卡（整体或指定某一集复用计算） */
  const summarizeShots = (shs) => {
    const info = shs.map(s => { const p = abParse(s.params); return { s, p, rv: p.review || 'pending', chosen: !!(p && p.chosenTakeId) } })
    const nShot = shs.length
    const accepted = info.filter(x => x.rv === 'accepted').length
    const rework = info.filter(x => x.rv === 'rework').length
    const pending = Math.max(0, nShot - accepted - rework)
    const chosenN = info.filter(x => x.chosen).length
    const doneN = info.filter(x => x.s.status === 'done' || x.chosen).length
    const promptN = shs.filter(s => String(s.prompt || '').trim()).length
    const promptStaleN = shs.filter(s => s.prompt_stale).length
    const videoStaleN = shs.filter(s => s.video_stale).length
    const durSum = shs.reduce((a, s) => a + parseDur(s.duration), 0)
    return { nShot, accepted, rework, pending, chosenN, doneN, promptN, promptStaleN, videoStaleN, durSum }
  }

  const vSum = summarizeShots(viewShots)
  const allSum = summarizeShots(shotsAll)

  /* 素材按类型 */
  const assetGrp = { image: 0, chr: 0, scn: 0, prp: 0, video: 0, audio: 0, other: 0 }
  ;(assets || []).forEach(a => { assetGrp[KIND_GROUP(a.kind)]++ })
  const assetMissing = (assets || []).filter(a => a && a.exists === false).length
  const kindChip = (k) => assetGrp[k] > 0 ? `${KIND_LABEL[k]} ${assetGrp[k]}` : null
  const assetChips = ['image', 'chr', 'scn', 'prp', 'video', 'audio', 'other'].map(kindChip).filter(Boolean)

  /* 故事档案 */
  const bible = extra.bible || {}
  const bibleRows = BIBLE_ROWS.map(([lb, k]) => [lb, Array.isArray(bible[k]) ? bible[k].length : 0])
  const bibleTotal = bibleRows.reduce((a, x) => a + x[1], 0)

  /* 创作方案 */
  const plan = extra.plan || {}
  const planRows = [
    ['作品类型', WORK_TYPES[plan.workType] || (plan.workType ? String(plan.workType) : '')],
    ['画风', plan.styleNote ? String(plan.styleNote).slice(0, 18) : ((plan.aesthetic && plan.aesthetic !== 'free') ? String(plan.aesthetic).slice(0, 18) : '自由风格')],
    ['画幅', plan.aspect || (Array.isArray(plan.aspects) ? plan.aspects[0] : '') || ''],
    ['季集规划', plan.seasonCount || plan.episodesPerSeason ? `${Number(plan.seasonCount) || 1} 季 × ${Number(plan.episodesPerSeason) || 40} 集` : ''],
    ['提示词模型', plan.promptModel || ''],
    ['视频模型', plan.videoModel ? String(plan.videoModel).slice(0, 16) : ''],
  ]

  /* 项目分工 */
  const teamStats = (extra.team && extra.team.stats) || null

  /* 分集统计（卡片矩阵 + 弹窗共用） */
  const epRows = (list || []).map((sc, i) => {
    const segs = (segments || []).filter(g => g.script_id === sc.id)
    const shs = (shotsAll || []).filter(s => s.script_id === sc.id)
    const s = summarizeShots(shs)
    const words = wordsOf(sc.content)
    const seam = segs.length > 1 ? (linkConfirmedByScript && linkConfirmedByScript[sc.id] ? '已确认' : '待确认') : (segs.length === 1 ? '无需衔接' : '未分段')
    let stage = 'todo', stageText = '未写正文'
    if (words > 0 && !segs.length) { stage = 'todo'; stageText = '待解析分镜' }
    else if (words > 0 && segs.length && !s.doneN) { stage = 'doing'; stageText = '制作中' }
    else if (s.nShot > 0 && s.doneN >= s.nShot) { stage = 'done'; stageText = '成片就绪' }
    else { stage = 'doing'; stageText = '出片中' }
    return {
      sc, id: sc.id, no: i + 1, title: stripEpTitle(sc.title) || '未命名',
      words, segs: segs.length, seam, promptN: s.promptN, shots: s.nShot, done: s.doneN, acc: s.accepted,
      stage, stageText, dur: fmtDur(s.durSum),
    }
  })

  const totalWords = epRows.reduce((a, r) => a + r.words, 0)
  const totalSegs = epRows.reduce((a, r) => a + r.segs, 0)
  const totalShots = allSum.nShot
  const totalDone = allSum.doneN
  const totalAcc = allSum.accepted
  const writtenN = epRows.filter(r => r.words > 0).length
  const parsedN = epRows.filter(r => r.segs > 0).length
  const avgWords = writtenN ? Math.round(totalWords / writtenN) : 0

  /* 单集模式精确后期指标（与原有单集口径一致） */
  const epPostShots = (epPost && epPost.shots) || []
  const epPostN = epPostShots.length || vSum.nShot
  const voicedN = epPostShots.filter(x => (Number(x.voiced_count) || 0) > 0).length
  const dialogN = epPostShots.filter(x => (Number(x.dialogue_count) || 0) > 0).length
  const subN = epPostShots.filter(x => x.subtitle_mode !== 'off' && (Number(x.subtitle_count) || 0) > 0).length
  const musicN = epPostShots.filter(x => x.music_on).length
  const ambN = epPostShots.filter(x => x.ambience_on).length

  /* 整体流程管线（全剧维度） */
  const globalFlow = [
    { k: 'up', t: '剧本编写', ok: list.length > 0 && writtenN === list.length, cur: writtenN < list.length },
    { k: 'parse', t: '段落解析', ok: list.length > 0 && parsedN === list.length, cur: parsedN < list.length },
    { k: 'shot', t: '分镜与提示词', ok: totalShots > 0 && allSum.promptN >= totalShots, cur: totalShots > 0 && allSum.promptN < totalShots },
    { k: 'img', t: '出片完成', ok: totalShots > 0 && totalDone >= totalShots, cur: totalDone > 0 && totalDone < totalShots },
    { k: 'ok', t: '审片交付', ok: totalShots > 0 && totalAcc >= totalShots, cur: totalAcc > 0 && totalAcc < totalShots },
  ]

  /* 逐段状态矩阵（单集模式主区展示 / 弹窗内展示） */
  const renderSegMatrix = (segs, shs, onlyKey, setOnlyKey, compact) => {
    const rows = segs.map((g, i) => {
      const shot = shs.find(s => s.segment_id === g.id) || shs[i] || null
      return { seg: g, shot, cells: abCells(g, shot, assets) }
    })
    const rowTotal = rows.length
    const doneOf = (k) => rows.filter(r => r.cells[k].st === 'ok').length
    const shown = onlyKey ? rows.filter(r => r.cells[onlyKey].st !== 'ok') : rows
    return (
      <div className="ab-table-wrap">
        <div className="ab-stages ov-ab-stages">
          {ASTAGES.map(x => {
            const d = doneOf(x.k); const on = onlyKey === x.k
            return (
              <button key={x.k} type="button" className={'ab-stage' + (on ? ' on' : '') + (d === rowTotal && rowTotal ? ' full' : '')}
                onClick={() => setOnlyKey(on ? '' : x.k)} title={`只看「${x.t}」未完成的段`}>
                <span>{x.t}</span><b>{d}/{rowTotal}</b>
              </button>
            )
          })}
          {onlyKey && <button type="button" className="ab-clear" onClick={() => setOnlyKey('')}>显示全部</button>}
        </div>
        {shown.length ? (
          <div className="ab-table">
            <div className="ab-row ab-th">
              <div className="ab-c-seg">片段</div>
              {ASTAGES.map(x => <div key={x.k} className="ab-c-st">{x.t}</div>)}
            </div>
            {shown.map(({ seg, shot, cells }) => (
              <div key={seg.id} className="ab-row">
                <div className="ab-c-seg ov-seg">
                  <b>片段 {pad2 ? pad2(seg.idx || 0) : String(seg.idx || 0).padStart(2, '0')}</b>
                  <span>{seg.title || (shot && shot.title) || '未命名'}</span>
                </div>
                {ASTAGES.map(x => {
                  const c = cells[x.k]
                  return (
                    <div key={x.k} className={'ab-c-st ab-cell ov-cell ab-' + c.st} title={`${x.t}：${AB_ST_TEXT[c.st] || ''} · ${c.note}`}>
                      <i className="ab-dot" aria-hidden="true" /><span>{c.note}</span>
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        ) : (
          <div className="ab-empty">{rowTotal ? `「${(ASTAGES.find(x => x.k === onlyKey) || {}).t}」全部完成` : '本集还没有解析段落（到「剧本」页点「一键解析剧本」后生成）'}</div>
        )}
      </div>
    )
  }

  /* 弹窗内选集切换（局部 state，不动概览背后选集与剧本医生） */
  const modalIdx = modalId ? epRows.findIndex(r => r.id === modalId) : -1
  const modalRow = modalIdx >= 0 ? epRows[modalIdx] : null
  const goEditEpisode = (sc) => {
    setModalId(null)
    if (open && sc) open(sc)
    if (setTab) setTab('script')
  }

  return (
    <div className="scr-tabpane ov-page">
      {/* 1) 头部：整体总览 或 单集概览 */}
      <div className="ov-hero">
        <div className="ov-hero-l">
          <div className="ov-hero-name">
            {project?.name || '未命名项目'}
            <span className="ov-chip">{isAll ? '全剧整体总览' : `第 ${viewEp ? epRows.find(r => r.id === viewEp.id)?.no || '' : ''} 集概览`}</span>
            {!isAll && onScopeChange ? <button type="button" className="ov-link-btn" onClick={() => onScopeChange('__all__')}>← 返回整体总览</button> : null}
          </div>
          {project?.description ? <div className="ov-hero-desc">{project.description}</div> : null}
          <div className="ov-hero-meta">
            {isAll ? (
              <>
                <span>共 <b>{list.length}</b> 集</span>
                <span>已写正文 <b>{writtenN}</b> 集</span>
                <span>剧本总字数 <b>{totalWords}</b></span>
                <span>平均每集 <b>{avgWords}</b> 字</span>
                {plan.seasonCount || plan.episodesPerSeason ? <span>规划 {Number(plan.seasonCount) || 1} 季 × {Number(plan.episodesPerSeason) || 40} 集</span> : null}
              </>
            ) : (
              <>
                <span>本集标题：<b>{viewEp ? (stripEpTitle(viewEp.title) || '未命名') : '—'}</b></span>
                <span>全剧共 {list.length} 集 · 总字数 {totalWords}</span>
                <span>更新 {fmtTime(project?.updated_at)}</span>
              </>
            )}
          </div>
        </div>
        <div className="ov-hero-r">
          <div className="ov-hero-prog-t"><span>{isAll ? '全剧出片进度' : '本集出片进度'}</span><b>{vSum.doneN} / {vSum.nShot}</b></div>
          <div className="ov-bar"><i style={{ width: pct(vSum.doneN, vSum.nShot) + '%' }} /></div>
          <div className="ov-hero-prog-s">审核通过 {vSum.accepted} · 待审核 {vSum.pending} · 需返工 {vSum.rework} · 已采用 {vSum.chosenN}</div>
        </div>
      </div>

      {/* 2) 四个核心数字（默认全剧口径） */}
      <div className="ov-kpis">
        <div className="ov-kpi"><span>{isAll ? '全剧剧本总字数' : '本集剧本字数'}</span><b>{isAll ? totalWords : wordsOf(viewEp && viewEp.content)}</b><i>{isAll ? `已写 ${writtenN}/${list.length} 集 · 平均 ${avgWords} 字` : `全剧共 ${totalWords} 字`}</i></div>
        <div className="ov-kpi"><span>{isAll ? '全剧段落与分镜' : '本集段落与分镜'}</span><b>{vSum.nShot}</b><i>{viewSegs.length} 段 · 合计 {fmtDur(vSum.durSum)}</i></div>
        <div className="ov-kpi"><span>已出成片</span><b>{vSum.doneN}<small> / {vSum.nShot}</small></b><i>已采用 {vSum.chosenN} · 出片率 {pct(vSum.doneN, vSum.nShot)}%</i></div>
        <div className="ov-kpi"><span>审核通过</span><b>{vSum.accepted}<small> / {vSum.nShot}</small></b><i>待审核 {vSum.pending} · 需返工 {vSum.rework}</i></div>
      </div>

      {/* 3) 流程进度条（整体看全剧，单集看该集） */}
      {isAll ? (
        <div className="scr-flow" title="全剧各阶段整体完成情况（只读统计）">
          {globalFlow.map((s, i) => (
            <div key={s.k} className={'scr-step' + (s.ok ? ' ok' : '') + (s.cur ? ' cur' : '')}>
              <span className="scr-step-no">{s.ok ? '✓' : i + 1}</span>
              <span>{s.t}</span>
            </div>
          ))}
        </div>
      ) : (() => {
        const fl = [
          { k: 's', t: '剧本正文', ok: wordsOf(viewEp && viewEp.content) > 0 },
          { k: 'p', t: '解析段落', ok: viewSegs.length > 0 },
          { k: 'se', t: '镜头衔接', ok: viewSegs.length <= 1 || !!(viewEp && linkConfirmedByScript && linkConfirmedByScript[viewEp.id]) },
          { k: 'pr', t: '分镜提示词', ok: vSum.nShot > 0 && vSum.promptN >= vSum.nShot },
          { k: 'vd', t: '出片审片', ok: vSum.nShot > 0 && vSum.accepted >= vSum.nShot },
        ]
        return (
          <div className="scr-flow" title="本集各阶段完成情况（只读统计）">
            {fl.map((s, i) => (
              <div key={s.k} className={'scr-step' + (s.ok ? ' ok' : '')}>
                <span className="scr-step-no">{s.ok ? '✓' : i + 1}</span>
                <span>{s.t}</span>
              </div>
            ))}
          </div>
        )
      })()}

      {/* 4) 多维明细卡 */}
      <div className="ov-grid">
        <section className="ov-card">
          <h4>{isAll ? '全剧制作进度' : '本集制作进度'}</h4>
          <StatRow lb="提示词已写" ok={vSum.promptN} total={vSum.nShot} warn={vSum.promptStaleN ? `待更新 ${vSum.promptStaleN}` : ''} />
          <StatRow lb="已出成片 / 画面" ok={vSum.doneN} total={vSum.nShot} warn={vSum.videoStaleN ? `待更新 ${vSum.videoStaleN}` : ''} />
          <StatRow lb="已采用成片" ok={vSum.chosenN} total={vSum.nShot} />
          <StatRow lb="审核通过" ok={vSum.accepted} total={vSum.nShot} warn={vSum.rework ? `返工 ${vSum.rework}` : (vSum.pending ? `待审 ${vSum.pending}` : '')} />
          <div className="ov-mini">
            <span>段落 {viewSegs.length}</span>
            <span>总时长 {fmtDur(vSum.durSum)}</span>
          </div>
        </section>

        <section className="ov-card">
          {isAll ? (
            <>
              <h4>剧本与设定健康度</h4>
              <StatRow lb="已编写正文的剧集" ok={writtenN} total={list.length} warn={writtenN < list.length ? `${list.length - writtenN} 集未写` : ''} />
              <StatRow lb="已解析段落的剧集" ok={parsedN} total={list.length} />
              <StatRow lb="创作方案设定项" ok={planRows.filter(r => r[1]).length} total={planRows.length} />
              <div className="ov-mini"><span>伏笔未回收线索：{Array.isArray(bible.threads) ? bible.threads.filter(t => String(t.state || '').toLowerCase() === 'open').length : 0} 条</span></div>
            </>
          ) : (
            <>
              <h4>本集声音与后期</h4>
              <StatRow lb="有台词分镜" ok={dialogN} total={epPostN} />
              <StatRow lb="已配音分镜" ok={voicedN} total={epPostN} />
              <StatRow lb="有字幕分镜" ok={subN} total={epPostN} />
              <StatRow lb="配乐 / 环境音开启" ok={musicN} total={epPostN} />
              <div className="ov-mini"><span>环境音开启 {ambN} 段 · 本集时长 {Number((epPost && epPost.total_duration) || 0) || '—'} 秒</span></div>
            </>
          )}
        </section>

        <section className="ov-card">
          <h4>素材 <em>{assets.length} 项</em></h4>
          {assetChips.length ? (
            <div className="ov-chips">
              {assetChips.map(t => <span className="ov-tag" key={t}>{t}</span>)}
              {assetMissing ? <span className="ov-tag bad">文件缺失 {assetMissing}</span> : null}
            </div>
          ) : <div className="ov-empty">当前项目还没有素材</div>}
          <div className="ov-mini"><span>素材随项目共用：可被任意一集的段落绑定</span></div>
        </section>

        <section className="ov-card">
          <h4>故事档案 <em>{bibleTotal} 条</em></h4>
          {bibleTotal ? (
            <div className="ov-chips">
              {bibleRows.filter(x => x[1] > 0).map(([lb, n]) => <span className="ov-tag" key={lb}>{lb} {n}</span>)}
            </div>
          ) : <div className="ov-empty">{extra.loaded ? '还没有故事档案内容（到「故事档案」页手动编写或抽取）' : '读取中…'}</div>}
        </section>

        <section className="ov-card">
          <h4>创作方案</h4>
          <div className="ov-kvs">
            {planRows.map(([lb, v]) => (
              <div className="ov-kvs-row" key={lb}><span>{lb}</span><b className={v ? '' : 'dim'}>{v || '未设置'}</b></div>
            ))}
          </div>
        </section>

        <section className="ov-card">
          <h4>项目分工 <em>{(teamStats && teamStats.total) || 0} 项任务</em></h4>
          {teamStats && teamStats.total ? (
            <>
              <div className="ov-chips">
                <span className="ov-tag">已派单 {teamStats.dispatched || 0}</span>
                <span className="ov-tag">已提交 {teamStats.submitted || 0}</span>
                <span className="ov-tag ok">已通过 {teamStats.accepted || 0}</span>
                {teamStats.rework ? <span className="ov-tag bad">返工 {teamStats.rework}</span> : null}
              </div>
              <div className="ov-mini"><span>可选协作模块，不影响主流程</span></div>
            </>
          ) : <div className="ov-empty">{extra.loaded ? '暂无项目分工任务（可在菜单设置中开启该模块）' : '读取中…'}</div>}
        </section>
      </div>

      {/* 5) 分集状态多模块卡片（点击弹窗查看单集详情） */}
      <section className="ov-card ov-ep-cards-sec">
        <div className="ov-ep-sec-head">
          <h4>分集状态一览 <em>共 {list.length} 集 · 点任意一集卡片弹窗查看详情（只读）</em></h4>
          <div className="ov-ep-filters">
            {[['all', `全部 ${list.length}`], ['todo', '待写/待解析'], ['doing', '制作中'], ['done', '成片就绪']].map(([k, lb]) => (
              <button key={k} type="button" className={'ov-filter-btn' + (epFilter === k ? ' on' : '')} onClick={() => setEpFilter(k)}>{lb}</button>
            ))}
          </div>
        </div>
        {epRows.length ? (
          <div className="ov-ep-cards">
            {epRows.filter(r => epFilter === 'all' || r.stage === epFilter).map(r => (
              <div key={r.id} role="button" tabIndex={0} className={'ov-ep-card' + (modalId === r.id ? ' on' : '')}
                onClick={() => setModalId(r.id)}
                onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setModalId(r.id) } }}
                title="点击查看本集详细概览弹窗">
                <div className="ov-ep-card-h">
                  <b>第{r.no}集</b>
                  <span className={'ov-stage-tag st-' + r.stage}>{r.stageText}</span>
                </div>
                <div className="ov-ep-card-t" title={r.title}>{r.title}</div>
                <div className="ov-ep-card-meta">
                  <span>{r.words} 字</span><span>{r.segs} 段</span><span>{r.shots} 分镜</span>
                </div>
                <div className="ov-ep-mini-prog">
                  <div className="ov-ep-mini-prog-t"><span>出片进度</span><span>{r.done}/{r.shots}</span></div>
                  <div className="ov-bar"><i style={{ width: pct(r.done, r.shots) + '%' }} /></div>
                </div>
                <div className="ov-ep-card-f">
                  <span>提示词 {r.promptN}/{r.shots}</span>
                  <span className={'ov-seam' + (r.seam === '已确认' || r.seam === '无需衔接' ? ' ok' : r.seam === '待确认' ? ' warn' : '')}>衔接：{r.seam}</span>
                </div>
              </div>
            ))}
          </div>
        ) : <div className="ov-empty">当前项目还没有剧本（到「剧本」页上传或新建）</div>}
        {epRows.length && !epRows.some(r => epFilter === 'all' || r.stage === epFilter) ? <div className="ov-empty">当前筛选条件下没有剧集</div> : null}
      </section>

      {/* 6) 逐段状态矩阵：整体模式给引导，单集模式直接展示 */}
      {!isAll && viewEp ? (
        <section className="ov-card">
          <div className="ab-head">
            <div className="ab-guide">
              <span className="ab-guide-dot" />
              <b>第 {epRows.find(r => r.id === viewEp.id)?.no || ''} 集逐段状态</b>
              <span className="ab-guide-hint">只读展示本集各段五阶段进度</span>
            </div>
          </div>
          {renderSegMatrix(viewSegs, viewShots, only, setOnly, false)}
        </section>
      ) : (
        <section className="ov-card ov-hint-card">
          <span>想看某一集的逐段明细？点上方任意一集卡片在弹窗查看，或在页面顶部选集器切到该集。</span>
        </section>
      )}

      {/* 分集详情弹窗（只读 + 弹窗内选集/上下集 + 跳转编辑） */}
      {modalRow && (
        <div className="ov-modal-mask" onClick={() => setModalId(null)}>
          <div className="ov-modal" onClick={e => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="ov-modal-head">
              <div>
                <div className="ov-modal-title">第 {modalRow.no} 集 · {modalRow.title}<span className="ov-chip">只读概览</span></div>
                <div className="ov-modal-sub">{modalRow.stageText} · 弹窗内可切换查看其它剧集详情</div>
              </div>
              <div className="ov-modal-nav">
                <button type="button" className="ov-btn-sm" disabled={modalIdx <= 0} onClick={() => setModalId(epRows[modalIdx - 1].id)}>← 上一集</button>
                <select className="scr-select" value={modalRow.id} onChange={e => setModalId(e.target.value)} aria-label="弹窗内选集">
                  {epRows.map(r => <option key={r.id} value={r.id}>第{r.no}集 · {r.title}</option>)}
                </select>
                <button type="button" className="ov-btn-sm" disabled={modalIdx >= epRows.length - 1} onClick={() => setModalId(epRows[modalIdx + 1].id)}>下一集 →</button>
                <button type="button" className="ov-modal-x" onClick={() => setModalId(null)} title="关闭弹窗">×</button>
              </div>
            </div>
            <div className="ov-modal-body">
              <div className="ov-kpis ov-modal-kpis">
                <div className="ov-kpi"><span>本集字数</span><b>{modalRow.words}</b><i>段落 {modalRow.segs} · 衔接 {modalRow.seam}</i></div>
                <div className="ov-kpi"><span>分镜 / 提示词</span><b>{modalRow.shots}</b><i>提示词已写 {modalRow.promptN} / {modalRow.shots}</i></div>
                <div className="ov-kpi"><span>已出成片</span><b>{modalRow.done}<small> / {modalRow.shots}</small></b><i>进度 {pct(modalRow.done, modalRow.shots)}%</i></div>
                <div className="ov-kpi"><span>审核通过</span><b>{modalRow.acc}</b><i>分镜总时长 {modalRow.dur}</i></div>
              </div>
              <div className="ov-card ov-modal-sec">
                <h4>本集正文预览 <em>前 360 字 · 只读</em></h4>
                {String(modalRow.sc.content || '').trim() ? (
                  <div className="ov-preview-text">{String(modalRow.sc.content || '').slice(0, 360)}{String(modalRow.sc.content || '').length > 360 ? '…' : ''}</div>
                ) : <div className="ov-empty">本集还没有编写正文</div>}
              </div>
              <div className="ov-card ov-modal-sec">
                <h4>本集逐段状态 <em>{modalRow.segs} 段</em></h4>
                <ModalSegMatrix pid={pid} row={modalRow} segments={segments} shotsAll={shotsAll} assets={assets} pad2={pad2} renderSegMatrix={renderSegMatrix} />
              </div>
            </div>
            <div className="ov-modal-foot">
              <button type="button" className="ov-btn-sm" onClick={() => { if (onScopeChange) onScopeChange(modalRow.id); setModalId(null) }}>在主概览中只看本集</button>
              <div className="ov-modal-foot-r">
                <button type="button" className="ov-btn-sm" onClick={() => setModalId(null)}>关闭</button>
                <button type="button" className="ov-btn-pri" onClick={() => goEditEpisode(modalRow.sc)}>去剧本页编辑第{modalRow.no}集 →</button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

/* 弹窗内的逐段矩阵（独立管理「只看未完成」筛选，不与背后页面串状态） */
function ModalSegMatrix({ row, segments = [], shotsAll = [], assets = [], pad2, renderSegMatrix }) {
  const [onlyM, setOnlyM] = useState('')
  useEffect(() => { setOnlyM('') }, [row && row.id])
  const segs = (segments || []).filter(g => g.script_id === row.id).sort((a, b) => (a.idx || 0) - (b.idx || 0))
  const shs = (shotsAll || []).filter(s => s.script_id === row.id)
  return renderSegMatrix(segs, shs, onlyM, setOnlyM, true)
}
