/** Nom en cache d'un fichier d'effet du jeu. */
export const flat = (p) => p.toLowerCase().replace(/^assets\//, '').replace(/[^a-z0-9.]+/g, '_').replace(/\.(tex|dds)$/, '.png')
