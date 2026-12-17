---
hide:
  - navigation
---

<p align="center" markdown>![](images/avatar.png){ width="128" }</p>

# BotDiff { style="text-align:center" }

<p align="center"><strong>Le bot Discord qui suit les parties League of Legends de vos amis.</strong></p>

<p align="center" markdown>
[:fontawesome-brands-discord: Ajouter BotDiff à mon serveur](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands){ .md-button .md-button--primary }
[Voir les commandes](commands.md){ .md-button }
</p>

BotDiff prévient quand un joueur lance une partie, puis, à la fin de chaque partie, poste une alerte dans un salon de votre serveur : champion, KDA, CS, dégâts, objets et LP gagnés ou perdus. Il annonce les montées et descentes de rang, les séries de victoires ou de défaites, repère les tilts, raconte la session de chacun quand il arrête de jouer, tient un classement de la semaine et suit les objectifs de rang.

<p align="center" markdown>![Alerte de fin de partie](images/alerte.png){ width="560" }</p>

## Ce que fait BotDiff

<div class="grid" markdown>

<figure markdown>
![Alerte en game](images/live.png)
<figcaption>Alerte quand un ami lance une partie</figcaption>
</figure>

<figure markdown>
![/champion](images/champion.png)
<figcaption><code>/champion</code> : tes stats sur un champion face à ton rang</figcaption>
</figure>

<figure markdown>
![Profil d'un joueur](images/profile.png)
<figcaption><code>/profile</code> : rangs, moyennes, champions favoris</figcaption>
</figure>

<figure markdown>
![Historique](images/history.png)
<figcaption><code>/history</code> : les 5 dernières parties</figcaption>
</figure>

<figure markdown>
![Classement de la semaine](images/leaderboard.png)
<figcaption><code>/leaderboard</code> : le classement de la semaine</figcaption>
</figure>

<figure markdown>
![Objectifs de rang](images/goals.png)
<figcaption><code>/goal</code> : se fixer un objectif de rang</figcaption>
</figure>

<figure markdown>
![Changement de rang](images/rang.png)
<figcaption>Annonce des changements de rang</figcaption>
</figure>

<figure markdown>
![Récap de session](images/session.png)
<figcaption>Récap de session quand un joueur s'arrête</figcaption>
</figure>

<figure markdown>
![Alerte tilt](images/tilt.png)
<figcaption>Alerte tilt après une mauvaise série</figcaption>
</figure>

<figure markdown>
![Détails d'une partie](images/details.png)
<figcaption>Bouton 📊 Détails sous chaque alerte</figcaption>
</figure>

</div>

## Démarrer en 3 étapes

1. [**Invitez BotDiff**](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands) sur votre serveur (il faut la permission « Gérer le serveur »).
2. Dans le salon où vous voulez les alertes, tapez **`/setup_channel`**.
3. Ajoutez chaque joueur à suivre avec **`/add`**, par exemple `/add riot_id:Faker tag:T1`.

C'est tout : la prochaine partie terminée d'un joueur suivi apparaîtra dans le salon. Un doute ? Tapez **`/help`**.

!!! warning "Salon privé : ajoutez le rôle BotDiff"
    Si le salon des alertes est privé (cadenas à côté du nom), ajoutez le rôle **BotDiff** à ses membres :
    *Modifier le salon → Permissions → Ajouter des membres ou des rôles → BotDiff*, avec « Voir le salon »,
    « Envoyer des messages », « Intégrer des liens » et « Joindre des fichiers ».
    Sans ça, les commandes `/` répondent quand même (Discord les affiche sans vérifier l'accès du bot),
    mais les alertes et les commandes `$` n'arrivent jamais. Pour vérifier : tapez `$list` dans le salon, le bot doit répondre.

!!! tip "Slash ou `$`, au choix"
    Toutes les commandes marchent en slash (`/history`) ou avec le préfixe `$`, comme Mudae (`$history Faker#T1`).
    Le bot parle français ou anglais : `/language`.

<p align="center" markdown>
[:fontawesome-brands-discord: Ajouter BotDiff à mon serveur](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2147535872&integration_type=0&scope=bot+applications.commands){ .md-button .md-button--primary }
</p>

## Pour aller plus loin

- [**Commandes**](commands.md) : chaque commande en détail, et comment écrire les arguments avec `$`.
- [**Fonctionnement**](how-it-works.md) : alertes, rangs, tilt, récap de session, classement, objectifs.
- [**Héberger le bot**](installation.md) : faire tourner votre propre instance de BotDiff avec Docker, si vous préférez ne pas utiliser le bot public.
