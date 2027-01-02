import React, { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { FEED_TABS } from '../homeConstants.js'
import { post, patch, del, get } from '../api.js'
import { uiTypeConfirm } from '../ui.js'
import '../homeFeedPro.css'

function readCover(file) {
  return new Promise((resolve, reject) => {
    const fr = new FileReader()
    fr.onerror = () => reject(new Error('读取图片失败'))
    fr.onload = () => {
      const img = new Image()
      img.onerror = () => reject(new Error('图片解析失败'))
      img.onload = () => {
        const max = 1200
        let w = img.width, h = img.height
        if (Math.max(w, h) > max) { const k = max / Math.max(w, h); w = Math.round(w * k); h = Math.round(h * k) }
        const cv = document.createElement('canvas')
        cv.width = w; cv.height = h
        cv.getContext('2d').drawImage(img, 0, 0, w, h)
        resolve(cv.toDataURL('image/jpeg', 0.9))
      }
      img.src = fr.result
    }
    fr.readAsDataURL(file)
  })
}

/* 右上角更多菜单（Portal 到 body，fixed 定位不被卡片圆角裁切；接口逻辑与原版一致） */
function CardMenu({ p, menuId, setMenuId, onPickCover, onTogglePin, onClearCover, onDelete }) {
  const open = menuId === p.id
  const [pos, setPos] = useState({ top: 0, left: 0 })
  const btnRef = useRef(null)
  const openMenu = (e) => {
    e.stopPropagation()
    if (open) { setMenuId(''); return }
    const r = e.currentTarget.getBoundingClientRect()
    setPos({ top: Math.min(r.bottom + 6, window.innerHeight - 185), left: Math.min(r.right - 152, window.innerWidth - 164) })
    setMenuId(p.id)
  }
  return (
    <>
      <button type="button" ref={btnRef} className={'fx-menu-btn fx-menu-btn-ui' + (open ? ' on' : '')} title="更多操作" onClick={openMenu}>⋯</button>
      {open && createPortal(
        <div className="fx-menu" style={{ top: pos.top, left: pos.left }} onClick={e => e.stopPropagation()} onMouseDown={e => e.stopPropagation()}>
          <button type="button" className="fx-mi" onClick={e => { e.stopPropagation(); onTogglePin(p) }}>{p.pinned ? '取消置顶' : '置顶项目'}</button>
          <button type="button" className="fx-mi" onClick={e => { e.stopPropagation(); onPickCover(e, p) }}>{p.cover ? '修改封面' : '上传封面'}</button>
          {p.cover && <button type="button" className="fx-mi danger" onClick={e => { e.stopPropagation(); onClearCover(p) }}>删除封面</button>}
          <button type="button" className="fx-mi danger" onClick={e => { e.stopPropagation(); onDelete(p) }}>{p.kind === 'novel' ? '删除小说' : '删除剧本'}</button>
        </div>, document.body
      )}
    </>
  )
}

function MetaPills({ p }) {
  const items = []
  if (p.scripts) items.push(<span key="s"><b>{p.scripts}</b> 集</span>)
  if (p.shots) items.push(<span key="j"><b>{p.shots}</b> 镜头</span>)
  if (p.assets) items.push(<span key="a"><b>{p.assets}</b> 素材</span>)
  if (!items.length) items.push(<span key="empty">待创作</span>)
  return <div className="fx-meta-pills">{items}</div>
}

function CoverEmblem() {
  // 纯图形徽章：无文字节点，彻底杜绝书名溢出；细圆环 + 翻开的书 + 聚光光束 + 胶片齿孔几何线条
  return (
    <svg className="fx-book-emblem" viewBox="0 0 96 112" fill="none" aria-hidden="true">
      <circle cx="48" cy="50" r="38" stroke="rgba(236,242,255,0.34)" strokeWidth="1.1" />
      <circle cx="48" cy="50" r="32.5" stroke="rgba(236,242,255,0.16)" strokeWidth="0.8" strokeDasharray="2 4" />
      <path d="M48 14v6M48 80v6M12 50h6M78 50h6" stroke="rgba(236,242,255,0.42)" strokeWidth="1.1" strokeLinecap="round" />
      <path d="M29 42c7-2.5 13.5-1.5 19 2.5 5.5-4 12-5 19-2.5v23c-7-2.5-13.5-1.5-19 2.5-5.5-4-12-5-19-2.5V42z" stroke="rgba(240,245,255,0.92)" strokeWidth="1.8" strokeLinejoin="round" />
      <path d="M48 44.5v23M34 47.5c4-0.8 8-0.3 10.5 1M51.5 48.5c2.5-1.3 6.5-1.8 10.5-1" stroke="rgba(240,245,255,0.58)" strokeWidth="1.2" strokeLinecap="round" />
      <path d="M57 21l8 8-5 12-4-4-5 1 1-5-4-4 9-8z" fill="rgba(240,245,255,0.82)" />
      <path d="M30 99h36M38 104h20" stroke="rgba(236,242,255,0.34)" strokeWidth="1.2" strokeLinecap="round" />
    </svg>
  )
}

export default function HomeFeed(P) {
  const { filtered, q, setQ, setTab, tab, projects = [], pid, setProject, now, openWizard } = P
  const [busy, setBusy] = useState('')
  const [menuId, setMenuId] = useState('')
  const upRef = useRef(null)
  const upPid = useRef('')

  useEffect(() => {
    if (!menuId) return
    const h = (e) => { if (!(e.target.closest && e.target.closest('.fx-menu, .fx-menu-btn-ui'))) setMenuId('') }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [menuId])

  const isProj = tab === 'projects'
  const kw = q.trim().toLowerCase()
  const projList = isProj ? projects.filter(p => !kw || (p.name || '').toLowerCase().includes(kw)) : []
  const list = isProj ? projList : filtered

  const sumField = (f) => projects.reduce((acc, p) => acc + (Number(p[f]) || 0), 0)

  const pickCover = (e, p) => {
    e.stopPropagation()
    setMenuId('')
    upPid.current = p.id
    upRef.current?.click()
  }
  const onCoverFile = async (e) => {
    const f = (e.target.files || [])[0]
    e.target.value = ''
    if (!f || !upPid.current) return
    setBusy(upPid.current)
    try {
      const data = await readCover(f)
      const r = await post('/api/uploads/image', { data, name: f.name || 'cover.jpg' })
      if (r && r.url) {
        await patch('/api/projects/' + encodeURIComponent(upPid.current), { cover: r.url })
        now && now()
      }
    } catch (err) {}
    setBusy('')
  }
  const togglePin = async (p) => {
    setMenuId('')
    try { await patch('/api/projects/' + encodeURIComponent(p.id), { pinned: p.pinned ? 0 : 1 }); now && now() } catch (err) {}
  }
  const clearCover = async (p) => {
    setMenuId('')
    try { await patch('/api/projects/' + encodeURIComponent(p.id), { cover: '' }); now && now() } catch (err) {}
  }
  const openProject = (p) => {
    if (setProject) setProject(p.id)
    location.hash = '#/project?mod=script'
  }
  const delProject = async (p) => {
    setMenuId('')
    const label = p.kind === 'novel' ? '删除小说项目' : '删除项目与剧本'
    const pname = p.name || '未命名项目'
    let extra = ''
    try {
      const lr = await get('/api/novel/linked-novels?pid=' + encodeURIComponent(p.id || ''))
      if (lr && Array.isArray(lr.novels) && lr.novels.length) {
        extra = `\n\n⚠ 注意：该项目同时关联了小说 ${lr.novels.map(n => '《' + n.title + '》').join('、')}。小说与剧本分开删除——本次只删项目与剧本，小说正文完整保留并自动转为独立小说，不会被删除；如需删小说请到「小说系统」单独输入完整书名删除。`
      }
    } catch (e) {}
    const ok = await uiTypeConfirm(`确定彻底${label}「${pname}」吗？关联项目库（文档 / 文件夹 / 历史版本）、剧本 / 分镜 / 素材文件 / 画布 / 任务，以及该项目和关联项目库的全部会话记录与消息将一并删除，不可恢复。${extra}`, pname, label)
    if (!ok) return
    try {
      const r = await del(`/api/projects/${encodeURIComponent(p.id)}?confirm_name=${encodeURIComponent(pname)}`)
      const killed = (r && r.deleted_kb_ids) || []
      try {
        const curKb = localStorage.getItem('aistudio_chat_kb') || ''
        if (curKb && killed.includes(curKb)) localStorage.removeItem('aistudio_chat_kb')
      } catch (e) {}
      if (pid === p.id && setProject) setProject('')
      now && now()
      try { window.dispatchEvent(new Event('aistudio:projects')); window.dispatchEvent(new Event('aistudio:state')) } catch (e) {}
    } catch (err) { alert('删除失败：' + (err.message || err)) }
  }

  const renderMediaGrid = () => (
    <div className="fx-media-grid">
      {filtered.map(a => (
        <div className="fx-media-card" key={a.id} onClick={() => window.open(a.url, '_blank')}>
          <div className="fx-media-art">
            {(a.kind || 'image') === 'image' && <img src={a.url} loading="lazy" alt="" />}
            {a.kind === 'video' && <video src={a.url} muted preload="metadata" />}
            {a.kind === 'audio' && <div className="fx-media-audio">♪</div>}
          </div>
          <div className="fx-media-cap"><span>{a.prompt || a.name || '作品'}</span><i>↗</i></div>
        </div>
      ))}
      {!filtered.length && (
        <div className="fx-empty">
          <div className="fx-empty-ic">✦</div>
          <div className="fx-empty-t">还没有作品</div>
          <div className="fx-empty-s">在上方输入框写下第一句提示词，点发送按钮生成</div>
        </div>
      )}
    </div>
  )

  return (
    <div className="fx-root fx-cinema">
      <input ref={upRef} type="file" accept="image/*" style={{ display: 'none' }} onChange={onCoverFile} />
      <div className="fx-toolbar">
        <div className="fx-tabs">
          {FEED_TABS.map(([k, label]) => (
            <button type="button" key={k} className={'fx-tab' + (tab === k ? ' active' : '')} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
        <div className="fx-tools-r">
          <div className="fx-search-wrap">
            <span className="fx-search-ic"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round"><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4 4" /></svg></span>
            <input className="fx-search" placeholder={isProj ? '搜索项目名称…' : '搜索作品 / 提示词…'} value={q} onChange={e => setQ(e.target.value)} />
          </div>
        </div>
      </div>

      <div className="fx-section-bar">
        <div className="fx-sec-title"><i />{isProj ? '最近项目' : '最近作品'}<span className="fx-count">{list.length}</span></div>
      </div>

      {isProj ? (
        <div className="fx-cinema-grid">
          {projList.map(p => (
            <div className="fx-cine-card" key={p.id} onClick={() => openProject(p)}>
              {p.cover && <div className="fx-cine-bg" style={{ backgroundImage: `url("${p.cover}")` }} />}
              <div className="fx-cine-shade" />
              <div className="fx-cine-top">
                <div className="fx-cine-badges">
                  <span className="fx-kind-badge">{p.kind === 'novel' ? '小说 IP' : '剧本项目'}</span>
                  {p.pinned ? <span className="fx-pin-badge">置顶</span> : null}
                </div>
                <CardMenu p={p} menuId={menuId} setMenuId={setMenuId} onPickCover={pickCover} onTogglePin={togglePin} onClearCover={clearCover} onDelete={delProject} />
              </div>
              <div className="fx-cine-body">
                <div className="fx-cine-stage">
                  {busy === p.id ? (
                    <div className="fx-cine-cover-ph">上传中…</div>
                  ) : p.cover ? (
                    <img className="fx-cine-cover" src={p.cover} alt={p.name || ''} loading="lazy" />
                  ) : (
                    <div className="fx-3d-bookbox">
                      <div className="fx-3d-halo" />
                      <div className="fx-3d-shadow" />
                      <div className="fx-3d-book">
                        <div className="fx-3d-spine" />
                        <div className="fx-3d-pages" />
                        <div className="fx-3d-face">
                          <div className="fx-3d-nocover">
                            <CoverEmblem />
                          </div>
                          <div className="fx-3d-sheen" />
                        </div>
                      </div>
                    </div>
                  )}
                </div>
                <div className="fx-cine-info">
                  <div className="fx-cine-name" title={p.name}>{p.name || '未命名项目'}</div>
                  <MetaPills p={p} />
                  <span className="fx-cine-enter">进入项目 <b>→</b></span>
                </div>
              </div>
            </div>
          ))}
          {openWizard && !kw && (
            <div className="fx-cine-new" onClick={openWizard} title="新建项目">
              <div className="fx-new-inner cinema">
                <div className="fx-new-orbit"><i /><b>＋</b></div>
                <div className="fx-new-title">新建项目</div>
                <div className="fx-new-sub">上传原文 · AI 编剧 · 整曲 MV · 续卷交接</div>
                <div className="fx-new-pills"><span>原文</span><span>编剧</span><span>MV</span></div>
              </div>
            </div>
          )}
          {!projList.length && (
            <div className="fx-empty wide"><div className="fx-empty-t">{kw ? '没有匹配的项目' : '还没有项目'}</div><div className="fx-empty-s">换个关键词试试，或点击下方新建项目</div></div>
          )}
        </div>
      ) : renderMediaGrid()}
    </div>
  )
}
