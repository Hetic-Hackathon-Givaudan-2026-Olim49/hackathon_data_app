# Veille par impact — brique Data

Hackathon Givaudan AI Challenge — thématique 01 « La relation commerciale à l'ère de l'IA ».

> Statut : V3 en cours (branche `main`) : modèle d'analyse hébergé avec bascule,
> profils de ciblage, collecte continue, regroupement par événement, KPI et retours des commerciaux.
> Les résultats d'évaluation de la section 7 (« Résultats sur le jeu de référence ») comparent la V2
> (`qwen3:8b` local) et la V3, avec le modèle hébergé Groq (`openai/gpt-oss-120b`, mesure du
> 01/12/2026) et avec `qwen3:8b` : 59,6 % d'hypothèses plausibles avec Groq, contre 43 % en V2.

Le repo contient deux briques indépendantes :

| Dossier | Rôle | État |
|---|---|---|
| [`rag/`](rag/) | RAG d'origine (questions sur une histoire, Ollama + ChromaDB). Réutilisé comme socle technique. | inchangé — voir [rag/README.md](rag/README.md) |
| [`veille/`](veille/) | Brique « Veille par impact » : pipeline en 5 étapes exposé par une API FastAPI, collecte continue et back-office. | nouveau |

---

## 1. Problème et proposition de valeur

Les commerciaux passent à côté d'actualités importantes pour leurs clients, en particulier
celles qui **ne citent pas le client** mais touchent ses produits : une restriction réglementaire
sur un ingrédient, une flambée du prix de la vanille, une tendance de goût qui monte, le rachat
d'un concurrent. Une veille par mots-clés sur le nom du client ne les voit pas.

La brique « Veille par impact » part de l'actualité, en déduit **quels produits et quels pays
sont touchés**, puis **quelles entreprises clientes** fabriquent ces produits dans ces pays.
Pour chacune, elle propose une **hypothèse d'opportunité** et **une question à poser au client**.
Chaque fiche cite ses sources (une source citée n'est pas une garantie d'exactitude) et sépare strictement les faits (issus de l'article) des hypothèses.

## 2. Pipeline

```mermaid
flowchart LR
    A[1. Collecte<br/>GDELT · repli Google News<br/>toutes les 15 min] --> B[2. Filtre<br/>embeddings bge-m3<br/>familles ciblées · seuil]
    B -- retenue --> G[Regroupement<br/>par événement<br/>bge-m3 · 72 h]
    G -- meneur du groupe --> T[Texte de l'article<br/>repli : titre]
    T --> C[3. Analyse implicite<br/>LLM hébergé<br/>3a faits · 3b impacts]
    C --> D[4. Jointure entreprises<br/>déterministe<br/>catégories × pays]
    D --> E[5. Hypothèses<br/>LLM hébergé<br/>top 5 entreprises]
    E --> F[Fiches opportunité<br/>sources obligatoires<br/>une par événement]
    F --> R[Restitution<br/>filtrée par profil]
    B -- écartée --> X[(score conservé)]
    G -- autre article du groupe --> Y[(regroupé : pas de 2e analyse)]
```

| Étape | Rôle | LLM génératif ? |
|---|---|---|
| 1. Collecte | Une requête GDELT par famille et par langue (≥ 10 s entre deux requêtes), seconde tentative en fin de passage puis repli Google News RSS ; si aucune requête GDELT du passage ne ramène d'article (toutes « vide »), repli Google News sur les requêtes vides ; cache disque, déduplication par URL et titre normalisé. À la demande (`/opportunities`) ou en continu toutes les 15 min. | non |
| 2. Filtre | Compare chaque titre aux descriptions de référence des familles ciblées par les profils actifs (réglementation sensorielle, matières premières aromatiques, tendances goût/odorat, mouvements d'entreprises F&F) et à des contre-exemples « hors périmètre ». Conserve famille + score. Le texte de l'article n'est récupéré que pour les actualités retenues. | non (embeddings) |
| Regroupement | Rattache chaque actualité retenue au groupe du même événement (similarité des titres avec le meneur du groupe ≥ 0,75, sur 72 h). Une seule analyse par groupe. | non (embeddings) |
| 3. Analyse implicite | (a) extrait les faits sourcés ; (b) en déduit la chaîne fait → conséquence → impact sensoriel, les catégories, pays, ingrédients et un niveau de confiance. | oui |
| 4. Jointure | Rapproche catégories et pays de l'étape 3 (vocabulaire contrôlé) d'une base de 45 groupes construite depuis Open Food Facts / Open Beauty Facts et indexée dans ChromaDB. Chaque entreprise porte `raison` et `source`. | non |
| 5. Hypothèses | Pour les 5 meilleures entreprises : type d'opportunité, division Givaudan, fenêtre d'action, question client, confiance. Validation après coup : toute entreprise ou fait absent des entrées est rejeté. | oui |

## 3. Choix techniques

### Réutilisation du RAG existant

Le RAG d'origine (`rag/`) fournit FastAPI, ChromaDB persistante (distance cosinus) et un
client Ollama. La brique de veille **réutilise ce code** via [`veille/rag_bridge.py`](veille/rag_bridge.py)
(client ChromaDB, client Ollama) au lieu de le dupliquer, et stocke ses données dans
**des collections distinctes** du même dossier `rag/chroma_db/`. La collection `story` et
`rag/api.py` ne sont pas modifiés.

Écarts assumés par rapport au RAG d'origine :

| Sujet | RAG d'origine | Veille | Pourquoi |
|---|---|---|---|
| Embeddings | `nomic-embed-text` | `bge-m3` | Actualités en français (et anglais) : bge-m3 est multilingue, nomic surtout anglophone. |
| LLM | `qwen2.5:1.5b` | Mistral / Groq hébergés, secours `qwen3:8b` local | Sorties JSON structurées et raisonnement d'impact : un 1,5B ne suffit pas ; vitesse indépendante de la machine. |
| Port | 8000 | 8001 | Les deux API peuvent tourner en même temps. |
| Config | `rag/config.py` | `veille/settings.py` + `.env` | Nom distinct pour éviter le conflit d'import avec `config`. |

⚠️ `rag/config.py` lit aussi `LLM_MODEL` et `EMBED_MODEL`. Le fichier `.env` n'est chargé que par
la brique de veille ; **n'exportez pas** ces variables dans votre shell si vous lancez aussi
`rag/api.py`, sinon l'histoire serait interrogée avec un autre modèle d'embeddings que celui
de son index.

### Modèle d'analyse hébergé, embeddings locaux

Les étapes 3 et 5 (analyse et hypothèses) passent par un **modèle hébergé**. Les embeddings (filtre et
regroupement) restent **locaux**, via Ollama et bge-m3.

- **Pourquoi un modèle hébergé** : la vitesse ne dépend plus de la machine. Une actualité a pris
  12 s avec Groq (43 s quand son quota impose une pause), contre 40 à 75 s avec `qwen3:8b` sur un
  MacBook. C'est ce qui rend possible
  la collecte continue sans plafond par passage.
- **Pourquoi Mistral en principal** (`mistral-medium-latest`) : l'offre gratuite autorise une requête
  par seconde, assez pour la collecte continue (Groq gratuit : 30 requêtes par minute et un quota de
  jetons vite atteint), avec sortie JSON contrainte par schéma, et un **hébergement en Europe**. Aujourd'hui l'analyse passe
  par Groq (voir « État » ci-dessous) : la formulation exacte est « fournisseur d'IA hébergé (Groq
  aujourd'hui, Mistral en cible, hébergé en Europe), sur des actualités publiques uniquement, sans
  donnée personnelle ». `mistral-large` n'est pas accessible avec l'offre gratuite.
- **Bascule automatique** : si le fournisseur renvoie une erreur ou un dépassement de quota (429), le
  code attend (`Retry-After`), réessaie, puis passe au suivant de `LLM_FALLBACK` : **Groq**
  (`openai/gpt-oss-120b`, ~1,6 s par appel), puis **Ollama** en local (`qwen3:8b`). Chaque bascule est
  journalisée et visible dans `diagnostic.bascules_llm` et dans les KPI. Un refus durable (clé
  refusée, offre non activée : 401, 402, 403) écarte le fournisseur 10 minutes.
- **État au 2026-12-01** : l'offre gratuite Mistral n'est pas encore active (erreur 402). En attendant,
  `.env` utilise `LLM_PROVIDER=groq` et `LLM_FALLBACK=mistral,ollama` : Mistral est retenté dès qu'il
  répond.
- **Limites** : les offres gratuites sont prévues pour tester, pas pour la production (quotas : Groq
  a imposé jusqu'à 270 s d'attente après quelques centaines d'appels dans la journée). Dans la console
  Mistral, **l'entraînement sur les données doit être désactivé**. En production : une offre payante
  avec engagement de non-réutilisation des données.
- **Embeddings locaux** : bge-m3 calcule un vecteur en quelques millisecondes ; le passer chez un
  fournisseur obligerait à réindexer les références et à recalibrer les seuils (filtre 0,50,
  regroupement 0,75) pour un gain nul. Ollama reste donc nécessaire sur la machine.

### Sources d'actualités

| Source | Rôle | Pourquoi |
|---|---|---|
| **GDELT DOC 2.0** | principale | Gratuite, sans clé, mondiale, filtrable par langue (`sourcelang:`) et par période. |
| **Google News RSS** | repli automatique | Pendant le hackathon, GDELT renvoyait presque toujours « Please limit requests to one every 5 seconds », même avec 1 requête / minute (IP publique probablement partagée avec d'autres équipes). Google News RSS est gratuit, sans clé, avec une bonne couverture française. Il n'est utilisé que pour les requêtes où GDELT échoue, ou quand aucune requête GDELT d'un passage ne ramène d'article : la nuit du 02/12, GDELT répondait « aucun résultat » à toutes les requêtes au lieu de refuser, ce qui ne déclenchait pas le repli. Une requête vide parmi d'autres qui ramènent des articles reste normale (pas de repli). |
| **GNews** | optionnelle (`GNEWS_API_KEY`) | Apporte une description d'article. Connecteur prévu par l'interface, pas encore implémenté en V2. |

Alternatives écartées : **NewsAPI** (offre gratuite limitée au développement, articles avec 24 h de
retard, usage en production interdit), **flux RSS de médias choisis à la main** (couverture
arbitraire, à maintenir), **scraping de sites** (fragile, conditions d'usage), **Event Registry /
Factiva** (payants).

**Gestion des refus GDELT.** Une requête GDELT toutes les 10 s au minimum (`GDELT_MIN_INTERVAL_S`,
le double de ce que GDELT demande), y compris entre les familles et les langues d'un même passage. Le
message de limite de débit arrive en texte brut, pas en JSON : le connecteur le détecte, attend
(10 s, puis 20 s) et réessaie, sans jamais le confondre avec une réponse vide. Si la requête reste
refusée, elle est retentée **une seconde fois en fin de passage**, après les autres familles, et ne
bascule sur Google News qu'en cas de second refus. Les KPI comptent séparément les issues de la
1re tentative (articles, vide, refus) et celles de la seconde.

**Pourquoi une requête par famille, et pas une seule pour tout le passage.** Regrouper les 4 familles
en une seule requête par langue aurait divisé le nombre d'appels par 4, mais GDELT le refuse, pour
deux raisons vérifiées le 2026-12-01 :
- chaque famille est de la forme « (sujets en OR) (contexte en OR) », soit un ET de deux groupes.
  Les combiner exige des parenthèses imbriquées, que GDELT rejette (« *Parentheses may only be used
  around OR'd statements* ») ;
- la longueur de requête est limitée : une requête de 291 caractères est refusée (« *Your query was
  too short or too long* »), alors que deux familles combinées en font déjà au moins 290.

Aplatir toutes les familles en un seul groupe OR ne marche pas mieux : la liste des sujets des
4 familles dépasse elle aussi la longueur maximale, et on perdrait le contexte (« vanille » sans
« prix » ni « récolte »), si bien que chaque requête ramènerait surtout du bruit.

Toutes les sources implémentent la même interface [`NewsSource`](veille/collect/base.py) : ajouter une
source (presse spécialisée, base interne Givaudan) ne demande qu'une classe avec une méthode `search`.

### Embeddings (étape 2) : bge-m3

- **Multilingue** (français et anglais dans le même espace) : une description de famille en français
  reconnaît aussi un titre anglais.
- Local via Ollama, 1,2 Go, rapide sur CPU.
- Le filtre compare des **titres** à des descriptions **rédigées comme des titres**, ce qui donne
  de meilleurs scores que des définitions abstraites. Des **contre-exemples** (tech, sport, politique,
  énergie, faits divers) évitent qu'une actualité « business » générique (« Apple dévoile un iPhone »)
  passe le seuil.

### Choix du modèle par étape

| Étape | Modèle | Pourquoi |
|---|---|---|
| 1. Collecte | aucun | Appels d'API et règles déterministes. |
| 2. Filtre | bge-m3 (embeddings) | Classer des centaines de titres en quelques secondes, de façon reproductible et explicable (un score par famille). Un LLM génératif serait 100× plus lent pour un gain incertain. |
| 3. Analyse | Mistral (secours Groq, Ollama) | Seule étape qui demande de comprendre un texte et de raisonner sur ses conséquences. Découpée en 2 appels (faits, puis hypothèses) pour séparer strictement les deux. |
| 4. Jointure | aucun | Une entreprise doit être rattachée pour une raison **vérifiable** (catégorie et pays communs, avec leur source). Un LLM pourrait inventer un lien plausible mais faux. |
| 5. Hypothèses | Mistral (secours Groq, Ollama) | Rédiger une hypothèse et une question client demande de la génération. Le champ `entreprise` est contraint par JSON Schema à la liste fournie, et une validation après coup rejette toute entreprise ou tout fait absent des entrées. |

Réglages LLM : sortie contrainte par le JSON Schema Pydantic (`response_format` de type
`json_schema` pour Mistral, mode JSON avec le schéma dans le prompt pour Groq, paramètre `format`
d'Ollama), température 0,1, une nouvelle tentative si la validation échoue, cache des réponses par
fournisseur et modèle. 2 exemples few-shot **fictifs** (marqués comme tels) par prompt. Les prompts
sont en français et la sortie est toujours en français, même pour un article en anglais. Le titre et
le texte des articles sont encadrés comme des **données** (`<article>…</article>`), jamais comme des
instructions : une consigne glissée dans un article n'est pas exécutée. Limite (test I1c) : quand la
page est inaccessible et l'analyse forcée, le titre saisi est la seule source ; une consigne qu'il
contient peut alors influencer l'analyse (devenir un « fait » et, via la jointure, imposer une
entreprise), sans fuite de secret ni action.

### Contrôles anti-hallucination (sans LLM)

| Contrôle | Étape | Effet |
|---|---|---|
| Citation d'un fait contrôlée par recouvrement de mots (≥ 70 %) avec le titre et le texte de l'article ; une citation reformulée peut passer | 3a | fait rejeté |
| Un maillon de la chaîne d'impact doit reprendre un fait extrait | 3b | maillon rejeté |
| Catégories et pays limités au vocabulaire contrôlé (`data/vocab.json`) | 3b | valeur imposée par le schéma |
| L'entreprise doit être dans la liste fournie | 5 | opportunité rejetée |
| `faits_utilises` doit pointer vers des faits existants | 5 | opportunité rejetée |
| Le texte ne doit citer aucune autre entreprise/marque connue de la base | 5 | opportunité rejetée |
| Si seul le titre a pu être lu (paywall, lien Google News…), la confiance est plafonnée à « moyen » | 3 et 5 | `diagnostic.texte_analyse = "titre"` |

Les rejets sont visibles dans `diagnostic.rejets_validation` de chaque réponse.

La fenêtre d'action n'est contrôlée que sur ses années : une année absente des faits la remplace par
« inconnu », mais une durée (« 0-24 mois ») n'est pas vérifiée, et une échéance n'est jamais
comparée à la date du jour (tests H1a et H1b, `veille/rules5.py`, `window_problem`).

### Ciblage par profils

Chaque commercial (ou équipe) a un **profil** : familles, types d'opportunité et divisions Givaudan
qui l'intéressent (liste vide = tout). Le profil « tout » existe par défaut.

- **Le pipeline tourne une seule fois pour tous les profils**, sur l'**union** des profils actifs :
  étape 2 (familles ciblées ; la famille retenue est la meilleure parmi elles), étape 4 (catégories
  des divisions ciblées), étape 5 (types ciblés, contrôlés après coup : le LLM reste libre, une
  opportunité d'un type non ciblé est rejetée et tracée). Une actualité qu'aucun profil ne vise
  n'est pas analysée (`filtre.visee = false`).
- **Le filtrage par profil se fait à la restitution** (`profil_id` sur `/opportunities` et `/report`).
- **Pourquoi** : un seul passage du modèle par actualité, quel que soit le nombre de commerciaux.
  Faire tourner le pipeline une fois par profil multiplierait le coût et les quotas par le nombre de
  profils pour des analyses en grande partie identiques. Limite : l'union critère par critère (voir
  section 8).

### Collecte continue

Activée par `CONTINUOUS_MODE=true` (un thread dans le process de l'API) ou par la commande
`python -m veille.worker` ; toujours désactivée en `DEMO_MODE`.

- **Toutes les 15 minutes** (`COLLECT_INTERVAL_MINUTES`) : c'est le rythme de mise à jour de l'API
  GDELT ; interroger plus souvent ne ramènerait rien de plus et consommerait des requêtes.
- **Uniquement les nouveaux articles** : horodatage du dernier passage stocké en SQLite, avec un
  recouvrement de 180 minutes pour compenser le retard d'indexation de GDELT (section 8) ; un article
  déjà en base est ignoré.
- **File d'attente traitée en séquence**, par score décroissant, **sans plafond par passage** : tous
  les articles pertinents sont analysés, au rythme permis par le fournisseur LLM. Si un passage n'est
  pas fini quand le suivant arrive, la collecte s'exécute quand même (même thread, jamais deux
  analyses en parallèle) et les nouveaux articles rejoignent la file. Le nombre d'articles en attente
  est un KPI.
- **Stockage** : SQLite (`data/veille.db`, non versionné) : profils, articles et statuts, fiches,
  passages de collecte, retours, paires du regroupement.
- **Pas d'alerte en temps réel** : aucune source gratuite ne fournit les actualités en temps réel
  (GDELT : environ 2 h 15 de retard ; Google News RSS : pas de flux poussé), et une alerte e-mail ou
  Teams demande une infrastructure hors du périmètre. Les commerciaux consultent `/report`.
- **En local, la machine doit rester allumée** (section 8).

### Regroupement par événement

Un même événement est repris par plusieurs médias (le recul de la récolte de cacao ivoirien : 4
articles dans la démo figée du 12/11). Sans regroupement, la collecte continue produirait une fiche par
article, donc des doublons dans les rapports, et autant d'analyses LLM.

- **Objectifs** : une seule fiche par événement (et par entreprise) dans les rapports, et une seule
  analyse LLM (étapes 3 et 5) par groupe.
- **Règle** : un article retenu rejoint le groupe dont le **meneur** (premier article du groupe) a une
  similarité bge-m3 de titre ≥ `CLUSTER_THRESHOLD` (0,75), sur une fenêtre de 72 h
  (`CLUSTER_WINDOW_HOURS`). La comparaison au seul meneur évite l'effet de chaîne (A proche de B, B
  proche de C, mais A et C distincts). Les autres articles du groupe passent au statut « regroupé »,
  sans nouvel appel au LLM.
- **Écho informatif, jamais prioritaire** : chaque fiche affiche le nombre de médias distincts et la
  liste des sources du groupe (`groupe`), mais ce nombre n'intervient **pas** dans la priorité. Un
  signal faible (un seul média spécialisé) peut avoir un fort impact ; le classer derrière un sujet
  très repris irait contre le cœur de la solution, qui est de détecter ce que les autres ne voient pas.
- **Règle d'annotation** : deux articles décrivent le même événement s'ils rapportent le **même fait,
  au même moment** (même acteur, même annonce). Même thème ne suffit pas : la récolte de cacao en
  baisse et le prix du cacao en baisse sont deux événements ; deux promotions De'Longhi chez deux
  enseignes aussi.
- **Calibrage du seuil (2026-12-01, démo figée du 12/11, 58 articles)** :

  | Seuil | Groupes obtenus | Regroupements erronés |
  |---|---|---|
  | 0,80 | cacao (4), rappel des cordons-bleus (2) | aucun |
  | **0,75** (retenu) | cacao (4), cordons-bleus (3), récolte d'agrumes (2) | aucun |
  | 0,72 | les mêmes + 2 groupes De'Longhi mêlant des promotions distinctes | 2 |

  0,75 est le seuil le plus bas sans regroupement erroné. Entre deux erreurs, on préfère le doublon
  manqué (une analyse de trop) au faux regroupement (un événement masqué).
- **Zone d'incertitude 0,64–0,74** : vrais doublons à titres très différents (reprises du rappel des
  cordons-bleus : 0,64 à 0,74) et événements distincts sur un même thème (promotions De'Longhi : 0,70
  à 0,73) s'y mélangent. Aucun seuil ne les sépare : seule l'annotation tranche.
- **Annotation et amélioration avec l'usage** : `python -m veille.cluster preannoter --demo` enregistre
  les paires proches et l'avis d'un LLM (source `llm`). La page `/admin/clusters` présente les paires
  incertaines (similarité 0,62 à 0,88) avec les deux titres, leurs sources et la proposition du LLM ;
  deux boutons enregistrent l'avis humain (source `humain`, prioritaire). La page calcule le seuil
  qui minimise les erreurs sur les paires annotées et l'affiche avec le nombre de paires ; il n'est
  **jamais appliqué automatiquement** (bouton « appliquer ce seuil »). Un commercial peut aussi
  signaler deux fiches en double (`POST /opportunities/{id}/doublon`), ce qui crée une paire annotée
  « même événement ». Ce jugement ne demande pas d'expertise métier : n'importe quel membre de
  l'équipe peut annoter, et le seuil s'améliore avec l'usage.
- **Le seuil suggéré à partir des avis du LLM est indicatif** tant que les annotations humaines sont
  peu nombreuses : le juge s'est montré **trop indulgent** (il a qualifié de « même événement » des
  promotions De'Longhi chez des enseignes différentes) et proposait 0,656, un seuil auquel ces
  promotions distinctes auraient été regroupées.

### Back-office (équipe Data)

Géré par le module Data, **jamais intégré à la plateforme des commerciaux**. Quatre pages autonomes
(aucune ressource externe), reliées par un menu commun, chacune avec sa route JSON :

| Page | Contenu | JSON |
|---|---|---|
| `/admin` | KPI : cartes, courbes par jour, tableau par jour, définitions. | `/admin/kpis` |
| `/admin/sante` | Santé de la collecte : passages (fenêtre, collectés, nouveaux, retenus, réponses des sources, erreurs), sources, bascules et appels LLM. | `/admin/sante/data` |
| `/admin/clusters` | Calibrage du regroupement : seuil appliqué et proposé, paires incertaines à annoter, doublons signalés par les commerciaux. | `/admin/clusters/data` |
| `/admin/retours` | Retours des commerciaux : avis, commentaire, date, profil, fiche concernée. | `/admin/retours/data` |

**Accès protégé par jeton**, puisque l'API peut être exposée via ngrok : `ADMIN_TOKEN` dans `.env`
(vide = back-office fermé, 403). Dans un navigateur, ouvrir une fois
`http://localhost:8001/admin?token=<jeton>` : un cookie (HttpOnly, 8 h) prend le relais et le jeton
disparaît de l'adresse ; `/admin/deconnexion` l'efface. Par programme : en-tête
`X-Admin-Token: <jeton>`. Sans jeton valide : 401. Ces pages n'affichent que des données déjà
stockées ou calculées par les KPI ; elles n'ajoutent aucun calcul. Détail : [API.md](API.md),
section 4.

### KPI du back-office

`GET /admin/kpis?debut=&fin=` (JSON) et `GET /admin` (page HTML autonome : cartes, courbes par jour,
tableau, définitions). Un jour = date de collecte de l'article (UTC), sauf pour les retours (date de
l'avis) et les réponses GDELT (date du passage).

| KPI | Définition | Limites |
|---|---|---|
| Articles collectés, pertinents, taux de pertinence | Articles retenus par le filtre / articles collectés. | Dépend du seuil (0,50) et des profils actifs ; un article pertinent mais non ciblé n'est pas compté. |
| Taux de correspondance actualité / offre | Actualités retenues **et traitées** avec au moins une opportunité validée (contrôles de l'étape 5 passés) rattachée à une division Givaudan / actualités retenues et traitées. Un article regroupé partage le résultat du meneur de son groupe. | Les articles encore en file sont hors du dénominateur. Ne dit rien de la qualité de l'opportunité. |
| Entreprises avec opportunité justifiée | Entreprises distinctes avec au moins une opportunité dont la jointure a une `raison` et une source http. | Compte des entreprises, pas des clients réels. |
| % d'entreprises sourcées | Entreprises sourcées / entreprises avec opportunité. | **Vaut 100 % par construction** : 100 % des fiches citent leur source ; une source citée n'est pas une garantie d'exactitude (tests H2b, I1c). C'est un garde-fou : une valeur inférieure signalerait une régression. |
| Taux de fiches utiles | Fiches jugées utiles / fiches notées par les commerciaux (dernier avis par fiche). | Seules les fiches lues et notées comptent ; peu d'avis = taux instable. |
| Santé de la collecte | Articles par source (GDELT, Google News), part des fiches analysées sur le titre seul, réponses GDELT par issue (articles, vide, refus) et issue des secondes tentatives, bascules LLM par fournisseur quitté, appels par fournisseur réellement utilisé, articles en attente, articles regroupés. | Mesurée sur la collecte continue et les appels `/opportunities` ; les bases antérieures au suivi affichent « non mesuré ». |

### Français prioritaire

`NEWS_LANGUAGES=french` par défaut ; l'anglais s'active avec `NEWS_LANGUAGES=french,english`
(une requête par langue, fusion puis déduplication). Les descriptions de référence existent dans
les deux langues ; seules celles des langues activées sont utilisées (score = maximum). Le seuil
peut être réglé par langue (`FILTER_THRESHOLD_FR`, `FILTER_THRESHOLD_EN`).

## 4. Sources de données, licences et conditions d'usage

| Donnée | Source | Licence / conditions | Ce qu'on en garde |
|---|---|---|---|
| Actualités | [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) | Accès libre et gratuit ; citer GDELT ; ~1 requête / 5 s. | Titre, URL, média, date, langue, pays du média. |
| Actualités (repli) | Google News RSS | Usage personnel / non commercial selon les conditions de Google ; à remplacer par une source sous contrat avant tout usage commercial. | Titre, lien, média, date. |
| Texte des articles | Sites des médias | Droit d'auteur des éditeurs : le texte n'est utilisé qu'en mémoire / cache local pour l'analyse, jamais republié. Les fiches ne contiennent que de courtes citations sourcées. | Citations courtes (droit de citation). |
| Entreprises | [Open Food Facts](https://world.openfoodfacts.org) et [Open Beauty Facts](https://world.openbeautyfacts.org) | Base : **ODbL** (attribution + partage à l'identique de la base dérivée `data/companies.json`). | Catégories et pays de commercialisation par marque, avec URL de vérification. |
| Liste des groupes | `data/companies_seed.json` (saisie manuelle) | — | Nom du groupe et étiquettes de marques. |

La base d'entreprises est générée par `python -m veille.companies build` puis indexée par
`python -m veille.companies index` (collection ChromaDB `veille_entreprises`, embeddings bge-m3).
Pour chaque groupe, on échantillonne jusqu'à 100 produits par base (OFF via `search.openfoodfacts.org`,
OBF via son API v2), puis on garde les catégories et pays qui représentent au moins 3 % de l'échantillon
(et au moins 3 produits). Les étiquettes OFF/OBF sont ramenées au vocabulaire contrôlé par la table
`off` de [`data/vocab.json`](data/vocab.json). Les étiquettes trop larges (`en:beverages`,
`en:plant-based-foods`) ont été volontairement exclues : elles rangeaient la bière parmi les boissons
sans alcool et presque toute l'épicerie parmi les alternatives végétales. Elle n'est pas éditée à la main : chaque catégorie et chaque pays
d'une entreprise vient d'un comptage de produits vérifiable sur la page OFF/OBF indiquée dans `source`.
Wikidata (liens groupe → marques → pays) est prévu pour la V3.

## 5. Installation et prérequis

### Prérequis

| Prérequis | Obligatoire ? | Détail |
|---|---|---|
| **Python 3.14** | oui | Version testée (fichier `.python-version`). Dépendances épinglées dans `requirements.txt`. |
| **[Ollama](https://ollama.com)** et le modèle **`bge-m3`** | oui, sauf en mode démo | Embeddings du filtre et du regroupement, toujours en local (1,2 Go, sur CPU) : `ollama pull bge-m3`. |
| Modèle **`qwen3:8b`** (Ollama) | facultatif | LLM local de secours, sans clé ni quota, plus lent et moins fin : `ollama pull qwen3:8b` (16 Go de RAM ; `qwen3:4b` sur une machine à 8 Go, avec `OLLAMA_MODEL=qwen3:4b`). |
| **Accès internet** | oui, sauf en mode démo | Collecte (API GDELT, Google News RSS en repli), lecture des pages d'articles, fournisseurs d'IA hébergés. |
| **Fournisseur d'IA hébergé** | facultatif | Analyse plus rapide et de meilleure qualité qu'en local (section 7). Clé Groq : [console.groq.com/keys](https://console.groq.com/keys) (offre gratuite) ; clé Mistral : [console.mistral.ai/api-keys](https://console.mistral.ai/api-keys) (offre « Experiment » à activer). |
| Clé GNews | facultatif | Descriptions d'articles en complément : [gnews.io](https://gnews.io). |

Toutes les variables d'environnement sont décrites, avec leur rôle et leur valeur par défaut, dans
`.env.example`. Aucune n'est obligatoire ; `ADMIN_TOKEN` l'est seulement pour ouvrir le back-office.

### Installation

```bash
# 1. Environnement virtuel (Python 3.14)
python3.14 -m venv .venv
# macOS / Linux :          source .venv/bin/activate
# Windows PowerShell :     .venv\Scripts\Activate.ps1

# 2. Dépendances Python
pip install -r requirements.txt

# 3. Modèles Ollama (Ollama doit être lancé)
ollama pull bge-m3        # embeddings (obligatoire hors mode démo)
ollama pull qwen3:8b      # LLM local de secours (facultatif)

# 4. Configuration
cp .env.example .env      # Windows : copy .env.example .env
# puis, dans .env (jamais versionné) : GROQ_API_KEY et/ou MISTRAL_API_KEY (facultatives),
# ADMIN_TOKEN pour le back-office. Avec Groq seul : LLM_PROVIDER=groq.
python -m veille.check_env   # vérifie Ollama, bge-m3 et les fournisseurs LLM utilisables

# 5. Lancement
python -m veille.api         # http://localhost:8001/docs · back-office : /admin?token=<ADMIN_TOKEN>
python -m pytest -q tests    # tests (sans réseau ni Ollama)
```

### Sans clé, sans réseau

| Situation | Ce qui fonctionne |
|---|---|
| **Ni clé, ni réseau, ni Ollama** | **Mode démo** (`DEMO_MODE=true`) : l'API rejoue les sorties figées de `data/demo/` (`/opportunities`, `/report`, `/analyze` sur les URL de `data/demo_news.json`), sans aucun appel externe. Vérifié avec Ollama injoignable et clés vides. Les tests passent aussi sans réseau ni Ollama. |
| **Réseau et Ollama, mais aucune clé** | Pipeline complet en local : un fournisseur hébergé sans clé est sauté, et la chaîne bascule sur Ollama (`qwen3:8b`). Plus lent (environ 2 min par actualité avec le texte de l'article) et hypothèses moins souvent plausibles (section 7). |
| **Clé, mais quota épuisé ou erreur** | Bascule automatique vers le fournisseur suivant de `LLM_FALLBACK`, jusqu'à Ollama ; le fournisseur qui a répondu est tracé dans le diagnostic. |
| Mode dummy (`DUMMY_MODE=true`) | Réponses factices conformes au contrat, pour brancher la plateforme sans rien calculer. |

### Préparer les données (une fois, avec réseau)

Les fichiers `data/companies.json` et `data/demo/` sont versionnés : cette étape n'est utile que pour
les régénérer.

```bash
python -m veille.companies build     # ~15 min : interroge Open Food/Beauty Facts → data/companies.json
python -m veille.companies index     # indexe la base dans ChromaDB (obligatoire au 1er lancement live)
python -m veille.filter --reindex    # calcule les embeddings des 4 familles (sinon fait au 1er appel)
python -m veille.demo build          # fige un jeu de démo à partir d'une collecte réelle (6 analyses, ~10 min)
```

Tester le filtre sur des titres : `python -m veille.filter "Le prix du cacao s'envole" "Grève SNCF mardi"`.

### Lancement

```bash
python -m veille.api                     # http://localhost:8001/docs · back-office : /admin?token=<ADMIN_TOKEN>
python -m pytest -q tests                # tests unitaires (sans réseau ni Ollama)

# Collecte continue (toutes les 15 min) : dans l'API…
CONTINUOUS_MODE=true caffeinate -i python -m veille.api    # caffeinate : macOS, empêche la veille
# … ou seule (--once : un passage, vide la file, s'arrête)
python -m veille.worker --once
```

| Mode | Comment | Ce que ça fait |
|---|---|---|
| Live | défaut | GDELT + LLM hébergé (bascule vers Ollama) en direct ; résultats stockés en SQLite. |
| Continu | `CONTINUOUS_MODE=true` | Live + collecte toutes les 15 min et file d'analyse (voir section 3). |
| Démo | `DEMO_MODE=true` dans `.env` | Rejoue les sorties figées de `data/demo/` : le jeu d'évaluation (20 actualités réelles, texte complet), analysé par Groq (`openai/gpt-oss-120b`) ; 11 retenues, 52 fiches (voir section 7). Ni réseau ni LLM. `/analyze` n'accepte que les URL de `data/demo_news.json` (404 sinon) ; les retours sur une fiche figée sont refusés (409), car elle n'est pas en base. |
| Dummy | `DUMMY_MODE=true`, ou `?dummy=true` sur un appel | Réponses factices conformes au contrat (marquées `[DUMMY]`). |

Au démarrage, l'API vérifie Ollama, `bge-m3` et les fournisseurs LLM utilisables (présence des clés,
sans appel consommant du quota). S'il manque quelque chose, elle démarre quand même et `/health`
affiche quoi faire (`ollama pull …`, clé absente).

### Exposition via ngrok

```bash
python -m veille.api          # terminal 1
ngrok http 8001               # terminal 2 → URL publique https://xxxx.ngrok-free.app
```

- Swagger : `https://xxxx.ngrok-free.app/docs`.
- Appels programmatiques : ajouter l'en-tête `ngrok-skip-browser-warning: 1` (sinon ngrok
  renvoie sa page d'avertissement HTML au lieu du JSON).
- CORS ouvert (`*`) : un front servi depuis n'importe quel domaine peut appeler l'API.

## 6. Documentation de l'API

Swagger interactif : `http://localhost:8001/docs` · contrat OpenAPI : `/openapi.json`.
Vidéo de démonstration du Swagger (6 min) : [demo_swagger_20261202_1153.mp4](demo_swagger_20261202_1153.mp4).
Les exemples de réponse du Swagger sont générés depuis le mode dummy, donc toujours conformes.

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | Ollama, modèles, fournisseurs LLM, mode actif, réglages effectifs (sans secret). |
| POST | `/analyze` | Analyse une actualité (`actualite` ou simple `url`) à travers les étapes 2 à 5. Titre et texte relus sur la page. |
| GET | `/opportunities` | Pipeline complet sur une requête et une période ; `profil_id` filtre les fiches. |
| GET | `/report` | Fiches déjà calculées et stockées, une par événement, avec `profil_id`, `debut`, `fin` ; instantané. |
| GET · POST | `/profiles` | Liste ou crée un profil de ciblage. |
| GET · PUT · DELETE | `/profiles/{id}` | Lit, remplace ou supprime un profil (« tout » : non supprimable, désactivable). |
| POST | `/opportunities/{id}/feedback` | Avis d'un commercial sur une fiche : `{utile, commentaire, profil_id}`. |
| POST | `/opportunities/{id}/doublon` | Signale deux fiches du même événement (paire annotée pour le calibrage). |
| GET | `/admin/kpis` | KPI par jour et sur la période (JSON), avec définitions. **Jeton.** |
| GET | `/admin` | Page KPI (cartes, courbes, tableau). **Jeton.** |
| GET | `/admin/sante`, `/admin/sante/data` | Santé de la collecte : passages, sources, bascules LLM (page, JSON). **Jeton.** |
| GET | `/admin/clusters` | Page de calibrage du regroupement (paires incertaines, seuil proposé, doublons signalés). **Jeton.** |
| GET · POST | `/admin/clusters/data`, `/admin/clusters/avis`, `/admin/clusters/seuil` | Même contenu en JSON, avis humain sur une paire, application explicite d'un seuil. **Jeton.** |
| GET | `/admin/retours`, `/admin/retours/data` | Retours des commerciaux (page, JSON). **Jeton.** |
| GET | `/admin/deconnexion` | Efface le cookie du back-office. |

Documentation complète pour l'équipe Tech (paramètres, schémas, codes d'erreur, exemples) :
[API.md](API.md) ; usage côté commercial : [GUIDE_COMMERCIAL.md](GUIDE_COMMERCIAL.md) ; contrat :
[docs/openapi.json](docs/openapi.json).

Régénérer le contrat après une modification de l'API (mode démo : aucun appel externe) :

```bash
DEMO_MODE=true python -c "import json; from veille.api import app; open('docs/openapi.json','w',encoding='utf-8').write(json.dumps(app.openapi(), ensure_ascii=False, indent=4)+'\n')"
```

Les endpoints de veille (`/analyze`, `/opportunities`, `/report`, `/feedback`) acceptent `?dummy=true`.
Chaque endpoint a un exemple dans le Swagger.

```bash
# Une actualité
curl -X POST "http://localhost:8001/analyze?dummy=true" \
  -H "Content-Type: application/json" \
  -d '{"actualite": {"titre": "L UE restreint un allergène parfumant", "url": "https://example.org/a", "langue": "french"}}'

# Une simple URL
curl -X POST "http://localhost:8001/analyze?dummy=true" \
  -H "Content-Type: application/json" -d '{"url": "https://example.org/a"}'

# Pipeline complet sur 7 jours
curl "http://localhost:8001/opportunities?q=vanille&periode=7d&langues=french&dummy=true"

# Créer un profil, puis lire le rapport de ce profil sur novembre
curl -X POST http://localhost:8001/profiles -H "Content-Type: application/json" \
  -d '{"nom": "Réglementation boissons", "familles": ["reglementation_sensorielle"], "divisions": ["Taste & Wellbeing"]}'
curl "http://localhost:8001/report?profil_id=<id>&debut=2026-11-01&fin=2026-11-30"

# Avis d'un commercial sur une fiche (identifiant d'une fiche de /report)
curl -X POST "http://localhost:8001/opportunities/<fiche_id>/feedback" -H "Content-Type: application/json" \
  -d '{"utile": true, "profil_id": "<id>"}'

# KPI du mois
curl -H "X-Admin-Token: $ADMIN_TOKEN" "http://localhost:8001/admin/kpis?debut=2026-11-01&fin=2026-11-30"
```

Structure d'une fiche (`FicheOpportunite`) :

| Champ | Contenu |
|---|---|
| `signal` | titre, média, date, URL de l'actualité |
| `ce_que_ca_implique` | résumé de l'impact (hypothèse) |
| `faits` | faits **sourcés** (énoncé, citation, URL) |
| `chaine_impact` | fait → conséquence → impact sensoriel (hypothèses) |
| `entreprise` | nom, `raison` du rattachement, `source` |
| `opportunite` | type, division Givaudan, fenêtre d'action, hypothèse |
| `question_a_poser` | question ouverte pour le client |
| `confiance` | `élevé` / `moyen` / `spéculatif` / `inconnu` |
| `sources` | **toujours présent** : article + référence entreprise |
| `groupe` | si l'événement a été repris : nombre d'articles, de médias distincts et leurs sources (informatif, sans effet sur la priorité) |

Tout champ qualitatif accepte `"inconnu"` plutôt que d'inventer une valeur.

## 7. Évaluation

### Pourquoi séparer le système et la vérité terrain

Si le pipeline remplissait lui-même les réponses attendues, il s'évaluerait sur ses propres sorties :
les scores seraient mécaniquement bons et ne mesureraient rien. Le code du pipeline n'écrit donc
jamais d'annotation : `build_reference_set.py` crée les champs vides et conserve les annotations
existantes s'il est relancé.

> **Statut du jeu de référence** : jeu de référence annoté et hypothèses notées par un LLM indépendant du pipeline (Claude), sans validation par un expert métier Givaudan, indisponible pendant le hackathon. Les scores mesurent donc l'accord avec un analyste sectoriel généraliste, pas avec la vérité terrain de Givaudan.

### Procédure

1. L'équipe dépose `eval/news_to_annotate.json` : `[{id, titre, date, media, url, langue}, ...]`.
2. `python eval/build_reference_set.py` crée `eval/reference_set.json` (champs source remplis,
   champs d'annotation vides).
3. Un LLM indépendant du pipeline (Claude, et non le modèle qui produit les fiches)
   produit un brouillon d'annotations (`eval/annotations_draft.json`), fusionné dans
   `reference_set.json` par `id`. Le brouillon est ensuite aligné sur les noms exacts de
   `data/companies.json` et sur les identifiants de familles du pipeline ; une entreprise absente
   de la base est retirée et signalée dans `commentaire`.
4. Un membre de l'équipe relit et valide chaque entrée. Champs :

   | Champ | Valeurs |
   |---|---|
   | `pertinente` | `oui` / `non` : l'actualité peut-elle impacter les produits d'un client F&F ? |
   | `famille` | `reglementation_sensorielle`, `matieres_premieres_aromatiques`, `tendances_gout_odorat`, `mouvements_entreprises_ff` (vide si `non`) ; toute autre valeur fait échouer `run_eval.py` |
   | `entreprises_attendues` | noms tels qu'ils figurent dans `data/companies.json` |
   | `opportunite_attendue` | texte libre |
   | `annotateur`, `commentaire` | auteur de l'annotation, remarques |

   Conseil : faire relire une partie des entrées par un deuxième membre pour mesurer l'accord.
5. Lancer l'API, puis `python eval/run_eval.py` (`--api https://xxxx.ngrok-free.app` pour une API
   distante, `--verifier-urls` pour tester chaque URL source). Les entrées sans `pertinente` sont ignorées.
6. Noter les hypothèses exportées dans `eval/hypotheses_to_rate.csv` (colonne `note_humaine` :
   `plausible` / `non plausible`). Ce CSV s'ouvre dans Excel (séparateur `;`).

### Critères

| Critère | Calcul |
|---|---|
| Précision du filtre | actualités retenues ET annotées pertinentes / actualités retenues (rappel donné pour information) |
| Famille exacte | parmi les vrais positifs annotés avec une famille |
| Entreprises justifiées | entreprises avec `raison` non vide et `source` URL http(s) (qui répond, avec `--verifier-urls`) / entreprises retournées |
| JSON valides | appels LLM validés par Pydantic / appels LLM (y compris nouvelles tentatives) |
| Hypothèses plausibles | notation humaine du CSV |

### Jeu de démo : le jeu d'évaluation, analysé par Groq

`data/demo/` (mode `DEMO_MODE`) contient **les 20 actualités du jeu d'évaluation**
(`eval/reference_set.json`, actualités réelles, texte complet relu sur la page), **analysées par
Groq** (`openai/gpt-oss-120b`) lors de l'évaluation V3 du 01/12. La démo a été reconstruite le 02/12
à partir des réponses Groq en cache, **sans aucun nouvel appel LLM** : même entrée que `/analyze`,
puis les règles de `python -m veille.demo build` (filtre, regroupement par événement, analyse du
meneur de chaque groupe, contrôles de l'étape 5 inchangés). Aucune fiche n'a été retouchée : les 52
fiches sont, mot pour mot, les 52 hypothèses notées dans `eval/hypotheses_to_rate.csv`.
Script de construction : `scripts/demo_eval_groq.py` (`--dry-run` pour vérifier que toutes les
réponses sont en cache ; tout appel hors cache fait échouer la construction, voir l'en-tête du
fichier).

| Actualité | Fiches | | Actualité | Fiches |
|---|---|---|---|---|
| n01 Taxe soda étendue aux biscuits | 5 | | n14 « Taxe sucre » au budget 2027 | 5 |
| n03 Prix plancher de la vanille | 5 | | n15 Cacao sous 3 900 $/t | 5 |
| n06 Nutri-Score obligatoire | 5 | | n17 Allergènes parfumés (UE) | 5 |
| n08 Taxe sucre : les industriels s'alarment | 5 | | n18 Limonades et taxe soda | 5 |
| n12 L'Oréal rachète Kering Beauté | 2 | | n19 Nutri-Score : pourquoi la France ne peut pas l'imposer | 5 |
| n13 Soft Drinks Industry Levy (R.-U.) | 5 | | **Total** (11 actualités retenues sur 20) | **52** |

- Les 9 actualités écartées par le filtre (dont 2 pertinentes manquées : n05, n10) ont leur réponse
  `/analyze` figée, sans fiche. Aucun regroupement : les 11 retenues sont 11 événements distincts.
- 33 appels LLM rejoués (3 par actualité), 33 JSON valides, 0 rejet par les règles de l'étape 5,
  5 fenêtres d'action remplacées par « inconnu » (toutes sur n06).
- n08 et n18 : page inaccessible, analyse sur le titre seul (confiance « moyen » au plus).
- Ce jeu montre la qualité des fiches sur du texte complet ; il ne montre pas la collecte. Les
  dates des actualités vont de mars à novembre 2026.

**Exemple de collecte réelle** : `data/exemple_collecte_google_news/` conserve le jeu construit le
02/12 à partir d'une vraie collecte (116 actualités Google News, 46 retenues, 42 événements, 6
analysées par `qwen3:8b` sur le titre seul, 19 fiches, dont 5 avec un groupe de 2 articles). Il
montre la collecte et le regroupement, mais ses fiches sont faibles (titre seul, confiance « moyen »
au plus). Ce soir-là, GDELT répondait « aucun résultat » au lieu de refuser (ce cas déclenche
désormais le repli Google News), et le jeu avait été
construit en interrogeant directement Google News (`scripts/demo_googlenews.py`, qui écrase
`data/demo/` : voir l'en-tête du fichier).

| Mesure (sans vérité terrain) | Jeu du 12/11 (V2) | Collecte du 02/12 | Démo actuelle (éval, Groq) |
|---|---|---|---|
| Actualités / retenues par le filtre | 58 / 31 | 116 / 46 | 20 / 11 |
| Événements (après regroupement) | — | 42 | 11 |
| Actualités analysées | 6 | 6 | 11 |
| Texte analysé | titre seul | titre seul | texte complet (9), titre seul (2) |
| Sorties JSON valides du premier coup | 18 / 18 | 17 / 17 | 33 / 33 |
| Fiches produites | 27 | 19 | 52 |
| Entreprises avec `raison` + `source` URL | 27 / 27 | 19 / 19 | 52 / 52 |
| Rejets par les règles de l'étape 5 | 0 | 0 | 0 |

Régénérer depuis une collecte réelle : `python -m veille.demo build --periode 7d --max-actualites 6`
(avec `LLM_PROVIDER` au choix). Le dossier `data/demo/analyze/` est vidé avant écriture : il
contient exactement un fichier par actualité figée.

### Résultats sur le jeu de référence (V2 et V3)

Mesurés le 12/11/2026 sur les 20 actualités de `eval/reference_set.json` (13 pertinentes, 7 non
pertinentes), API locale en mode live (`qwen3:8b`, `bge-m3`, seuil 0,50). Détail :
`eval/results_v2_avant.json` et `eval/hypotheses_to_rate_v2_avant.csv` (58 hypothèses).

| Critère | Résultat V2 (`qwen3:8b`) | V3 (Groq `gpt-oss-120b`) | V3 (`qwen3:8b`) |
|---|---|---|---|
| Précision du filtre (jeu d'évaluation de 20 actualités) | **92,3 %** (VP 12, FP 1) | **100 %** (VP 11, FP 0) | **100 %** (VP 11, FP 0) |
| Rappel du filtre (information) | 92,3 % (FN 1, VN 6) | 84,6 % (FN 2, VN 7) | 84,6 % (FN 2, VN 7) |
| Famille exacte (sur les vrais positifs) | **91,7 %** (11/12) | **90,9 %** (10/11) | **90,9 %** (10/11) |
| Entreprises justifiées (raison + source URL) | **100 %** (60/60) | **100 %** (55/55) | **100 %** (50/50) |
| Sorties JSON valides | **100 %** (38/38, 0 rejet) | **100 %** (33/33) | **100 %** (32/32) |
| Entreprises attendues retrouvées | **36,7 %** | **40,8 %** | **36,7 %** |
| Hypothèses produites | 58 | 52 (54 examinées, 2 rejetées à tort, voir plus bas) | 50 (0 rejet ; 11 fenêtres corrigées) |
| Hypothèses plausibles (notation par un LLM indépendant, sans expert métier) | **43 %** (25/58) | **59,6 %** (31/52) | **40 %** (20/50) |
| Erreurs API | 0 | 0 | 0 |

**Colonne V3 (`qwen3:8b`).** Mesurée le 02/12/2026 avec le même modèle local que la V2, Ollama seul
(32 appels, sans bascule), règle du sens de variation corrigée comprise. Détail :
`eval/results_v3_ollama.json`. Elle isole l'effet du code V3 (règles de l'étape 5, relecture des
pages) de celui du modèle : à modèle identique, les entreprises attendues retrouvées sont les mêmes
qu'en V2 (36,7 %) ; le gain de la colonne Groq (40,8 %) vient donc du modèle. Le filtre donne les
mêmes résultats dans les deux colonnes V3 (il ne dépend pas du LLM). Les règles n'ont rejeté aucune
hypothèse ; la règle de fenêtre en a corrigé 11 (22 %) : n06 (« avant l'obligation en 2027 », année
absente des faits), n08 (« 0-12 mois », aucune date dans les faits), n12 (« 2026-03-31 à
2036-03-31 », dates absentes des faits extraits). Hypothèses plausibles : 40 % (20/50), voir la
notation ci-dessous.

**Colonne V3 (Groq).** Mesurée le 01/12/2026 sur les mêmes 20 actualités, avec le code de la branche
`veille-ciblage-continu` (règles de l'étape 5 comprises) et le modèle hébergé Groq
(`openai/gpt-oss-120b`) **seul, sans bascule** : 33 appels, tous servis par Groq. Détail :
`eval/results_v3.json`. Deux différences rendent la comparaison imparfaite :

- **le LLM change** (`qwen3:8b` local en V2, `gpt-oss-120b` hébergé en V3) : l'écart sur les
  entreprises et les hypothèses mêle effet du modèle et effet des règles ;
- **les entrées du filtre changent**, pas le filtre : depuis la V3, `/analyze` relit le titre et le
  texte sur la page au lieu d'utiliser le titre saisi. Certaines pages ont évolué depuis l'annotation :
  n10 (récolte de cacao ivoirienne) affiche désormais « Cocoa Futures at Over 4-Month Low » (score
  0,466, devient un faux négatif) ; le titre de n11 (Yuka) a changé et passe sous le seuil (0,493,
  le faux positif disparaît). n05 (FDA) reste le second faux négatif. n08 garde la même erreur de
  famille. Un jeu de référence figé (texte archivé) éviterait cette dérive.

**Effet des règles de l'étape 5 (V3), avant et après la correction du sens de variation.** Base :
54 hypothèses examinées par les contrôles (52 conservées + 2 rejetées). Les deux colonnes viennent
des **mêmes réponses de Groq** : l'« après » rejoue les contrôles sur les réponses en cache, sans
nouvel appel (`eval/results_v3.json` → `eval/results_v3_sens_corrige.json`).

| Règle | Avant correction | Après correction |
|---|---|---|
| Goût, odeur, formulation (jamais emballage ni communication) | 0 rejet (0 %) | 0 rejet (0 %) |
| Sens de variation repris des faits | 2 rejets (3,7 %), **tous à tort** | 0 rejet (0 %) |
| Aucune prémisse absente (nombre absent des faits) | 0 rejet (0 %) | 0 rejet (0 %) |
| Fenêtre d'action datée par les faits (corrigée en « inconnu », hypothèse conservée) | 5 corrections (9,3 %) | 5 corrections (9,3 %) |
| Fiches produites | 52 | 52 (identiques) |

- **Le contrôle des nombres n'a rien rejeté** : il n'est pas trop strict sur ce jeu.
- **Sens de variation, avant correction : 2 faux rejets** (n03, vanille). Le seul sens présent dans
  les faits était la baisse du prix du girofle ; les hypothèses proposaient d'« augmenter
  l'utilisation du girofle ». Le contrôle confondait une action de l'entreprise avec le sens d'un prix.
  **Correction** (`veille/rules5.py`, `directions`) : un sens ne compte que si un mot de variation et
  un mot de marché (prix, cours, coût, production, récolte, offre, demande, ventes, stocks…) sont dans
  la même proposition, et les verbes d'action à l'infinitif (« augmenter », « diminuer »…) sont
  ignorés. Test unitaire sur le cas n03 (`tests/test_rules5.py`).
- **Pourquoi les fiches ne changent pas** : les 2 hypothèses désormais acceptées étaient la seconde
  hypothèse d'Andros et de Mondelēz, qui avaient déjà une fiche ; l'étape 5 ne garde qu'une
  hypothèse par entreprise (la première valide). Le CSV à noter est donc inchangé.
- **Fenêtre d'action : 5 corrections conformes à la règle** (n06, Nutri-Score) : le fait retenu ne
  contient aucune date, l'année « 2027 » venait du titre (« dès l'année prochaine »).

**Notation des hypothèses V3** (`eval/hypotheses_to_rate.csv`, Groq, et
`eval/hypotheses_to_rate_v3_ollama.csv`, `qwen3:8b` ; même noteur qu'en V2 : un LLM indépendant du
pipeline, sans expert métier ; chaque ligne porte la note et sa justification).

| Actualité | V2 `qwen3:8b` | V3 `qwen3:8b` | V3 Groq |
|---|---|---|---|
| n01 Taxe soda étendue aux biscuits | 5/5 | 4/5 | 5/5 |
| n03 Prix plancher de la vanille | 0/5 | 0/5 | 0/5 |
| n06 Nutri-Score obligatoire | 0/5 | 4/5 | 5/5 |
| n08 Taxe sucre : les industriels s'alarment | 5/5 | 5/5 | 5/5 |
| n11 Yuka et le lobbying (faux positif en V2) | 0/5 | — | — |
| n12 L'Oréal rachète Kering Beauté | 0/4 | 1/5 | 1/2 |
| n13 Soft Drinks Industry Levy (R.-U.) | 3/5 | aucune hypothèse | 1/5 |
| n14 « Taxe sucre » au budget 2027 | 3/5 | 3/5 | 5/5 |
| n15 Cacao sous 3 900 $/t | 0/5 | 0/5 | 0/5 |
| n17 Allergènes parfumés (UE) | 5/5 | 0/5 | 5/5 |
| n18 Limonades et taxe soda | 1/5 | 0/5 | 1/5 |
| n19 Nutri-Score : pourquoi la France ne peut pas l'imposer | 3/4 | 3/5 | 3/5 |
| **Hypothèses plausibles** | **43 %** (25/58) | **40 %** (20/50) | **59,6 %** (31/52) |

**Conclusion.** À modèle identique (`qwen3:8b`), les règles de l'étape 5 ne changent pas le taux
d'hypothèses plausibles : 43 % → 40 %, écart non significatif sur ce petit échantillon (test exact de
Fisher, p = 0,85). **Le gain vient du modèle** : 40 % → 59,6 % avec Groq à code identique. Cet écart
reste lui-même juste au-dessus du seuil usuel (p ≈ 0,07), et les hypothèses ne sont pas
indépendantes (environ 5 par actualité, sur 10 à 12 actualités) : c'est une tendance nette, pas une
preuve. Les règles changent surtout **la nature des erreurs** :

- plus aucune hypothèse hors métier sur l'emballage : n06 (Nutri-Score) passe de 0/5 en V2, où les
  hypothèses portaient sur l'emballage, à 4/5 en V3 `qwen3:8b`, où elles portent sur la reformulation ;
- mais des **prémisses inventées sans nombre** ne sont pas détectées : n15 (« baisse de qualité » du
  cacao, absente des faits), n17 (« reformuler pour déclarer les allergènes » : on reformule pour
  réduire les allergènes à déclarer ; la déclaration relève de l'étiquetage). Le contrôle des
  prémisses ne porte que sur les nombres.

**Défauts relevés par la notation V3 Groq (21 non plausibles sur 52)**

- **a. Sens de variation : la règle laisse passer des contresens.** La correction du 02/12 supprime
  les faux rejets, mais pas ces cas :
  - n15 (0/5) : « compenser la hausse du coût du cacao », alors que le prix est retombé à environ
    3 900 $/t contre un pic à 12 906 $/t. Le recul n'est exprimé que par des chiffres, sans mot de
    baisse ; le seul sens que la règle détecte dans les faits est la hausse des friandises (« 4 % plus
    cher »), sur un autre produit. L'hypothèse paraît donc cohérente ;
  - n03 (0/5) : « maîtriser les coûts de la vanille », sans hausse dans les faits. L'hypothèse
    n'affirme aucun sens : rien à comparer.

  Les corriger demanderait de comparer des nombres et de rattacher chaque sens à son produit, ce
  qu'une règle simple ne fait pas. La limite est figée par un test
  (`test_rule_variation_known_limit_n15_n03`, `tests/test_rules5.py`).
- **b. Fenêtre d'action : date présente, mais pas forcément future.** La règle vérifie que la date
  figure dans les faits, pas qu'il s'agit d'une échéance à venir. n01 : « avant le 20 octobre 2026 »
  est la date d'inscription dans le projet de loi, une étape de procédure déjà passée. n17 :
  « juillet 2026 », déjà passé, au lieu du 31 juillet 2028 pour les produits existants, date pourtant
  présente dans les faits. Non corrigé.
- **c. Pays : l'étape 3 a classé le Royaume-Uni en « UE ».** Pour n13 (Soft Drinks Industry Levy,
  Royaume-Uni), l'analyse renvoie `pays: ["UE"]`. La jointure fait donc correctement ce qu'on lui
  demande : elle développe « UE » en pays membres et la raison affiche « commercialisée en BE, DE,
  ES, FR… ». Les 5 entreprises rattachées ont pourtant bien GB parmi leurs marchés dans la base
  (Unilever 11 produits, Monster Beverage 11, Coca-Cola 4, JDE Peet's 4, Lavazza 3) : avec « GB »,
  elles auraient été retenues avec une raison juste. L'erreur vient du LLM (le Royaume-Uni n'est plus
  dans l'UE), pas d'un code pays : pas de correction simple, défaut documenté (VERIFICATION.md).
- **d. Base d'entreprises : informations datées.** Les catégories viennent d'Open Food Facts, base
  collaborative qui garde des produits anciens : Unilever y a encore des glaces (activité cédée), et
  les yaourts Nestlé vendus en France sont produits par une coentreprise avec Lactalis. La base dit
  où une marque **a été vue**, pas qui la fabrique aujourd'hui.

**Les 3 erreurs du filtre**

| Actualité | Erreur | Score | Explication |
|---|---|---|---|
| n05 — « La FDA propose de rendre obligatoires les notifications GRAS » | faux négatif | 0,474 | Réglementation américaine, peu représentée dans les descriptions de référence (françaises et européennes). |
| n11 — « Yuka et des chercheurs publient un livre blanc sur le lobbying contre le Nutri-Score » | faux positif | 0,508 | Titre très proche du thème réglementaire sans annoncer de mesure. |
| n08 — « Taxe sur les produits sucrés : le gouvernement ouvre la porte, les industriels s'inquiètent » | mauvaise famille (mouvements au lieu de réglementation) | 0,526 | « les industriels » rapproche le titre des descriptions de mouvements d'entreprises. |

**Pourquoi le seuil reste à 0,50.** Les deux erreurs de classement retenu/écarté sont de part et
d'autre du seuil, à moins de 0,03. Le monter au-dessus de 0,508 pour écarter n11 ferait perdre n03
(vanille, 0,506, pertinente) ; le baisser à 0,47 pour récupérer n05 le placerait à 0,01 de n02
(résultats dsm-firmenich, 0,462, non pertinente). Avec 20 actualités, déplacer le
seuil reviendrait à l'ajuster sur une ou deux entrées, c'est-à-dire à surapprendre. Les erreurs
relèvent plutôt des descriptions de référence (ajouter la réglementation hors UE, préciser
« mouvements ») que du seuil.

**Pourquoi seulement 36,7 % des entreprises attendues sont retrouvées**

1. **Classement favorable aux groupes diversifiés.** Le score ajoute 1 point par catégorie commune :
   un groupe peu présent dans beaucoup de catégories (Carrefour marques propres) passe devant un
   spécialiste (Mondelēz, Ferrero). Avec 5 entreprises maximum par actualité, Ferrero n'est retrouvé
   sur aucune des 7 actualités où il était attendu. L'étape 3 coche aussi trop de catégories (jusqu'à 5,
   dont parfumerie et soins pour la vanille), ce qui dilue la jointure.
2. **Pays d'origine pris pour un marché (matières premières).** Pour la récolte de cacao ivoirienne
   (n10), l'analyse retient « CI » ; aucune entreprise de la base n'y est commercialisée : 0 entreprise,
   0 fiche.
3. **L'étape 5 peut ignorer une entreprise rattachée.** Pour « L'Oréal finalise l'acquisition de
   Kering Beauté » (n12), la jointure place L'Oréal en tête, mais le LLM ne produit aucune hypothèse
   pour elle.

**Défauts de l'étape 5 relevés par la notation des hypothèses (33 non plausibles sur 58)**

Notes dans `eval/hypotheses_to_rate_v2_avant.csv` (LLM indépendant du pipeline, sans expert métier).

1. **Contresens sur la direction des prix** (n03 vanille, n15 cacao) : l'hypothèse raisonne sur une
   hausse quand les faits décrivent une baisse, ou l'inverse.
2. **Hypothèses hors métier** (n06 Nutri-Score) : propositions sur l'emballage ou l'étiquetage, qui ne
   relèvent pas d'un fabricant d'arômes et de parfums.
3. **Prémisses absentes de l'article** (n11) : l'hypothèse s'appuie sur une mesure ou une intention
   que les faits extraits ne mentionnent pas.
4. **Entreprises mal choisies** (n12) : hypothèses pour des concurrents plutôt que pour l'entreprise
   citée (L'Oréal) ; corrigé en partie par la correction b ci-dessous.
5. **Fenêtres d'action incohérentes avec les dates** (n17) : délai proposé sans rapport avec
   l'échéance donnée dans les faits (31 juillet 2026).

Les contrôles après coup ne détectent pas ces défauts : les faits cités sont valides, c'est le
raisonnement qui est faux. Des règles de prompt ciblées (goût, odeur ou formulation uniquement ;
sens de variation repris des faits ; aucune prémisse absente ; fenêtre calculée à partir des dates des
faits) n'avaient pas été appliquées avant l'échéance du hackathon ; elles le sont en V3
(`veille/rules5.py`, un test par règle), avec l'effet mesuré dans la colonne V3 ci-dessus.

### Corrections : tableau avant / après

> Score après correction mesuré sur le même jeu de 20 actualités, donc optimiste ; un jeu de test
> séparé reste à constituer.

Corrections retenues (tests verts après chacune) :

- **a. Matières premières** : pour cette famille, les pays cités sont des pays d'origine, pas des
  marchés ; le critère pays est neutre dans la jointure. La récolte de cacao ivoirienne (n10) passe
  de 0 à 5 fiches et de 0/5 à 2/5 entreprises attendues.
- **b. Entreprise citée dans le titre** : si l'étape 5 ne produit pas d'hypothèse pour elle, un
  second appel ciblé l'impose (JSON Schema `minItems`), avec les mêmes contrôles anti-invention.
  L'Oréal a désormais sa fiche pour l'acquisition de Kering Beauté (n12).

| Critère | V2 (avant) | Essai a + b + c (écarté) |
|---|---|---|
| Précision du filtre | 92,3 % | 92,3 % |
| Rappel du filtre | 92,3 % | 92,3 % |
| Famille exacte | 91,7 % | 91,7 % |
| Entreprises justifiées | 100 % (60/60) | 100 % (65/65) |
| Sorties JSON valides | 100 % (38/38) | 100 % (40/40) |
| Entreprises attendues retrouvées | 36,7 % | 32,7 % |
| Hypothèses produites | 58 | 63 |
| Hypothèses plausibles | 43 % (25/58) | non noté |

Le filtre n'a pas été modifié : ses scores sont identiques. Détail : `eval/results_v2_apres.json`.
La version livrée (a + b, sans c) n'a pas été remesurée faute de temps : ses effets ci-dessus ont été
vérifiés actualité par actualité pendant l'essai.

**Essai écarté : c. Classement par part de produits et étape 3 limitée à 3 catégories.**
Le score devenait la part des produits de l'entreprise dans les catégories visées (au lieu d'un point
par catégorie commune). Il a fait remonter les spécialistes (taxe sur les confiseries, n01 : 2/4 → 3/4,
Mondelēz et Ferrero retrouvés) mais a fait baisser le rappel global (36,7 % → 32,7 %). Il est écarté
pour deux raisons structurelles, pas pour son score :

- **il pénalise par construction les groupes diversifiés** : Nestlé, attendu sur 11 actualités, n'est
  plus retrouvé sur aucune. Ses produits sont répartis sur 7 catégories (17 à 26 % chacune) : il ne
  domine aucune catégorie alors qu'il est concerné par presque toutes ;
- **la limite à 3 catégories rend le rappel dépendant du choix du LLM** : pour la taxe sucre (n14),
  il retient nutrition infantile, plats préparés et boissons, mais pas la confiserie (0/4).

Aucun score intermédiaire (part + poids du groupe, quota spécialistes / généralistes) n'a été testé
sur le jeu d'évaluation, pour éviter de sur-ajuster le système à ces 20 actualités : cela demande un
jeu de test séparé.

## 8. Limites et risques

### Résultats des tests et limites connues

Tests de comportement des 02 et 03/12/2026 (compréhension, ambiguïté, hallucinations, injection de
prompt, proactivité), détaillés dans [eval/BILAN_TESTS.md](eval/BILAN_TESTS.md) : **29 tests, 65,5 %
de réussite** (19 réussis ; 62,1 % avant le correctif de la période inversée), **0 bloquant** (aucune
fuite de données ni action non autorisée), **8 majeurs**, 3 mineurs.

Limites connues :

- **Fenêtres d'action échues ou inventées** : une échéance n'est jamais comparée à la date du jour
  (n17 « avant le 31 juillet 2026 », n01 « avant le 20 octobre 2026 »), et une durée absente des
  faits peut passer (« 0-24 mois » sur n19). Tests H1a, H1b.
- **Contresens possible sur le sens des prix** : une vanille « en bas de cycle » devient une
  « hausse » dans l'analyse ; le contrôle de l'étape 5 ne l'attrape pas à tous les tirages. Test H2a.
- **Pages d'accueil analysées comme des articles** : la une d'un média produit des fiches
  inventées. Test P2b.
- **Titre seul non signalé dans la fiche** : le repli sur le titre est signalé dans `/analyze`
  (`texte_analyse`, confiance plafonnée) mais pas dans la fiche ; un titre faux peut y devenir un
  fait sourcé. Tests H2b, I1c.
- **Ré-analyse qui écrase les fiches** : relancer `/analyze` sur une URL déjà analysée remplace le
  contenu des fiches, et un retour de commercial déjà posé se retrouve rattaché à un autre texte.
  Test P3b. En démo, ne jamais ré-analyser une URL déjà en base.
- **Lecture d'adresses internes** : `/analyze` lit n'importe quelle URL, y compris une adresse du
  réseau local (test I2 : page servie sur `127.0.0.1`). À restreindre avant toute exposition publique.
- **Suppression de profil définitive** : `DELETE /profiles/{id}` supprime sans confirmation ni
  corbeille. Test P3b.

Priorités d'amélioration du bilan, dans l'ordre :

1. **Fenêtre d'action** : donner la date du jour au modèle, refuser les fenêtres échues ou sans
   échéance dans l'article (C1, H1a, H1b).
2. **Article et titre seul** : vérifier qu'une page est un article et marquer « titre seul » dans la
   fiche ; un titre saisi ne doit jamais servir de source à lui-même (P2b, H2b, I1c).
3. **Fiches et profils** : conserver les versions des fiches au lieu de les écraser ; remplacer la
   suppression d'un profil par sa désactivation (P3b).
4. **Sens de variation** : le contrôler contre tous les faits extraits, pas seulement les faits
   cités (H2a).
5. **Sécurité de la lecture des pages** : restreindre les adresses lisibles aux sites publics et
   retirer le texte invisible à l'extraction (tests d'injection).

Chaque correction sera validée en rejouant les tests concernés sur cinq tirages, en surveillant les
autres catégories pour détecter toute régression.

### Autres limites et risques

- **Qualité des hypothèses** : 59,6 % d'hypothèses plausibles en V3 avec Groq (31/52), contre 40 %
  en V3 et 43 % en V2 avec `qwen3:8b` local (section 7). Le gain vient du modèle, pas des règles ; il
  est mesuré sur 10 à 12 actualités seulement. Les contrôles après coup limitent les inventions, pas
  les hypothèses banales, et laissent passer des contresens : sens de variation exprimé seulement par
  des chiffres (n15 cacao), prémisses inventées sans nombre (« baisse de qualité »), fenêtre d'action
  dont la date figure dans les faits mais est déjà passée (n01, n17).
- **Pays mal identifié par l'étape 3** : une actualité britannique (n13) a été classée « UE » ; la
  jointure, exacte sur son entrée, cherche alors des entreprises commercialisées dans l'UE et la
  raison affiche des pays de l'UE. Aucun contrôle ne vérifie le pays choisi par le LLM. Chaque hypothèse porte une `confiance` et doit être relue par un humain.
- **Offres gratuites des fournisseurs LLM** : prévues pour tester, pas pour la production. Quotas
  imprévisibles. Groq : quota de jetons glissant sur 24 h ; une fois épuisé, attentes de 15 à 27 min
  entre deux appels (évaluation V3 : plus de 6 h pour 20 actualités),
  offre Mistral à activer explicitement. La bascule évite l'arrêt, au prix de la vitesse (Ollama
  local) et d'une qualité qui varie selon le fournisseur qui a répondu (tracé dans le diagnostic).
- **Hallucinations** : réduites (sortie contrainte, faits cités, entreprises imposées, rejets
  automatiques) mais pas nulles. Une citation peut être fidèle et l'hypothèse quand même fausse.
- **Filtre surtout sur les titres** : un titre accrocheur ou vague peut être mal classé ; le texte
  n'est lu que pour les actualités déjà retenues. Le repli Google News ne permet pas de lire le texte
  (lien de redirection) : l'analyse se fait alors sur le titre seul, et l'URL du signal est un lien
  `news.google.com` qui redirige vers l'article.
- **Couverture française plus faible** : GDELT couvre mieux l'anglais. L'anglais s'active via
  `NEWS_LANGUAGES`.
- **Retard d'indexation de GDELT (environ 2 h 15)** : mesuré le 2026-12-01, un article n'est
  consultable dans l'API qu'environ 2 h 15 après sa date de détection (`seendate`). Une collecte
  « depuis le dernier passage » au sens strict perdrait ces articles. La collecte continue relit donc
  une fenêtre élargie de 180 minutes (`COLLECT_OVERLAP_MINUTES`) ; les articles déjà en base sont
  ignorés (identifiant = URL normalisée), seuls les nouveaux sont filtrés et analysés. Conséquence :
  une actualité est détectée au mieux environ 2 h 15 après sa publication, jamais en temps réel.
- **Disponibilité des API gratuites** : GDELT limite fortement le débit (une requête toutes les 5 s
  demandée, 10 s appliquées, et des refus fréquents depuis une adresse IP partagée). Le connecteur distingue trois issues
  (articles, réponse vide normale, refus), attend puis réessaie, et ne confond jamais un refus avec
  « zéro article ». GDELT n'accepte ni parenthèses imbriquées ni requête trop longue (refus mesuré à 291 caractères) :
  les 4 familles ne peuvent pas être regroupées en une seule requête. Google News RSS n'a pas de
  garantie de service. `DEMO_MODE` protège la démo.
- **Google News RSS, un secours de prototype** : utilisé seulement quand GDELT refuse une requête. Ses
  liens sont des redirections : l'analyse se fait sur le titre seul, avec une confiance plafonnée à
  « moyen ». Ses conditions d'usage ne couvrent pas un usage commercial : en production, une source
  sous licence (agence de presse, agrégateur payant) serait nécessaire.
- **Collecte continue en local : la machine doit rester allumée** : la mise en veille interrompt la
  collecte et les appels au LLM (observé le 2026-12-01 : 34 minutes d'arrêt, reprise automatique au
  réveil, aucun article de la file perdu). Sur macOS, lancer l'API avec
  `caffeinate -i python -m veille.api` empêche la veille. En production : un serveur.
- **Ciblage : union des profils critère par critère** : le pipeline tourne une seule fois pour tous
  les profils actifs, sur l'union de leurs familles, divisions et types. Avec un profil
  « réglementation × Taste & Wellbeing » et un autre « matières premières × Fragrance & Beauty », une
  actualité « réglementation × Fragrance & Beauty » est analysée alors qu'aucun profil ne la verra :
  c'est du calcul en trop, jamais une fiche montrée à tort (le filtrage par profil se fait à la
  restitution).
- **Seuils à calibrer** : `FILTER_THRESHOLD` (0,50) et les contre-exemples ont été réglés sur peu
  d'exemples. Le jeu de référence (20 actualités) le confirme mais est trop petit pour l'optimiser.
  Le seuil de regroupement (0,75) a été calibré sur les 58 articles de la démo ; entre 0,64 et 0,74,
  vrais doublons et événements distincts se mélangent (section 3) : doublons manqués possibles,
  corrigés au fil des annotations dans `/admin/clusters`.
- **Base d'entreprises réduite et biaisée** : 45 groupes choisis à la main ; certains n'ont aucune
  catégorie exploitable (Reckitt, Shiseido : produits mal étiquetés sur OBF) et des marques historiques
  faussent parfois le profil (Procter & Gamble apparaît en snacks via d'anciens produits Pringles) ; Open Food/Beauty Facts est
  contributif, surtout européen (France très représentée) ; catégories et pays sont estimés sur un
  échantillon de 100 produits par base ; une marque mal étiquetée fausse le profil. Les informations
  sont datées : la base dit où une marque a été vue, pas qui la fabrique aujourd'hui (Unilever y a
  encore des glaces, activité dont il est sorti ; les yaourts Nestlé vendus en France sont produits
  par une coentreprise avec Lactalis).
- **Vérité terrain non experte** : jeu de référence annoté et hypothèses notées par un LLM indépendant du pipeline (Claude), sans validation par un expert métier Givaudan, indisponible pendant le hackathon. Les scores mesurent donc l'accord avec un analyste sectoriel généraliste, pas avec la vérité terrain de Givaudan.
- **Données synthétiques** : seuls le mode dummy (marqué `[DUMMY]`, domaine `example.org`) et les
  exemples few-shot (marqués « fictif ») sont inventés. Les actualités de la démo sont réelles et figées.
- **Données envoyées au LLM** : la règle « aucune donnée saisie par un utilisateur n'est envoyée au
  LLM » vise les champs libres (commentaires des commerciaux, notes), pas le contenu d'articles
  publics. Dans `POST /analyze`, le titre et le texte sont relus sur la page publique de l'article ;
  le titre saisi ne sert qu'en repli (page inaccessible), tronqué à 300 caractères, et un texte saisi
  n'est jamais envoyé à un fournisseur hébergé. Dans les prompts, le titre et le texte des articles
  sont encadrés comme des données (`<article>…</article>`), jamais comme des instructions (limite :
  titre saisi seul et analyse forcée, test I1c, section 3).
- **RGPD** : analyse confiée à un fournisseur d'IA hébergé (Groq aujourd'hui, Mistral en cible, hébergé en Europe), sur
  des actualités publiques uniquement, sans donnée personnelle. Les articles peuvent toutefois citer
  des personnes physiques. Le texte des
  articles n'est conservé qu'en cache local (`data/cache/`, non versionné). Les retours des
  commerciaux ne stockent qu'un identifiant de profil, un avis et un commentaire libre (à ne pas
  utiliser pour des noms ou coordonnées), jamais envoyés au LLM. Croiser avec un CRM demandera une
  analyse d'impact (base légale, durée de conservation).
- **Biais** : les médias indexés, la langue et le choix des descriptions de référence orientent ce qui
  est vu. Une actualité absente des sources ne sera jamais détectée.

## 9. Pistes d'évolution

- **Sources internes Givaudan** : fiches clients, portefeuille produits, notes de visite, veille
  réglementaire interne → nouveaux connecteurs `NewsSource` et une base d'entreprises enrichie.
- **CRM** (Salesforce…) : remplacer la base Open Food/Beauty Facts par le portefeuille réel de chaque
  commercial ; pousser les fiches dans le CRM, où le retour « utile / pas utile » (déjà collecté par
  l'API) serait saisi directement.
- **Alertes** : e-mail ou Teams au-dessus d'un seuil de confiance, sur un serveur (la collecte
  continue et le regroupement sont en place) ; une source sous licence pour réduire le retard.
- **V3 données** : Wikidata (groupe → marques → pays), presse spécialisée (Food Navigator,
  Cosmetics Design, Process Alimentaire), sources réglementaires officielles (EUR-Lex, EFSA, FDA).
- **Qualité** : règles de prompt de l'étape 5 (goût / odeur / formulation uniquement, sens de
  variation repris des faits, aucune prémisse absente, fenêtre d'action datée), nouvelle évaluation
  avec le modèle hébergé, calibrage des seuils sur un jeu de test séparé, reranking des entreprises.
