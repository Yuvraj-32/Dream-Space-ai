import { createClient } from '@supabase/supabase-js'

// The publishable key is meant for browsers; what each person may do is decided by the rules in supabase/migrations.
const url = import.meta.env.VITE_SUPABASE_URL, key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY

/** null when no Supabase project is configured: the app then runs without accounts. */
export const supabase = url && key ? createClient(url, key, { auth: { flowType: 'pkce' } }) : null

/** Which sign-in methods are switched on in the Supabase project. */
export async function signInMethods() {
  try {
    const r = await fetch(`${url}/auth/v1/settings`, { headers: { apikey: key } })
    return (await r.json()).external || {}
  } catch { return {} }
}
