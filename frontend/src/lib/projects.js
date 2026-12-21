/**
 * Saved projects. A project keeps the recipe for a model (plan, detection, corrected walls, finishes and settings),
 * not a 3D file; the app rebuilds the model from it. Who may read or change what is decided in supabase/migrations.
 */
import { supabase } from './supabase'
import { isCadFile } from '@cad/cadApi'
import { exportRecord, hydrate, importRecord } from '../materials/customStore'

export const FORMAT = 1
export const BIN_DAYS = 30
const PATIENCE = 20000      // ms before a silent connection counts as lost

const ok = ({ data, error }) => { if (error) throw error; return data }
const userId = async () => (await supabase.auth.getSession()).data.session?.user.id
const folder = async (id) => `${await userId()}/${id}`
const ending = (name) => (/\.[a-z0-9]+$/i.exec(name || '')?.[0] || '').toLowerCase()

/** JSON with sorted keys: the database returns keys in its own order, so plain JSON cannot tell "unchanged". */
export function stable(v) {
  if (Array.isArray(v)) return `[${v.map((x) => stable(x === undefined ? null : x)).join()}]`
  if (v && typeof v === 'object') return `{${Object.keys(v).filter((k) => v[k] !== undefined).sort().map((k) => JSON.stringify(k) + ':' + stable(v[k])).join()}}`
  return JSON.stringify(v)
}

export async function listProjects() {
  const since = new Date(Date.now() - BIN_DAYS * 864e5).toISOString()
  const rows = ok(await supabase.from('projects')
    .select('id,name,plan_name,thumbnail_path,created_at,deleted_at,freed_at,updated_at,stats:detection->stats,versions(id,updated_at)')
    .or(`deleted_at.is.null,deleted_at.gt.${since}`).order('updated_at', { ascending: false }))
  return Promise.all(rows.map(async (p) => ({
    ...p,
    edited: [p.updated_at, ...p.versions.map((v) => v.updated_at)].sort().at(-1),
    cover: p.thumbnail_path && !p.deleted_at
      ? (await supabase.storage.from('thumbnails').createSignedUrl(p.thumbnail_path, 3600)).data?.signedUrl : null,
  })))
}

/** The places this person has: { limit, used, mistakes_left }. A project keeps its place, also after it is deleted (see migration 0002). */
export const myPlaces = async () => ok(await supabase.rpc('my_places'))

export async function openProject(id) {
  const p = ok(await supabase.from('projects').select('id,name,plan_name,plan_path,background_path,detection,undo_at:previous->>at,versions(*)').eq('id', id).is('deleted_at', null).single())
  const version = p.versions.sort((a, b) => (a.created_at < b.created_at ? -1 : 1))[0]
  if (!version) throw new Error('This project has no saved design.')
  if (version.recipe_format > FORMAT) throw new Error('This project was saved by a newer version of DreamSpace. Refresh the page and try again.')
  const cad = isCadFile({ name: p.plan_name })
  const shown = cad ? p.background_path ?? `${await folder(id)}/background.png` : p.plan_path
  const [image] = await Promise.all([
    supabase.storage.from('plans').download(shown).then(ok),
    bringTextures(version.recipe.textures),
  ])
  return { id, name: p.name, planName: p.plan_name, planPath: p.plan_path, canUndo: !!p.undo_at, cad, detection: p.detection, imageUrl: URL.createObjectURL(image), version }
}

/** Plan files are added once and never overwritten; "already there" means an earlier try got through. */
async function addPlanFile(path, file) {
  const { error } = await supabase.storage.from('plans').upload(path, file)
  if (error && !/exist|duplicate/i.test(`${error.message} ${error.error ?? ''}`)) throw error
  return path
}

/** Keeps the plan and makes the project with its first design. Safe to repeat with the same `id` if a reply is lost. */
export async function createProject({ id, file, detection, background, recipe }) {
  const places = await myPlaces()
  if (places.used >= places.limit && !ok(await supabase.from('projects').select('id').eq('id', id)).length) throw new Error('project_limit_reached')
  const dir = await folder(id), name = file.name.replace(/\.[^.]+$/, '').trim().slice(0, 120) || 'My home'
  const plan = await addPlanFile(`${dir}/plan${ending(file.name)}`, file), picture = background ? await addPlanFile(`${dir}/background.png`, background) : null
  const version = ok(await supabase.rpc('create_project', {
    p_id: id, p_name: name, p_plan_name: file.name, p_plan_path: plan, p_background_path: picture, p_detection: detection, p_recipe: recipe, p_format: FORMAT,
  }))
  return { id, name, version }
}

/** The plan file itself, to read it again. */
export async function planFile({ planPath, planName }) {
  return new File([ok(await supabase.storage.from('plans').download(planPath))], planName)
}

/** Saves a new reading of the same plan. The database refuses any other plan. */
export async function redetect({ id, version, detection, background, recipe }) {
  const picture = background ? await addPlanFile(`${await folder(id)}/background-${Date.now()}.png`, background) : null
  return ok(await supabase.rpc('redetect', { p_project: id, p_version: version.id, p_seen: version.updated_at, p_detection: detection, p_background_path: picture, p_recipe: recipe }))
}
export const undoRedetect = async (id) => ok(await supabase.rpc('undo_redetect', { p_project: id }))

/** The design without the texture details that are added while saving, as comparable text. */
export const designText = ({ textures, ...design }) => stable(design)

/**
 * Saves the design unless someone saved a newer one since `seen`. Returns the new time, or null when it was overtaken.
 * `tried` holds the texts of our own recent attempts: a save can arrive although its reply was lost, and that is not someone else.
 */
export async function saveVersion(id, recipe, seen, tried) {
  const textures = await keepTextures(recipe.scene?.surfaces), text = designText(recipe)
  const full = { ...recipe, ...(textures.length ? { textures } : {}) }
  for (let round = 0; round < 2; round++) {
    const rows = ok(await supabase.from('versions').update({ recipe: full, recipe_format: FORMAT })
      .eq('id', id).eq('updated_at', seen).select('updated_at').abortSignal(AbortSignal.timeout(PATIENCE)))
    if (rows[0]) return rows[0].updated_at
    const [now] = ok(await supabase.from('versions').select('recipe,updated_at').eq('id', id).abortSignal(AbortSignal.timeout(PATIENCE)))
    const theirs = now && designText(now.recipe)
    if (theirs === text) return now.updated_at
    if (!tried.has(theirs)) return null
    seen = now.updated_at                                                     // our own earlier attempt: save on top of it
  }
  return null
}

export async function saveThumbnail(id, blob) {
  const path = `${await folder(id)}/cover.webp`
  ok(await supabase.storage.from('thumbnails').upload(path, blob, { upsert: true, contentType: 'image/webp' }))
  ok(await supabase.from('projects').update({ thumbnail_path: path }).eq('id', id))
}

export const renameProject = async (id, name) => ok(await supabase.from('projects').update({ name: name.trim().slice(0, 120) }).eq('id', id))
export const binProject = async (id) => ok(await supabase.from('projects').update({ deleted_at: new Date().toISOString() }).eq('id', id))
export const restoreProject = async (id) => ok(await supabase.from('projects').update({ deleted_at: null }).eq('id', id))

// ── the designer's own textures live in this browser; a project takes copies of the ones it uses ──
const kept = new Set()
const texturePath = async (id) => `${await userId()}/${id.replace(/^custom:/, '')}`
function usedTextures(surfaces = {}) {
  const ids = new Set()
  for (const s of Object.values(surfaces)) for (const x of [s, s?.front, s?.back]) if (x?.materialId?.startsWith('custom:')) ids.add(x.materialId)
  return [...ids]
}
async function keepTextures(surfaces) {
  const out = []
  for (const id of usedTextures(surfaces)) {
    const r = exportRecord(id)
    if (!r) continue
    if (!kept.has(id)) { ok(await supabase.storage.from('textures').upload(await texturePath(id), r.blob, { upsert: true, contentType: r.mime })); kept.add(id) }
    out.push({ id, name: r.name, type: r.type, mime: r.mime, scale: r.scale, rotation: r.rotation, createdAt: r.createdAt })
  }
  return out
}
async function bringTextures(list = []) {
  await hydrate()
  await Promise.all(list.filter((t) => !exportRecord(t.id)).map(async (t) => {
    const { data } = await supabase.storage.from('textures').download(await texturePath(t.id))
    if (data) await importRecord({ ...t, blob: data })
  }))
}
