import React, { useEffect, useMemo, useRef, useState } from 'react'
import { HC_SECTIONS, HC_FAQS, HC_HOT_KEYWORDS, HC_FLOW_STEPS } from '../helpCenterData.js'
import '../helpCenter.css'

// 纯 React 节点高亮关键词，不拼接 HTML，安全防注入
function Hi({ text, kw }) {
  const s = String(text == null ? '' : text)
  const q = (kw || '').trim()
  if (!q) return s
  const low = s.toLowerCase()
  const needle = q.toLowerCase()
  const parts = []
  let pos = 0
  let k = 0
  while (pos <= s.length) {
    const idx = low.indexOf(needle, pos)
    if (idx < 0) { parts.push(s.slice(pos)); break }
    if (idx > pos) parts.push(s.slice(pos, idx))
    parts.push(<mark className="hc-mark" key={k++}>{s.slice(idx, idx + q.length)}</mark>)
    pos = idx + q.length
  }
  return <>{parts}</>
}

const articleHay = (a) => [
  a.title, a.summary, (a.tags || []).join(' '),
  ...(a.points || []), ...(a.steps || []), ...(a.tips || []), ...(a.warns || []),
  ...((a.table && a.table.headers) || []),
  ...((a.table && a.table.rows) || []).flat(),
].filter(Boolean).join('\n').toLowerCase()

const faqHay = (f) => [f.q, f.a, (f.tags || []).join(' ')].filter(Boolean).join('\n').toLowerCase()

function goView(view) {
  location.hash = '#/' + view
}

export default function HelpCenter({ query = '' }) {
  const initParams = useMemo(() => {
    try {
      const sp = new URLSearchParams(query || '')
      return { q: sp.get('q') || '', cat: sp.get('cat') || '' }
    } catch (e) { return { q: '', cat: '' } }
  }, [query])
  const [kw, setKw] = useState(initParams.q)
  const [activeSec, setActiveSec] = useState(initParams.cat || 'start')
  const [openFaqs, setOpenFaqs] = useState(() => new Set())
  const [closedFaqs, setClosedFaqs] = useState(() => new Set())
  const inputRef = useRef(null)
  const searching = kw.trim().length > 0
  const needle = kw.trim().toLowerCase()

  useEffect(() => {
    setKw(initParams.q)
    if (initParams.cat) {
      setActiveSec(initParams.cat)
      const t = setTimeout(() => {
        const el = document.getElementById('hc-sec-' + initParams.cat)
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }, 120)
      return () => clearTimeout(t)
    }
  }, [initParams])

  const filteredSections = useMemo(() => {
    return HC_SECTIONS.map(sec => ({
      ...sec,
      articles: searching ? sec.articles.filter(a => articleHay(a).includes(needle)) : sec.articles,
    })).filter(sec => sec.articles.length > 0)
  }, [searching, needle])

  const filteredFaqs = useMemo(() => {
    return HC_FAQS.map((f, idx) => ({ ...f, _idx: idx })).filter(f => !searching || faqHay(f).includes(needle))
  }, [searching, needle])

  const totalArticles = HC_SECTIONS.reduce((s, x) => s + x.articles.length, 0)
  const matchedArticleCount = filteredSections.reduce((s, x) => s + x.articles.length, 0)
  const showEmpty = searching && matchedArticleCount === 0 && filteredFaqs.length === 0

  const scrollMainTop = (smooth = true) => {
    const root = document.querySelector('.hc-page')
    const sc = (root && root.closest('.main')) || document.querySelector('.main')
    if (sc) sc.scrollTo({ top: 0, behavior: smooth ? 'smooth' : 'auto' })
    else window.scrollTo({ top: 0, behavior: smooth ? 'smooth' : 'auto' })
  }

  const scrollToSec = (id) => {
    setActiveSec(id)
    const el = document.getElementById('hc-sec-' + id)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const toggleFaq = (idx) => {
    if (searching) {
      const isOpenNow = !closedFaqs.has(idx)
      setClosedFaqs(prev => { const n = new Set(prev); if (isOpenNow) n.add(idx); else n.delete(idx); return n })
    } else {
      setOpenFaqs(prev => { const n = new Set(prev); if (n.has(idx)) n.delete(idx); else n.add(idx); return n })
    }
  }

  const isFaqOpen = (idx) => searching ? !closedFaqs.has(idx) : openFaqs.has(idx)

  const setAllFaqs = (open) => {
    if (searching) {
      setClosedFaqs(open ? new Set() : new Set(filteredFaqs.map(f => f._idx)))
    } else {
      setOpenFaqs(open ? new Set(filteredFaqs.map(f => f._idx)) : new Set())
    }
  }

  // 监听主滚动区（.main）滚动，自动高亮左侧当前阅读分类
  useEffect(() => {
    if (searching) return
    const sc = document.querySelector('.main') || window
    const onScroll = () => {
      let cur = ''
      const ids = [...filteredSections.map(s => s.id), 'faq']
      for (const id of ids) {
        const el = document.getElementById('hc-sec-' + id)
        if (el && el.getBoundingClientRect().top <= 150) cur = id
      }
      if (cur) setActiveSec(prev => prev === cur ? prev : cur)
    }
    sc.addEventListener('scroll', onScroll, { passive: true })
    return () => sc.removeEventListener('scroll', onScroll)
  }, [filteredSections, searching])

  return (
    <div className="page hc-page">
      <div className="hc-hero">
        <div className="hc-hero-main">
          <div className="hc-hero-badge">MISEVA STUDIO · 使用手册</div>
          <h1>帮助中心</h1>
          <p>覆盖小说系统、短剧工作室、剧本医生、LTX2.5、在线生成、项目库与接口配置的全站查阅指南。</p>
          <div className="hc-hero-stats">
            <span>{HC_SECTIONS.length} 大分类</span>
            <span>{totalArticles} 篇图文指南</span>
            <span>{HC_FAQS.length} 条常见问题</span>
            <span>内容随系统功能同步更新</span>
          </div>
        </div>
        <div className="hc-search-wrap">
          <div className="hc-search-box">
            <span className="hc-search-ic">⌕</span>
            <input
              ref={inputRef}
              className="hc-search-input"
              value={kw}
              onChange={e => { setKw(e.target.value); setClosedFaqs(new Set()) }}
              placeholder="搜索帮助：试试输入「分集」「概览」「LTX2.5」「画幅」「删除小说」「接口」…"
              aria-label="搜索帮助内容"
            />
            {kw && <button type="button" className="hc-search-clear" onClick={() => setKw('')} title="清空搜索">✕</button>}
          </div>
          <div className="hc-hot-row">
            <span className="hc-hot-label">热门查找</span>
            {HC_HOT_KEYWORDS.map(k => (
              <button key={k} type="button" className={'hc-chip' + (kw.trim() === k ? ' on' : '')} onClick={() => { setKw(k); setClosedFaqs(new Set()) }}>{k}</button>
            ))}
          </div>
        </div>
      </div>

      {searching && (
        <div className="hc-result-bar">
          <span>关键词「<b>{kw.trim()}</b>」共找到 <b>{matchedArticleCount}</b> 篇相关指南、<b>{filteredFaqs.length}</b> 条常见问题{filteredFaqs.length ? '（命中问答已自动展开）' : ''}</span>
          <button type="button" className="hc-link-btn sm" onClick={() => setKw('')}>清空搜索，浏览全部</button>
        </div>
      )}

      {!searching && (
        <div className="hc-flow">
          <div className="hc-flow-head">
            <b>新手创作 7 步路线</b>
            <span>点击卡片查看该阶段详细指南，或点右上角直达功能页面</span>
          </div>
          <div className="hc-flow-grid">
            {HC_FLOW_STEPS.map(s => (
              <div key={s.n} className="hc-flow-card" onClick={() => scrollToSec(s.sec)} role="button" tabIndex={0}
                onKeyDown={e => { if (e.key === 'Enter') scrollToSec(s.sec) }}>
                <div className="hc-flow-top">
                  <span className="hc-flow-n">{s.n}</span>
                  <button type="button" className="hc-flow-go" title={'直接打开：' + s.t}
                    onClick={e => { e.stopPropagation(); goView(s.view) }}>前往 ↗</button>
                </div>
                <div className="hc-flow-t">{s.t}</div>
                <div className="hc-flow-d">{s.d}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {showEmpty ? (
        <div className="hc-empty">
          <div className="hc-empty-ic">🔎</div>
          <b>没有找到与「{kw.trim()}」相关的帮助内容</b>
          <p>换个更短的关键词试试（如「分集」「剧本」「接口」），或点击下方分类直接浏览。</p>
          <div className="hc-empty-chips">
            {HC_HOT_KEYWORDS.slice(0, 5).map(k => <button key={k} type="button" className="hc-chip" onClick={() => setKw(k)}>{k}</button>)}
            <button type="button" className="hc-chip on" onClick={() => setKw('')}>查看全部指南</button>
          </div>
        </div>
      ) : (
        <div className="hc-layout">
          <aside className="hc-side">
            <div className="hc-side-t">帮助目录</div>
            {filteredSections.map(sec => (
              <button key={sec.id} type="button" className={'hc-side-item' + (activeSec === sec.id ? ' on' : '')} onClick={() => scrollToSec(sec.id)}>
                <span className="hc-side-ic">{sec.icon}</span>
                <span className="hc-side-tx">{sec.title}</span>
                <span className="hc-side-n">{sec.articles.length}</span>
              </button>
            ))}
            {(filteredFaqs.length > 0 || !searching) && (
              <button type="button" className={'hc-side-item' + (activeSec === 'faq' ? ' on' : '')} onClick={() => scrollToSec('faq')}>
                <span className="hc-side-ic">❓</span>
                <span className="hc-side-tx">常见问题 FAQ</span>
                <span className="hc-side-n">{filteredFaqs.length}</span>
              </button>
            )}
            <div className="hc-side-foot">
              <button type="button" onClick={() => scrollMainTop(true)}>↑ 回到顶部搜索</button>
            </div>
          </aside>

          <div className="hc-main">
            {filteredSections.map(sec => (
              <section key={sec.id} id={'hc-sec-' + sec.id} className="hc-sec">
                <div className="hc-sec-head">
                  <span className="hc-sec-icon">{sec.icon}</span>
                  <div>
                    <h2>{sec.title}</h2>
                    <p>{sec.desc}</p>
                  </div>
                  <span className="hc-sec-count">{sec.articles.length} 篇</span>
                </div>

                <div className="hc-cards">
                  {sec.articles.map(a => (
                    <article key={a.id} className="hc-card">
                      <div className="hc-card-head">
                        <div className="hc-card-tt">
                          <h3><Hi text={a.title} kw={kw} /></h3>
                          {a.tags && <div className="hc-tags">{a.tags.slice(0, 6).map(t => <span key={t} className="hc-tag"><Hi text={t} kw={kw} /></span>)}</div>}
                        </div>
                        {a.link && (
                          <button type="button" className="hc-go-btn" onClick={() => goView(a.link.view)}>{a.link.label} →</button>
                        )}
                      </div>
                      {a.summary && <p className="hc-summary"><Hi text={a.summary} kw={kw} /></p>}

                      {a.steps && (
                        <ol className="hc-steps">
                          {a.steps.map((s, i) => <li key={i}><Hi text={s} kw={kw} /></li>)}
                        </ol>
                      )}

                      {a.points && (
                        <ul className="hc-points">
                          {a.points.map((p, i) => <li key={i}><Hi text={p} kw={kw} /></li>)}
                        </ul>
                      )}

                      {a.table && (
                        <div className="hc-table-wrap">
                          <table className="hc-table">
                            <thead><tr>{a.table.headers.map((h, i) => <th key={i}><Hi text={h} kw={kw} /></th>)}</tr></thead>
                            <tbody>
                              {a.table.rows.map((r, ri) => (
                                <tr key={ri}>{r.map((c, ci) => <td key={ci}><Hi text={c} kw={kw} /></td>)}</tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}

                      {a.tips && a.tips.map((t, i) => <div key={'t' + i} className="hc-note tip">💡 <span><Hi text={t} kw={kw} /></span></div>)}
                      {a.warns && a.warns.map((w, i) => <div key={'w' + i} className="hc-note warn">⚠ <span><Hi text={w} kw={kw} /></span></div>)}
                    </article>
                  ))}
                </div>
              </section>
            ))}

            {filteredFaqs.length > 0 && (
              <section id="hc-sec-faq" className="hc-sec">
                <div className="hc-sec-head">
                  <span className="hc-sec-icon">❓</span>
                  <div>
                    <h2>常见问题 FAQ</h2>
                    <p>常见报错、交互疑问与功能边界速查（点击问题展开答案）</p>
                  </div>
                  <div className="hc-faq-tools">
                    <button type="button" className="hc-link-btn sm" onClick={() => setAllFaqs(true)}>全部展开</button>
                    <button type="button" className="hc-link-btn sm" onClick={() => setAllFaqs(false)}>全部收起</button>
                  </div>
                </div>
                <div className="hc-faq-list">
                  {filteredFaqs.map(f => {
                    const open = isFaqOpen(f._idx)
                    return (
                      <div key={f.q} className={'hc-faq-item' + (open ? ' open' : '')}>
                        <button type="button" className="hc-faq-q" onClick={() => toggleFaq(f._idx)} aria-expanded={open}>
                          <span className="hc-faq-qmark">Q</span>
                          <span className="hc-faq-qtext"><Hi text={f.q} kw={kw} /></span>
                          <span className="hc-faq-toggle">{open ? '−' : '＋'}</span>
                        </button>
                        {open && (
                          <div className="hc-faq-a">
                            <p><Hi text={f.a} kw={kw} /></p>
                            {f.tags && <div className="hc-tags">{f.tags.map(t => <span key={t} className="hc-tag"><Hi text={t} kw={kw} /></span>)}</div>}
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              </section>
            )}

            <div className="hc-bottom-tip">
              提示：帮助中心内容随版本持续完善；若界面功能与描述不一致，请确认当前版本号（左下角版本按钮）并尝试更新到最新版本或强制刷新浏览器（Ctrl + F5）。
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
