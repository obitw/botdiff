// Rendu du clip, image par image. Chaque image est envoyée au serveur, qui les encode en vidéo.
import * as THREE from 'three'
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js'
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js'
import { loadWorld, loadChampion, loadBeast } from './world.mjs'
import { direct, positionAt, frameTimes, clamp, lerp } from './director.mjs'
import { Effects } from './effects.mjs'
import { Vfx } from './vfx.mjs'
import { Hud } from './hud.mjs'

const setup = await (await fetch('/setup')).json()
const job = setup.job
const gl = document.createElement('canvas').getContext('webgl2')
// Sans carte graphique (le cas d'un VPS), une image demande des secondes : taille et effets réduits.
const low = setup.quality ? setup.quality === 'low' : !gl || /llvmpipe|softpipe|swiftshader|software/i.test(gl.getParameter(gl.RENDERER))
const [W, H, FPS] = low ? [854, 480, 24] : [1280, 720, 30]
const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true })
renderer.setSize(W, H)
const camera = new THREE.PerspectiveCamera(40, W / H, 50, 20000)

const center = job.sequence.map((i) => job.kills[i]).reduce((s, k, _, a) => [s[0] + k.x / a.length, s[1] + k.z / a.length], [0, 0])
setup.scene = { center }
const world = await loadWorld(renderer, setup, low)
const S = direct(job, { ranges: setup.ranges, blocked: world.blocked })
const { scene, height } = world
let draw = () => renderer.render(scene, camera)
if (!low) {
  const c = new EffectComposer(renderer, new THREE.WebGLRenderTarget(W, H, { samples: 4, type: THREE.HalfFloatType }))
  c.addPass(new RenderPass(scene, camera)); c.addPass(new UnrealBloomPass(new THREE.Vector2(W / 2, H / 2), 0.55, 0.5, 0.88)); c.addPass(new OutputPass())
  draw = () => c.render()
}

const champs = {}
await Promise.all(S.cast.map(async (id) => { champs[id] = await loadChampion(scene, setup.files[job.players[id].champ]) }))
let beast = null
if (S.dragon && setup.dragon) beast = await loadBeast(scene, setup.dragon)
const icons = Object.fromEntries(await Promise.all(Object.entries(setup.files).map(async ([n, f]) => { const i = new Image(); i.src = '/cache/' + f.icon; await i.decode(); return [n, i] })))
const minimap = new Image(); minimap.src = '/cache/minimap.png'; await minimap.decode()
await Promise.all([document.fonts.load('20px B'), document.fonts.load('60px X')])

// Couleur des effets d'un champion : la teinte la plus vive de son icône.
const accent = (img) => {
  const c = document.createElement('canvas'); c.width = c.height = 32; const g = c.getContext('2d'); g.drawImage(img, 0, 0, 32, 32)
  const d = g.getImageData(4, 4, 24, 24).data, sum = [0, 0, 0]
  for (let i = 0; i < d.length; i += 4) { const hi = Math.max(d[i], d[i + 1], d[i + 2]), lo = Math.min(d[i], d[i + 1], d[i + 2]), w = ((hi - lo) / 255) ** 3 * hi; for (let j = 0; j < 3; j++) sum[j] += d[i + j] * w }
  const hsl = {}; new THREE.Color(sum[0] / 255, sum[1] / 255, sum[2] / 255).multiplyScalar(1 / (Math.max(...sum) / 255 || 1)).getHSL(hsl)
  return new THREE.Color().setHSL(hsl.h, clamp(hsl.s * 1.3, 0.55, 1), 0.62)
}
const COLOR = Object.fromEntries(S.cast.map((id) => [id, accent(icons[job.players[id].champ])]))
const V = (p, h = 0) => new THREE.Vector3(-p[0], height(...p) + h, p[1])
const P3 = (id, t, h = 100) => V(id === 'monster' ? S.dragon?.pos ?? S.center : positionAt(S.paths[id], t), h)

// ── Effets, d'après les coups ──
const fx = new Effects(scene, camera)
const GOLD = 0xffd24a
const vfx = new Vfx(scene, camera, setup.vfx ?? { systems: {}, casts: {}, hits: [], textures: [], meshes: [] }, height, low)
await vfx.load()
const usable = (n) => n && vfx.plan.systems[n]?.some((e) => vfx.ready(e))
const queue = [] // effets du jeu à lancer : [instant, fonction]
const later = (t, run) => queue.push([t, run])
/** Projectile, impact et zone d'un coup, avec les effets du jeu. Renvoie ce qui a pu être joué. */
function realHit(h, i) {
  const f = vfx.plan.hits[i], done = {}; if (!f) return done
  const body = (id, t, h) => P3(id, t, h)
  if (h.travel && usable(f.missile)) {
    done.missile = true
    later(h.t - h.travel, () => { const from = body(h.source, h.t - h.travel, 100); vfx.play(f.missile, h.t - h.travel, (t) => { const k = clamp((t - h.t + h.travel) / h.travel), to = body(h.target, t, 90); return Vfx.at(from.clone().lerp(to, k), to) }, { until: h.t, goal: () => { const g = body(h.target, h.t, 90); g.x *= -1; return g } }) })
  }
  if (usable(f.impact)) {
    done.impact = true
    later(h.t, () => { const from = body(h.source, h.t, 0); vfx.play(f.impact, h.t, (t) => { const p = body(h.target, t, 95); return Vfx.at(p, p.clone().multiplyScalar(2).sub(from)) }, { until: h.t + 1.2 }) })
  }
  if (usable(f.area)) {
    done.area = true
    // Une zone se pose sur la cible si le sort part de loin, autour du lanceur sinon.
    later(h.t, () => { const a = body(h.source, h.t, 4), b = body(h.target, h.t, 4), at = a.distanceTo(b) > 420 ? b : a, m = Vfx.at(at, at === a ? b : b.clone().multiplyScalar(2).sub(a)); vfx.play(f.area, h.t, () => m, { until: h.t + 1.6 }) })
  }
  return done
}
const swings = (id, t) => (S.acts[id] ?? []).some((a) => t >= a.t && t <= a.t + a.d + 0.05 && vfx.plan.casts[id]?.[clipOf(champs[id].names, a)]?.length)
const clipOf = (n, a) => (a.clip[0] === 'spell' ? n.spells[a.clip[1]] : a.clip[0] === 'crit' ? n.crit : n.attacks[a.clip[1] % n.attacks.length])
S.hits.forEach((h, i) => {
  if (h.signature) return
  const real = h.source === 'monster' ? {} : realHit(h, i)
  const total = h.dmg[0] + h.dmg[1] + h.dmg[2], mine = h.source === S.hero, p = P3(h.target, h.t, 95)
  const color = h.source === 'monster' ? 0xffa04a : COLOR[h.source], size = clamp(130 + total * 0.35, 140, 420) * (mine ? 1.15 : 1), ult = h.slot === 3
  if (h.source === 'monster') { if (beast) fx.bolt(h.t - 0.25, h.t, (t) => P3('monster', t, 230), (t) => P3(h.target, t, 60), color, 150); return }
  if (h.travel) real.missile || fx.bolt(h.t - h.travel, h.t, (t) => P3(h.source, t, 110), (t) => P3(h.target, t, 90), color, h.kind === 'spell' ? (ult ? 260 : 180) : 110, h.kind === 'attack')
  if (real.impact) { fx.bits(h.t, p, color, low ? 3 : 6, 340 + total * 0.3); return }
  if (!h.travel && !real.area && !swings(h.source, h.t)) fx.slash(h.t, P3(h.source, h.t, 95), p, i % 2 === 1, color, (ult ? 460 : h.kind === 'spell' ? 400 : 330) * (mine ? 1.1 : 0.85))
  fx.flash(h.t, p, color, size); fx.spark(h.t, p, 0xffffff, size * 0.9); fx.bits(h.t, p, color, low ? 5 : total > 400 ? 14 : 8, 380 + total * 0.4)
})
for (const [a, b] of S.vanish) {
  let from = P3(S.hero, a, 110)
  fx.flash(a, from, GOLD, 300, 0.3)
  for (const h of S.hits.filter((x) => x.signature)) {
    const p = P3(h.target, h.t, 110), end = p.clone().add(p.clone().sub(from).normalize().multiplyScalar(120))
    fx.line(h.t - 0.07, from, end, 0xd8ff5a, 95, 0.42); fx.spark(h.t, p, 0xeaff9a, 330, 0.24); fx.flash(h.t, p, 0xc8ff50, 300, 0.25); fx.bits(h.t, p, 0xe6ff80, 9, 520)
    for (const s of [-1, 1]) { const o = new THREE.Vector3(s * 130, 90, 60); fx.line(h.t, p.clone().sub(o), p.clone().add(o), 0xffee88, 42, 0.24) }
    from = p
  }
  fx.line(b, from, P3(S.hero, b, 110), 0xd8ff5a, 70, 0.3); fx.flash(b, P3(S.hero, b), GOLD, 260, 0.3)
}
const final = S.sequence[S.sequence.length - 1], last = job.kills[job.sequence[job.sequence.length - 1]]
fx.flash(final, V([last.x, last.z], 80), GOLD, 420, 0.4)
const halo = fx.halo(GOLD)

// ── Personnages ──
const hidden = (id, t) => id === S.hero && S.vanish.some(([a, b]) => t > a && t < b)
const state = {}
function play(c, name, { fade = 0.1, speed = 1, once = false } = {}) {
  const clip = c.clips[name]; if (!clip) return
  let a = c.mixer.clipAction(clip)
  if (c.current === a) {
    if (!once) return
    // Le même geste deux fois de suite : une copie, pour passer de l'un à l'autre en fondu.
    a = c.mixer.clipAction((clip.twin ??= clip.clone()))
  }
  a.reset(); a.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat); a.clampWhenFinished = true; a.timeScale = speed; a.play()
  if (c.current && c.current !== a) a.crossFadeFrom(c.current, fade, false)
  c.current = a
}
/** Effets du jeu attachés à une animation (traînée d'arme, lueur dans les mains…). */
function follow(id, name, t, speed) {
  const c = champs[id]
  c.bones ??= (() => { const m = new Map(); c.o.traverse((b) => { if (b.name) m.set(b.name.toLowerCase(), b) }); return m })()
  for (const e of vfx.plan.casts[id]?.[name] ?? []) if (usable(e.fx)) for (const b of e.bones.length ? e.bones : [null]) {
    const at = t + e.at / speed, bone = (b && c.bones.get(b.toLowerCase())) || c.o
    later(at, () => vfx.play(e.fx, at, () => Vfx.frame(bone), { until: at + (e.end ? Math.max((e.end - e.at) / speed, 0.2) : 1), speed: Math.min(speed, 1.6) }))
  }
}
const ghostOf = (t) => S.hits.find((h) => h.signature && t >= h.t - 0.06 && t < h.t + 0.09)
function step(t, dt) {
  for (const id of S.cast) {
    const c = champs[id], s = (state[id] ??= {}), n = c.names, dead = S.deaths[id] !== undefined && t >= S.deaths[id]
    const p = positionAt(S.paths[id], t), q = positionAt(S.paths[id], t + 0.03), speed = Math.hypot(q[0] - p[0], q[1] - p[1]) / 0.03
    let aim = null
    if (dead) {
      if (s.mode !== 'dead') { const speed = clamp((c.clips[n.death]?.duration ?? 1) / 1.8, 1.15, 3); if (n.death) { play(c, n.death, { once: true, fade: 0.1, speed }); follow(id, n.death, t, speed) } s.mode = 'dead' }
    } else {
      const a = (S.acts[id] ?? []).findLast((x) => t >= x.t && t < x.t + x.d)
      if (a) {
        aim = positionAt(S.paths[a.target], t)
        if (s.act !== a) {
          const name = clipOf(n, a), speed = clamp((c.clips[name]?.duration ?? 1) / (a.d + 0.2), 1, 2.4)
          play(c, name, { once: true, fade: 0.09, speed }); follow(id, name, t, speed); s.act = a; s.mode = 'act'
        }
      } else {
        // Un arrêt de quelques images ne coupe pas la course.
        s.still = speed > 40 ? 0 : (s.still ?? 1) + dt
        const m = s.still < 0.15 ? 'run' : 'idle'; if (s.mode !== m) { play(c, n[m], { fade: 0.16 }); s.mode = m; s.act = null }
        if (m === 'run') c.current.timeScale = lerp(c.current.timeScale, clamp(speed / 380, 0.75, 1.5), 0.25)
      }
    }
    c.mixer.update(dt)
    s.y = s.y === undefined ? height(...p) : lerp(s.y, height(...p), 0.35)
    c.o.position.set(-p[0], s.y, p[1])
    if (!dead) {
      const to = aim ?? (speed > 40 ? q : s.yaw === undefined ? positionAt(S.paths[S.hero], t) : null)
      if (to) { const yaw = Math.atan2(-(to[0] - p[0]), to[1] - p[1]); s.yaw ??= yaw; const d = Math.atan2(Math.sin(yaw - s.yaw), Math.cos(yaw - s.yaw)); s.yaw += d * (1 - Math.exp(-dt * 16)) }
      if (id === S.hero && s.yaw === undefined) s.yaw = 0
    }
    c.o.rotation.y = s.yaw ?? 0
    c.ground.value = height(...p); c.contact.position.set(-p[0], c.ground.value + 5, p[1]); c.contact.scale.setScalar(150)
    let opacity = 1; c.o.visible = true
    if (hidden(id, t)) { const g = ghostOf(t); if (g) { const b = positionAt(S.paths[g.target], t); c.o.position.set(-b[0] + 70, height(...b), b[1] - 60); opacity = 0.75 } else c.o.visible = false }
    if (dead) {
      // Certains champions meurent debout, le jeu les dissipe : ici, leur corps s'efface plus tôt.
      const since = t - S.deaths[id], tall = () => { let y = 0; c.o.updateWorldMatrix(true, true); c.o.traverse((b) => { if (b.isBone) y = Math.max(y, b.getWorldPosition(new THREE.Vector3()).y - c.o.position.y) }); return y }
      s.tall ??= tall()
      if (since > 1 && s.upright === undefined) s.upright = tall() > s.tall * 0.7
      opacity = clamp(1 - (since - (s.upright ? 1 : 2.6)) / 0.8)
    }
    if (opacity <= 0) c.o.visible = false
    c.contact.visible = c.o.visible; c.contact.material.opacity = 0.7 * opacity
    const hit = Math.max(0, ...S.hits.filter((h) => h.target === id && t >= h.t && t < h.t + 0.12).map((h) => 1 - (t - h.t) / 0.12))
    for (const m of c.mats) { m.opacity = opacity; m.depthWrite = opacity > 0.5; m.emissive.setRGB(hit * 0.02, hit * 0.01, hit * 0.008); m.color.setScalar((id === S.hero ? 1.25 : 1) * (1 + hit * 0.5)) }
  }
  if (beast) {
    const s = (state.beast ??= {}), h = S.hits.findLast((x) => x.source === 'monster' && t >= x.t - 0.7 && t < x.t + 0.7)
    if (h && s.hit !== h) { play(beast, 'attack', { once: true, speed: 1.25 }); s.hit = h } else if (!h && s.hit !== null) { play(beast, 'idle', { fade: 0.2 }); s.hit = null }
    beast.mixer.update(dt); beast.o.position.copy(V(S.dragon.pos, 10)); beast.o.rotation.y = Math.atan2(-(S.center[0] - S.dragon.pos[0]), S.center[1] - S.dragon.pos[1])
  }
  fx.update(t)
  for (let i = queue.length - 1; i >= 0; i--) if (queue[i][0] <= t) { const [at, run] = queue.splice(i, 1)[0]; if (t - at < 0.5) run() }
  vfx.update(t, dt)
  const o = champs[S.hero].o
  // Un bâtiment devant le joueur devient transparent.
  for (const b of world.buildings) {
    const front = o.position.z - b.z, hides = !b.down && Math.abs(-o.position.x - b.x) < 260 && front > 0 && front < 620
    b.clear = lerp(b.clear ?? 1, hides ? 0.3 : 1, 0.15)
    b.object.traverse((m) => { if (m.isMesh) { m.material.transparent = b.clear < 0.99; m.material.opacity = b.clear; m.material.alphaTest = 0.3 * b.clear } })
  }
  world.focus.value.lerp(o.position, world.focus.value.x ? 0.12 : 1)
  halo.visible = o.visible && !(S.deaths[S.hero] <= t); halo.position.copy(o.position); halo.position.y += 5; halo.scale.setScalar(165 + 6 * Math.sin(t * 6)); halo.material.opacity = 0.32 * clamp(1 - (t - S.t0 - 1.8) / 0.8)
  world.water.material.uniforms.t.value = world.wind.value = t % 600
}

// ── Caméra ── l'angle du jeu
const PITCH = (54 * Math.PI) / 180
function look(t) {
  const i = clamp(S.camera.findIndex((k) => k[0] >= t), 0, S.camera.length - 1), b = S.camera[i], a = S.camera[Math.max(0, i - 1)], k = b[0] > a[0] && b[0] - a[0] < 0.2 ? clamp((t - a[0]) / (b[0] - a[0])) : 1
  const [x, z, d] = [1, 2, 3].map((j) => lerp(a[j], b[j], k))
  let sx = 0, sy = 0
  S.sequence.forEach((s, n) => { if (t > s && t < s + 0.35) { const e = (n === S.sequence.length - 1 ? 18 : 7) * (1 - (t - s) / 0.35); sx += Math.sin(t * 97) * e; sy += Math.cos(t * 83) * e } })
  const y = height(x, z)
  look.y = look.y === undefined || k === 1 && b[0] === a[0] ? y : lerp(look.y, y, 0.06)
  camera.position.set(-x + sx, look.y + 22 + d * Math.sin(PITCH) + sy, z - d * Math.cos(PITCH)); camera.lookAt(-x + sx, look.y + 42 + sy, z); camera.updateMatrixWorld()
  world.light(x, z)
}

// ── Images ──
const hud = new Hud({ W, H, S, job, icons, minimap, camera, champs, height, hidden })
const out = document.createElement('canvas'); out.width = W; out.height = H
const g = out.getContext('2d'), times = frameTimes(S.segs, FPS, [final - 0.1, final + 0.45, 0.4])
let clock = times[0]
const only = setup.frames ? new Set(setup.frames.map((f) => Math.round(f * (times.length - 1)))) : null
await fetch('/start', { method: 'POST', body: JSON.stringify({ fps: FPS, frames: only ? only.size : times.length, size: `${W}x${H}` }) })
for (let i = 0; i < times.length; i++) {
  const t = times[i]
  // Les moments coupés sont joués sans être dessinés : chacun reprend là où il en est.
  while (clock < t - 1.5 / FPS) { clock += 1 / FPS; look(clock); step(clock, 1 / FPS); hud.tick(clock) }
  look(t); step(t, i ? Math.max(t - clock, 1e-4) : 1 / FPS); hud.tick(t); clock = t
  if (only && !only.has(i)) continue
  draw(); g.drawImage(renderer.domElement, 0, 0); hud.draw(t, i / FPS, (times.length - i) / FPS); g.drawImage(hud.canvas, 0, 0)
  const blob = await new Promise((done) => out.toBlob(done, 'image/jpeg', 0.94))
  const r = await fetch('/frame', { method: 'POST', body: blob })
  if (!r.ok) throw new Error('image refusée')
}
await fetch('/done', { method: 'POST' })
