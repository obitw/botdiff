// Effets visuels : lueurs, traînées, projectiles, entailles. Chacun vit de t0 à t0+d.
import * as THREE from 'three'

const canvas = (w, h, draw) => {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'))
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t
}
const radial = (stops, r0 = 0) => canvas(128, 128, (g) => { const a = g.createRadialGradient(64, 64, r0, 64, 64, 63); for (const [k, v] of stops) a.addColorStop(k, `rgba(255,255,255,${v})`); g.fillStyle = a; g.fillRect(0, 0, 128, 128) })
const GLOW = radial([[0, 1], [0.2, 0.75], [0.5, 0.2], [1, 0]])
const RING = radial([[0, 0], [0.7, 0.35], [0.88, 1], [1, 0]], 35)
const STREAK = canvas(512, 64, (g) => { for (let y = 0; y < 64; y++) { const v = (1 - Math.abs(y - 31.5) / 32) ** 2.6, a = g.createLinearGradient(0, 0, 512, 0); a.addColorStop(0, 'rgba(255,255,255,0)'); a.addColorStop(0.6, `rgba(255,255,255,${v * 0.8})`); a.addColorStop(0.93, `rgba(255,255,255,${v})`); a.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = a; g.fillRect(0, y, 512, 1) } })
const ARC = canvas(512, 512, (g) => { for (let i = 0; i < 220; i++) { const k = i / 220; g.strokeStyle = `rgba(255,255,255,${k ** 1.7 * 0.16})`; for (let j = 0; j < 9; j++) { g.lineWidth = 2 + k * 6; g.beginPath(); g.arc(256, 256, 238 - j * 7 * k - (1 - k) * 18, -2.34 + k * 2.5, -2.26 + k * 2.5); g.stroke() } } })
const STAR = canvas(128, 128, (g) => { g.translate(64, 64); for (const [l, wd, r] of [[62, 5, 0], [34, 4, Math.PI / 4]]) for (let i = 0; i < 4; i++) { g.save(); g.rotate((i * Math.PI) / 2 + r); const a = g.createLinearGradient(0, 0, l, 0); a.addColorStop(0, '#fff'); a.addColorStop(1, 'rgba(255,255,255,0)'); g.fillStyle = a; g.beginPath(); g.moveTo(0, -wd); g.lineTo(l, 0); g.lineTo(0, wd); g.fill(); g.restore() } })

export class Effects {
  constructor(scene, camera, at) {
    this.scene = scene; this.camera = camera; this.at = at; this.list = []; this.seed = 7
  }
  random() { this.seed = (this.seed * 16807) % 2147483647; return this.seed / 2147483647 }
  add(t0, d, obj, up) { obj.visible = false; obj.renderOrder = 5; this.scene.add(obj); this.list.push({ t0, d, obj, up }) }
  update(t) { for (const f of this.list) { const k = (t - f.t0) / f.d, on = k >= 0 && k < 1; f.obj.visible = on; if (on) f.up(k, f.obj) } }

  sprite(map, color) { return new THREE.Sprite(new THREE.SpriteMaterial({ map, color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending })) }
  plane(map, color) { return new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.MeshBasicMaterial({ map, color, transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending })) }
  halo(color) { const m = this.plane(RING, color); m.rotation.x = -Math.PI / 2; m.renderOrder = 4; this.scene.add(m); return m }

  flash(t, p, color, size, d = 0.22) { this.add(t, d, this.sprite(GLOW, color), (k, o) => { o.position.copy(p); o.scale.setScalar(size * (0.5 + k * 0.8)); o.material.opacity = (1 - k) ** 1.5 }) }
  spark(t, p, color, size, d = 0.2) { this.add(t, d, this.sprite(STAR, color), (k, o) => { o.position.copy(p); o.scale.setScalar(size * (0.4 + k)); o.material.rotation = (t * 7) % 6; o.material.opacity = 1 - k * k }) }
  bits(t, p, color, n = 9, speed = 420, d = 0.45) {
    for (let i = 0; i < n; i++) {
      const a = this.random() * 6.28, r = speed * (0.4 + this.random() * 0.6), v = new THREE.Vector3(Math.cos(a) * r, speed * (0.1 + this.random() * 0.7), Math.sin(a) * r), s = 8 + this.random() * 16
      this.add(t + this.random() * 0.03, d * (0.6 + this.random() * 0.5), this.sprite(GLOW, color), (k, o) => { const T = k * d; o.position.copy(p).addScaledVector(v, T); o.position.y -= 700 * T * T; o.scale.setScalar(s * (1 - k * 0.7)); o.material.opacity = 1 - k })
    }
  }
  ring(t, p, color, size, d = 0.45) { const m = this.plane(RING, color); m.rotation.x = -Math.PI / 2; this.add(t, d, m, (k, o) => { o.position.set(p.x, p.y, p.z); o.scale.setScalar(size * (0.25 + 0.75 * Math.sqrt(k))); o.material.opacity = (1 - k) * 0.8 }) }
  /** Oriente un plan le long de a→b, face à la caméra. */
  align(o, a, b) { const d = b.clone().sub(a).normalize(), n = this.camera.position.clone().sub(a).normalize(), y = new THREE.Vector3().crossVectors(n, d).normalize(); o.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(d, y, new THREE.Vector3().crossVectors(d, y))) }
  line(t, a, b, color, width, d = 0.35) {
    const mid = a.clone().add(b).multiplyScalar(0.5), l = a.distanceTo(b) * 1.25
    for (const [w, c] of [[width, color], [width * 0.35, 0xffffff]]) this.add(t, d, this.plane(STREAK, c), (k, o) => { this.align(o, a, b); o.position.copy(mid); o.scale.set(l, w * (1 - k * 0.8), 1); o.material.opacity = (1 - k) ** 1.3 })
  }
  slash(t, a, b, flip, color, size) {
    const yaw = Math.atan2(b.x - a.x, b.z - a.z)
    for (const [c, s, op] of [[color, size, 0.45], [0xffffff, size * 0.93, 0.22]]) this.add(t - 0.05, 0.26, this.plane(ARC, c), (k, o) => {
      o.position.set(a.x, a.y, a.z); o.rotation.set(-Math.PI / 2 + (flip ? 0.32 : -0.28), yaw, (flip ? -1 : 1) * (-1.1 + k * 1.7) + 0.16, 'YXZ')
      o.scale.set((flip ? -s : s) * 1.1, s * 1.1, 1); o.material.opacity = op * (k < 0.25 ? k * 4 : (1 - k) / 0.75)
    })
  }
  /** Projectile de `from` à `to` (positions relues à chaque image) avec sa traînée. */
  bolt(t0, t1, from, to, color, size, arrow) {
    const o = new THREE.Group()
    if (arrow) { for (const [c, w, h] of [[color, 200, 44], [0xffffff, 170, 15]]) { const m = this.plane(STREAK, c); m.scale.set(w, h, 1); o.add(m) } } else { const a = this.sprite(GLOW, color), b = this.sprite(GLOW, 0xffffff); a.scale.setScalar(size); b.scale.setScalar(size * 0.42); o.add(a, b) }
    this.add(t0, t1 - t0, o, (k, m) => { const a = from(t0), b = to(t0 + (t1 - t0) * k); m.position.lerpVectors(a, b, k); if (arrow) this.align(m, a, b) })
    if (!arrow) for (let i = 0; i < 9; i++) { const k0 = i / 9, tt = t0 + (t1 - t0) * k0; this.add(tt, 0.26, this.sprite(GLOW, color), (k, m) => { m.position.lerpVectors(from(t0), to(tt), k0); m.scale.setScalar(size * 0.42 * (1 - k)); m.material.opacity = (1 - k) * 0.5 }) }
  }
}
