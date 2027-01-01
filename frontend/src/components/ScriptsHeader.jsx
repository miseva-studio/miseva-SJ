import React from 'react'

/* 短剧工作室 · 顶部：项目切换 / 剧本选择 / 项目库 / 项目系统入口（新建·上传入口在剧本内容区，不放右上角） */
const epLabel = (i, s) => {
  const raw = String((s && s.title) || '').trim()
  const m = raw.match(/^第\s*([0-9一二三四五六七八九十百千]+)\s*[集话章节回][\s·\-—_.:：、]*/i)
  const num = m ? m[1] : String(i + 1)
  const cleaned = m ? raw.slice(m[0].length).trim() : raw
  return '第' + num + '集 · ' + (cleaned || '未命名')
}

export default function ScriptsHeader(P) {
  const {
    cur, fileRef, list, newProject, onPickFile, open,
    pid, project, projects, setProject, tab, kbInfo,
    planScope, setPlanScope, bibleAll, setBibleAll,
    fs, onToggleFs, openWizard,
  } = P
  return (
    <div className="scr-head">
      <div className="scr-head-left">
        <h2>短剧工作室</h2>
        <select className="scr-projsel" value={pid || ''} onChange={async e => {
          const v = e.target.value
          if (v === '__new__') {
            if (openWizard) openWizard()
            else if (newProject) { const p = await newProject('新项目'); if (p) setProject(p.id) }
          }
          else if (setProject) setProject(v)
        }} title="工作室与项目系统共用当前项目">
          {!(projects || []).length && <option value="">{project ? project.name : '暂无项目'}</option>}
          {(projects || []).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
          <option value="__new__">＋ 新建项目…</option>
        </select>
        {tab === 'overview' ? (
          <span className="scr-select scr-select-whole" style={{ display: 'inline-flex', alignItems: 'center', cursor: 'default', fontSize: 12.5 }} title="概览面向整个项目全部剧集，不绑定单一集">整体 · 全部 {list.length} 集</span>
        ) : tab === 'plan' ? (
          <select className="scr-select" value={planScope === 'episode' && cur ? cur.id : '__all__'} disabled={!list.length} title="创作方案默认面向全集（项目默认方案，全片生效）；选具体某一集可编辑该集的本集覆盖" onChange={e => {
            const v = e.target.value
            if (v === '__all__') { if (setPlanScope) setPlanScope('project'); return }
            const s = list.find(x => x.id === v)
            if (s) { open(s); if (setPlanScope) setPlanScope('episode') }
          }}>
            <option value="__all__">全部集 · 共 {list.length} 集</option>
            {list.map((s, i) => <option key={s.id} value={s.id}>{epLabel(i, s)}</option>)}
          </select>
        ) : tab === 'bible' ? (
          <select className="scr-select" value={bibleAll ? '__all__' : (cur ? cur.id : '__all__')} disabled={!list.length} title="故事档案默认面向全部剧集；选具体某一集可定位当前集上下文" onChange={e => {
            const v = e.target.value
            if (v === '__all__') { if (setBibleAll) setBibleAll(true); return }
            const s = list.find(x => x.id === v)
            if (s) { open(s); if (setBibleAll) setBibleAll(false) }
          }}>
            <option value="__all__">全部集 · 共 {list.length} 集</option>
            {list.map((s, i) => <option key={s.id} value={s.id}>{epLabel(i, s)}</option>)}
          </select>
        ) : (
        <select className="scr-select" value={cur ? cur.id : ''} disabled={!list.length} title={!list.length ? '当前项目还没有剧本，请在「剧本」页上传或新建' : '切换当前集'} onChange={e => { const s = list.find(x => x.id === e.target.value); if (s) open(s) }}>
          {!list.length && <option value="">暂无剧本</option>}
          {list.map((s, i) => <option key={s.id} value={s.id}>{epLabel(i, s)}</option>)}
        </select>
        )}
        {kbInfo ? (
          <a className="scr-kb-chip" href={'#/knowledge?kb=' + encodeURIComponent(kbInfo.id || '')} title={'项目联动项目库：' + kbInfo.name + '（' + (kbInfo.docs || 0) + ' 篇文档，改动自动同步）· 点击打开项目库'}>
            📚 项目库 · <span className="scr-kb-name">{kbInfo.name}</span>
          </a>
        ) : (
          <a className="scr-kb-chip none" href="#/knowledge" title="当前项目还没有关联项目库，点击打开项目库">📚 未关联项目库</a>
        )}
        <button className="sbx-btn" title="打开当前项目的项目系统" onClick={() => { location.hash = '#/project?mod=' + (tab === 'director' || tab === 'deliver' ? 'storyboard' : tab === 'assets' ? 'assets' : tab === 'links' ? 'segments' : 'script') }}>项目系统 →</button>
      </div>
      <button className={'sbx-btn scr-fs-btn' + (fs ? ' on' : '')} onClick={onToggleFs} title={fs ? '关闭全屏（Esc）' : '开启全屏'} aria-label={fs ? '关闭全屏' : '开启全屏'}>
        <span className="scr-fs-tx">{fs ? '关闭全屏' : '开启全屏'}</span>
      </button>
      <input ref={fileRef} type="file" accept=".txt,.md,.markdown,.doc,.docx,.text,.fountain" style={{ display: 'none' }} onChange={onPickFile} />
    </div>
  )
}
