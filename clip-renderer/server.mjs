// Service de clips : POST /render (données d'un multi-kill, voir clips.py) → vidéo MP4.
// Un seul rendu à la fois. Joignable seulement par le bot, sur le réseau Docker.
import http from 'node:http'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { Assets, layerOf } from './assets.mjs'
import { direct } from './web/director.mjs'
import { buildingsAround } from './web/buildings.mjs'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const PORT = Number(process.env.PORT ?? 8080)
const CACHE = process.env.CLIPS_CACHE ?? '/cache'
const TIMEOUT = Number(process.env.CLIPS_TIMEOUT_S ?? 2400) * 1000
const FIREFOX = process.env.FIREFOX ?? 'firefox-esr'
const MAX_BODY = 4e6
const TYPES = { '.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.png': 'image/png', '.ttf': 'font/ttf' }
const PREFS = { 'webgl.force-enabled': true, 'browser.shell.checkDefaultBrowser': false, 'datareporting.policy.dataSubmissionEnabled': false, 'toolkit.telemetry.reportingpolicy.firstRun': false, 'app.update.enabled': false, 'dom.max_script_run_time': 0, 'browser.cache.disk.enable': false }
const log = (...a) => console.log(new Date().toISOString().slice(11, 19), ...a)

const read = (req, max) => new Promise((ok, ko) => { const c = []; let n = 0; req.on('data', (d) => { n += d.length; if (n > max) { ko(new Error('requête trop grosse')); req.destroy() } else c.push(d) }).on('end', () => ok(Buffer.concat(c))).on('error', ko) })

export function check(job) {
  const ids = Object.keys(job.players ?? {})
  const known = (id) => ids.includes(String(id))
  if (!known(job.hero) || !Array.isArray(job.kills) || !job.sequence?.length) throw new Error('données incomplètes')
  if (job.fallen && !(Array.isArray(job.fallen) && job.fallen.every((f) => [f.t, f.x, f.z].every(Number.isFinite)))) throw new Error('bâtiments invalides')
  // Le nom d'un champion devient un nom de fichier et une adresse : lettres et chiffres seulement.
  for (const p of Object.values(job.players)) if (!/^[A-Za-z0-9]{2,30}$/.test(p.champ)) throw new Error('champion invalide')
  for (const i of job.sequence) if (job.kills[i]?.k !== job.hero) throw new Error('séquence invalide')
  for (const k of job.kills) if (!known(k.v) || (k.k && !known(k.k)) || ![k.t, k.x, k.z].every(Number.isFinite)) throw new Error('kill invalide')
  for (const m of job.kills.flatMap((k) => k.received ?? [])) if (m.p && !known(m.p)) throw new Error('coup invalide')
}

async function render(job, { frames, quality } = {}) {
  check(job)
  const assets = new Assets(CACHE)
  await assets.open()
  const all = await assets.champions()
  const champs = [...new Set(Object.values(job.players).map((p) => p.champ))]
  for (const c of champs) if (!all[c.toLowerCase()]) throw new Error(`champion inconnu : ${c}`)
  const seq = job.sequence.map((i) => job.kills[i])
  const center = [seq.reduce((s, k) => s + k.x, 0) / seq.length, seq.reduce((s, k) => s + k.z, 0) / seq.length]
  const beast = seq.flatMap((k) => k.received).find((h) => !h.p && /^sru_dragon(_[a-z]+)?/.test(h.name))
  const ranges = Object.fromEntries(champs.map((c) => [c, all[c.toLowerCase()].range]))
  // Le modèle 3D n'est utile que pour ceux qui sont à l'image ; les autres n'ont besoin que de leur icône.
  const scene = direct(job, { ranges })
  const seen = new Set(scene.cast.map((id) => job.players[id].champ))
  const standing = job.fallen ? buildingsAround(center, seq[0].t, job.fallen, job.players[job.hero].team) : []
  const [files, terrain, dragon, buildings] = await Promise.all([
    Promise.all(champs.map(async (c) => [c, await assets.champion(all[c.toLowerCase()], seen.has(c))])),
    assets.terrain(center, layerOf(job.dragons ?? [])),
    beast ? assets.dragon(beast.name.match(/^sru_dragon(_[a-z]+)?/)[0]) : null,
    assets.buildings(standing),
    assets.file('https://raw.communitydragon.org/latest/game/assets/maps/info/map11/2dlevelminimap.png', 'minimap.png'),
  ])
  const vfx = await assets.effects(scene, job.players, files).catch((e) => { console.error('Effets du jeu indisponibles :', e.message); return null })
  for (const [, f] of files) delete f.sources
  const setup = { job, files: Object.fromEntries(files), terrain: terrain.pieces, dragon, frames, quality, ranges, vfx, buildings }
  return film(setup, terrain.data, assets.dir)
}

/** Ouvre la page de rendu dans un Firefox jetable et encode les images reçues. */
async function film(setup, terrain, cache) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'clip-'))
  const roots = { web: path.join(HERE, 'web'), three: path.join(HERE, 'node_modules/three'), cache }
  const video = path.join(dir, 'clip.mp4'), shots = []
  let ffmpeg, encoded, browser, timer
  try {
    const page = await new Promise((resolve, reject) => {
      const server = http.createServer(async (req, res) => {
        const end = (code = 200, body = '') => { res.writeHead(code); res.end(body) }
        try {
          if (req.method === 'GET') {
            if (req.url === '/setup') return end(200, JSON.stringify(setup))
            if (req.url === '/terrain.bin') return end(200, terrain)
            const [, root, ...rest] = decodeURIComponent(new URL(req.url, 'http://x').pathname).split('/')
            const file = roots[root] && path.join(roots[root], ...rest)
            if (!file?.startsWith(roots[root] + path.sep) || !fs.existsSync(file)) return end(404)
            res.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] ?? 'application/octet-stream' })
            return fs.createReadStream(file).pipe(res)
          }
          const body = await read(req, 5e6)
          if (req.url === '/start') {
            const s = JSON.parse(body)
            log(`Rendu : ${s.frames} images en ${s.size}`)
            if (!setup.frames) {
              // Toute la vidéo tient dans la limite de Discord (10 Mo), même si l'image est très chargée.
              const rate = Math.min(4500, Math.floor(64000 / (s.frames / s.fps)))
              ffmpeg = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(s.fps), '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '20', '-maxrate', `${rate}k`, '-bufsize', `${rate}k`, '-pix_fmt', 'yuv420p', '-movflags', '+faststart', video], { stdio: ['pipe', 'inherit', 'inherit'] })
              ffmpeg.stdin.on('error', () => {})
              encoded = new Promise((ok, ko) => ffmpeg.on('error', ko).on('close', (c) => (c ? ko(new Error(`ffmpeg : code ${c}`)) : ok())))
              encoded.catch(() => {})
            }
          } else if (req.url === '/frame') {
            if (setup.frames) shots.push(body)
            else if (!ffmpeg.stdin.write(body)) await new Promise((ok) => ffmpeg.stdin.once('drain', ok))
          } else if (req.url === '/done') resolve(server)
          else if (req.url === '/fail') reject(Object.assign(new Error(body.toString().slice(0, 600)), { server }))
          end()
        } catch (e) { end(500); reject(Object.assign(e, { server })) }
      }).listen(0, '127.0.0.1', () => {
        const profile = path.join(dir, 'profile')
        fs.mkdirSync(profile)
        fs.writeFileSync(path.join(profile, 'user.js'), Object.entries(PREFS).map(([k, v]) => `user_pref(${JSON.stringify(k)}, ${JSON.stringify(v)});`).join('\n'))
        browser = spawn(FIREFOX, ['--headless', '--no-remote', '--profile', profile, `http://127.0.0.1:${server.address().port}/web/page.html`], { stdio: 'ignore', detached: true, env: { ...process.env, HOME: dir } })
        browser.on('error', (e) => reject(Object.assign(e, { server }))).on('exit', () => reject(Object.assign(new Error('Firefox s’est arrêté'), { server })))
        timer = setTimeout(() => reject(Object.assign(new Error('rendu trop long'), { server })), TIMEOUT)
      })
    }).catch((e) => { e.server?.close(); throw e })
    page.close()
    if (setup.frames) return shots
    ffmpeg.stdin.end()
    await encoded
    return fs.readFileSync(video)
  } finally {
    clearTimeout(timer)
    if (browser?.pid) try { process.kill(-browser.pid, 'SIGKILL') } catch { /* déjà arrêté */ }
    ffmpeg?.stdin.destroy()
    await new Promise((ok) => setTimeout(ok, 300))
    fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5 })
  }
}

let queue = Promise.resolve()
export const enqueue = (job, options) => { const r = queue.then(() => render(job, options)); queue = r.catch(() => {}); return r }

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const server = http.createServer(async (req, res) => {
    if (req.method !== 'POST' || req.url !== '/render') { res.writeHead(req.url === '/health' ? 200 : 404); return res.end() }
    const started = Date.now()
    try {
      const mp4 = await enqueue(JSON.parse(await read(req, MAX_BODY)))
      log(`Clip prêt : ${(mp4.length / 1e6).toFixed(1)} Mo en ${Math.round((Date.now() - started) / 1000)} s`)
      res.writeHead(200, { 'Content-Type': 'video/mp4', 'Content-Length': mp4.length }); res.end(mp4)
    } catch (e) {
      console.error('Clip impossible :', e.message)
      res.writeHead(500, { 'Content-Type': 'text/plain; charset=utf-8' }); res.end(e.message)
    }
  })
  server.requestTimeout = 0; server.headersTimeout = 60000; server.timeout = 0
  server.listen(PORT, () => log(`Service de clips prêt (port ${PORT})`))
}
