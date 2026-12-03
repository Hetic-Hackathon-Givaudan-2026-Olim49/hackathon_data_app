# Vérification du code (02/12/2026, mise à jour le 03/12/2026)

Relecture du code faite le 02/12/2026 sur la branche `veille-ciblage-continu` (commit `deac3f6`),
**sans modification**. Mise à jour le 03/12/2026 sur la branche `main` (commit `50a6639`) : les 52
fichiers et fonctions cités existent toujours ; les constats devenus faux sont corrigés au point g et
résumés ci-dessous.

**Évolutions depuis le 02/12** (sur `main`) :

- **Back-office protégé** : jeton `ADMIN_TOKEN` obligatoire sur toutes les routes `/admin…` (vide :
  back-office fermé, 403 ; jeton absent ou faux : 401), menu commun, pages santé de la collecte et
  retours des commerciaux, doublons listés (`veille/admin_ui.py`, `guard`, `nav` ;
  `veille/admin_pages.py` ; `veille/cluster.py`, `duplicate_pairs`).
- **Règle « sens de variation »** : seuls les sens portant sur un marché (prix, production, demande)
  comptent ; un verbe d'action de l'entreprise (« augmenter le dosage ») est ignoré
  (`veille/rules5.py`, `directions`).
- **Collecte** : quand toutes les requêtes GDELT d'un passage reviennent vides, Google News complète
  les requêtes vides (`veille/collect/__init__.py`, `collect`).
- **Période inversée** : `GET /report` et `GET /admin/kpis` renvoient un 422 explicite quand `debut`
  est postérieur à `fin` (`veille/api.py`, `_check_order`).
- **Tests de comportement** (hallucinations, injection, proactivité) : voir
  [eval/BILAN_TESTS.md](eval/BILAN_TESTS.md).
Chaque point renvoie au fichier et à la fonction qui le portent. « README » renvoie à la section qui
le documente (point e, regroupé en fin de document).

---

## a. Pertinence d'un article (étape 2)

| Élément | Comportement | Fichier, fonction |
|---|---|---|
| Texte comparé | Titre, suivi de la description si la source en fournit une (GDELT n'en fournit pas : titre seul en pratique). | `veille/filter.py`, `FamilyFilter.text_of` |
| Embeddings | `bge-m3` via Ollama, local (`EMBED_MODEL`). Même modèle pour les articles et les références. | `veille/rag_bridge.py`, `embed` ; `veille/settings.py`, `EMBED_MODEL` |
| Références | `data/families.json` : 4 familles (6 descriptions par langue, 8 pour « mouvements ») + `hors_perimetre` (6 contre-exemples par langue : tech, sport, politique, énergie…). Embeddings stockés dans ChromaDB (`veille_familles`), recalculés seulement si le texte change (empreinte SHA-1). | `veille/filter.py`, `load_families`, `reference_rows`, `sync_references` |
| Score d'une famille | Similarité cosinus (vecteurs normalisés), **maximum** sur les descriptions de la famille. | `veille/filter.py`, `FamilyFilter.score_vectors` |
| Langues | Seules les descriptions des langues demandées sont chargées : `NEWS_LANGUAGES` (défaut `french`) + la langue de l'article pour `/analyze`, langues de la requête pour `/opportunities`. Langue inconnue des références → `french`. | `veille/pipeline.py`, `_filter_languages` ; `veille/filter.py`, `get_filter` |
| Seuil 0,50 | `FILTER_THRESHOLD` (défaut 0,50), surchargeable par langue (`FILTER_THRESHOLD_FR`, `FILTER_THRESHOLD_EN`). Comparaison `score >= seuil`. | `veille/settings.py`, `threshold_for` |
| Règle « bat le hors périmètre » | Retenue si le meilleur score **≥ seuil ET > score `hors_perimetre`** (inégalité stricte). | `veille/filter.py`, `FamilyFilter.apply` |
| Ciblage | La famille retenue est la meilleure **parmi les familles ciblées** par l'union des profils actifs. `visee=False` : pertinente, mais aucune famille ciblée ne la retient (comptée à part dans les KPI). | `veille/filter.py`, `FamilyFilter.apply` ; `veille/profiles.py`, `union` |

Aucun LLM n'intervient à cette étape. Le score n'est pas une probabilité : c'est une proximité
sémantique avec des descriptions rédigées à la main.

---

## b. Ordre des fiches et classement des entreprises

| Restitution | Ordre | Fichier, fonction |
|---|---|---|
| `/report` | **Date du signal décroissante** (à défaut, date de création de la fiche), puis date de création. Puis une seule fiche par (événement, entreprise) : la première rencontrée, ordre conservé. Le nombre d'articles du groupe n'intervient pas. Filtre par profil, puis `limite`. | `veille/repository.py`, `list_fiches_with_groups` (SQL `ORDER BY COALESCE(f.date_signal, f.cree_le) DESC, f.cree_le`) ; `veille/cluster.py`, `one_per_event` ; `veille/api.py`, `report` |
| `/opportunities` | Ordre d'analyse : **une actualité par famille à tour de rôle**, chaque famille dans l'ordre décroissant du score du filtre, la famille dont la meilleure actualité a le meilleur score en premier. Dans une actualité : ordre des hypothèses de l'étape 5 (entreprise citée dans le titre ajoutée en tête si elle a dû être imposée). | `veille/pipeline.py`, `select_diverse`, `opportunities` ; `veille/opportunities.py`, `hypothesize` |
| File de la collecte continue | Score du filtre décroissant, puis date de collecte. | `veille/repository.py`, `next_pending` |

**Classement des entreprises (étape 4, sans LLM)** — `veille/match.py`, `match` :

- condition : au moins une catégorie de produits commune avec l'analyse (restreinte aux
  catégories des divisions ciblées) ;
- pays : si l'analyse cite des pays (UE développée en pays membres), l'entreprise doit y être
  commercialisée ; « MONDE », pas de pays, ou famille « matières premières » → critère neutre ;
- score = Σ sur les catégories communes de (1 + part lissée), part lissée = produits de
  l'entreprise dans la catégorie / (produits échantillonnés + 20) ; + 1 si pays commun, + 0,5 sinon ;
- entreprise **citée dans le titre** (nom ou marque ≥ 4 caractères) : rattachée même sans
  catégorie commune, score = 2 + catégories communes + 1 si pays commun, source = l'article ;
- tri : score décroissant puis nom ; `MAX_COMPANIES_PER_NEWS` = 5 premières.

Remarque : le README (section 7, « Pourquoi seulement 36,7 % ») parle d'« 1 point par catégorie
commune » ; le code applique 1 + part lissée (la part lissée reste inférieure à 1). La formule exacte
n'est écrite que dans la docstring de `veille/match.py`.

---

## c. Retours des commerciaux

| Élément | Détail | Fichier, fonction |
|---|---|---|
| Route | `POST /opportunities/{fiche_id}/feedback` ; corps `{utile: bool, commentaire?: str, profil_id?: str}`. 404 si fiche ou profil inconnu, 409 en mode démo. | `veille/api.py`, `feedback` ; `veille/models.py`, `RetourEntree` |
| Table | `retours (id INTEGER PK AUTOINCREMENT, fiche_id TEXT NOT NULL → fiches.id, profil_id TEXT, utile INTEGER NOT NULL, commentaire TEXT, cree_le TEXT NOT NULL)`, index sur `fiche_id`. | `veille/store.py`, `SCHEMA` |
| Écriture | Un avis = une ligne ; tous les avis sont conservés (historique). Commentaire vide → NULL. | `veille/repository.py`, `save_feedback` |
| Règle « dernier avis » | À la lecture : retours triés par `cree_le`, dictionnaire `fiche_id → utile` ; le dernier écrase les précédents. | `veille/kpi.py`, `_load` (`ORDER BY cree_le`), `_compute` (`latest`) |
| Exploitation actuelle | **Un seul usage** : KPI « taux de fiches utiles » (fiches jugées utiles / fiches notées, par jour et sur la période), affiché par `/admin` et `/admin/kpis`. | `veille/kpi.py`, `_compute` |
| Non exploité | Le **commentaire** et le **profil** ne sont lus nulle part (ni KPI, ni page). Aucun ajustement automatique (profils, prompts, seuils). Aucune page ne liste les retours. | — |
| Garde-fous | Le commentaire n'est jamais envoyé au LLM (aucun module LLM ne lit `retours`) ; aucune donnée personnelle (profil = identifiant de ciblage, facultatif). | `veille/llm.py`, `veille/analyze.py`, `veille/opportunities.py` (aucune lecture) |

**Doublons** (`POST /opportunities/{fiche_id}/doublon`) : crée une paire dans `paires` (origine
`doublon`) avec un avis `humain` « même événement » dans `avis_paires`. Exploités par le calcul du
seuil proposé (`veille/cluster.py`, `labelled_pairs`, `best_threshold`), mais **jamais affichés** :
la file d'annotation (`review_queue`) exclut les paires qui ont déjà un avis humain.

---

## d. Données de pays disponibles

| Donnée | Détail | Fichier, fonction |
|---|---|---|
| Pays extraits à l'étape 3 | Champ `pays` de l'analyse d'impact : codes ISO 3166-1 alpha-2 du vocabulaire contrôlé (45 pays), `UE` (13 pays membres), `MONDE`. Imposé par JSON Schema (énumération), puis normalisé. Consigne : « seulement les pays où les produits sont touchés ». | `veille/analyze.py`, `infer_impact`, `_system_impact` ; `veille/vocab.py`, `normalize_countries`, `expand_countries` ; `data/vocab.json` |
| Pays de commercialisation | `companies.json`, champ `pays` : nombre de produits par pays, issu des étiquettes `countries_tags` d'Open Food Facts / Open Beauty Facts sur un échantillon, pays ≥ 3 % de l'échantillon. Ex. Nestlé : FR 83, MX 8, CH 5, ES 5. Biais : OFF est surtout alimenté en France. | `veille/companies.py`, `profile`, `_keep` |
| Usage dans la jointure | Filtre et bonus de score (point b). Neutre pour « MONDE » et pour les matières premières (pays d'origine ≠ marché). | `veille/match.py`, `match`, `FAMILIES_WITHOUT_MARKET_COUNTRY` |
| Pays du média | `Actualite.pays_media`, rempli par GDELT (`sourcecountry`) ; « inconnu » pour Google News. **Non utilisé** par le pipeline. | `veille/collect/gdelt.py`, `parse_articles` ; `veille/models.py`, `Actualite` |
| Filtres GDELT possibles | Utilisé : `sourcelang:` (langue). Disponibles mais **non utilisés** : `sourcecountry:` (pays du média), `domain:`, `theme:` (thèmes GKG). Aucun filtre GDELT ne donne le pays **concerné** par l'événement. | `veille/collect/gdelt.py`, `GdeltSource.build_params` |
| Google News | Édition fixée par langue (`gl=FR` pour le français, `gl=US` pour l'anglais) : c'est un pays d'édition, pas un filtre géographique. | `veille/collect/googlenews.py`, `_EDITIONS` |
| Profils | Aucun critère de pays dans `ProfilCiblage` (familles, divisions, types seulement). | `veille/models.py`, `ProfilCiblage` |

---

## f. Chiffres mesurés pour la scalabilité

| Mesure | Valeur | Source de la mesure |
|---|---|---|
| Appels LLM par article analysé | **3** (3a faits, 3b impact, 5 hypothèses) ; **4** si l'entreprise citée dans le titre doit être imposée. 0 pour un article écarté par le filtre. | Évaluation V3 : 33 appels pour 11 articles analysés, 3 chacun (`eval/results_v3.json`, colonne `llm_fournisseurs` de la base d'évaluation) |
| Jetons par appel (Ollama, `qwen3:8b`) | Entrée **≈ 1 990** (1 560 à 2 480), sortie **≈ 510** (190 à 880) ; ≈ **7 500 jetons par article** | Mesure du 02/12 sur n03, n14, n17 (texte d'article lu), compteurs `prompt_eval_count` / `eval_count` d'Ollama. Groq n'est pas mesuré : son tokenizer diffère et le schéma JSON est ajouté au prompt système, donc un peu plus. |
| Durée d'analyse par article | **Ollama** (`qwen3:8b`, MacBook) : **112 à 140 s** avec texte d'article (3 appels de 15 à 66 s) ; 40 à 75 s en V2 (titres seuls surtout). **Groq** : **12 s** pour une actualité, 43 s avec une pause de quota (mesure du 01/12, README section 3) ; avec le quota journalier épuisé, 15 à 27 min d'attente par appel. | Mesure du 02/12 ; README section 7 (V2) ; journaux de l'évaluation V3 |
| Articles collectés / pertinents par passage | 3 passages continus (01/12, 06:46–07:55 UTC) : **133 collectés, 119 nouveaux, 36 retenus** (30 %), tous via Google News (GDELT refusé). | Base du passage réel (`passages`, `articles`) |
| Débit de la file | 36 articles analysés en 77 min (≈ 2,1 min par article, Groq avec bascules, attentes de quota incluses). 145 fiches. | Même base (`traite_le`) |
| Quotas Groq (offre gratuite, `gpt-oss-120b`) | 1 000 requêtes/jour, 8 000 jetons/min (en-têtes `x-ratelimit-*`) ; quota journalier de jetons non exposé, épuisé en cours d'après-midi le 01/12. | En-têtes HTTP de Groq ; journaux |
| Démo figée (V2) | 58 collectées, 31 retenues, 6 analysées, 27 fiches. | `data/demo/opportunities.json` |

Limites : mesures sur 3 articles (jetons) et une matinée de collecte (passages) ; à refaire sur une
semaine de collecte continue.

---

## g. Back-office

### Ce qu'affiche `/admin` (`veille/kpi.py`, `render_html`, alimenté par `kpi.compute`)

| Élément | Source |
|---|---|
| Période et formulaire début / fin | paramètres `debut`, `fin` de `GET /admin` |
| Lien « JSON » | `GET /admin/kpis` |
| 8 cartes : articles collectés, taux de pertinence, taux de correspondance, entreprises avec opportunité, entreprises sourcées, fiches utiles, en attente (file), fiches sur titre seul | `KpiResponse.total` (tables `articles`, `fiches`, `retours`) ; `articles_en_attente` = `repository.pending_count` |
| 3 courbes : articles par jour, taux par jour (correspondance, fiches utiles), réponses GDELT par jour | `KpiResponse.par_jour` |
| Tableau par jour (12 colonnes : collectés, pertinents, pertinence, correspondance, entreprises, fiches, utiles, sources, GDELT + 2e essai, bascules LLM, appels LLM) | `KpiResponse.par_jour` (table `passages` pour GDELT) |
| Définitions et limites | `kpi.DEFINITIONS` |

### Ce qu'affiche `/admin/clusters` (`veille/admin_clusters.py`, `render`)

| Élément | Source |
|---|---|
| Seuil appliqué, seuil par défaut | `cluster.threshold` (table `etat`, clé `seuil_regroupement`) ; `settings.CLUSTER_THRESHOLD` |
| Seuil proposé (erreurs, paires, dont humaines) + bouton « Appliquer » | `cluster.best_threshold(cluster.labelled_pairs())` ; bouton → `POST /admin/clusters/seuil` |
| Paires incertaines (0,62–0,88, sans avis humain), avis et justification du LLM, boutons « Même événement » / « Différent » | `cluster.review_queue` ; boutons → `POST /admin/clusters/avis` |
| Lien vers `/admin` | — |
| Équivalent JSON | `GET /admin/clusters/data` |

### Ce qui n'est pas branché ou pas accessible

Lignes Navigation, Santé de la collecte, Paires signalées comme doublons, Retours et Protection mises
à jour le 03/12 ; les autres datent de la relecture du 02/12.

| Élément | État |
|---|---|
| Navigation | Menu commun à toutes les pages : KPI, Santé de la collecte, Regroupement, Retours (`veille/admin_ui.py`, `nav`). |
| KPI calculés mais non affichés | `actualites_retenues_traitees`, `actualites_avec_opportunite_division` (numérateur et dénominateur de la correspondance), `fiches_notees`, `fiches_utiles` (seul le taux est affiché), `sante.articles_regroupes`, `sante.fiches_titre_seul_pct` par jour, totaux de santé sur la période (sources, GDELT, bascules, appels : seulement par jour). |
| Santé de la collecte | Page `/admin/sante` (passages, sources, bascules LLM) et JSON `/admin/sante/data` (`veille/admin_pages.py`, `render_sante`). |
| Paires signalées comme doublons | Enregistrées (`paires.origine = 'doublon'`, avis `humain`), comptées dans la proposition de seuil, et listées sur `/admin/clusters` (`veille/cluster.py`, `duplicate_pairs`). |
| Paires annotées | Aucune vue des paires déjà annotées (humain ou LLM), en dehors du compteur. |
| Retours des commerciaux | Page `/admin/retours` et JSON `/admin/retours/data` (`veille/admin_pages.py`, `render_retours`). |
| Protection | Jeton `ADMIN_TOKEN` obligatoire sur toutes les routes `/admin…` (`veille/admin_ui.py`, `guard`) : en-tête `X-Admin-Token`, ou `/admin?token=…` une fois puis cookie HttpOnly. |
| Lancement de la pré-annotation | Ligne de commande uniquement (`python -m veille.cluster preannoter --demo`), indiquée sur la page si aucune paire n'est annotée. |

---

## e. Documentation dans le README

| Sujet | Documenté ? | Où, et ce qui manque |
|---|---|---|
| a. Pertinence (étape 2) | **Oui** | Section 2 (tableau du pipeline), section 3 (« Filtre », références par langue, score = maximum), section 7 (seuil 0,50 et pourquoi il ne bouge pas). La règle « bat le hors périmètre » n'est mentionnée que brièvement (section 2) ; l'inégalité stricte et le rôle de `visee` sont décrits dans la partie Profils. |
| b. Ordre des fiches | **Non** | Aucune section ne dit que `/report` trie par date du signal décroissante, ni que `/opportunities` alterne les familles. Seul point écrit : la taille du groupe n'influe pas sur la priorité (section 3, Regroupement). |
| b. Classement des entreprises | **Partiel** | Section 2 (tableau : catégories et pays, `raison`, `source`) ; section 7 (« 1 point par catégorie commune », formule approchée). Ni la part lissée, ni le bonus pays, ni la règle « citée dans le titre » (+2), ni la limite de 5 entreprises ne sont décrits. |
| c. Retours | **Partiel** | Route et KPI « fiches utiles » (section 3, KPI ; section 6) ; règle « dernier avis » dans le tableau des KPI. Pas de description de la table, ni du fait que commentaire et profil ne sont pas exploités. |
| d. Pays | **Partiel** | Pays de commercialisation (section 4, sources ; section 7, correction a : pays d'origine des matières premières). Pays du média cité dans le tableau des sources. Rien sur les filtres GDELT par pays ni sur l'absence de critère pays dans les profils. |
| f. Scalabilité | **Partiel** | Durée Ollama V2 (40–75 s), quotas Groq (section 8, Limites), 3 appels par article implicite. Pas de chiffres de jetons ni de débit de la file. |
| g. Back-office | **Oui pour l'existant** | `/admin`, `/admin/kpis`, `/admin/clusters` décrits (sections 3 et 6). Les manques listés au point g ne sont pas signalés. |

## h. Cas relevés par la notation des hypothèses V3 (02/12)

Vérifications faites en rejouant les réponses LLM **en cache** (aucun nouvel appel), avec le code
actuel, sur l'entrée exacte de `/analyze`.

### n13 (Soft Drinks Industry Levy, Royaume-Uni) : pourquoi `qwen3:8b` ne produit aucune hypothèse

| Étape | Ce qui se passe | Où |
|---|---|---|
| 3a, faits | `qwen3:8b` renvoie **les deux faits de l'exemple fictif du prompt** (« Les prix de la vanille ont augmenté de 40 % », « Un cyclone a frappé Madagascar ») au lieu d'extraire ceux du texte (policy paper en anglais, 6 000 caractères). | `veille/analyze.py`, `FEWSHOT_FAITS` |
| Contrôle des citations | Les deux citations sont introuvables dans l'article : les deux faits sont **rejetés** (« 3a : fait rejeté (citation introuvable dans l'article) »). | `veille/analyze.py`, `extract_facts` (`overlap` < `CITATION_MIN_OVERLAP`) |
| 3b, chaîne d'impact | Sans aucun fait, l'étape 3b n'est **pas appelée** : analyse vide (catégories et pays vides, confiance « inconnu »). | `veille/analyze.py`, `infer_impact` (`if not facts`) |
| 4 et 5 | Aucune catégorie : la jointure ne renvoie aucune entreprise, l'étape 5 n'a rien à faire. 1 seul appel LLM sur cette actualité. | `veille/match.py`, `match` |

Le contrôle a fonctionné (aucun fait inventé n'est passé) ; le défaut est le modèle local, qui
recopie l'exemple sur un texte long en anglais. Groq extrait correctement les faits de n13.

### n13 : pourquoi la jointure ne filtre pas sur le Royaume-Uni (version Groq)

- L'étape 3 (Groq) renvoie `pays: ["UE"]` pour une mesure britannique. GB existe pourtant dans le
  vocabulaire contrôlé (`data/vocab.json`).
- La jointure développe « UE » en pays membres (`vocab.expand_countries`) et garde les entreprises
  commercialisées dans l'un d'eux ; la raison affiche ces pays (« commercialisée en BE, DE, ES, FR… »).
  Elle fait exactement ce qu'on lui demande.
- Les 5 entreprises rattachées **ont GB** parmi leurs marchés dans `data/companies.json` : Unilever
  (11 produits), Monster Beverage (11), The Coca-Cola Company (4), JDE Peet's (4), Lavazza (3). La
  raison n'affiche que l'intersection avec les pays demandés, d'où l'impression qu'elles n'y sont pas.
- Conclusion : erreur du LLM à l'étape 3 (le Royaume-Uni n'est plus dans l'UE), pas un code pays mal
  écrit ni une jointure défaillante. Pas de correction simple sans nouvel appel LLM : documenté comme
  limite (README sections 7 et 8).

### n15 et n03 : contresens non détectés par la règle « sens de variation »

Voir README section 7 et `test_rule_variation_known_limit_n15_n03` (`tests/test_rules5.py`) : la
baisse du cacao n'est exprimée que par des chiffres, et le seul sens détecté dans les faits (« 4 %
plus cher ») porte sur les friandises ; « maîtriser les coûts » n'affirme aucun sens.

