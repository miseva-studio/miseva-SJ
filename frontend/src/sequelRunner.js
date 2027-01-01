import { get, post } from './api.js'

export async function getSequelStatus(pid, bookId = '') {
  const q = bookId ? ('?book_id=' + encodeURIComponent(bookId)) : ''
  return get(`/api/projects/${encodeURIComponent(pid)}/sequel/status${q}`)
}

export async function linkBookToProject(bid, pid) {
  return post(`/api/novel/books/${encodeURIComponent(bid)}/link-external`, { project_id: pid })
}

/* 把超出一方转换成落后一方（复用后端成熟 link-sync AI 转换器，自带项目库同步） */
export async function runConvertBatch(pid, bookId, direction, eps, onProgress) {
  if (!bookId) throw new Error('请先选择并关联一本小说，再执行双向补齐')
  const list = Array.isArray(eps) ? eps.slice() : []
  if (!list.length) return { ok: true, total: 0, done: 0, failed: 0, results: [], message: '两边集数已齐平，没有需要补齐的超出集' }
  const results = []
  let done = 0, failed = 0
  for (let i = 0; i < list.length; i++) {
    const ep = list[i]
    const isS2N = direction === 'script_to_novel'
    const label = isS2N ? `正在把第 ${ep} 集剧本扩写为小说章节…` : `正在把第 ${ep} 章小说改编为剧本…`
    if (onProgress) onProgress({ current: i, total: list.length, done, failed, label: `(${i + 1}/${list.length}) ` + label })
    try {
      const r = await post(`/api/novel/books/${encodeURIComponent(bookId)}/link-sync/${isS2N ? 'chapter-from-script' : 'script-from-chapter'}`, { ep_num: ep, overwrite: false })
      if (r && r.skipped) {
        done++
        results.push({ ep_num: ep, ok: true, skipped: true, chars: r.chars || 0 })
      } else if (r && r.ok) {
        done++
        results.push({ ep_num: ep, ok: true, chars: r.chars || 0, via: r.via || 'ai', title: r.title || '' })
      } else {
        failed++
        results.push({ ep_num: ep, ok: false, error: '转换未返回成功状态' })
      }
    } catch (e) {
      failed++
      results.push({ ep_num: ep, ok: false, error: (e && e.message) || String(e) })
    }
    if (onProgress) onProgress({ current: i + 1, total: list.length, done, failed, label: `第 ${ep} 集处理完毕` })
  }
  const msg = `${direction === 'script_to_novel' ? '剧本→小说' : '小说→剧本'}补齐完成：成功 ${done} 集，失败 ${failed} 集（共处理 ${list.length} 集）`
  return { ok: failed === 0, total: list.length, done, failed, results, message: msg }
}

/* 集数齐平后的续写：target = 'both'（双方同步）| 'script'（只剧本）| 'novel'（只小说） */
export async function runWriteBatch(pid, opts = {}, onProgress) {
  const pureScript = !!opts.pureScript
  const target = pureScript ? 'script' : (['script', 'novel', 'both'].includes(opts.target) ? opts.target : 'both')
  const count = Math.max(1, Math.min(10, Number(opts.count) || 1))
  const hint = String(opts.hint || '').trim()
  const bookId = pureScript ? '' : (opts.bookId || '')
  const items = []
  for (let i = 0; i < count; i++) {
    if (onProgress) onProgress({ current: i, total: count, label: `(${i + 1}/${count}) 正在按方案创作新内容…` })
    if (target === 'novel') {
      const r = await post(`/api/projects/${encodeURIComponent(pid)}/sequel/write-one`, { target: 'novel', hint, book_id: bookId })
      items.push({ ep_num: r.ep_num, target: 'novel', title: r.title, chars: r.chars, content: r.content, novelSynced: true, scriptSynced: false })
      if (onProgress) onProgress({ current: i + 1, total: count, label: `已完成第 ${r.ep_num} 章小说（${r.chars} 字）` })
    } else {
      // script 或 both：先按方案写第 N 集剧本；both 时紧接着把该集剧本 AI 扩写为对应小说章节
      const r = await post(`/api/projects/${encodeURIComponent(pid)}/sequel/write-one`, { target: 'script', hint, book_id: bookId, pure_script: pureScript })
      const item = { ep_num: r.ep_num, script_id: r.script_id, target: target === 'both' ? 'both' : 'script', title: r.title, chars: r.chars, content: r.content, scriptSynced: true, novelSynced: false }
      items.push(item)
      if (onProgress) onProgress({ current: i, total: count, label: `第 ${r.ep_num} 集剧本已成稿（${r.chars} 字），${target === 'both' ? '正在扩写为小说…' : '准备下一集…'}` })
      if (target === 'both' && bookId) {
        try {
          const cr = await post(`/api/novel/books/${encodeURIComponent(bookId)}/link-sync/chapter-from-script`, { ep_num: r.ep_num, overwrite: false })
          item.novelSynced = !!(cr && cr.ok)
          item.novelChars = (cr && cr.chars) || 0
          item.novelVia = (cr && cr.via) || 'ai'
        } catch (e) {
          item.novelSynced = false
          item.novelErr = (e && e.message) || String(e)
        }
      }
      if (onProgress) onProgress({ current: i + 1, total: count, label: `第 ${r.ep_num} 集续写流程完成` })
    }
  }
  const summaryLines = items.map(x => target === 'novel'
    ? `第 ${x.ep_num} 章小说《${x.title}》（${x.chars} 字）`
    : `第 ${x.ep_num} 集剧本《${x.title}》（${x.chars} 字）${x.target === 'both' ? (x.novelSynced ? ` + 同步小说章节（${x.novelChars} 字）` : (x.novelErr ? `（小说同步失败：${x.novelErr}）` : '（未关联小说，仅写剧本）')) : ''}`)
  return { ok: true, target, count, items, message: `续写完成 ${items.length} 轮产出：\n` + summaryLines.join('\n') }
}
