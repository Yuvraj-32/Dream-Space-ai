import { useEffect, useRef, useState } from 'react'
import { supabase } from '../lib/supabase'

/** Who is logged in, and the way out. Shows nothing when the app runs without accounts. */
export default function AccountMenu({ onProjects, label }) {
  const [user, setUser] = useState(null), [open, setOpen] = useState(false), box = useRef(null)
  useEffect(() => { supabase?.auth.getSession().then(({ data }) => setUser(data.session?.user ?? null)) }, [])
  useEffect(() => {
    if (!open) return
    const close = (e) => { if (e.key === 'Escape' || (e.type === 'pointerdown' && !box.current?.contains(e.target))) setOpen(false) }
    addEventListener('pointerdown', close); addEventListener('keydown', close)
    return () => { removeEventListener('pointerdown', close); removeEventListener('keydown', close) }
  }, [open])
  if (!user) return null
  const name = user.user_metadata?.name || user.user_metadata?.full_name || ''
  return (
    <div className="account" ref={box}>
      <button className="account-button" aria-label="Your account" aria-expanded={open} onClick={() => setOpen(!open)}>
        {(name || user.email || '?')[0].toUpperCase()}
      </button>
      {open && (
        <div className="account-menu">
          {name && <b>{name}</b>}
          <span>{user.email}</span>
          {onProjects && <button onClick={() => { setOpen(false); onProjects() }}>{label}</button>}
          {/* 'local': logs out this browser only, not the person's other devices */}
          <button onClick={() => supabase.auth.signOut({ scope: 'local' })}>Log out</button>
        </div>
      )}
    </div>
  )
}
