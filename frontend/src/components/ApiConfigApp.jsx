import React from 'react'
import { get } from '../api.js'

/* 服务与接口 · 应用与更新：满铺布局（卡片撑满剩余视口高度，不镂空） */
export default function ApiConfigApp(P) {
  const { app, msg, setUpd, upd } = P
  const manifest = app.update_manifest || ''
  let host = ''
  try { host = manifest ? new URL(manifest).hostname : '' } catch (e) { host = '' }
  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: '1 1 auto', gap: 14, minHeight: 0 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 14 }}>
        <div className="ac-section" style={{ marginBottom: 0 }}>
          <h3>当前应用</h3>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#f4f7ff', margin: '4px 0 6px' }}>{app.name || '觅映'}</div>
          <div className="hint">镜像内置应用名称，固定不可修改</div>
        </div>
        <div className="ac-section" style={{ marginBottom: 0 }}>
          <h3>当前版本</h3>
          <div style={{ fontSize: 24, fontWeight: 700, color: '#4ade80', margin: '4px 0 6px' }}>v{app.version || '—'}</div>
          <div className="hint">在线更新前会自动建立备份快照</div>
        </div>
        <div className="ac-section" style={{ marginBottom: 0 }}>
          <h3>更新源状态</h3>
          <div style={{ fontSize: 18, fontWeight: 700, color: manifest ? '#93c5fd' : '#fbbf24', margin: '6px 0 6px' }}>{manifest ? (host || '已配置') : '未配置更新源'}</div>
          <div className="hint">更新包优先走国内高速 CDN 加速下载</div>
        </div>
      </div>

      <div className="ac-section" style={{ marginBottom: 0 }}>
        <h3>版本与更新源信息</h3>
        <div className="ac-form-grid" style={{ gridTemplateColumns: '240px 240px minmax(0, 1fr)' }}>
          <div><label>应用名称（已锁定）</label><input style={{ width: '100%' }} value={app.name || ''} readOnly disabled /></div>
          <div><label>当前版本</label><input style={{ width: '100%' }} value={app.version || ''} readOnly disabled /></div>
          <div className="full" style={{ gridColumn: 'auto' }}><label>更新清单地址（已锁定）</label><input style={{ width: '100%' }} value={manifest} readOnly disabled placeholder="未配置更新源" /></div>
        </div>
        <div className="ac-lock-tip">应用名称、版本与更新源由镜像内置固定，不允许修改。</div>
      </div>

      <div className="ac-section" style={{ marginBottom: 0, flex: '1 1 auto', display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
        <div>
          <h3>在线检查更新</h3>
          <div className="row-gap" style={{ marginTop: 4, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <button type="button" className="btn primary" onClick={async () => setUpd(await get('/api/update/check?force=1'))}>立即检查更新</button>
            {upd ? (
              <span className="ac-msg" style={{ padding: '8px 14px', borderRadius: 10, background: upd.has_update ? 'rgba(74,222,128,.12)' : (upd.error ? 'rgba(251,191,36,.12)' : 'rgba(110,125,255,.12)'), border: '1px solid rgba(148,163,196,.2)' }}>
                {upd.has_update ? `发现新版本 ${upd.latest}：${upd.notes || ''}` : (upd.error ? (/^未配置/.test(upd.error) ? upd.error : '检查失败：' + upd.error) : `当前已是最新版本（v${app.version || ''}）`)}
              </span>
            ) : <span className="hint">点击按钮向更新源查询最新 Release 版本与更新说明</span>}
          </div>
        </div>
        <div style={{ marginTop: 18, display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 12 }}>
          <div style={{ border: '1px solid rgba(148,163,196,.16)', borderRadius: 12, padding: '12px 14px', background: 'rgba(11,15,28,.45)' }}>
            <b style={{ fontSize: 13, color: '#e2e8f0' }}>① 增量比对 · 缺漏补齐</b>
            <div className="hint" style={{ marginTop: 6, lineHeight: 1.7 }}>在线更新按文件哈希对比远端更新包与本地代码，缺失或损坏的文件会自动补齐。</div>
          </div>
          <div style={{ border: '1px solid rgba(148,163,196,.16)', borderRadius: 12, padding: '12px 14px', background: 'rgba(11,15,28,.45)' }}>
            <b style={{ fontSize: 13, color: '#e2e8f0' }}>② 国内 CDN 高速下载</b>
            <div className="hint" style={{ marginTop: 6, lineHeight: 1.7 }}>更新包通过国内加速链路拉取，避免直连 GitHub 只有一两百 KB 的慢速问题。</div>
          </div>
          <div style={{ border: '1px solid rgba(148,163,196,.16)', borderRadius: 12, padding: '12px 14px', background: 'rgba(11,15,28,.45)' }}>
            <b style={{ fontSize: 13, color: '#e2e8f0' }}>③ 自动备份 · 安全回滚</b>
            <div className="hint" style={{ marginTop: 6, lineHeight: 1.7 }}>覆盖代码前自动备份，若更新异常可在「备份 · 回滚 · 清理」中一键回滚到更新前状态。</div>
          </div>
        </div>
        {msg && <div className="ac-msg" style={{ marginTop: 12 }}>{msg}</div>}
      </div>
    </div>
  )
}
