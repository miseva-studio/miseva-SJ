function authHeaders(extra) {
  const h = { ...(extra || {}) }
  try {
    const t = localStorage.getItem('miseva_auth_token')
    if (t) h['Authorization'] = 'Bearer ' + t
  } catch (e) {}
  return h
}

function notifyAuthRequired() {
  try {
    // 仅派发事件，由根部 WebAuthGate 统一弹登录框（不在此处刷新页面，避免 401 循环）
    window.dispatchEvent(new CustomEvent('miseva-auth-required'))
  } catch (e) {}
}

export async function req(url, opts = {}) {
  const headers = authHeaders({ 'Content-Type': 'application/json', ...(opts.headers || {}) })
  // 同源 Cookie 会话（strict 模式网页登录后由后端种 HttpOnly Cookie）：原生图片/视频/SSE 与普通请求自动携带
  const r = await fetch(url, { credentials: 'same-origin', ...opts, headers })
  if (!r.ok) {
    let msg = r.statusText
    try { const j = await r.json(); msg = j.detail || JSON.stringify(j) } catch (e) {}
    if (r.status === 401 && !url.startsWith('/api/auth/')) notifyAuthRequired()
    const err = new Error(msg)
    err.status = r.status
    throw err
  }
  return r.json()
}
export const get = (url) => req(url, { cache: 'no-store' })
export const post = (url, body) => req(url, { method: 'POST', body: JSON.stringify(body || {}) })
export const patch = (url, body) => req(url, { method: 'PATCH', body: JSON.stringify(body || {}) })
export const del = (url) => req(url, { method: 'DELETE' })

export async function streamChat(body, onEvent) {
  const r = await fetch('/api/chat', { method: 'POST', credentials: 'same-origin', headers: authHeaders({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) })
  if (!r.ok) {
    if (r.status === 401) notifyAuthRequired()
    throw new Error('请求失败: ' + r.status)
  }
  const reader = r.body.getReader()
  const dec = new TextDecoder()
  let buf = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buf += dec.decode(value, { stream: true })
    let idx
    while ((idx = buf.indexOf('\n\n')) >= 0) {
      const chunk = buf.slice(0, idx); buf = buf.slice(idx + 2)
      let ev = 'message', data = ''
      for (const line of chunk.split('\n')) {
        if (line.startsWith('event:')) ev = line.slice(6).trim()
        else if (line.startsWith('data:')) data += line.slice(5).trim()
      }
      try { onEvent(ev, data ? JSON.parse(data) : {}) } catch (e) {}
    }
  }
}
