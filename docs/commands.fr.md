# Commandes

Chaque commande existe en **deux versions** :

- **slash** : on tape `/`, Discord propose les commandes et remplit les paramètres un par un ;
- **préfixe `$`** (comme Mudae) : on tape tout sur une ligne, par exemple `$history Faker#T1`.

Les deux font exactement la même chose, avec les mêmes réponses. **Toutes** les commandes du tableau marchent avec `$`.

## Vue d'ensemble

| Slash | Avec `$` | À quoi ça sert | Qui peut |
| --- | --- | --- | --- |
| `/help` | `$help` | Comment marche le bot et liste des commandes | tout le monde |
| `/add` | `$add Faker#T1` | Suivre un joueur | tout le monde ([peut être réservé](#settings)) |
| `/remove` | `$remove Faker` | Ne plus suivre un joueur | tout le monde ([peut être réservé](#settings)) |
| `/list` | `$list` | Liste des joueurs suivis | tout le monde |
| `/link` | `$link Faker` | Lier un compte suivi à un membre Discord | tout le monde (soi-même) |
| `/unlink` | `$unlink Faker` | Retirer cette liaison | le membre lié, ou un gestionnaire |
| `/history` | `$history` | 5 dernières parties | tout le monde |
| `/profile` | `$profile` | Rangs, courbe des LP, moyennes, champions favoris | tout le monde |
| `/champion` | `$champion Ahri` | Tes stats sur un champion face à la moyenne de ton rang | tout le monde |
| `/leaderboard` | `$leaderboard` | Classement de la semaine | tout le monde |
| `/goal` | `$goal set gold II` | Objectifs de rang : se fixer, voir, tout le serveur, abandonner | voir [Objectifs de rang](#objectifs-de-rang) |
| `/setup_channel` | `$setup_channel` | Choisir le salon des alertes | gestionnaires |
| `/language` | `$language en` | Langue du bot sur le serveur | gestionnaires |
| `/settings` | `$settings managers_only on` | Voir ou changer les réglages du serveur | gestionnaires |
| `/test_alert` | `$test_alert` | Tester le rendu d'une alerte (fin de partie ou récap de session) | gestionnaires |

« Gestionnaires » : membres qui ont la permission **Gérer le serveur**. Pour les commandes slash, ces permissions se changent dans *Paramètres du serveur → Intégrations → BotDiff* ; les commandes `$` vérifient toujours « Gérer le serveur ».

## `/help` — aide

```
/help
$help
```

Ce que fait le bot, comment démarrer, la liste des commandes, un lien vers cette documentation et un bouton pour voter pour le bot sur Top.gg. Utilisable par tout le monde, aussi en message privé (en slash), même avant la configuration du serveur. En slash, toi seul vois la réponse.

Mentionner simplement le bot (`@BotDiff`) marche aussi : il renvoie vers `/help`.

## Écrire un Riot ID avec `$`

Un Riot ID, c'est un pseudo et un tag : `Faker#T1`. Trois façons de l'écrire :

| Écriture | Exemple | Quand l'utiliser |
| --- | --- | --- |
| `Pseudo#TAG` | `$history Hide on bush#KR1` | Toujours possible, et la seule simple si le pseudo contient des espaces |
| `Pseudo TAG` | `$history Faker T1` | Pseudo sans espace |
| `"Pseudo" TAG` | `$history "Hide on bush" KR1` | Les guillemets regroupent un argument |

Pour un joueur **déjà suivi**, le tag est facultatif : `$remove Faker` suffit, le bot retrouve le tag. Si plusieurs joueurs suivis ont le même pseudo, il demande de préciser.

Si un argument manque ou est invalide, le bot répond avec la façon d'utiliser la commande, par exemple ``Utilisation : `$add <Pseudo#TAG> [member]` ``.

Pour `/goal`, l'action vient juste après : `$goal set gold`, `$goal show`, `$goal all`, `$goal remove`. `$goal` seul rappelle comment l'utiliser.

Dans les commandes où le Riot ID n'est pas le premier argument (`$goal set gold II Faker#T1`, `$goal show Faker#T1`), il s'écrit forcément `Pseudo#TAG`, sans espace dans le pseudo.

Les messages qui commencent par `$` mais ne sont pas une commande du bot (`$wa` de Mudae, par exemple) sont ignorés.

## Gestion des joueurs suivis

### `/add` — suivre un joueur

```
/add riot_id:Faker tag:T1 [member:@Quelqu'un]
$add Faker#T1
$add Faker#T1 @Quelqu'un
```

Le bot vérifie que le compte existe chez Riot, puis l'ajoute au suivi de ce serveur. Avec un membre, le compte lui est aussi lié (voir `/link`). Le tag est obligatoire ici, puisque le joueur n'est pas encore suivi. Majuscules ou minuscules, peu importe : le bot utilise le nom exact donné par Riot.

Chaque serveur peut suivre jusqu'à **25 joueurs** (limite fixée par l'hébergeur du bot, voir [Installation](installation.md#configuration-env)). Au-delà, il faut d'abord en retirer un avec `/remove`.

À partir de là, chaque partie terminée par ce joueur déclenche une alerte dans le salon choisi avec `/setup_channel`. Les parties jouées **avant** l'ajout ne sont pas récupérées.

### `/remove` — ne plus suivre un joueur

```
/remove riot_id:Faker [tag:T1]
$remove Faker
$remove Faker#T1
```

Retire le joueur du suivi **et efface ses résultats** du classement. Sa courbe de LP est effacée aussi, sauf si un autre serveur le suit encore.

### `/list` — joueurs suivis

```
/list
$list
```

Affiche les joueurs suivis sur le serveur, avec le membre Discord lié à chacun.

![/list](images/list.png){ width="340" }

### `/link` — lier un compte à un membre Discord

```
/link riot_id:Faker [tag:T1] [member:@Quelqu'un]
$link Faker                 → lie Faker à toi
$link Faker#T1 @Quelqu'un   → lie Faker à quelqu'un d'autre
```

Un compte lié permet d'utiliser `/history` et `/profile` sans rien taper. Règles :

- chacun peut lier un compte **à soi-même** ;
- lier un compte à **quelqu'un d'autre**, ou reprendre un compte déjà lié à un autre membre, demande « Gérer le serveur » ;
- un membre peut avoir plusieurs comptes, un compte n'a qu'un membre par serveur.

Les messages du bot citent les membres sans les notifier.

### `/unlink` — retirer la liaison

```
/unlink riot_id:Faker [tag:T1]
$unlink Faker
```

Possible pour le membre lié lui-même, ou pour un gestionnaire.

## Consultation

### `/history` — 5 dernières parties

```
/history [riot_id:Faker] [tag:T1]
$history              → ton compte lié
$history Faker        → un joueur suivi
$history Faker#T1     → n'importe quel joueur
```

Une ligne par partie : résultat, champion, KDA, CS, file et durée. Bouton vers DPM.LOL.

![/history](images/history.png){ width="420" }

Sans pseudo, la commande prend **ton compte lié** (s'il y en a plusieurs, il faut préciser lequel). Elle marche aussi pour des joueurs non suivis, à condition de donner le tag.

### `/profile` — profil complet

```
/profile [riot_id:Faker] [tag:T1]
$profile
$profile Faker#T1
```

Niveau, rang Solo/Duo et Flex (LP, victoires, défaites, winrate), moyennes sur les 10 dernières parties (KDA, CS/min, dégâts) et 3 champions les plus joués. Mêmes règles que `/history` pour le pseudo.

Pour un joueur **suivi sur le serveur**, la carte montre aussi ses LP : gains ou pertes sur 30 et 7 jours, pic, et la **courbe des LP**. Chaque ligne pointillée est un tier, et la courbe prend la couleur du tier traversé. Les classées sont espacées régulièrement, quel que soit le temps passé entre deux.

- Riot ne donne que le rang actuel, pas le passé : la courbe commence quand le bot suit le joueur, et se complète après chaque classée. Tant qu'il n'y a pas 30 jours d'historique, la variation est comptée depuis le premier point.
- C'est la courbe Solo/Duo ; la Flex n'a pas de courbe.
- Le **pic** est le plus haut rang vu par le bot, pas forcément celui de la saison.

![/profile](images/profile.png){ width="520" }

### `/champion` — tes stats sur un champion face à la moyenne de ton rang

```
/champion champion:Ahri [riot_id:Faker] [tag:T1] [rank:Gold]
$champion Ahri
$champion Lee Sin
$champion Ahri Faker#T1
$champion "Lee Sin" "Hide on bush#KR1"
$champion Ahri diamond          → comparé aux joueurs Diamond
$champion Ahri Faker#T1 gold
```

Compare tes moyennes par partie sur le champion à celles des joueurs de ton rang Solo/Duo, au poste où tu le joues le plus. Les moyennes viennent de [lolalytics](https://lolalytics.com) (patch actuel, Solo/Duo).

- **Tes parties** : celles sur ce champion parmi tes **20 dernières classées Solo/Duo** (les remakes ne comptent pas).
- **Stats comparées** : KDA, kills, morts, assists, CS, dégâts aux champions, or. 🟢 mieux que la moyenne, 🔴 moins bien, ⚪ à moins de 5 % (pour les morts, moins c'est mieux).
- **Choisir le rang** : `rank` (`rang` si ton Discord est en français) compare à un autre rang, d'Iron à Challenger. Avec `$`, il se met en dernier ; pour un joueur dont le pseudo ou le tag est un rang, écris `Gold#EUW`.
- **Non classé** : sans rang choisi, comparaison avec tous les rangs.
- Pas de vision : lolalytics ne la donne pas.
- Le nom du champion se tape comme on veut : `wukong`, `leesin`, `Lee Sin`, ou juste le début s'il n'y a pas d'ambiguïté (`lee`). Avec `$`, un pseudo qui contient des espaces se met entre guillemets.

Si lolalytics est injoignable ou change sa page, la commande le dit au lieu d'afficher des chiffres faux.

![/champion](images/champion.png){ width="520" }

### `/leaderboard` — classement de la semaine

```
/leaderboard [week:This week|Last week]
$leaderboard                    → semaine en cours
$leaderboard last week          → semaine dernière
$leaderboard semaine dernière   → pareil
$leaderboard 1                  → pareil
```

Deux classements : le plus de parties jouées, et le plus de victoires (à égalité, le meilleur winrate). Détails dans [Fonctionnement](how-it-works.md#classement-de-la-semaine).

![/leaderboard](images/leaderboard.png){ width="520" }

## Objectifs de rang

Une seule commande, `/goal`, pour ne pas encombrer la liste des commandes de Discord. Son premier paramètre, **action**, est proposé par Discord :

| Action | `$` | Rôle | Qui |
| --- | --- | --- | --- |
| Fixer mon objectif | `$goal set gold II` | Se fixer un objectif de rang | soi-même (gestionnaires : tout compte lié) |
| Voir un objectif | `$goal show` | Où on en est de son objectif | tout le monde |
| Tout le serveur | `$goal all` | Tous les objectifs du serveur | tout le monde |
| Abandonner mon objectif | `$goal remove` | Abandonner son objectif | soi-même (gestionnaires : tout compte lié) |

Il faut d'abord avoir **lié son compte** avec `/link`. Le fonctionnement (point quotidien, alertes) est détaillé dans [Fonctionnement](how-it-works.md#objectifs-de-rang).

### Fixer mon objectif

```
/goal action:Fixer mon objectif rank:Gold [division:II] [deadline:31/12/2026] [riot_id:Faker] [tag:T1]
$goal set gold                   → Gold IV
$goal set platinum II            → Platinum II
$goal set emerald IV 31/12       → avant le 31 décembre
$goal set master                 → pas de division pour Master
$goal set gold II Faker#T1       → pour un autre compte lié (gestionnaires)
```

- **Rang** : de Iron à Master. **Division** : IV par défaut.
- **Date limite** facultative : `31/12`, `31/12/2026` ou `2026-12-31`.
- Sans pseudo, l'objectif concerne ton compte lié (s'il y en a plusieurs, précise lequel). Un gestionnaire peut fixer l'objectif de n'importe quel compte, à condition qu'il soit lié à un membre.
- Refusé si le joueur a déjà atteint ce rang. Un nouvel objectif remplace l'ancien.
- Le bot commente l'objectif, de plus en plus moqueur avec la distance : formalité (moins d'une division), raisonnable, ambitieux, « l'espoir fait vivre », fou, délirant (Iron → Master). Un joueur non classé qui vise Diamond ou plus se fait traiter de fou, et une date limite intenable (plus de 8 victoires par jour) a son propre commentaire. Une centaine de formulations par niveau.

### Voir un objectif

```
/goal action:Voir un objectif [riot_id:Faker] [tag:T1]
$goal show             → tes objectifs
$goal show Faker#T1    → celui d'un joueur suivi
```

Progression, LP restants, nombre de victoires estimé, temps restant avant la date limite.

### Abandonner mon objectif

```
/goal action:Abandonner mon objectif [riot_id:Faker] [tag:T1]
$goal remove
```

Mêmes droits que pour fixer un objectif.

### Tout le serveur

```
/goal action:Tout le serveur
$goal all
```

Les objectifs en cours sur le serveur, avec la progression de chacun.

![/goals](images/goals.png){ width="460" }

## Administration (gestionnaires)

### `/setup_channel` — salon des alertes

```
/setup_channel
$setup_channel
```

À lancer **dans le salon** qui doit recevoir les alertes de fin de partie, les changements de rang et le récap du lundi. Sans salon configuré, le bot ne suit personne sur le serveur.
Le bot vérifie qu'il peut poster dans le salon : s'il lui manque une permission, il refuse et dit laquelle.

La première fois, le bot enregistre aussi la langue du serveur : français si ton Discord est en français, anglais sinon (toujours français avec `$setup_channel`). `/language` la change.

!!! warning "Salon privé : ajoutez le rôle BotDiff"
    Si le salon des alertes est privé (cadenas à côté du nom), ajoutez le rôle **BotDiff** à ses membres :
    *Modifier le salon → Permissions → Ajouter des membres ou des rôles → BotDiff*, avec « Voir le salon »,
    « Envoyer des messages », « Intégrer des liens » et « Joindre des fichiers ».
    Sans ça, les commandes `/` répondent quand même (Discord les affiche sans vérifier l'accès du bot),
    mais les alertes et les commandes `$` n'arrivent jamais. Pour vérifier : tapez `$list` dans le salon, le bot doit répondre.

### `/language` — langue du bot

```
/language language:English
$language en          $language English
$language fr          $language Français
```

Passe tous les messages du bot en anglais ou en français, pour tout le serveur. Sans cette commande, la langue du serveur est celle enregistrée par le premier `/setup_channel` ([détails](how-it-works.md#langue)). Les descriptions des commandes slash, elles, suivent la langue du Discord de chacun.

### `/settings` — réglages du serveur { #settings }

```
/settings                                   → affiche les réglages
/settings réglage:Ajout et retrait réservés aux gestionnaires valeur:Activé
$settings
$settings managers_only on
```

| Réglage | Avec `$` | Par défaut | Effet |
| --- | --- | --- | --- |
| Ajout et retrait réservés aux gestionnaires | `managers_only` | désactivé | `/add` et `/remove` (et `$add`, `$remove`) demandent la permission « Gérer le serveur ». Utile sur un gros serveur |
| Alertes de début de partie | `live_alerts` | activé | Désactivé : plus d'alerte quand un joueur lance une partie. Les alertes de fin de partie et le reste ne changent pas |

### `/test_alert` — tester une alerte

```
/test_alert [riot_id:Faker] [tag:T1] [alert:Fin de partie|Récap de session]
$test_alert                    → exemple avec une partie fictive
$test_alert session            → exemple de récap de session
$test_alert Faker#T1
$test_alert Faker#T1 session
```

Sans joueur, le bot poste un **exemple** avec un joueur et une partie fictifs : pratique pour voir tout de suite à quoi ressemble une alerte. Si le joueur n'a pas de partie récente, le bot le dit et montre aussi l'exemple. Le tag est facultatif si le joueur est suivi.

- **Fin de partie** (par défaut) : poste l'alerte de la dernière partie du joueur, comme si elle venait de se terminer. Ne compte pas dans le classement.
- **Récap de session** : poste le récap de la dernière session du joueur, d'après ses 10 dernières parties chez Riot, même si elle n'est pas finie. Sans les LP (le bot ne les connaît que pour les parties qu'il a suivies), et sans rien changer au vrai récap.
