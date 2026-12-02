# Guide du commercial — Veille par impact

Ce guide explique ce que la veille vous apporte et comment vous en servir. Chaque action indique,
dans un encadré « Pour l'équipe Tech », l'appel que la plateforme doit faire ; vous pouvez l'ignorer.

## À quoi sert la veille

Chaque jour, la veille lit l'actualité (réglementation, matières premières, tendances de goût et
d'odeur, mouvements des entreprises du secteur) et repère les nouvelles qui **peuvent changer les
produits de vos clients**, même quand l'article ne les cite pas. Pour chacune, elle propose une
**fiche** : ce qui se passe, ce que cela peut impliquer, quels clients sont concernés, et une
question à leur poser.

Une fiche est une **piste**, pas une certitude : elle sépare toujours ce qui est établi (les faits,
avec leur source) de ce qui est supposé (l'hypothèse, avec un niveau de confiance). C'est à vous de
juger si elle mérite un échange avec le client.

---

## 1. Définir son ciblage

Votre ciblage dit à la veille ce qui vous intéresse. Il combine trois critères ; laisser un critère
vide veut dire « tout ».

| Critère | Choix possibles |
|---|---|
| Thèmes | Réglementation (goût, odeur, additifs, étiquetage) · Matières premières aromatiques (vanille, cacao, agrumes…) · Tendances de goût et d'odeur · Mouvements des entreprises du secteur (rachats, résultats) |
| Types d'opportunité | Reformulation · Lancement de produit · Remplacement d'un ingrédient · Développement dans un nouveau pays |
| Division | Taste & Wellbeing (alimentaire, boissons) · Fragrance & Beauty (parfums, cosmétiques, entretien) |

Vous pouvez créer plusieurs ciblages (par exemple « Réglementation boissons » et « Matières
premières parfumerie »), les modifier, les mettre en pause ou les supprimer. Le ciblage « Tout »
existe toujours ; il peut être mis en pause, pas supprimé.

Un ciblage ne contient aucune information personnelle : c'est un centre d'intérêt, pas un compte.

À savoir : un nouveau ciblage s'applique aux actualités **suivantes**. Les fiches déjà produites ne
sont pas recalculées.

> **Pour l'équipe Tech** — Liste : `GET /profiles` · Création : `POST /profiles` · Lecture :
> `GET /profiles/{profil_id}` · Modification et mise en pause (`actif: false`) : `PUT /profiles/{profil_id}` ·
> Suppression : `DELETE /profiles/{profil_id}` (refusée pour `tout`, code 409). Voir API.md, section 3.

---

## 2. Lire son rapport

Le rapport rassemble les fiches qui correspondent à votre ciblage, **les plus récentes d'abord**.
Vous pouvez le limiter à une période (par exemple les 7 derniers jours). Il s'affiche
immédiatement : la veille tourne en continu, en arrière-plan.

Si la même nouvelle a été reprise par plusieurs médias, vous ne voyez qu'**une** fiche par client,
avec la liste des articles qui en parlent. Le nombre de médias n'est pas un gage d'importance : une
nouvelle signalée par un seul média spécialisé peut être la plus utile.

> **Pour l'équipe Tech** — `GET /report?profil_id={id}&debut={date}&fin={date}&limite={n}`. Ordre
> déjà calculé (date du signal décroissante) : l'afficher tel quel. `articles_en_attente` indique les
> nouvelles encore en cours d'analyse (par exemple « 3 nouvelles en cours d'analyse »).
> `GET /opportunities` relance une recherche complète sur des mots-clés : réservée à un bouton
> « recherche ponctuelle », car elle prend plusieurs minutes.

---

## 3. Comprendre une fiche

Une fiche concerne **une nouvelle et un client**.

| Partie de la fiche | Ce que c'est | Comment la lire |
|---|---|---|
| **Signal** | Le titre de la nouvelle, le média, la date, le lien vers l'article. | Toujours vérifiable : ouvrez l'article en cas de doute. |
| **Ce que ça implique** | Une ou deux phrases sur les conséquences probables pour les produits. | C'est une lecture de la nouvelle, pas un fait. |
| **Faits** | Ce que dit réellement l'article, avec l'extrait qui le prouve. | La seule partie établie de la fiche. |
| **Chaîne d'impact** | Le raisonnement : fait → conséquence pour l'industrie → effet sur le goût ou l'odeur. | Hypothèses, à discuter. |
| **Entreprise concernée** | Le client, et **pourquoi** il est concerné (par exemple : « 17 produits de confiserie référencés, vendus en France »), avec le lien qui le prouve. | Le rattachement repose sur des bases publiques de produits, pas sur une information interne au client. |
| **Hypothèse d'opportunité** | Ce que le client pourrait faire (reformuler, lancer, remplacer un ingrédient, s'étendre), et la division Givaudan concernée. | Une piste à confirmer avec le client, jamais une affirmation. |
| **Confiance** | Élevé · Moyen · Spéculatif · Inconnu. | « Moyen » au plus quand la veille n'a pu lire que le titre de l'article. « Spéculatif » : piste fragile, à manier avec prudence. |
| **Fenêtre d'action** | Le moment où agir, calculé à partir des dates présentes dans les faits (par exemple « avant le 31 juillet 2026 »). | « Inconnu » quand les faits ne donnent aucune date : la veille ne devine pas d'échéance. |
| **Question à poser** | Une question ouverte pour engager la conversation. | À adapter à votre relation avec le client. |
| **Sources** | L'article et la fiche publique de l'entreprise. | Toujours présentes. |
| **Autres articles** (si présent) | Les autres médias qui ont couvert la même nouvelle. | Pour croiser les sources. |

Ce que la veille **ne fait pas** : elle ne connaît pas vos échanges avec le client, ses projets en
cours ni ses formules. Une fiche peut donc proposer une piste déjà explorée : votre avis (ci-dessous)
sert justement à le signaler.

> **Pour l'équipe Tech** — Champs de `FicheOpportunite` (API.md, section 6) : Signal = `signal` ;
> Ce que ça implique = `ce_que_ca_implique` ; Faits = `faits[].enonce` et `faits[].citation` ; Chaîne
> d'impact = `chaine_impact[]` ; Entreprise = `entreprise.nom`, `entreprise.raison`,
> `entreprise.source` ; Hypothèse = `opportunite.hypothese`, `opportunite.type_opportunite`,
> `opportunite.division_givaudan` ; Confiance = `confiance` ; Fenêtre = `opportunite.fenetre_action` ;
> Question = `question_a_poser` ; Sources = `sources[]` ; Autres articles = `groupe.sources[]` (si
> `groupe` n'est pas vide). Afficher `inconnu` comme « non précisé ».

---

## 4. Donner son avis sur une fiche

Sur chaque fiche, deux boutons : **Utile** / **Pas utile**, et un champ de commentaire facultatif.
Vous pouvez changer d'avis : c'est le dernier qui compte.

Vos avis servent à mesurer la qualité de la veille et, à terme, à l'améliorer (ciblages, consignes
données à l'intelligence artificielle).

**Dans le commentaire, n'écrivez ni nom ni coordonnées** (client, contact). Il est conservé tel quel
et n'est jamais transmis à l'intelligence artificielle.

> **Pour l'équipe Tech** — `POST /opportunities/{fiche_id}/feedback` avec
> `{"utile": true|false, "commentaire": "…", "profil_id": "…"}`. Réponse 201. En mode démonstration,
> la réponse est 409 : afficher « Avis non enregistré en démonstration ». Rappeler sous le champ :
> « Pas de nom ni de coordonnées ».

---

## 5. Signaler un doublon

Si deux fiches parlent de la **même nouvelle** (même fait, même moment) sans avoir été regroupées,
signalez-le : choisissez « Signaler un doublon » sur l'une, puis désignez l'autre. Ces
signalements aident l'équipe Data à régler le regroupement. Les fiches ne disparaissent pas
immédiatement.

Deux nouvelles sur le même thème mais sur des faits différents (deux entreprises, deux pays, deux
annonces) ne sont **pas** des doublons.

> **Pour l'équipe Tech** — `POST /opportunities/{fiche_id}/doublon` avec `{"fiche_id": "<autre fiche>"}`.
> Réponse 201 ; 422 si les deux fiches viennent du même article (même nouvelle, clients différents :
> ce n'est pas un doublon).

---

## 6. Ce que vous ne voyez pas

Le **back-office** est réservé à l'équipe Data et n'est pas intégré à votre plateforme. Il contient :

- les indicateurs de qualité de la veille (part des nouvelles retenues, fiches jugées utiles…) ;
- l'état de la collecte (sources consultées, incidents) ;
- le réglage du regroupement des articles, où vos signalements de doublons sont examinés ;
- la liste des avis donnés sur les fiches, commentaires compris.

> **Pour l'équipe Tech** — Ne jamais appeler les routes `/admin…` depuis la plateforme des
> commerciaux : elles sont protégées par un jeton réservé à l'équipe Data.
