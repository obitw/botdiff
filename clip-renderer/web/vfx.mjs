// Lecteur des effets du jeu : joue les systèmes de particules de LoL à partir de leurs définitions.
// Tout est calculé dans le repère du jeu ; `space` inverse X, comme pour les modèles et le terrain.
import * as THREE from 'three'
import { flat as file } from './vfx-names.mjs'

const RAD = Math.PI / 180, V3 = THREE.Vector3
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
let seed = 20011
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647

function curve(times, values, x) {
  if (!times?.length || !values?.length) return null
  if (x <= times[0]) return values[0]
  for (let i = 1; i < times.length; i++) if (x <= times[i]) {
    const k = (x - times[i - 1]) / (times[i] - times[i - 1] || 1), a = values[i - 1], b = values[i]
    return Array.isArray(a) ? a.map((v, j) => v + (b[j] - v) * k) : a + (b - a) * k
  }
  return values[Math.min(times.length, values.length) - 1]
}
/** Valeur d'un champ : constante ou courbe ; `lucky` y ajoute le hasard prévu par le jeu. */
export function value(field, x, fallback, lucky = false) {
  if (field === undefined || field === null) return fallback
  if (typeof field !== 'object' || Array.isArray(field)) return field
  let v = curve(field.dynamics?.times, field.dynamics?.values, x) ?? field.constantValue ?? fallback
  const tables = lucky ? field.dynamics?.probabilityTables : null
  if (tables) {
    const roll = (t) => (t?.keyTimes?.length ? curve(t.keyTimes, t.keyValues, random()) : 1)
    v = Array.isArray(v) ? v.map((c, i) => c * (tables[i] ? roll(tables[i]) : 1)) : v * roll(tables[0])
  }
  return v
}

/** Formes 3D des effets (format .scb). */
export function readMesh(buffer) {
  const d = new DataView(buffer), n = d.getUint32(140, true), f = d.getUint32(144, true)
  const colors = d.getUint16(8, true) >= 3 && d.getUint16(10, true) >= 2 ? d.getUint32(176, true) : 0
  let o = d.getUint16(8, true) >= 3 && d.getUint16(10, true) >= 2 ? 180 : 176
  const points = []; for (let i = 0; i < n; i++, o += 12) points.push([d.getFloat32(o, true), d.getFloat32(o + 4, true), d.getFloat32(o + 8, true)])
  if (colors) o += n * 4
  o += 12
  const position = new Float32Array(f * 9), uv = new Float32Array(f * 6)
  for (let i = 0; i < f; i++, o += 100) for (let j = 0; j < 3; j++) {
    position.set(points[d.getUint32(o + j * 4, true)] ?? [0, 0, 0], i * 9 + j * 3)
    uv.set([d.getFloat32(o + 76 + j * 4, true), d.getFloat32(o + 88 + j * 4, true)], i * 6 + j * 2)
  }
  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(position, 3)); g.setAttribute('uv', new THREE.BufferAttribute(uv, 2))
  return g
}

const VERTEX = `attribute vec4 tint;varying vec2 u;varying vec4 k;void main(){u=uv;
#ifdef RIBBON
k=tint;
#else
k=vec4(1.);
#endif
gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`
const FRAGMENT = `uniform sampler2D map,mult,ramp,palette,erosion;uniform vec4 color,cell,shift,shift2,mixer,look;uniform vec4 fade,blend;uniform float spin;varying vec2 u;varying vec4 k;
vec2 turn(vec2 p){float c=cos(spin),s=sin(spin);p-=.5;return vec2(p.x*c-p.y*s,p.x*s+p.y*c)+.5;}
void main(){vec2 p=turn(u)*shift.xy+shift.zw;
#ifdef CLAMP
p=clamp(p,.004,.996);
#endif
#ifdef BOOK
p=(fract(p)*.98+.01+cell.xy)*cell.zw;
#endif
vec4 c=texture2D(map,p);
#ifdef EROSION
#ifdef EROSION_MAP
float e=dot(texture2D(erosion,p),mixer);
#else
float e=c.a;
#endif
c.a*=smoothstep(fade.x-fade.y,fade.x+.001,e+.001)*(1.-smoothstep(fade.x+fade.w,fade.x+fade.w+fade.z,e));
#endif
#ifdef PALETTE
c.rgb=texture2D(palette,vec2(clamp(dot(c,blend),.01,.99),look.z)).rgb;
#endif
#ifdef MULT
vec2 q=turn(u)*shift2.xy+shift2.zw;
#ifdef CLAMP_MULT
q=clamp(q,.004,.996);
#endif
c*=texture2D(mult,q);
#endif
#ifdef RAMP
c*=texture2D(ramp,look.xy);
#endif
c*=color*k;
if(c.a<.003)discard;
#ifdef FLAT
c.rgb*=min(c.a,1.);
#endif
#ifdef ADD
c.rgb*=min(c.a,1.);
#endif
c.rgb=pow(max(c.rgb,0.),vec3(2.2));

#ifdef ADD
c.a=1.;
#endif
gl_FragColor=vec4(c.rgb*GAIN,min(c.a,1.));
#include <colorspace_fragment>
}`

const QUAD = new THREE.PlaneGeometry(2, 2)
{ const uv = QUAD.attributes.uv; for (let i = 0; i < uv.count; i++) uv.setY(i, 1 - uv.getY(i)) }
const MIRROR = new THREE.Matrix4().makeScale(-1, 1, 1)
const UP = new V3(0, 1, 0), ONE = new V3(1, 1, 1)

export class Vfx {
  constructor(scene, camera, plan, height, low) {
    this.space = new THREE.Group(); this.space.scale.x = -1; scene.add(this.space)
    this.camera = camera; this.plan = plan; this.height = height; this.low = low
    this.playing = []; this.textures = {}; this.meshes = {}; this.materials = new Map(); this.free = new Map()
    this.alive = 0; this.limit = low ? 260 : 900
  }

  async load() {
    const loader = new THREE.TextureLoader()
    await Promise.all([
      ...this.plan.textures.map(async (p) => { const t = await loader.loadAsync('/cache/vfx/' + file(p)).catch(() => null); if (t) { t.flipY = false; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.NoColorSpace; this.textures[p] = t } }),
      ...this.plan.meshes.map(async (p) => { const r = await fetch('/cache/vfx/' + file(p)); if (r.ok) try { this.meshes[p] = readMesh(await r.arrayBuffer()) } catch (e) { console.warn(p, e) } }),
    ])
  }

  /** Repère du jeu pour un os (ou un personnage) de la scène, sans son échelle. */
  static frame(object, out = new THREE.Matrix4()) {
    const p = new V3(), q = new THREE.Quaternion(), s = new V3()
    object.updateWorldMatrix(true, false); object.matrixWorld.decompose(p, q, s)
    return out.compose(p, q, ONE).premultiply(MIRROR).multiply(MIRROR)
  }
  /** Repère posé en `p` (coordonnées de la scène) et tourné vers `to`. */
  static at(p, to) {
    const yaw = to ? Math.atan2(-(to.x - p.x), to.z - p.z) : 0
    return new THREE.Matrix4().makeRotationY(yaw).setPosition(-p.x, p.y, p.z)
  }

  /** Lance un effet. `anchor(t)` donne son repère à chaque image, `goal(t)` l'autre bout d'un rayon. */
  play(name, t, anchor, { goal = null, until = Infinity, speed = 1, size = 1 } = {}) {
    const list = this.plan.systems[name]; if (!list) return null
    const fx = { t0: t, until, anchor, goal, speed, size, now: anchor(t), emitters: list.filter((e) => this.ready(e)).map((e) => ({ e, born: 0, parts: [], kind: (e.primitive?.__type ?? '').replace('VfxPrimitive', '') })) }
    this.playing.push(fx); return fx
  }

  /** Un émetteur à qui il manque un masque s'afficherait en carré plein : on ne le joue pas. */
  ready(e) { return [e.texture, e.textureMult?.textureMult, e.particleColorTexture, e.paletteDefinition?.paletteTexture, e.alphaErosionDefinition?.erosionMapName].every((t) => !t || this.textures[t]) }

  material(e, kind) {
    const ribbon = /Trail/.test(kind), key = e
    let m = this.materials.get(key)
    if (!m) {
      const T = this.textures, mult = T[e.textureMult?.textureMult], ramp = T[e.particleColorTexture], palette = T[e.paletteDefinition?.paletteTexture], erosion = e.alphaErosionDefinition, map = T[erosion?.erosionMapName]
      const add = !e.blendMode || e.blendMode === 4, defines = { GAIN: '1.' }
      if (ribbon) defines.RIBBON = ''
      if (add) defines.ADD = ''
      if (mult) defines.MULT = ''
      if (ramp) defines.RAMP = ''
      if (palette) defines.PALETTE = ''
      if (erosion?.erosionDriveCurve) { defines.EROSION = ''; if (map) defines.EROSION_MAP = '' }
      if (e.texAddressModeBase === 2 && !ribbon) defines.CLAMP = ''
      if (e.textureMult?.texAddressModeMult === 2) defines.CLAMP_MULT = ''
      if (e.texDiv) defines.BOOK = ''
      if (e.blendMode === 2) defines.FLAT = ''
      m = new THREE.ShaderMaterial({
        vertexShader: VERTEX, fragmentShader: FRAGMENT, defines, transparent: true, depthWrite: false, side: THREE.DoubleSide,
        uniforms: { map: { value: T[e.texture] }, mult: { value: mult }, ramp: { value: ramp }, palette: { value: palette }, erosion: { value: map }, color: { value: new THREE.Vector4(1, 1, 1, 1) }, cell: { value: new THREE.Vector4(0, 0, 1, 1) }, shift: { value: new THREE.Vector4(1, 1, 0, 0) }, shift2: { value: new THREE.Vector4(1, 1, 0, 0) }, mixer: { value: new THREE.Vector4(1, 0, 0, 0) }, look: { value: new THREE.Vector4() }, fade: { value: new THREE.Vector4(0, 0.1, 0.1, 9) }, blend: { value: new THREE.Vector4(1, 0, 0, 0) }, spin: { value: 0 } },
      })
      if (add) m.blending = THREE.AdditiveBlending
      if (e.blendMode === 2) Object.assign(m, { blending: THREE.CustomBlending, blendSrc: THREE.ZeroFactor, blendDst: THREE.OneMinusSrcColorFactor, blendSrcAlpha: THREE.ZeroFactor, blendDstAlpha: THREE.OneFactor })
      if (e.isGroundLayer) Object.assign(m, { polygonOffset: true, polygonOffsetFactor: -3, polygonOffsetUnits: -3 })
      this.materials.set(key, m)
    }
    return m
  }

  /** Un objet 3D prêt à servir pour cet émetteur, recyclé d'une particule à l'autre. */
  take(e, kind) {
    const pool = this.free.get(e) ?? this.free.set(e, []).get(e)
    let o = pool.pop()
    if (!o) {
      const g = kind === 'Mesh' ? this.meshes[e.primitive.mMesh.mSimpleMeshName] : /Trail/.test(kind) ? this.ribbon() : QUAD
      if (!g) return null
      const m = this.material(e, kind).clone()
      o = new THREE.Mesh(g, m); o.frustumCulled = false; o.matrixAutoUpdate = false
      o.renderOrder = (e.isGroundLayer ? 4 : 6) + clamp((e.pass ?? 0) / 1000, -0.9, 0.9)
      this.space.add(o)
    }
    o.visible = true; return o
  }
  drop(e, p) { if (p.o) { p.o.visible = false; this.free.get(e).push(p.o) } this.alive-- }

  ribbon() {
    const g = new THREE.BufferGeometry(), n = 64, index = []
    for (const [k, s] of [['position', 3], ['uv', 2], ['tint', 4]]) g.setAttribute(k, new THREE.BufferAttribute(new Float32Array(n * 2 * s), s))
    for (let i = 0; i < n - 1; i++) index.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 1, i * 2 + 3, i * 2 + 2)
    g.setIndex(index); return g
  }

  spawn(fx, em, age) {
    const { e } = em, x = clamp(age / (e.lifetime > 0 ? e.lifetime : 1)), v3 = (f, d = [0, 0, 0]) => { const v = value(f, x, d, true); return [v[0] ?? 0, v[1] ?? 0, v[2] ?? 0] }
    const shape = e.SpawnShape ?? {}, off = new V3(...v3(shape.emitOffset))
    const signed = () => random() * 2 - 1
    if (shape.Size) off.add(new V3(...shape.Size.map((s) => s * signed())))
    let out = null
    if (shape.radius) {
      out = new V3(signed(), shape.__type === 'VfxShapeSphere' ? signed() : 0, signed()).normalize()
      off.addScaledVector(out, shape.radius * (shape.flags ? 1 : Math.sqrt(random())))
      if (shape.height) off.y += shape.height * random()
    }
    const speed = new V3(...v3(e.birthVelocity))
    ;(shape.emitRotationAngles ?? []).forEach((a, i) => { const axis = shape.emitRotationAxes?.[i]; if (!axis) return; const q = new THREE.Quaternion().setFromAxisAngle(new V3(...axis).normalize(), value(a, x, 0, true) * RAD); off.applyQuaternion(q); speed.applyQuaternion(q) })
    off.add(new V3(...v3(e.EmitterPosition)))
    const life = value(e.particleLifetime, x, -1, true), frames = e.numFrames ?? 1
    const p = {
      age: 0, life: life > 0 ? life : Infinity, off, speed, birth: fx.now.clone(),
      drag: v3(e.birthDrag), accel: v3(e.birthAcceleration), world: value(e.worldAcceleration, x, [0, 0, 0]), rot: v3(e.birthRotation0), rotv: v3(e.birthRotationalVelocity0), orbit: v3(e.birthOrbitalVelocity),
      size: v3(e.birthScale0, [1, 1, 1]), color: value(e.birthColor, x, [1, 1, 1, 1], true),
      uv: value(e.birthUVOffset, x, [0, 0], true), tile: value(e.uvScale, x, [1, 1], true), uv2: value(e.textureMult?.birthUVOffsetMult, x, [0, 0], true), scroll: value(e.birthUvScrollRate, x, [0, 0], true), scroll2: value(e.textureMult?.birthUvScrollRateMult, x, [0, 0], true),
      frame: (e.startFrame ?? 0) + (e.isRandomStartFrame ? Math.floor(random() * frames) : 0), rate: e.frameRate || e.birthFrameRate ? (e.frameRate ?? 1) * (value(e.birthFrameRate, x, 1, true) || 1) : null, luck: random(),
    }
    p.o = /Trail/.test(em.kind) ? null : this.take(e, em.kind)
    if (!p.o && !/Trail/.test(em.kind)) return
    em.parts.push(p); this.alive++
  }

  place(p, fx, e, out) {
    const t = p.age, m = (value(e.bindWeight, 0, 0) >= 0.5 ? fx.now : p.birth)
    const go = (v, d) => (d > 0.001 ? (v * (1 - Math.exp(-d * t))) / d : v * t)
    out.set(p.off.x + go(p.speed.x, p.drag[0]), p.off.y + go(p.speed.y, p.drag[1]), p.off.z + go(p.speed.z, p.drag[2]))
    for (let i = 0; i < 3; i++) out.setComponent(i, out.getComponent(i) + 0.5 * p.accel[i] * t * t)
    if (p.orbit[1]) out.applyAxisAngle(UP, p.orbit[1] * Math.PI * 2 * t)
    out.multiplyScalar(fx.size)
    if (e.isLocalOrientation === 0) out.add(new V3().setFromMatrixPosition(m)); else out.applyMatrix4(m)
    if (p.world) out.addScaledVector(new V3(...p.world), 0.5 * t * t)
    return out
  }

  paint(p, e, u) {
    const k = p.life === Infinity ? clamp(p.age / (e.lifetime > 0 ? e.lifetime : 1)) : clamp(p.age / p.life)
    const c = value(e.Color, k, [1, 1, 1, 1]), f = e.modulationFactor ?? [1, 1, 1, 1]
    u.color.value.set(...[0, 1, 2, 3].map((i) => (c[i] ?? 1) * (p.color[i] ?? 1) * (f[i] ?? 1)))
    if (p.fading) u.color.value.w *= p.fading
    const s = p.tile, s2 = value(e.textureMult?.uvScaleMult, k, [1, 1]), over2 = value(e.textureMult?.particleUVScrollRateMult ?? e.textureMult?.particleIntegratedUvScrollMult, k, [0, 0]), over = value(e.particleUVScrollRate, k, [0, 0])
    u.shift.value.set(s[0], s[1], p.uv[0] + (p.scroll[0] + over[0]) * p.age, p.uv[1] + (p.scroll[1] + over[1]) * p.age)
    u.shift2.value.set(s2[0], s2[1], p.uv2[0] + (p.scroll2[0] + over2[0]) * p.age, p.uv2[1] + (p.scroll2[1] + over2[1]) * p.age)
    if (e.paletteDefinition?.palleteSrcMixColor) u.blend.value.set(...value(e.paletteDefinition.palleteSrcMixColor, k, [1, 0, 0, 0]))
    u.spin.value = value(e.uvRotation, k, 0) * RAD || 0
    if (e.texDiv) {
      const [w, h] = e.texDiv, n = e.numFrames ?? 1
      const i = Math.floor(p.frame + (p.rate ? p.age * p.rate : e.isRandomStartFrame ? 0 : k * (n - 0.01))) % Math.max(1, w * h)
      u.cell.value.set(i % w, Math.floor(i / w), 1 / w, 1 / h)
    }
    const o = e.colorLookUpOffsets ?? [0, 0], l = e.colorLookUpScales ?? [1, 1]
    u.look.value.set(clamp((e.colorLookUpTypeX === 3 ? p.luck : k) * l[0] + o[0], 0.01, 0.99), clamp((e.colorLookUpTypeY === 3 ? p.luck : e.colorLookUpTypeY === 1 ? k : 0) * l[1] + o[1], 0.01, 0.99), ((value(e.paletteDefinition?.paletteSelector, k, [0])[0] ?? 0) + 0.5) / (e.paletteDefinition?.paletteCount ?? 1), 0)
    const a = e.alphaErosionDefinition
    if (a?.erosionDriveCurve) { u.fade.value.set(value(a.erosionDriveCurve, k, 0), a.erosionFeatherIn ?? 0.1, a.erosionFeatherOut ?? 0.1, a.erosionSliceWidth ?? 9); u.mixer.value.set(...value(a.erosionMapChannelMixer, k, [1, 0, 0, 0])) }
    return k
  }

  draw(p, fx, em) {
    const { e, kind } = em, o = p.o, k = this.paint(p, e, o.material.uniforms), pos = this.place(p, fx, e, new V3())
    const grow = value(e.scale0, k, [1, 1, 1]), s = p.size.map((x, i) => x * (grow[i] ?? 1) * fx.size)
    if (e.isUniformScale) s[1] = s[2] = s[0]
    const turn = value(e.rotation0, k, [0, 0, 0]), rot = p.rot.map((r, i) => r + (p.rotv[i] + (turn[i] ?? 0)) * p.age)
    const m = value(e.bindWeight, 0, 0) >= 0.5 || e.particleIsLocalOrientation ? fx.now : p.birth, facing = new THREE.Quaternion()
    if (e.isLocalOrientation !== 0) facing.setFromRotationMatrix(m)
    const eye = new V3().copy(this.camera.position); eye.x *= -1
    const ahead = eye.clone().sub(pos).normalize()
    let dir = null
    if (e.isDirectionOriented && p.speed.lengthSq() > 1) { dir = p.speed.clone().multiply(new V3(...p.drag.map((d) => Math.exp(-d * p.age)))); if (e.isLocalOrientation !== 0) dir.applyQuaternion(facing); if (p.world) dir.addScaledVector(new V3(...p.world), p.age); if (dir.lengthSq() < 1) dir = null; else dir.normalize() }
    const basis = o.matrix
    if (kind === 'Mesh' || kind === 'ArbitraryQuad' || kind === 'PlanarProjection') {
      if (dir) facing.setFromRotationMatrix(new THREE.Matrix4().lookAt(dir, new V3(), Math.abs(dir.y) > 0.99 ? new V3(0, 0, 1) : UP))
      facing.multiply(new THREE.Quaternion().setFromEuler(kind === 'PlanarProjection' ? new THREE.Euler(90 * RAD, 0, rot[1] * RAD) : new THREE.Euler(rot[0] * RAD, rot[1] * RAD, rot[2] * RAD, 'YXZ')))
      if (e.isGroundLayer) pos.y += 6
      basis.compose(pos, facing, new V3(s[0] || 1e-4, s[1] || 1e-4, kind === 'Mesh' ? s[2] || 1e-4 : 1))
    } else {
      let x, y
      if (kind === 'Beam') {
        const end = fx.goal ? fx.goal(fx.t) : pos.clone().add(new V3(0, 0, 1).applyQuaternion(facing).multiplyScalar(300)), way = end.sub(pos)
        y = way.clone().normalize(); x = new V3().crossVectors(y, ahead).normalize(); s[1] = way.length() / 2; pos.addScaledVector(way, 0.5)
      } else if (kind === 'Ray' || dir) {
        y = dir ?? new V3(0, 0, 1).applyQuaternion(facing.clone().multiply(new THREE.Quaternion().setFromEuler(new THREE.Euler(rot[0] * RAD, rot[1] * RAD, rot[2] * RAD, 'YXZ'))))
        x = new V3().crossVectors(y, ahead).normalize()
      } else {
        const right = new V3().setFromMatrixColumn(this.camera.matrixWorld, 0), up = new V3().setFromMatrixColumn(this.camera.matrixWorld, 1); right.x *= -1; up.x *= -1
        const c = Math.cos(rot[0] * RAD), n = Math.sin(rot[0] * RAD)
        x = right.clone().multiplyScalar(c).addScaledVector(up, n); y = up.multiplyScalar(c).addScaledVector(right, -n)
      }
      // Un peu vers la caméra : la lueur d'un impact ne doit pas être coupée par le corps touché.
      pos.addScaledVector(ahead, 45 + Math.min(Math.abs(s[1] || 0) * 0.55, 260))
      basis.makeBasis(x.multiplyScalar(s[0] || 1e-4), y.multiplyScalar(s[1] || 1e-4), ahead).setPosition(pos)
    }
    o.matrixWorldNeedsUpdate = true
  }

  /** Traînée : un ruban qui passe par les dernières positions. */
  trail(fx, em) {
    const { e, parts } = em
    if (parts.length < 2) { if (em.o) em.o.visible = false; return }
    em.o ??= this.take(e, em.kind); if (!em.o) return
    const g = em.o.geometry, P = g.attributes.position, U = g.attributes.uv, C = g.attributes.tint, last = parts.slice(-64), points = last.map((p) => this.place(p, fx, e, new V3()))
    const eye = new V3().copy(this.camera.position); eye.x *= -1
    this.paint(last[last.length - 1], e, em.o.material.uniforms); em.o.material.uniforms.color.value.set(1, 1, 1, 1)
    let run = 0; const tile = value(e.primitive.mTrail?.mBirthTilingSize, 0, [0])[0]
    let total = 0; for (let i = 1; i < points.length; i++) total += points[i].distanceTo(points[i - 1])
    last.forEach((p, i) => {
      const k = clamp(p.age / (p.life === Infinity ? 1 : p.life)), c = value(e.Color, k, [1, 1, 1, 1]), w = p.size[0] * (value(e.scale0, k, [1, 1, 1])[0] ?? 1) * fx.size
      const way = points[Math.min(i + 1, points.length - 1)].clone().sub(points[Math.max(i - 1, 0)]), side = em.kind === 'ArbitraryTrail' ? new V3(1, 0, 0).transformDirection(p.birth) : new V3().crossVectors(way, eye.clone().sub(points[i])).normalize()
      if (i) run += points[i].distanceTo(points[i - 1])
      const a = tile > 1 ? run / tile : total ? 1 - run / total : 0
      for (const s of [0, 1]) {
        const v = points[i].clone().addScaledVector(side, s ? w : -w)
        P.setXYZ(i * 2 + s, v.x, v.y, v.z); U.setXY(i * 2 + s, a, s); C.setXYZW(i * 2 + s, c[0] * p.color[0], c[1] * p.color[1], c[2] * p.color[2], (c[3] ?? 1) * (p.color[3] ?? 1) * (p.fading ?? 1))
      }
    })
    P.needsUpdate = U.needsUpdate = C.needsUpdate = true; g.setDrawRange(0, (last.length - 1) * 6); em.o.visible = true
  }

  update(t, dt) {
    this.camera.updateMatrixWorld()
    this.playing = this.playing.filter((fx) => {
      if (t < fx.t0) return true
      const step = dt * fx.speed, over = t >= fx.until; fx.t = t
      if (!over || !fx.over) fx.now = fx.anchor(Math.min(t, fx.until)); fx.over = over
      fx.age = (fx.age ?? -step) + step
      let busy = false
      for (const em of fx.emitters) {
        const { e } = em, trail = /Trail/.test(em.kind), age = fx.age - (e.timeBeforeFirstEmission ?? 0), end = e.lifetime > 0 ? e.lifetime : Infinity
        for (const p of em.parts) { p.age += step; if (over && (trail || p.life - p.age > 0.5 || p.fading !== undefined)) p.fading = Math.max(0, (p.fading ?? 1) - dt / 0.25) }
        if (age >= 0 && !over) {
          const alone = e.isSingleParticle, rate = value(e.rate, clamp(age / (end === Infinity ? 1 : end)), 1)
          const due = alone ? 1 : trail ? em.born + (age <= end ? 1 : 0) : Math.min(120, Math.floor(Math.min(age, end - 1e-3) * rate) + 1)
          while (em.born < due) { em.born++; if (this.alive < this.limit) this.spawn(fx, em, age) }
        }
        em.parts = em.parts.filter((p) => { if (p.age < p.life && p.fading !== 0 && !(p.life === Infinity && age > end + 0.1)) return true; this.drop(e, p); return false })
        if (trail) this.trail(fx, em); else for (const p of em.parts) this.draw(p, fx, em)
        if (em.parts.length || (!over && age <= end)) busy = true
        else if (em.o) { em.o.visible = false; this.free.get(e).push(em.o); em.o = null }
      }
      return busy
    })
  }
}
