import React, { useCallback, useEffect, useState } from 'react'
import { get, post } from '../api.js'
import { toast, uiConfirm } from '../ui.js'
import '../maintenance.css'

/* 接口配置 · 备份 · 回滚 · 清理：数据自动备份/下载/恢复、升级前快照与一键回滚、存储空间扫描清理 */
const fmtBytes = (b) => {
  const n = Number(b) || 0
  if (n >= 1073741824) return (n / 1073741824).toFixed(2) + ' GB'
  if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB'
  if (n >= 1024) return Math.round(n / 1024) + ' KB'
  return n + ' B'
}
const fmtTime = (ms) => { try { return ms ? new Date(ms).toLocaleString() : '—' } catch (e) { return '—' } }

export default function MaintenancePanel() {
  const [bk, setBk] = useState(null)
  const [bkSet, setBkSet] = useState(null)
  const [sp, setSp] = useState(null)
  const [core, setCore] = useState(null)
  const [sys, setSys] = useState(null)
  const [scan, setScan] = useState(null)
  const [picked, setPicked] = useState({})
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')

  const downloadBackup = async (name) => {
    if (busy) return
    setBusy('dl')
    try {
      // 公网直连下载备份需要桌面管理口令（同源页面可从 /api/auth/desktop-key 读取）
      let key = ''
      try {
        const kr = await fetch('/api/auth/desktop-key', { cache: 'no-store' })
        if (kr.ok) key = (await kr.json()).key || ''
      } catch (e) {}
      const headers = {}
      if (key) headers['X-Miseva-Admin-Key'] = key
      try {
        const tk = localStorage.getItem('miseva_auth_token')
        if (tk) headers['Authorization'] = 'Bearer ' + tk
      } catch (e) {}
      const r = await fetch('/api/backup/download/' + encodeURIComponent(name), { headers, cache: 'no-store' })
      if (!r.ok) {
        let msg = r.statusText
        try { const j = await r.json(); msg = j.detail || msg } catch (e) {}
        throw new Error(msg)
      }
      const blob = await r.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = name
      document.body.appendChild(a)
      a.click()
      a.remove()
      setTimeout(() => URL.revokeObjectURL(url), 5000)
      toast('已开始下载：' + name)
    } catch (e) {
      toast('下载失败：' + (e.message || e))
    } finally {
      setBusy('')
    }
  }

  const load = useCallback(async () => {
    try {
      const [l, s, c, st] = await Promise.all([get('/api/backup/list'), get('/api/space/status'), get('/api/core/status'), get('/api/system/status')])
      setBk(l); setSp(s); setCore(c); setSys(st)
      setBkSet(l.settings || {})
      setErr('')
    } catch (e) { setErr('读取失败：' + (e.message || e)) }
  }, [])
  useEffect(() => { load() }, [load])

  const saveSet = async () => {
    if (busy) return
    setBusy('set')
    try {
      await post('/api/backup/settings', { auto: !!bkSet.auto, intervalH: Number(bkSet.intervalH) || 24, keep: Number(bkSet.keep) || 5, dbSnapKeep: Number(bkSet.dbSnapKeep) || 7, upgradeKeep: Number(bkSet.upgradeKeep) || 6, includeMedia: !!bkSet.includeMedia, includeKey: !!bkSet.includeKey })
      toast('备份与留存设置已保存（超出份数的旧备份已自动清理）'); await load()
    } catch (e) { toast('保存失败：' + (e.message || e)) }
    setBusy('')
  }
  const runBackup = async (media) => {
    if (busy) return
    if (media && !(await uiConfirm('备份包含成片与素材（体积可能较大、需要一些时间），继续？'))) return
    setBusy(media ? 'media' : 'data')
    try {
      const r = await post('/api/backup/run', { include_media: !!media })
      const names = (r.created || []).map(x => x.name + '（' + fmtBytes(x.bytes) + '）').join('、')
      toast('备份完成：' + (names || '无'))
      await load()
    } catch (e) { toast('备份失败：' + (e.message || e)) }
    setBusy('')
  }
  const restore = async (name) => {
    if (busy) return
    if (!(await uiConfirm(`用备份「${name}」恢复数据库？\n当前数据库会先另存为 pre-restore 备份，恢复后服务自动重启；素材/成片文件不在此包内（不变）。若该备份不含 .enc_key，本机现有密钥保留不变。`, '确认恢复'))) return
    setBusy('restore')
    try {
      await post('/api/backup/restore', { name })
      toast('已恢复数据库，服务正在重启…')
      setTimeout(() => location.reload(), 4500)
    } catch (e) { toast('恢复失败：' + (e.message || e)) }
    setBusy('')
  }
  const rollback = async (id, label) => {
    if (busy) return
    if (!(await uiConfirm(`回滚程序文件到升级前版本「${label}」？\n只还原程序文件并重启服务，不动 data/ 数据库、素材、成片。`, '确认回滚'))) return
    setBusy('rollback')
    try {
      await post('/api/update/rollback', { id })
      toast('已回滚程序文件，服务正在重启…')
      setTimeout(() => location.reload(), 4500)
    } catch (e) { toast('回滚失败：' + (e.message || e)) }
    setBusy('')
  }
  const reCheckCore = async () => {
    if (busy) return
    setBusy('core')
    try { setCore(await get('/api/core/status'))
      toast('内核校验完成')
    } catch (e) { toast('内核校验失败：' + (e.message || e)) }
    setBusy('')
  }
  const freeMem = async () => {
    if (busy) return
    setBusy('mem')
    try {
      await post('/api/comfy/free-memory', {})
      toast('已请求 ComfyUI 释放缓存内存')
      setTimeout(() => { load() }, 1800)
    } catch (e) { toast('释放失败：' + (e.message || e)) }
    setBusy('')
  }
  const doScan = async () => {
    if (busy) return
    setBusy('scan')
    try {
      setScan(await get('/api/space/scan'))
      setPicked({})
    } catch (e) { toast('扫描失败：' + (e.message || e)) }
    setBusy('')
  }
  const togglePick = (rel) => setPicked(p => ({ ...p, [rel]: !p[rel] }))
  const pickAll = () => {
    const next = {}
    for (const c of (scan?.candidates || [])) next[c.rel] = true
    setPicked(next)
  }
  const doClean = async (items) => {
    if (busy || !items || !items.length) return
    const chosen = (scan?.candidates || []).filter(c => items.includes(c.rel))
    if (!chosen.length) return
    const bytes = chosen.reduce((a, c) => a + (Number(c.bytes) || 0), 0)
    const lines = chosen.slice(0, 8).map(c => '· ' + c.rel).join('\n') + (chosen.length > 8 ? `\n… 另有 ${chosen.length - 8} 项` : '')
    if (!(await uiConfirm(`只清理你勾选的 ${chosen.length} 个文件（${fmtBytes(bytes)}）：\n\n${lines}\n\n这些文件都在 data/assets 或 data/thumbs 内，并由扫描校验过；不影响项目数据、数据库、备份。`, '确认清理选中'))) return
    setBusy('clean')
    try {
      const r = await post('/api/space/clean', { items })
      toast(`已清理 ${r.removed} 个文件，释放 ${fmtBytes(r.freed_bytes)}`)
      setScan(null); setPicked({}); await load()
    } catch (e) { toast('清理失败：' + (e.message || e)) }
    setBusy('')
  }

  if (err) return <div className="ac-section"><div className="ac-msg">{err}</div></div>
  if (!bk || !bkSet || !sp) return <div className="ac-section"><div className="hint">读取中…</div></div>
  const dataB = bk.data || [], mediaB = bk.media || [], upB = bk.upgrade || [], dbSnaps = bk.db_snapshots || []
  const st = bkSet.lastAt ? timeAgo(bkSet.lastAt) : '尚未备份'
  const cands = scan?.candidates || []
  const pickedList = cands.filter(c => picked[c.rel]).map(c => c.rel)
  const pickedBytes = cands.filter(c => picked[c.rel]).reduce((a, c) => a + (Number(c.bytes) || 0), 0)
  const shown = cands.slice(0, 200)
  const memTotal = Number(sys?.mem?.total_gb) || 0
  const memUsed = Number(sys?.mem?.used_gb) || 0
  const memPct = memTotal ? Math.max(0, Math.min(100, Math.round(memUsed / memTotal * 100))) : 0
  const memCls = memPct >= 90 ? 'bad' : (memPct >= 80 ? 'warn' : '')

  return (
    <>
      {/* 内核状态 */}
      <div className="ac-section">
        <h3>内核 · Miseva Core <span className="hint">写作规则 / 提示词检查 / 预设 / 配方 / 写稿技能的统一核心，自带版本与哈希自检</span></h3>
        {core ? (
          <div className="mt-row">
            <span className={'mt-tag ' + (core.ok ? 'ok' : 'bad')}>{core.ok ? '校验通过' : '异常'}</span>
            <span className="mt-name">v{core.version || '?'} · ABI {core.abi ?? '?'} · {core.build || '—'}</span>
            <span className="mt-sub">{core.files ?? 0} 个核心文件{core.checkedAt ? ' · ' + fmtTime(core.checkedAt) : ''}</span>
            <span className="mt-ops"><button className="btn small" disabled={!!busy} onClick={reCheckCore}>{busy === 'core' ? '校验中…' : '重新校验'}</button></span>
          </div>
        ) : <div className="hint">读取中…</div>}
        {core && core.ok === false && (
          <div className="mt-meta">异常：{core.message || '内核文件与清单不一致'}
            {(core.missing || []).length ? ' · 缺失：' + core.missing.slice(0, 5).join('、') : ''}
            {(core.mismatched || []).length ? ' · 被改动：' + core.mismatched.slice(0, 5).join('、') : ''}
          </div>
        )}
        <div className="mt-meta">修改内核规则后重新生成清单即可（<code>deploy/check_all.sh</code> 与 <code>deploy/make_release.py</code> 会自动刷新），不需要重做内核。</div>
      </div>

      {/* 容器内存（cgroup） */}
      <div className="ac-section">
        <h3>容器内存 <span className="hint">按 cgroup 实际配额计算（不用宿主机 free）；≥80% 黄色、≥90% 红色告警</span></h3>
        {sys?.mem ? (
          <>
            <div className="mt-meta">已用 {sys.mem.used_gb} GB / 共 {sys.mem.total_gb} GB（{memPct}%）· 可用 {sys.mem.available_gb} GB</div>
            <div className={'mt-membar ' + memCls}><i style={{ width: memPct + '%' }} /></div>
            {memPct >= 80 && (
              <div className="mt-meta">{memPct >= 90 ? '内存接近容器上限，建议先释放缓存再启动大模型：' : '内存使用偏高，可在空闲时释放缓存：'}</div>
            )}
            <div className="row-gap" style={{ marginTop: 8 }}>
              <button className="btn small" disabled={!!busy} onClick={freeMem}>{busy === 'mem' ? '释放中…' : '释放 ComfyUI 缓存内存'}</button>
              <button className="btn small" onClick={load}>刷新</button>
            </div>
          </>
        ) : <div className="hint">读取中…</div>}
      </div>

      {/* 自动备份 */}
      <div className="ac-section">
        <h3>数据备份 <span className="hint">轻包 = 数据库一致快照 + 顶层配置（默认不含密钥 .enc_key）；含成片/素材的大包单独打</span></h3>
        <div className="mt-grid">
          <label className="mt-switch"><input type="checkbox" checked={!!bkSet.auto} onChange={e => setBkSet(s => ({ ...s, auto: e.target.checked }))} /><span>自动备份（轻包）</span></label>
          <label className="mt-field"><span>间隔（小时）</span><input type="number" min="1" max="720" value={bkSet.intervalH} onChange={e => setBkSet(s => ({ ...s, intervalH: e.target.value }))} /></label>
          <label className="mt-field"><span>数据包保留份数</span><input type="number" min="1" max="50" value={bkSet.keep} onChange={e => setBkSet(s => ({ ...s, keep: e.target.value }))} /></label>
          <label className="mt-field"><span>数据库快照保留份数</span><input type="number" min="1" max="50" value={bkSet.dbSnapKeep ?? 7} onChange={e => setBkSet(s => ({ ...s, dbSnapKeep: e.target.value }))} /></label>
          <label className="mt-field"><span>升级回滚保留份数</span><input type="number" min="1" max="30" value={bkSet.upgradeKeep ?? 6} onChange={e => setBkSet(s => ({ ...s, upgradeKeep: e.target.value }))} /></label>
          <label className="mt-switch"><input type="checkbox" checked={!!bkSet.includeMedia} onChange={e => setBkSet(s => ({ ...s, includeMedia: e.target.checked }))} /><span>手动备份时默认带成片/素材</span></label>
          <label className="mt-switch"><input type="checkbox" checked={!!bkSet.includeKey} onChange={e => setBkSet(s => ({ ...s, includeKey: e.target.checked }))} /><span>手动备份时包含密钥 .enc_key（换机恢复用，请妥善保管）</span></label>
          <button className="btn small" disabled={busy === 'set'} onClick={saveSet}>保存设置</button>
        </div>
        <div className="mt-meta">上次备份：{st}{bkSet.lastError ? ` · 上次异常：${bkSet.lastError}` : ''} · 备份包默认不含 .enc_key：同一实例恢复无需密钥；换到新实例恢复后需重新填写接口密钥（除非勾选包含密钥）。{bk.mirror_dir ? ` · 异盘镜像：${bk.mirror_dir}` : ''} · 云端实例请定期把备份包「下载到本机」，只留在实例盘上不算异地备份。</div>
        <div className="row-gap" style={{ marginTop: 8 }}>
          <button className="btn primary" disabled={!!busy} onClick={() => runBackup(false)}>{busy === 'data' || busy === 'media' ? '备份中…' : '立即备份（轻包）'}</button>
          <button className="btn" disabled={!!busy} onClick={() => runBackup(true)}>立即备份（含成片/素材）</button>
          <button className="btn" onClick={load}>刷新列表</button>
        </div>
      </div>

      {/* 备份列表 */}
      <div className="ac-section">
        <h3>已有备份 <span className="hint">数据包可下载到本机，也可用于恢复数据库（恢复后服务自动重启）</span></h3>
        {!dataB.length && !mediaB.length && !dbSnaps.length ? <div className="hint">暂无备份：点上方「立即备份」创建第一份。</div> : (
          <div className="mt-list">
            {dataB.map(b => (
              <div className="mt-row" key={b.name}>
                <span className="mt-tag ok">数据</span>
                <span className="mt-name" title={b.name}>{b.name}</span>
                <span className="mt-sub">{fmtBytes(b.bytes)} · {fmtTime(b.created_at)}</span>
                <span className="mt-ops">
                  <button className="btn small" disabled={!!busy} onClick={() => downloadBackup(b.name)}>下载到本机</button>
                  <button className="btn small" disabled={!!busy} onClick={() => restore(b.name)}>恢复数据库</button>
                </span>
              </div>
            ))}
            {mediaB.map(b => (
              <div className="mt-row" key={b.name}>
                <span className="mt-tag media">成片/素材</span>
                <span className="mt-name" title={b.name}>{b.name}</span>
                <span className="mt-sub">{fmtBytes(b.bytes)} · {fmtTime(b.created_at)}</span>
                <span className="mt-ops"><button className="btn small" disabled={!!busy} onClick={() => downloadBackup(b.name)}>下载到本机</button></span>
              </div>
            ))}
            {dbSnaps.map(b => (
              <div className="mt-row" key={b.name}>
                <span className="mt-tag">数据库快照</span>
                <span className="mt-name" title={b.name}>{b.name}</span>
                <span className="mt-sub">{fmtBytes(b.bytes)} · {fmtTime(b.created_at)}</span>
                <span className="mt-ops">
                  <button className="btn small" disabled={!!busy} onClick={() => downloadBackup(b.name)}>下载到本机</button>
                  <button className="btn small" disabled={!!busy} onClick={() => restore(b.name)}>恢复数据库</button>
                </span>
              </div>
            ))}
          </div>
        )}
        {dbSnaps.length > 0 && !dataB.length && !mediaB.length ? <div className="mt-meta">上面是系统每日自动保存的数据库快照（不含素材/成片文件，不包含 .enc_key；同一实例恢复不会丢失已存密钥，换机恢复请优先用「立即备份」生成的轻包）。</div> : null}
      </div>

      {/* 升级回滚 */}
      <div className="ac-section">
        <h3>升级回滚 <span className="hint">每次「应用与更新」升级前会自动快照程序文件（自动保留最近 {bkSet.upgradeKeep || 6} 份）；回滚只还原程序，不动数据</span></h3>
        {!upB.length ? <div className="hint">暂无升级快照：通过「应用与更新」升级后会自动生成。</div> : (
          <div className="mt-list">
            {upB.map(u => (
              <div className="mt-row" key={u.id}>
                <span className="mt-tag">升级前</span>
                <span className="mt-name" title={u.id}>v{u.from || '?'} → v{u.to || '?'} · {u.title || '升级'}</span>
                <span className="mt-sub">{u.files} 个文件 · {fmtBytes(u.bytes)} · {fmtTime(u.at)}</span>
                <span className="mt-ops"><button className="btn small" disabled={!!busy} onClick={() => rollback(u.id, `v${u.from || '?'}`)}>回滚到此版本</button></span>
              </div>
            ))}
          </div>
        )}
        <div className="mt-meta">终端备用：<code>python3 /opt/aistudio/deploy/app-rollback.py --list</code>（面板升级失败时也能用）；回滚后若需再升级，到「应用与更新」重新检查即可。</div>
      </div>

      {/* 存储清理 */}
      <div className="ac-section">
        <h3>存储空间 <span className="hint">data 目录共 {fmtBytes(sp.total_bytes)}{sp.disk ? ` · 磁盘剩余 ${fmtBytes(sp.disk.free)} / 共 ${fmtBytes(sp.disk.total)}` : ''}</span></h3>
        <div className="mt-tops">
          {(sp.tops || []).slice(0, 8).map(t => (
            <span key={t.name} className="mt-top" title={t.name}><b>{t.name}</b> {fmtBytes(t.bytes)}</span>
          ))}
        </div>
        <div className="row-gap" style={{ marginTop: 8 }}>
          <button className="btn" disabled={!!busy} onClick={doScan}>{busy === 'scan' ? '扫描中…' : '重新扫描'}</button>
          {scan && <button className="btn small" disabled={!!busy || !cands.length} onClick={pickAll}>全选（{cands.length}）</button>}
          {scan && <button className="btn small" disabled={!!busy || !pickedList.length} onClick={() => setPicked({})}>清空勾选</button>}
          <button className="btn primary" disabled={!!busy || !pickedList.length} onClick={() => doClean(pickedList)}>{busy === 'clean' ? '清理中…' : `清理勾选（${pickedList.length} 项${pickedList.length ? ' · ' + fmtBytes(pickedBytes) : ''}）`}</button>
        </div>
        {scan && (
          <div className="mt-scan">
            <div className="mt-meta">扫描结果：共 {scan.count} 项 · {fmtBytes(scan.total_bytes)}（孤儿 {scan.by_kind?.orphan ? fmtBytes(scan.by_kind.orphan) : '0 B'} · 临时 {scan.by_kind?.tmp ? fmtBytes(scan.by_kind.tmp) : '0 B'} · 缩略图 {scan.by_kind?.thumb ? fmtBytes(scan.by_kind.thumb) : '0 B'}）。默认不勾选任何文件，只会清理你勾选的条目。</div>
            {!scan.count ? <div className="hint">很干净：没有可清理项。</div> : (
              <div className="mt-scan-list">
                {shown.map(c => (
                  <label className={'mt-scan-row mt-scan-pick' + (picked[c.rel] ? ' on' : '')} key={c.rel} title={c.reason}>
                    <input type="checkbox" checked={!!picked[c.rel]} onChange={() => togglePick(c.rel)} />
                    <span className={'mt-tag ' + (c.kind === 'orphan' ? 'bad' : '')}>{c.kind === 'orphan' ? '孤儿' : c.kind === 'tmp' ? '临时' : '缩略图'}</span>
                    <span className="mt-name">{c.rel}</span>
                    <span className="mt-sub">{fmtBytes(c.bytes)}</span>
                  </label>
                ))}
              </div>
            )}
            {cands.length > shown.length && <div className="mt-meta">列表只显示前 {shown.length} 项；「全选」会包含全部 {cands.length} 项。</div>}
          </div>
        )}
        <div className="mt-meta">防误删保护已启用：① 手机 APP 安装包目录（assets/mobile，含 miseva-latest.apk / version.json）、用户上传目录（uploads）、创作输入目录（creator_inputs）、公共演示目录（common）、3D 模型目录（models3d）、素材库（library）一律硬保护，绝不列入清理；② 孤儿只判定 24 小时前生成且全库无引用的常见图片/音视频文件，APK/文档/压缩包/模型/配置等非媒体格式永不列为孤儿；③ 临时文件须超 30 分钟未修改才扫描，正在写入的文件不动；④ 清理只删除你勾选的条目（后端强制校验具体条目，禁止整批清空），缩略图缓存可随时重建。</div>
      </div>
    </>
  )
}

function timeAgo(ms) {
  try {
    const s = Math.max(0, (Date.now() - Number(ms)) / 1000)
    if (s < 60) return '刚刚'
    if (s < 3600) return Math.round(s / 60) + ' 分钟前'
    if (s < 86400) return Math.round(s / 3600) + ' 小时前'
    return new Date(Number(ms)).toLocaleString()
  } catch (e) { return '—' }
}
