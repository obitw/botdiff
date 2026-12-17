---
description: Ce que BotDiff enregistre, pourquoi, combien de temps, et comment le faire supprimer.
---

# Politique de confidentialité

*Dernière mise à jour : 17 décembre 2026*

Cette page concerne le bot public BotDiff et ce site. BotDiff est géré par ses contributeurs (« nous »). Son [code source](https://github.com/obitw/botdiff) est public : tout ce qui suit peut être vérifié. Si quelqu'un héberge sa propre copie du bot, c'est cette personne qui en est responsable, pas nous.

## Ce que le bot enregistre

**Sur chaque compte League of Legends suivi**, pour chaque serveur Discord :

- le Riot ID (pseudo et tag) et le PUUID, l'identifiant que Riot donne au compte (et les précédents, si le bot a changé de clé Riot) ;
- le rang Solo/Duo et Flex, avec les LP, et l'historique des LP ;
- les parties jouées depuis l'ajout du compte : résultat, date, durée, file, champion, éliminations, morts, assistances, score de vision, équipe, LP gagnés ou perdus ;
- ce qu'il faut pour les alertes : série en cours, dernière partie vue, partie en cours, dernier récap de session ;
- l'objectif de rang, s'il y en a un : rang visé, date limite, progression.

**Sur les membres Discord** : l'ID Discord d'un membre lié à un compte suivi (`/link`, ou `/add` avec un membre). Rien n'est enregistré dans la base pour les autres membres.

**Sur chaque serveur Discord** : son ID, l'ID du salon des alertes, la langue et les réglages, et la date de départ du bot s'il a été retiré.

Toute personne qui peut utiliser `/add` sur un serveur peut y faire suivre un compte, y compris celui de quelqu'un d'autre. Les gérants du serveur peuvent le restreindre avec `/settings`.

## Messages et logs

Pour reconnaître les commandes `$`, le bot reçoit les messages des salons qu'il peut voir. Il ignore les autres, et n'enregistre pas les messages dans sa base.

Ses logs techniques contiennent, pour chaque commande : la commande et ses arguments, la date, l'ID et le nom du serveur, l'ID Discord et le nom affiché de l'utilisateur, et l'erreur éventuelle. Ils contiennent aussi les événements du bot, comme les alertes envoyées et les Riot ID concernés. Ils servent à corriger les problèmes et à suivre le fonctionnement du bot. Un outil de suivi que nous gérons les lit aussi, pour l'historique des commandes.

## Cache

Pour ne pas demander deux fois la même chose à Riot, le bot garde sur son serveur :

- le détail des parties terminées tel que Riot le fournit, avec le Riot ID, le PUUID et les stats **de tous les joueurs de la partie**, même ceux qui ne sont pas suivis ;
- la correspondance entre un Riot ID et son PUUID, et la région du compte, y compris pour un compte seulement cherché avec une commande ;
- des images et des moyennes par champion, sans donnée personnelle.

## Pourquoi

Uniquement pour faire fonctionner le bot : envoyer les alertes, répondre aux commandes, calculer le classement, les récaps et les objectifs, et corriger les problèmes. Le bot ne contient pas de publicité, et nous ne vendons pas ces données.

## Qui peut les voir

- **Les membres du serveur Discord** : les alertes et les réponses sont postées dans ses salons.
- **Discord** transporte les commandes et les messages du bot, et héberge les sauvegardes (voir plus bas).
- **Riot Games** reçoit les Riot ID et les PUUID nécessaires pour retrouver les comptes et les parties.
- **lolalytics.com** reçoit le champion, le rang et le poste à comparer pour `/champion`, jamais qui demande ni quel compte est concerné.
- **CommunityDragon**, et Data Dragon de Riot, fournissent les images (champions, objets, rangs) : ils reçoivent seulement le nom de l'image demandée.
- **DPM.LOL** : les boutons sous les alertes sont des liens. Le site ne reçoit rien du bot ; si vous cliquez, il s'ouvre sur la page du joueur, dont le Riot ID est dans l'adresse.

La base de données du bot se trouve sur le serveur qui le fait tourner.

## Combien de temps

| Données | Conservation |
| --- | --- |
| Compte suivi, parties, rang, objectif | jusqu'au retrait du compte avec `/remove` |
| Historique des LP | jusqu'à ce que plus aucun serveur ne suive le compte |
| Lien avec un membre Discord | jusqu'à `/unlink`, ou au retrait du compte |
| Réglages du serveur | tant que le bot est sur le serveur |
| Toutes les données d'un serveur que le bot a quitté | 30 jours après son départ |
| Détail des parties terminées (cache) | 90 jours après leur téléchargement |
| Riot ID et région (cache) | utilisés 24 heures, puis actualisés à la demande suivante ; l'ancienne entrée n'est pas toujours effacée tout de suite |
| Sauvegardes | 30 jours, sauf les 7 plus récentes, toujours gardées |
| Logs techniques | pas de durée fixée par le bot |

**Sauvegardes** : une copie de la base (pas du cache) est envoyée chaque nuit, et à chaque démarrage du bot, dans un salon Discord privé. Une autre est faite quand le bot change de clé Riot, et reste aussi sur son serveur. Une donnée qui vient d'être supprimée reste donc dans les sauvegardes précédentes, jusqu'à ce qu'elles soient supprimées à leur tour.

**Quand le bot est retiré d'un serveur**, les données de ce serveur sont supprimées 30 jours après : comptes suivis, parties, objectifs, liens avec les membres et réglages. Si le bot est réinvité avant, rien n'est supprimé. Pour effacer les comptes tout de suite, utilisez `/remove` avant de retirer le bot.

Les suppressions automatiques sont faites une fois par jour et à chaque démarrage du bot. Si Discord est en panne, celles des serveurs et des sauvegardes attendent son retour.

## Faire supprimer ses données

- **Ne plus faire suivre un compte** : `/remove` sur chaque serveur qui le suit. Ses parties, son rang et son objectif sur ce serveur sont effacés de la base immédiatement. Si le serveur restreint `/remove`, demandez à l'un de ses gérants.
- **Retirer le lien avec votre compte Discord** : `/unlink`. Vous pouvez toujours le faire pour vous-même.
- **Retirer seulement un objectif** : `/goal`, action *Abandonner mon objectif*.
- **Tout le reste** (sauvegardes et cache avant ces dates, logs, ou compte suivi sur un serveur où vous n'êtes pas) : il n'y a pas de commande, [contactez-nous](#contact).

Selon votre lieu de résidence, la loi peut aussi vous donner le droit d'accéder à vos données, de les corriger ou de vous opposer à leur utilisation, et de saisir l'autorité de protection des données (en France, la [CNIL](https://www.cnil.fr/fr)).

## Ce site

Le site n'a ni publicité ni mesure d'audience. Il est hébergé par GitHub Pages, et votre navigateur charge aussi les polices depuis Google Fonts et les chiffres du dépôt depuis GitHub : ces services reçoivent votre adresse IP. Le site retient dans votre navigateur le thème choisi (clair ou sombre) et, le temps de la visite, les chiffres du dépôt.

## Contact

Ouvrez une [issue sur GitHub](https://github.com/obitw/botdiff/issues). **Les issues sont publiques** : n'y écrivez rien de privé, seulement que vous souhaitez être contacté au sujet de vos données.

## Modifications

Si cette page change, la date en haut est mise à jour. Les versions précédentes se lisent dans l'[historique de la page](https://github.com/obitw/botdiff/commits/main/docs/privacy.fr.md).

Voir aussi les [conditions d'utilisation](terms.md).
