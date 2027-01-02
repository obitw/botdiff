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
  alert:
    avatar: tobi
    player: Tobi#EUW
    time: Aujourd'hui à 21:40
    text: "💀 <b>Tobi</b> a tout donné. Surtout des golds."
    alt: "Yasuo, défaite, 1 / 11 / 3, −18 LP, 4 défaites d'affilée"
  games:
    title: Chaque game finit dans le salon
    label: Exemple de messages de BotDiff dans un salon Discord
    channel: alertes-lol
    points:
      - title: La game se lance
        text: Le serveur vote Win ou Lose. Un bon prono rapporte 1 point, 2 si la majorité s'est trompée.
      - title: La game se termine
        text: KDA, note, objets, LP et adversaire de lane. Un bouton ouvre les stats des dix joueurs.
      - title: Les loses s'enchaînent
        text: L'alerte tilt part toute seule. Tout le monde la voit.
    start:
      avatar: tobi
      player: Tobi#EUW
      time: Aujourd'hui à 21:12
      text: "🎮 <b>Tobi</b> lance une game. Le LP, ça ne se gagne pas tout seul."
      alt: "Yasuo, Argent I, 3 défaites d'affilée"
      win: Win
      lose: Lose
    end:
      avatar: kaelis
      player: Kaelis#EUW
      time: Aujourd'hui à 21:31
      text: "🏆 <b>Kaelis</b> win. Free LP."
      alt: "Ahri, victoire, 11 / 3 / 9, +41 LP, 4 victoires d'affilée"
    tilt:
      avatar: tobi
      player: Tobi#EUW
      time: Aujourd'hui à 21:40
      text: "🚨 4 loses d'affilée. <b>Tobi</b> est en plein mental boom."
      alt: "Animation : quatre défaites s'empilent, l'écran se brise, TILT"
  rank:
    title: La montée a son annonce
    text: La chute aussi.
    from: Or I
    to: Platine IV
  recaps:
    - title: Les gros moments ont leur animation
      text: Le salon ne peut pas les rater.
      cards:
        - title: Pentakill.
          text: Cinq kills, zéro modestie.
          film: penta
          height: 590
          alt: "Animation : doublé, triplé, quadra, penta, puis la carte de la partie"
        - title: Objectif atteint.
          text: Le rang fixé avec /goal est tombé.
          film: goal_reached
          height: 480
          alt: "Animation : la barre se remplit, puis l'emblème Platine IV apparaît"
    - title: Le soir, on fait les comptes
      text: Un récap quand un joueur s'arrête, puis le bilan LP de tout le serveur dans la nuit.
      cards:
        - title: Récap de session.
          text: 2V-0D après 2 parties, 2V-4D à la fin.
          image: session
          height: 504
          alt: "Récap de session : 2 victoires, 4 défaites"
        - title: Bilan LP du jour.
          text: Qui en a gagné, qui en a offert.
          image: daily_lp
          height: 641
          alt: LP gagnés et perdus dans la journée par quatre joueurs
    - title: Chaque semaine, le classement
      text: Qui a le plus joué, qui a le plus gagné, et qui aurait dû s'arrêter.
      cards:
        - title: Le podium.
          text: Par parties et par victoires.
          film: podium
          height: 624
          alt: Classement de la semaine, par parties et par victoires
        - title: Les awards.
          text: Le duo maudit a le sien.
          image: awards
          height: 751
          alt: "Awards de la semaine : plus grosse chute, duo maudit, plus de morts…"
  explore:
    title: De quoi régler tous les débats
    text: Une commande, et les chiffres sont là.
    tabs:
      - name: /compare
        text: Deux joueurs face à face
        image: compare
        height: 890
        alt: Comparaison de deux joueurs sur sept points
      - name: /profile
        text: Rangs, courbe des LP, champions favoris
        image: profile
        height: 900
        alt: Profil d'un joueur, avec la courbe de ses LP
      - name: /champion
        text: Vos stats face à la moyenne de votre rang
        image: champion
        height: 896
        alt: Stats sur Ahri comparées à la moyenne du rang
      - name: /goal
        text: Les objectifs de rang du serveur
        image: goals
        height: 790
        alt: Progression de trois joueurs vers leur objectif de rang
      - name: /history
        text: Les cinq dernières parties
        image: history
        height: 893
        alt: Les cinq dernières parties d'un joueur
      - name: Bouton Détails
        text: Les dix joueurs de la game
        image: details
        height: 893
        alt: Champions, KDA et dégâts des dix joueurs d'une partie
  start:
    title: Prêt en trois commandes
    steps:
      - title: Choisissez le salon
        text: Une fois le bot invité, tapez ceci là où vous voulez les alertes.
        command: /setup_channel
      - title: Ajoutez vos amis
        text: Un pseudo et un tag par joueur. Chacun lie son compte à son Discord d'un clic.
        command: "/add riot_id:Faker tag:T1"
      - title: Testez
        text: Une fausse alerte, pour voir le résultat tout de suite.
        command: /test_alert
    after: Pour inviter le bot, il faut la permission « Gérer le serveur ».
---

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
