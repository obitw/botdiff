# Fonctionnement

Ce que fait le bot tout seul, sans qu'on lui demande rien.

## Suivi des parties

Toutes les **2 minutes**, le bot regarde les 5 dernières parties de chaque joueur suivi (API Riot Match-V5) et repère celles qu'il n'a pas encore traitées.

- **Premier passage** après l'ajout d'un joueur : il enregistre l'état actuel (dernière partie, rang) **sans alerter**.
- Si le bot a été arrêté longtemps, seules les 5 dernières parties de chaque joueur sont rattrapées.
- Un serveur sans salon d'alerte (`/setup_channel`) n'est pas suivi : aucune requête n'est faite pour lui.
- Une erreur sur un joueur (compte introuvable, API indisponible) n'empêche pas le traitement des autres.
- Un joueur est suivi par son PUUID, pas par son pseudo : s'il change de pseudo ou de tag, le suivi continue. Le nouveau Riot ID est repris dès sa prochaine partie, et au plus tard le lendemain (relu une fois par jour). Ensuite, `/remove`, `/link`, `/list` et les alertes utilisent le nouveau nom.

## Cartes illustrées

Les alertes et la plupart des réponses du bot sont des images : illustrations des champions, emblèmes de rang, barres et couleurs. Leur contenu existe aussi en **texte de remplacement**, lu par les lecteurs d'écran. Si une image ne peut pas être dessinée, le bot envoie la même carte en texte.

`/list` et `/help` restent en texte, pour garder les mentions et les commandes cliquables.

## Alerte en game

Quand un joueur suivi lance une partie, le bot le signale dans le salon d'alerte (API Riot Spectator-V5, au même rythme que le suivi : toutes les 2 minutes). Une phrase, puis une carte illustrée avec une ligne par joueur suivi dans la partie : champion, rang de la file (Solo/Duo ou Flex, en classée seulement) et série en cours à partir de 3 parties (dans les files qui la comptent, pas en ARAM ni en Arène). La file de jeu est indiquée aussi.

- Si plusieurs joueurs suivis sont dans **la même partie**, il n'y a qu'une alerte. S'ils sont dans des équipes opposées, elle le précise (bord bleu ou rouge selon l'équipe).
- Chaque partie n'est annoncée qu'une fois, même si le bot redémarre pendant qu'elle se joue.
- Pas d'alerte pour les parties personnalisées, l'outil d'entraînement et les tutoriels.
- Le poste n'est pas affiché : Riot ne le donne qu'une fois la partie terminée.
- Une partie déjà commencée quand on ajoute le joueur (ou quand le bot démarre) est annoncée aussi.
- Un serveur peut couper cette alerte avec `/settings` ([détails](commands.md#settings)). Quand elle est réactivée, les parties déjà en cours ne sont pas annoncées.

![Alerte en game](images/live.png){ width="560" }

## Alerte de fin de partie

Pour chaque partie terminée, une alerte est postée dans le salon d'alerte. La phrase au-dessus des cartes dépend du résultat : « 🏆 GG **Faker#T1**, une de plus dans la poche ! » après une victoire, « 💀 **Faker#T1** a perdu. C'est la faute de la jungle, évidemment. » après une défaite. Elle tient aussi compte de la performance (KDA, part des kills et des dégâts de l'équipe) : un carry est félicité, même dans la défaite, et une partie à 1/11 se fait chambrer. Si des joueurs suivis étaient dans des équipes opposées, la phrase reste neutre. Certaines phrases ne sortent que dans leur mode : LP et climb en classée, pont et reroll en ARAM, top 4 en Arène. Les remakes ne donnent pas d'alerte.

Si plusieurs joueurs suivis étaient dans **la même partie**, il n'y a qu'un message, avec une carte par joueur. Dès que la partie est trouvée pour l'un, le bot relit l'historique des autres, même si Riot ne les a pas signalés en partie.

Chaque carte est une image, avec l'illustration du champion joué :

- l'icône du poste joué (Top, Jungle, Mid, ADC ou Support) ; rien dans les modes sans poste, comme l'ARAM et l'Arène ;
- le champion et le résultat (Ahri · Victoire), avec la couleur assortie ; en **Arène**, la place finale (Ahri · 2ᵉ place), un top 4 comptant comme une victoire ;
- en **classée** (Solo/Duo ou Flex) : les LP gagnés ou perdus et le rang actuel dans cette file (**+21 LP** · Gold II, 54 LP) ;
- une série en cours à partir de 3 parties (4 victoires d'affilée) ;
- les kills, morts et assists, avec une **note sur 10** ;
- les CS par minute, les dégâts et le score de vision ;
- les objets et les sorts d'invocateur ;
- la file de jeu et la durée.

![Alerte de fin de partie](images/alerte.png){ width="560" }

**La note** compare le joueur à son équipe : KDA (35 %), dégâts (25 %, ou la vision pour un support si elle lui rapporte plus), participation aux kills (20 %) et part des morts (20 %), avec un demi-point en plus pour une victoire et en moins pour une défaite. Un joueur moyen est autour de 5. C'est un calcul du bot, pas une note de Riot.

Au-dessus des cartes, en petit, le bot désigne aussi le **pire joueur de la partie** : la note la plus basse des deux équipes. S'il est suivi sur le serveur, il est nommé ; sinon, seul son champion est cité.

Pas de note ni de pire joueur en Arène et dans les modes coopératifs.

Sous l'alerte, des boutons :

- **Profil** : affiche le profil du joueur (comme `/profile`) ; à plusieurs, un bouton au nom de chacun ;
- **Détails** : tableau des 10 joueurs de la partie (KDA, dégâts), joueurs suivis en gras ;
- **DPM.LOL** : lien vers la page du joueur ; à plusieurs, il est sous le profil de chacun.

Les boutons marchent encore après un redémarrage du bot.

![Bouton Détails](images/details.png){ width="520" }

## Rangs

Les rangs Solo/Duo et Flex sont suivis séparément, et chacun n'est vérifié qu'après une partie dans sa file. Quand l'un change, un message suit l'alerte (le rang Flex est précisé : Gold II (Flex)) :

- 📈 rank up dans le même tier (Gold II → Gold I) ;
- 🏆 changement de tier vers le haut (Gold I → Platinum IV), avec une bannière image ;
- 📉 rank down, 💀 descente de tier, avec un petit mot de soutien.

![Changement de tier](images/rang.png){ width="520" }

Les LP sont comparés en cumulé, donc une montée de division compte bien comme un gain (Gold II 90 LP → Gold I 10 LP = +20 LP). Les LP gardés pour le récap de session et le classement de la semaine sont ceux du Solo/Duo ; les objectifs de rang portent aussi sur le rang Solo/Duo.

## Alerte tilt

À la **4ᵉ défaite d'affilée**, le bot poste une alerte tilt (« quelqu'un lui prend son clavier », « pose la souris, va boire un verre d'eau »…). Une seule fois par série : pas de nouvelle alerte à la 5ᵉ, 6ᵉ…

![Alerte tilt](images/tilt.png){ width="560" } Les remakes (moins de 4 minutes) sont ignorés : pas d'alerte, et ils ne comptent ni dans les séries ni dans le tilt.

Les séries et le tilt ne comptent que les parties classées et normales, comme le classement. L'ARAM, l'Arène et les modes spéciaux gardent leurs alertes, mais ne touchent pas aux séries.

## Récap de session

Quand un joueur arrête de jouer, le bot raconte sa soirée. Une **session**, ce sont des parties enchaînées avec moins de **2 h** de pause entre la fin de l'une et le début de la suivante. Deux heures après la dernière partie, le bot poste un récap, **même pour une seule partie** :

- un verdict en une phrase, qui dépend de l'**ordre** des victoires et des défaites, pas seulement du bilan :
  - une seule partie gagnée (« une game, une victoire, au lit »), une seule partie perdue ;
  - que des victoires, que des défaites ;
  - **il fallait s'arrêter** : le bilan victoires − défaites, positif à un moment, est retombé d'au moins 3 (2 V puis 4 D : « après 2 parties, il fallait s'arrêter là ») ;
  - **remontada** : le bilan est remonté d'au moins 3 depuis son pire moment, pour finir positif (3 D puis 4 V) ;
  - bilan positif, à égalité (« tout ça pour ça »), négatif ;
  - à partir de 8 parties, une phrase sur l'endurance à la place ;
- la suite des parties : champion joué, souligné en vert pour une victoire, en rouge pour une défaite ;
- les LP gagnés ou perdus en classée Solo/Duo, le temps passé en partie, le champion le plus joué.

Le verdict ne parle de LP ou de ladder que si toute la session était en classée.

![Récap de session](images/session.png){ width="520" }

Comme le classement, le récap ne compte que les classées et les normales : une ARAM ne prolonge pas une session. Une session terminée depuis plus de 12 h (bot arrêté pendant la nuit, par exemple) n'a pas de récap, et les parties jouées avant la mise en place de la fonctionnalité non plus.

## Bilan LP du jour

Chaque nuit à **0 h 15**, le bot poste les LP gagnés ou perdus dans la journée (de minuit à minuit, fuseau `BOTDIFF_TIMEZONE`) : une ligne par joueur, du plus gros gain à la plus grosse perte, avec ses victoires et défaites. La phrase du haut donne le total du serveur.

- Seule la classée **Solo/Duo** compte. Rien n'est posté si personne n'y a joué.
- Seules les parties détectées par le bot comptent. Un joueur en placements, dont les LP ne sont pas connus, n'apparaît pas.
- `/settings` coupe ce bilan ([détails](commands.md#settings)).

![Bilan LP du jour](images/daily_lp.png){ width="520" }

## Des messages qui changent

Les messages qui reviennent souvent ont des dizaines de formulations chacun, en français et en anglais, pour ne pas lire deux fois la même phrase de la semaine. Le ton est moqueur, avec des memes et des répliques cultes glissées dans les messages :

- l'annonce de fin de partie (un joueur ou plusieurs dans la même partie) ;
- les montées et descentes de division et de tier ;
- l'alerte tilt ;
- les messages des objectifs de rang ;
- les verdicts du récap de session ;
- le commentaire du bilan LP du jour (une quinzaine).

La formulation est **tirée au hasard** à chaque message, en excluant les plus récentes sur le serveur (la moitié de la liste) : deux messages de suite ne sont jamais identiques, même pour deux joueurs différents. Par exemple, deux personnes qui fixent leur objectif l'une après l'autre ont deux commentaires différents, et dans le point quotidien, deux joueurs dans la même situation n'ont pas la même phrase. Les formulations qui parlent de LP ou de climb ne sortent qu'après une classée (Solo/Duo ou Flex), jamais en ARAM ni en Swiftplay ; l'ARAM et l'Arène ont leurs propres formulations en plus. Les textes sont dans `messages/<langue>/<situation>.txt`, une formulation par ligne : pour en ajouter, il suffit d'ajouter une ligne (règles et liste des situations dans [messages/README.md](https://github.com/obitw/botdiff/blob/main/messages/README.md)). Le tirage est fait par `VariantPicker` (`i18n.py`).

## Classement de la semaine

Le bot enregistre le résultat de chaque partie détectée qui compte pour le classement :

- **comptent** : classée Solo/Duo et Flex, normales (Draft, Blind, Quickplay, Swiftplay) ;
- **ne comptent pas** : ARAM, Arena, modes spéciaux, remakes, `/test_alert`.

`/leaderboard` montre deux classements (top 3) : le plus de parties jouées, et le plus de victoires (à égalité, le meilleur winrate).

Une semaine va du **lundi 0 h au dimanche 23 h 59**, dans le fuseau `BOTDIFF_TIMEZONE` (Paris par défaut). Chaque **lundi à 10 h**, le bot poste le classement de la semaine écoulée dans le salon d'alerte, sur les serveurs où quelqu'un a joué.

Seules les parties détectées par le bot comptent. Retirer un joueur efface ses résultats.

## Objectifs de rang

Chacun peut se fixer un rang Solo/Duo à atteindre (`/goal`, action « Fixer mon objectif »), jusqu'à Master, avec une date limite facultative. Il faut d'abord avoir lié son compte avec `/link`.

- **Distance** : calculée en LP cumulés (une division = 100 LP). Le nombre de victoires restantes est estimé à environ **20 LP par victoire**.
- **Progression** : part du rang au moment où l'objectif est fixé ; pour un joueur non classé, de sa première classée.
- **Point quotidien à 19 h** dans le salon d'alerte, sans mentionner personne : progression, LP gagnés ou perdus depuis la veille, compte à rebours si la date limite approche, et une phrase. Le ton change selon la situation : tout proche (moins d'une division), en bonne voie, encore loin, non classé, retombé sous son rang de départ, aucune classée depuis 3 jours.
- **Après une classée** : le membre lié est mentionné quand il atteint son objectif, et une seule fois quand il passe à moins d'une division.
- **Date limite dépassée** : l'objectif est annoncé comme raté au point suivant, puis clos.

## Comptes liés aux membres Discord

Un compte peut être lié à un membre Discord (`/link`, qui l'ajoute au suivi si besoin, ou `/add … member`). Ça sert à :

- lancer `/history`, `/profile` ou `/goal` sans rien taper : le bot prend ton compte ;
- se fixer un objectif de rang (obligatoire) ;
- afficher qui est qui dans `/list`.

Les messages du bot citent les membres sans leur envoyer de notification, sauf l'alerte « objectif atteint » ou « tout proche ».

## Langue

Tous les messages du bot (réponses, erreurs, alertes, classement, boutons) sont en **français** ou en **anglais**. La langue est réglée pour tout le serveur :

- **Avant la configuration du serveur**, les réponses aux commandes slash suivent la langue du Discord de la personne qui les utilise : français pour un Discord en français, anglais sinon.
- **Le premier `/setup_channel`** enregistre cette langue pour le serveur : les alertes automatiques l'utilisent, et toutes les réponses aussi à partir de là.
- **`/language`** la change à tout moment.

Un message n'indique pas la langue de son auteur : tant qu'aucune langue n'est enregistrée, une mention du bot (`@BotDiff`) reçoit une réponse dans les deux langues.

Les **descriptions des commandes slash** suivent la langue du Discord de chaque membre : français pour un Discord en français, anglais sinon. Discord ne permet pas de les régler par serveur.

Les noms des commandes (`/add`, `/history`…) restent les mêmes dans les deux langues.

## Limites de l'API Riot

- Les requêtes respectent les limites de débit de la clé (`RIOT_RATE_LIMITS`). Si Riot renvoie quand même une erreur 429, le bot attend le délai demandé (`Retry-After`).
- Un joueur suivi sur plusieurs serveurs Discord n'est interrogé qu'une fois par cycle.
- Le nombre de joueurs suivis par serveur est limité (`MAX_PLAYERS_PER_GUILD`, 25 par défaut), pour qu'un seul serveur n'utilise pas tout le quota de la clé.
- Les parties terminées ne changent plus : elles sont gardées **sur disque** (`cache.db`, à côté de la base) et ne sont jamais redemandées, même après un redémarrage. `/champion`, `/profile` et `/history` ne demandent à Riot que les parties encore inconnues. Les Riot ID (gardés un jour), les moyennes lolalytics (6 h) et les icônes Data Dragon sont aussi gardés sur disque ; les icônes de tous les champions, objets et sorts d'invocateur sont téléchargées en tâche de fond au démarrage (une seule fois par patch, ~11 Mo).
- Chaque cycle demande si chaque joueur suivi est **en partie** (1 requête). Ses dernières parties ne sont redemandées que s'il est en début de partie (Riot met quelques minutes à publier la précédente), s'il vient de jouer (jusqu'à ce que la partie soit publiée, 15 min au plus), ou au plus toutes les **10 minutes** sinon. Un joueur qui ne joue pas coûte donc 1 requête par cycle au lieu de 2. Une partie qui aurait échappé à la détection (Spectator en panne, partie très courte) est annoncée au plus 10 minutes plus tard.
- Avec une clé de développement (100 requêtes par 2 minutes), au-delà de 70 à 80 joueurs qui ne jouent pas, le limiteur étale les requêtes et les alertes arrivent un peu plus tard.
- Les détails des parties terminées sont demandés en même temps, pas l'un après l'autre.
- Les joueurs suivis peuvent être sur des serveurs de jeu différents (EUW, NA, KR…), même sur un seul serveur Discord. Le serveur de chaque compte est demandé à Riot (1 requête par compte et par jour, gardée sur disque) ; un compte qui change de serveur est suivi sur le nouveau le lendemain au plus tard. Si Riot ne le donne pas, le bot prend `RIOT_PLATFORM` et redemande 10 minutes plus tard.
- Une clé API **de développement** expire toutes les 24 h. Pour un usage permanent, il faut une clé personnelle ou de production.

## Journal des commandes et des événements

En plus des logs classiques, le bot écrit une ligne structurée par commande exécutée et par événement notable,
sur le logger `botdiff.audit` :

```
CMD {"cmd":"goal set","src":"slash","status":"ok","ms":412,"guild_id":1,"guild":"Mon serveur","user_id":42,"user":"Alice","options":{"rank":"GOLD"}}
EVT {"type":"match_alert","match_id":"EUW1_123","guild_id":1,"players":"['Bob#EUW']"}
```

- `src` : toujours `slash` (`prefix` dans les logs antérieurs à la version 2.0.0).
- Durées : `ms` est la durée totale vue par l'utilisateur (du clic à la réponse), `bot_ms` le traitement par le bot (réponse comprise), `discord_ms` le délai entre le clic et la réception par le bot.
- `status` : `ok`, `user_error` (erreur expliquée à l'utilisateur, compte introuvable compris ; `error` contient la clé du message) ou `error` (bug, le détail est aussi dans les logs `ERROR`).
- Événements : `match_alert` (alerte de partie envoyée), `live_alert` (alerte en game envoyée), `weekly_recap` (classement hebdo), `goal_reminder` (point objectifs), `daily_lp` (bilan LP du jour), `session_recap` (récap de session), `riot_id_changed` (pseudo ou tag d'un joueur suivi changé).

Toutes les minutes, une ligne `RIOT {json}` résume l'utilisation de l'API Riot depuis la précédente :

```
RIOT {"window_s":60,"requests":42,"status":{"200":40,"404":2},"endpoints":{"match-v5 match":{"n":12,"errors":0,"avg_ms":180}},"app_limit":"20:1,100:120","app_count":"3:1,45:120","method":{},"limiter_wait_s":0.0,"retry_after_s":0,"rate_limited":{},"local_limits":"20:1,100:120"}
```

- `app_limit` / `app_count` : quotas de la clé et consommation renvoyés par Riot (en-têtes `X-App-Rate-Limit*`), par fenêtre « requêtes:secondes ».
- `status` : codes de réponse (`429` : quota dépassé, `401`/`403` : clé invalide ou expirée, `0` : erreur réseau).
- `limiter_wait_s` : temps passé à attendre le limiteur local, `rate_limited` : 429 par type (`application`, `method`, `service`).
- `cache_saved` : requêtes Riot évitées grâce aux caches ; `cache_by` les détaille : `match_memory` / `match_disk` (partie déjà connue, en mémoire ou sur disque), `match_shared` (même partie demandée en même temps), `account` (Riot ID déjà cherché), `recent` (liste de parties, rang ou profil réutilisés par une commande).

Toutes les 10 minutes (et une minute après le démarrage), une ligne `STORAGE {json}` donne la place occupée par le bot sur le disque, en octets : chaque base SQLite avec ses fichiers WAL, chaque dossier du répertoire de données, et l'espace du disque qui le contient.

```
STORAGE {"files":{"botdiff.db":1048576,"cache.db":52428800,"cache/":5242880},"disk_total":42949672960,"disk_free":21474836480}
```

Ces lignes servent à suivre l'activité du bot (historique des commandes, erreurs, temps de réponse) depuis un outil de supervision.
