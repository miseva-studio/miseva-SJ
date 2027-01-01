import { useEffect, useState } from 'react'
import { get, post } from '../api.js'

/* 可单独开关的工作室菜单清单：以后需要新增独立开关菜单时，在此数组加一项并在后端 MENU_TOGGLE_DEFAULTS 加默认 key */
export const MENU_TOGGLE_DEFS = [
  { key: 'team', title: '项目分工', desc: '开启后显示在短剧工作室顶部菜单末尾（第 10 位，协作派单工具，不卡主流程）；关闭则隐藏菜单入口，已创建的派单数据保留。' },
]

const DEFAULTS = { team: false }
let curToggles = { ...DEFAULTS }
let loadedOnce = false
let inflight = null
const pendingKeys = new Set()
const listeners = new Set()

function notify() {
  listeners.forEach(fn => { try { fn({ ...curToggles }) } catch (e) {} })
}

export function loadMenuToggles(force = false) {
  if (inflight && !force) return inflight
  inflight = get('/api/ui-menu-toggles').then(r => {
    const t = { ...((r && r.toggles) || {}) }
    pendingKeys.forEach(k => { delete t[k] })
    curToggles = { ...curToggles, ...DEFAULTS, ...t }
    loadedOnce = true
    notify()
    inflight = null
    return curToggles
  }).catch(() => {
    inflight = null
    return curToggles
  })
  return inflight
}

export async function updateMenuToggle(key, val) {
  const prev = { ...curToggles }
  pendingKeys.add(key)
  curToggles = { ...curToggles, [key]: !!val }
  notify()
  try {
    const r = await post('/api/ui-menu-toggles', { [key]: !!val })
    pendingKeys.delete(key)
    if (r && r.toggles) curToggles = { ...DEFAULTS, ...r.toggles }
    notify()
    return curToggles
  } catch (e) {
    pendingKeys.delete(key)
    curToggles = prev
    notify()
    throw e
  }
}

export function useMenuToggles() {
  const [toggles, setToggles] = useState(curToggles)
  const [ready, setReady] = useState(loadedOnce)
  useEffect(() => {
    const fn = (t) => { setToggles(t); setReady(true) }
    listeners.add(fn)
    loadMenuToggles(true)
    return () => { listeners.delete(fn) }
  }, [])
  return { toggles, ready, setToggle: updateMenuToggle, reload: () => loadMenuToggles(true) }
}
