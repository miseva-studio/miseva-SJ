import React, { useMemo, useState } from 'react'
import { AESTHETIC_CATS, AESTHETIC_LIST } from '../aestheticPresets.js'
import '../aestheticPicker.css'

export default function AestheticPicker({ value, onSelect }) {
  const [q, setQ] = useState('')
  const [cat, setCat] = useState(() => {
    const hit = AESTHETIC_LIST.find(p => p.name === value)
    return hit ? hit.cat : 'featured'
  })

  const catCounts = useMemo(() => {
    const m = { featured: AESTHETIC_LIST.filter(p => p.featured).length, all: AESTHETIC_LIST.length }
    for (const p of AESTHETIC_LIST) m[p.cat] = (m[p.cat] || 0) + 1
    return m
  }, [])

  const needle = q.trim().toLowerCase()
  const shown = useMemo(() => {
    if (needle) {
      return AESTHETIC_LIST.filter(p => {
        const catLabel = (AESTHETIC_CATS.find(c => c.key === p.cat) || {}).label || ''
        return (p.name + ' ' + p.note + ' ' + catLabel).toLowerCase().includes(needle)
      })
    }
    if (cat === 'all') return AESTHETIC_LIST
    if (cat === 'featured') return AESTHETIC_LIST.filter(p => p.featured)
    return AESTHETIC_LIST.filter(p => p.cat === cat)
  }, [needle, cat])

  const curInLib = AESTHETIC_LIST.some(p => p.name === value)
  const shownHasCur = shown.some(p => p.name === value)

  return (
    <div className="ae-wrap">
      <div className="ae-topbar">
        <div className="ae-special">
          <button type="button" className={'ae-chip ae-special-chip' + (value === 'free' ? ' on' : '')}
            onClick={() => onSelect({ aesthetic: 'free', styleNote: '' })} title="不指定固定画风，按剧本与素材自由决定画面风格">自由风格</button>
          <button type="button" className={'ae-chip ae-special-chip' + (value === 'custom' || (!curInLib && value && value !== 'free') ? ' on' : '')}
            onClick={() => onSelect({ aesthetic: 'custom' })} title="点选后在下方「画风说明」中输入自己的画风关键词">＋ 自定义画风</button>
          {!curInLib && value && value !== 'free' && value !== 'custom' && (
            <span className="ae-cur-tag">当前：{value}</span>
          )}
        </div>
        <div className="ae-search">
          <input value={q} onChange={e => setQ(e.target.value)} placeholder={`搜索 ${AESTHETIC_LIST.length} 种画风（水墨 / 赛博 / 黏土 / 港风…）`} />
          {q && <button type="button" className="ae-clear" onClick={() => setQ('')} title="清空">✕</button>}
        </div>
      </div>

      <div className="ae-cats">
        {AESTHETIC_CATS.map(c => (
          <button key={c.key} type="button"
            className={'ae-cat-btn' + (!needle && cat === c.key ? ' on' : '')}
            onClick={() => { setCat(c.key); setQ('') }}>
            {c.label}<span className="ae-cat-n">{catCounts[c.key] || 0}</span>
          </button>
        ))}
      </div>

      <div className="ae-sub">
        <span>{needle ? `关键词「${q.trim()}」匹配 ${shown.length} 种` : `当前分类 ${shown.length} 种，点击即应用并填入下方画风说明`}</span>
        {value && value !== 'free' && curInLib && !shownHasCur && (
          <button type="button" className="ae-jump-cur" onClick={() => { setQ(''); const p = AESTHETIC_LIST.find(x => x.name === value); if (p) setCat(p.cat) }}>定位当前已选「{value}」</button>
        )}
      </div>

      <div className="ae-grid">
        {shown.map(p => (
          <button key={p.name} type="button"
            className={'ae-chip' + (value === p.name ? ' on' : '')}
            title={p.note}
            onClick={() => onSelect({ aesthetic: p.name, styleNote: p.note })}>
            {p.name}
          </button>
        ))}
        {!shown.length && <div className="ae-empty">没有匹配的画风，换个关键词试试，或点「＋ 自定义画风」直接填写。</div>}
      </div>
    </div>
  )
}
