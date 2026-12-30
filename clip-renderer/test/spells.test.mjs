// Choix des effets du jeu et place des bâtiments, sans réseau ni 3D.
import test from 'node:test'
import assert from 'node:assert/strict'
import { Spellbook, hash, plan, trim } from '../spells.mjs'
import { buildingsAround } from '../web/buildings.mjs'
import { separate, positionAt } from '../web/director.mjs'

const emitter = (o = {}) => ({ texture: 'ASSETS/a.tex', ...o })
const system = (name, emitters = [emitter()]) => ({ __type: 'VfxSystemDefinitionData', particleName: name, particlePath: `P/${name}`, complexEmitterDefinitionData: emitters })
const skin = {
  a: system('Lux_Base_Q_mis'), b: system('Lux_Base_Q_tar'), c: system('Lux_Base_R_AoE', [emitter({ disabled: true })]), d: system('Lux_Base_Q_cas'), e: system('Lux_Base_E_warning_aoe'),
  r: { __type: 'ResourceResolver', resourceMap: { Lux_Q_Cast: 'P/Lux_Base_Q_cas', [hash('Lux_Q_Missile')]: 'P/Lux_Base_Q_mis' } },
}
const record = { s: { __type: 'SpellObject', mScriptName: 'LuxQ', mSpell: { mMissileEffectKey: 'Lux_Q_Missile' } } }
const motions = { g: { mClipDataMap: { Spell1: { mEventDataMap: { x: { __type: 'ParticleEventData', mEffectKey: 'Lux_Q_Cast', mStartFrame: 15, mParticleEventDataPairList: [{ mBoneName: 'L_Hand' }] } } } } } }
const book = new Spellbook(skin, record, motions)

test('les clés du jeu sont retrouvées, en clair ou hachées', () => {
  assert.equal(hash('a'), '{e40c292c}')
  assert.equal(hash('LuxQ'), hash('luxq'))
  assert.equal(book.effect('Lux_Q_Missile'), 'Lux_Base_Q_mis')
  assert.equal(book.effect('inconnu'), null)
})

test('un sort donne son projectile et son impact, sans les zones d’alerte', () => {
  assert.deepEqual(book.hit({ name: 'LuxQ', kind: 'spell', slot: 0 }), { missile: 'Lux_Base_Q_mis', impact: 'Lux_Base_Q_tar', area: null })
  assert.equal(book.hit({ name: 'x', kind: 'spell', slot: 2 }).area, null)
})

test('les effets d’une animation partent à la bonne image', () => {
  assert.deepEqual(book.events('spell1'), [{ fx: 'Lux_Base_Q_cas', at: 0.5, end: null, bones: ['L_Hand'] }])
  assert.deepEqual(book.events('run'), [])
})

test('ce que le rendu ne sait pas jouer est écarté', () => {
  const kinds = [emitter(), emitter({ disabled: true }), { emitterName: 'sans texture' }, emitter({ distortionDefinition: {} }), emitter({ primitive: { __type: 'VfxPrimitiveMesh', mMesh: { mSimpleMeshName: 'a.skn' } } })]
  assert.equal(trim(system('x', kinds)).length, 1)
})

test('un champion sans effets connus ne bloque pas le clip', () => {
  const scene = { cast: ['1', '2'], acts: {}, deaths: {}, hits: [{ source: 1, kind: 'spell', slot: 0, name: 'LuxQ' }, { source: 2, kind: 'attack' }, { source: 1, kind: 'spell', slot: 3 }] }
  const p = plan(scene, { 1: { champ: 'Lux' }, 2: { champ: 'Zed' } }, { Lux: book }, { Lux: ['Idle1', 'Run', 'Attack1'] })
  assert.deepEqual(p.hits, [{ missile: 'Lux/Lux_Base_Q_mis', impact: 'Lux/Lux_Base_Q_tar', area: null }, null, { missile: null, impact: null, area: null }])
  assert.deepEqual(p.textures, ['ASSETS/a.tex'])
})

test('les tourelles tombées sont en ruine, les inhibiteurs reviennent', () => {
  const fallen = [{ t: 100, x: 13861, z: 4516, inhibitor: false }, { t: 100, x: 11261, z: 13676, inhibitor: true }]
  const at = (center, t, x) => buildingsAround(center, t, fallen, 100).find((b) => Math.abs(b.x - x) < 20)
  assert.equal(at([13866, 4505], 90, 13866).kind, 'turret')
  assert.deepEqual([at([13866, 4505], 110, 13866).kind, at([13866, 4505], 110, 13866).radius], ['turretrubble', 0])
  assert.equal(at([11261, 13676], 200, 11261).down, true)
  assert.equal(at([11261, 13676], 500, 11261).down, false)
  assert.equal(at([1512, 6699], 0, 1512).skin, 0) // mon camp : bleu
  assert.equal(at([13866, 4505], 0, 13866).skin, 3) // en face : rouge
})

test('deux personnages ne se rentrent pas dedans', () => {
  const paths = { 1: [[0, 0, 0], [4, 800, 0]], 2: [[0, 800, 10], [4, 0, 10]], 3: [[0, 400, 0], [4, 400, 0]] }
  const out = separate(paths, { segs: [[0, 4]], known: { 3: [{ t: 2, at: [400, 0] }] } })
  assert.ok(Math.hypot(positionAt(out[3], 2)[0] - 400, positionAt(out[3], 2)[1]) < 0.1) // place donnée par Riot
  const dense = Object.fromEntries(Object.entries(paths).map(([id, p]) => [id, Array.from({ length: 121 }, (_, i) => [i / 30, ...positionAt(p, i / 30)])]))
  const far = separate(dense, { segs: [[0, 4]], known: {} })
  for (let t = 0; t <= 4; t += 0.05) assert.ok(Math.hypot(...[0, 1].map((k) => positionAt(far[1], t)[k] - positionAt(far[2], t)[k])) > 60, `confondus à ${t.toFixed(2)}`)
})
