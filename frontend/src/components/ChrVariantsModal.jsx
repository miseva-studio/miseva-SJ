import React, { useEffect, useRef, useState } from 'react'
import { get, post, patch, del } from '../api.js'
import { toast, uiConfirm } from '../ui.js'

// 素材库角色「更多 → 造型与服饰管理」弹窗：素材库仍只显示一张母图，多套造型/服饰在本弹窗内管理与生成
export default function ChrVariantsModal({ asset, onClose, onChanged }) {
  const aid = asset && asset.id
  const [data, setData] = useState({ base: { prompt: '', imageUrl: '' }, items: [], name: (asset && asset.name) || '' })
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState('')
  const [basePrompt, setBasePrompt] = useState(asset ? (asset.prompt || '') : '')
  const [form, setForm] = useState({ label: '', prompt: '', keywords: '' })
  const [refSrc, setRefSrc] = useState('master') // 'master' 或某个变体 id
  const [drafts, setDrafts] = useState({})
  const [pendingGen, setPendingGen] = useState({}) // vid -> 触发时的时间戳 ms
  const fileInputRef = useRef(null)
  const uploadTargetRef = useRef('')
  const [tick, setTick] = useState(0)

  const load = async (silent = false) => {
    if (!aid) return
    try {
      const r = await get('/api/assets/' + encodeURIComponent(aid) + '/variants')
      const items = (r && r.items) || []
      setData({ base: (r && r.base) || {}, items, name: (r && r.name) || asset.name })
      setBasePrompt(p => {
        // 首次或未被编辑时同步母版最新 prompt
        return p
      })
      setDrafts(prev => {
        const next = { ...prev }
        for (const it of items) {
          if (!next[it.id]) next[it.id] = { label: it.label, prompt: it.prompt, keywords: (it.keywords || []).join('，') }
        }
        return next
      })
      // 检测生成中的变体是否已完成（updated_at 大于发起时间且已有图片路径）
      const doneIds = []
      setPendingGen(pg => {
        const next = { ...pg }
        for (const it of items) {
          const st = next[it.id]
          if (st && it.image_path && Number(it.updated_at || 0) >= st - 2000) {
            delete next[it.id]
            doneIds.push(it)
          }
        }
        return next
      })
      for (const d of doneIds) toast(`造型「${d.label}」参考图已生成（人脸已按底图锁定）`)
    } catch (e) {
      if (!silent) toast('加载造型列表失败：' + (e.message || e))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load(false) }, [aid])

  const pendingCount = Object.keys(pendingGen).length
  useEffect(() => {
    if (!pendingCount) return
    const t = setInterval(() => {
      setTick(x => x + 1)
      load(true)
    }, 4000)
    return () => clearInterval(t)
  }, [pendingCount])

  const refPathForGen = () => {
    if (refSrc === 'master') return ''
    const v = (data.items || []).find(x => x.id === refSrc)
    return (v && v.image_path) || ''
  }

  const saveBase = async () => {
    if (busy) return
    setBusy('base')
    try {
      await patch('/api/assets/' + encodeURIComponent(aid), { prompt: basePrompt })
      toast('母版默认造型描述已保存（脸型五官仍由母版参考图锁定，不限制后续其他造型）')
      if (onChanged) await onChanged()
      await load(true)
    } catch (e) { toast('保存失败：' + (e.message || e)) } finally { setBusy('') }
  }

  const triggerGen = async (vid) => {
    const stMap = { ...pendingGen, [vid]: Date.now() }
    setPendingGen(stMap)
    try {
      await post('/api/asset-variants/' + encodeURIComponent(vid) + '/generate-image', { ref_image_path: refPathForGen() })
      toast('已开始生成保人脸造型图，进度见右下角浮窗；完成后本弹窗自动刷新显示')
    } catch (e) {
      setPendingGen(prev => { const n = { ...prev }; delete n[vid]; return n })
      toast('启动造型图生成失败：' + (e.message || e))
    }
  }

  const addAndGen = async (andGen) => {
    if (busy) return
    const label = form.label.trim()
    const prompt = form.prompt.trim()
    if (!label) { toast('请填写造型名称（如：黑色皮衣休闲版）'); return }
    if (andGen && !prompt) { toast('请填写造型文字描述/提示词后再生成'); return }
    setBusy('add')
    try {
      const kwArr = form.keywords.split(/[，,、\s]+/).map(x => x.trim()).filter(Boolean)
      const r = await post('/api/assets/' + encodeURIComponent(aid) + '/variants', { label, prompt, keywords: kwArr })
      const vid = r && r.item && r.item.id
      setForm({ label: '', prompt: '', keywords: '' })
      await load(true)
      if (vid && andGen) await triggerGen(vid)
      else if (vid) toast('造型已添加（未出图），可在下方卡片点「生成保人脸造型图」或上传图片')
    } catch (e) { toast('添加造型失败：' + (e.message || e)) } finally { setBusy('') }
  }

  const saveItem = async (vid) => {
    const d = drafts[vid]
    if (!d || busy) return
    setBusy('save:' + vid)
    try {
      const kws = String(d.keywords || '').split(/[，,、\s]+/).map(x => x.trim()).filter(Boolean)
      await patch('/api/asset-variants/' + encodeURIComponent(vid), { label: d.label, prompt: d.prompt, keywords: kws })
      toast('造型文字描述已保存')
      await load(true)
    } catch (e) { toast('保存失败：' + (e.message || e)) } finally { setBusy('') }
  }

  const genItem = async (it) => {
    const d = drafts[it.id]
    // 若用户刚编辑过描述，先保存再生成，确保按最新提示词出图
    if (d && (d.prompt !== it.prompt || d.label !== it.label || d.keywords !== (it.keywords || []).join('，'))) {
      try {
        await patch('/api/asset-variants/' + encodeURIComponent(it.id), { label: d.label, prompt: d.prompt, keywords: String(d.keywords || '').split(/[，,、\s]+/).map(x => x.trim()).filter(Boolean) })
      } catch (e) {}
    }
    await triggerGen(it.id)
  }

  const removeItem = async (it) => {
    const ok = await uiConfirm(`删除造型「${it.label}」？已出片使用该造型的段落不受影响，后续自动匹配将不再选它。`, '删除造型')
    if (!ok) return
    try {
      await del('/api/asset-variants/' + encodeURIComponent(it.id))
      toast('已删除造型')
      await load(true)
    } catch (e) { toast('删除失败：' + (e.message || e)) }
  }

  const pickUpload = (vid) => {
    uploadTargetRef.current = vid
    if (fileInputRef.current) fileInputRef.current.click()
  }

  const onFileChosen = async (e) => {
    const f = e.target.files && e.target.files[0]
    e.target.value = ''
    const vid = uploadTargetRef.current
    if (!f || !vid) return
    setBusy('up:' + vid)
    try {
      const fd = new FormData()
      fd.append('file', f)
      const r = await fetch('/api/asset-variants/' + encodeURIComponent(vid) + '/upload-image', { method: 'POST', body: fd })
      const j = await r.json()
      if (!r.ok || !j.ok) throw new Error(j.detail || ('HTTP ' + r.status))
      toast('已上传造型参考图')
      await load(true)
    } catch (err) { toast('上传失败：' + (err.message || err)) } finally { setBusy('') }
  }

  const baseImg = data.base && data.base.imageUrl
  return (
    <>
      <div className="sta-modal-mask" onClick={onClose} />
      <div className="sta-modal cv-modal" onClick={e => e.stopPropagation()}>
        <div className="sta-modal-t cv-m-head">
          <span>造型与服饰管理 · {data.name || asset.name || ''}</span>
          <button className="cv-m-x" onClick={onClose}>×</button>
        </div>
        <div className="cv-m-tip">
          素材库里该角色<strong>始终只显示一张母图</strong>；母版负责锁定人物骨相五官（脸型不因换装改变），不同场合、剧情状态、服装通过下面的「造型变体」承载。
          在导演台里默认<strong>按本段场景、人物状态与场合自动匹配</strong>本段参考造型，也可在角色卡左上胶囊手动指定。
        </div>

        <div className="cv-m-sec-t">1. 母版（默认造型 · 锁定骨相与常规服装）</div>
        <div className="cv-m-base">
          <div className="cv-m-imgbox cv-m-base-img">
            {baseImg ? <img src={baseImg} alt="" /> : <span>暂无母版图</span>}
          </div>
          <div className="cv-m-base-r">
            <div className="cv-m-lb">母版默认外观与服装描述（角色卡基础提示词）</div>
            <textarea className="cv-m-ta" rows={4} value={basePrompt} onChange={e => setBasePrompt(e.target.value)} placeholder="写人物恒定骨相五官 + 最常见的基础整洁常服即可；特殊服装请在下方建独立造型变体，不要写死在母版里" />
            <div className="cv-m-row-end">
              <button className="sta-btn" disabled={busy === 'base'} onClick={saveBase}>{busy === 'base' ? '保存中…' : '保存母版描述'}</button>
            </div>
          </div>
        </div>

        <div className="cv-m-sec-t">2. 添加新造型 / 服饰</div>
        <div className="cv-m-addbox">
          <div className="cv-m-grid2">
            <label className="cv-m-field"><span>造型名称（必填）</span>
              <input className="cv-m-in" value={form.label} onChange={e => setForm({ ...form, label: e.target.value })} placeholder="如：黑色皮衣休闲版 / 晚宴西装版 / 受伤狼狈版" />
            </label>
            <label className="cv-m-field"><span>适用场合或剧情关键词（选填，逗号分隔）</span>
              <input className="cv-m-in" value={form.keywords} onChange={e => setForm({ ...form, keywords: e.target.value })} placeholder="如：皮衣，机车，夜场，冷峻（留空自动提取）" />
            </label>
          </div>
          <label className="cv-m-field" style={{ marginTop: 8 }}><span>造型文字描述 / 提示词（重点写服装、配饰、发型状态与气质，脸型会自动沿用底图）</span>
            <textarea className="cv-m-ta" rows={3} value={form.prompt} onChange={e => setForm({ ...form, prompt: e.target.value })}
              placeholder="如：身穿黑色哑光机车皮夹克，银色拉链，内搭纯白圆领T恤，下穿深灰色直筒牛仔裤，双手插兜，神态冷峻随性，纯浅灰背景" />
          </label>
          <div className="cv-m-form-bar">
            <label className="cv-m-refsel">参考人脸底图：
              <select value={refSrc} onChange={e => setRefSrc(e.target.value)}>
                <option value="master">当前母版图</option>
                {(data.items || []).filter(x => x.image_path).map(x => <option key={x.id} value={x.id}>{x.label}</option>)}
              </select>
            </label>
            <div className="cv-m-row-end">
              <button className="sta-btn" disabled={!!busy} onClick={() => addAndGen(false)}>仅保存造型文字</button>
              <button className="sta-btn accent" disabled={!!busy} onClick={() => addAndGen(true)}>{busy === 'add' ? '创建中…' : '✦ 生成造型图（保人脸不变）'}</button>
            </div>
          </div>
        </div>

        <div className="cv-m-sec-t">3. 已有造型（{data.items.length} 套）</div>
        {loading ? <div className="cv-m-empty">正在加载…</div> : (
          !data.items.length ? <div className="cv-m-empty">还没有额外造型。在上方填写名称与文字描述，点击「生成造型图」即可得到保持当前人脸的新造型参考图。</div> : (
            <div className="cv-m-grid">
              {data.items.map(it => {
                const d = drafts[it.id] || { label: it.label, prompt: it.prompt, keywords: (it.keywords || []).join('，') }
                const gening = !!pendingGen[it.id]
                return (
                  <div key={it.id} className="cv-m-card">
                    <div className="cv-m-imgbox">
                      {it.imageUrl ? <img src={it.imageUrl} alt="" /> : <span>未出图</span>}
                      {gening ? <div className="cv-m-gening">生成中…<em>右下角可看进度</em></div> : null}
                    </div>
                    <div className="cv-m-card-b">
                      <input className="cv-m-in cv-m-card-t" value={d.label} onChange={e => setDrafts({ ...drafts, [it.id]: { ...d, label: e.target.value } })} placeholder="造型名称" />
                      <textarea className="cv-m-ta" rows={3} value={d.prompt} onChange={e => setDrafts({ ...drafts, [it.id]: { ...d, prompt: e.target.value } })} placeholder="造型外观/服装文字描述" />
                      <input className="cv-m-in cv-m-kw" value={d.keywords} onChange={e => setDrafts({ ...drafts, [it.id]: { ...d, keywords: e.target.value } })} placeholder="匹配关键词（逗号分隔）" />
                      <div className="cv-m-card-acts">
                        <button className="sta-btn cv-m-sm" disabled={busy === 'save:' + it.id} onClick={() => saveItem(it.id)}>保存描述</button>
                        <button className="sta-btn cv-m-sm" disabled={gening} onClick={() => genItem(it)}>{it.imageUrl ? '重生成' : '生成图'}</button>
                        <button className="sta-btn cv-m-sm" disabled={busy === 'up:' + it.id} onClick={() => pickUpload(it.id)}>上传图</button>
                        <button className="sta-btn cv-m-sm cv-m-del" onClick={() => removeItem(it)}>删除</button>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          )
        )}
        <input ref={fileInputRef} type="file" accept="image/*" style={{ display: 'none' }} onChange={onFileChosen} />
        <div className="sta-modal-foot" style={{ marginTop: 4 }}>
          <span className="cv-m-foot-note">{pendingCount ? `有 ${pendingCount} 张造型图正在生成，弹窗会自动刷新…` : '提示：自动匹配在生成提示词时按本段剧情锁定，切换造型后重新生成提示词即可同步参考图与文字。'}</span>
          <button className="sta-btn accent" onClick={onClose}>完成</button>
        </div>
      </div>
    </>
  )
}
