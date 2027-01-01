import React, { useEffect, useRef, useState } from 'react'
import { get } from '../api.js'
import { toast } from '../ui.js'
import { useMenuToggles, MENU_TOGGLE_DEFS } from '../utils/menuToggles.js'
import ProviderManager from '../components/ProviderManager.jsx'
import RulesPanel from '../components/RulesPanel.jsx'
import PresetsPanel from '../components/PresetsPanel.jsx'
import ChecksPanel from '../components/ChecksPanel.jsx'
import ImagePanel from '../components/ImagePanel.jsx'
import VideoPanel from '../components/VideoPanel.jsx'
import ApiConfigOverview from '../components/ApiConfigOverview.jsx'
import ApiConfigWriter from '../components/ApiConfigWriter.jsx'
import ApiConfigAgent from '../components/ApiConfigAgent.jsx'
import ApiConfigSelfCheck from '../components/ApiConfigSelfCheck.jsx'
import ApiConfigAudio from '../components/ApiConfigAudio.jsx'
import ApiConfigLocal from '../components/ApiConfigLocal.jsx'
import ApiConfigApp from '../components/ApiConfigApp.jsx'
import ServicesRegistry from '../components/ServicesRegistry.jsx'
import BudgetPanel from '../components/BudgetPanel.jsx'
import MaintenancePanel from '../components/MaintenancePanel.jsx'
import WebSearchPanel from '../components/WebSearchPanel.jsx'
import MobilePairPanel from '../components/MobilePairPanel.jsx'
import useApiConfig from '../hooks/useApiConfig.js'

const NAV = [
  ['top', '// 现状'],
  ['overview', '01', '总览'],
  ['services', '00', '服务注册表'],
  ['top', '// 出片必备'],
  ['agent', '02', 'AGENT 通用接口'],
  ['writer', '03', '写作与分镜'],
  ['image', '04', '图片生成与编辑'],
  ['video', '05', '视频生成'],
  ['audio', '06', '音频与配乐'],
  ['top', '// 规则与预设'],
  ['rules', '07', '内置写作与优化规则'],
  ['presets', '08', '预设库'],
  ['checks', '09', '检查规则'],
  ['selfcheck', '10', '提醒与自检'],
  ['top', '// 连接与账户'],
  ['providers', '11', '模型服务商与密钥'],
  ['local', '12', '本机服务与路径'],
  ['app', '13', '应用与更新'],
  ['budget', '14', '预算与费用'],
  ['maintenance', '15', '备份 · 回滚 · 清理'],
  ['websearch', '16', '联网搜索'],
  ['mobile', '17', '手机连接'],
]

const PAGE_META = {
  overview: ['01', '总览', '能力一览 · 缺什么点进去修'],
  services: ['00', '服务注册表', '本机 / 在线服务一目了然：guides / fields / limits / 状态与用途映射（只读，密钥零回显）'],
  agent: ['02', 'AGENT 模式通用接口', '所有 Agent / 助手 / 剧本医生 / 短剧助手统一且只能调用此接口（仅 API 模型）'],
  writer: ['03', '写作与分镜', '默认写作接口、按用途单独指定、服务商与密钥'],
  image: ['04', '图片生成与编辑', '本机工作流与热门图片 API：即梦 Seedream 5.5、通义千问图像、GPT-Image 等'],
  video: ['05', '视频生成', '视频工作流可用情况'],
  audio: ['06', '音频与配乐', '配音克隆 · 配乐与环境音效 · 语音转写（ASR）· 音乐模型引擎'],
  providers: ['11', '模型服务商与密钥', '所有已保存的 OpenAI 兼容接口'],
  local: ['12', '本机服务与路径', 'ComfyUI 地址、学术加速、引擎控制'],
  app: ['13', '应用与更新', '应用名称、版本、更新清单'],
  budget: ['14', '预算与费用', '本地估算台账 · 月/日预算上限 · 云端提交闸门'],
  maintenance: ['15', '备份 · 回滚 · 清理', '数据自动备份与恢复 · 升级前快照一键回滚 · 存储空间清理'],
  websearch: ['16', '联网搜索', '搜索引擎配置（必应 RSS / Tavily / 博查 / Serper / SearXNG / 自定义）· SSRF 防护'],
  rules: ['07', '内置写作与优化规则', '内置规则全文：搜索 / 分类 / 展开查看 / 复制 / 编辑'],
  presets: ['08', '预设库', '画风与内容模板 · 写法配方库 · 自定义预设与导入'],
  checks: ['09', '检查规则', '机检条目：查看 / 修改 / 新增 / 删除'],
  selfcheck: ['10', '提醒与自检', '弹窗开关 · 关提醒不关硬校验'],
  mobile: ['17', '手机连接', '生成配对二维码 / 8 位短码 · 已连接设备管理（改备注与角色 · 解除绑定）'],
}

export default function ApiConfig({ settings, reloadSettings, project, query }) {
  const [sub, setSub] = useState('overview')
  const mainRef = useRef(null)
  useEffect(() => { mainRef.current?.scrollTo({ top: 0 }) }, [sub])
  // 支持 #/settings?tab=image 直达指定子页（如模型面板「＋ 添加模型」）
  useEffect(() => {
    const t = new URLSearchParams(query || '').get('tab')
    if (t && NAV.some(n => n[0] === t && n.length >= 2)) setSub(t)
  }, [query])

  const cfg = useApiConfig({ settings, reloadSettings })
  const {
    providers, reloadProviders, sys, loadSys, wfs, upd, setUpd, msg, setMsg,
    comfy, setComfy, localUrl, setLocalUrl, app, imgSel, setImgSel, chatSel, setChatSel, purposesSel, setPurposesSel,
    agentSel, setAgentSel, rulesSel, setRulesSel, presetForm, setPresetForm, selfCheck, localAi, setLocalAi,
    videoIf, setVideoIf, videoWf, setVideoWf, videoInterp, setVideoInterp, videoInterpX, setVideoInterpX,
    videoBackup, setVideoBackup, videoFailSwitch, setVideoFailSwitch, rulesQ, setRulesQ, rulesCat, setRulesCat,
    rulesOpen, setRulesOpen, rulesOpenAll, setRulesOpenAll, presetQ, setPresetQ, presetCat, setPresetCat,
    presetView, setPresetView, presetCustomOpen, setPresetCustomOpen, showPresetForm, setShowPresetForm, presetTip, setPresetTip,
    checkQ, setCheckQ, checkCat, setCheckCat, showCheckForm, setShowCheckForm, newCheck, setNewCheck,
    writerTest, setWriterTest, saveRules, runSelfCheck, saveSetting, activeLlm, activeImg, llmP, imgP, comfyOn,
    vWfs, aWfs, writerOk, abilities, must, mustOk, modelOpts,
  } = cfg
  const pageMeta = PAGE_META[sub] || PAGE_META.overview

  const rulesP = { msg, rulesCat, rulesOpen, rulesOpenAll, rulesQ, rulesSel, saveRules, setRulesCat, setRulesOpen, setRulesOpenAll, setRulesQ, setRulesSel, settings, setMsg, setSub }
  const presetsP = { msg, presetCat, presetCustomOpen, presetForm, presetQ, presetTip, presetView, project, rulesSel, saveRules, setMsg, setPresetCat, setPresetCustomOpen, setPresetForm, setPresetQ, setPresetTip, setPresetView, setShowPresetForm, settings, showPresetForm, setSub }
  const checksP = { checkCat, checkQ, msg, newCheck, rulesSel, saveRules, setCheckCat, setCheckQ, setMsg, setNewCheck, setRulesSel, setShowCheckForm, settings, showCheckForm }
  const imageP = { activeImg, comfy, comfyOn, imgP, imgSel, loadSys, modelOpts, msg, providers, reloadProviders, reloadSettings, saveSetting, setComfy, setImgSel, setMsg, settings, sys, wfs }
  const videoP = { get, msg, providers, reloadProviders, reloadSettings, saveSetting, setMsg, setSub, setVideoBackup, setVideoFailSwitch, setVideoIf, setVideoInterp, setVideoInterpX, setVideoWf, settings, sys, vWfs, videoBackup, videoFailSwitch, videoIf, videoInterp, videoInterpX, videoWf }

  const { toggles, setToggle } = useMenuToggles()
  const [menuCfgOpen, setMenuCfgOpen] = useState(false)
  useEffect(() => {
    if (!menuCfgOpen) return
    const onKey = (e) => { if (e.key === 'Escape') setMenuCfgOpen(false) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [menuCfgOpen])
  const onFlipMenuToggle = async (item) => {
    const next = !toggles[item.key]
    try {
      await setToggle(item.key, next)
      toast(next ? `已开启「${item.title}」` : `已关闭并隐藏「${item.title}」`)
    } catch (e) {
      toast('保存开关失败：' + (e.message || e))
    }
  }

  return (
    <div className="page ac-page">
      <aside className="ac-nav">
        {NAV.map((it, i) => it[0] === 'top'
          ? <div className="ac-nav-title" key={i}>{it[1]}</div>
          : <div key={it[0]} className={'ac-nav-item' + (sub === it[0] ? ' active' : '')} onClick={() => { setSub(it[0]); setMsg('') }}>
              <span className="ac-num">{it[1]}</span>{it[2]}
            </div>
        )}
      </aside>

      <section className="ac-main" ref={mainRef}>
        <header className="ac-head" style={{ position: 'relative' }}>
          <div className="ac-head-num">// {pageMeta[0]}</div>
          <div><h1>{pageMeta[1]}</h1><p>{pageMeta[2]}</p></div>
          <button type="button" onClick={() => setMenuCfgOpen(true)} title="单独设置工作室菜单的显示与隐藏"
            style={{ position: 'absolute', right: 0, top: 4, display: 'inline-flex', alignItems: 'center', gap: 6, padding: '7px 14px', borderRadius: 9, border: '1px solid var(--line)', background: 'var(--panel2)', color: 'var(--text)', fontSize: 12.5, cursor: 'pointer' }}>
            ⚙ 菜单设置
          </button>
        </header>

        {sub === 'overview' && (
          <ApiConfigOverview {...{ comfyOn, localAi, setLocalAi, must, mustOk, msg, setMsg, setSub, sys, wfs, abilities }} />
        )}
        {sub === 'services' && <ServicesRegistry onGoto={(t) => { setSub(t); setMsg('') }} />}
        {sub === 'writer' && (
          <ApiConfigWriter {...{ activeLlm, chatSel, setChatSel, llmP, modelOpts, providers, purposesSel, reloadProviders, reloadSettings, saveSetting, setPurposesSel, setSub, settings, writerOk, writerTest, setWriterTest, setMsg }} />
        )}
        {sub === 'providers' && (
          <div className="ac-section">
            <h3>模型服务商与密钥</h3>
            <ProviderManager providers={providers} reloadProviders={reloadProviders} settings={settings} reloadSettings={reloadSettings} mode="llm" />
          </div>
        )}
        {sub === 'agent' && (
          <ApiConfigAgent {...{ agentSel, setAgentSel, modelOpts, msg, providers, reloadProviders, reloadSettings, saveSetting, setMsg, setSub, settings }} />
        )}
        {sub === 'rules' && <RulesPanel {...rulesP} />}
        {sub === 'presets' && <PresetsPanel {...presetsP} />}
        {sub === 'checks' && <ChecksPanel {...checksP} />}
        {sub === 'selfcheck' && <ApiConfigSelfCheck {...{ rulesSel, runSelfCheck, saveRules, selfCheck, setMsg, setSub }} />}
        {sub === 'image' && <ImagePanel {...imageP} />}
        {sub === 'video' && <VideoPanel {...videoP} />}
        {sub === 'audio' && <ApiConfigAudio {...{ aWfs, sys, providers, reloadProviders, reloadSettings, settings, setSub }} />}
        {sub === 'local' && <ApiConfigLocal {...{ loadSys, localUrl, msg, saveSetting, setLocalUrl, settings, sys }} />}
        {sub === 'app' && <ApiConfigApp {...{ app, msg, setUpd, upd }} />}
        {sub === 'budget' && <BudgetPanel />}
        {sub === 'maintenance' && <MaintenancePanel />}
        {sub === 'websearch' && <WebSearchPanel />}
        {sub === 'mobile' && <MobilePairPanel />}
      </section>
      {menuCfgOpen && (
        <div style={{ position: 'fixed', inset: 0, zIndex: 9999 }}>
          <div onClick={() => setMenuCfgOpen(false)} style={{ position: 'absolute', inset: 0, background: 'rgba(0,0,0,.42)' }} />
          <div style={{ position: 'absolute', right: 0, top: 0, height: '100vh', width: 400, maxWidth: '94vw', background: 'var(--panel)', color: 'var(--text)', borderLeft: '1px solid var(--line)', boxShadow: '-18px 0 50px rgba(0,0,0,.35)', display: 'flex', flexDirection: 'column' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '18px 20px 14px', borderBottom: '1px solid var(--line)' }}>
              <div>
                <div style={{ fontSize: 16, color: 'var(--text)' }}>菜单显示设置</div>
                <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 4 }}>按需开启或隐藏短剧工作室顶部菜单，即时生效</div>
              </div>
              <button type="button" onClick={() => setMenuCfgOpen(false)} title="关闭" style={{ background: 'transparent', border: '1px solid var(--line)', color: 'var(--text)', borderRadius: 8, width: 30, height: 30, cursor: 'pointer', fontSize: 16 }}>×</button>
            </div>
            <div style={{ padding: 20, flex: 1, overflowY: 'auto' }}>
              {MENU_TOGGLE_DEFS.map(item => {
                const on = !!toggles[item.key]
                return (
                  <div key={item.key} style={{ background: 'var(--panel2)', border: '1px solid var(--line)', borderRadius: 12, padding: '14px 16px', marginBottom: 12 }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
                      <span style={{ fontSize: 14, color: 'var(--text)' }}>{item.title}</span>
                      <button type="button" role="switch" aria-checked={on} aria-label={item.title} onClick={() => onFlipMenuToggle(item)}
                        style={{ width: 44, height: 24, borderRadius: 999, border: '1px solid ' + (on ? 'rgba(110,125,255,.7)' : 'var(--line)'), background: on ? 'rgba(110,125,255,.85)' : 'var(--panel)', position: 'relative', cursor: 'pointer', padding: 0, flexShrink: 0 }}>
                        <span style={{ position: 'absolute', top: 2, left: on ? 21 : 2, width: 18, height: 18, borderRadius: '50%', background: '#fff', transition: 'left .15s' }} />
                      </button>
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--muted)', lineHeight: 1.7, marginTop: 8 }}>{item.desc}</div>
                    <div style={{ fontSize: 11.5, color: on ? '#6ee7b7' : 'var(--muted)', marginTop: 8 }}>{on ? '当前：已开启显示' : '当前：已关闭（菜单隐藏）'}</div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
