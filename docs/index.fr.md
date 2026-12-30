---
template: home.html
hide:
  - navigation
  - toc
home:
  title:
    - Vos amis feedent.
    - Tout le serveur est au courant.
  lead: >-
    BotDiff suit les parties League of Legends de vos amis et raconte tout sur votre serveur Discord :
    les victoires, les montées de rang, et surtout les Yasuo en 1/11.
  invite: Ajouter à Discord
  commands: Voir les commandes
  note: Gratuit et open source, en français et en anglais.
  demo:
    label: Exemple de messages de BotDiff dans un salon Discord
    channel: alertes-lol
    player: Tobi#EUW
    start:
      time: Aujourd'hui à 21:12
      text: "🎮 <b>Tobi</b> lance une game. Le LP, ça ne se gagne pas tout seul."
      alt: "Yasuo, Argent I, 3 défaites d'affilée"
    end:
      time: Aujourd'hui à 21:40
      text: "💀 <b>Tobi</b> a tout donné. Surtout des golds."
      alt: "Yasuo, défaite, 1 / 11 / 3, −18 LP, 4 défaites d'affilée"
    tilt:
      time: Aujourd'hui à 21:40
      text: "🚨 4 défaites d'affilée : <b>Tobi</b>, la file classée te dit d'aller dormir."
  features_title: Tout ce qu'il faut pour juger vos amis
  features:
    - - title: Une alerte à chaque partie
        text: Champion, KDA, note, objets et LP. Les amis qui jouent ensemble partagent la même alerte.
        image: alerte
        alt: Alerte de fin de partie pour deux joueurs qui ont gagné ensemble
      - title: Les montées et les descentes
        text: La montée a droit à son annonce. La chute aussi.
        image: rang
        alt: Annonce d'un passage d'Or I à Platine IV
      - title: Le récap de session
        text: Quand un joueur s'arrête, BotDiff raconte comment s'est passée la soirée.
        image: session
        alt: "Récap de session : 2 victoires, 4 défaites"
      - title: Toute la partie en un clic
        text: Le bouton Détails, sous chaque alerte, montre les dix joueurs.
        image: details
        alt: Champions, KDA et dégâts des dix joueurs d'une partie
      - title: Le bilan LP du jour
        text: Chaque nuit, qui a gagné des LP, qui en a offert.
        image: daily_lp
        alt: LP gagnés et perdus dans la journée par quatre joueurs
    - - title: Le classement de la semaine
        text: Qui a le plus joué, qui a le plus gagné, et qui aurait dû s'arrêter.
        image: leaderboard
        alt: Classement de la semaine, par parties et par victoires
      - title: Les objectifs de rang
        text: Chacun annonce son objectif avec /goal, et le serveur suit sa progression.
        image: goals
        alt: Progression de trois joueurs vers leur objectif de rang
      - title: Vos stats face à votre rang
        text: /champion compare vos parties à la moyenne des joueurs de votre niveau.
        image: champion
        alt: Stats sur Ahri comparées à la moyenne du rang
      - title: Deux joueurs face à face
        text: /compare règle les débats, chiffres à l'appui.
        image: compare
        alt: Comparaison de deux joueurs sur sept points
      - title: Les dernières parties
        text: /history affiche les cinq dernières parties d'un joueur.
        image: history
        alt: Les cinq dernières parties d'un joueur
---

## Démarrer en 3 étapes

1. [**Invitez BotDiff**](https://discord.com/oauth2/authorize?client_id=1483480810429485146&permissions=2684406784&integration_type=0&scope=bot+applications.commands) sur votre serveur (il faut la permission « Gérer le serveur »).
2. Dans le salon où vous voulez les alertes, tapez **`/setup_channel`**.
3. Ajoutez chaque joueur à suivre avec **`/add`**, par exemple `/add riot_id:Hide on bush tag:KR1`.

C'est tout : la prochaine partie terminée d'un joueur suivi apparaîtra dans le salon. Pour voir tout de suite à quoi ressemble une alerte, tapez **`/test_alert`**. Un doute ? Tapez **`/help`**.

!!! warning "Salon privé : ajoutez le rôle BotDiff"
    Dans *Modifier le salon → Permissions*, ajoutez le rôle **BotDiff**, avec « Voir le salon »,
    « Envoyer des messages », « Intégrer des liens », « Joindre des fichiers » et « Gérer les webhooks ».
    Sans ça, les commandes répondent mais les alertes n'arrivent jamais.

## Questions fréquentes

??? question "C'est gratuit ?"
    Oui. Le [code source](https://github.com/obitw/botdiff) est public lui aussi, et vous pouvez [héberger le bot vous-même](installation.md).

??? question "Quelles permissions demande-t-il ?"
    Voir les salons, envoyer des messages, intégrer des liens, joindre des fichiers, utiliser les commandes slash et gérer les webhooks (pour envoyer les alertes au nom du joueur). Il ne demande pas à être administrateur.

??? question "Peut-on empêcher tout le monde d'ajouter des joueurs ?"
    Oui : `/settings` réserve `/add` et `/remove` aux personnes qui gèrent le serveur. Il permet aussi de couper l'alerte de début de partie.

??? question "Quelle langue parle le bot ?"
    Français ou anglais : il prend la langue Discord de la personne qui lance `/setup_channel`, et `/language` la change à tout moment.

??? question "Comment arrêter de suivre un joueur ?"
    Avec `/remove`. Ses parties et son objectif sur votre serveur sont effacés de la base du bot.

## Pour aller plus loin

- [**Commandes**](commands.md) : chaque commande en détail.
- [**Fonctionnement**](how-it-works.md) : alertes, rangs, tilt, récap de session, classement, objectifs.
- [**Héberger le bot**](installation.md) : faire tourner votre propre instance de BotDiff avec Docker, si vous préférez ne pas utiliser le bot public.
