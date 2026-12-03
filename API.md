# API « Veille par impact » — documentation pour l'équipe Tech

Version de l'API : `2.0.0` (branche `main`). Contrat brut : [`docs/openapi.json`](docs/openapi.json)
(également servi par l'API sur `/openapi.json`, Swagger interactif sur `/docs`).

- **Base URL** : `http://localhost:8001` en local, ou l'URL ngrok du jour (`https://xxxx.ngrok-free.app`).
- **Via ngrok** : ajouter l'en-tête `ngrok-skip-browser-warning: 1` à tous les appels programmatiques,
  sinon ngrok renvoie une page HTML d'avertissement.
- **Format** : JSON en UTF-8, champs et valeurs en français. Dates en ISO 8601 ; les dates sans fuseau
  sont en UTC.
- **CORS** : toutes origines autorisées.
- **Champs qualitatifs** : la valeur `"inconnu"` signifie « non établi » ; le pipeline ne l'invente pas.

Les exemples ci-dessous ont été exécutés le 02/12/2026 sur une base réelle (évaluation V3) ; les
réponses longues sont tronquées (`…`).

## Sommaire

1. [Modes de fonctionnement](#1-modes-de-fonctionnement)
2. [Codes d'erreur](#2-codes-derreur)
3. [Plateforme des commerciaux](#3-plateforme-des-commerciaux) : profils, rapport, opportunités, retours, doublons
4. [Back-office Data](#4-back-office-data) : `/admin` et ses routes (jeton obligatoire)
5. [Usage interne ou de test](#5-usage-interne-ou-de-test) : analyse ponctuelle, santé, mode dummy
6. [Schéma des données](#6-schéma-des-données) : fiche, profil, retour, groupe, et leurs relations
7. [Valeurs possibles](#7-valeurs-possibles)

---

## 1. Modes de fonctionnement

| Mode | Activation | Comportement |
|---|---|---|
| `live` | par défaut | Pipeline réel : collecte, filtre (embeddings locaux), LLM hébergé (Groq aujourd'hui) avec bascule. |
| `demo` | `DEMO_MODE=true` dans `.env` | Rejoue un jeu figé (`data/demo/`), sans réseau ni LLM. Réponses instantanées. Les retours (`feedback`) renvoient 409. |
| `dummy` | `?dummy=true` sur une route, ou `DUMMY_MODE=true` | Réponse factice conforme au contrat, sans aucun calcul. Pour développer le front sans dépendance. |

Le mode effectif est renvoyé dans le champ `mode` de chaque réponse.

## 2. Codes d'erreur

Toutes les erreurs ont la forme `{"detail": "message"}`. Un 422 de validation (champ manquant, format
invalide…) renvoie une **liste** d'erreurs dans `detail` ; deux 422 renvoient au contraire un **texte** :
la période inversée (`debut` postérieur à `fin`, sur `/report` et `/admin/kpis`) et le doublon entre
deux fiches du même article.

| Code | Sens | Quand |
|---|---|---|
| 200 / 201 / 204 | Succès | 201 : création (profil, retour, doublon) ; 204 : succès sans contenu (suppression, avis sur une paire). |
| 401 | Jeton absent ou faux | Routes `/admin` uniquement. |
| 403 | Back-office désactivé | Routes `/admin` quand `ADMIN_TOKEN` est vide. |
| 404 | Ressource inconnue | Profil, fiche ou paire inexistants ; en mode démo, URL hors du jeu figé (`/analyze`). |
| 409 | Conflit avec l'état | Suppression du profil `tout` ; retour (`feedback`) en mode démo. |
| 422 | Requête invalide | Champ manquant, valeur hors liste, format de `periode` invalide, `/analyze` sans (ou avec les deux) `actualite` / `url`, doublon entre deux fiches du même article, période inversée (`debut` > `fin`). |
| 429 | **Jamais renvoyé par l'API.** | Les limites de débit des fournisseurs (GDELT, LLM) sont gérées en interne : attente, nouvel essai, bascule vers le fournisseur suivant. Si tous échouent : 502. |
| 501 | Pipeline non installé | Dépendances absentes ; utiliser `?dummy=true`. |
| 502 | Dépendance externe en échec | LLM indisponible (tous les fournisseurs), embeddings (Ollama) indisponibles, page de l'article inaccessible (`/analyze` par URL). |
| 503 | Jeu de démo absent | Mode démo sans `data/demo/opportunities.json`. |

Exemple 422 :

```json
{"detail": [{"type": "literal_error", "loc": ["body", "familles", 0],
  "msg": "Input should be 'reglementation_sensorielle', 'matieres_premieres_aromatiques', 'tendances_gout_odorat' or 'mouvements_entreprises_ff'",
  "input": "sport"}]}
```

---

## 3. Plateforme des commerciaux

Principe : le pipeline tourne **une seule fois** pour tous les commerciaux, sur l'union des profils
actifs ; chaque commercial lit ensuite les fiches filtrées par **son** profil (`profil_id`).

### 3.1 `GET /profiles` — lister les profils

Rôle : liste des profils de ciblage. Le profil `tout` (aucune restriction) existe toujours, en premier.

Paramètres : aucun. Réponse 200 : liste de [`ProfilCiblage`](#profilciblage).

```bash
curl -s http://localhost:8001/profiles
```

```json
[{"nom": "Tout (aucune restriction)", "familles": [], "types_opportunite": [], "divisions": [],
  "actif": true, "id": "tout"}]
```

### 3.2 `POST /profiles` — créer un profil

Corps : [`ProfilCiblageEntree`](#profilciblageentree). Réponse 201 : [`ProfilCiblage`](#profilciblage)
(avec l'`id` généré, 8 caractères hexadécimaux). Erreurs : 422.

```bash
curl -s -X POST http://localhost:8001/profiles -H 'Content-Type: application/json' -d '{
  "nom": "Réglementation boissons", "familles": ["reglementation_sensorielle"],
  "types_opportunite": ["reformulation", "substitution_ingredient"],
  "divisions": ["Taste & Wellbeing"], "actif": true}'
```

```json
{"nom": "Réglementation boissons", "familles": ["reglementation_sensorielle"],
 "types_opportunite": ["reformulation", "substitution_ingredient"], "divisions": ["Taste & Wellbeing"],
 "actif": true, "id": "7ef6ed23"}
```

Un profil ne contient aucune donnée personnelle : c'est un ciblage métier, pas un utilisateur.
Activer ou ajouter un profil élargit l'analyse **pour les actualités suivantes** ; les fiches déjà
produites ne sont pas recalculées.

### 3.3 `GET /profiles/{profil_id}` — lire un profil

Réponse 200 : [`ProfilCiblage`](#profilciblage). Erreur 404 :

```bash
curl -s http://localhost:8001/profiles/inconnu
# 404 {"detail": "Profil inconnu : inconnu. Voir GET /profiles."}
```

### 3.4 `PUT /profiles/{profil_id}` — remplacer un profil

Corps : [`ProfilCiblageEntree`](#profilciblageentree) complet (remplacement, pas de mise à jour
partielle). Réponse 200 : [`ProfilCiblage`](#profilciblage). Erreurs : 404, 422. Le profil `tout` peut
être désactivé ainsi (`"actif": false`).

```bash
curl -s -X PUT http://localhost:8001/profiles/7ef6ed23 -H 'Content-Type: application/json' \
  -d '{"nom": "Réglementation boissons", "familles": ["reglementation_sensorielle"], "actif": false}'
```

### 3.5 `DELETE /profiles/{profil_id}` — supprimer un profil

Réponse 204 sans contenu. **Suppression définitive**, sans confirmation ni corbeille : le profil ne
peut pas être restauré (les fiches et les retours déjà enregistrés restent en base). Pour arrêter un
profil sans le perdre, préférer `PUT` avec `actif=false`. Erreurs : 404 ; 409 pour le profil `tout` :

```bash
curl -s -X DELETE http://localhost:8001/profiles/tout
# 409 {"detail": "Le profil « tout » ne peut pas être supprimé (désactivez-le avec PUT, actif=false)."}
```

### 3.6 `GET /report` — rapport (route principale des écrans)

Rôle : fiches **déjà calculées** (collecte continue et appels à la demande), sans relancer le
pipeline. Lecture seule, instantanée. Une seule fiche par (événement, entreprise) ; si l'événement a
été repris par plusieurs médias, le champ `groupe` liste les articles.

| Paramètre (query) | Type | Défaut | Description |
|---|---|---|---|
| `profil_id` | chaîne | — | Ne renvoie que les fiches de ce profil. Absent : toutes les fiches. |
| `debut` | date ISO 8601 | — | Date du signal ≥ `debut`. |
| `fin` | date ISO 8601 | — | Date du signal ≤ `fin`. |
| `limite` | entier 1–1000 | 100 | Nombre maximal de fiches. |
| `dummy` | booléen | false | Réponse factice. |

**Ordre des fiches** : date du signal décroissante (les plus récentes d'abord). Le nombre de médias
d'un événement n'influe pas sur l'ordre.

Réponse 200 : [`ReportResponse`](#reportresponse). Erreurs : 404 (profil inconnu), 422 (date invalide, ou période inversée : `debut` postérieur à
`fin`, avec un message texte).

```bash
curl -s 'http://localhost:8001/report?profil_id=7ef6ed23&limite=1'
```

```json
{
 "mode": "live", "profil_id": "7ef6ed23", "debut": null, "fin": null,
 "genere_le": "2026-12-02T01:19:20.450529Z", "nb_fiches": 1, "articles_en_attente": 0,
 "fiches": [{
  "id": "03f4815fdcf207d2--nestle",
  "signal": {"titre": "Après le soda, les biscuits et les confiseries: les députés veulent étendre la taxe aux aliments sucrés | LCP - Assemblée nationale",
             "media": "LCP", "date": "2026-10-15T00:00:00",
             "url": "https://lcp.fr/actualites/apres-le-soda-les-biscuits-et-les-confiseries-les-deputes-veulent-etendre-la-taxe-aux"},
  "famille": "reglementation_sensorielle",
  "score_filtre": 0.6045,
  "ce_que_ca_implique": "La nouvelle taxe française sur les sucres pousse les industriels à reformuler biscuits, confiseries, céréales et barres pour diminuer le sucre, tandis que les artisans restent exemptés.",
  "faits": [{"enonce": "La commission des affaires sociales a validé l'extension de la fiscalité sur les produits sucrés.",
             "citation": "La commission des affaires sociales a validé dans la nuit de mercredi à jeudi l'extension de la fiscalité sur les produits sucrés.",
             "source_url": "https://lcp.fr/actualites/apres-le-soda-…"}, "…"],
  "chaine_impact": [{"fait": "La commission des affaires sociales a validé l'extension de la fiscalité sur les produits sucrés.",
                     "consequence": "Reformulation obligatoire des produits concernés afin de réduire la teneur en sucres et éviter la taxe.",
                     "impact_sensoriel": "Baisse de la douceur perçue, possible altération de la texture ; recours à des édulcorants ou à des arômes sucrés pour compenser."}, "…"],
  "entreprise": {"nom": "Nestlé",
                 "raison": "Catégories communes : Biscuits, snacks salés et sucrés (19 produits sur 105 échantillonnés), Confiserie et chocolat (17 produits sur 105 échantillonnés), Céréales du petit-déjeuner (8 produits sur 105 échantillonnés) ; commercialisée en FR.",
                 "source": "https://world.openfoodfacts.org/brand/nestle",
                 "categories": ["biscuits_snacks", "confiserie_chocolat", "cereales_petit_dejeuner"],
                 "pays": ["FR"], "score": 4.352},
  "opportunite": {"entreprise": "Nestlé", "type_opportunite": "reformulation", "division_givaudan": "Taste & Wellbeing",
                  "hypothese": "Nestlé pourrait être amené à reformuler ses biscuits, confiseries et céréales afin de réduire la teneur en sucres et compenser la perte de douceur perçue avec des arômes sucrés ou des édulcorants.",
                  "fenetre_action": "avant le 20 octobre 2026",
                  "question_client": "Quelles sont vos priorités et vos délais pour adapter les recettes concernées par la nouvelle taxe sucre ?",
                  "faits_utilises": [0, 1, 2, 3, 5], "confiance": "élevé"},
  "question_a_poser": "Quelles sont vos priorités et vos délais pour adapter les recettes concernées par la nouvelle taxe sucre ?",
  "confiance": "élevé",
  "sources": [{"type": "article", "libelle": "LCP — Après le soda, …", "url": "https://lcp.fr/actualites/apres-le-soda-…"},
              {"type": "base_entreprises", "libelle": "Référence Nestlé (Open Food/Beauty Facts)", "url": "https://world.openfoodfacts.org/brand/nestle"}],
  "groupe": null
 }]
}
```

### 3.7 `GET /opportunities` — lancer le pipeline sur une requête

Rôle : collecte → filtre → analyse → jointure → hypothèses, **à la demande**, sur une période.
Lent en mode live (environ 2 minutes par actualité analysée avec un LLM local ; plus si le quota du
fournisseur hébergé est atteint). Pour les écrans, préférer `/report`. Les fiches produites sont
stockées et apparaissent ensuite dans `/report`.

| Paramètre (query) | Type | Défaut | Description |
|---|---|---|---|
| `q` | chaîne | — | Mots-clés. Absent : requêtes par défaut des 4 familles. |
| `periode` | `^\d+(min\|h\|d\|w\|m)$` | `7d` | Fenêtre de collecte : `24h`, `3d`, `7d`, `2w`… |
| `langues` | liste séparée par des virgules | `NEWS_LANGUAGES` (`french`) | Ex. `french,english`. |
| `max_articles` | entier 1–250 | 50 | Articles collectés par requête et par langue. |
| `max_fiches` | entier 1–100 | 20 | Fiches renvoyées au plus. |
| `max_actualites` | entier 1–30 | 5 | Actualités retenues analysées par le LLM (une par événement). |
| `profil_id` | chaîne | — | Filtre la restitution. |
| `dummy` | booléen | false | Réponse factice. |

**Ordre des fiches** : une actualité par famille à tour de rôle, chaque famille par score du filtre
décroissant.

Réponse 200 : [`OpportunitiesResponse`](#opportunitiesresponse). Erreurs : 404 (profil), 422, 502.
En mode démo, la réponse figée est renvoyée telle quelle (paramètres ignorés).

```bash
curl -s 'http://localhost:8001/opportunities?q=vanille&periode=7d&dummy=true'
```

```json
{"mode": "dummy", "profil_id": null, "requete": "vanille", "periode": "7d", "langues": ["french"],
 "genere_le": "2026-12-02T01:19:51.351667Z", "nb_collectees": 42, "nb_retenues": 1,
 "fiches": [{"id": "dummy-0001--exemple-agro", "…": "…"}],
 "diagnostic": {"json_valides": 3, "json_invalides": 0, "rejets_validation": [], "erreurs": [],
                "texte_analyse": null, "duree_s": 0.0, "llm_fournisseurs": {}, "bascules_llm": []}}
```

```bash
curl -s 'http://localhost:8001/opportunities?periode=7jours'
# 422 … "msg": "String should match pattern '^\\d+(min|h|d|w|m)$'"
```

### 3.8 `POST /opportunities/{fiche_id}/feedback` — avis d'un commercial

Rôle : le commercial indique si une fiche lui est utile. Plusieurs avis par fiche sont conservés ;
les KPI retiennent **le dernier**. Le commentaire n'est **jamais** envoyé au LLM.

Corps : [`RetourEntree`](#retourentree). Réponse 201 : [`RetourReponse`](#retourreponse).
Erreurs : 404 (fiche ou profil inconnus), 409 (mode démo), 422.

```bash
curl -s -X POST http://localhost:8001/opportunities/03f4815fdcf207d2--nestle/feedback \
  -H 'Content-Type: application/json' \
  -d '{"utile": true, "commentaire": "Sujet déjà abordé avec le client, à suivre.", "profil_id": "7ef6ed23"}'
```

```json
{"id": 1, "fiche_id": "03f4815fdcf207d2--nestle", "utile": true, "profil_id": "7ef6ed23",
 "cree_le": "2026-12-02T01:19:33.263854Z"}
```

```bash
curl -s -X POST http://localhost:8001/opportunities/absente/feedback -H 'Content-Type: application/json' -d '{"utile": false}'
# 404 {"detail": "Fiche inconnue : absente. Voir GET /report."}
# En mode démo : 409 {"detail": "Mode démo : les fiches figées ne sont pas en base, le retour n'est pas enregistré."}
```

### 3.9 `POST /opportunities/{fiche_id}/doublon` — signaler un doublon

Rôle : le commercial signale que deux fiches décrivent le même événement. Crée une paire annotée
« même événement » (avis humain), utilisée par le back-office pour calibrer le regroupement. Les
fiches affichées ne changent pas immédiatement.

Corps : [`Doublon`](#doublon). Réponse 201 : `{"cle": "<id article A>|<id article B>"}`.
Erreurs : 404 (une des fiches inconnue), 422 (les deux fiches viennent du même article).

```bash
curl -s -X POST http://localhost:8001/opportunities/03f4815fdcf207d2--nestle/doublon \
  -H 'Content-Type: application/json' -d '{"fiche_id": "9ca7ec09b8af741f--nestle"}'
```

```json
{"cle": "03f4815fdcf207d2|9ca7ec09b8af741f"}
```

```bash
curl -s -X POST http://localhost:8001/opportunities/03f4815fdcf207d2--nestle/doublon \
  -H 'Content-Type: application/json' -d '{"fiche_id": "03f4815fdcf207d2--haribo"}'
# 422 {"detail": "Les deux fiches viennent du même article."}
```

---

## 4. Back-office Data

Géré par le module Data, **jamais intégré à la plateforme des commerciaux**. Pages HTML autonomes
(aucune ressource externe) et routes JSON équivalentes.

### Accès : jeton obligatoire

Toutes les routes `/admin…` exigent le jeton `ADMIN_TOKEN` défini dans `.env` :

- `ADMIN_TOKEN` vide ou absent : **403**, le back-office est fermé ;
- jeton absent ou faux : **401**.

Trois façons de présenter le jeton :

| Usage | Comment |
|---|---|
| Navigateur | Ouvrir une fois `http://localhost:8001/admin?token=<jeton>` : l'API pose un cookie `veille_admin` (HttpOnly, SameSite=Strict, 8 h) et redirige vers l'adresse sans jeton. Les pages et leurs boutons fonctionnent ensuite normalement. |
| Programme | En-tête `X-Admin-Token: <jeton>`. |
| Déconnexion | `GET /admin/deconnexion` efface le cookie. |

```bash
curl -s http://localhost:8001/admin/kpis
# 401 {"detail": "Back-office : jeton absent ou invalide (en-tête X-Admin-Token, ou /admin?token=…)."}
curl -s -H "X-Admin-Token: $ADMIN_TOKEN" http://localhost:8001/admin/kpis
```

### Pages (menu commun en haut de chaque page)

| Page | Contenu | Route JSON |
|---|---|---|
| `GET /admin` | KPI : cartes, courbes par jour, tableau par jour, définitions. Paramètres `debut`, `fin` (dates). | `GET /admin/kpis` |
| `GET /admin/sante` | Santé de la collecte : passages (début, fin, fenêtre, collectés, nouveaux, retenus, non visés, réponses des sources, erreurs), totaux de la période (sources, GDELT, bascules et appels LLM, articles regroupés, fiches sur titre seul). | `GET /admin/sante/data` |
| `GET /admin/clusters` | Calibrage du regroupement : seuil appliqué et proposé, paires incertaines à annoter, **paires signalées comme doublons** par les commerciaux. | `GET /admin/clusters/data` |
| `GET /admin/retours` | Retours des commerciaux : date, avis (utile / pas utile), commentaire, profil, fiche concernée (entreprise, titre du signal, lien). | `GET /admin/retours/data` |

### 4.1 `GET /admin/kpis` — KPI (JSON)

| Paramètre | Type | Défaut | Description |
|---|---|---|---|
| `debut` | date ISO 8601 | `fin` − 30 jours | Début de la période. |
| `fin` | date ISO 8601 | maintenant | Fin ; une date seule couvre toute la journée. |

Réponse 200 : [`KpiResponse`](#kpiresponse). Erreur 422 si la période est inversée (`debut`
postérieur à `fin`), avec un message texte. Exemple (base de l'évaluation V3) :

```bash
curl -s -H "X-Admin-Token: $ADMIN_TOKEN" 'http://localhost:8001/admin/kpis?debut=2026-12-01&fin=2026-12-02'
```

```json
{"debut": "2026-12-01T00:00:00Z", "fin": "2026-12-02T23:59:59.999999Z",
 "genere_le": "2026-12-02T01:19:51.417590Z", "articles_en_attente": 0,
 "total": {"jour": null, "articles_collectes": 20, "articles_pertinents": 11, "taux_pertinence_pct": 55.0,
           "actualites_retenues_traitees": 11, "actualites_avec_opportunite_division": 11,
           "taux_correspondance_pct": 100.0, "entreprises_avec_opportunite": 23, "entreprises_sourcees_pct": 100.0,
           "fiches": 52, "fiches_notees": 1, "fiches_utiles": 1, "taux_fiches_utiles_pct": 100.0,
           "sante": {"articles_par_source": {"manuel": 20}, "fiches_titre_seul_pct": 19.2,
                     "gdelt_issues": {"articles": 0, "vide": 0, "refus": 0},
                     "gdelt_secondes_tentatives": {"articles": 0, "vide": 0, "refus": 0},
                     "bascules_llm": {}, "articles_regroupes": 0,
                     "appels_llm_par_fournisseur": {"groq:openai/gpt-oss-120b": 33}}},
 "par_jour": ["… même structure, un élément par jour …"],
 "definitions": {"taux_pertinence_pct": "Articles retenus par le filtre (étape 2) / articles collectés. …", "…": "…"}}
```

### 4.2 `GET /admin/sante/data` — santé de la collecte (JSON)

Paramètres : `debut`, `fin` (comme `/admin/kpis`), `limite` (entier 1–500, défaut 100 : nombre de
passages). Réponse 200 :

| Champ | Type | Description |
|---|---|---|
| `debut`, `fin` | date | Période. |
| `articles_en_attente` | entier | File d'analyse à l'instant de la requête. |
| `sante` | [`SanteCollecte`](#santecollecte) | Totaux de la période. |
| `passages` | liste de `Passage` | Les plus récents d'abord. |

`Passage` : `id` (entier), `type` (`continu` : collecte continue ; `demande` : appel à `/opportunities`),
`debut`, `fin` (dates), `depuis` (date de début de la fenêtre collectée, ou null), `nb_collectes`,
`nb_nouveaux`, `nb_retenus`, `nb_non_vises` (entiers), `issues` (liste de
`{source, langue, issue, articles, tentative}` : une entrée par requête, `issue` ∈ `articles` / `vide` /
`refus`, `articles` = nombre d'articles reçus, `tentative` = 1 ou 2), `erreurs`
(liste de chaînes).

### 4.3 `GET /admin/clusters/data` — calibrage du regroupement (JSON)

Réponse 200 :

| Champ | Type | Description |
|---|---|---|
| `seuil_applique` | nombre | Seuil en vigueur (défaut 0,75 ; modifiable par `POST /admin/clusters/seuil`). |
| `seuil_defaut` | nombre | `CLUSTER_THRESHOLD` (`.env`). |
| `proposition` | objet ou null | Seuil qui minimise les erreurs sur les paires annotées : `{seuil, erreurs, paires, humaines}`. Jamais appliqué automatiquement. |
| `paires` | liste de `Paire` | Paires incertaines (similarité 0,62–0,88) sans avis humain, les plus proches du seuil d'abord (50 au plus). |
| `doublons` | liste de `Paire` + `signale_le` | Paires signalées comme doublons par les commerciaux (date du signalement dans `signale_le`), les plus récentes d'abord. |

`Paire` : `cle` (`<id A>|<id B>`), `id_a`, `id_b`, `titre_a`, `titre_b`, `media_a`, `media_b`, `url_a`,
`url_b`, `similarite` (cosinus des titres, 0–1), `origine` (`collecte`, `demo`, `doublon`), `cree_le`,
`avis_llm` (1, 0 ou null), `justification_llm` (chaîne ou null).

```json
{"seuil_applique": 0.75, "seuil_defaut": 0.75,
 "proposition": {"seuil": 0.674, "erreurs": 0, "paires": 1, "humaines": 1},
 "paires": [{"cle": "05dbd70c2edf3530|2ded515c31bcbabf",
             "titre_a": "De’Longhi veut liquider ses stocks sans attendre le Black Friday : …",
             "titre_b": "Machine à café à grains : ces 3 modèles premium voient leur prix chuter pendant le Black November …",
             "media_a": "leparisien.fr", "media_b": "leparisien.fr", "similarite": 0.7031, "origine": "demo",
             "avis_llm": 1, "justification_llm": "Les deux titres annoncent la même opération de réduction de prix …", "…": "…"}],
 "doublons": [{"cle": "03f4815fdcf207d2|9ca7ec09b8af741f", "similarite": 0.6740, "origine": "doublon", "…": "…"}]}
```

### 4.4 `POST /admin/clusters/avis` — avis humain sur une paire

Corps : [`AvisPaire`](#avispaire) `{"cle": "<id A>|<id B>", "meme": true}`. Réponse 204.
Erreurs : 404 (`{"detail": "Paire inconnue : x|y"}`), 422. L'avis humain l'emporte sur celui du LLM.

### 4.5 `POST /admin/clusters/seuil` — appliquer un seuil de regroupement

Corps : `{"seuil": 0.75}` (nombre entre 0 et 1). Réponse 200 : `{"seuil_applique": 0.75}`.
Erreur 422 (hors de [0, 1]). S'applique aux articles collectés **ensuite** ; les groupes existants ne
sont pas recalculés.

### 4.6 `GET /admin/retours/data` — retours des commerciaux (JSON)

Paramètres : `debut`, `fin` (date du retour), `limite` (1–1000, défaut 200). Réponse 200 :
`{"nb_retours": int, "retours": [Retour]}`, les plus récents d'abord. Tous les avis sont listés
(historique) ; `dernier` indique l'avis retenu par le KPI « fiches utiles ».

`Retour` : `id`, `cree_le`, `utile` (booléen), `commentaire` (chaîne ou null), `profil_id` (chaîne ou
null), `dernier` (booléen), `fiche_id`, `entreprise`, `titre_signal`, `url_signal`, `date_signal`.

```json
{"nb_retours": 1, "retours": [{"id": 1, "cree_le": "2026-12-02T01:19:33.263854Z", "utile": true,
  "commentaire": "Sujet déjà abordé avec le client, à suivre.", "profil_id": "7ef6ed23", "dernier": true,
  "fiche_id": "03f4815fdcf207d2--nestle", "entreprise": "Nestlé",
  "titre_signal": "Après le soda, les biscuits et les confiseries: …", "url_signal": "https://lcp.fr/…",
  "date_signal": "2026-10-15T00:00:00"}]}
```

---

## 5. Usage interne ou de test

### 5.1 `POST /analyze` — analyser une actualité

Rôle : fait passer **une** actualité par les étapes 2 à 5 (test, démonstration, évaluation). Les
fiches produites sont stockées et apparaissent dans `/report`.

Corps : [`AnalyzeRequest`](#analyzerequest) — exactement **un** des deux champs `url` ou `actualite`.
Le titre et le texte sont **relus sur la page** de l'article ; le titre saisi ne sert qu'en repli
(300 caractères au plus). Un `texte` fourni n'est utilisé qu'avec un LLM local (jamais envoyé à un
fournisseur hébergé). `forcer: true` analyse même si le filtre écarte l'actualité.

Paramètre query : `dummy`. Réponse 200 : [`AnalyzeResponse`](#analyzeresponse). Erreurs : 404 (mode
démo, URL hors jeu figé), 422, 502 (page inaccessible, LLM ou embeddings indisponibles).

```bash
curl -s -X POST http://localhost:8001/analyze -H 'Content-Type: application/json' \
  -d '{"url": "https://www.foodingredientsfirst.com/news/dsm-firmenich-q3-2026-taste-texture-health-grows-3-as-sales-outlook-rises.html"}'
```

```json
{"mode": "live",
 "actualite": {"id": "0ae531b1ae7c3948", "titre": "dsm-firmenich Q3 2026: Taste, Texture & Health grows 3% as sales outlook rises",
               "url": "https://www.foodingredientsfirst.com/news/dsm-firmenich-q3-2026-…", "media": "foodingredientsfirst.com",
               "date": null, "langue": "french", "pays_media": "inconnu", "description": null, "source_api": "manuel"},
 "filtre": {"retenue": false, "famille": "tendances_gout_odorat", "score": 0.4871, "seuil": 0.5,
            "scores_par_famille": {"reglementation_sensorielle": 0.4391, "matieres_premieres_aromatiques": 0.4021,
                                   "tendances_gout_odorat": 0.4871, "mouvements_entreprises_ff": 0.4418, "hors_perimetre": 0.3646},
            "visee": true},
 "analyse": null, "entreprises": [], "fiches": [],
 "diagnostic": {"json_valides": 0, "json_invalides": 0, "rejets_validation": [], "erreurs": [],
                "texte_analyse": null, "duree_s": 1.54, "llm_fournisseurs": {}, "bascules_llm": []}}
```

Ici l'actualité est écartée (score 0,487 < seuil 0,50) : pas d'analyse, aucun appel au LLM. Limites :
avec une simple `url`, la date de publication est inconnue (`null`) et la langue est celle de
`NEWS_LANGUAGES`.

```bash
curl -s -X POST http://localhost:8001/analyze -H 'Content-Type: application/json' -d '{}'
# 422 … "msg": "Value error, Fournir exactement un des deux champs : `actualite` ou `url`."
```

### 5.2 `GET /health` — état du service

Rôle : vérifier que l'API, Ollama (embeddings), les fournisseurs LLM et les bases sont prêts. Aucun
secret n'est renvoyé (seulement la présence des clés). Paramètre `dummy` ignoré.

Réponse 200 : [`HealthResponse`](#healthresponse). `statut` = `degrade` si une dépendance manque en
mode live (ici, aucune clé LLM configurée) :

```json
{"statut": "degrade", "mode": "live", "version": "2.0.0",
 "ollama": {"ollama_host": "http://localhost:11434", "ollama_joignable": true, "modeles_presents": ["bge-m3"], "modeles_manquants": []},
 "reglages": {"llm_provider": "groq", "llm_model": "openai/gpt-oss-120b", "llm_chain": ["groq:openai/gpt-oss-120b"],
              "llm_keys": {"mistral": false, "groq": false}, "embed_model": "bge-m3", "news_languages": ["french"],
              "filter_threshold": 0.5, "filter_threshold_by_lang": {}, "demo_mode": false, "dummy_mode": false,
              "gnews_enabled": false, "llm_disponibles": [], "…": "…"},
 "collections": {"veille_familles": 32, "veille_entreprises": 45},
 "messages": ["groq : clé GROQ_API_KEY absente de .env (fournisseur ignoré).",
              "Aucun fournisseur LLM utilisable : les étapes 3 et 5 échoueront."]}
```

### 5.3 Mode dummy

`?dummy=true` sur `/analyze`, `/opportunities`, `/report`, `/opportunities/{id}/feedback` (ou
`DUMMY_MODE=true` pour toute l'API) : réponses factices conformes au contrat, entreprise
`[DUMMY] Exemple Agro SA`, aucun calcul ni stockage. Les identifiants factices commencent par
`dummy-`. Utile pour construire les écrans avant que le pipeline ne tourne.

---

## 6. Schéma des données

```mermaid
erDiagram
    PROFIL ||..o{ FICHE : "filtre à la restitution (familles, types, divisions)"
    ARTICLE ||--o{ FICHE : "1 article analysé → 0..5 fiches (une par entreprise)"
    ARTICLE }o--o| GROUPE : "regroupé avec (cluster_id = id du meneur)"
    GROUPE ||--|| ARTICLE : "meneur (seul analysé par le LLM)"
    FICHE ||--o{ RETOUR : "avis des commerciaux"
    PROFIL |o..o{ RETOUR : "profil_id facultatif"
    ARTICLE ||--o{ PAIRE : "id_a / id_b"
    FICHE }o..o{ PAIRE : "doublon signalé → paire"
```

| Relation | Clé | Règle |
|---|---|---|
| Fiche → article | `fiche.id` = `<id article>--<entreprise en minuscules, sans accent>` | Une fiche par (article, entreprise). |
| Fiche → profil | aucune clé | Le profil filtre à la lecture : familles, types d'opportunité, divisions (liste vide = tout). |
| Fiche → groupe | `fiche.groupe.id` = id de l'article meneur | Informatif ; `null` si l'événement n'a qu'un article. |
| Retour → fiche | `retour.fiche_id` | Obligatoire ; la fiche doit exister (404 sinon). |
| Retour → profil | `retour.profil_id` | Facultatif ; doit exister s'il est fourni. |
| Paire → articles | `cle` = `<id A>|<id B>` (ids triés) | Créée par le regroupement (paires proches) ou par un doublon signalé. |

### FicheOpportunite

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `id` | chaîne | oui | `<id article>--<entreprise>`. Sert aux routes `feedback` et `doublon`. |
| `signal` | `Signal` | oui | `titre`, `media`, `date` (date ou null), `url` de l'actualité. |
| `famille` | [Famille](#7-valeurs-possibles) ou null | oui | Famille retenue par le filtre. |
| `score_filtre` | nombre 0–1 | oui | Proximité sémantique avec la famille (pas une probabilité). |
| `ce_que_ca_implique` | chaîne | oui | Résumé de l'impact (hypothèse), ou `inconnu`. |
| `faits` | liste de `Fait` | oui | Faits **vérifiables** : `enonce`, `citation` (extrait de l'article ou `inconnu`), `source_url`. |
| `chaine_impact` | liste de `MaillonImpact` | oui | Hypothèses : `fait` → `consequence` → `impact_sensoriel`. |
| `entreprise` | `EntrepriseConcernee` | oui | `nom`, `raison` (critères de rattachement), `source` (URL qui le prouve), `categories`, `pays` (ISO 2), `score`. |
| `opportunite` | `HypotheseOpportunite` | oui | `entreprise`, `type_opportunite`, `division_givaudan`, `hypothese`, `fenetre_action`, `question_client`, `faits_utilises` (indices dans `faits`, à partir de 0), `confiance`. |
| `question_a_poser` | chaîne | oui | Copie de `opportunite.question_client`. |
| `confiance` | [Confiance](#7-valeurs-possibles) | oui | Plafonnée à `moyen` si le LLM n'a lu que le titre. |
| `sources` | liste de `Source` (≥ 1) | oui | `type` (`article` toujours présent, `base_entreprises`), `libelle`, `url`. |
| `groupe` | `GroupeEvenement` ou null | non | `id` (article meneur), `nb_articles`, `nb_medias`, `sources` (tous les articles). Informatif : n'influe pas sur l'ordre. |

### ProfilCiblageEntree

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `nom` | chaîne 1–80 | oui | Libellé affiché. |
| `familles` | liste de [Famille](#7-valeurs-possibles) | non (défaut `[]`) | Vide = toutes. |
| `types_opportunite` | liste parmi `reformulation`, `lancement`, `substitution_ingredient`, `expansion_geographique` | non (`[]`) | Vide = tous. |
| `divisions` | liste parmi `Taste & Wellbeing`, `Fragrance & Beauty` | non (`[]`) | Vide = les deux. |
| `actif` | booléen | non (`true`) | Un profil inactif n'élargit pas l'analyse. |

### ProfilCiblage

`ProfilCiblageEntree` + `id` (chaîne ; `tout` pour le profil par défaut, sinon 8 caractères hexadécimaux).

### RetourEntree

| Champ | Type | Obligatoire | Description |
|---|---|---|---|
| `utile` | booléen | oui | Avis du commercial. |
| `commentaire` | chaîne ≤ 1000 ou null | non | Texte libre. Ne pas y saisir de nom ni de coordonnées. Jamais envoyé au LLM. |
| `profil_id` | chaîne ou null | non | Profil du commercial. |

### RetourReponse

`id` (entier), `fiche_id`, `utile`, `profil_id` (ou null), `cree_le` (date).

### Doublon

`fiche_id` (chaîne, obligatoire) : l'autre fiche qui décrit le même événement.

### AvisPaire

`cle` (chaîne, `<id A>|<id B>`), `meme` (booléen : `true` = même événement).

### GroupeEvenement

`id` (chaîne, article meneur), `nb_articles` (entier), `nb_medias` (entier), `sources` (liste de `Source`).

### ReportResponse

`mode`, `profil_id` (ou null), `debut`, `fin` (ou null), `genere_le`, `nb_fiches`, `articles_en_attente`
(actualités retenues encore dans la file d'analyse), `fiches` (liste de `FicheOpportunite`).

### OpportunitiesResponse

`mode`, `profil_id`, `requete` (ou null), `periode`, `langues`, `genere_le`, `nb_collectees`,
`nb_retenues`, `fiches`, `diagnostic` (`Diagnostic`).

### AnalyzeRequest

`url` (URL) **ou** `actualite` (`ActualiteEntree` : `titre` ≥ 3 caractères et `url` obligatoires ;
`media`, `date`, `langue`, `texte` facultatifs) ; `forcer` (booléen, défaut `false`).

### AnalyzeResponse

`mode`, `actualite` (`Actualite` : `id`, `titre`, `url`, `media`, `date`, `langue`, `pays_media`,
`description`, `source_api`), `filtre` (`ResultatFiltre` : `retenue`, `famille`, `score`, `seuil`,
`scores_par_famille`, `visee` — `false` si pertinente mais aucun profil actif ne cible sa famille),
`analyse` (`{faits, hypotheses}` ou null si écartée), `entreprises`, `fiches`, `diagnostic`.

### Diagnostic

`json_valides`, `json_invalides` (entiers), `rejets_validation` (sorties du LLM rejetées par les
contrôles, avec la raison), `erreurs`, `texte_analyse` (`article`, `titre`, `fourni` ou null),
`duree_s`, `llm_fournisseurs` (appels par `fournisseur:modèle`), `bascules_llm`.

### KpiResponse

`debut`, `fin`, `genere_le`, `articles_en_attente`, `total` (`KpiPeriode`), `par_jour` (liste de
`KpiPeriode`), `definitions` (définition et limite de chaque KPI).

`KpiPeriode` : `jour` (AAAA-MM-JJ, null pour le total), `articles_collectes`, `articles_pertinents`,
`taux_pertinence_pct`, `actualites_retenues_traitees`, `actualites_avec_opportunite_division`,
`taux_correspondance_pct`, `entreprises_avec_opportunite`, `entreprises_sourcees_pct`, `fiches`,
`fiches_notees`, `fiches_utiles`, `taux_fiches_utiles_pct` (pourcentages : nombre ou null si
dénominateur nul), `sante` (`SanteCollecte`).

### SanteCollecte

`articles_par_source` (`gdelt`, `googlenews`, `manuel`… → nombre), `fiches_titre_seul_pct`,
`gdelt_issues` et `gdelt_secondes_tentatives` (`articles`, `vide`, `refus` → nombre), `bascules_llm`
(par fournisseur quitté), `articles_regroupes`, `appels_llm_par_fournisseur`.

### HealthResponse

`statut` (`ok`, `degrade`), `mode`, `version`, `ollama` (hôte, joignable, modèles présents et
manquants), `reglages` (réglages effectifs, sans secret), `collections` (taille des index ChromaDB),
`messages` (problèmes détectés).

---

## 7. Valeurs possibles

| Type | Valeurs |
|---|---|
| Famille | `reglementation_sensorielle`, `matieres_premieres_aromatiques`, `tendances_gout_odorat`, `mouvements_entreprises_ff` |
| Type d'opportunité | `reformulation`, `lancement`, `substitution_ingredient`, `expansion_geographique`, `inconnu` |
| Division Givaudan | `Taste & Wellbeing`, `Fragrance & Beauty`, `inconnu` |
| Confiance | `élevé`, `moyen`, `spéculatif`, `inconnu` |
| Mode | `live`, `demo`, `dummy` |
| Source d'une actualité (`source_api`) | `gdelt`, `googlenews`, `gnews`, `manuel`, `demo`, `dummy` |
| Texte lu par le LLM (`texte_analyse`) | `article`, `titre`, `fourni` |
| Pays | Codes ISO 3166-1 alpha-2 (45 pays du vocabulaire, `data/vocab.json`), `UE`, `MONDE` |
