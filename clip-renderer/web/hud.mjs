// Interface dessinée par-dessus la 3D : barres de vie, dégâts, score, kills, minimap, annonces.
import * as THREE from 'three'
import { positionAt, healthAt, clamp } from './director.mjs'

const BLUE = 100
const KINDS = { 2: 'DOUBLE KILL', 3: 'TRIPLE KILL', 4: 'QUADRA KILL', 5: 'PENTA KILL' }

export class Hud {
  constructor(o) {
    Object.assign(this, o)
    this.canvas = document.createElement('canvas'); this.canvas.width = this.W; this.canvas.height = this.H
    this.g = this.canvas.getContext('2d'); this.k = this.W / 1280; this.ghost = {}
  }

  /** Suit la vie perdue récemment (la partie blanche des barres). */
  tick(t) { for (const id of this.S.cast) { const hp = healthAt(this.S, id, t); this.ghost[id] = Math.max(hp, (this.ghost[id] ?? hp) - this.S.hp[id].max * 0.022) } }

  text(s, x, y, size, color, { font = 'B', align = 'center', stroke = 3, dark = 'rgba(0,0,0,.85)' } = {}) {
    const g = this.g
    g.font = `${size}px ${font}`; g.textAlign = align; g.textBaseline = 'middle'; g.lineJoin = 'round'
    if (stroke) { g.lineWidth = stroke; g.strokeStyle = dark; g.strokeText(s, x, y) }
    g.fillStyle = color; g.fillText(s, x, y)
  }
  screen(v) { const p = v.clone().project(this.camera); return [((p.x + 1) / 2) * 1280, ((1 - p.y) / 2) * 720] }
  ground(x, z, h) { return this.screen(new THREE.Vector3(-x, this.height(x, z) + h, z)) }
  color(id) { return id === this.S.hero ? 'me' : this.job.players[id].team === this.job.players[this.S.hero].team ? 'ally' : 'enemy' }

  bar(id, t) {
    const g = this.g, hp = healthAt(this.S, id, t), max = this.S.hp[id].max
    if (hp <= 0 || this.hidden(id, t)) return
    const v = this.champs[id].o.position.clone(); v.y += this.champs[id].top
    const [x, y] = this.screen(v)
    if (x < -80 || x > 1360 || y < -20 || y > 740) return
    const w = 104, h = 11, X = Math.round(x - w / 2 + 10), Y = Math.round(y - 20)
    g.fillStyle = 'rgba(8,12,14,.92)'; g.fillRect(X - 24, Y - 3, w + 27, h + 10); g.strokeStyle = 'rgba(120,130,120,.55)'; g.lineWidth = 1; g.strokeRect(X - 24.5, Y - 3.5, w + 28, h + 11)
    g.fillStyle = '#101a1c'; g.fillRect(X, Y, w, h); g.fillStyle = '#f3e9dc'; g.fillRect(X, Y, (w * this.ghost[id]) / max, h)
    const [a, b] = { me: ['#7ff07a', '#2f9e3a'], ally: ['#6cc6ff', '#2272b8'], enemy: ['#ff7a66', '#b3261e'] }[this.color(id)]
    const G = g.createLinearGradient(0, Y, 0, Y + h); G.addColorStop(0, a); G.addColorStop(1, b); g.fillStyle = G; g.fillRect(X, Y, (w * hp) / max, h)
    g.fillStyle = 'rgba(0,0,0,.6)'
    for (let k = 100; k < hp; k += 100) { const big = k % 1000 === 0; g.fillRect(X + (w * k) / max, Y, big ? 2 : 1, big ? h : h * 0.5) }
    g.fillStyle = '#3a76d8'; g.fillRect(X, Y + h + 1.5, w * 0.6, 3.5)
    this.text(this.job.players[id].lvl, X - 12.5, Y + h / 2 + 2, 15, '#fff', { stroke: 0 })
  }

  damage(t) {
    const g = this.g
    this.S.hits.forEach((h, i) => {
      const k = (t - h.t) / 0.8
      if (k < 0 || k > 1) return
      const p = positionAt(this.S.paths[h.target], h.t), [x, y] = this.ground(p[0], p[1], 150)
      h.dmg.forEach((v, j) => {
        if (v < 40) return
        const s = (15 + Math.min(v, 900) / 38) * (k < 0.12 ? 1.35 - k * 2.9 : 1)
        g.globalAlpha = k < 0.65 ? 1 : (1 - k) / 0.35
        this.text(Math.round(v), x + (((i * 3 + j) * 37) % 84) - 42, y - 20 - j * 13 - k * 62, s, ['#ff9d3b', '#c98bff', '#fff'][j])
      })
      g.globalAlpha = 1
    })
  }

  feed(t) {
    const g = this.g, P = this.job.players
    this.job.kills.filter((k) => k.k && k.t <= t && k.t > t - 6 && k.t > this.S.t0).slice(-5).forEach((k, i) => {
      const a = clamp((t - k.t) / 0.18), x = 1116 + (1 - a) * 170, y = 64 + i * 48, me = k.k === this.S.hero
      g.globalAlpha = t > k.t + 5.4 ? clamp((k.t + 6 - t) / 0.6) : 1
      g.fillStyle = me ? 'rgba(64,48,10,.88)' : 'rgba(8,14,18,.82)'; g.fillRect(x, y, 150, 42)
      g.strokeStyle = me ? '#f1c24b' : P[k.k].team === P[this.S.hero].team ? '#3f8fd0' : '#b8433a'; g.lineWidth = me ? 2 : 1.2; g.strokeRect(x + 0.5, y + 0.5, 149, 41)
      g.drawImage(this.icons[P[k.k].champ], x + 4, y + 4, 34, 34); g.drawImage(this.icons[P[k.v].champ], x + 112, y + 4, 34, 34)
      g.save(); g.translate(x + 75, y + 21); g.fillStyle = '#e9dfc7'
      for (const s of [-1, 1]) { g.save(); g.rotate(s * 0.8); g.fillRect(-1.6, -14, 3.2, 24); g.fillRect(-6, 6, 12, 2.6); g.restore() }
      g.restore(); g.globalAlpha = 1
    })
  }

  map(t) {
    const g = this.g, M = 186, mx = 1280 - M - 10, my = 720 - M - 10, at = (x, z) => [mx + (x / 14870) * M, my + M - (z / 14980) * M]
    g.fillStyle = 'rgba(6,12,14,.9)'; g.fillRect(mx - 3, my - 3, M + 6, M + 6); g.drawImage(this.minimap, mx, my, M, M); g.strokeStyle = '#7a6236'; g.lineWidth = 2; g.strokeRect(mx - 3, my - 3, M + 6, M + 6)
    for (const id of [...this.S.cast].sort((a) => (a === this.S.hero ? 1 : -1))) {
      if (healthAt(this.S, id, t) <= 0) continue
      const [x, y] = at(...positionAt(this.S.paths[id], t)), R = id === this.S.hero ? 10 : 8
      g.save(); g.beginPath(); g.arc(x, y, R, 0, 7); g.clip(); g.drawImage(this.icons[this.job.players[id].champ], x - R, y - R, R * 2, R * 2); g.restore()
      g.strokeStyle = { me: '#ffe07a', ally: '#5ab8ff', enemy: '#ff5a4a' }[this.color(id)]; g.lineWidth = 1.8; g.beginPath(); g.arc(x, y, R, 0, 7); g.stroke()
    }
  }

  announce(t) {
    const g = this.g, n = this.S.sequence.findLastIndex((s) => t >= s)
    if (n < 1) return
    const big = n === this.S.sequence.length - 1, k = t - this.S.sequence[n], end = big ? 9 : 0.78
    if (k > end) return
    const name = KINDS[Math.min(n + 1, 5)], z = k < 0.14 ? 1.9 - (k / 0.14) * 0.9 : 1 + 0.015 * Math.sin(k * 5), wide = clamp(k / 0.3) * 260
    g.save(); g.globalAlpha = clamp(k / 0.08) * (big ? 1 : clamp((end - k) / 0.15)); g.translate(640, 150)
    const B = g.createLinearGradient(-360, 0, 360, 0); B.addColorStop(0, 'rgba(0,0,0,0)'); B.addColorStop(0.5, big ? 'rgba(60,36,0,.72)' : 'rgba(4,14,20,.62)'); B.addColorStop(1, 'rgba(0,0,0,0)')
    g.fillStyle = B; g.fillRect(-360, -46, 720, 92); g.fillStyle = big ? '#ffcf55' : '#8fdcff'; g.fillRect(-wide, -47, wide * 2, 1.6); g.fillRect(-wide, 45, wide * 2, 1.6)
    g.scale(z, z); g.shadowColor = big ? '#ff9d1e' : '#38b6ff'; g.shadowBlur = 26
    const G = g.createLinearGradient(0, -34, 0, 34); G.addColorStop(0, big ? '#fff6cf' : '#fff'); G.addColorStop(1, big ? '#ffb52e' : '#9fe0ff')
    this.text(name, 0, 2, big ? 78 : 58, G, { font: 'X', stroke: 6 }); g.restore()
  }

  draw(t, since, left) {
    const g = this.g, { S, job } = this, P = job.players
    g.setTransform(1, 0, 0, 1, 0, 0); g.clearRect(0, 0, this.W, this.H); g.scale(this.k, this.k)
    // Bords assombris : le regard reste sur le combat
    this.shade ??= (() => { const a = g.createRadialGradient(640, 350, 330, 640, 350, 800); a.addColorStop(0, 'rgba(2,8,14,0)'); a.addColorStop(1, 'rgba(2,8,14,.5)'); return a })()
    g.fillStyle = this.shade; g.fillRect(0, 0, 1280, 720)
    const order = S.cast.filter((id) => id !== S.hero).sort((a, b) => this.champs[b].o.position.z - this.champs[a].o.position.z)
    for (const id of order) this.bar(id, t)
    this.bar(S.hero, t); this.damage(t)
    for (const k of job.kills) if (k.k === S.hero && k.g && t >= k.t && t < k.t + 1.3) { const p = (t - k.t) / 1.3, [x, y] = this.ground(k.x, k.z, 60); g.globalAlpha = p < 0.7 ? 1 : (1 - p) / 0.3; this.text('+' + k.g, x + 34, y + 18 - p * 34, 23, '#ffd75a'); g.globalAlpha = 1 }
    // Score et chrono
    const [blue, red] = [true, false].map((b) => job.kills.filter((k) => k.t <= t && k.k && (P[k.k].team === BLUE) === b).length)
    g.fillStyle = 'rgba(6,14,18,.82)'; g.beginPath(); g.moveTo(490, 0); g.lineTo(790, 0); g.lineTo(762, 44); g.lineTo(518, 44); g.fill(); g.fillStyle = '#b08d48'; g.fillRect(518, 43, 244, 1.5)
    this.text(blue, 556, 22, 30, '#6cc6ff', { stroke: 0 }); this.text(red, 724, 22, 30, '#ff7a66', { stroke: 0 }); this.text(`${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`, 640, 22, 24, '#e9dfc7', { stroke: 0 })
    this.feed(t); this.map(t); this.announce(t)
    // Joueur
    const a = clamp(since / 0.5), kills = job.kills.filter((k) => k.k === S.hero && k.t <= t).length, deaths = job.kills.filter((k) => k.v === S.hero && k.t <= t).length
    g.save(); g.translate(-((1 - a) ** 2) * 340, 0); g.fillStyle = 'rgba(6,14,18,.85)'; g.fillRect(16, 634, 300, 70); g.fillStyle = '#f1c24b'; g.fillRect(16, 634, 4, 70); g.drawImage(this.icons[P[S.hero].champ], 28, 642, 54, 54)
    this.text(job.labels.player, 94, 656, 25, '#fff', { align: 'left', stroke: 0 }); this.text(job.labels.score.replace('{kills}', kills).replace('{deaths}', deaths), 94, 682, 16, '#c9bf9f', { align: 'left', stroke: 0 }); g.restore()
    this.text('BOTDIFF', 22, 24, 24, 'rgba(255,255,255,.85)', { align: 'left', font: 'X', dark: 'rgba(0,0,0,.5)' }); this.text(job.labels.note, 22, 46, 14, 'rgba(255,255,255,.7)', { align: 'left', stroke: 2, dark: 'rgba(0,0,0,.5)' })
    if (left < 0.35) { g.fillStyle = `rgba(0,0,0,${clamp(1 - left / 0.33)})`; g.fillRect(0, 0, 1280, 720) }
  }
}
