// Le réalisateur : transforme les données de Riot en scène (trajets, coups, effets, caméra).
//
// Vrai : le moment et la position de chaque mort, la position du joueur à chaque kill du multi-kill,
// les sorts utilisés et leurs dégâts. Reconstitué : les trajets entre ces points et l'heure exacte des coups.
// Aucun accès réseau ni 3D ici : tout est testé avec `node --test`.

export const lerp = (a, b, k) => a + (b - a) * k
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1])

const LEAD = 2.6 // secondes montrées avant le premier kill
const TAIL = 2.4 // et après le dernier
const BEFORE = 2.0 // autour des autres kills : le reste est coupé
const AFTER = 0.9
const FIGHT = 2.2 // les dégâts reçus par une victime sont répartis sur ses dernières secondes
const NEARBY = 2600 // au-delà, un kill au même moment n'est pas dans le champ
const SPEED = 400 // vitesse de déplacement habituelle
export const PIT = [9866, 4414]

/** Moments montrés : autour de chaque kill, sans les temps morts. */
export function segments(times) {
  const out = []
  times.forEach((t, i) => {
    const a = t - (i === 0 ? LEAD : BEFORE)
    const b = t + (i === times.length - 1 ? TAIL : AFTER)
    const last = out[out.length - 1]
    if (last && a <= last[1] + 0.6) last[1] = Math.max(last[1], b)
    else out.push([a, b])
  })
  return out
}

export function positionAt(path, t) {
  if (t <= path[0][0]) return [path[0][1], path[0][2]]
  for (let i = 1; i < path.length; i++) {
    if (t <= path[i][0]) {
      const k = (t - path[i - 1][0]) / (path[i][0] - path[i - 1][0] || 1)
      return [lerp(path[i - 1][1], path[i][1], k), lerp(path[i - 1][2], path[i][2], k)]
    }
  }
  const e = path[path.length - 1]
  return [e[1], e[2]]
}

const toward = (from, to, d) => {
  const l = dist(from, to) || 1
  return [from[0] + ((to[0] - from[0]) / l) * d, from[1] + ((to[1] - from[1]) / l) * d]
}
const rotate = (c, p, a) => {
  const x = p[0] - c[0], z = p[1] - c[1]
  return [c[0] + x * Math.cos(a) - z * Math.sin(a), c[1] + x * Math.sin(a) + z * Math.cos(a)]
}
const TURNS = [0, 0.5, -0.5, 1, -1, 1.6, -1.6, 2.3, -2.3, 3.1]
const SPACE = 135 // écart minimal entre deux champions debout
/** Place à la distance `d` de `c`, du côté de `side`, sans mur entre les deux et si possible à l'écart de `others`. */
function place(c, side, d, blocked, turn = 0, others = []) {
  let fallback = null
  for (const k of [1, 1.35, 0.7, 0.4]) {
    for (const a of TURNS) {
      const p = rotate(c, toward(c, side, d * k), a + turn)
      if (blocked(c, p)) continue
      if (others.every((o) => dist(o, p) >= SPACE)) return p
      fallback ??= p
    }
  }
  if (fallback) return fallback
  return toward(c, side, Math.min(d, 90))
}
/** Trajet de a à b ; contourne un mur par un point de passage quand c'est possible. */
function route(a, b, blocked) {
  if (!blocked(a, b)) return []
  const mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], l = dist(a, b) || 1
  const n = [-(b[1] - a[1]) / l, (b[0] - a[0]) / l]
  for (const o of [150, -150, 300, -300, 500, -500, 750, -750]) {
    const p = [mid[0] + n[0] * o, mid[1] + n[1] * o]
    if (!blocked(a, p) && !blocked(p, b)) return [p]
  }
  return []
}

/** Dégâts reçus, un par sort ou attaque ; les effets sans nom (objets, passifs) rejoignent le coup précédent. */
export function groupHits(received) {
  const bySource = new Map()
  for (const h of received) {
    const monster = !h.p
    const id = monster ? 'monster' : h.p
    if (!bySource.has(id)) bySource.set(id, [])
    const list = bySource.get(id)
    const kind = h.basic ? 'attack' : h.name && h.slot >= 0 && h.slot <= 3 ? 'spell' : null
    const total = [h.ph, h.ma, h.tr]
    if (kind || !list.length) list.push({ source: id, monster: monster ? h.name : null, kind: kind ?? 'attack', slot: kind === 'spell' ? h.slot : -1, name: h.name, dmg: total })
    else list[list.length - 1].dmg = list[list.length - 1].dmg.map((x, i) => x + total[i])
  }
  return bySource
}

export function direct(job, { ranges = {}, blocked = () => false } = {}) {
  const hero = job.hero
  const P = job.players
  const seq = job.sequence.map((i) => job.kills[i])
  const segs = segments(seq.map((k) => k.t))
  const t0 = segs[0][0], t1 = segs[segs.length - 1][1]
  const shown = (t) => segs.some(([a, b]) => t >= a - 0.2 && t <= b)
  const center = [seq.reduce((s, k) => s + k.x, 0) / seq.length, seq.reduce((s, k) => s + k.z, 0) / seq.length]
  const kills = job.kills.filter((k) => shown(k.t) && seq.some((s) => dist([s.x, s.z], [k.x, k.z]) < NEARBY))
  const reach = (id) => ranges[P[id].champ] ?? 175
  const melee = (id) => reach(id) < 300
  const standoff = (id) => (melee(id) ? 125 : Math.min(reach(id), 550) * 0.85)
  const lastSeen = (id, t) => {
    const f = P[id].frames
    return f.filter((x) => x[0] <= t).pop()?.slice(1) ?? f[0]?.slice(1) ?? center
  }

  const deaths = {}
  for (const k of kills) deaths[k.v] ??= k
  const cast = new Set([hero])
  for (const k of kills) {
    cast.add(k.v)
    if (k.k) cast.add(k.k)
    if (k.k === hero || k.v === hero) for (const a of [...k.a, ...k.received.map((h) => h.p)]) if (a) cast.add(a)
  }

  // ── Trajets ──
  const paths = {}
  const anchors = {}
  const heroAt = (k, i) => {
    const v = [k.x, k.z]
    if (k.hx !== undefined) {
      const h = [k.hx, k.hz]
      return dist(h, v) < 85 ? place(v, dist(h, v) < 1 ? [v[0], v[1] - 1] : h, 95, blocked) : h
    }
    const side = seq[i + 1] ? [seq[i + 1].hx ?? seq[i + 1].x, seq[i + 1].hz ?? seq[i + 1].z] : lastSeen(hero, k.t)
    return place(v, dist(side, v) < 1 ? center : side, standoff(hero), blocked)
  }
  const heroStops = seq.map((k, i) => [k.t, ...heroAt(k, i)])
  if (deaths[hero]) heroStops.push([deaths[hero].t, deaths[hero].x, deaths[hero].z])
  const start = place(heroStops[0].slice(1), lastSeen(hero, t0), Math.min(620, SPEED * 1.5), blocked)
  anchors[hero] = [[t0, ...start]]
  heroStops.forEach((s, i) => {
    const prev = anchors[hero][anchors[hero].length - 1]
    const from = prev.slice(1), to = s.slice(1)
    const left = i ? prev[0] + 0.12 : t0
    const need = dist(from, to) / (SPEED * 1.15)
    const settle = Math.min(1.3, (s[0] - left) * 0.55)
    const arrive = Math.max(left + 0.08, Math.min(s[0] - settle, left + need))
    if (i) anchors[hero].push([left, ...from])
    const via = route(from, to, blocked)
    via.forEach((p, j) => anchors[hero].push([lerp(left, arrive, (j + 1) / (via.length + 1)), ...p]))
    anchors[hero].push([arrive, ...to], [s[0], ...to])
  })
  paths[hero] = anchors[hero]

  // Où sont les autres au même moment : pour ne pas se superposer.
  const around = (t) => Object.values(paths).map((p) => positionAt(p, t))
  // Les victimes d'abord : leur position est connue, les autres se placent autour.
  for (const id of [...cast].sort((a, b) => (b in deaths) - (a in deaths))) {
    if (id === hero) continue
    const d = deaths[id]
    if (d) {
      const end = [d.x, d.z]
      const from = place(end, lastSeen(id, t0), Math.min(420, SPEED * 0.45 * (d.t - t0), dist(end, lastSeen(id, t0)) + 60), blocked, ((id * 7) % 5) * 0.12 - 0.24)
      const settle = Math.min(1.1, (d.t - t0) * 0.45)
      paths[id] = [[t0, ...from], [d.t - settle, ...toward(end, from, 35)], [d.t, ...end]]
      continue
    }
    // Vivant : à sa portée des victimes qu'il a touchées, du côté d'où il vient.
    const stops = []
    for (const k of kills) {
      const target = k.received.some((h) => h.p === id) || k.k === id ? [k.x, k.z] : null
      if (!target) continue
      const at = stops.length ? stops[stops.length - 1].slice(1) : null
      if (at && dist(at, target) <= reach(id) + 160 && around(k.t).every((o) => dist(o, at) >= SPACE * 0.8)) stops.push([k.t, ...at])
      else stops.push([k.t, ...place(target, at ?? lastSeen(id, t0), standoff(id), blocked, ((id * 13) % 7) * 0.17 - 0.5, around(k.t))])
    }
    if (!stops.length) {
      const k = kills.find((x) => x.a.includes(id)) ?? seq[0]
      stops.push([k.t, ...place([k.x, k.z], lastSeen(id, t0), standoff(id) + 160, blocked, ((id * 13) % 7) * 0.17 - 0.5, around(k.t))])
    }
    const path = [[t0, ...place(stops[0].slice(1), lastSeen(id, t0), 330, blocked)]]
    for (const s of stops) {
      const prev = path[path.length - 1]
      const arrive = Math.max(prev[0] + 0.1, s[0] - FIGHT * 0.75)
      const go = Math.max(prev[0] + 0.02, arrive - dist(prev.slice(1), s.slice(1)) / SPEED)
      if (go < arrive) path.push([go, ...prev.slice(1)])
      path.push([arrive, ...s.slice(1)])
      if (s[0] > arrive) path.push([s[0], ...s.slice(1)])
    }
    paths[id] = path
  }

  // ── Coups ── {t, source, target, kind, slot, dmg: [physique, magique, brut]}
  const hits = []
  let previous = t0
  for (const k of kills) {
    for (const [source, list] of groupHits(k.received)) {
      if (source !== 'monster' && !cast.has(source)) continue
      const kept = list.filter((h) => h.dmg[0] + h.dmg[1] + h.dmg[2] >= 20).slice(-6)
      if (!kept.length) continue
      const killer = source === k.k
      const from = Math.max(k.t - FIGHT, t0 + 0.4, source === hero ? previous + 0.3 : t0)
      const end = killer ? k.t : k.t - 0.18 - (Number(source) || 11) * 0.035
      const step = Math.min(0.6, Math.max(end - from, 0) / Math.max(kept.length - (killer ? 1 : 0), 1))
      kept.forEach((h, i) => hits.push({ ...h, target: k.v, t: end - (kept.length - 1 - i) * step }))
    }
    if (k.k === hero) previous = k.t
  }
  // Dégâts que les victimes ont faits au joueur avant de mourir (vrais aussi).
  for (const k of kills) {
    if (k.v === hero || deaths[hero]) continue
    const list = [...groupHits(k.dealt.filter((h) => h.target === hero).map((h) => ({ ...h, p: k.v }))).values()].flat().filter((h) => h.dmg[0] + h.dmg[1] + h.dmg[2] >= 20).slice(0, 3)
    list.forEach((h, i) => hits.push({ ...h, target: hero, t: Math.max(t0 + 0.5, k.t - 1.7) + i * 0.55 }))
  }

  // Alpha Strike : Yi disparaît et frappe ses cibles une à une ; celle qui en meurt est la dernière.
  const vanish = []
  if (P[hero].champ.toLowerCase() === 'masteryi') {
    const q = hits.filter((h) => h.source === hero && h.slot === 0 && h.kind === 'spell')
    if (q.length) {
      const firstDead = seq[0].v
      q.sort((a, b) => (a.target === firstDead) - (b.target === firstDead) || a.t - b.t)
      const end = seq[0].t
      q.forEach((h, i) => { h.t = end - (q.length - 1 - i) * 0.25; h.signature = 'alpha' })
      vanish.push([q[0].t - 0.24, end + 0.04])
    }
  }
  const alive = (id, t) => !deaths[id] || t <= deaths[id].t + 0.01
  const fight = hits.filter((h) => alive(h.target, h.t) && (h.source === 'monster' || alive(h.source, h.t))).sort((a, b) => a.t - b.t)

  // ── Animations ── une à la fois par joueur
  const acts = {}
  const count = {}
  for (const h of fight) {
    if (h.source === 'monster' || h.signature) continue
    const far = !melee(h.source) || (h.kind === 'spell' && dist(positionAt(paths[h.source], h.t), positionAt(paths[h.target], h.t)) > 260)
    h.travel = far ? clamp(dist(positionAt(paths[h.source], h.t), positionAt(paths[h.target], h.t)) / 2200, 0.1, 0.32) : 0
    const list = (acts[h.source] ??= [])
    const n = (count[h.source] = (count[h.source] ?? 0) + 1)
    const big = h.dmg[0] + h.dmg[1] + h.dmg[2] > 450
    const at = h.t - h.travel - 0.16
    const last = list[list.length - 1]
    if (last && at - last.t < 0.14) continue
    if (last) last.d = Math.min(last.d, at - last.t)
    list.push({ t: at, d: h.kind === 'spell' ? 0.7 : 0.6, clip: h.kind === 'spell' ? ['spell', h.slot] : big ? ['crit', 0] : ['attack', n], target: h.target })
  }

  // ── Points de vie ── (les dégâts connus ne disent pas les soins : on les ramène à la vie du champion)
  const hp = {}
  for (const id of cast) {
    const max = P[id].hp || 2000
    const taken = fight.filter((h) => h.target === id).reduce((s, h) => s + h.dmg[0] + h.dmg[1] + h.dmg[2], 0)
    if (deaths[id]) {
      const from = clamp(taken, max * 0.35, max)
      hp[id] = { max, from, scale: taken ? from / taken : 0, dead: deaths[id].t }
    } else {
      const from = Math.min(max, Math.max(max * (0.6 + ((id * 17) % 30) / 100), Math.min(taken + max * 0.18, max)))
      hp[id] = { max, from, scale: taken > from * 0.85 ? (from * 0.85) / taken : 1, dead: null }
    }
  }

  // ── Dragon ── quand il a participé au combat
  const beast = fight.find((h) => h.monster?.startsWith('sru_dragon'))
  const dragon = beast && dist(center, PIT) < 1700 ? { type: beast.monster.match(/^sru_dragon(_[a-z]+)?/)[0], pos: toward(center, PIT, Math.min(430, dist(center, PIT))) } : null

  // ── Caméra ── entre le joueur et sa prochaine cible, sans à-coups
  const camera = []
  for (const [a, b] of segs) {
    let c = null
    for (let t = a; t <= b + 0.001; t += 0.1) {
      const next = seq.find((k) => k.t >= t - 0.25) ?? seq[seq.length - 1]
      const h = positionAt(paths[hero], t), v = [next.x, next.z]
      const gap = Math.min(dist(h, v), 1100)
      const g = [lerp(h[0], v[0], 0.45), lerp(h[1], v[1], 0.45), clamp(960 + gap * 0.75, 980, 1650) - (t > seq[seq.length - 1].t - 0.5 ? 60 : 0)]
      c = c ? c.map((x, i) => lerp(x, g[i], i === 2 ? 0.07 : 0.13)) : g
      camera.push([t, ...c])
    }
  }
  return { hero, segs, t0, t1, center, cast: [...cast], paths, deaths: Object.fromEntries(Object.entries(deaths).map(([id, k]) => [id, k.t])), hits: fight, acts, hp, camera, vanish, dragon, sequence: seq.map((k) => k.t) }
}

export function healthAt(scene, id, t) {
  const h = scene.hp[id]
  if (h.dead !== null && t >= h.dead) return 0
  let left = h.from
  for (const x of scene.hits) if (x.target === id && x.t <= t) left -= (x.dmg[0] + x.dmg[1] + x.dmg[2]) * h.scale
  return Math.max(left, 1)
}

/** Instants des images : les moments montrés, bout à bout. */
export function frameTimes(segs, fps) {
  const out = []
  for (const [a, b] of segs) for (let i = 0; i < Math.round((b - a) * fps); i++) out.push(a + i / fps)
  return out
}
