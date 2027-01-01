import React, { useEffect, useMemo, useState } from 'react'
import { post } from '../api.js'
import { toast, uiConfirm } from '../ui.js'

const EP_PREFIX_RE = /^第\s*[0-9一二三四五六七八九十百千]+\s*[集话章]\s*[·\-—_.:：、\s]*/
const stripEp = (t) => String(t || '').replace(EP_PREFIX_RE, '').trim()
const uid = () => 'bp_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6)

export default function HubBlueprint({ pid, scripts = [], plan = null, blueprint = null, onSaveBlueprint, onReloadScripts, onAskAgent, onGoWrite, onExpandWithDoctor }) {
  const [bp, setBp] = useState({ seasons: {}, items: [], inited: false })
  const [season, setSeason] = useState(1)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)

  /* 蓝图加载/项目切换时初始化本地副本（首次自动带入现有剧本映射，不自动落库） */
  useEffect(() => {
    const raw = (blueprint && typeof blueprint === 'object') ? blueprint : {}
    if (!raw.inited && !(Array.isArray(raw.items) && raw.items.length)) {
      const seasons = {}
      const sc = Number(plan?.seasonCount) || 1
      for (let s = 1; s <= Math.max(1, sc); s++) seasons[s] = { theme: '' }
      const items = scripts.map(s => ({
        id: 'bp_' + s.id, season: 1, title: stripEp(s.title), outline: '', hook: '', script_id: s.id,
      }))
      setBp({ seasons, items, inited: true })
      setDirty(false)
    } else {
      setBp({
        seasons: (raw.seasons && typeof raw.seasons === 'object') ? raw.seasons : { 1: { theme: '' } },
        items: Array.isArray(raw.items) ? raw.items : [],
        inited: true,
      })
      setDirty(false)
    }
    setSeason(1)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid, blueprint])

  const seasonNums = useMemo(() => {
    const set = new Set(Object.keys(bp.seasons || {}).map(Number).filter(n => n > 0))
    ;(bp.items || []).forEach(it => set.add(Number(it.season) || 1))
    if (!set.size) set.add(1)
    return Array.from(set).sort((a, b) => a - b)
  }, [bp])

  const seasonItems = useMemo(() => (bp.items || []).filter(it => (Number(it.season) || 1) === season), [bp.items, season])

  const updateItems = (nextSeasonItems) => {
    const others = (bp.items || []).filter(it => (Number(it.season) || 1) !== season)
    setBp({ ...bp, items: [...others, ...nextSeasonItems] })
    setDirty(true)
  }

  const updateItem = (id, patchObj) => {
    updateItems(seasonItems.map(it => it.id === id ? { ...it, ...patchObj } : it))
  }

  const addItem = () => {
    const next = [...seasonItems, { id: uid(), season, title: '', outline: '', hook: '', script_id: '' }]
    updateItems(next)
  }

  const addSeason = () => {
    const ns = Math.max(...seasonNums) + 1
    const nextBp = { ...bp, seasons: { ...(bp.seasons || {}), [ns]: { theme: '' } } }
    setBp(nextBp)
    setDirty(true)
    setSeason(ns)
  }

  const persist = async (nextBp, withReorder = false) => {
    if (!pid) return
    setSaving(true)
    try {
      await onSaveBlueprint(nextBp)
      setBp(nextBp)
      setDirty(false)
      if (withReorder) {
        // 把蓝图中已关联正式剧本的条目按「季升序 + 当前排列顺序」同步到正式剧本顺序与「第N集」编号
        const orderedScriptIds = []
        const sidsExist = new Set(scripts.map(s => s.id))
        nextBp.items
          .slice()
          .sort((a, b) => (Number(a.season) || 1) - (Number(b.season) || 1))
          .forEach(it => {
            if (it.script_id && sidsExist.has(it.script_id) && !orderedScriptIds.includes(it.script_id)) {
              orderedScriptIds.push(it.script_id)
            }
          })
        if (orderedScriptIds.length) {
          await post(`/api/projects/${encodeURIComponent(pid)}/scripts/reorder`, { script_ids: orderedScriptIds })
          if (onReloadScripts) await onReloadScripts()
        }
      }
      toast('分集蓝图已保存' + (withReorder ? '，已同步正式剧本顺序与编号' : ''))
    } catch (e) {
      toast('保存失败：' + (e?.message || e))
    } finally {
      setSaving(false)
    }
  }

  const moveItem = async (idx, delta) => {
    const arr = seasonItems.slice()
    const j = idx + delta
    if (j < 0 || j >= arr.length) return
    const tmp = arr[idx]; arr[idx] = arr[j]; arr[j] = tmp
    const nextBp = { ...bp, items: [...(bp.items || []).filter(it => (Number(it.season) || 1) !== season), ...arr] }
    setBp(nextBp)
    setDirty(false)
    await persist(nextBp, true)
  }

  const removeItem = async (it) => {
    const linked = it.script_id && scripts.some(s => s.id === it.script_id)
    const tip = linked
      ? '确定从蓝图中移除这条大纲吗？（只移除规划条目，不会删除已存在的正式剧本，删除剧本请到短剧工作室操作）'
      : '确定移除这条分集大纲吗？'
    if (!(await uiConfirm(tip))) return
    const nextBp = { ...bp, items: (bp.items || []).filter(x => x.id !== it.id) }
    await persist(nextBp, false)
  }

  const materializeAndExpand = async (it) => {
    if (!String(it.outline || '').trim()) { toast('请先填写本集的剧情梗概，再落为正式剧集'); return }
    setSaving(true)
    try {
      const noInSeason = seasonItems.findIndex(x => x.id === it.id) + 1
      const subTitle = String(it.title || '').trim()
      const title = `第${noInSeason}集` + (subTitle ? ` ${subTitle}` : '')
      const row = await post(`/api/projects/${encodeURIComponent(pid)}/scripts`, { title, content: String(it.outline).trim() })
      if (!row || !row.id) throw new Error('创建剧集未返回 id')
      const nextItems = (bp.items || []).map(x => x.id === it.id ? { ...x, script_id: row.id } : x)
      const nextBp = { ...bp, items: nextItems }
      await onSaveBlueprint(nextBp)
      setBp(nextBp)
      setDirty(false)
      if (onReloadScripts) await onReloadScripts()
      toast('已落为正式剧集初稿，正在带你去短剧工作室扩写…')
      const docPrompt = `请根据本集的创作大纲把当前剧本初稿扩写成一集完整的短剧剧本正文（剧情紧凑、台词自然、保留核心情节，结尾强化悬念钩子），并直接把成稿展示给我确认后再替换保存。\n本集小标题：${subTitle || '无'}\n剧情梗概：${it.outline}\n结尾钩子：${it.hook || '自由设计一个有力的悬念'}`  // 只针对本集
      if (onExpandWithDoctor) onExpandWithDoctor(row.id, docPrompt)
    } catch (e) {
      toast('落为剧集失败：' + (e?.message || e))
    } finally {
      setSaving(false)
    }
  }

  const askAiOutline = () => {
    const theme = (bp.seasons?.[season]?.theme || '').trim()
    const prompt = `请作为制片统筹助理，为当前项目第 ${season} 季规划本季的连续剧分集大纲（先调 get_project_stats 和 get_blueprint 看看已有剧集与大纲，避免重复）。${theme ? `本季主线主题是：「${theme}」。` : ''}请一次规划 8~12 集左右的本集剧情梗概与结尾钩子（每集标题精炼有吸引力，梗概 50~100 字，钩子 20~40 字），调用 create_blueprint_items（season=${season}）写入本季蓝图，不要直接创建正式剧本正文。`
    if (onAskAgent) onAskAgent(prompt)
  }

  return (
    <div className="phub-bp-wrap">
      <div className="phub-card phub-bp-toolbar">
        <div className="phub-bp-seasons">
          {seasonNums.map(sn => (
            <button key={sn} type="button" className={'phub-btn sm' + (season === sn ? ' primary' : '')} onClick={() => setSeason(sn)}>第 {sn} 季</button>
          ))}
          <button type="button" className="phub-btn sm" onClick={addSeason} title="新增一季规划">＋ 加一季</button>
        </div>
        <input className="phub-input" style={{ flex: 1, minWidth: 200 }} placeholder={`第 ${season} 季主线主题（例如：废柴逆袭、夺回家产）`}
          value={bp.seasons?.[season]?.theme || ''}
          onChange={e => { setBp({ ...bp, seasons: { ...(bp.seasons || {}), [season]: { ...(bp.seasons?.[season] || {}), theme: e.target.value } } }); setDirty(true) }}
          onInput={() => setDirty(true)} />
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="phub-btn sm" onClick={askAiOutline}>✦ AI 规划本季大纲</button>
          <button type="button" className="phub-btn sm" onClick={addItem}>＋ 手动加一集</button>
          <button type="button" className={'phub-btn sm' + (dirty ? ' primary' : '')} disabled={saving || !dirty} onClick={() => persist(bp, true)}>
            {saving ? '保存中…' : (dirty ? '保存蓝图并同步顺序' : '已保存')}
          </button>
        </div>
      </div>

      <div className="phub-bp-tipbar">
        这里只做季集规划与分集大纲（梗概 / 钩子），不占正式集数、不写剧本正文。已关联正式剧本的条目，用「↑ ↓」调顺序时会同步重排短剧工作室里的剧本顺序与「第N集」编号。
      </div>

      <div className="phub-bp-grid">
        {seasonItems.map((it, idx) => {
          const linkedSc = it.script_id ? scripts.find(s => s.id === it.script_id) : null
          const st = linkedSc
            ? ((Number(linkedSc.chars) || 0) > 50 ? { text: `已建剧本 · ${linkedSc.chars} 字`, cls: 'ok' } : { text: '已建初稿 · 待扩写', cls: 'warn' })
            : (it.script_id ? { text: '关联剧本已删除', cls: 'bad' } : { text: '纯大纲 · 未落剧本', cls: 'mut' })
          return (
            <div key={it.id} className="phub-bp-card">
              <div className="phub-bp-card-hd">
                <span className="phub-pill">第 {season} 季 · 第 {idx + 1} 集</span>
                <span className={'phub-pill ' + (st.cls === 'ok' ? 'ok' : st.cls === 'warn' ? 'warn' : 'mut')} style={st.cls === 'bad' ? { color: '#ff7b7f' } : undefined}>{st.text}</span>
              </div>
              <input className="phub-input" placeholder="本集小标题（如：雨夜重逢，不含第几集）" value={it.title || ''} onChange={e => updateItem(it.id, { title: e.target.value })} />
              <textarea className="phub-textarea" rows={3} placeholder="本集剧情梗概（50~100 字，讲清楚本集发生什么）" value={it.outline || ''} onChange={e => updateItem(it.id, { outline: e.target.value })} />
              <input className="phub-input" placeholder="本集结尾钩子 / 爽点（可选）" value={it.hook || ''} onChange={e => updateItem(it.id, { hook: e.target.value })} />
              <div className="phub-bp-card-ft">
                <div style={{ display: 'flex', gap: 4 }}>
                  <button type="button" className="phub-btn sm" disabled={idx === 0 || saving} title="上移（保存并同步正式剧本顺序）" onClick={() => moveItem(idx, -1)}>↑</button>
                  <button type="button" className="phub-btn sm" disabled={idx === seasonItems.length - 1 || saving} title="下移（保存并同步正式剧本顺序）" onClick={() => moveItem(idx, 1)}>↓</button>
                  <button type="button" className="phub-btn sm" onClick={() => removeItem(it)}>移除</button>
                </div>
                {linkedSc ? (
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <button type="button" className="phub-btn sm" onClick={() => onExpandWithDoctor && onExpandWithDoctor(linkedSc.id, `请根据以下大纲参考，优化/扩写当前这一集剧本正文（保留原有人设与亮点，补强大纲要点：${it.outline || '结合现有正文'}；结尾钩子：${it.hook || '自由强化'}），写出可直接替换的成稿供我确认。`)}>按大纲精修</button>
                    <button type="button" className="phub-btn primary sm" onClick={() => onGoWrite && onGoWrite(linkedSc.id)}>去短剧工作室写正文 →</button>
                  </div>
                ) : (
                  <button type="button" className="phub-btn primary sm" disabled={saving} onClick={() => materializeAndExpand(it)}>落为剧集并去扩写 →</button>
                )}
              </div>
            </div>
          )
        })}
        {!seasonItems.length && (
          <div className="phub-card phub-bp-empty">
            <div style={{ fontSize: 14, fontWeight: 600, marginBottom: 6 }}>第 {season} 季还没有分集大纲</div>
            <p className="phub-card-p">可点上方「✦ AI 规划本季大纲」让制片助理生成整季分集梗概，或「＋ 手动加一集」自己填写。</p>
          </div>
        )}
      </div>
    </div>
  )
}
