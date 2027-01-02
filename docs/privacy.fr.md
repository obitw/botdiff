---
description: Ce que BotDiff enregistre, pourquoi, combien de temps, et comment le faire supprimer.
---

# Politique de confidentialité

*Dernière mise à jour : 2 janvier 2027*

Cette page concerne le bot public BotDiff et ce site. BotDiff est géré par ses contributeurs (« nous »). Son [code source](https://github.com/obitw/botdiff) est public : tout ce qui suit peut être vérifié. Si quelqu'un héberge sa propre copie du bot, c'est cette personne qui en est responsable, pas nous.

## Ce que le bot enregistre

**Sur chaque compte League of Legends suivi**, pour chaque serveur Discord :

- le Riot ID (pseudo et tag) et le PUUID, l'identifiant que Riot donne au compte ;
- le rang Solo/Duo et Flex, avec les LP, l'historique des LP et le rang de fin de saison ;
- les parties jouées depuis l'ajout du compte : résultat, date, durée, file, champion, éliminations, morts, assistances, score de vision, équipe, LP gagnés ou perdus ;
- les parties classées et normales de 2026, même d'avant l'ajout du compte, pour `/recap` : résultat, date, durée, champion, morts, pentas, équipe ;
- ce qu'il faut pour les alertes : série en cours, dernière partie vue, partie en cours, dernier récap de session ;
- l'objectif de rang, s'il y en a un : rang visé, date limite, progression.

**Sur les membres Discord** : l'ID Discord d'un membre lié à un compte suivi (bouton « C'est mon compte », ou `/add` avec un membre), et celui d'un membre qui vote sur une partie : son choix, la date et le résultat. Rien n'est enregistré dans la base pour les autres membres.

**Sur chaque serveur Discord** : son ID, l'ID du salon des alertes, ceux du salon et du message du panneau en direct, la langue et les réglages.

Quand le bot est ajouté ou retiré d'un serveur, le nom du serveur, son ID, son nombre de membres et sa langue sont envoyés dans un salon Discord privé. La liste des serveurs, avec leur nombre de joueurs suivis, y est aussi envoyée à chaque démarrage.

Toute personne qui peut utiliser `/add` sur un serveur peut y faire suivre un compte, y compris celui de quelqu'un d'autre. Les gérants du serveur peuvent le restreindre avec `/settings`.

## Messages et logs

Le bot ne lit pas les conversations du serveur : Discord ne lui transmet que le contenu des messages qui le mentionnent, et de ceux qu'on lui envoie en privé. Il n'enregistre pas ces messages dans sa base.

Ses logs techniques contiennent, pour chaque commande : la commande et ses arguments, la date, l'ID et le nom du serveur, l'ID Discord et le nom affiché de l'utilisateur, et l'erreur éventuelle. Ils contiennent aussi les événements du bot, comme les alertes envoyées et les Riot ID concernés. Ils servent à corriger les problèmes et à suivre le fonctionnement du bot.

## Cache

Pour ne pas demander deux fois la même chose à Riot, le bot garde sur son serveur :

- le détail des parties terminées tel que Riot le fournit, avec le Riot ID, le PUUID et les stats **des dix joueurs**, même ceux qui ne sont pas suivis ;
- la correspondance entre un Riot ID et son PUUID, et la région du compte ;
- des images et des moyennes par champion, sans donnée personnelle.

## Pourquoi

Uniquement pour faire fonctionner le bot : envoyer les alertes, répondre aux commandes, calculer le classement, les récaps et les objectifs, et corriger les problèmes. Le bot ne contient pas de publicité, et nous ne vendons pas ces données.

## Qui peut les voir

- **Les membres du serveur Discord** : les alertes et les réponses sont postées dans ses salons.
- **Discord** transporte les commandes et les messages du bot, et héberge les sauvegardes (voir plus bas).
- **Riot Games** reçoit les Riot ID et les PUUID nécessaires pour retrouver les comptes et les parties.
- **lolalytics.com** reçoit le champion, le rang et le poste à comparer pour `/champion`, jamais qui demande ni quel compte est concerné.
- **DPM.LOL** : les boutons sous les alertes sont des liens. Le site ne reçoit rien du bot ; il ne s'ouvre que si vous cliquez.

La base de données du bot se trouve sur le serveur qui le fait tourner.

## Combien de temps

| Données | Conservation |
| --- | --- |
| Compte suivi, parties, rang, objectif | jusqu'au retrait du compte avec `/remove` |
| Historique des LP, rang de fin de saison, parties de 2026 | jusqu'à ce que plus aucun serveur ne suive le compte |
| Lien avec un membre Discord | jusqu'à `/unlink`, ou au retrait du compte |
| Votes sur les parties | pas de suppression automatique |
| Réglages du serveur | pas de suppression automatique |
| Détail des parties terminées (cache) | pas de suppression automatique |
| Riot ID et région (cache) | utilisés 24 heures, puis actualisés à la demande suivante ; l'ancienne entrée n'est pas toujours effacée tout de suite |
| Sauvegardes, messages sur les serveurs du bot | pas de suppression automatique |
| Logs techniques | pas de durée fixée par le bot |

**Sauvegardes** : une copie de la base (pas du cache) est envoyée chaque nuit, et à chaque démarrage du bot, dans un salon Discord privé. Une autre est faite quand le bot change de clé Riot, et reste aussi sur son serveur. Une donnée qui vient d'être supprimée reste donc dans les sauvegardes précédentes.

**Retirer le bot d'un serveur ne supprime pas les données de ce serveur.** Retirez d'abord les comptes avec `/remove`.

## Faire supprimer ses données

- **Ne plus faire suivre un compte** : `/remove` sur chaque serveur qui le suit. Ses parties, son rang et son objectif sur ce serveur sont effacés de la base immédiatement. Si le serveur restreint `/remove`, demandez à l'un de ses gérants.
- **Retirer le lien avec votre compte Discord** : `/unlink`. Vous pouvez toujours le faire pour vous-même.
- **Effacer ses votes sur les parties** : il n'y a pas de commande, [contactez-nous](#contact).
- **Retirer seulement un objectif** : `/goal`, action *Abandonner mon objectif*.
- **Tout le reste** (sauvegardes, cache, logs, réglages d'un serveur que le bot a quitté, ou compte suivi sur un serveur où vous n'êtes pas) : il n'y a pas de commande, [contactez-nous](#contact).

Selon votre lieu de résidence, la loi peut aussi vous donner le droit d'accéder à vos données, de les corriger ou de vous opposer à leur utilisation, et de saisir l'autorité de protection des données (en France, la [CNIL](https://www.cnil.fr/fr)).

## Ce site

Le site n'a ni publicité ni mesure d'audience. Il est hébergé par GitHub Pages, et votre navigateur charge aussi les polices depuis Google Fonts et les chiffres du dépôt depuis GitHub : ces services reçoivent votre adresse IP. Le site retient dans votre navigateur le thème choisi (clair ou sombre).

## Contact

Ouvrez une [issue sur GitHub](https://github.com/obitw/botdiff/issues). **Les issues sont publiques** : n'y écrivez rien de privé, seulement que vous souhaitez être contacté au sujet de vos données.

## Modifications

Si cette page change, la date en haut est mise à jour. Les versions précédentes se lisent dans l'[historique de la page](https://github.com/obitw/botdiff/commits/main/docs/privacy.fr.md).

Voir aussi les [conditions d'utilisation](terms.md).
