import React from 'react'
import { toast } from '../ui.js'
import { useMenuToggles, MENU_TOGGLE_DEFS } from '../utils/menuToggles.js'

/* 服务与接口 · 规则与预设 → 菜单设置（后续独立功能开关统一归入本页） */
export default function ApiConfigMenuCfg() {
  const { toggles, setToggle } = useMenuToggles()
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
        <div style={{ marginTop: 'auto', paddingTop: 20 }}>
          <div style={{ border: '1px dashed rgba(148,163,196,.28)', borderRadius: 12, padding: '14px 16px', fontSize: 12.5, color: 'var(--muted)', lineHeight: 1.8, background: 'rgba(110,125,255,.04)' }}>
            扩展说明：后期新增的单独设置项会按类别继续放在左侧「规则与预设」分组（本页或本页下方独立菜单项）中，不再占用顶部横幅或右上角按钮。
          </div>
        </div>
      </div>
    </div>
  )
}
