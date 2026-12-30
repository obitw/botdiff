// Choix des vrais effets du jeu : pour chaque geste et chaque coup d'un champion, quel système de particules jouer.
import { resolveAnimations } from './web/champion.mjs'

const SLOTS = ['Q', 'W', 'E', 'R']
const NOISE = /warning|indicator|avatar|self|screen|emote|recall|sound|sfx|idle|cooldown|timer|shield|passive_ready|_buf|child|_red$|ally|homeguard|joke|taunt|dance|laugh/i
const list = (o) => Object.values(o).filter((v) => v && typeof v === 'object' && !Array.isArray(v))

export function hash(text) {
  let h = 0x811c9dc5
  for (const c of text.toLowerCase()) h = Math.imul(h ^ c.charCodeAt(0), 0x01000193) >>> 0
  return `{${h.toString(16).padStart(8, '0')}}`
}

/** Effets d'un champion : `skin` son apparence, `record` ses sorts, `motions` ses animations (fichiers du jeu). */
export class Spellbook {
  constructor(skin, record = {}, motions = {}) {
    const all = [...Object.entries(skin)].filter(([, v]) => v?.__type === 'VfxSystemDefinitionData')
    this.systems = new Map()
    this.paths = new Map()
    for (const [key, v] of all) {
      const id = v.particleName ?? key
      this.systems.set(id, v)
      for (const p of [key, v.particlePath, v.objectPath]) if (p) this.paths.set(p.toLowerCase(), id).set(hash(p), id)
    }
    this.keys = new Map()
    for (const r of list(skin)) if (r.__type === 'ResourceResolver') for (const [k, p] of Object.entries(r.resourceMap ?? {})) {
      const id = this.paths.get(String(p).toLowerCase())
      if (id) this.keys.set(k.toLowerCase(), id).set(hash(k), id)
    }
    this.spells = new Map(list(record).filter((v) => v.__type === 'SpellObject' && v.mScriptName).map((v) => [v.mScriptName.toLowerCase(), v.mSpell ?? {}]))
    this.motions = list(motions).flatMap((g) => Object.entries(g.mClipDataMap ?? {}))
  }

  effect(key) { return key ? this.keys.get(key.toLowerCase()) ?? this.keys.get(hash(key)) ?? null : null }

  /** Effets accrochés à une animation : à quelle image ils partent et sur quel os. */
  events(clip) {
    const name = clip.toLowerCase(), base = name.replace(/\.anm$/, '')
    const file = (c) => (c.mAnimationResourceData?.mAnimationFilePath ?? '').toLowerCase().split('/').pop().replace(/\.anm$/, '')
    const of = (c) => Object.values(c.mEventDataMap ?? {}).filter((e) => e.__type === 'ParticleEventData' && !NOISE.test(e.mEffectKey ?? '')).map((e) => ({ e, id: this.effect(e.mEffectKey) })).filter((x) => x.id && !NOISE.test(x.id))
    const exact = this.motions.filter(([k]) => k.toLowerCase() === base).map(([, c]) => of(c)).filter((l) => l.length)
    const same = this.motions.filter(([, c]) => file(c) === base).map(([, c]) => of(c)).filter((l) => l.length)
    // Une même animation a parfois des variantes (sort actif, amélioré) : la plus simple a le nom le plus court.
    const best = (exact.length ? exact : same).sort((a, b) => a[0].id.length - b[0].id.length)[0] ?? []
    return best.slice(0, 5).map(({ e, id }) => ({
      fx: id, at: (e.mStartFrame ?? 0) / 30, end: e.mEndFrame ? e.mEndFrame / 30 : null,
      bones: (e.mParticleEventDataPairList ?? []).map((p) => p.mBoneName ?? null).slice(0, 5),
    }))
  }

  byName(slot, pattern, count = 1) {
    const tag = new RegExp(`(^|_)${slot}\\d?(_|$)`, 'i')
    return [...this.systems.keys()].filter((n) => tag.test(n) && pattern.test(n) && !NOISE.test(n)).sort((a, b) => a.length - b.length).slice(0, count)
  }

  /** Projectile, impact et zone d'un coup. */
  hit(h) {
    const s = this.spells.get((h.name ?? '').toLowerCase()) ?? (h.basic ? list(Object.fromEntries(this.spells)).find((x) => x.mHitEffectKey) : null)
    let missile = this.effect(s?.mMissileEffectKey), impact = this.effect(s?.mHitEffectKey), area = null
    const slot = h.kind === 'spell' ? SLOTS[h.slot] : null
    if (slot) {
      missile ??= this.byName(slot, /_mis(sile)?(_?0?1)?$/i)[0] ?? null
      impact ??= this.byName(slot, /(_|^)(tar|hit)(_?0?1)?$/i)[0] ?? this.byName(slot, /_(tar|hit)/i)[0] ?? null
      area = this.byName(slot, /(aoe|nova|explo|impact|land|ground|crater|field)/i)[0] ?? null
    } else if (h.kind === 'attack') {
      const ba = (re) => [...this.systems.keys()].filter((n) => re.test(n) && !NOISE.test(n)).sort((a, b) => a.length - b.length)[0] ?? null
      impact ??= ba(/_ba_?(tar|hit)/i)
      missile ??= ba(/_ba_?mis/i)
    }
    return { missile, impact, area: area === impact ? null : area }
  }
}

const files = (system) => {
  const out = { textures: new Set(), meshes: new Set() }
  const visit = (o) => {
    if (!o || typeof o !== 'object') return
    for (const [k, v] of Object.entries(o)) {
      if (typeof v !== 'string') visit(v)
      else if (/\.(tex|dds)$/i.test(v)) out.textures.add(v)
      else if (/^mSimpleMeshName$/.test(k) && /\.scb$/i.test(v)) out.meshes.add(v)
    }
  }
  visit(system)
  return out
}

const emitters = (s) => [...(s.complexEmitterDefinitionData ?? []), ...(s.simpleEmitterDefinitionData ?? [])]
/** Ne garde que ce que le rendu sait jouer. */
export function trim(system) {
  const known = /Mesh$|ArbitraryQuad|Ray|Trail|Beam|PlanarProjection/
  return emitters(system).filter((e) => {
    const p = e.primitive?.__type ?? ''
    if (e.disabled || !e.texture || e.distortionDefinition || p === 'VfxPrimitiveAttachedMesh') return false
    if (p && !known.test(p)) return false
    return p !== 'VfxPrimitiveMesh' || /\.scb$/i.test(e.primitive.mMesh?.mSimpleMeshName ?? '')
  })
}

/** Tout ce qu'il faut jouer dans un clip : `scene` vient du réalisateur, `books` et `clips` (noms d'animations) sont par champion. */
export function plan(scene, players, books, clips) {
  const systems = {}, textures = new Set(), meshes = new Set(), casts = {}, hits = []
  const need = (champ, id) => {
    if (!id) return null
    const key = `${champ}/${id}`
    if (!systems[key]) {
      const e = trim(books[champ].systems.get(id))
      if (!e.length) return null
      systems[key] = e
      const f = files(e)
      f.textures.forEach((t) => textures.add(t)); f.meshes.forEach((m) => meshes.add(m))
    }
    return key
  }
  for (const id of scene.cast) {
    const champ = players[id].champ, book = books[champ]
    if (!book || !clips[champ]) continue
    const names = resolveAnimations(clips[champ]), used = new Set()
    for (const a of scene.acts[id] ?? []) used.add(a.clip[0] === 'spell' ? names.spells[a.clip[1]] : a.clip[0] === 'crit' ? names.crit : names.attacks[a.clip[1] % names.attacks.length])
    if (scene.deaths[id] !== undefined && names.death) used.add(names.death)
    casts[id] = {}
    for (const n of used) {
      const l = book.events(n).map((e) => ({ ...e, fx: need(champ, e.fx) })).filter((e) => e.fx)
      if (l.length) casts[id][n] = l
    }
  }
  scene.hits.forEach((h, i) => {
    const champ = players[h.source]?.champ, book = champ && books[champ]
    if (!book) return
    const f = book.hit(h)
    hits[i] = { missile: need(champ, f.missile), impact: need(champ, f.impact), area: need(champ, f.area) }
  })
  return { systems, casts, hits: scene.hits.map((_, i) => hits[i] ?? null), textures: [...textures], meshes: [...meshes] }
}
