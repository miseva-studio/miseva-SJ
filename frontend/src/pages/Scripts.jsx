import React, { useEffect, useState } from 'react'
import ScriptDoctor from '../components/ScriptDoctor.jsx'
import ScriptsTabContent from '../components/ScriptsTabContent.jsx'
import ScriptsHeader from '../components/ScriptsHeader.jsx'
import ScriptsModals from '../components/ScriptsModals.jsx'
import useScriptsStudio, { SCRIPTS_TABS, SCRIPTS_TAB_DEFAULT } from '../hooks/useScriptsStudio.js'
import { useMenuToggles } from '../utils/menuToggles.js'
import '../scriptsStudioPro.css'

const pad2 = (n) => String(n).padStart(2, '0')

/* 仅做外层视觉与步骤归类：10 个原生 tab key 原封不动，切换仍走原生的 setTab */
const STAGE_GROUPS = [
  { title: '概览', sub: '本集制作进度 · 剧本字数 · 故事档案汇总', icon: '📊', tabs: ['overview'], tip: '查看当前项目的整体进度、剧本与分镜统计、素材与故事档案概览。' },
  { title: '创作方案', sub: '题材画风 · 视听美学 · 模型参数设定', icon: '🎨', tabs: ['plan'], tip: '设定作品类型、画幅、视听美学、提示词模型与季集规模规格。' },
  { title: '故事档案', sub: '世界观 · 人物关系 · 伏笔设定库', icon: '📚', tabs: ['bible'], tip: '补全世界观、人物设定与场景锚点，可手动搭建或从剧本扫描。' },
  { title: '剧本', sub: '剧本正文编写 · 上传原文 · AI 编剧', icon: '📝', tabs: ['script'], tip: '直接编写或上传剧本正文，使用 AI 分集/分析生成剧集与分场。' },
  { title: '镜头衔接', sub: '前后镜头逻辑 · 连贯性门禁检查', icon: '🔗', tabs: ['links'], tip: '检查前后镜头的因果与画面连贯性，确认硬切与衔接关系。' },
  { title: '素材', sub: '角色 · 场景 · 道具设定卡与参考图', icon: '🖼️', tabs: ['assets'], tip: '集中准备主角定妆图、场景空镜与道具参考图，补齐素材后再进导演台。' },
  { title: '导演台', sub: '分镜排镜 · 机位构图 · 画面生成', icon: '🎬', tabs: ['director'], tip: '逐镜确认景别、机位、运镜与提示词，生成分镜画面并衔接画布精修。' },
  { title: '后期工作台', sub: '配音字幕 · 剪辑精修 · 成片合成', icon: '🎞️', tabs: ['post'], tip: '在这里完成配音、字幕与成片剪辑合成。' },
  { title: '交付', sub: '成片审片质检 · 多格式导出发布', icon: '🚀', tabs: ['deliver'], tip: '审片检查成片质量，确认无误后导出发布包。' },
]

const TEAM_STAGE_GROUP = { title: '项目分工', sub: '任务分派 · 多人协作进度追踪（可选工具，不卡主流程）', icon: '👥', tabs: ['team'], tip: '可选协作派单工具；单人创作可直接使用主流程进入后期与交付。' }

export default function Scripts({ pid, now, query, projects, project, setProject, newProject, openWizard, settings }) {
  const studio = useScriptsStudio({ pid, now, query, settings })
  const [fs, setFs] = useState(false)
  const [docPop, setDocPop] = useState(false)
  const [heroOpen, setHeroOpen] = useState(false)
  const [docOff, setDocOff] = useState(() => { try { return localStorage.getItem('ssp_doc_off') === '1' } catch (e) { return false } })
  const [planScope, setPlanScope] = useState('project')
  const [bibleAll, setBibleAll] = useState(true)
  const [ovScope, setOvScope] = useState('__all__')
  useEffect(() => { try { localStorage.setItem('ssp_doc_off', docOff ? '1' : '0') } catch (e) {} }, [docOff])
  const tabLabel = Object.fromEntries(SCRIPTS_TABS.map(([k, lb]) => [k, lb]))
  const orderKeys = SCRIPTS_TAB_DEFAULT

  useEffect(() => {
    document.body.classList.toggle('scr-fs-lock', fs)
    return () => { document.body.classList.remove('scr-fs-lock') }
  }, [fs])

  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== 'Escape') return
      if (docPop) setDocPop(false)
      else if (fs) setFs(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [fs, docPop])

  const { setTab, tab } = studio
  const { toggles: menuToggles, ready: menuReady } = useMenuToggles()
  const teamEnabled = !!menuToggles.team
  const displayStages = teamEnabled ? [...STAGE_GROUPS, TEAM_STAGE_GROUP] : STAGE_GROUPS
  /* 创作方案 / 故事档案：切入页签默认选中「全部集」，用户仍可手动切具体某一集 */
  useEffect(() => {
    if (tab === 'plan') setPlanScope('project')
    if (tab === 'overview') setOvScope('__all__')
    if (tab === 'bible') setBibleAll(true)
  }, [tab])
  /* 主流程只在 STAGE_GROUPS（9 个主线步骤）内流转，「项目分工」即便开启也不进入上一步/下一步链 */
  const activeStage = STAGE_GROUPS.findIndex(g => g.tabs.includes(tab))
  const curStage = displayStages.find(g => g.tabs.includes(tab)) || STAGE_GROUPS[0]
  const goStage = (idx) => {
    const clamped = Math.max(0, Math.min(STAGE_GROUPS.length - 1, idx))
    const target = STAGE_GROUPS[clamped].tabs[0]
    if (target) setTab(target)
  }
  /* 若「项目分工」被关闭而当前正停在该页（或外部链接跳入隐藏的 team），自动回落概览 */
  useEffect(() => {
    if (menuReady && !teamEnabled && tab === 'team') setTab('overview')
  }, [menuReady, teamEnabled, tab])

  const toggleFs = () => {
    setFs(v => {
      const next = !v
      if (next) setDocPop(false)
      return next
    })
  }

  if (!pid) {
    const handleNewProj = async () => {
      if (openWizard) { openWizard(); return }
      if (newProject) { const p = await newProject('新项目'); if (p && setProject) setProject(p.id) }
    }
    return (
      <div className="page scr-page scr-pro">
        <div className="ssp-hero">
          <div className="ssp-brand">
            <div className="ssp-brand-ic">🎬</div>
            <div>
              <h1>短剧工作室</h1>
              <p>剧本创作 · 故事设定 · 分镜导演 · 后期制作 · 审片交付 —— 全流程短剧创作中枢</p>
            </div>
          </div>
        </div>
        <div className="ssp-empty-wrap">
          <div className="ssp-empty-card">
            <div className="ssp-empty-ic">🎬</div>
            <div className="ssp-empty-title">开始你的短剧项目</div>
            <div className="ssp-empty-desc">先在左侧新建或选择一个项目，或者在下方直接选择已有项目、创建全新短剧项目。<br />项目就绪后，这里将开启从剧本到成片交付的 6 步全流程工作台。</div>
            <div className="ssp-empty-row">
              <select className="ssp-empty-sel" value="" onChange={e => { const v = e.target.value; if (v && setProject) setProject(v) }}>
                <option value="">选择已有项目进入…</option>
                {(projects || []).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
              <button type="button" className="ssp-btn ssp-btn-pri" onClick={handleNewProj}>＋ 新建短剧项目</button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  const { askRemove, assets, busy, chars, content, cur, doneShots, exportShots, fileRef, flowSteps, hasCanvas, loadProjectData, msg, myShots, plan, save, setContent, setMsg, setTitle, title, toCanvas, toCvBusy, toStoryboard, uploading } = studio
  const tabP = { askRemove, allShots: studio.allShots, assets, busy, chars, content, cur, doneShots, exportShots, fileRef, flowSteps, hasCanvas, loadProjectData, msg, myShots, pad2, pid, plan, save, setContent, setMsg, setTab, setTitle, tab, title, toCanvas, toCvBusy, toStoryboard, uploading, project, now, list: studio.list, open: studio.open,
    create: studio.create, createNext: studio.createNext, askResplit: studio.askResplit, resplitting: studio.resplitting, needContent: studio.needContent,
    segments: studio.segments, linkMap: studio.linkMap, draftLinkMap: studio.draftLinkMap, linkConfirmed: studio.linkConfirmed, linkConfirmedByScript: studio.linkConfirmedByScript, linkBusy: studio.linkBusy, linkTip: studio.linkTip,
    cycleLink: studio.cycleLink, autoLinks: studio.autoLinks, setAllLinks: studio.setAllLinks, confirmLinks: studio.confirmLinks, refreshLinks: studio.refreshLinks,
    scriptHistOpen: studio.scriptHistOpen, setScriptHistOpen: studio.setScriptHistOpen, scriptHistList: studio.scriptHistList, scriptHistBusy: studio.scriptHistBusy, openScriptHistory: studio.openScriptHistory, restoreScriptHistory: studio.restoreScriptHistory, planScope, setPlanScope, bibleAll, setBibleAll, ovScope, setOvScope }

  const doctor = <ScriptDoctor pid={pid} script={cur} scriptTitle={title} scriptContent={content} onApply={studio.applyDoctor} tab={tab} list={studio.list} open={studio.open} onTab={setTab} onReload={async () => { try { await studio.load() } catch (e) {} await studio.loadProjectData(); if (now) now() }} />

  return (
    <div className={'page scr-page scr-pro' + (fs ? ' scr-fs' : '') + (!fs && docOff ? ' ssp-doc-off' : '')}>
      {/* 紧凑顶部第 1 行：品牌小标 + 10 个平铺一级菜单（原生 tab 直达） + 上一步/下一步 */}
      <div className="ssp-toprow">
        {!fs && (
          <button type="button" className="ssp-mini-brand" onClick={() => setHeroOpen(v => !v)} title={heroOpen ? '收起完整横幅' : '展开完整横幅与流程介绍'}>
            <span className="ssp-mini-ic">🎬</span>
            <span className="ssp-mini-tt">短剧工作室</span>
            <span className="ssp-mini-caret">{heroOpen ? '▴' : '▾'}</span>
          </button>
        )}
        <div className="ssp-stepper">
          {displayStages.map((g, i) => {
            const isOn = g.tabs.includes(tab)
            return (
              <button key={g.title} type="button" title={g.sub + ' · ' + g.tip} className={'ssp-step-btn' + (isOn ? ' active' : '')}
                onClick={() => { if (g.tabs[0] === 'team') setTab('team'); else goStage(i) }}>
                <div className="ssp-step-num">{isOn ? '▶' : i + 1}</div>
                <div className="ssp-step-tt">{g.title}</div>
              </button>
            )
          })}
        </div>
        {!fs && (
          <div className="ssp-toprow-nav">
            {activeStage < 0 ? (
              <button type="button" className="ssp-btn ssp-btn-sm ssp-btn-pri" onClick={() => goStage(0)}>← 返回主流程（概览）</button>
            ) : (
              <>
                <button type="button" className="ssp-btn ssp-btn-sm" disabled={activeStage === 0} onClick={() => goStage(activeStage - 1)}>← 上一步</button>
                {activeStage < STAGE_GROUPS.length - 1 ? (
                  <button type="button" className="ssp-btn ssp-btn-sm ssp-btn-pri" onClick={() => goStage(activeStage + 1)}>下一步 →</button>
                ) : (
                  <button type="button" className="ssp-btn ssp-btn-sm ssp-btn-pri" onClick={() => goStage(0)}>↻ 回到第1步</button>
                )}
              </>
            )}
          </div>
        )}
      </div>

      {/* 完整品牌横幅：默认收起给工作区让位，点击左上角品牌小标展开 */}
      {!fs && heroOpen && (
        <div className="ssp-hero">
          <div className="ssp-brand">
            <div className="ssp-brand-ic">🎬</div>
            <div>
              <h1>短剧工作室</h1>
              <p>剧本创作 · 故事设定 · 分镜导演 · 后期制作 · 审片交付 —— 全流程短剧创作中枢</p>
              <div className="ssp-pills">
                <span className="ssp-pill">当前项目：{project?.name || '暂无项目'}</span>
                <span className="ssp-pill">剧本集数：{project ? (studio.list || []).length + ' 集' : '—'}</span>
                <span className="ssp-pill">当前阶段：{curStage.title}</span>
              </div>
            </div>
          </div>
          <div className="ssp-hero-right">
            <div className="ssp-stage-ring" style={{ '--ssp-pct': Math.round(((activeStage + 1) / STAGE_GROUPS.length) * 100) }}>
              <b>{activeStage + 1}/{STAGE_GROUPS.length}</b>
              <span>阶段</span>
            </div>
            <div className="ssp-hero-meta">
              <span>步骤 <b>{curStage.title}</b></span>
              <span>{curStage.sub}</span>
            </div>
          </div>
        </div>
      )}

      {/* 紧凑顶部第 2 行：原项目/集数工具条 + 当前阶段子标签胶囊 + 助手侧栏开关 */}
      <div className="ssp-combo">
        <div className="ssp-toolbar">
          <ScriptsHeader {...{ askRemove, content, create: studio.create, cur, doResplit: studio.doResplit, fileRef, list: studio.list, menuOpen: studio.menuOpen, menuRef: studio.menuRef, newProject, openWizard, onPickFile: studio.onPickFile, open: studio.open, pid, project, projects, resplitting: studio.resplitting, setMenuOpen: studio.setMenuOpen, setProject, setResplitAsk: studio.setResplitAsk, settings, tab, uploading, kbInfo: studio.kbInfo, fs, onToggleFs: toggleFs, planScope, setPlanScope, bibleAll, setBibleAll, ovScope, setOvScope }} />
        </div>
        <div className="ssp-subtabs">
          {curStage.tabs.length > 1 ? curStage.tabs.map(k => (
            <button key={k} type="button" className={'ssp-subtab' + (tab === k ? ' active' : '')} onClick={() => setTab(k)}>{tabLabel[k] || k}</button>
          )) : (
            <div className="ssp-current-only">
              <span className="ssp-cur-badge">{curStage.icon} 当前菜单：{tabLabel[curStage.tabs[0]] || curStage.title}</span>
              <span className="ssp-cur-desc">{curStage.sub}</span>
            </div>
          )}
        </div>
        {!fs && (
          <button type="button" className={'ssp-btn ssp-btn-sm ssp-doc-toggle' + (docOff ? ' off' : '')} onClick={() => setDocOff(v => !v)} title={docOff ? '展开右侧剧本医生面板' : '收起右侧剧本医生面板，让主工作区横向多出 368px（草稿状态不丢失）'}>
            {docOff ? '⇤ 展开助手' : '收起助手 ⇥'}
          </button>
        )}
      </div>

      <ScriptsModals {...{ importPreview: studio.importPreview, setImportPreview: studio.setImportPreview, importBusy: studio.importBusy, confirmImportSplit: studio.confirmImportSplit, content, cur, delTarget: studio.delTarget, doRemove: studio.doRemove, doResplit: studio.doResplit, list: studio.list, mergeDuplicates: studio.mergeDuplicates, notice: studio.notice, resplitAsk: studio.resplitAsk, resplitTip: studio.resplitTip, resplitting: studio.resplitting, setDelTarget: studio.setDelTarget, setNotice: studio.setNotice, setResplitAsk: studio.setResplitAsk, setResplitTip: studio.setResplitTip,
        scriptHistOpen: studio.scriptHistOpen, setScriptHistOpen: studio.setScriptHistOpen, scriptHistList: studio.scriptHistList, scriptHistBusy: studio.scriptHistBusy, restoreScriptHistory: studio.restoreScriptHistory }} />

      {/* 空白项目轻引导：仅在项目还没有剧本且当前不在剧本页时出现（只调原生 setTab，不改内部逻辑） */}
      {!fs && !(studio.list || []).length && tab !== 'script' && (
        <div className="ssp-blank-guide">
          <span>💡 当前是空白项目，还没有剧本正文；「创作方案」「故事档案」可随时直接设定，也可先写第一集剧本。</span>
          <button type="button" className="ssp-btn ssp-btn-pri ssp-blank-btn" onClick={() => setTab('script')}>去「剧本」写正文 →</button>
        </div>
      )}

      <div className="scr-body">
        <div className="scr-main panel">
          <ScriptsTabContent {...tabP} />
        </div>
        {fs ? (
          <>
            {/* 全屏模式：剧本医生用 JS 控制宽度滑出，推动左侧内容变窄（不遮罩、宽度保持 320px） */}
            <div className={'scr-doc-slide' + (docPop ? ' open' : '')} aria-hidden={!docPop}>
              <div className="scr-doc-slide-in">
                <button className="scr-doc-pop-x" onClick={() => setDocPop(false)} title="收起剧本医生">×</button>
                {doctor}
              </div>
            </div>
            {!docPop && <button className="scr-doc-pop" onClick={() => setDocPop(true)} title="展开剧本医生">剧本医生</button>}
          </>
        ) : (
          <div className="ssp-doc-wrap">{doctor}</div>
        )}
      </div>
    </div>
  )
}
