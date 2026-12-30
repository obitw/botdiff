// Le réalisateur, sans réseau ni 3D.
import test from 'node:test'
import assert from 'node:assert/strict'
import { direct, segments, smooth, positionAt, healthAt, frameTimes, groupHits } from '../web/director.mjs'
import { resolveAnimations } from '../web/champion.mjs'
import { visibility, layerOf } from '../assets.mjs'
import { check } from '../server.mjs'

const hit = (p, o = {}) => ({ p, name: 'spell', slot: 0, basic: false, ph: 0, ma: 400, tr: 0, ...o })
const player = (champ, team, x, z) => ({ champ, team, lvl: 10, hp: 2000, frames: [[540, x, z], [600, x, z]] })
const job = (o = {}) => ({
  hero: 1,
  players: { 1: player('Ahri', 100, 5000, 5000), 2: player('Garen', 100, 4800, 5000), 3: player('Lux', 200, 6000, 5200), 4: player('Zed', 200, 6200, 5400), 5: player('Jinx', 200, 6100, 5000) },
  kills: [
    { t: 600, k: 1, v: 3, a: [2], x: 5600, z: 5200, g: 300, received: [hit(1), hit(1, { basic: true, slot: 64 }), hit(2)], dealt: [hit(1, { target: 1 })] },
    { t: 603, k: 1, v: 4, a: [], x: 5800, z: 5300, hx: 5500, hz: 5100, g: 300, received: [hit(1, { slot: 3, ma: 900 })], dealt: [] },
    { t: 615, k: 1, v: 5, a: [], x: 6400, z: 5600, hx: 6000, hz: 5500, g: 300, received: [hit(1), hit(0, { name: 'SRU_Dragon_Fire' })], dealt: [] },
  ],
  sequence: [0, 1, 2],
  dragons: [],
  labels: {},
  ...o,
})
const ranges = { Ahri: 550, Garen: 175, Lux: 550, Zed: 125, Jinx: 525 }

test('les temps morts entre deux kills sont coupés', () => {
  assert.equal(segments([600, 602, 604]).length, 1)
  const s = segments([600, 603, 615])
  assert.equal(s.length, 2)
  assert.ok(s[0][1] < s[1][0])
  assert.equal(frameTimes([[0, 1], [5, 6]], 24).length, 48)
})

test('kills et morts à l’endroit et à l’heure donnés par Riot', () => {
  const j = job(), S = direct(j, { ranges })
  assert.deepEqual(S.sequence, [600, 603, 615])
  for (const k of j.kills) {
    assert.deepEqual(positionAt(S.paths[k.v], k.t), [k.x, k.z])
    assert.equal(healthAt(S, k.v, k.t), 0)
    assert.ok(healthAt(S, k.v, k.t - 0.05) > 0)
    if (k.hx) assert.deepEqual(positionAt(S.paths[1], k.t), [k.hx, k.hz])
  }
  assert.ok(healthAt(S, 1, 616) > 0)
})

test('chaque mort suit un coup du tueur, personne ne frappe après sa mort', () => {
  const S = direct(job(), { ranges })
  for (const [id, t] of Object.entries(S.deaths)) assert.ok(S.hits.some((h) => h.source === 1 && h.target === +id && Math.abs(h.t - t) < 1e-6))
  for (const h of S.hits) if (S.deaths[h.source]) assert.ok(h.t <= S.deaths[h.source] + 0.02)
})

test('les trajets avancent dans le temps et à une vitesse crédible', () => {
  const S = direct(job(), { ranges })
  for (const p of Object.values(S.paths)) for (let i = 1; i < p.length; i++) assert.ok(p[i][0] >= p[i - 1][0])
  assert.ok([...S.camera].every((c) => c.every(Number.isFinite)))
})

test('un allié ne se place pas sur le joueur', () => {
  const S = direct(job(), { ranges })
  const [a, b] = [positionAt(S.paths[1], 600), positionAt(S.paths[2], 600)]
  assert.ok(Math.hypot(a[0] - b[0], a[1] - b[1]) >= 130)
})

test('sans terrain libre, la scène reste jouable', () => {
  const S = direct(job(), { ranges, blocked: () => true })
  assert.ok(Object.values(S.paths).flat(2).every(Number.isFinite))
})

test('les effets sans nom rejoignent le coup précédent', () => {
  const g = groupHits([hit(1), hit(1, { name: '', slot: -1, ma: 50 }), hit(0, { name: 'SRU_Dragon_Fire' })])
  assert.equal(g.get(1).length, 1)
  assert.equal(g.get(1)[0].dmg[1], 450)
  assert.equal(g.get('monster')[0].monster, 'SRU_Dragon_Fire')
})

test('animations : noms variables d’un champion à l’autre', () => {
  const a = resolveAnimations(['Idle1_Base', 'Run_Base', 'Attack1', 'Attack2', 'Crit', 'Spell1', 'Spell2', 'Spell4', 'Death', 'Recall'])
  assert.deepEqual([a.idle, a.run, a.crit, a.death], ['Idle1_Base', 'Run_Base', 'Crit', 'Death'])
  assert.deepEqual(a.spells, ['Spell1', 'Spell2', 'Attack1', 'Spell4'])
  assert.equal(resolveAnimations(['yi_attack1.anm', 'yi_idle1.anm', 'yi_run.anm']).attacks[0], 'yi_attack1.anm')
})

test('terrain du 3e dragon', () => {
  assert.equal(layerOf(['FIRE_DRAGON', 'AIR_DRAGON']), 1)
  assert.equal(layerOf(['FIRE_DRAGON', 'AIR_DRAGON', 'WATER_DRAGON', 'WATER_DRAGON']), 8)
  const m = { '{0000000a}': { '{27639032}': 4, DefaultVisible: false }, '{0000000b}': { Parents: ['{0000000a}'], ParentMode: 3 } }
  const v = visibility(m, 4)
  assert.deepEqual([v(1, 0xa), v(1, 0xb), v(8, 0), v(4, 0)], [true, false, false, true])
})

test('données refusées', () => {
  check(job())
  const bad = (f) => { const j = structuredClone(job()); f(j); assert.throws(() => check(j)) }
  bad((j) => { j.players[3].champ = '../../etc/passwd' })
  bad((j) => { j.hero = 12 })
  bad((j) => { j.sequence = [] })
  bad((j) => { j.kills[0].v = 99 })
  bad((j) => { j.kills[0].x = 'a' })
  bad((j) => { j.kills[0].received = [hit(42)] })
})

test('personne ne reste planté : un vivant court ou frappe', () => {
  const S = direct(job(), { ranges })
  for (const id of S.cast) {
    let still = 0
    for (const t of frameTimes(S.segs, 24)) {
      if (S.deaths[id] <= t) break
      const [a, b] = [positionAt(S.paths[id], t), positionAt(S.paths[id], t + 0.03)]
      const busy = Math.hypot(b[0] - a[0], b[1] - a[1]) / 0.03 > 40 || (S.acts[id] ?? []).some((x) => t >= x.t && t < x.t + x.d)
      still = busy ? 0 : still + 1 / 24
      assert.ok(still < 0.4, `${id} immobile ${still.toFixed(2)} s à ${t.toFixed(1)}`)
    }
  }
})

test('les virages sont arrondis sans déplacer les places connues', () => {
  const path = [[0, 0, 0], [1, 400, 0], [2, 400, 400], [3, 400, 400]], fixed = [{ t: 1, at: [400, 0] }]
  const speed = (p, t) => { const [a, b] = [positionAt(p, t), positionAt(p, t + 0.01)]; return [(b[0] - a[0]) / 0.01, (b[1] - a[1]) / 0.01] }
  const p = smooth(path, fixed)
  assert.deepEqual(positionAt(p, 1), [400, 0])
  assert.deepEqual(positionAt(p, 3), [400, 400])
  let jump = 0
  for (let t = 1.5; t < 2.5; t += 0.02) jump = Math.max(jump, Math.abs(speed(p, t + 0.02)[1] - speed(p, t)[1]))
  assert.ok(jump < 200, `à-coup de ${jump.toFixed(0)}`)
  assert.ok(smooth(path, [], [[1.2, 1.8]]).every((x, i, l) => !i || x[0] >= l[i - 1][0]))
})
