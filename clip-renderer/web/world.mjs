// Décor et personnages : terrain du jeu, lumière, eau, modèles des champions.
import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { loadDragon } from './dragon.mjs'
import { resolveAnimations } from './champion.mjs'
import { PIT } from './director.mjs'

const UNIT = 1 / 0.0085 // échelle des modèles GLB
const BRUSH = new THREE.Color(0.36, 0.5, 0.27)
// Bâtiments [x, z, rayon] : absents du terrain, qui a un trou à leur place. On y pose des gravats.
const TOWERS = [[981, 10441], [1512, 6699], [1169, 4287], [5846, 6396], [5048, 4812], [3651, 3696], [10504, 1029], [6919, 1483], [4281, 1253], [1748, 2270], [2177, 1807], [4318, 13875], [7943, 13411], [10481, 13650], [8955, 8510], [9767, 10113], [11134, 11207], [13866, 4505], [13327, 8226], [13624, 10572], [12611, 13084], [13052, 12612]]
const INHIBITORS = [[1171, 3571], [3203, 3208], [3452, 1236], [11261, 13676], [11598, 11667], [13604, 11316]]
const NEXUS = [[1551, 1659], [13142, 12964]]
const RUBBLE = [...TOWERS.map((p) => [...p, 300]), ...INHIBITORS.map((p) => [...p, 380]), ...NEXUS.map((p) => [...p, 620])]

function rubbleTexture() {
  const c = document.createElement('canvas'); c.width = c.height = 256
  const g = c.getContext('2d')
  let seed = 11
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  g.fillStyle = '#2b3335'; g.fillRect(0, 0, 256, 256)
  for (let i = 0; i < 420; i++) {
    const x = rnd() * 256, y = rnd() * 256, r = 4 + rnd() * 15, v = 42 + rnd() * 46, turn = rnd() * 6
    const path = (o) => { g.beginPath(); for (let k = 0; k < 5; k++) { const a = turn + k * 1.256; g.lineTo(x + Math.cos(a) * r * (0.7 + ((k * 7 + i) % 4) * 0.12) + o, y + Math.sin(a) * r * 0.85 + o) } g.closePath(); g.fill() }
    g.fillStyle = 'rgba(8,12,14,.6)'; path(2)
    g.fillStyle = `rgb(${v * 0.9},${v},${v * 0.98})`; path(0)
  }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t
}

export async function loadWorld(renderer, setup, low) {
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap
  const scene = new THREE.Scene()
  scene.background = new THREE.Color(0x0a1012)
  const loader = new THREE.TextureLoader()
  const bin = await (await fetch('/terrain.bin')).arrayBuffer()
  const textures = {}
  await Promise.all([...new Set(setup.terrain.map((p) => p.tex))].map(async (n) => {
    const t = await loader.loadAsync('/cache/' + n)
    t.flipY = false; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = low ? 1 : 8
    textures[n] = t
  }))
  const focus = { value: new THREE.Vector3() }
  const ground = [], solid = []
  for (const p of setup.terrain) {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(bin, p.P, p.vc * 3), 3))
    g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(bin, p.U, p.vc * 2), 2))
    g.setIndex(new THREE.BufferAttribute(new Uint16Array(bin, p.I, p.ic), 1))
    const decal = /Decal|Puddle/.test(p.name), brush = /VertexDeform/.test(p.shader), cut = brush || /AlphaTest/.test(p.shader)
    const m = new THREE.MeshBasicMaterial({ map: textures[p.tex], color: brush ? BRUSH : 0xffffff, side: THREE.DoubleSide, transparent: decal || brush, alphaTest: cut ? 0.3 : 0, depthWrite: !decal && !brush, polygonOffset: decal, polygonOffsetFactor: -2 })
    const mesh = new THREE.Mesh(g, m)
    if (brush) {
      // Comme dans le jeu, un buisson devient transparent autour du joueur qui est dedans.
      mesh.renderOrder = 3
      m.onBeforeCompile = (s) => {
        s.uniforms.focus = focus
        s.vertexShader = 'varying vec3 wp;\n' + s.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>\nwp=(modelMatrix*vec4(transformed,1.)).xyz;')
        s.fragmentShader = 'uniform vec3 focus;varying vec3 wp;\n' + s.fragmentShader.replace('#include <alphatest_fragment>', '#include <alphatest_fragment>\ndiffuseColor.a=mix(.16,1.,smoothstep(330.,620.,distance(wp.xz,focus.xz)));')
      }
    }
    scene.add(mesh)
    if (/Ground_/.test(p.name)) {
      ground.push(mesh)
      const s = new THREE.Mesh(g, new THREE.ShadowMaterial({ opacity: 0.5, polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1 }))
      g.computeVertexNormals(); s.receiveShadow = true; s.renderOrder = 1; scene.add(s)
    } else if (!brush && !decal) solid.push(mesh)
  }
  const [cx, cz] = setup.scene.center
  scene.add(new THREE.HemisphereLight(0xdfeeff, 0x8a8474, 2.1))
  const sun = new THREE.DirectionalLight(0xfff1d6, 1.9)
  sun.castShadow = true; sun.shadow.mapSize.setScalar(low ? 1024 : 2048); sun.shadow.bias = -0.002; sun.shadow.radius = 3
  Object.assign(sun.shadow.camera, { left: -1500, right: 1500, top: 1500, bottom: -1500, near: 100, far: 6000 })
  scene.add(sun, sun.target)
  const light = (x, z) => { sun.position.set(-x + 900, 2600, z + 500); sun.target.position.set(-x, 50, z) }
  light(cx, cz)

  // Hauteur du sol, et murs : ce qui dépasse nettement du sol.
  const ray = new THREE.Raycaster(), down = new THREE.Vector3(0, -1, 0), cache = new Map()
  for (const m of [...ground, ...solid]) m.geometry.computeBoundingSphere()
  // Au-dessus d'un trou (emplacement d'un bâtiment) : hauteur du bord le plus proche.
  const around = (X, Z) => {
    for (let r = 100; r <= 700; r += 100) for (let a = 0; a < 6.28; a += 0.785) {
      ray.set(new THREE.Vector3(-X + Math.cos(a) * r, 1500, Z + Math.sin(a) * r), down)
      const hit = ray.intersectObjects(ground, false)[0]
      if (hit) return hit.point.y
    }
    return 50
  }
  const probe = (x, z) => {
    const X = Math.round(x / 25) * 25, Z = Math.round(z / 25) * 25, k = X + ',' + Z
    if (!cache.has(k)) {
      ray.set(new THREE.Vector3(-X, 1500, Z), down)
      const g = ray.intersectObjects(ground, false)[0]?.point.y ?? around(X, Z)
      cache.set(k, { g, wall: (ray.intersectObjects(solid, false)[0]?.point.y ?? -1e4) > g + 70 || g > 140 || g < -400 })
    }
    return cache.get(k)
  }
  const height = (x, z) => probe(x, z).g
  const blocked = (a, b) => {
    const n = Math.max(1, Math.ceil(Math.hypot(a[0] - b[0], a[1] - b[1]) / 60))
    for (let i = 1; i <= n; i++) {
      const p = probe(a[0] + ((b[0] - a[0]) * i) / n, a[1] + ((b[1] - a[1]) * i) / n)
      if (p.wall) return true
    }
    return false
  }

  const rubble = new THREE.MeshBasicMaterial({ map: rubbleTexture() })
  for (const [x, z, r] of RUBBLE) {
    if (Math.hypot(x - cx, z - cz) > 3200) continue
    const m = new THREE.Mesh(new THREE.CircleGeometry(r, 32), rubble)
    m.rotation.x = -Math.PI / 2; m.position.set(-x, height(x, z) - 26, z); scene.add(m)
  }

  const water = new THREE.Mesh(new THREE.PlaneGeometry(6000, 6000), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, uniforms: { t: { value: 0 }, pit: { value: new THREE.Vector2(...PIT) }, baron: { value: new THREE.Vector2(5007, 10471) } },
    vertexShader: 'varying vec3 p;void main(){vec4 w=modelMatrix*vec4(position,1.);p=w.xyz;gl_Position=projectionMatrix*viewMatrix*w;}',
    fragmentShader: `uniform float t;uniform vec2 pit,baron;varying vec3 p;
vec2 h(vec2 x){x=vec2(dot(x,vec2(127.1,311.7)),dot(x,vec2(269.5,183.3)));return fract(sin(x)*43758.5453);}
float vo(vec2 x){vec2 n=floor(x),f=fract(x);float a=9.,b=9.;for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){vec2 g=vec2(i,j),o=.5+.45*sin(t*1.1+6.283*h(n+g));float d=length(g+o-f);if(d<a){b=a;a=d;}else if(d<b)b=d;}return b-a;}
void main(){vec2 u=vec2(-p.x,p.z);float dry=smoothstep(820.,1000.,min(length(u-pit),length(u-baron)))*smoothstep(3600.,3000.,abs(u.x+u.y-14700.));vec2 q=u/210.+vec2(t*.10,-t*.07);q+=.12*sin(q.yx*2.3+t);
float c=1.-smoothstep(.0,.13,vo(q)),c2=1.-smoothstep(.0,.2,vo(q*.47+7.));gl_FragColor=vec4(vec3(.35,.75,.82),(c*.013+c2*.012+.010)*dry);
#include <colorspace_fragment>
}` }))
  water.rotation.x = -Math.PI / 2; water.position.set(-cx, -70, cz); water.renderOrder = 2
  scene.add(water)
  return { scene, height, blocked, focus, water, light }
}

export async function loadChampion(scene, files) {
  const g = await new GLTFLoader().loadAsync('/cache/' + files.model)
  const o = new THREE.Group(), mats = []
  g.scene.scale.multiplyScalar(UNIT * files.scale / Math.abs(g.scene.scale.y || 1))
  o.add(g.scene)
  const hide = new Set(files.hide.map((x) => x.toLowerCase()))
  g.scene.traverse((x) => {
    if (!x.isMesh) return
    const a = x.material
    x.castShadow = true; x.frustumCulled = false
    x.visible = !hide.has((a.name || '').toLowerCase())
    const m = new THREE.MeshLambertMaterial({ map: a.map, transparent: true, alphaTest: a.transparent || a.alphaTest ? 0.15 : 0, side: a.side })
    if (m.map) m.map.colorSpace = THREE.SRGBColorSpace
    // L'alpha de la texture sert à découper (plumes, cheveux) ou à la brillance, jamais à rendre translucide.
    const after = m.alphaTest ? '#include <alphatest_fragment>' : '#include <map_fragment>'
    m.onBeforeCompile = (s) => { s.fragmentShader = s.fragmentShader.replace(after, after + '\ndiffuseColor.a=opacity;') }
    m.customProgramCacheKey = () => after
    x.material = m; mats.push(m)
  })
  scene.add(o)
  const clips = Object.fromEntries(g.animations.map((c) => [c.name, c]))
  const names = resolveAnimations(Object.keys(clips)), mixer = new THREE.AnimationMixer(g.scene)
  const idle = mixer.clipAction(clips[names.idle]); idle.play(); mixer.update(0.1); o.updateMatrixWorld(true)
  const top = new THREE.Box3()
  g.scene.traverse((x) => { if (x.isMesh && x.visible) top.expandByObject(x, true) })
  idle.stop()
  return { o, mats, mixer, clips, names, top: Math.min(Math.max(top.max.y || 170, 120), 300) + 28 }
}

export async function loadBeast(scene, files) {
  const d = await loadDragon(files), o = new THREE.Group()
  d.root.traverse((x) => { if (x.isMesh) x.castShadow = true })
  o.add(d.root); scene.add(o)
  return { o, mats: [], mixer: new THREE.AnimationMixer(d.root), clips: d.clips, names: { idle: 'idle', run: 'idle', attacks: ['attack'] } }
}
