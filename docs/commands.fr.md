# Commandes

Tape `/` dans Discord : il propose les commandes et leurs paramètres. Ceux entre `[crochets]` sont facultatifs.

Un Riot ID, c'est un pseudo et un tag : `Faker#T1`. Pour un joueur **déjà suivi**, le tag est facultatif.

## Vue d'ensemble

| Commande | À quoi ça sert | Qui peut |
| --- | --- | --- |
| `/help` | Aide et liste des commandes | tout le monde |
| `/add` | Suivre un joueur et lier son compte | tout le monde ([peut être réservé](#settings)) |
| `/remove` | Ne plus suivre un joueur | tout le monde ([peut être réservé](#settings)) |
| `/list` | Liste des joueurs suivis | tout le monde |
| `/unlink` | Délier un compte de son membre | le membre lié, ou un gestionnaire |
| `/history` | 5 dernières parties | tout le monde |
| `/profile` | Rangs, courbe des LP, moyennes, champions favoris | tout le monde |
| `/champion` | Tes stats sur un champion face à la moyenne de ton rang | tout le monde |
| `/compare` | Deux joueurs face à face | tout le monde |
| `/leaderboard` | Classement de la semaine | tout le monde |
| `/recap` | L'année 2026 du serveur en images | tout le monde |
| `/goal` | Objectifs de rang | voir [Objectifs de rang](#objectifs-de-rang) |
| `/pronos` | Classement des pronos | tout le monde |
| `/setup_channel` | Choisir le salon des alertes | gestionnaires |
| `/setup_panel` | Poster un panneau en direct : qui est en game, et le classement | gestionnaires |
| `/language` | Langue du bot sur le serveur | gestionnaires |
| `/settings` | Voir ou changer les réglages du serveur | gestionnaires |
| `/test_alert` | Voir à quoi ressemble une alerte | gestionnaires |

« Gestionnaires » : membres qui ont la permission **Gérer le serveur**.

## Joueurs suivis

### `/add` — suivre un joueur et lier son compte

```
/add riot_id:Faker tag:T1 [member:@Quelqu'un]
```

Ses prochaines parties seront annoncées dans le salon des alertes. Chaque serveur peut suivre jusqu'à **25 joueurs**.

![/add](images/add.png){ width="420" }

**Lier son compte** : clique sur « C'est mon compte ». Plus besoin ensuite de taper ton pseudo dans les autres commandes. Un membre peut avoir plusieurs comptes.

**Plus tard** : le bouton reste sous le message. S'il est introuvable, refais `/add` avec le même pseudo.

**Lier quelqu'un d'autre** : remplis `member`. Il faut la permission « Gérer le serveur ».

### `/remove` — ne plus suivre un joueur

```
/remove riot_id:Faker [tag:T1]
```

Efface aussi ses résultats du classement.

### `/list` — joueurs suivis

![/list](images/list.png){ width="340" }

### `/unlink` — délier un compte

```
/unlink riot_id:Faker [tag:T1]
```

Le joueur reste suivi.

## Stats

Sans pseudo, ces commandes prennent **ton compte lié**. Elles marchent aussi pour un joueur non suivi, à condition de donner son tag.

### `/history` — 5 dernières parties

```
/history [riot_id:Faker] [tag:T1]
```

![/history](images/history.png){ width="420" }

### `/profile` — profil complet

```
/profile [riot_id:Faker] [tag:T1]
```

Rangs, moyennes sur les 10 dernières parties et champions les plus joués. Pour un joueur classé, la carte montre aussi sa courbe de LP en Solo/Duo. Avant le début du suivi, elle est estimée sur les 30 dernières classées, en pointillés.

![/profile](images/profile.png){ width="520" }

### `/champion` — tes stats face à la moyenne de ton rang

```
/champion champion:Ahri [riot_id:Faker] [tag:T1] [rank:Or]
```

Compare tes parties sur ce champion, parmi tes 20 dernières classées Solo/Duo, aux moyennes de [lolalytics](https://lolalytics.com). `rank` permet de choisir un autre rang que le tien.

![/champion](images/champion.png){ width="520" }

### `/compare` — deux joueurs face à face

```
/compare opponent:Faker#T1 [riot_id:Caps#EUW]
```

Compare le rang et les stats des deux joueurs, sur les classées et les normales de leurs 20 dernières parties.

![/compare](images/compare.png){ width="520" }

### `/leaderboard` — classement de la semaine

```
/leaderboard [week:This week|Last week]
```

Voir [ce qui compte](how-it-works.md#classement-de-la-semaine).

![/leaderboard](images/leaderboard.png){ width="520" }

### `/recap` — l'année du serveur

Parties, winrate, temps de jeu, pentas, awards et rangs finaux de 2026, pour tous les joueurs suivis du serveur. Les classées et les normales comptent, même celles jouées avant l'ajout du joueur.

Le bot récupère les parties chez Riot la nuit : il faut quelques nuits pour que le récap soit prêt. En attendant, la commande affiche où il en est.

![/recap](images/recap.png){ width="520" }

### `/pronos` — classement des pronos

Les dix meilleurs du serveur : points, taux de réussite et meilleure série. Voir [les pronos](how-it-works.md#pronos).

## Objectifs de rang

```
/goal action:Fixer mon objectif rank:Or [division:II] [deadline:31/12/2026]
/goal action:Voir un objectif [riot_id:Faker]
/goal action:Tout le serveur
/goal action:Abandonner mon objectif
```

Il faut d'abord **lier son compte** avec [`/add`](#add-suivre-un-joueur-et-lier-son-compte). Le rang va de Fer à Maître ; sans division, c'est IV. Un nouvel objectif remplace l'ancien.

Tout le monde peut voir les objectifs. Un gestionnaire peut aussi fixer ou retirer celui d'un autre membre. Voir [le point quotidien](how-it-works.md#objectifs-de-rang).

![/goal](images/goals.png){ width="460" }

## Administration (gestionnaires)

### `/setup_channel` — salon des alertes

À lancer **dans le salon** qui doit recevoir les alertes. Sans salon, le bot ne suit personne. S'il lui manque une permission, il dit laquelle.

!!! warning "Salon privé : ajoutez le rôle BotDiff"
    Dans *Modifier le salon → Permissions*, ajoutez le rôle **BotDiff**, avec « Voir le salon »,
    « Envoyer des messages », « Intégrer des liens », « Joindre des fichiers » et « Gérer les webhooks ».
    Sans ça, les commandes répondent mais les alertes n'arrivent jamais.

### `/setup_panel` — panneau en direct

```
/setup_panel [salon:#classement] [action:Retirer le panneau]
```

Poste le [panneau en direct](how-it-works.md#panneau-en-direct) dans ce salon, ou dans celui de votre choix. Un seul panneau par serveur : relancer la commande le déplace.

Si le message est supprimé, le bot le reposte. Pour s'en débarrasser : `action:Retirer le panneau`.

### `/language` — langue du bot

```
/language language:English
```

Français ou anglais, pour tout le serveur.

### `/settings` — réglages du serveur { #settings }

Sans paramètre, affiche les réglages.

```
/settings réglage:Alertes de début de partie valeur:Désactivé
```

| Réglage | Par défaut | Effet |
| --- | --- | --- |
| Ajout et retrait réservés aux gestionnaires | désactivé | Seuls les gestionnaires peuvent ajouter ou retirer des joueurs |
| Bilan LP du jour | activé | Poste le [bilan LP](how-it-works.md#bilan-lp-du-jour) chaque nuit |
| Alertes de début de partie | activé | Annonce les parties qui commencent |
| Pronos win ou lose | activé | Ajoute les boutons de vote sous ces alertes |

### `/test_alert` — tester une alerte

```
/test_alert [riot_id:Faker] [tag:T1] [alert:Pentakill]
```

Simule n'importe quelle alerte : victoire, défaite, pentakill, début de partie, montée, descente, objectif, tilt, récaps, classement…

Sans joueur, l'exemple est fictif. Avec un joueur, « Fin de partie » et « Récap de session » reprennent sa dernière partie ou session ; les autres alertes sont fictives, à son nom. Rien n'est compté dans le classement.
