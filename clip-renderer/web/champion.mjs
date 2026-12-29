// Choix des animations d'un modèle : leurs noms changent d'un champion à l'autre.

const clean = (name) => name.toLowerCase().replace(/\.anm$/, '').replace(/\.asu_\w+$/, '')
const first = (names, ...patterns) => {
  for (const p of patterns) {
    const hit = names.filter((n) => p.test(clean(n))).sort((a, b) => a.length - b.length)[0]
    if (hit) return hit
  }
  return null
}

export function resolveAnimations(names) {
  const usable = names.filter((n) => !/_to_?(idle|run|haste)|toidle|torun|recall|dance|joke|taunt|laugh|respawn|spawn|tpose|channel/i.test(n))
  const idle = first(usable, /(^|_)idle_?0?1(_base|_loop)?$/, /(^|_)idle(_base|_loop)?$/, /(^|_)idle_?0?1/, /idle(?!.*(in|enter)\d?$)/, /idle/) ?? names[0]
  const run = first(usable, /^run(_?0?1)?(_base|_loop)?$/, /(^|_)run(_?0?1)?(_base|_loop)?$/, /^walk/, /^run(?!.*(in|out|home|spell|slow))/, /run/, /walk/, /move/) ?? idle
  const attacks = [1, 2, 3].map((i) => first(usable, new RegExp(`^attack_?0?${i}(_base)?$`), new RegExp(`(^|_)attack_?0?${i}(_base|_0)?$`), new RegExp(`(^|_)attack_?0?${i}(?!\\d)`))).filter(Boolean)
  if (!attacks.length) attacks.push(first(usable, /attack/, /^crit/) ?? idle)
  const crit = first(usable, /^crit(_?0?1)?$/, /(^|_)crit/, /critical/) ?? attacks[0]
  const spells = [1, 2, 3, 4].map((i) => first(usable, new RegExp(`^spell_?${i}(_base|_0|a|_cast)?$`), new RegExp(`(^|_)spell_?${i}(?!\\d)(?!.*(_in|into|out|exit|end|loop|idle|run|hold|wind))`), new RegExp(`(^|_)spell_?${i}(?!\\d)`)) ?? attacks[0])
  const death = first(names, /^death(_base|_?0?1)?$/, /(^|_)death/, /die/)
  return { idle, run, attacks, crit, spells, death }
}
