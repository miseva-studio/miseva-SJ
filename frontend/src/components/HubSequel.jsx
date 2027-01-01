import React, { useEffect, useMemo, useRef, useState } from 'react'
import { getSequelStatus, linkBookToProject, runConvertBatch, runWriteBatch } from '../sequelRunner.js'
import { toast, uiConfirm } from '../ui.js'

export default function HubSequel({ pid, project, refreshTick = 0, onStatusChange, onDataChanged, seqMode = 'both', setSeqMode }) {
  const scriptOnly = seqMode === 'script'
  useEffect(() => { if (scriptOnly) setWriteTarget('script') }, [scriptOnly])
  const [st, setSt] = useState(null)
  const [selBookId, setSelBookId] = useState('')
  const [busy, setBusy] = useState('')
  const [prog, setProg] = useState({ current: 0, total: 0, label: '' })
  const [logs, setLogs] = useState([])
  const [writeTarget, setWriteTarget] = useState('both')
  const [writeCount, setWriteCount] = useState(1)
  const [hint, setHint] = useState('')
  const [results, setResults] = useState([])
  const [openResultIdx, setOpenResultIdx] = useState(-1)
  const [linkPick, setLinkPick] = useState('')
  const logRef = useRef(null)

  const notify = (m) => { toast(m); if (onStatusChange) {} }
  const appendLog = (t) => setLogs(prev => [...prev.slice(-80), `[${new Date().toLocaleTimeString('zh-CN', { hour12: false })}] ${t}`])

  const loadStatus = async (bookIdOverride) => {
    if (!pid) return null
    try {
      const r = await getSequelStatus(pid, bookIdOverride !== undefined ? bookIdOverride : selBookId)
      setSt(r)
      if (r && r.book && !selBookId) setSelBookId(r.book.id)
      if (onStatusChange) onStatusChange(r)
      return r
    } catch (e) {
      setSt({ error: (e && e.message) || String(e) })
      return null
    }
  }

  useEffect(() => {
    setSelBookId('')
    loadStatus('')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid, refreshTick])

  useEffect(() => { if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight }, [logs])

  const book = (st && st.book) || null
  const sCnt = (st && st.script_count) || 0
  const nCnt = (st && st.novel_written_count) || 0
  const toChEps = (st && st.to_make_chapters) || []
  const toScEps = (st && st.to_make_scripts) || []
  const aligned = !!(st && st.linked && !toChEps.length && !toScEps.length && (sCnt === nCnt || (toChEps.length === 0 && toScEps.length === 0)))

  const guardBookLinked = async () => {
    if (!book) { notify('请先在上方选择一本小说并关联到当前项目'); return false }
    if (!book.link_spid_ok) {
      // link_spid 尚未指向本项目，先走标准关联接口（fill_prose=false 绝不污染正文）
      await linkBookToProject(book.id, pid)
      await loadStatus(book.id)
    }
    return true
  }

  const doConvert = async (direction, eps) => {
    if (busy) return
    setBusy('convert')
    setResults([])
    try {
      if (!(await guardBookLinked())) return
      appendLog(`开始执行「${direction === 'script_to_novel' ? '剧本→小说：超出的剧本扩写为小说' : '小说→剧本：超出的章节改编为剧本'}」共 ${eps.length} 集`)
      const r = await runConvertBatch(pid, book.id, direction, eps, (p) => {
        setProg({ current: p.current, total: p.total, label: p.label })
      })
      r.results.forEach(it => {
        appendLog(it.ok ? `✓ 第 ${it.ep_num} 集完成（${it.chars || 0} 字${it.skipped ? '，已有正文跳过' : ''}）` : `✗ 第 ${it.ep_num} 集失败：${it.error}`)
      })
      notify(r.message)
      setResults(r.results.map(x => ({ ep_num: x.ep_num, title: `第 ${x.ep_num} 集`, chars: x.chars, info: x.ok ? (x.error ? x.error : `补齐成功，字数 ${x.chars}`) : ('失败原因：' + x.error) })))
      await loadStatus(book.id)
      if (onDataChanged) onDataChanged()
    } catch (e) {
      appendLog('✗ 执行中断：' + ((e && e.message) || e))
      notify('执行失败：' + ((e && e.message) || e))
    } finally {
      setBusy('')
      setProg({ current: 0, total: 0, label: '' })
    }
  }

  const doWrite = async () => {
    if (busy) return
    if (!scriptOnly && !book) { notify('双向联动模式需先关联一本小说；若只想写剧本请切换到上方「纯剧本续写」模式'); return }
    if (!scriptOnly && !aligned) {
      const go = await uiConfirm('当前小说与剧本的集数还没有齐平（存在一方超出的集）。建议先点上方「一键补齐对齐」把两边拉齐；确定仍要直接往后继续写新内容吗？')
      if (!go) return
    }
    setBusy('write')
    setResults([])
    setOpenResultIdx(-1)
    try {
      if (!scriptOnly && !(await guardBookLinked())) return
      const effTarget = scriptOnly ? 'script' : writeTarget
      appendLog(`开始按创作方案方向续写（${effTarget === 'both' ? '剧本+小说同步续写' : effTarget === 'script' ? '仅续写剧本' : '仅续写小说'}，${writeCount} 轮）${hint.trim() ? '；补充方向：' + hint.trim() : ''}`)
      const r = await runWriteBatch(pid, { target: effTarget, count: writeCount, hint, bookId: scriptOnly ? '' : book.id, pureScript: scriptOnly }, (p) => {
        setProg({ current: p.current, total: p.total, label: p.label })
      })
      r.items.forEach(it => {
        appendLog(`✓ 第 ${it.ep_num} 集：剧本 ${it.scriptSynced ? it.chars + ' 字' : '未写'}${it.target === 'both' ? ('，小说 ' + (it.novelSynced ? it.novelChars + ' 字' : (it.novelErr || '未同步'))) : ''}`)
      })
      setResults(r.items)
      if (r.items.length) setOpenResultIdx(0)
      notify('续写完成！共新增 ' + r.items.length + ' 集剧本' + (scriptOnly ? '（纯剧本模式，未改动小说）' : '，已同步到项目库'))
      await loadStatus(book.id)
      if (onDataChanged) onDataChanged()
    } catch (e) {
      appendLog('✗ 续写中断：' + ((e && e.message) || e))
      notify('续写失败：' + ((e && e.message) || e))
    } finally {
      setBusy('')
      setProg({ current: 0, total: 0, label: '' })
    }
  }

  const doLinkBook = async () => {
    if (!linkPick) { notify('请先在下拉框里选择一本小说'); return }
    if (busy) return
    setBusy('link')
    try {
      await linkBookToProject(linkPick, pid)
      setSelBookId(linkPick)
      setLinkPick('')
      notify('已建立小说与当前剧本项目的关联（不会自动复制或覆盖任何正文）')
      await loadStatus(linkPick)
    } catch (e) {
      notify('关联失败：' + ((e && e.message) || e))
    } finally { setBusy('') }
  }

  const pct = prog.total ? Math.min(100, Math.round((prog.current / prog.total) * 100)) : 0
  const detailRows = (st && st.detail_rows) || []
  const planGuide = (st && st.plan_guide) || {}

  return (
    <div className="phub-seq-wrap">
      <div className="phub-card" style={{ border: scriptOnly ? '1px solid rgba(110,125,255,.5)' : '1px solid rgba(62,224,160,.45)', background: 'linear-gradient(135deg, rgba(110,125,255,.10), rgba(17,24,40,.92))', padding: '14px 16px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', marginBottom: 10 }}>
          <b style={{ fontSize: 14.5 }}>续写模式选择 <span style={{ fontSize: 12, color: 'var(--muted)', fontWeight: 400 }}>（可随时切换，默认按是否关联小说自动选择）</span></b>
          {setSeqMode && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 12.5, color: 'var(--muted)', cursor: 'pointer' }}>
              <input type="checkbox" checked={!scriptOnly} onChange={e => setSeqMode(e.target.checked ? 'both' : 'script')} style={{ accentColor: '#6e7dff', width: 15, height: 15 }} />
              <span>关联小说并双向同步续写</span>
            </label>
          )}
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, minmax(0, 1fr))', gap: 12 }}>
          <button type="button" onClick={() => setSeqMode && setSeqMode('script')} disabled={!!busy}
            style={{ textAlign: 'left', cursor: 'pointer', borderRadius: 12, padding: '13px 16px', border: scriptOnly ? '2px solid #6e7dff' : '1px solid rgba(148,163,196,.2)', background: scriptOnly ? 'rgba(110,125,255,.20)' : 'rgba(11,15,28,.5)', color: 'var(--text)' }}>
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 5 }}>{scriptOnly ? '●' : '○'} 🎬 纯剧本续写（不绑定小说）</div>
            <div style={{ fontSize: 12, color: 'var(--muted)', lineHeight: 1.6 }}>只根据本项目创作方案、蓝图大纲和已有剧本往下写新集，不创建、不修改、也不要求关联任何小说。</div>
          </button>
          <button type="button" onClick={() => setSeqMode && setSeqMode('both')} disabled={!!busy}
            style={{ textAlign: 'left', cursor: 'pointer', borderRadius: 12, padding: '13px 16px', border: !scriptOnly ? '2px solid #3ee0a0' : '1px solid rgba(148,163,196,.2)', background: !scriptOnly ? 'rgba(62,224,160,.15)' : 'rgba(11,15,28,.5)', color: 'var(--text)' }}>
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 5 }}>{!scriptOnly ? '●' : '○'} 📖 小说 ↔ 剧本 双向联动续写</div>
            <div style={{ fontSize: 12, color: 'var(--muted)', lineHeight: 1.6 }}>需关联一本小说：超出一方自动扩写/改编补齐，集数齐平后剧本与小说同步续写。</div>
          </button>
        </div>
      </div>

      <div className="phub-bp-tipbar">
        {scriptOnly ? (
          <span><b>纯剧本续写规则：</b>无需关联小说！系统直接依据<b>创作方案方向</b>（季集规划、题材风格、每集字数要求）、蓝图大纲梗概与上一集剧情自然衔接，续写第 <b>{(st?.script_max_ep || 0) + 1}</b> 集及后续剧本，并自动同步到项目库。</span>
        ) : (
          <span><b>双向续写规则：</b>① 剧本比小说集数多 → 把超出的剧本集按内容<b>扩写转换成小说</b>；② 小说比剧本集数多 → 把超出的章节<b>改编转换成剧本</b>；③ 两边集数一样 → 根据<b>创作方案方向</b>（可在创作方案里调整季集规划与题材风格）续写下一集或多集，双方同步推进。</span>
        )}
      </div>

      {scriptOnly ? (
        <div className="phub-card" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 14, flexWrap: 'wrap' }}>
          <div>
            <div className="phub-card-t">🎬 当前短剧项目剧本进度</div>
            <div style={{ fontSize: 13, color: 'var(--muted)', marginTop: 6 }}>已有剧本 <b style={{ color: 'var(--text)' }}>{sCnt}</b> 集（已写正文 {st?.script_written_count || 0} 集），本次续写将从第 <b style={{ color: '#9fc2ff' }}>{(st?.script_max_ep || 0) + 1}</b> 集开始，严格遵循创作方案的每集字数区间设定。</div>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="phub-btn sm" onClick={() => loadStatus('')}>刷新集数</button>
            <button type="button" className="phub-btn sm" onClick={() => { location.hash = '#/scripts?tab=script' }}>去短剧工作室看剧本 →</button>
          </div>
        </div>
      ) : (
      <>
      <div className="phub-card phub-flex-col" style={{ gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
          <div className="phub-card-t" style={{ margin: 0 }}>🔗 关联的小说</div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            {st && Array.isArray(st.candidates) && st.candidates.length > 1 && (
              <select className="phub-select" value={book?.id || selBookId || ''} onChange={e => { setSelBookId(e.target.value); loadStatus(e.target.value) }}>
                {st.candidates.map(b => <option key={b.id} value={b.id}>关联小说：《{b.title}》</option>)}
              </select>
            )}
            <select className="phub-select" value={linkPick} onChange={e => setLinkPick(e.target.value)} style={{ minWidth: 180 }}>
              <option value="">{book ? '换绑 / 额外关联一本小说…' : '选择小说系统里的一本书…'}</option>
              {(st?.all_books || []).map(b => <option key={b.id} value={b.id}>{b.title}{b.linked_pid === pid ? '（当前项目已关联）' : (b.linked_pid ? '（已关联其它项目）' : '')}</option>)}
            </select>
            <button type="button" className="phub-btn sm" disabled={!!busy || !linkPick} onClick={doLinkBook}>关联到本项目</button>
            <button type="button" className="phub-btn sm" onClick={() => { location.hash = '#/novel' }}>去小说系统 →</button>
          </div>
        </div>

        {book ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', fontSize: 13 }}>
            <span className="phub-pill ok">已关联</span>
            <b>《{book.title}》</b>
            <span style={{ color: 'var(--muted)', fontSize: 12 }}>模式：{book.mode === 'drama' ? '剧本模式' : '纯小说模式'} · 设定/大纲/人物以{book.link_spid_ok ? '关联剧本设定为准' : '双方各自设定为准'}</span>
          </div>
        ) : (
          <div className="phub-card-p">当前项目还没有关联小说。在右上角下拉框选一本小说点「关联到本项目」即可开始双向续写（关联只建关系，不会把剧本复制成小说正文）。如果还没有小说，先去「小说系统」新建一本。</div>
        )}
      </div>

      <div className="phub-seq-meter-grid">
        <div className="phub-card phub-seq-meter">
          <div className="phub-seq-meter-lb">短剧剧本集数（本项目）</div>
          <div className="phub-seq-meter-num">{sCnt}<small> 集</small></div>
          <div className="phub-seq-meter-sub">目录最大集号：第 {st?.script_max_ep || 0} 集 · 已写正文 {st?.script_written_count || 0} 集</div>
          <button type="button" className="phub-btn sm" onClick={() => { location.hash = '#/scripts?tab=script' }}>去短剧工作室看剧本 →</button>
        </div>

        <div className={'phub-card phub-seq-status-card ' + (!book ? 'mut' : (!aligned ? 'warn' : 'ok'))}>
          {!book ? (
            <>
              <div className="phub-card-t">⏸ 等待关联小说</div>
              <div className="phub-card-p" style={{ marginTop: 8 }}>关联一本小说后，这里会自动判断「谁多出了几集」，并按规则一键补齐或同步续写。</div>
            </>
          ) : toChEps.length > 0 ? (
            <>
              <div className="phub-card-t" style={{ color: '#f4c97a' }}>⚠ 剧本领先小说 · 需扩写小说</div>
              <div className="phub-seq-status-big">剧本比小说多出 {toChEps.length} 集</div>
              <div className="phub-card-p">小说缺少正文的集号：<b>{toChEps.join('、')}</b></div>
              <button type="button" className="phub-btn primary" disabled={!!busy} onClick={() => doConvert('script_to_novel', toChEps)}>
                {busy === 'convert' ? '正在扩写转换…' : `一键把超出的 ${toChEps.length} 集剧本扩写成小说 →`}
              </button>
            </>
          ) : toScEps.length > 0 ? (
            <>
              <div className="phub-card-t" style={{ color: '#8fc2ff' }}>⚠ 小说领先剧本 · 需改编剧本</div>
              <div className="phub-seq-status-big">小说比剧本多出 {toScEps.length} 章</div>
              <div className="phub-card-p">剧本还没生成的集号：<b>{toScEps.join('、')}</b></div>
              <button type="button" className="phub-btn primary" disabled={!!busy} onClick={() => doConvert('novel_to_script', toScEps)}>
                {busy === 'convert' ? '正在改编转换…' : `一键把超出的 ${toScEps.length} 章小说转成剧本 →`}
              </button>
            </>
          ) : (
            <>
              <div className="phub-card-t" style={{ color: '#3ee0a0' }}>✓ 剧本与小说集数已齐平</div>
              <div className="phub-seq-status-big">当前共同进度：第 {Math.max(st?.script_max_ep || 0, st?.novel_max_written_num || 0)} 集</div>
              <div className="phub-card-p">现在可以从下一集开始，按创作方案方向自由续写下一集或多集。</div>
            </>
          )}
        </div>

        <div className="phub-card phub-seq-meter">
          <div className="phub-seq-meter-lb">小说已写正文章数</div>
          <div className="phub-seq-meter-num">{nCnt}<small> 章</small></div>
          <div className="phub-seq-meter-sub">小说目录总章数 {st?.novel_chapter_count || 0} 章 · 已写到第 {st?.novel_max_written_num || 0} 章</div>
          <button type="button" className="phub-btn sm" onClick={() => { location.hash = '#/novel' }}>去小说系统看小说 →</button>
        </div>
      </div>
      </>
      )}


      {(scriptOnly || book) && (
        <div className="phub-card phub-flex-col" style={{ gap: 12 }}>
          <div className="phub-card-t">✦ 按方案方向续写下一集 / 多集 {scriptOnly && <span className="phub-pill ok">纯剧本模式 · 无需小说</span>}</div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            {(scriptOnly ? [['script', '只续写剧本（纯剧本模式）']] : [['both', '剧本 + 小说 同步续写（推荐）'], ['script', '只续写剧本'], ['novel', '只续写小说']]).map(([k, lb]) => (
              <button key={k} type="button" className={'phub-btn sm' + (writeTarget === k ? ' primary' : '')} onClick={() => setWriteTarget(k)}>{lb}</button>
            ))}
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'nowrap', marginLeft: 6 }}>
              <span style={{ color: 'var(--muted)', fontSize: 12, whiteSpace: 'nowrap' }}>续写轮数：</span>
              {[1, 3, 5].map(n => (
                <button key={n} type="button" className={'phub-btn sm' + (writeCount === n ? ' primary' : '')} onClick={() => setWriteCount(n)}>{n} 集</button>
              ))}
              <input type="number" min={1} max={10} className="phub-input" style={{ width: 64 }} value={writeCount} onChange={e => setWriteCount(Math.max(1, Math.min(10, Number(e.target.value) || 1)))} />
            </div>
          </div>
          <input className="phub-input" placeholder="补充创作方向（可选），例如：主角身份暴露被追杀，绝地反击揭开当年真相；留空则完全按创作方案与蓝图大纲自动推进"
            value={hint} onChange={e => setHint(e.target.value)} />
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 12, color: 'var(--muted)' }}>
              方案依据：{planGuide.summary ? planGuide.summary.slice(0, 110) : '读取当前项目创作方案与蓝图大纲自动续写'}
            </span>
            <div style={{ display: 'flex', gap: 8 }}>
              <button type="button" className="phub-btn" disabled={!!busy} onClick={() => loadStatus(book.id)}>刷新集数状态</button>
              <button type="button" className="phub-btn primary" disabled={!!busy} onClick={doWrite}>{busy === 'write' ? '正在续写创作…' : `✦ 按方案续写（${writeCount} 轮）→`}</button>
            </div>
          </div>
        </div>
      )}

      {(busy || logs.length > 0) && (
        <div className="phub-card phub-flex-col" style={{ gap: 8 }}>
          <div className="phub-card-t">⚙ 执行进度与实时日志 {busy && <span className="phub-pill warn">进行中</span>}</div>
          {prog.total > 0 && (
            <div className="phub-seq-prog-wrap">
              <div className="phub-seq-prog-bar"><i style={{ width: pct + '%' }} /></div>
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 4 }}>{pct}% · {prog.label}</div>
            </div>
          )}
          <div className="phub-seq-logbox" ref={logRef}>
            {logs.map((l, i) => <div key={i} style={{ lineHeight: 1.65 }}>{l}</div>)}
          </div>
        </div>
      )}

      {results.length > 0 && (
        <div className="phub-card phub-flex-col" style={{ gap: 8 }}>
          <div className="phub-card-t">📄 本次产出结果（点击可展开/收起正文预览）</div>
          {results.map((r, i) => (
            <div key={i} className="phub-seq-res-item">
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, cursor: r.content ? 'pointer' : 'default' }} onClick={() => r.content && setOpenResultIdx(openResultIdx === i ? -1 : i)}>
                <span style={{ fontSize: 13 }}>{r.title || `第 ${r.ep_num} 集`} <small style={{ color: 'var(--muted)' }}>{r.chars ? `· ${r.chars} 字` : ''}</small></span>
                {r.content ? <span className="phub-btn sm">{openResultIdx === i ? '收起正文' : '查看正文'}</span> : null}
              </div>
              {r.content && openResultIdx === i && (
                <pre className="phub-seq-preview">{r.content}</pre>
              )}
              {r.info && <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 4 }}>{r.info}</div>}
            </div>
          ))}
        </div>
      )}

      {!scriptOnly && detailRows.length > 0 && (
        <div className="phub-card phub-flex-col" style={{ gap: 6 }}>
          <div className="phub-card-t">▦ 各集小说 ↔ 剧本对照明细</div>
          <div style={{ overflowX: 'auto' }}>
            <table className="phub-seq-table">
              <thead><tr><th>集号</th><th>剧本正文</th><th>小说正文</th><th>对齐状态</th></tr></thead>
              <tbody>
                {detailRows.map(r => (
                  <tr key={r.ep}>
                    <td>第 {r.ep} 集</td>
                    <td>{r.script_chars ? `${r.script_chars} 字` : '— 暂无 —'}</td>
                    <td>{r.novel_chars ? `${r.novel_chars} 字` : '— 暂无 —'}</td>
                    <td>{r.script_chars && r.novel_chars ? <span className="phub-pill ok">已齐平</span> : <span className="phub-pill warn">待补齐</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
