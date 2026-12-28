# Commandes

Tape `/` dans Discord : il propose les commandes et remplit les paramètres un par un.

Un Riot ID, c'est un pseudo et un tag (`Faker#T1`), à mettre dans deux paramètres (`riot_id:Faker tag:T1`) ou dans un seul (`riot_id:Faker#T1`). Pour un joueur **déjà suivi**, le tag est facultatif : le bot le retrouve. Si plusieurs joueurs suivis ont le même pseudo, il demande de préciser.

## Vue d'ensemble

| Commande | À quoi ça sert | Qui peut |
| --- | --- | --- |
| `/help` | Comment marche le bot et liste des commandes | tout le monde |
| `/add` | Suivre un joueur | tout le monde ([peut être réservé](#settings)) |
| `/remove` | Ne plus suivre un joueur | tout le monde ([peut être réservé](#settings)) |
| `/list` | Liste des joueurs suivis | tout le monde |
| `/link` | Lier un compte à un membre Discord | tout le monde (soi-même) |
| `/unlink` | Retirer cette liaison | le membre lié, ou un gestionnaire |
| `/history` | 5 dernières parties | tout le monde |
| `/profile` | Rangs, courbe des LP, moyennes, champions favoris | tout le monde |
| `/champion` | Tes stats sur un champion face à la moyenne de ton rang | tout le monde |
| `/compare` | Deux joueurs face à face | tout le monde |
| `/leaderboard` | Classement de la semaine | tout le monde |
| `/goal` | Objectifs de rang : se fixer, voir, tout le serveur, abandonner | voir [Objectifs de rang](#objectifs-de-rang) |
| `/setup_channel` | Choisir le salon des alertes | gestionnaires |
| `/language` | Langue du bot sur le serveur | gestionnaires |
| `/settings` | Voir ou changer les réglages du serveur | gestionnaires |
| `/test_alert` | Tester le rendu d'une alerte (fin de partie ou récap de session) | gestionnaires |

« Gestionnaires » : membres qui ont la permission **Gérer le serveur**. Ces permissions se changent dans *Paramètres du serveur → Intégrations → BotDiff*.

## `/help` — aide

```
/help
```

Ce que fait le bot, comment démarrer, la liste des commandes, un lien vers cette documentation et un bouton pour voter pour le bot sur Top.gg. Utilisable par tout le monde, aussi en message privé, même avant la configuration du serveur. Toi seul vois la réponse.

Mentionner simplement le bot (`@BotDiff`) marche aussi : il renvoie vers `/help`.

## Gestion des joueurs suivis

### `/add` — suivre un joueur

```
/add riot_id:Faker tag:T1 [member:@Quelqu'un]
```

Le bot vérifie que le compte existe chez Riot, puis l'ajoute au suivi de ce serveur. Avec un membre, le compte lui est aussi lié (voir `/link`). Le tag (à part, ou dans `Faker#T1`) est obligatoire ici, puisque le joueur n'est pas encore suivi. Majuscules ou minuscules, peu importe : le bot utilise le nom exact donné par Riot.

Chaque serveur peut suivre jusqu'à **25 joueurs** (limite fixée par l'hébergeur du bot, voir [Installation](installation.md#configuration-env)). Au-delà, il faut d'abord en retirer un avec `/remove`.

À partir de là, chaque partie terminée par ce joueur déclenche une alerte dans le salon choisi avec `/setup_channel`. Les parties jouées **avant** l'ajout ne sont pas récupérées.

### `/remove` — ne plus suivre un joueur

```
/remove riot_id:Faker [tag:T1]
```

Retire le joueur du suivi **et efface ses résultats** du classement. Sa courbe de LP est effacée aussi, sauf si un autre serveur le suit encore.

### `/list` — joueurs suivis

```
/list
```

Affiche les joueurs suivis sur le serveur, avec le membre Discord lié à chacun.

![/list](images/list.png){ width="340" }

### `/link` — lier un compte à un membre Discord

```
/link riot_id:Faker [tag:T1] [member:@Quelqu'un]
```

Pas encore suivi ? Le compte est ajouté en même temps, avec les mêmes règles que `/add` (tag obligatoire, limite de joueurs, réglages du serveur). Pas besoin de lancer `/add` avant.

Un compte lié permet d'utiliser `/history` et `/profile` sans rien taper. Règles :

- chacun peut lier un compte **à soi-même** ;
- lier un compte à **quelqu'un d'autre**, ou reprendre un compte déjà lié à un autre membre, demande « Gérer le serveur » ;
- un membre peut avoir plusieurs comptes, un compte n'a qu'un membre par serveur.

Les messages du bot citent les membres sans les notifier.

### `/unlink` — retirer la liaison

```
/unlink riot_id:Faker [tag:T1]
```

Possible pour le membre lié lui-même, ou pour un gestionnaire.

## Consultation

### `/history` — 5 dernières parties

```
/history [riot_id:Faker] [tag:T1]
```

Pour chaque partie : résultat, champion, KDA, [note sur 10](how-it-works.md#alerte-de-fin-de-partie), file et durée. Bouton vers DPM.LOL.

![/history](images/history.png){ width="420" }

Sans pseudo, la commande prend **ton compte lié** (s'il y en a plusieurs, il faut préciser lequel). Elle marche aussi pour des joueurs non suivis, à condition de donner le tag.

### `/profile` — profil complet

```
/profile [riot_id:Faker] [tag:T1]
```

Niveau, rang Solo/Duo et Flex (LP, victoires, défaites, winrate), moyennes sur les 10 dernières parties (KDA, CS/min, dégâts) et icônes des 3 champions les plus joués. Mêmes règles que `/history` pour le pseudo.

Pour un joueur **suivi sur le serveur**, la carte montre aussi ses LP : gains ou pertes sur 30 et 7 jours, pic, et la **courbe des LP**. Chaque ligne pointillée est un tier, et la courbe prend la couleur du tier traversé. Les classées sont espacées régulièrement, quel que soit le temps passé entre deux.

- Riot ne donne que le rang actuel, pas le passé : la courbe commence quand le bot suit le joueur, et se complète après chaque classée. Tant qu'il n'y a pas 30 jours d'historique, la variation est comptée depuis le premier point.
- C'est la courbe Solo/Duo ; la Flex n'a pas de courbe.
- Le **pic** est le plus haut rang vu par le bot, pas forcément celui de la saison.

![/profile](images/profile.png){ width="520" }

### `/champion` — tes stats sur un champion face à la moyenne de ton rang

```
/champion champion:Ahri [riot_id:Faker] [tag:T1] [rank:Gold]
```

Compare tes moyennes par partie sur le champion à celles des joueurs de ton rang Solo/Duo, au poste où tu le joues le plus. Les moyennes viennent de [lolalytics](https://lolalytics.com) (patch actuel, Solo/Duo).

- **Tes parties** : celles sur ce champion parmi tes **20 dernières classées Solo/Duo** (les remakes ne comptent pas).
- **Stats comparées** : KDA, kills, morts, assists, CS, dégâts aux champions, or. La barre part de la moyenne : verte si tu fais mieux, rouge si tu fais moins bien, blanche à moins de 5 % (pour les morts, moins c'est mieux).
- **Choisir le rang** : `rank` (`rang` si ton Discord est en français) compare à un autre rang, d'Iron à Challenger.
- **Non classé** : sans rang choisi, comparaison avec tous les rangs.
- Pas de vision : lolalytics ne la donne pas.
- Le nom du champion se tape comme on veut : `wukong`, `leesin`, `Lee Sin`, ou juste le début s'il n'y a pas d'ambiguïté (`lee`).

Si lolalytics est injoignable ou change sa page, la commande le dit au lieu d'afficher des chiffres faux.

![/champion](images/champion.png){ width="520" }

### `/compare` — deux joueurs face à face

```
/compare opponent:Faker#T1 [riot_id:Caps#EUW]
```

Compare deux joueurs sur sept points : rang Solo/Duo, winrate, KDA, CS/min, dégâts, vision et [note moyenne](how-it-works.md#alerte-de-fin-de-partie). Le bot rend son verdict, avec une carte : leurs **champions les plus joués**, le score final, et une barre pour chaque stat. La meilleure valeur est en vert, et la barre penche vers ce joueur.

- Sans `riot_id`, c'est **ton compte lié** contre l'adversaire (`adversaire` si ton Discord est en français).
- Le tag se met dans le nom (`Faker#T1`). Il est facultatif pour un joueur suivi dont le pseudo est unique sur le serveur.
- **Parties comptées** : les classées et les normales parmi les **20 dernières parties** de chacun. Ni ARAM, ni Arène, ni remakes.
- S'ils se sont affrontés dans ces parties, le score de leurs face-à-face est affiché.

![/compare](images/compare.png){ width="520" }

### `/leaderboard` — classement de la semaine

```
/leaderboard [week:This week|Last week]
```

Deux classements : le plus de parties jouées, et le plus de victoires (à égalité, le meilleur winrate). Détails dans [Fonctionnement](how-it-works.md#classement-de-la-semaine).

![/leaderboard](images/leaderboard.png){ width="520" }

## Objectifs de rang

Une seule commande, `/goal`, pour ne pas encombrer la liste des commandes de Discord. Son premier paramètre, **action**, est proposé par Discord :

| Action | Rôle | Qui |
| --- | --- | --- |
| Fixer mon objectif | Se fixer un objectif de rang | soi-même (gestionnaires : tout compte lié) |
| Voir un objectif | Où on en est de son objectif | tout le monde |
| Tout le serveur | Tous les objectifs du serveur | tout le monde |
| Abandonner mon objectif | Abandonner son objectif | soi-même (gestionnaires : tout compte lié) |

Il faut d'abord avoir **lié son compte** avec `/link`. Le fonctionnement (point quotidien, alertes) est détaillé dans [Fonctionnement](how-it-works.md#objectifs-de-rang).

### Fixer mon objectif

```
/goal action:Fixer mon objectif rank:Gold [division:II] [deadline:31/12/2026] [riot_id:Faker] [tag:T1]
```

- **Rang** : de Iron à Master. **Division** : IV par défaut.
- **Date limite** facultative : `31/12`, `31/12/2026` ou `2026-12-31`.
- Sans pseudo, l'objectif concerne ton compte lié (s'il y en a plusieurs, précise lequel). Un gestionnaire peut fixer l'objectif de n'importe quel compte, à condition qu'il soit lié à un membre.
- Refusé si le joueur a déjà atteint ce rang. Un nouvel objectif remplace l'ancien.
- Le bot commente l'objectif, de plus en plus moqueur avec la distance : formalité (moins d'une division), raisonnable, ambitieux, « l'espoir fait vivre », fou, délirant (Iron → Master). Un joueur non classé qui vise Diamond ou plus se fait traiter de fou, et une date limite intenable (plus de 8 victoires par jour) a son propre commentaire. Des dizaines de formulations par niveau.

### Voir un objectif

```
/goal action:Voir un objectif [riot_id:Faker] [tag:T1]
```

Rang actuel, progression, date limite, et une phrase du bot sur la suite.

### Abandonner mon objectif

```
/goal action:Abandonner mon objectif [riot_id:Faker] [tag:T1]
```

Mêmes droits que pour fixer un objectif.

### Tout le serveur

```
/goal action:Tout le serveur
```

Les objectifs en cours sur le serveur, avec la progression de chacun.

![/goals](images/goals.png){ width="460" }

## Administration (gestionnaires)

### `/setup_channel` — salon des alertes

```
/setup_channel
```

À lancer **dans le salon** qui doit recevoir les alertes de fin de partie, les changements de rang et le récap du lundi. Sans salon configuré, le bot ne suit personne sur le serveur.
Le bot vérifie qu'il peut poster dans le salon : s'il lui manque une permission, il refuse et dit laquelle.

La première fois, le bot enregistre aussi la langue du serveur : français si ton Discord est en français, anglais sinon. `/language` la change.

!!! warning "Salon privé : ajoutez le rôle BotDiff"
    Si le salon des alertes est privé (cadenas à côté du nom), ajoutez le rôle **BotDiff** à ses membres :
    *Modifier le salon → Permissions → Ajouter des membres ou des rôles → BotDiff*, avec « Voir le salon »,
    « Envoyer des messages », « Intégrer des liens » et « Joindre des fichiers ».
    Sans ça, les commandes `/` répondent quand même (Discord les affiche sans vérifier l'accès du bot),
    mais les alertes n'arrivent jamais. Pour vérifier : relancez `/setup_channel` dans le salon, le bot dit s'il lui manque une permission.

### `/language` — langue du bot

```
/language language:English
```

Passe tous les messages du bot en anglais ou en français, pour tout le serveur. Sans cette commande, la langue du serveur est celle enregistrée par le premier `/setup_channel` ([détails](how-it-works.md#langue)). Les descriptions des commandes slash, elles, suivent la langue du Discord de chacun.

### `/settings` — réglages du serveur { #settings }

```
/settings                                   → affiche les réglages
/settings réglage:Ajout et retrait réservés aux gestionnaires valeur:Activé
```

| Réglage | Par défaut | Effet |
| --- | --- | --- |
| Ajout et retrait réservés aux gestionnaires | désactivé | `/add` et `/remove` demandent la permission « Gérer le serveur », comme `/link` pour un compte pas encore suivi. Utile sur un gros serveur |
| Bilan LP du jour | activé | Désactivé : plus de [bilan LP](how-it-works.md#bilan-lp-du-jour) posté après minuit |
| Alertes de début de partie | activé | Désactivé : plus d'alerte quand un joueur lance une partie. Les alertes de fin de partie et le reste ne changent pas |

### `/test_alert` — tester une alerte

```
/test_alert [riot_id:Faker] [tag:T1] [alert:Fin de partie|Récap de session]
```

Sans joueur, le bot poste un **exemple** avec un joueur et une partie fictifs : pratique pour voir tout de suite à quoi ressemble une alerte. Si le joueur n'a pas de partie récente, le bot le dit et montre aussi l'exemple. Le tag est facultatif si le joueur est suivi.

- **Fin de partie** (par défaut) : poste l'alerte de la dernière partie du joueur, comme si elle venait de se terminer. Ne compte pas dans le classement.
- **Récap de session** : poste le récap de la dernière session du joueur, d'après ses 10 dernières parties chez Riot, même si elle n'est pas finie. Sans les LP (le bot ne les connaît que pour les parties qu'il a suivies), et sans rien changer au vrai récap.
