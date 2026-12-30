// Téléchargement et cache des fichiers du jeu, et découpe du terrain autour du combat.
import fs from 'node:fs'
import path from 'node:path'
import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import { Spellbook, plan, hash } from './spells.mjs'
import { flat } from './web/vfx-names.mjs'

const run = promisify(execFile)
const GAME = 'https://raw.communitydragon.org/latest/game/'
const MODELS = 'https://cdn.modelviewer.lol/lol/models/'
const DDRAGON = 'https://ddragon.leagueoflegends.com/'
const MAP = 'data/maps/mapgeometry/map11/base_srx'
const MARGIN = 2700 // terrain gardé autour du combat

// Couche du terrain selon l'élément du 3e dragon (la carte change à ce moment-là).
const LAYERS = { FIRE_DRAGON: 2, EARTH_DRAGON: 4, WATER_DRAGON: 8, AIR_DRAGON: 16, HEXTECH_DRAGON: 32, CHEMTECH_DRAGON: 64 }
export const layerOf = (dragons) => (dragons.length >= 3 ? LAYERS[dragons[2]] ?? 1 : 1)

export class Assets {
  constructor(root) { this.root = root; this.dir = null }

  async json(url) {
    const r = await fetch(url, { signal: AbortSignal.timeout(60000) })
    if (!r.ok) throw new Error(`${r.status} ${url}`)
    return r.json()
  }

  /** Un dossier de cache par version du jeu ; les anciens sont effacés. */
  async open() {
    this.version = (await this.json(DDRAGON + 'api/versions.json'))[0]
    this.dir = path.join(this.root, this.version)
    fs.mkdirSync(this.dir, { recursive: true })
    for (const d of fs.readdirSync(this.root)) if (/^\d+\.\d+\.\d+$/.test(d) && d !== this.version) fs.rmSync(path.join(this.root, d), { recursive: true, force: true })
  }

  async file(url, name) {
    const dest = path.join(this.dir, name)
    if (fs.existsSync(dest)) return dest
    fs.mkdirSync(path.dirname(dest), { recursive: true })
    for (let attempt = 1; ; attempt++) {
      try {
        const r = await fetch(url, { signal: AbortSignal.timeout(180000) })
        if (!r.ok) throw Object.assign(new Error(`${r.status} ${url}`), { missing: r.status === 404 })
        const tmp = `${dest}.${process.pid}.tmp`
        fs.writeFileSync(tmp, Buffer.from(await r.arrayBuffer()))
        fs.renameSync(tmp, dest)
        return dest
      } catch (e) {
        if (e.missing || attempt === 3) throw e
      }
    }
  }

  async champions() {
    const f = await this.file(`${DDRAGON}cdn/${this.version}/data/en_US/champion.json`, 'champion.json')
    const all = Object.values(JSON.parse(fs.readFileSync(f)).data)
    // Match-V5 écrit « FiddleSticks », Data Dragon « Fiddlesticks » : comparés en minuscules.
    return Object.fromEntries(all.map((c) => [c.id.toLowerCase(), { id: c.id, key: c.key, range: c.stats.attackrange }]))
  }

  async champion(c, visible) {
    const a = c.id.toLowerCase()
    const [model, icon, bin, record, motions] = await Promise.all([
      visible ? this.file(`${MODELS}${a}/${c.key}000/model.glb`, `${a}.glb`) : null,
      this.file(`${DDRAGON}cdn/${this.version}/img/champion/${c.id}.png`, `${a}.png`),
      visible ? this.file(`${GAME}data/characters/${a}/skins/skin0.bin.json`, `${a}.bin.json`).catch(() => null) : null,
      visible ? this.file(`${GAME}data/characters/${a}/${a}.bin.json`, `${a}.spells.json`).catch(() => null) : null,
      visible ? this.file(`${GAME}data/characters/${a}/animations/skin0.bin.json`, `${a}.anm.json`).catch(() => null) : null,
    ])
    const shared = visible && bin ? await this.shared(a, bin).catch(() => null) : null
    const text = bin ? fs.readFileSync(bin, 'utf8') : ''
    return {
      model: model && path.basename(model), icon: path.basename(icon),
      hide: (text.match(/"initialSubmeshToHide": *"([^"]*)"/)?.[1] ?? '').split(/[\s,]+/).filter(Boolean),
      scale: +(text.match(/"skinScale": *([\d.]+)/)?.[1] ?? 1),
      sources: { model, bin, record, motions, shared },
    }
  }

  /** Effets communs à plusieurs apparences : un fichier de 15 Mo, dont on ne garde que ceux de l'apparence de base. */
  async shared(a, bin) {
    const dest = path.join(this.dir, `${a}.fx.json`)
    if (fs.existsSync(dest)) return dest
    const resolver = Object.values(JSON.parse(fs.readFileSync(bin, 'utf8'))).find((v) => v?.__type === 'ResourceResolver')
    const wanted = new Set(Object.values(resolver?.resourceMap ?? {}).flatMap((p) => [String(p).toLowerCase(), hash(String(p))]))
    const all = await this.json(`${GAME}data/characters/${a}/${a}_multi.bin.json`)
    const kept = Object.entries(all).filter(([k, v]) => v?.__type === 'VfxSystemDefinitionData' && [k, v.particlePath, v.objectPath].some((p) => p && wanted.has(p.toLowerCase())))
    const tmp = `${dest}.${process.pid}.tmp`
    fs.writeFileSync(tmp, JSON.stringify(Object.fromEntries(kept))); fs.renameSync(tmp, dest)
    return dest
  }

  /** Vrais effets des sorts joués dans la scène, avec leurs textures et leurs formes. Un fichier absent est ignoré. */
  async effects(scene, players, champions) {
    const books = {}, clips = {}, json = (f) => (f ? JSON.parse(fs.readFileSync(f, 'utf8')) : {})
    for (const [name, c] of champions) {
      if (!c.sources?.bin || !c.sources.model) continue
      books[name] = new Spellbook({ ...json(c.sources.shared), ...json(c.sources.bin) }, json(c.sources.record), json(c.sources.motions))
      clips[name] = animationNames(c.sources.model)
    }
    const p = plan(scene, players, books, clips), jobs = [...p.textures, ...p.meshes], missing = new Set()
    await Promise.all(Array.from({ length: 16 }, async () => {
      for (let f = jobs.pop(); f; f = jobs.pop()) {
        const url = GAME + f.toLowerCase().replace(/\.(tex|dds)$/, '.png')
        await this.file(url, `vfx/${flat(f)}`).catch(() => missing.add(f))
      }
    }))
    if (missing.size) console.error(`Effets : ${missing.size} fichiers introuvables`)
    return { ...p, textures: p.textures.filter((f) => !missing.has(f)), meshes: p.meshes.filter((f) => !missing.has(f)) }
  }

  /** Modèle du dragon présent au combat, ou null s'il n'est pas disponible. */
  async dragon(type) {
    try {
      const bin = await this.file(`${GAME}data/characters/${type}/skins/skin0.bin.json`, `${type}.bin.json`)
      const text = fs.readFileSync(bin, 'utf8')
      const of = (k) => text.match(new RegExp(`"${k}": *"([^"]+)"`, 'i'))[1].toLowerCase()
      const moves = fs.readFileSync(await this.file(`${GAME}data/characters/${type}/animations/skin0.bin.json`, `${type}.anm.json`), 'utf8')
      const move = (name) => moves.match(new RegExp(`"([^"]+_${name}\\.anm)"`, 'i'))[1].toLowerCase()
      const get = async (p, name) => path.basename(await this.file(GAME + p, name))
      const [mesh, bones, texture, attack, idle] = await Promise.all([
        get(of('simpleSkin'), `${type}.skn`), get(of('skeleton'), `${type}.skl`), get(of('texture').replace(/\.(tex|dds)$/, '.png'), `${type}.png`),
        get(move('flying_attack1'), `${type}_attack.anm`), get(move('flying_run'), `${type}_idle.anm`),
      ])
      return { mesh, bones, texture, attack, idle }
    } catch (e) {
      console.error(`Dragon ${type} indisponible : ${e.message}`)
      return null
    }
  }

  /** Modèle d'un bâtiment (turret, nexus, inhibitor, turretrubble) dans une de ses variantes. */
  async building(kind, skin) {
    const name = `${kind}_${skin}`, bin = await this.file(`${GAME}data/characters/${kind}/skins/skin${skin}.bin.json`, `${name}.bin.json`)
    const m = Object.values(JSON.parse(fs.readFileSync(bin, 'utf8'))).find((v) => v?.__type === 'SkinCharacterDataProperties').skinMeshProperties
    const get = async (p, ext) => path.basename(await this.file(GAME + p.toLowerCase().replace(/\.(tex|dds)$/, '.png'), `b_${path.posix.basename(p.toLowerCase()).replace(/\.\w+$/, '')}.${ext}`))
    const parts = await Promise.all((m.materialOverride ?? []).filter((o) => o.texture && o.submesh).map(async (o) => [o.submesh.toLowerCase(), await get(o.texture, 'png')]))
    return { mesh: await get(m.simpleSkin, 'skn'), texture: await get(m.texture, 'png'), parts: Object.fromEntries(parts), hide: (m.initialSubmeshToHide ?? '').toLowerCase().split(/[\s,]+/).filter(Boolean), scale: m.skinScale ?? 1 }
  }

  /** Bâtiments à dresser autour du combat : [{x, z, team, kind, down, …fichiers}]. */
  async buildings(list) {
    return (await Promise.all(list.map(async (b) => {
      try { return { ...b, model: await this.building(b.kind, b.skin) } } catch (e) { console.error(`Bâtiment ${b.kind} indisponible : ${e.message}`); return null }
    }))).filter(Boolean)
  }

  async terrain(center, layer) {
    const [geo, mat] = await Promise.all([this.file(`${GAME}${MAP}.mapgeo`, 'map.mapgeo'), this.file(`${GAME}${MAP}.materials.bin.json`, 'map.json')])
    const { pieces, textures, data } = bakeTerrain(fs.readFileSync(geo), JSON.parse(fs.readFileSync(mat)), center, layer)
    await Promise.all(textures.map((t) => this.texture(t)))
    return { pieces, data }
  }

  /** Texture du terrain, réduite de moitié : l'original prendrait près d'1 Go de mémoire. */
  async texture(p) {
    const name = `t_${path.posix.basename(p)}`, dest = path.join(this.dir, name)
    if (fs.existsSync(dest)) return
    const full = await this.file(GAME + p, `full_${name}`)
    const tmp = `${dest}.${process.pid}.tmp.png`
    await run('ffmpeg', ['-v', 'error', '-y', '-i', full, '-vf', "scale='max(256,iw/2)':-1", '-frames:v', '1', tmp])
    fs.renameSync(tmp, dest)
    fs.rmSync(full, { force: true })
  }
}

/** Contrôleurs de visibilité : dit quelles pièces existent sur la carte de cet élément. */
export function visibility(materials, layer) {
  const seen = (hash) => {
    const c = hash && materials[`{${hash.toString(16).padStart(8, '0')}}`]
    if (!c) return true
    const parents = (c.Parents ?? []).map((p) => seen(parseInt(p.slice(1, -1), 16)))
    if (parents.length) return c.ParentMode === 3 ? !parents.some(Boolean) : c.ParentMode === 1 ? parents.some(Boolean) : parents.every(Boolean)
    const bits = c['{27639032}']
    return bits === undefined ? c.DefaultVisible !== false : Boolean(bits & layer)
  }
  return (vis, ctrl) => (vis === 1 || Boolean(vis & layer)) && seen(ctrl)
}

/** Noms des animations d'un modèle GLB, lus dans son en-tête. */
function animationNames(file) {
  const fd = fs.openSync(file, 'r')
  try {
    const head = Buffer.alloc(20); fs.readSync(fd, head, 0, 20, 0)
    const body = Buffer.alloc(head.readUInt32LE(12)); fs.readSync(fd, body, 0, body.length, 20)
    return JSON.parse(body).animations.map((a) => a.name)
  } finally { fs.closeSync(fd) }
}

const half = (h) => { const s = h & 0x8000 ? -1 : 1, e = (h >> 10) & 31, f = h & 1023; return s * (e ? 2 ** (e - 15) * (1 + f / 1024) : 2 ** -14 * (f / 1024)) }

/** Lit le terrain du jeu (format mapgeo 18) et n'en garde que la zone du combat. X est inversé, comme dans les modèles. */
export function bakeTerrain(b, materials, center, layer) {
  let o = 4
  const u32 = () => ((o += 4), b.readUInt32LE(o - 4)), i32 = () => ((o += 4), b.readInt32LE(o - 4)), f32 = () => ((o += 4), b.readFloatLE(o - 4)), u8 = () => b[o++], u16 = () => ((o += 2), b.readUInt16LE(o - 2))
  const str = () => { const n = u32(); if (n > 1000) throw new Error('mapgeo illisible'); o += n; return b.toString('utf8', o - n, o) }
  const many = (n, f) => Array.from({ length: n }, f)
  if (b.toString('latin1', 0, 4) !== 'OEGM' || u32() !== 18) throw new Error('version de mapgeo inconnue')
  many(u32(), () => [i32(), str()])
  const SIZE = [4, 8, 12, 16, 4, 4, 4, 4, 8, 8]
  const decl = many(u32(), () => { u32(); const n = u32(), el = []; let off = 0; for (let k = 0; k < 15; k++) { const name = u32(), fmt = u32(); if (k < n) { el.push({ name, fmt, off }); off += SIZE[fmt] } } return { el, stride: off } })
  const buffers = () => many(u32(), () => { u8(); const n = u32(); o += n; return b.subarray(o - n, o) })
  const vb = buffers(), ib = buffers()
  const visible = visibility(materials, layer)
  const pieces = [], textures = new Set(), chunks = []
  let size = 0
  const put = (a) => { const c = Buffer.from(a.buffer, a.byteOffset, a.byteLength), pad = Buffer.alloc((4 - (c.length % 4)) % 4); chunks.push(c, pad); size += c.length + pad.length; return size - c.length - pad.length }
  for (let n = u32(); n > 0; n--) {
    const vc = u32(), nb = u32(), d0 = i32(), vbs = many(nb, i32)
    u32(); const ibuf = ib[i32()], vis = u8(); u32()
    const ctrl = u32(), subs = many(u32(), () => { u32(); const s = { mat: str(), start: u32(), count: u32() }; u32(); u32(); return s })
    u8(); const box = many(6, f32), M = many(16, f32); u8(); u8(); u16()
    str(); many(4, f32); str(); many(4, f32); many(u32(), () => [i32(), str()]); many(4, f32)
    if (box[3] < center[0] - MARGIN || box[0] > center[0] + MARGIN || box[5] < center[1] - MARGIN || box[2] > center[1] + MARGIN) continue
    if (!visible(vis, ctrl) || /Periph_Vista/.test(subs[0]?.mat)) continue
    const pos = new Float32Array(vc * 3), uv = new Float32Array(vc * 2)
    vbs.forEach((id, k) => {
      const d = decl[d0 + k], v = vb[id]
      for (const e of d.el) for (let i = 0; i < vc; i++) {
        const p = i * d.stride + e.off
        if (e.name === 0) { const x = v.readFloatLE(p), y = v.readFloatLE(p + 4), z = v.readFloatLE(p + 8); pos[i * 3] = -(x * M[0] + y * M[4] + z * M[8] + M[12]); pos[i * 3 + 1] = x * M[1] + y * M[5] + z * M[9] + M[13]; pos[i * 3 + 2] = x * M[2] + y * M[6] + z * M[10] + M[14] }
        else if (e.name === 7) { const f = e.fmt === 1; uv[i * 2] = f ? v.readFloatLE(p) : half(v.readUInt16LE(p)); uv[i * 2 + 1] = f ? v.readFloatLE(p + 4) : half(v.readUInt16LE(p + 2)) }
      }
    })
    const P = put(pos), U = put(uv)
    for (const s of subs) {
      const m = materials[s.mat], sam = m?.samplerValues ?? []
      const tex = (sam.find((x) => /Diffuse/i.test(x.TextureName)) ?? sam[0])?.texturePath?.toLowerCase().replace(/\.(tex|dds)$/, '.png')
      if (!tex) continue
      textures.add(tex)
      const idx = new Uint16Array(s.count)
      for (let i = 0; i < s.count; i += 3) { const g = (k) => ibuf.readUInt16LE((s.start + i + k) * 2); idx[i] = g(0); idx[i + 1] = g(2); idx[i + 2] = g(1) }
      pieces.push({ name: s.mat.split('/').pop(), shader: m.techniques?.[0]?.passes?.[0]?.shader?.split('/').pop() ?? '', tex: `t_${path.posix.basename(tex)}`, P, U, vc, I: put(idx), ic: s.count })
    }
  }
  return { pieces, textures: [...textures], data: Buffer.concat(chunks) }
}
