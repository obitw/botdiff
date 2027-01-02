# Messages à variantes

Les messages qui reviennent souvent (alertes, objectifs, récaps de session) ont **au moins 25 formulations** chacun, en français et en anglais. Le bot en tire une au hasard à chaque fois, en évitant celles qu'il a utilisées récemment sur le serveur (voir `VariantPicker` dans `i18n.py`).

## Format

- Un fichier par situation et par langue : `messages/fr/tilt.txt`, `messages/en/tilt.txt`.
- **Une formulation par ligne.** Les lignes vides et celles qui commencent par `#` sont ignorées.
- Les paramètres s'écrivent entre accolades : `{player}`, `{count}`… La **première ligne** du fichier contient tous les paramètres de la situation. Les autres lignes en utilisent autant qu'elles veulent, mais aucun autre.
- Les rangs sont traduits (« Or II » / « Gold II »). « de {target} » devient tout seul « d'Or II » ; éviter « le » et « du » devant un rang.
- Markdown Discord permis : `**gras**`, `*italique*`, `` `code` ``. Pas d'accolades en dehors des paramètres.
- **Très court** : une seule vanne, 3 à 8 mots après le pseudo, 120 caractères au plus. Pas de doublon.
- **Un emoji au plus**, au début. Aucun dans les phrases affichées dans une carte ou sous une ligne qui a déjà le sien : `session_*`, `daily_lp_*`, `goal_set_*`, `goal_state_*`, `goal_inactive`, `worst_player`, `prediction_*`.

## Une phrase doit être vraie à chaque fois

`<clé>.txt` sort dans **tous** les cas : première partie ou dixième, à 14 h ou à 3 h, en ARAM ou en classée, un joueur ou cinq. Une phrase qui suppose autre chose va dans `<clé>_<contexte>.txt` ; le bot l'ajoute au tirage seulement quand c'est vrai (les contextes se cumulent).

| Contexte | Quand | Exemple |
| --- | --- | --- |
| `_ranked` | Classée, LP gagnés ou perdus connus (pas en placements ni au début d'une saison). `session_*` : que des classées, et des LP dans le sens du bilan | « Les LP sont partis » |
| `_aram` | ARAM | « Reroll claqué » |
| `_arena` | Arène (« gagné » = top 4). **Remplace** `<clé>.txt` : ni équipe d'en face, ni mates. Au moins 15 formulations | « Augment diff » |
| `_first` | `game_started*` : première partie depuis au moins 6 h | « Zéro warm-up » |
| `_again` | `game_started*` : la dernière partie a fini il y a moins de 2 h | « relance » |
| `_losing` / `_winning` | En plus de `_again` : au moins 2 défaites / 3 victoires d'affilée | « veut se refaire » |
| `_night` | `session_*`, `tilt` : fini entre 20 h et 5 h | « soirée », « dodo » |
| `_group` | `daily_lp_*` : plusieurs joueurs dans le bilan | « W collectif » |

À éviter partout, faute de pouvoir le savoir : le rôle du joueur ou de la lane (« jgl diff »), la durée exacte de la partie, un ff, un score ou des LP précis, ce que le joueur fera ensuite.

**Selon la performance.** Quand un joueur a fait une très bonne ou une très mauvaise partie (KDA, part des kills et des dégâts de l'équipe : `Match.performance` dans `models.py`), le bot tire **seulement** dans un fichier dédié : `_carry` / `_carried` après une victoire, `_unlucky` / `_feed` après une défaite. Gagner en étant le pire joueur de la partie compte comme `_carried`. Ces phrases sortent dans tous les modes sauf l'Arène : pas de LP, de lane ni de jungle. Au moins 15 formulations par fichier.

Les fichiers de contexte n'ont pas de minimum (sauf l'Arène), c'est `<clé>.txt` qui doit garder ses 25 formulations. `pytest` refuse les mots de classée (LP, ladder…) partout sauf dans les fichiers `_ranked`.

Pour ajouter une formulation, il suffit d'ajouter une ligne. `pytest` vérifie tout ça (`tests/test_messages.py`).

## Ton

Le bot se moque gentiment, pour faire rire le salon : les autres lisent l'alerte, donc plus ça pique, mieux c'est.

- Parler comme dans un vocal de LoL : win, lose, diff, gap, int, carry, go next, lock in… plus un peu de gen z (aura, flop, NPC), pas dans chaque phrase.
- Pas de tournure d'IA : pas d'objets qui parlent (« le KDA préfère ne pas commenter »), pas de « On appelle ça… », pas de métaphore filée. Mieux vaut peu de phrases que du remplissage.
- L'anglais s'écrit à part, ce n'est pas une traduction.
- Chambrer le jeu, les résultats, la soirée, le rang. Jamais la personne elle-même (physique, origine, genre, religion…), jamais de propos haineux, sexuels, ni d'incitation à se faire du mal.
- Pas de références religieuses ou spirituelles (prières, miracles, destin, voyance…), emojis compris.
- Les références connues sont bienvenues : répliques cultes, memes, phrases de personnalités devenues des memes, culture LoL et gaming. On ne cite **jamais la source** : la phrase est glissée telle quelle dans le message, comme une phrase du bot.
- En anglais, des références qui parlent aux anglophones (memes internet, gaming), pas des traductions de memes français.
- En français, rester neutre sur le genre du joueur : « {player} enchaîne », « quelle soirée », pas « il est nul » ni « elle est en feu ».

## Les situations

| Fichier | Quand | Paramètres |
| --- | --- | --- |
| `game_started` | Alerte en game : un joueur suivi lance une partie | `{names}` : pseudo déjà en gras |
| `game_started_many` | Pareil, plusieurs joueurs suivis dans la même partie | `{names}` : pseudos en gras, séparés par des virgules |
| `game_won` / `game_lost` | Première ligne de l'alerte de fin de partie : victoire / défaite (un joueur) | `{names}` : pseudo déjà en gras |
| `game_won_many` / `game_lost_many` | Pareil, plusieurs joueurs suivis dans la même équipe | `{names}` : pseudos en gras, séparés par des virgules |
| `game_won_carry` / `game_won_carried` | Victoire en portant l'équipe / en se faisant porter (versions `game_won_many_…` si tous les joueurs suivis sont dans ce cas) | `{names}` |
| `game_lost_unlucky` / `game_lost_feed` | Défaite malgré une très bonne partie / avec beaucoup de morts et peu d'apport (versions `game_lost_many_…`) | `{names}` |
| `game_started_versus` | Alerte en game : les joueurs suivis sont dans des équipes opposées (au moins 15 formulations) | `{names}` |
| `game_versus` | Fin de partie : les joueurs suivis étaient dans des équipes opposées | `{names}` |
| `game_remake` | `/test_alert` sur un remake, un joueur ou plusieurs (au moins 15 formulations) | `{names}` |
| `worst_player` | Deuxième ligne de l'alerte de fin de partie, si un joueur suivi a la pire note de la partie, gagnée ou perdue (tous les modes : ni LP, ni lane, ni résultat). Commence toujours par « Pire joueur de la game. », puis une pique courte et méchante sur son jeu. Ni pseudo, ni KDA, ni note : ils sont déjà affichés | aucun (à plusieurs joueurs suivis, le bot ajoute le pseudo devant) |
| `prediction_win_right` / `prediction_win_wrong` | Alerte de fin, après les membres qui ont voté win : le joueur a gagné / perdu. Le vote n'est pas écrit : **la phrase doit le faire comprendre** (« Ça y croyait pourtant »). Un ou plusieurs votants : rester au neutre. Au moins 15 formulations pour tous les `prediction_*` | aucun |
| `prediction_lose_right` / `prediction_lose_wrong` | Pareil pour un vote lose : le joueur a perdu / gagné | aucun |
| `prediction_win_upset` / `prediction_lose_upset` | Bon vote (win / lose) alors que la majorité s'est trompée (+2) | aucun |
| `prediction_side_right` / `prediction_side_wrong` | Vote bleus ou rouges, quand les joueurs suivis s'affrontent | aucun |
| `rank_up` / `rank_down` | Montée / descente de division dans le même tier (Gold II → Gold I) | `{name}` (en gras), `{old}`, `{new}` (« Gold I ») |
| `rank_down_last` | Descente en division IV : le tier d'en dessous approche (Emerald III → Emerald IV ; au moins 15 formulations) | `{name}` (en gras), `{old}`, `{new}`, `{below}` (« le Platine », « l'Or » : article compris, donc jamais en début de phrase ni après « de ») |
| `tier_up` / `tier_down` | Changement de tier (Gold I → Platinum IV) | `{name}` (en gras), `{old}`, `{new}` |
| `daily_lp_up` / `daily_lp_down` | Commentaire du bilan LP, posté à 0 h 15 pour la veille : total du serveur positif / négatif (au moins 15 formulations, une fois par jour au plus) | `{lp}` (nombre de LP, sans signe) |
| `tilt` | 4ᵉ défaite d'affilée (classées et normales confondues), à la place de la phrase de défaite (ou en dessous, à plusieurs) | `{player}`, `{count}` (nombre de défaites) |
| `goal_set_easy` | Réponse à `/goal set` : objectif à moins d'une division | `{target}` (« Gold II »), `{wins}` (« 4 victoires ») |
| `goal_set_reasonable` | … moins de 4 divisions | `{target}`, `{wins}` |
| `goal_set_ambitious` | … moins de 8 divisions | `{target}`, `{wins}` |
| `goal_set_hopeful` | … moins de 14 divisions (« l'espoir fait vivre ») | `{target}`, `{wins}` |
| `goal_set_crazy` | … moins de 20 divisions | `{target}`, `{wins}` |
| `goal_set_delusional` | … 20 divisions ou plus (Iron → Master) | `{current}` (rang actuel), `{target}`, `{wins}` |
| `goal_set_unranked` | Joueur non classé qui vise en dessous de Diamond | `{target}` |
| `goal_set_unranked_crazy` | Joueur non classé qui vise Diamond ou plus | `{target}` |
| `goal_set_rush` | Date limite intenable (plus de 8 victoires par jour) | `{target}`, `{wins}`, `{days}` (« 3 jours ») |
| `goal_state_unranked` | Ligne du point objectifs de 19 h et de `/goal` : pas encore classé (les placements ont pu commencer) | aucun |
| `goal_state_below_start` | … retombé sous son rang de départ | `{current}`, `{target}` |
| `goal_state_close` | … à moins d'une division de l'objectif | `{remaining}` (LP restants, un nombre), `{wins}` |
| `goal_state_on_track` | … plus de la moitié du chemin fait | `{wins}` (victoires nettes restantes) |
| `goal_state_far` | … encore loin | `{wins}` |
| `goal_state_rush` | … date limite proche, trop de victoires par jour à faire | `{days}`, `{wins}` |
| `goal_state_failed` | … date limite dépassée, objectif raté | `{target}` |
| `goal_inactive` | … aucune classée depuis plusieurs jours (il joue peut-être en normale) | `{days}`, `{target}` |
| `goal_reached_alert` | Alerte : objectif atteint (mentionne le membre) | `{who}` (mention, peut être vide), `{player}`, `{target}` |
| `goal_close_alert` | Alerte : objectif à moins d'une division | `{who}`, `{player}`, `{target}`, `{remaining}` |
| `session_one_win` / `session_one_loss` | Verdict du récap de session : une seule partie, gagnée / perdue | aucun |
| `session_flawless` / `session_disaster` | … que des victoires / que des défaites | `{games}` (« 4 parties ») |
| `session_should_have_stopped` | … positif à un moment, puis tout reperdu (2V puis 4D) | `{stop}` (« 2 parties »), `{wins_then}`, `{losses_then}`, `{wins}`, `{losses}` |
| `session_comeback` | … au fond du trou, puis remontada | mêmes paramètres |
| `session_good` / `session_bad` | … bilan positif / négatif | `{wins}`, `{losses}` |
| `session_even` | … autant de victoires que de défaites | `{games}` |
| `session_marathon` | … à partir de 8 parties, à la place du verdict | `{games}`, `{time}` (« 4 h 10 ») |

Le pseudo du joueur est déjà dans le titre du récap de session : les fichiers `session_*` n'utilisent pas `{player}`. Dans le point objectifs de 19 h, le pseudo est aussi déjà affiché au-dessus de la ligne.
