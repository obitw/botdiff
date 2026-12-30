// Bâtiments de la Faille : leur place, et ceux qui sont encore debout à l'instant du clip.
const ORDER = 100, CHAOS = 200
const TOWERS = {
  [ORDER]: [[981, 10441], [1512, 6699], [1169, 4287], [5846, 6396], [5048, 4812], [3651, 3696], [10504, 1029], [6919, 1483], [4281, 1253], [1748, 2270], [2177, 1807]],
  [CHAOS]: [[4318, 13875], [7943, 13411], [10481, 13650], [8955, 8510], [9767, 10113], [11134, 11207], [13866, 4505], [13327, 8226], [13624, 10572], [12611, 13084], [13052, 12612]],
}
const INHIBITORS = { [ORDER]: [[1171, 3571], [3203, 3208], [3452, 1236]], [CHAOS]: [[11261, 13676], [11598, 11667], [13604, 11316]] }
const NEXUS = { [ORDER]: [[1551, 1659]], [CHAOS]: [[13142, 12964]] }
const RESPAWN = 300 // un inhibiteur revient après 5 minutes
const VIEW = 3000

/** `fallen` vient de Riot ; la couleur suit le camp du joueur, comme en jeu : bleu pour le sien, rouge pour l'autre. */
export function buildingsAround(center, t, fallen, side) {
  const out = []
  const add = (kind, places, radius) => {
    for (const team of [ORDER, CHAOS]) for (const [x, z] of places[team]) {
      if (Math.hypot(x - center[0], z - center[1]) > VIEW) continue
      const down = fallen.some((f) => f.inhibitor === (kind === 'inhibitor') && f.t <= t && Math.hypot(f.x - x, f.z - z) < 150 && (kind !== 'inhibitor' || t - f.t < RESPAWN))
      const skin = (team === CHAOS ? 2 : 0) + (team === side ? 0 : 1)
      const rubble = kind === 'turret' && down
      out.push({ x, z, team, down, radius: down ? 0 : radius, kind: rubble ? 'turretrubble' : kind, skin: rubble ? (team === CHAOS ? 1 : 0) : skin })
    }
  }
  add('turret', TOWERS, 120); add('inhibitor', INHIBITORS, 230); add('nexus', NEXUS, 420)
  return out
}
