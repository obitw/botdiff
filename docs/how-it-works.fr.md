# Fonctionnement

Ce que fait le bot tout seul, une fois le salon des alertes choisi avec `/setup_channel`.

## Suivi des parties

Toutes les **2 minutes**, le bot regarde si les joueurs suivis ont lancé ou terminé une partie. Les parties jouées avant l'ajout d'un joueur ne donnent pas d'alerte.

Si un joueur change de pseudo, le suivi continue : le nouveau nom est repris au plus tard le lendemain.

## Au nom du joueur

Les alertes d'un joueur (parties, rangs, tilt, session, objectifs) portent son Riot ID et son icône de profil LoL. Il faut la permission « Gérer les webhooks » ; sans elle, elles partent sous le nom du bot.

## Alerte en game

Quand un joueur suivi lance une partie, le bot l'annonce avec son champion, son rang et sa série en cours. Si plusieurs joueurs suivis sont dans la même partie, il n'y a qu'une alerte.

Pas d'alerte pour les parties personnalisées, l'entraînement et les tutoriels. [`/settings`](commands.md#settings) permet de la couper.

![Alerte en game](images/live.png){ width="560" }

## Pronos

Sous l'alerte en game, deux boutons permettent de voter : **Win** ou **Lose** (**Bleus** ou **Rouges** si les joueurs suivis s'affrontent). Un seul vote par personne et par partie, jusqu'à la fin de la partie. L'alerte de fin dit qui a voté quoi, et qui avait raison.

Un bon prono rapporte **1 point**, ou **2** si la majorité s'est trompée. Il n'y a pas de mise : une erreur ne coûte rien. Les remakes et l'Arène ne comptent pas, pas plus que l'ARAM du chaos et League Classic, dont Riot cache le résultat (pas d'alerte de fin non plus), et un membre lié à son compte ne peut pas voter sur sa propre partie.

`/pronos` affiche le classement du serveur. [`/settings`](commands.md#settings) permet de couper les pronos.

## Alerte de fin de partie

À la fin de chaque partie, le bot poste une phrase, plus ou moins moqueuse selon la performance, et une carte par joueur suivi : résultat, place parmi les 10 joueurs, meilleur multikill, KDA, note, CS, dégâts, vision, objets et, en classée, LP gagnés ou perdus. En bas de la carte : l'adversaire au même poste.

![Alerte de fin de partie](images/alerte.png){ width="560" }

**La note sur 10** s'inspire du DPM Score : KDA, farm, or, dégâts, vision, duel avec l'adversaire direct et objectifs. Les dégâts et la vision sont jugés selon la durée de la partie, et les junglers ont leur propre barème (premier clear, carapateurs). En ARAM, elle compare le joueur à son équipe. Un joueur moyen est autour de 5. La **place** (1er à 10e) est le classement de ces notes, les deux équipes confondues. Si le pire joueur de la partie est suivi sur le serveur, le bot le chambre.

Pas de note ni de place en Arène ni dans les modes coopératifs. Les remakes sont ignorés partout.

Sous l'alerte, des boutons ouvrent le **profil** du joueur, les **détails** des 10 joueurs et sa page **DPM.LOL**.

![Bouton Détails](images/details.png){ width="520" }

Un pentakill a droit à une carte animée.

![Pentakill](images/penta.webp){ width="560" loading="lazy" }

## Rangs

Le bot annonce chaque montée ou descente de division, en Solo/Duo et en Flex. Un changement de tier a droit à une bannière animée.

![Changement de tier](images/rang.webp){ width="520" loading="lazy" }

### Nouvelle saison

Quand Riot remet les rangs à zéro, ce n'est pas une descente : pas d'alerte, pas de LP perdus, et la courbe de `/profile` et les objectifs repartent du nouveau rang. Le bot garde le rang final de chacun, en Solo/Duo et en Flex.

## Alerte tilt

À la **4ᵉ défaite d'affilée**, l'alerte de la partie commence par une animation de tilt, une seule fois par série. Seules les parties classées et normales comptent dans les séries.

![Alerte tilt](images/tilt.webp){ width="560" loading="lazy" }

## Panneau en direct

[`/setup_panel`](commands.md#setup_panel-panneau-en-direct) poste un message que le bot met à jour **toutes les 2 minutes** : qui est en game (champion, file, depuis quand), et le classement **Solo/Duo** du serveur avec les LP gagnés ou perdus dans la journée.

## Récap de session

Deux heures après sa dernière partie classée ou normale, le bot résume la session du joueur : ses parties, ses LP, son temps de jeu et un verdict (« il fallait s'arrêter », remontada…).

![Récap de session](images/session.png){ width="520" }

## Bilan LP du jour

Chaque nuit à **0 h 15**, le bot poste les LP gagnés ou perdus par chacun dans la journée, en **Solo/Duo**. [`/settings`](commands.md#settings) permet de le couper.

![Bilan LP du jour](images/daily_lp.png){ width="520" }

## Classement de la semaine

Chaque **lundi à 10 h**, le bot poste le classement de la semaine écoulée : le plus de parties jouées et le plus de victoires. `/leaderboard` l'affiche à tout moment.

Seules les classées et les normales comptent, à partir du moment où le joueur est suivi.

![Podium de la semaine](images/podium.webp){ width="560" loading="lazy" }

## Objectifs de rang

Avec `/goal`, chacun peut se fixer un rang Solo/Duo à atteindre, jusqu'à Maître, avec ou sans date limite. Il faut d'abord lier son compte avec `/add`. Un objectif atteint a droit à son animation, qui remplace l'annonce de la montée.

Chaque jour à **19 h**, le bot fait le point sur la progression de tout le monde. Il mentionne le joueur quand il est tout près de son objectif et quand il l'atteint.

![Objectif atteint](images/goal_reached.webp){ width="520" loading="lazy" }

## Comptes liés aux membres Discord

Sous la réponse de `/add`, chacun peut cliquer sur « C'est mon compte » pour lier son compte. Ça permet de :

- lancer `/history`, `/profile` ou `/champion` sans taper son pseudo ;
- se fixer un objectif de rang ;
- voir qui est qui dans `/list` ;
- être cité par son @ Discord, à la place du pseudo LoL, dans les alertes.

À part pour les objectifs, le bot ne notifie personne.

## Langue

Le bot parle **français** ou **anglais**. Au premier `/setup_channel`, il prend la langue Discord de la personne qui lance la commande ; `/language` la change ensuite pour tout le serveur.

Les descriptions des commandes suivent la langue Discord de chaque membre.
