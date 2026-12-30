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
const SPEED = 385 // vitesse de déplacement habituelle
const DODGE = 150 // plus grand pas de côté entre deux coups
const BODY = 125 // place que prend un personnage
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

/** Écarte les vivants qui se rentrent dedans, sans à-coup ni toucher aux places données par Riot (`known`). */
export function separate(paths, { segs, deaths = {}, known = {}, blocked = () => false, size = BODY }) {
  const ids = Object.keys(paths), shifts = Object.fromEntries(ids.map((id) => [id, []])), HZ = 30, REACH = 7
  for (const [a, b] of segs) {
    const times = Array.from({ length: Math.ceil((b - a) * HZ) + 1 }, (_, i) => a + i / HZ)
    const base = {}, free = {}, off = {}
    for (const id of ids) {
      base[id] = times.map((t) => positionAt(paths[id], t)); off[id] = times.map(() => [0, 0])
      free[id] = times.map((t) => Math.min(1, ...(known[id] ?? []).map((k) => Math.abs(t - k.t) / 0.35)))
    }
    for (let round = 0; round < 14; round++) {
      times.forEach((t, i) => {
        for (let m = 0; m < ids.length; m++) for (let n = 0; n < m; n++) {
          const [p, q] = [ids[m], ids[n]]
          if (deaths[p] <= t || deaths[q] <= t) continue
          const x = base[p][i][0] + off[p][i][0] - base[q][i][0] - off[q][i][0], z = base[p][i][1] + off[p][i][1] - base[q][i][1] - off[q][i][1], d = Math.hypot(x, z)
          const [wp, wq] = [free[p][i], free[q][i]], sum = wp + wq
          if (d >= size || sum < 0.01) continue
          const turn = m * 2.4 + n, u = d > 1 ? [x / d, z / d] : [Math.cos(turn), Math.sin(turn)], push = ((size - d) / sum) * 0.7
          off[p][i] = [off[p][i][0] + u[0] * push * wp, off[p][i][1] + u[1] * push * wp]
          off[q][i] = [off[q][i][0] - u[0] * push * wq, off[q][i][1] - u[1] * push * wq]
        }
      })
      // La moyenne dans le temps transforme les poussées en pas de côté.
      for (const id of ids) off[id] = off[id].map((_, i) => {
        let x = 0, z = 0, n = 0
        for (let j = Math.max(0, i - REACH); j <= Math.min(times.length - 1, i + REACH); j++) { const k = REACH + 1 - Math.abs(i - j); x += off[id][j][0] * k; z += off[id][j][1] * k; n += k }
        return [(x / n) * free[id][i], (z / n) * free[id][i]]
      })
    }
    for (const id of ids) times.forEach((t, i) => { const p = base[id][i], [x, z] = off[id][i]; shifts[id].push([t, ...(blocked(p, [p[0] + x, p[1] + z]) ? [0, 0] : [x, z])]) })
  }
  return Object.fromEntries(ids.map((id) => [id, paths[id].map(([t, x, z]) => { const o = positionAt(shifts[id], t); return [t, x + o[0], z + o[1]] })]))
}

export function positionAt(path, t) {
  let a = 0, b = path.length - 1
  if (t <= path[0][0]) return [path[0][1], path[0][2]]
  if (t >= path[b][0]) return [path[b][1], path[b][2]]
  while (b - a > 1) { const m = (a + b) >> 1; if (path[m][0] < t) a = m; else b = m }
  const k = (t - path[a][0]) / (path[b][0] - path[a][0] || 1)
  return [lerp(path[a][1], path[b][1], k), lerp(path[a][2], path[b][2], k)]
}

/** Arrondit les virages et adoucit départs et arrêts, sans déplacer les places données par Riot (`fixed`). */
export function smooth(path, fixed, cuts = [], width = 0.09) {
  const out = [], start = path[0][0], end = path[path.length - 1][0]
  const bounds = [start, ...cuts.flat().filter((t) => t > start && t < end), end]
  for (let i = 1; i < bounds.length; i++) {
    const [a, b] = [bounds[i - 1], bounds[i]], pins = fixed.filter((x) => x.t >= a && x.t <= b)
    // Près d'un bord ou d'une place connue, la moyenne se resserre : on n'y dépasse rien.
    const mean = (t) => {
      const w = Math.min(width, t - a, b - t); let x = 0, z = 0, n = 0
      for (let j = -4; j <= 4; j++) { const k = 5 - Math.abs(j), p = positionAt(path, t + (w * j) / 4); x += p[0] * k; z += p[1] * k; n += k }
      return [x / n, z / n]
    }
    const shift = pins.map(({ t, at }) => { const m = mean(t); return [t, at[0] - m[0], at[1] - m[1]] })
    const times = [...new Set([a, ...Array.from({ length: Math.floor((b - a) * 40) }, (_, j) => a + (j + 1) / 40), ...pins.map((x) => x.t), b])].filter((t) => t <= b).sort((x, y) => x - y)
    for (const t of times) {
      const pin = pins.find((x) => x.t === t)
      if (pin) { out.push([t, ...pin.at]); continue }
      const p = mean(t)
      for (const [at, x, z] of shift) { const k = Math.max(0, 1 - Math.abs(t - at) / 0.2); p[0] += x * k; p[1] += z * k }
      out.push([t, ...p])
    }
  }
  return out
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

  // ── Places connues du joueur ── à chaque kill, et à sa mort
  const heroAt = (k, i) => {
    const v = [k.x, k.z]
    if (k.hx !== undefined) {
      const h = [k.hx, k.hz]
      return dist(h, v) < 85 ? place(v, dist(h, v) < 1 ? [v[0], v[1] - 1] : h, 95, blocked) : h
    }
    const side = seq[i + 1] ? [seq[i + 1].hx ?? seq[i + 1].x, seq[i + 1].hz ?? seq[i + 1].z] : lastSeen(hero, k.t)
    return place(v, dist(side, v) < 1 ? center : side, standoff(hero), blocked)
  }
  const known = { [hero]: seq.map((k, i) => ({ t: k.t, at: heroAt(k, i) })) }
  for (const [id, k] of Object.entries(deaths)) (known[id] ??= []).push({ t: k.t, at: [k.x, k.z] })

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
    const from = known[h.source]?.find((x) => x.t === h.t)?.at, to = known[h.target]?.find((x) => x.t === h.t)?.at
    const gap = from && to ? dist(from, to) : standoff(h.source)
    h.travel = !melee(h.source) || (h.kind === 'spell' && gap > 260) ? clamp(gap / 2200, 0.1, 0.32) : 0
    const list = (acts[h.source] ??= [])
    const n = (count[h.source] = (count[h.source] ?? 0) + 1)
    const big = h.dmg[0] + h.dmg[1] + h.dmg[2] > 450
    const at = h.t - h.travel - 0.16
    const last = list[list.length - 1]
    if (last && at - last.t < 0.14) continue
    if (last) last.d = Math.min(last.d, at - last.t)
    list.push({ t: at, d: h.kind === 'spell' ? 0.62 : 0.5, clip: h.kind === 'spell' ? ['spell', h.slot] : big ? ['crit', 0] : ['attack', n], target: h.target })
  }

  // ── Trajets ── on court, on s'arrête pour frapper, on se replace jusqu'au coup suivant
  const paths = {}
  const cuts = segs.slice(1).map((x, i) => [segs[i][1], x[0]])
  const roughly = (id, t) => {
    if (paths[id]) return positionAt(paths[id], t)
    return known[id]?.reduce((a, b) => (Math.abs(b.t - t) < Math.abs(a.t - t) ? b : a)).at ?? lastSeen(id, t)
  }
  const crowd = (id, p, t) => Math.min(...Object.entries(paths).filter(([o]) => +o !== id && !(deaths[o]?.t < t)).map(([, q]) => dist(positionAt(q, t), p)), 1e4)
  const foeOf = (id) => (P[id].team !== P[hero].team ? hero : null)
  const nextSeen = (id, t) => P[id].frames.find((x) => x[0] > t)?.slice(1)

  /** Arrêts d'un champion : ses coups, et les places que Riot donne. */
  const stancesOf = (id) => {
    const end = deaths[id]?.t ?? t1
    const list = (acts[id] ?? []).filter((x) => x.t < end).map((x) => ({ a: x.t, b: Math.min(x.t + x.d, end), target: x.target }))
    for (const { t, at } of known[id] ?? []) {
      const hold = list.findLast((x) => x.a <= t && t <= x.b && !x.at)
      if (hold) Object.assign(hold, { at, t })
      else list.push({ a: t - 0.04, b: Math.min(t + 0.12, end), at, t })
    }
    list.sort((x, y) => x.a - y.a)
    for (let i = 1; i < list.length; i++) list[i - 1].b = Math.min(list[i - 1].b, list[i].a)
    // En remontant le temps : chaque place doit permettre d'atteindre la suivante sans glisser.
    for (let i = list.length - 1; i >= 0; i--) {
      const x = list[i], next = list[i + 1]
      if (x.at) continue
      const target = roughly(x.target, x.a + 0.16), from = next?.at ?? lastSeen(id, x.a)
      const fits = next && dist(from, target) <= (melee(id) ? standoff(id) + 60 : reach(id) + 80) && dist(from, target) > 80
      x.at = fits ? from : place(target, dist(from, target) < 1 ? center : from, standoff(id), blocked, 0, Object.keys(paths).filter((o) => +o !== id && !(deaths[o]?.t < x.a)).map((o) => positionAt(paths[o], x.a)))
      const far = next ? SPEED * 1.2 * Math.max(next.a - x.b, 0) : Infinity
      const cut = next && cuts.some(([c, d]) => c >= x.b && d <= next.a)
      if (next && !cut && dist(x.at, next.at) > far) x.at = toward(next.at, x.at, far)
    }
    // Deux places données par Riot trop proches dans le temps : l'arrêt est raccourci, le reste est une ruée.
    for (let i = 1; i < list.length; i++) {
      const x = list[i - 1], next = list[i], need = dist(x.at, next.at) / (SPEED * 2.2)
      if (next.a - x.b >= need) continue
      x.b = Math.max(x.t ?? x.a, Math.min(x.b, next.a - need))
      next.a = Math.max(next.a, Math.min(next.t ?? next.a, x.b + need))
      next.b = Math.max(next.b, next.a)
    }
    return list
  }

  /** De `a` à `b` sans temps mort : en ligne droite s'il faut se presser, sinon avec des pas de côté. */
  const walk = (path, id, b, tb, foe) => {
    const [ta, ...a] = path[path.length - 1], time = tb - ta
    if (time < 0.02) { if (dist(a, b) > 1) path.push([tb, ...b]); return }
    const via = route(a, b, blocked), points = [a, ...via, b]
    const long = points.slice(1).reduce((sum, p, i) => sum + dist(points[i], p), 0)
    if (long >= SPEED * 0.8 * time || time < 0.2 || via.length) {
      let done = 0
      for (let i = 1; i < points.length; i++) { done += dist(points[i - 1], points[i]); path.push([ta + time * (long ? done / long : 1), ...points[i]]) }
      return
    }
    const steps = Math.max(1, Math.round(time / (0.62 + ((id * 7) % 5) * 0.07)))
    const wide = Math.min((Math.sqrt(SPEED ** 2 - (long / time) ** 2) * time) / steps / 2, DODGE)
    let side = (id + path.length) % 2 ? 1 : -1
    for (let j = 0; j < steps; j++) {
      const k = (j + 0.5) / steps, t = ta + time * k, base = [lerp(a[0], b[0], k), lerp(a[1], b[1], k)]
      const l = dist(base, foe) || 1, tilt = (((id * 11 + j * 5) % 7) / 6 - 0.5) * 1.1
      const flank = rotate([0, 0], [-(foe[1] - base[1]) / l, (foe[0] - base[0]) / l], tilt)
      let best = null
      for (const [sign, size] of [[side, 1], [-side, 1], [side, 0.6], [-side, 0.6], [side, 0.3]]) {
        const p = [base[0] + flank[0] * wide * sign * size, base[1] + flank[1] * wide * sign * size]
        if (blocked(base, p)) continue
        // Un pas trop court se verrait comme un arrêt.
        const last = path[path.length - 1], short = dist(p, [last[1], last[2]]) < SPEED * 0.35 * (t - last[0]) ? SPACE : 0
        const room = Math.min(crowd(id, p, t), SPACE) - short
        if (!best || room > best.room + 15) best = { p, room, sign }
        if (room >= SPACE) break
      }
      path.push([t, ...(best?.p ?? base)])
      side = -(best?.sign ?? side)
    }
    path.push([tb, ...b])
  }
  /** Comme `walk`, mais ce qui tombe dans un moment coupé n'est pas joué : on reprend en pleine course. */
  const go = (path, id, b, tb, foe) => {
    for (const [c, d] of cuts) {
      const [ta, ...a] = path[path.length - 1]
      if (!(ta <= c && tb >= d)) continue
      walk(path, id, toward(a, b, Math.min(SPEED * (c - ta), dist(a, b))), c, foe)
      const run = Math.min(SPEED * 0.92 * (tb - d), Math.max(dist(a, b), 320))
      path.push([d, ...place(b, dist(a, b) < 1 ? lastSeen(id, d) : a, run, blocked)])
    }
    walk(path, id, b, tb, foe)
  }

  // Les victimes d'abord : leur place est connue. Puis le joueur, puis ceux qui sont autour.
  const order = [...cast].sort((a, b) => (b in deaths) - (a in deaths) || (b === hero) - (a === hero) || (deaths[a]?.t ?? 0) - (deaths[b]?.t ?? 0))
  for (const id of order) {
    const stances = stancesOf(id)
    if (!stances.length) {
      // Aucun coup connu : il reste au bord du combat.
      const k = kills.find((x) => x.a.includes(id)) ?? seq[0]
      const at = place([k.x, k.z], lastSeen(id, t0), standoff(id) + 160, blocked, ((id * 13) % 7) * 0.17 - 0.5, Object.values(paths).map((p) => positionAt(p, k.t)))
      stances.push({ a: k.t, b: k.t, at, target: k.v })
    }
    const first = stances[0], early = first.a - t0
    const start = early > 0.05 ? place(first.at, lastSeen(id, t0), Math.min(SPEED * 0.95 * early, 640), blocked) : first.at
    const path = [[Math.min(t0, first.a - 0.01), ...start]]
    for (const x of stances) {
      const foe = x.target ?? foeOf(id) ?? kills.find((k) => k.t >= x.a - 0.1)?.v ?? hero
      go(path, id, x.at, x.a, foe === id ? center : roughly(foe, x.a))
      if (x.b > x.a) path.push([x.b, ...x.at])
    }
    // Après son dernier coup : le joueur et ses alliés repartent, un ennemi en vie s'enfuit.
    const [te, ...e] = path[path.length - 1]
    if (!deaths[id] && t1 - te > 0.15) {
      const leader = positionAt(paths[hero] ?? path, t1)
      const goal = foeOf(id) !== null ? toward(e, leader, -900) : id === hero ? (nextSeen(id, t1) ?? lastSeen(id, t1)) : leader
      const room = id === hero || foeOf(id) !== null ? 900 : Math.max(dist(e, leader) - 170, 0)
      const run = Math.min(SPEED * 0.8 * (t1 - te), room)
      const others = Object.values(paths).map((p) => positionAt(p, t1))
      go(path, id, run > 60 ? place(e, dist(goal, e) < 1 ? center : goal, run, blocked, 0, others) : e, t1, roughly(foeOf(id) ?? seq[seq.length - 1].v, t1))
    }
    paths[id] = smooth(path, known[id] ?? [], cuts)
  }

  Object.assign(paths, separate(paths, { segs, known, blocked, deaths: Object.fromEntries(Object.entries(deaths).map(([id, k]) => [id, k.t])) }))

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
      // Après le dernier kill, la caméra reste avec le joueur, assez haut pour qu'il passe sous l'annonce.
      const after = clamp((t - seq[seq.length - 1].t - 0.2) / 0.8)
      const h = positionAt(paths[hero], Math.min(t + 0.25 * after, t1)), v = [next.x, next.z]
      h[1] += 90 * after
      const gap = Math.min(dist(h, v), 1100)
      const share = 0.45 * (1 - after)
      const g = [lerp(h[0], v[0], share), lerp(h[1], v[1], share), clamp(960 + gap * 0.75, 980, 1650) - (t > seq[seq.length - 1].t - 0.5 ? 60 : 0)]
      const follow = 0.13 + 0.2 * after
      c = c ? c.map((x, i) => lerp(x, g[i], i === 2 ? 0.07 : follow)) : g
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
/** Instants à dessiner. `slow` = [début, fin, vitesse] : un passage au ralenti. */
export function frameTimes(segs, fps, slow = null) {
  const out = []
  if (slow) {
    for (const [a, b] of segs) for (let t = a; t < b - 1e-6; t += (t >= slow[0] && t < slow[1] ? slow[2] : 1) / fps) out.push(t)
    return out
  }
  for (const [a, b] of segs) for (let i = 0; i < Math.round((b - a) * fps); i++) out.push(a + i / fps)
  return out
}
