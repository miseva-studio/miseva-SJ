import React, { useEffect, useMemo, useState } from 'react'

/* 接口配置 · 07 内置写作与优化规则（仿影核 cc-rule-library：3 列可展开卡片，展开后占满整行） */
const RLIB_SCOPE = {
  '规则适用范围': '规则冲突处理方式；所有写作任务生效',
  '作品类型与赛道': '按作品类型切换写作口径（国内剧 / 海外剧 / 解说 / 其他）',
  '剧本与对白': '剧本、分集、对白、改稿类写作任务',
  '视频提示词写法': '导演台生成 / 修正视频提示词',
  '提示词优化': '智能优化与定向修正时保留原稿',
  '图片与素材': '资产卡描述优化、提取与生成参考图',
}

export default function RulesPanel(P) {
  const { msg, setMsg, rulesSel, setRulesSel, saveRules, settings, setSub } = P
  const [q, setQ] = useState('')
  const [view, setView] = useState('guidance')
  const [cat, setCat] = useState('')
  const [openMap, setOpenMap] = useState({})
  const [editId, setEditId] = useState('')
  const [editVal, setEditVal] = useState('')

  const catalog = settings?.rule_catalog || {}
  const rules = settings?.rules || rulesSel || {}
  const texts = rulesSel?.writing_texts || rules.writing_texts || {}
  const choices = rulesSel?.writing_choices || rules.writing_choices || {}

  const entries = useMemo(() => {
    const out = []
    for (const g of (catalog.writing || [])) {
      for (const it of (g.items || [])) {
        const custom = texts[it.id] !== undefined && String(texts[it.id]).trim() !== ''
        const opts = (it.opts || []).length ? it.opts : ['']
        const chosen = choices[it.id] || it.default || opts[0]
        /* 「规则适用范围」的选项是互斥处理方式，不拆成多张卡；其余“篇幅/强度”类选项按影核拆成多张卡 */
        const single = g.cat === '规则适用范围'
        const variants = single ? [chosen] : opts
        for (const v of variants) {
          const tk = it.id + '::' + v
          const hasCustom = (texts[tk] !== undefined && String(texts[tk]).trim() !== '') || custom
          const content = (texts[tk] !== undefined && String(texts[tk]).trim() !== '')
            ? String(texts[tk])
            : (custom ? String(texts[it.id]) : String((it.opt_texts && it.opt_texts[v]) || it.text || ''))
          out.push({
            id: 'writing:' + it.id + ':' + v, kind: 'writing', group: g.cat, label: it.title || it.id,
            variant: v || '', scope: '适用范围：' + (RLIB_SCOPE[g.cat] || g.cat),
            source: '内置写作规则 · app/rules.py' + (hasCustom ? '（已自定义）' : ''),
            content, readable: true, implementation: false, edit: 'rules', raw: it, opt: v, chosen, single,
          })
        }
      }
    }
    for (const p of (catalog.presets || [])) {
      out.push({
        id: 'preset:' + p.id, kind: 'preset', group: '预设 · ' + (p.cat || '预设'), label: p.name || p.id,
        variant: '', scope: p.desc || '', source: '内置预设 · app/preset_pack.py',
        content: String(p.prompt || p.desc || ''), readable: false, implementation: false, edit: 'presets', raw: p, opt: '',
      })
    }
    for (const c of (catalog.checks || [])) {
      out.push({
        id: 'check:' + c.id, kind: 'check', group: '检查规则',
        label: (c.code || '') + ' · ' + (c.title || ''), variant: c.cat || '',
        scope: c.desc || '', source: '内置检查 · app/preset_engine.py · 等级 ' + (c.level || 'WARN'),
        content: [c.code, c.title, c.desc].filter(Boolean).join('\n'),
        readable: false, implementation: true, edit: 'checks', raw: c, opt: '',
      })
    }
    return out
  }, [catalog, texts, choices])

  const selected = useMemo(() => {
    if (view === 'guidance') return entries.filter(e => e.kind === 'writing')
    if (view === 'implementation') return entries.filter(e => e.implementation)
    return entries
  }, [entries, view])

  const cats = useMemo(() => [...new Set(selected.map(e => e.group))], [selected])
  useEffect(() => { if (cat && !cats.includes(cat)) setCat('') }, [cats, cat])

  const term = q.trim().toLowerCase()
  const groups = useMemo(() => {
    const map = new Map()
    let visible = 0
    for (const e of selected) {
      if (cat && e.group !== cat) continue
      if (term && !`${e.label} ${e.variant} ${e.group} ${e.source} ${e.scope} ${e.content}`.toLowerCase().includes(term)) continue
      if (!map.has(e.group)) map.set(e.group, [])
      map.get(e.group).push(e)
      visible++
    }
    return { list: [...map.entries()], visible }
  }, [selected, cat, term])

  const visibleIds = groups.list.flatMap(([, arr]) => arr.map(e => e.id))
  const expandAll = () => { const m = {}; visibleIds.forEach(id => { m[id] = true }); setOpenMap(m) }
  const collapseAll = () => { setOpenMap({}); setEditId('') }
  const setOpen = (id, o) => setOpenMap(m => (!!m[id] === o ? m : { ...m, [id]: o }))
  const copyText = async (txt) => {
    try { await navigator.clipboard.writeText(txt || ''); if (setMsg) setMsg('已复制完整内容') }
    catch (e) { if (setMsg) setMsg('可选中上面的全文复制') }
  }
  const startEdit = (e) => {
    if (editId === e.id) { setEditId(''); return }
    setEditId(e.id)
    setEditVal(e.content || '')
  }
  const jumpEdit = (e) => {
    if (e.kind === 'checks') { if (setSub) setSub('checks'); return }
    if (e.kind === 'presets') { if (setSub) setSub('presets'); return }
    startEdit(e)
  }
  const saveRule = (e) => {
    const it = e.raw || {}
    // 保存时把当前卡片的篇幅设为该规则的启用篇幅
    const key = (!e.single && it.opt_texts) ? (it.id + '::' + e.opt) : it.id
    saveRules({ writing_texts: { ...texts, [key]: editVal }, writing_choices: { ...choices, [it.id]: e.opt || it.default || ((it.opts || [])[0] || '') } }, '规则已保存')
  }
  const resetRule = (e) => {
    const it = e.raw || {}
    const nt = { ...texts }; delete nt[it.id]; delete nt[it.id + '::' + e.opt]
    const nc = { ...choices }; delete nc[it.id]
    setEditVal(String((it.opt_texts && it.opt_texts[e.opt]) || it.text || ''))
    saveRules({ writing_texts: nt, writing_choices: nc }, '已恢复该规则默认')
  }
  const chooseVariant = (e) => {
    const it = e.raw || {}
    if (!e.opt || e.single || choices[it.id] === e.opt) return
    saveRules({ writing_choices: { ...choices, [it.id]: e.opt } }, '已选择「' + e.opt + '」作为该规则的启用篇幅')
  }

  return (
    <section className="rlib" aria-label="内置规则全文">
      {view === "cine402" ? (<CineCatalogBrowser />) : (<>

      <div className="rlib-filters">
        <input className="rlib-input" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="搜索规则名称或正文" aria-label="搜索内置规则全文" />
        <select className="rlib-input" value={view} onChange={e => { setView(e.target.value); setCat(''); setOpenMap({}); setEditId('') }} aria-label="规则展示范围">
          <option value="guidance">写作与优化规则</option>
          <option value="all">全部规则与预设</option>
          <option value="implementation">执行代码全文</option>
          <option value="cine402">参考全量目录（402项·含子级树）</option>
        </select>
        <select className="rlib-input" value={cat} onChange={e => setCat(e.target.value)} aria-label="规则分类">
          <option value="">全部分类</option>
          {cats.map(c => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>
      <div className="rlib-bar">
        <span className="rlib-count" role="status">显示 {groups.visible} 项 / 共 {entries.length} 项{msg ? ' · ' + msg : ''}</span>
        <div className="rlib-actions">
          <button className="btn small" disabled={!groups.visible} onClick={expandAll}>展开结果</button>
          <button className="btn small" disabled={!groups.visible} onClick={collapseAll}>收起结果</button>
        </div>
      </div>
      <div className="rlib-results" role="region" aria-label="规则目录">
        {!groups.visible && <p className="rlib-empty">没有找到规则。可以换个关键词，或选择其他范围。</p>}
        {groups.list.map(([name, arr]) => (
          <section className="rlib-group" key={name}>
            <h3 className="rlib-group-t">{name}<span className="rlib-count">{arr.length} 项</span></h3>
            <div className="rlib-grid">
              {arr.map(e => {
                const open = !!openMap[e.id]
                const editing = editId === e.id && e.kind === 'writing'
                const it = e.raw || {}
                return (
                  <details className="rlib-entry" key={e.id} open={open}
                    onToggle={ev => { const o = ev.currentTarget.open; setOpen(e.id, o); if (!o && editId === e.id) setEditId('') }}>
                    <summary>
                      <span className="rlib-entry-title">{e.label}</span>
                      {e.variant && <span className="rlib-entry-variant">{e.variant}</span>}
                    </summary>
                    <div className="rlib-entry-body">
                      {e.scope && <p className="rlib-entry-scope">{e.scope}</p>}
                      <p className="rlib-entry-source">来源 · {e.source}</p>
                      {e.implementation
                        ? <details className="rlib-entry-code"><summary className="rlib-code-sum">查看执行代码</summary><pre className="rlib-entry-text">{e.content}</pre></details>
                        : <pre className="rlib-entry-text">{e.content}</pre>}
                      {editing && (
                        <div className="rlib-edit">
                          <div className="rlib-edit-row">
                            {e.single
                              ? <>
                                <span>当前选项</span>
                                <select value={choices[it.id] || e.chosen} onChange={ev => saveRules({ writing_choices: { ...choices, [it.id]: ev.target.value } }, '已切换规则选项')}>
                                  {(it.opts || []).map(o => <option key={o}>{o}</option>)}
                                </select>
                              </>
                              : <>
                                <span>启用篇幅</span>
                                <b>{e.opt || '默认'}</b>
                                {choices[it.id] !== e.opt && <button className="btn small" onClick={() => chooseVariant(e)}>用这一篇幅</button>}
                                {choices[it.id] === e.opt && <em className="rlib-edit-on">当前启用</em>}
                              </>}
                          </div>
                          <textarea className="rlib-edit-ta" rows={4} value={editVal} onChange={ev => setEditVal(ev.target.value)} aria-label="规则正文" />
                          <div className="rlib-edit-btns">
                            <button className="btn small primary" onClick={() => saveRule(e)}>保存本规则</button>
                            <button className="btn small" onClick={() => resetRule(e)}>恢复默认</button>
                            <button className="btn small" onClick={() => setEditId('')}>收起编辑</button>
                          </div>
                        </div>
                      )}
                      <div className="rlib-entry-actions">
                        <button className="btn small" onClick={() => copyText(e.content)}>复制完整内容</button>
                        {e.kind === 'writing' && <button className="btn small" onClick={() => startEdit(e)}>{editing ? '收起编辑' : '编辑本规则'}</button>}
                        {e.edit && e.kind !== 'writing' && <button className="btn small" onClick={() => jumpEdit(e)}>打开对应编辑入口</button>}
                      </div>
                    </div>
                  </details>
                )
              })}
            </div>
          </section>
        ))}
      </div>
    
      </>)}
    </section>
  )
}

/* __CINE_CATALOG_BROWSER__: 参考 402 条全量四层目录（环节页签 -> group 分类 -> 条目 -> 子级树/原文） */
function CineJNode({ name, value, depth }) {
  const [open, setOpen] = useState(depth < 1)
  const isObj = value !== null && typeof value === 'object'
  if (!isObj) {
    const txt = String(value === undefined ? 'undefined' : value)
    return (
      <div style={{ display: 'flex', gap: 8, padding: '3px 0', fontSize: 12, lineHeight: 1.6, borderBottom: '1px solid rgba(120,160,200,0.07)' }}>
        <span style={{ color: '#8fb8d8', minWidth: 110, flexShrink: 0, wordBreak: 'break-all' }}>{name}</span>
        <span style={{ color: '#e4eef8', whiteSpace: 'pre-wrap', wordBreak: 'break-word', flex: 1 }}>{txt}</span>
      </div>
    )
  }
  const isArr = Array.isArray(value)
  const keys = isArr ? value.map((_, i) => i) : Object.keys(value)
  return (
    <div style={{ marginLeft: depth === 0 ? 0 : 14, borderLeft: depth === 0 ? 'none' : '1px solid rgba(120,160,200,0.16)', paddingLeft: depth === 0 ? 0 : 10, marginTop: 2 }}>
      <div onClick={() => setOpen(o => !o)} style={{ cursor: 'pointer', fontSize: 12, color: '#7fd3ff', padding: '4px 0', userSelect: 'none' }}>
        <span style={{ display: 'inline-block', width: 16 }}>{open ? '▾' : '▸'}</span>
        <b>{name}</b>
        <span style={{ color: '#9ab2c6', marginLeft: 8 }}>{isArr ? `数组 · ${keys.length} 项` : `对象 · ${keys.length} 个子字段`}</span>
      </div>
      {open && keys.map(k => (
        <CineJNode key={String(k)} name={isArr ? `[${k}]` : String(k)} value={value[k]} depth={depth + 1} />
      ))}
    </div>
  )
}

function CineCatalogBrowser() {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  const [stage, setStage] = useState('script')
  const [q, setQ] = useState('')
  const [openG, setOpenG] = useState({})
  const [selId, setSelId] = useState('')
  const [mode, setMode] = useState('tree')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    let alive = true
    fetch('/api/cinecore-catalog').then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
      .then(d => { if (alive) setData(Array.isArray(d.entries) ? d.entries : []) })
      .catch(e => { if (alive) setErr(String(e.message || e)) })
    return () => { alive = false }
  }, [])

  if (err) return <div style={{ padding: 20, color: '#ff9c9c' }}>读取参考全量目录失败：{err}</div>
  if (!data) return <div style={{ padding: 24, color: 'var(--muted, #9ab2c6)' }}>正在加载 402 条参考全量目录与子级原文…</div>

  const stages = [['script', '剧本写作'], ['prompt', '提示词与底座'], ['visual', '视觉与生图'], ['sources', '规则来源索引']]
  const ql = q.trim().toLowerCase()
  const matchQ = e => !ql || [e.id, e.label, e.group, e.source, e.scope, e.content].filter(Boolean).join('\n').toLowerCase().includes(ql)
  const stageCounts = {}
  stages.forEach(([k]) => { stageCounts[k] = data.filter(e => e.stage === k && matchQ(e)).length })
  let curStage = stage
  if (ql && !stageCounts[curStage] && stages.some(([k]) => stageCounts[k] > 0)) {
    curStage = stages.find(([k]) => stageCounts[k] > 0)[0]
  }
  const inStage = data.filter(e => e.stage === curStage && matchQ(e))
  const groupMap = new Map()
  inStage.forEach(e => { const g = e.group || '未分组'; if (!groupMap.has(g)) groupMap.set(g, []); groupMap.get(g).push(e) })
  const cur = data.find(e => e.id === selId) || inStage[0] || null

  let parsedContent = null
  let isJson = false
  if (cur) {
    try { parsedContent = JSON.parse(cur.content); isJson = true } catch (e) { isJson = false }
  }

  const copyText = () => {
    const txt = cur ? (cur.content || '') : ''
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1800) }).catch(() => {})
    }
  }

  const gKeys = Array.from(groupMap.keys())
  return (
    <div style={{ padding: '4px 0' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginBottom: 12 }}>
        {stages.map(([k, lb]) => (
          <button key={k} className={'btn small' + (curStage === k ? ' primary' : '')} onClick={() => { setStage(k); setSelId('') }}
            style={{ fontWeight: 'inherit', borderColor: curStage === k ? '#48c6ef' : undefined, color: curStage === k ? '#8fe3ff' : undefined }}>
            {lb}（{stageCounts[k]}）
          </button>
        ))}
        <input className="rlib-input" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder="跨全库搜索 402 条名称、分组、正文、子字段…"
          style={{ flex: 1, minWidth: 220, marginLeft: 'auto' }} />
      </div>
      <div style={{ fontSize: 12, color: 'var(--muted, #9ab2c6)', marginBottom: 10 }}>
        全库共 {data.length} 项（51 个分组，含全部子级字段、预设 JSON 与只读源码原文）· 当前环节 {inStage.length} 项。代码与参数类条目仅作查阅，不会作为提示词发给模型。
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(260px, 34%) 1fr', gap: 14, alignItems: 'start' }}>
        <div style={{ maxHeight: '68vh', overflowY: 'auto', border: '1px solid rgba(120,160,200,0.2)', borderRadius: 8, padding: 8, background: 'rgba(10,22,36,0.45)' }}>
          {!gKeys.length && <div style={{ padding: 16, color: 'var(--muted)' }}>当前条件下没有匹配条目</div>}
          {gKeys.map((g, gi) => {
            const arr = groupMap.get(g)
            const isOpen = openG[g] !== undefined ? openG[g] : (gi === 0 || !!ql)
            return (
              <div key={g} style={{ marginBottom: 6 }}>
                <div onClick={() => setOpenG(m => ({ ...m, [g]: !isOpen }))}
                  style={{ cursor: 'pointer', padding: '7px 9px', fontSize: 13, fontWeight: 500, color: '#bfe7ff', background: 'rgba(40,90,130,0.22)', borderRadius: 6, display: 'flex', justifyContent: 'space-between' }}>
                  <span>{isOpen ? '▾ ' : '▸ '}{g}</span>
                  <span style={{ color: '#8fb0c8', fontSize: 12 }}>{arr.length} 项</span>
                </div>
                {isOpen && (
                  <div style={{ padding: '4px 0 2px 10px' }}>
                    {arr.map(e => {
                      const active = cur && cur.id === e.id
                      return (
                        <div key={e.id} onClick={() => { setSelId(e.id); setCopied(false) }}
                          style={{ cursor: 'pointer', padding: '6px 9px', margin: '2px 0', borderRadius: 5, fontSize: 12, lineHeight: 1.45, background: active ? 'rgba(72,198,239,0.2)' : 'transparent', color: active ? '#9ce8ff' : '#dde9f3', border: active ? '1px solid rgba(72,198,239,0.5)' : '1px solid transparent' }}>
                          {e.label}
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            )
          })}
        </div>
        <div style={{ minHeight: 420, border: '1px solid rgba(120,160,200,0.2)', borderRadius: 8, padding: 14, background: 'rgba(10,22,36,0.45)' }}>
          {!cur ? <div style={{ color: 'var(--muted)' }}>请选择左侧条目查看完整原文与子级字段。</div> : (
            <>
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 10, alignItems: 'flex-start', borderBottom: '1px solid rgba(120,160,200,0.16)', paddingBottom: 10, marginBottom: 10 }}>
                <div>
                  <div style={{ fontSize: 15, fontWeight: 600, color: '#ecf6ff' }}>{cur.label}</div>
                  <div style={{ fontSize: 11, color: '#8fb0c8', marginTop: 4, wordBreak: 'break-all' }}>{cur.id}{cur.source ? ' · 来源：' + cur.source : ''}</div>
                </div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  <button className="btn small" onClick={() => setMode('tree')} style={{ borderColor: mode === 'tree' ? '#48c6ef' : undefined, color: mode === 'tree' ? '#8fe3ff' : undefined }}>子级树视图</button>
                  <button className="btn small" onClick={() => setMode('raw')} style={{ borderColor: mode === 'raw' ? '#48c6ef' : undefined, color: mode === 'raw' ? '#8fe3ff' : undefined }}>原文全文</button>
                  <button className="btn small" onClick={copyText}>{copied ? '已复制 ✓' : '复制全文'}</button>
                </div>
              </div>
              {cur.scope && (
                <div style={{ fontSize: 12, color: '#c8d9e8', background: 'rgba(50,90,120,0.18)', padding: '8px 10px', borderRadius: 6, marginBottom: 10, lineHeight: 1.6 }}>
                  <b>适用范围与边界：</b>{cur.scope}
                </div>
              )}
              <div style={{ maxHeight: '58vh', overflowY: 'auto' }}>
                {mode === 'raw' ? (
                  <pre style={{ margin: 0, whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 12, lineHeight: 1.65, color: '#e2edf7', fontFamily: 'inherit' }}>{cur.content}</pre>
                ) : (isJson ? (
                  <CineJNode name="内容根节点" value={parsedContent} depth={0} />
                ) : (
                  <div>
                    <div style={{ fontSize: 11, color: '#9ab2c6', marginBottom: 8 }}>该条目为纯文本/源码原文（非 JSON），以下展示完整原文：</div>
                    <pre style={{ margin: 0, whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontSize: 12, lineHeight: 1.65, color: '#e2edf7', fontFamily: 'inherit' }}>{cur.content}</pre>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
