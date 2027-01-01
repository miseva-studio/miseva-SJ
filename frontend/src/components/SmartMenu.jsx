import React, { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

// 通用智能浮动菜单：portal 到 body 防祖先 overflow 裁切，按视口空间自动向下/向上弹出，左右防出界，高度不足自动限高滚动
export default function SmartMenu({ anchor, className = '', onClose, children, style }) {
  const ref = useRef(null)
  const [pos, setPos] = useState({ top: -9999, left: -9999, ready: false })

  useLayoutEffect(() => {
    const el = ref.current
    if (!el || !anchor) return
    const calc = () => {
      const r = anchor
      const vw = window.innerWidth, vh = window.innerHeight
      const w = el.offsetWidth || 150, h = el.offsetHeight || 200
      const spaceBelow = vh - r.bottom - 8
      const spaceAbove = r.top - 8
      let top, maxH = null
      if (h <= spaceBelow) {
        top = r.bottom + 6
      } else if (h <= spaceAbove) {
        top = r.top - h - 6
      } else if (spaceAbove > spaceBelow) {
        maxH = Math.max(110, spaceAbove - 12)
        top = r.top - Math.min(h, maxH) - 6
      } else {
        top = r.bottom + 6
        maxH = Math.max(110, spaceBelow - 12)
      }
      top = Math.max(8, Math.min(top, Math.max(8, vh - 40)))
      let left = r.right - w
      left = Math.max(8, Math.min(left, vw - w - 8))
      setPos({ top, left, maxH, ready: true })
    }
    calc()
  }, [anchor])

  React.useEffect(() => {
    const onResize = () => { if (onClose) onClose() }
    const onScroll = (e) => {
      if (ref.current && e.target && ref.current.contains(e.target)) return
      if (onClose) onClose()
    }
    const onKey = (e) => { if (e.key === 'Escape' && onClose) onClose() }
    window.addEventListener('resize', onResize)
    window.addEventListener('scroll', onScroll, true)
    document.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('resize', onResize)
      window.removeEventListener('scroll', onScroll, true)
      document.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  if (!anchor) return null
  return createPortal(
    <div
      ref={ref}
      className={className}
      onClick={e => {
        e.stopPropagation()
        const btn = e.target && e.target.closest ? e.target.closest('button') : null
        if (btn && !btn.disabled && onClose) onClose()
      }}
      style={{
        position: 'fixed',
        top: pos.top,
        left: pos.left,
        right: 'auto',
        bottom: 'auto',
        zIndex: 10050,
        maxHeight: pos.maxH ? pos.maxH + 'px' : 'calc(100vh - 16px)',
        overflowY: 'auto',
        overflowX: 'hidden',
        visibility: pos.ready ? 'visible' : 'hidden',
        ...(style || {}),
      }}
    >
      {children}
    </div>,
    document.body
  )
}
