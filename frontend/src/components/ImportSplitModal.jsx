import React, { useEffect, useState } from 'react'
import './importSplitModal.css'

/* 多集剧本导入方式选择弹窗（短剧工作室 / 项目系统 共用） */
export default function ImportSplitModal({ preview, busy, onCancel, onConfirm }) {
  const hasApp = !!(preview && preview.has_appendix && preview.body_episodes && preview.body_episodes.length >= 2)
  const bodyCount = hasApp ? preview.body_episodes.length : (preview && (preview.episodes || []).length) || 0
  const allCount = (preview && (preview.episodes || []).length) || 0
  const [mode, setMode] = useState(hasApp ? 'body' : 'split')
  useEffect(() => {
    setMode((preview && preview.has_appendix && preview.body_episodes && preview.body_episodes.length >= 2) ? 'body' : 'split')
  }, [preview])
  if (!preview) return null
  const shownList = mode === 'body' && hasApp ? preview.body_episodes : preview.episodes || []
  return (
    <div className="ism-mask" data-testid="import-split-modal" onClick={() => !busy && onCancel()}>
      <div className="ism-card" onClick={e => e.stopPropagation()}>
        <div className="ism-title">识别到 {allCount} 个分集标记</div>
        <div className="ism-sub">
          文件「{preview.filename}」共 {Number(preview.chars || 0).toLocaleString()} 字。拆分导入会把每集保存为独立剧本，<b>原文完整保留，不经 AI 总结改写</b>，且不会覆盖已有剧本。
        </div>

        <div className="ism-opts">
          {hasApp && (
            <label className={'ism-opt' + (mode === 'body' ? ' on' : '')}>
              <input type="radio" name="ism-mode" checked={mode === 'body'} onChange={() => setMode('body')} />
              <div>
                <b>只导入 {bodyCount} 集完整剧本正文（推荐）</b>
                <span>已自动识别出文件末尾附带的 {preview.appendix_count} 段短梗概（编号 {bodyCount + 1}~{allCount}，内容为前 {bodyCount} 集的剧情简介），不把梗概混入剧集正文。</span>
              </div>
            </label>
          )}
          <label className={'ism-opt' + (mode === 'split' ? ' on' : '')}>
            <input type="radio" name="ism-mode" checked={mode === 'split'} onChange={() => setMode('split')} />
            <div>
              <b>按全部 {allCount} 个分集标记拆分导入</b>
              <span>{hasApp ? '包含末尾梗概段（每段将作为一集导入）' : '按标题逐集拆分导入全部识别到的内容'}</span>
            </div>
          </label>
          <label className={'ism-opt' + (mode === 'single' ? ' on' : '')}>
            <input type="radio" name="ism-mode" checked={mode === 'single'} onChange={() => setMode('single')} />
            <div>
              <b>整份作为 1 集导入</b>
              <span>不拆分，整份文档内容保留为一条剧本记录</span>
            </div>
          </label>
        </div>

        {mode !== 'single' && (
          <div className="ism-list">
            {shownList.map((ep, i) => (
              <div key={i} className="ism-row">
                <span className="ism-rt">{i + 1}. {ep.title}</span>
                <span className="ism-rc">{String(ep.content || '').length} 字</span>
              </div>
            ))}
          </div>
        )}

        <div className="ism-btns">
          <button className="ism-btn" disabled={busy} onClick={onCancel}>取消</button>
          <button className="ism-btn primary" data-testid="import-split-confirm-btn" disabled={busy} onClick={() => onConfirm(mode)}>
            {busy ? '导入中…' : (mode === 'single' ? '作为 1 集导入' : (mode === 'body' ? `导入 ${bodyCount} 集完整正文` : `按 ${allCount} 集拆分导入`))}
          </button>
        </div>
      </div>
    </div>
  )
}
