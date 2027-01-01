import React, { useMemo, useState } from 'react'
import { sendProjectToCanvas } from '../projectCanvas.js'
import { cvNodes, cvOpen } from '../canvasStore.js'
import { toast } from '../ui.js'

const EP_PREFIX_RE = /^第\s*[0-9一二三四五六七八九十百千]+\s*[集话章]\s*[·\-—_.:：、\s]*/
const stripEp = (t) => String(t || '').replace(EP_PREFIX_RE, '').trim()

export default function HubCanvasCenter({ pid, project, scripts = [], segments = [], canvases = [], onReloadCanvases, onCreateFree }) {
  const [scope, setScope] = useState('project')
  const [pickedIds, setPickedIds] = useState([])
  const [syncMode, setSyncMode] = useState('merge')
  const [openAfter, setOpenAfter] = useState(false)
  const [busy, setBusy] = useState(false)
  const [newTitle, setNewTitle] = useState('')

  const nodeCount = (cid) => {
    try { return cvNodes(cid).length } catch (e) { return 0 }
  }
  const cvMap = useMemo(() => {
    const m = {}
    ;(canvases || []).forEach(c => { if (c && c.id) m[c.id] = c })
    return m
  }, [canvases])

  const rootId = `cv_root_${pid}`
  const treeId = `cv_tree_${pid}`
  const rootExists = !!cvMap[rootId]
  const treeExists = !!cvMap[treeId]

  const freeCanvases = useMemo(() => (canvases || []).filter(c => c && c.id && !/^cv_(root|tree|ep|seg)_/.test(String(c.id))), [canvases])

  const runSend = async (forceOpen) => {
    if (scope === 'selected' && !pickedIds.length) { toast('请至少勾选要发送的一集'); return }
    setBusy(true)
    try {
      const wantOpen = forceOpen || openAfter
      const rid = await sendProjectToCanvas(pid, {
        projectName: project?.name || '',
        scope: scope === 'selected' ? 'episode' : scope,
        scriptIds: scope === 'selected' ? pickedIds : undefined,
        syncMode,
      })
      if (onReloadCanvases) await onReloadCanvases()
      toast('已发送到画布（四层自动结构已同步）' + (wantOpen ? '，正在打开…' : ''))
      if (wantOpen) setTimeout(() => cvOpen(rid || rootId), 250)
    } catch (e) {
      toast('发送画布失败：' + (e?.message || e))
    } finally {
      setBusy(false)
    }
  }

  const togglePick = (sid) => {
    setPickedIds(prev => prev.includes(sid) ? prev.filter(x => x !== sid) : [...prev, sid])
  }

  const openCanvas = (cid, label) => {
    if (nodeCount(cid) === 0 && !cvMap[cid]) { toast(`「${label}」还没有发送到画布，请先点上方「发送到画布」`); return }
    cvOpen(cid)
  }

  const createFree = async () => {
    const t = newTitle.trim() || `自由画布 ${freeCanvases.length + 1}`
    const cid = await onCreateFree(t)
    setNewTitle('')
    if (cid) setTimeout(() => cvOpen(cid), 200)
  }

  return (
    <div className="phub-cv-wrap">
      <div className="phub-cv-top-grid">
        <div className="phub-card phub-flex-col" style={{ gap: 12 }}>
          <div className="phub-card-t">📤 发送到画布 · 发送控制面板</div>
          <div>
            <div className="phub-cv-sec-lb">1. 选择发送范围</div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 6 }}>
              {[['project', '整个项目（四层全发）'], ['selected', '只发指定剧集'], ['root', '仅项目企划与世界观']].map(([k, lb]) => (
                <button key={k} type="button" className={'phub-btn sm' + (scope === k ? ' primary' : '')} onClick={() => setScope(k)}>{lb}</button>
              ))}
            </div>
            {scope === 'selected' && (
              <div className="phub-cv-pickbox">
                <div style={{ fontSize: 11.5, color: 'var(--muted)', marginBottom: 6 }}>勾选要发送的剧集（只生成/更新这些集的单集画布与分段画布，不影响其它集已存在的画布）：</div>
                <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {scripts.map((s, i) => (
                    <label key={s.id} className={'phub-pill' + (pickedIds.includes(s.id) ? ' ok' : ' mut')} style={{ cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                      <input type="checkbox" checked={pickedIds.includes(s.id)} onChange={() => togglePick(s.id)} style={{ margin: 0 }} />
                      第{i + 1}集 · {stripEp(s.title)}
                    </label>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div>
            <div className="phub-cv-sec-lb">2. 选择同步方式</div>
            <div className="phub-cv-mode-grid">
              <div className={'phub-cv-mode' + (syncMode === 'merge' ? ' on' : '')} onClick={() => setSyncMode('merge')} role="button" tabIndex={0}>
                <b>增量合并同步（推荐）</b>
                <span>保留你在画布上摆好的节点位置与手动新增的节点；只更新改过内容的节点、补齐新增分镜，并清理已删掉的集/分镜残渣。</span>
              </div>
              <div className={'phub-cv-mode' + (syncMode === 'fill' ? ' on' : '')} onClick={() => setSyncMode('fill')} role="button" tabIndex={0}>
                <b>只补缺不覆盖</b>
                <span>只把还没进画布的新剧集/新分镜补进去；已经有内容的画布一律保持原样不动，适合怕覆盖手动调整的场景。</span>
              </div>
            </div>
          </div>

          <div className="phub-cv-send-ft">
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--muted)', cursor: 'pointer' }}>
              <input type="checkbox" checked={openAfter} onChange={e => setOpenAfter(e.target.checked)} /> 完成后自动打开项目总画布
            </label>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button type="button" className="phub-btn sm" disabled={busy} onClick={() => runSend(false)}>{busy ? '正在发送…' : '发送到画布（只同步）'}</button>
              <button type="button" className="phub-btn primary sm" disabled={busy} onClick={() => runSend(true)}>{busy ? '正在发送…' : '发送并打开总画布 →'}</button>
            </div>
          </div>
        </div>

        <div className="phub-card phub-flex-col" style={{ gap: 10 }}>
          <div className="phub-card-t">❖ 项目画布家族 <em style={{ fontStyle: 'normal', fontSize: 11.5, color: 'var(--muted)', fontWeight: 400 }}>四层目录自动结构</em></div>
          <div className="phub-cv-tree-top">
            <div className="phub-cv-tree-node root" onClick={() => openCanvas(rootId, '项目总画布')} role="button" tabIndex={0}>
              <div className="phub-cv-tree-l1">① 项目总画布</div>
              <div className="phub-cv-tree-l2">{project?.name || ''} · 画布</div>
              <div className="phub-cv-tree-meta">{rootExists ? `已生成 · ${nodeCount(rootId)} 个节点 · 点击打开` : '尚未发送到画布'}</div>
            </div>
            <div className="phub-cv-tree-node" onClick={() => openCanvas(treeId, '项目内容目录画布')} role="button" tabIndex={0}>
              <div className="phub-cv-tree-l1">② 项目内容目录</div>
              <div className="phub-cv-tree-meta">{treeExists ? `已生成 · ${nodeCount(treeId)} 个节点 · 点击打开` : '尚未生成'}</div>
            </div>
          </div>
          <div className="phub-cv-ep-family-list">
            {scripts.map((sc, i) => {
              const eid = `cv_ep_${sc.id}`
              const segs = (segments || []).filter(g => g.script_id === sc.id)
              const segCnt = segs.filter(g => !!cvMap[`cv_seg_${g.id}`]).length
              const hasEp = !!cvMap[eid]
              return (
                <div key={sc.id} className="phub-cv-ep-row">
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ fontSize: 12.5, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>③ 第{i + 1}集 · {stripEp(sc.title)}</div>
                    <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 2 }}>{hasEp ? `单集画布 ${nodeCount(eid)} 节点 · ④ 分段画布 ${segCnt}/${segs.length} 张` : '尚未生成单集画布'}</div>
                  </div>
                  <button type="button" className="phub-btn sm" onClick={() => openCanvas(eid, `第${i + 1}集单集画布`)}>打开</button>
                </div>
              )
            })}
            {!scripts.length && <div className="phub-empty-fill" style={{ minHeight: 80 }}><span style={{ fontSize: 12, color: 'var(--muted)' }}>项目还没有剧集，可先到「季集蓝图与大纲」规划</span></div>}
          </div>
        </div>
      </div>

      <div className="phub-card phub-flex-col" style={{ gap: 10 }}>
        <div className="phub-card-t">🗂 项目自由画布 <em style={{ fontStyle: 'normal', fontSize: 11.5, color: 'var(--muted)', fontWeight: 400 }}>不参与四层自动同步，适合随手画分镜草稿、拼灵感图</em></div>
        <div style={{ display: 'flex', gap: 8, maxWidth: 520 }}>
          <input className="phub-input" style={{ flex: 1 }} placeholder="输入自由画布名称，如：第二集视觉草稿" value={newTitle} onChange={e => setNewTitle(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') createFree() }} />
          <button type="button" className="phub-btn primary sm" onClick={createFree}>＋ 新建自由画布</button>
        </div>
        {freeCanvases.length ? (
          <div className="phub-cv-free-grid">
            {freeCanvases.map(c => (
              <div key={c.id} className="phub-cv-free-card" onClick={() => cvOpen(c.id)} role="button" tabIndex={0}>
                <b>{c.title || '未命名画布'}</b>
                <span>{nodeCount(c.id)} 个节点 · 点击打开画布</span>
              </div>
            ))}
          </div>
        ) : <div style={{ fontSize: 12, color: 'var(--muted)' }}>还没有自由画布，输入名称新建一张即可去画布自由创作。</div>}
      </div>
    </div>
  )
}
