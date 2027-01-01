import React, { useEffect, useState } from 'react'
import { get, post } from '../api.js'
import { toast } from '../ui.js'
import { useMenuToggles, MENU_TOGGLE_DEFS } from '../utils/menuToggles.js'

/* 服务与接口 · 规则与预设 → 菜单设置（独立功能开关与留存设置统一归入本页） */
export default function ApiConfigMenuCfg() {
  const { toggles, setToggle } = useMenuToggles()
  const [bkSet, setBkSet] = useState(null)
  const [bkCnt, setBkCnt] = useState({ data: 0, media: 0, snap: 0, up: 0 })
  const [savingBk, setSavingBk] = useState(false)

  const loadBk = async () => {
    try {
      const [s, l] = await Promise.all([get('/api/backup/settings'), get('/api/backup/list')])
      setBkSet(s || {})
      setBkCnt({ data: (l.data || []).length, media: (l.media || []).length, snap: (l.db_snapshots || []).length, up: (l.upgrade || []).length })
    } catch (e) { toast('读取留存设置失败：' + (e.message || e)) }
  }
  useEffect(() => { loadBk() }, [])

  const saveBk = async () => {
    if (!bkSet || savingBk) return
    setSavingBk(true)
    try {
      await post('/api/backup/settings', {
        auto: !!bkSet.auto, intervalH: Number(bkSet.intervalH) || 24,
        keep: Number(bkSet.keep) || 5, dbSnapKeep: Number(bkSet.dbSnapKeep) || 7, upgradeKeep: Number(bkSet.upgradeKeep) || 6,
        includeMedia: !!bkSet.includeMedia, includeKey: !!bkSet.includeKey,
      })
      toast('留存份数已保存，超出份数的最旧备份已自动清理')
      await loadBk()
    } catch (e) { toast('保存失败：' + (e.message || e)) }
    setSavingBk(false)
  }

  const onFlip = async (item) => {
    const next = !toggles[item.key]
    try {
      await setToggle(item.key, next)
      toast(next ? `已开启「${item.title}」` : `已关闭并隐藏「${item.title}」`)
    } catch (e) {
      toast('保存开关失败：' + (e.message || e))
    }
  }
  const onCount = MENU_TOGGLE_DEFS.filter(it => toggles[it.key]).length
  return (
    <div style={{ display: 'flex', flexDirection: 'column', flex: '1 1 auto', minHeight: 0, gap: 14 }}>
      <div className="ac-section" style={{ marginBottom: 0, flex: '1 1 auto', display: 'flex', flexDirection: 'column' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 6 }}>
          <h3 style={{ margin: 0 }}>功能菜单与独立设置</h3>
          <span className="ac-badge ok">已开启 {onCount} / {MENU_TOGGLE_DEFS.length} 个可选模块</span>
        </div>
        <div className="hint" style={{ marginBottom: 16 }}>在这里单独开启或隐藏短剧工作室的可选功能菜单，关闭后入口隐藏但已有数据完整保留，不影响主创作流程。</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 14 }}>
          {MENU_TOGGLE_DEFS.map(item => {
            const on = !!toggles[item.key]
            return (
              <div key={item.key} style={{ background: 'rgba(11, 15, 28, .55)', border: '1px solid ' + (on ? 'rgba(110,125,255,.45)' : 'rgba(148,163,196,.18)'), borderRadius: 14, padding: '16px 18px', display: 'flex', flexDirection: 'column', justifyContent: 'space-between', minHeight: 150 }}>
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                    <b style={{ fontSize: 14.5, color: 'var(--text)' }}>{item.title}</b>
                    <button type="button" role="switch" aria-checked={on} aria-label={item.title} onClick={() => onFlip(item)}
                      style={{ width: 44, height: 24, borderRadius: 999, border: '1px solid ' + (on ? 'rgba(110,125,255,.7)' : 'var(--line)'), background: on ? 'rgba(110,125,255,.85)' : 'var(--panel)', position: 'relative', cursor: 'pointer', padding: 0, flexShrink: 0 }}>
                      <span style={{ position: 'absolute', top: 2, left: on ? 21 : 2, width: 18, height: 18, borderRadius: '50%', background: '#fff', transition: 'left .15s' }} />
                    </button>
                  </div>
                  <div style={{ fontSize: 12.5, color: 'var(--muted)', lineHeight: 1.75, marginTop: 10 }}>{item.desc}</div>
                </div>
                <div style={{ fontSize: 12, marginTop: 14, color: on ? '#4ade80' : 'var(--muted)' }}>{on ? '● 当前状态：已开启并显示菜单' : '○ 当前状态：已关闭并隐藏菜单'}</div>
              </div>
            )
          })}
        </div>

        {/* 备份与回滚留存设置 */}
        <div style={{ marginTop: 18, background: 'rgba(11, 15, 28, .55)', border: '1px solid rgba(148,163,196,.2)', borderRadius: 14, padding: '18px 20px' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 6 }}>
            <b style={{ fontSize: 14.5 }}>备份与回滚留存设置</b>
            <span className="hint" style={{ fontSize: 12 }}>当前已有：数据包 {bkCnt.data} 份 · 素材大包 {bkCnt.media} 份 · 数据库快照 {bkCnt.snap} 份 · 升级回滚快照 {bkCnt.up} 份</span>
          </div>
          <div className="hint" style={{ marginBottom: 14 }}>统一控制「备份 · 回滚 · 清理」里各类备份最多存几份。保存后立即删除超出份数的最旧备份（连带清理残留的数据库临时伴随文件），不影响当前数据库与项目素材。</div>
          {bkSet ? (
            <>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 14, marginBottom: 14 }}>
                {[
                  ['keep', '数据备份包保留份数', '手动/自动备份轻包与素材包，默认 5 份', 1, 50],
                  ['dbSnapKeep', '数据库快照保留份数', '每日自动快照与恢复前保护备份，默认 7 份', 1, 50],
                  ['upgradeKeep', '升级回滚快照保留份数', '每次在线更新前的程序快照，默认 6 份', 1, 30],
                ].map(([k, label, desc, minV, maxV]) => (
                  <label key={k} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <span style={{ fontSize: 12.5, fontWeight: 600 }}>{label}</span>
                    <input type="number" min={minV} max={maxV} value={bkSet[k] ?? ''} onChange={e => setBkSet(s => ({ ...s, [k]: e.target.value }))}
                      style={{ background: 'var(--bg, #0d1322)', color: 'var(--text)', border: '1px solid rgba(148,163,196,.28)', borderRadius: 8, padding: '8px 12px', fontSize: 14 }} />
                    <span className="hint" style={{ fontSize: 11.5 }}>{desc}（{minV}~{maxV}）</span>
                  </label>
                ))}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                <button type="button" className="btn primary" disabled={savingBk} onClick={saveBk}>{savingBk ? '保存并清理中…' : '保存留存份数（立即清理超出的旧备份）'}</button>
                <span className="hint" style={{ fontSize: 12 }}>也可到左侧「备份 · 回滚 · 清理」页下载备份到本机或执行回滚。</span>
              </div>
            </>
          ) : <div className="hint">读取中…</div>}
        </div>
      </div>
    </div>
  )
}
