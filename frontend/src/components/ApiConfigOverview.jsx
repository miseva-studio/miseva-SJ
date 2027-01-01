import React, { useEffect, useState } from 'react'
import { get, post } from '../api.js'
import { useMenuToggles } from '../utils/menuToggles.js'

/* 服务与接口 · 01 总览：把「服务与接口」全部 18 个重要子项简单明了概览出来，分组 3×2 网格满铺无镂空 */
export default function ApiConfigOverview(P) {
  const {
    comfyOn, localAi, setLocalAi, mustOk, setSub, sys, wfs, abilities,
    providers = [], agentSel = {}, purposesSel = {}, rulesSel = {}, app = {}, localUrl = '',
    runSelfCheck, selfCheck,
  } = P
  const { toggles } = useMenuToggles()
  const [wsSet, setWsSet] = useState(null)
  const [budget, setBudget] = useState(null)
  const [space, setSpace] = useState(null)

  useEffect(() => {
    get('/api/web-search/settings').then(r => setWsSet(r || {})).catch(() => {})
    get('/api/budget/settings').then(r => setBudget(r || {})).catch(() => {})
    get('/api/space/status').then(r => setSpace(r || {})).catch(() => {})
  }, [])

  const abByTab = {}
  ;(abilities || []).forEach(a => { abByTab[a.tab] = a })
  const provName = (pid) => (providers.find(p => p.id === pid)?.name || '')
  const agentOk = !!(agentSel.provider_id && agentSel.model)
  const writerOk = !!(abByTab.writer && abByTab.writer.ok)
  const customPurposeCount = Object.values(purposesSel || {}).filter(v => v && typeof v === 'object' && v.provider_id).length
  const provReady = providers.filter(p => (p.models || []).length > 0).length
  const vWfs = wfs.filter(w => w.use === 'video')
  const aWfs = wfs.filter(w => w.use === 'audio')
  const vReady = vWfs.filter(w => w.runnable).length
  const aReady = aWfs.filter(w => w.runnable).length
  const rem = { billing: true, workflow: true, prompt: true, changes: true, success: true, ...((rulesSel && rulesSel.reminders) || {}) }
  const remOn = Object.values(rem).filter(Boolean).length
  const customPresets = (rulesSel && (rulesSel.custom_presets || rulesSel.custom)) || []
  const customPresetCount = Array.isArray(customPresets) ? customPresets.length : 0

  const gpuName = sys?.gpu?.name ? sys.gpu.name.replace('NVIDIA GeForce ', '') : '—'
  const gpuMem = sys?.gpu ? `${sys.gpu.used_gb} / ${sys.gpu.total_gb} GiB` : '读取中'
  const spaceTxt = (space && (space.free_gb || space.disk_free_gb || space.freeGb)) ? `${space.free_gb || space.disk_free_gb || space.freeGb} GB 可用` : '自动备份 · 快照回滚 · 空间清理'

  const statCards = [
    { t: '⚡ ComfyUI 引擎', v: comfyOn ? '在线' : '离线', sub: comfyOn ? (sys?.comfy?.version ? 'v' + sys.comfy.version : '本机服务运行正常') : '请检查本机服务', tone: comfyOn ? 'ok' : 'bad', tab: 'local' },
    { t: '▣ 显卡与显存', v: gpuName, sub: gpuMem, tone: '', tab: 'local' },
    { t: '☰ 生成任务队列', v: `${sys?.queue?.running ?? 0} 运行 · ${sys?.queue?.pending ?? 0} 排队`, sub: '实时任务调度状态', tone: '', tab: 'local' },
    { t: '🧬 出片工作流', v: `${wfs.filter(w => w.runnable).length} / ${wfs.length} 可运行`, sub: `视频 ${vReady}/${vWfs.length} · 音频 ${aReady}/${aWfs.length}`, tone: wfs.length && wfs.filter(w => w.runnable).length ? 'ok' : 'warn', tab: 'video' },
    { t: '🔑 模型服务商', v: `${providers.length} 家已接入`, sub: `${provReady} 家已加载可用模型`, tone: providers.length ? 'ok' : 'warn', tab: 'providers' },
    { t: '✓ 出片必备能力', v: `${mustOk} / 3 核心就绪`, sub: `共 ${(abilities || []).length} 项核心接口能力`, tone: mustOk === 3 ? 'ok' : 'warn', tab: 'selfcheck' },
  ]

  const groups = [
    {
      title: '核心接口与模型',
      sub: '出片各环节的模型与服务商配置状态（点击卡片直接进入对应设置）',
      cards: [
        { tab: 'agent', icon: '🤖', title: 'AGENT 通用接口', ok: agentOk,
          main: agentOk ? `${provName(agentSel.provider_id)} · ${agentSel.model}` : '未配置 AGENT 接口',
          desc: '觅映助手、剧本医生、续写 AGENT 统一调用；仅限公网 API 模型。' },
        { tab: 'writer', icon: '✍️', title: '写作与分镜', ok: writerOk,
          main: abByTab.writer ? abByTab.writer.def : '未设默认',
          desc: customPurposeCount ? `已单独指定 ${customPurposeCount} 个写作用途 · 可在此调整按用途分配` : '支持按用途单独指定写作 / 剧本 / 分镜 / 提示词模型。' },
        { tab: 'image', icon: '🎨', title: '图片生成与编辑', ok: !!(abByTab.image && abByTab.image.ok),
          main: abByTab.image ? abByTab.image.def : '未设默认',
          desc: '支持本机 ComfyUI 与 Seedream、千问、GPT-Image 等主流图像接口。' },
        { tab: 'video', icon: '🎬', title: '视频生成', ok: vReady > 0,
          main: `可运行工作流 ${vReady} / ${vWfs.length} 套`,
          desc: '本机工作流与云端官方视频接口切换、插帧与失败备用通道。' },
        { tab: 'audio', icon: '🔊', title: '音频与配乐', ok: aReady > 0,
          main: `可运行工作流 ${aReady} / ${aWfs.length} 套`,
          desc: '配音克隆、配乐与环境音效、语音转写 ASR 与音乐模型引擎。' },
        { tab: 'providers', icon: '🔑', title: '模型服务商与密钥', ok: providers.length > 0,
          main: providers.length ? `${providers.length} 家服务商已保存` : '尚未添加服务商',
          desc: providers.length ? `示例：${providers.slice(0, 2).map(p => p.name).join('、')}` : '添加 OpenAI 兼容接口、API Key 与可用模型列表。' },
      ],
    },
    {
      title: '规则、预设与功能开关',
      sub: '创作规则、提示词预设、机检规则与提醒弹窗、菜单开关状态',
      cards: [
        { tab: 'rules', icon: '📜', title: '内置写作与优化规则', ok: true,
          main: `分集规则 ${rulesSel.split_headings !== false ? '开' : '关'} · 去重 ${rulesSel.dedupe !== false ? '开' : '关'}`,
          desc: '搜索、查看、编辑内置编剧规则与预设注入内容。' },
        { tab: 'presets', icon: '🎭', title: '预设库', ok: true,
          main: customPresetCount ? `${customPresetCount} 条自定义预设` : '画风与模板 · 写法配方',
          desc: '管理题材画风模板、提示词写法配方与自定义导入预设。' },
        { tab: 'checks', icon: '🔍', title: '检查规则', ok: true,
          main: `重复阈值 ${Math.round((rulesSel.duplicate_threshold ?? 0.72) * 100)}%`,
          desc: `重复段落检查${rulesSel.check_repeated !== false ? '已开启' : '已关闭'} · 支持新增与删除自定义机检条目。` },
        { tab: 'selfcheck', icon: '🛡️', title: '提醒与自检', ok: remOn > 0,
          main: `弹窗提醒开启 ${remOn} / 5`,
          customAction: { label: '立即自检', fn: (e) => { e.stopPropagation(); runSelfCheck && runSelfCheck() } },
          desc: selfCheck ? `上次自检 ${selfCheck.at}：${(selfCheck.items || []).filter(i => i.ok).length} / ${(selfCheck.items || []).length} 项通过` : '关掉提醒只是不弹窗，后台硬校验照做；一键自检接口可用性。' },
        { tab: 'menu_cfg', icon: '⚙️', title: '菜单设置', ok: true,
          main: `项目分工：${toggles.team ? '已开启显示' : '已隐藏'}`,
          desc: '按需开启或隐藏工作室可选菜单；后续独立设置项统一归此处。' },
        { tab: 'services', icon: '📡', title: '服务注册表', ok: true,
          main: '本机与在线服务只读清单',
          desc: '查看各服务的用途映射、能力说明与在线状态（密钥不回显）。' },
      ],
    },
    {
      title: '本机环境、账户与系统维护',
      sub: 'ComfyUI 连接、版本更新、预算费用、备份清理、联网与手机端协同',
      cards: [
        { tab: 'local', icon: '🖥️', title: '本机服务与路径', ok: comfyOn,
          main: comfyOn ? 'ComfyUI 已连接' : 'ComfyUI 未在线',
          desc: `地址 ${localUrl || '默认'} · 含学术加速与引擎启停控制。` },
        { tab: 'app', icon: '🔄', title: '应用与更新', ok: true,
          main: `当前版本 v${app.version || '—'}`,
          desc: '检查新版本、更新清单地址与在线更新说明（国内 CDN 加速）。' },
        { tab: 'budget', icon: '💰', title: '预算与费用', ok: true,
          main: (budget && (budget.monthly_limit || budget.month_limit)) ? `月预算上限 ${budget.monthly_limit || budget.month_limit}` : '预算上限与提交闸门',
          desc: '本地费用估算台账、日/月预算上限与云端提交前确认。' },
        { tab: 'maintenance', icon: '💾', title: '备份 · 回滚 · 清理', ok: true,
          main: spaceTxt,
          desc: '数据自动备份与恢复、升级前快照一键回滚与存储清理。' },
        { tab: 'websearch', icon: '🌐', title: '联网搜索', ok: !!(wsSet && (wsSet.enabled || wsSet.engine || wsSet.provider)),
          main: wsSet ? (wsSet.engine || wsSet.provider || '内置搜索') : '搜索引擎配置',
          desc: '支持必应 RSS、Tavily、博查、Serper、SearXNG 与自定义接口。' },
        { tab: 'mobile', icon: '📱', title: '手机连接', ok: true,
          main: '扫码或 8 位短码配对',
          desc: '生成手机端配对二维码，管理已连接设备与操作角色权限。' },
      ],
    },
  ]

  return (
    <div className="aco-wrap" style={{ display: 'flex', flexDirection: 'column', gap: 12, flex: '1 1 auto' }}>
      {/* 顶部 6 个核心运行指标，一行满铺 */}
      <div className="aco-stats">
        {statCards.map(s => (
          <div key={s.t} className="aco-stat" onClick={() => setSub(s.tab)} title={'点击查看：' + s.t}>
            <div className="aco-stat-t">{s.t}</div>
            <div className={'aco-stat-v ' + s.tone}>{s.v}</div>
            <div className="aco-stat-s">{s.sub}</div>
          </div>
        ))}
      </div>

      {/* 本机 AI 引擎横条（3 项紧凑并列 + 显存释放） */}
      <div className="ac-section aco-local-bar">
        <div className="aco-local-head">
          <h3 style={{ margin: 0 }}>本机 AI 引擎</h3>
          <span className="hint">本地 GPU 模型，权重复用公共库不占系统盘；空闲或 ComfyUI 出图时自动让出显存（AGENT 请选公网 API 模型）</span>
          <button type="button" className="btn small" style={{ marginLeft: 'auto' }} onClick={async () => { try { await post('/api/local-ai/unload', {}) } catch (e) {} const r = await get('/api/local-ai/status'); setLocalAi(r) }}>释放显存</button>
        </div>
        <div className="aco-local-items">
          <div className={'ac-local-item ' + (localAi && localAi.ok ? 'ok' : 'bad')}>
            <b>Qwen4 写作脑（本机受管）</b>
            <span>{localAi && localAi.ok ? (localAi.qwen4?.running ? '运行中 · ' + (localAi.qwen4.ctx || 8192) + ' 上下文' : (localAi.qwen4?.loading ? '加载中…' : '已就绪 · 按需加载')) : '服务未启动'}</span>
          </div>
          <div className={'ac-local-item ' + (localAi && localAi.ok ? 'ok' : 'bad')}>
            <b>本机写作 · Qwen3-4B</b>
            <span>{localAi && localAi.ok ? (localAi.text_loaded ? '运行中 · 显存 ' + localAi.vram_gb + 'GB' : '已就绪 · 首次调用几秒加载') : '服务未启动'}</span>
          </div>
          <div className={'ac-local-item ' + (localAi && localAi.ok ? 'ok' : 'bad')}>
            <b>本机识图 · Qwen3-VL-4B</b>
            <span>{localAi && localAi.ok ? (localAi.vision_loaded ? '运行中 · 显存 ' + localAi.vram_gb + 'GB' : '已就绪 · 首次调用几秒加载') : '服务未启动'}</span>
          </div>
        </div>
      </div>

      {/* 3 大分组 × 每组 6 张卡（3列×2行），覆盖全部 18 个子菜单 */}
      {groups.map((g, gi) => (
        <div key={g.title} className="ac-section aco-group" style={{ marginBottom: 0, ...(gi === groups.length - 1 ? { flex: '1 1 auto', display: 'flex', flexDirection: 'column' } : {}) }}>
          <div className="aco-group-h">
            <b>{g.title}</b>
            <span>{g.sub}</span>
          </div>
          <div className="aco-grid" style={{ flex: gi === groups.length - 1 ? '1 1 auto' : undefined }}>
            {g.cards.map(c => (
              <div key={c.tab + c.title} className="aco-card" onClick={() => setSub(c.tab)} role="button" tabIndex={0}
                onKeyDown={e => { if (e.key === 'Enter') setSub(c.tab) }}>
                <div className="aco-card-h">
                  <span className="aco-card-t">{c.icon} {c.title}</span>
                  <span className={'aco-dot ' + (c.ok ? 'ok' : 'warn')}>{c.ok ? '● 正常' : '▲ 待配置'}</span>
                </div>
                <div className="aco-card-main" title={c.main}>{c.main}</div>
                <div className="aco-card-desc">{c.desc}</div>
                <div className="aco-card-f">
                  <span className="aco-go">进入设置 →</span>
                  {c.customAction && <button type="button" className="btn small" onClick={c.customAction.fn}>{c.customAction.label}</button>}
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}
