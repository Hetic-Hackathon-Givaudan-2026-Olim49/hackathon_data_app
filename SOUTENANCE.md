# Soutenance — Veille par impact

Aide-mémoire pour défendre la brique Data. Chaque affirmation renvoie au fichier qui la porte ou à
la mesure qui l'établit. Détails : [README.md](README.md), [VERIFICATION.md](VERIFICATION.md),
[API.md](API.md).

**La proposition en une phrase** : détecter les actualités qui vont changer les produits des
clients de Givaudan **même quand elles ne les citent pas**, et remettre au commercial une fiche
sourcée : ce qui se passe, ce que ça implique, quels clients, quelle question leur poser.

---

## 1. Le pipeline en une page

```
1. Collecte ──► 2. Filtre ──► 3. Analyse ──► 4. Jointure ──► 5. Hypothèses ──► Fiche
   GDELT /       embeddings    LLM (2 appels)  déterministe    LLM (1 appel)     /report
   Google News   sans LLM      faits, impact   sans LLM        + contrôles
```

| Étape | Ce qu'elle fait | LLM ? | Fichier |
|---|---|---|---|
| 1. Collecte | Requêtes par famille (GDELT, repli Google News sur refus, ou si tout le passage GDELT revient vide), déduplication par URL normalisée. En continu toutes les 15 min, avec recouvrement de 180 min. | non | `veille/collect/` (`gdelt.py`, `googlenews.py`, `__init__.py`), `veille/worker.py` |
| 2. Filtre | Similarité cosinus (bge-m3, local) entre le titre et des descriptions de référence des 4 familles ; retenue si ≥ 0,50 **et** au-dessus des contre-exemples « hors périmètre ». | non | `veille/filter.py`, `data/families.json` |
| Regroupement | Les articles du même événement (similarité ≥ 0,75 avec le meneur, 72 h) forment un groupe ; seul le meneur est analysé. | non | `veille/cluster.py` |
| 3a. Faits | Extrait les faits de l'article, chacun avec sa citation, contrôlée par recouvrement de mots (≥ 70 %) avec le titre et le texte ; en dessous, le fait est rejeté. | oui | `veille/analyze.py` |
| 3b. Impact | Chaîne fait → conséquence → impact sensoriel ; catégories de produits et pays imposés par un vocabulaire contrôlé. | oui | `veille/analyze.py`, `data/vocab.json` |
| 4. Jointure | Rattache les entreprises par catégories et pays communs, avec la raison et la source (Open Food Facts / Open Beauty Facts). 5 au plus. | non | `veille/match.py`, `data/companies.json` |
| 5. Hypothèses | Une hypothèse d'opportunité par entreprise, une question client, une fenêtre d'action ; puis contrôles après coup (entreprise, faits, règles de l'étape 5). | oui | `veille/opportunities.py`, `veille/rules5.py` |
| Restitution | Fiches stockées (SQLite), filtrées par profil, une par événement et par entreprise. | non | `veille/repository.py`, `veille/profiles.py`, `veille/api.py` |

Orchestration : `veille/pipeline.py` (à la demande) et `veille/worker.py` (en continu). Client LLM
multi-fournisseur avec bascule : `veille/llm.py`. Back-office : `veille/kpi.py`,
`veille/admin_*.py`.

---

## 2. Choix techniques : alternative écartée et pourquoi

| Choix | Alternative écartée | Pourquoi |
|---|---|---|
| **Embeddings pour filtrer** (bge-m3) | LLM classifieur, mots-clés, modèle entraîné | Voir section 3 : rapide, reproductible, explicable, sans données d'entraînement. |
| **bge-m3** | `nomic-embed-text` (celui du RAG d'origine) | Multilingue : une description française reconnaît un titre anglais. nomic est surtout anglophone. |
| **Embeddings locaux** (Ollama) | Embeddings hébergés | Quelques millisecondes par titre ; en changer obligerait à recalibrer les seuils (0,50 et 0,75) pour un gain nul. |
| **LLM hébergé** pour les étapes 3 et 5 (Groq aujourd'hui, Mistral en cible, Ollama en secours) | LLM local seul (`qwen3:8b`) | 12 s par actualité avec Groq contre 112 à 140 s en local (mesuré) : c'est ce qui rend possible la collecte continue. Le local reste en secours. |
| **Mistral comme cible** | Groq comme fournisseur principal | Offre gratuite à 1 requête/s, sortie JSON contrainte par schéma, hébergement en Europe (Mistral ; l'analyse passe aujourd'hui par Groq). Groq : quota de jetons quotidien vite épuisé. Mistral attend l'activation de l'offre (erreur 402). |
| **Analyse en 2 appels** (faits, puis impact) | Un seul appel | Séparer strictement ce qui est établi (faits cités) de ce qui est supposé (hypothèses). |
| **Jointure déterministe** (étape 4) | Laisser le LLM choisir les entreprises | Un LLM peut inventer un lien plausible mais faux. Ici chaque rattachement a une raison et une URL vérifiable. |
| **Open Food Facts / Open Beauty Facts** | Base commerciale (Kompass, Orbis), CRM | Ouvertes (ODbL), vérifiables produit par produit, disponibles pendant le hackathon. Le CRM Givaudan est la cible. |
| **GDELT** + repli **Google News** | NewsAPI, RSS choisis à la main, scraping, Factiva | NewsAPI : usage en production interdit en gratuit, 24 h de retard. RSS manuels : couverture arbitraire. Scraping : fragile. Factiva : payant. |
| **Sortie contrainte par JSON Schema** (Pydantic) | Texte libre analysé après coup | Le format est garanti ; le même schéma documente l'API. |
| **Contrôles après coup sans LLM** | Faire relire le LLM par un LLM | Déterministes, testés, gratuits ; un second LLM a les mêmes biais. |
| **Une analyse pour tous les profils** (union) | Une analyse par commercial | Coût et quotas multipliés par le nombre de profils pour des analyses presque identiques. |
| **SQLite** | PostgreSQL | Zéro installation pour un prototype mono-machine. PostgreSQL est le chemin d'évolution. |
| **Pages HTML autonomes** pour le back-office | Tableau de bord (Grafana, Metabase), front séparé | Aucune dépendance, servies par la même API, utilisables via ngrok. |
| **Réutilisation du RAG existant** (ChromaDB, client Ollama) | Nouvelle pile | Moins de code, collections séparées, le RAG d'origine n'est pas modifié. |

---

## 3. La pertinence

Deux notions distinctes, souvent confondues.

### 3.1 Pertinence d'un article (étape 2)

- **Ce que c'est** : un article est retenu si son titre est assez proche (cosinus ≥ 0,50) d'au
  moins une description de référence d'une famille ciblée, **et** plus proche de cette famille que
  des contre-exemples « hors périmètre » (tech, sport, politique, énergie…).
- **Le score représente** une **proximité sémantique** entre le titre et des descriptions rédigées
  à la main (le maximum sur les descriptions de la famille).
- **Il ne représente pas** une probabilité, ni une importance business, ni une urgence. Un score de
  0,68 n'est pas « plus important » qu'un score de 0,52 : il est plus proche d'un exemple type.
- **Fichiers** : `veille/filter.py` (`FamilyFilter.apply`), `data/families.json`.

### 3.2 Ordre des fiches

- **Rapport** (`/report`) : **date du signal décroissante**, les plus récentes d'abord. Une seule
  fiche par événement et par entreprise.
- **Recherche ponctuelle** (`/opportunities`) : une actualité par famille à tour de rôle, par score
  décroissant dans chaque famille, pour qu'une famille très présente n'occupe pas toutes les
  analyses.
- **Ce qui n'intervient jamais dans l'ordre** : le nombre de médias qui reprennent l'événement. Un
  signal faible (un seul média spécialisé) peut être le plus utile ; c'est le cœur de la solution.
- **Entreprises d'une actualité** : classées par score de jointure (catégories communes pondérées
  par la part de produits, + pays) ; une entreprise citée dans le titre passe en tête.

### 3.3 Pourquoi des embeddings

| Option | Pour | Contre (pourquoi écartée) |
|---|---|---|
| **Mots-clés** | Simple, explicable | Ne voit pas l'implicite (« taxe sur les sodas » sans le mot « sucre ») ; listes à maintenir dans chaque langue ; synonymes. |
| **LLM classifieur** | Comprend le sens | 100 fois plus lent par titre (des centaines par passage), coûte des quotas sur des articles qu'on va écarter, non reproductible à l'identique, score non calibré. |
| **Modèle entraîné** (classifieur supervisé) | Le meilleur à terme | Exige des centaines d'exemples annotés par des experts ; nous en avons 20. C'est l'évolution prévue, alimentée par les retours des commerciaux. |
| **Embeddings + descriptions de référence** (retenu) | Rapide (millisecondes), reproductible, multilingue, explicable (un score par famille), modifiable sans réentraîner (on édite une description) | Sensible à la formulation des titres ; seuil réglé sur peu d'exemples. |

---

## 4. Les seuils

| Seuil | Valeur | Comment il a été fixé | Sur quelles données | Limites |
|---|---|---|---|---|
| Filtre | **0,50** | Réglé à la main sur les scores de titres types, puis confronté au jeu de référence. Les deux erreurs V2 sont de part et d'autre, à moins de 0,03 : le monter perdrait n03 (vanille, 0,506, pertinente), le baisser rapprocherait n02 (non pertinente, 0,462). | Jeu de référence : 20 actualités (13 pertinentes, 7 non). | Trop peu d'exemples pour l'optimiser sans surapprendre ; réglable par langue (`FILTER_THRESHOLD_FR/EN`). |
| Regroupement | **0,75** | Le seuil le plus bas sans regroupement erroné : à 0,80 on manque des reprises, à 0,72 on mélange deux promotions De'Longhi distinctes. Comparaison au seul meneur (évite l'effet de chaîne). | Démo figée du 12/11 : 58 articles, groupes vérifiés à la main (cacao 4, cordons-bleus 3, agrumes 2). | Entre deux erreurs, on préfère le doublon manqué (une analyse de trop) au faux regroupement (un événement masqué). |
| Zone de validation | **0,62–0,88** | Encadre la zone d'incertitude observée (0,64–0,74), où vrais doublons à titres différents et événements distincts du même thème se mélangent. Les paires de cette zone sont présentées pour annotation. | 63 paires pré-annotées par un LLM ; 51 à revoir dans `/admin/clusters`. | Le seuil proposé par le LLM (0,656) est trop indulgent : il reste indicatif tant que les avis humains sont rares. Jamais appliqué automatiquement. |

---

## 5. Méthode d'évaluation

- **Jeu de référence** : 20 actualités réelles (`eval/reference_set.json`), 13 pertinentes, 7 non.
- **Qui a annoté** : un LLM indépendant du pipeline (Claude, pas le modèle qui produit les fiches),
  aligné ensuite sur les noms de la base. **Pas d'expert métier Givaudan** (indisponible pendant le
  hackathon). Les scores mesurent l'accord avec un analyste généraliste, pas la vérité terrain.
- **Principe** : le pipeline n'écrit jamais d'annotation (sinon il s'évaluerait lui-même).
- **Métriques** : précision et rappel du filtre, famille exacte, entreprises justifiées (raison +
  URL), JSON valides, entreprises attendues retrouvées, hypothèses plausibles (notation humaine du
  CSV).

| Critère | V2 (`qwen3:8b`) | V3 (Groq `gpt-oss-120b`) | V3 (`qwen3:8b`) |
|---|---|---|---|
| Précision du filtre (jeu d'évaluation de 20 actualités) | 92,3 % | **100 %** | **100 %** |
| Rappel du filtre | 92,3 % | 84,6 % | 84,6 % |
| Famille exacte | 91,7 % | 90,9 % | 90,9 % |
| Entreprises justifiées | 100 % (60/60) | 100 % (55/55) | 100 % (50/50) |
| JSON valides | 100 % | 100 % (33/33) | 100 % (32/32) |
| Entreprises attendues retrouvées | 36,7 % | **40,8 %** | 36,7 % |
| Hypothèses plausibles | 43 % (25/58) | **59,6 %** (31/52) | 40 % (20/50) |

À modèle identique (`qwen3:8b`), la V3 retrouve les mêmes entreprises que la V2 : le gain de la
colonne Groq vient du modèle. Le filtre ne dépend pas du LLM : mêmes résultats dans les deux
colonnes V3.

**Hypothèses plausibles : le gain vient du modèle, pas des règles.**

| V2 `qwen3:8b` | V3 `qwen3:8b` | V3 Groq |
|---|---|---|
| 43 % (25/58) | 40 % (20/50) | **60 %** (31/52) |

- À modèle identique, les règles de l'étape 5 ne changent pas le taux : écart non significatif sur
  ce petit échantillon (Fisher, p = 0,85). Groq gagne 20 points à code identique (p ≈ 0,07 : une
  tendance nette, pas une preuve, avec environ 5 hypothèses par actualité sur 10 à 12 actualités).
- Les règles changent **la nature des erreurs** : plus aucune hypothèse sur l'emballage (n06
  Nutri-Score : 0/5 en V2, 4/5 en V3, la reformulation remplace l'emballage), mais des prémisses inventées sans nombre passent (n15 : « baisse de
  qualité » du cacao ; n17 : « reformuler pour déclarer les allergènes »).
- `qwen3:8b` ne produit aucune hypothèse sur n13 (Royaume-Uni) : il a recopié l'exemple fictif du
  prompt au lieu d'extraire les faits ; le contrôle des citations les a rejetés (VERIFICATION.md).
- Détail par actualité (Groq) : n01 5/5, n03 0/5, n06 5/5, n08 5/5, n12 1/2, n13 1/5, n14 5/5,
  n15 0/5, n17 5/5, n18 1/5, n19 3/5.

**Limites à dire d'emblée** :

1. **Petit échantillon** : 20 actualités ; une erreur = 5 à 8 points.
2. **Titres modifiés** : en V3, `/analyze` relit le titre sur la page ; deux pages ont changé depuis
   l'annotation (n10 cacao devenu « Cocoa Futures at Over 4-Month Low », n11). Le filtre n'a pas
   changé, ses entrées oui.
3. **Modèle changé** : la colonne Groq mêle effet du modèle et effet du code ; la colonne
   `qwen3:8b` (même modèle que la V2) isole l'effet du code.
4. **Annotation sans expert métier**, et score mesuré sur le jeu qui a servi aux corrections
   (optimiste) ; un jeu de test séparé reste à constituer.
5. **Sens de variation : contresens non détectés.** La règle ne rejette plus à tort, mais laisse
   passer n15 (« hausse du coût du cacao » alors que le prix est retombé à environ 3 900 $/t : la
   baisse n'est dite qu'en chiffres, et les faits contiennent « +4 % » sur les friandises) et n03
   (« maîtriser les coûts de la vanille » sans hausse dans les faits). Limite figée par un test.
6. **Fenêtre d'action** : la règle vérifie que la date figure dans les faits, pas qu'elle est à
   venir. n01 : « 20 octobre », date de procédure déjà passée ; n17 : juillet 2026 au lieu de
   juillet 2028 pour les produits existants.
7. **Pays** : n13 (Royaume-Uni) classé « UE » par l'étape 3. La jointure fait ce qu'on lui demande
   (pays de l'UE) ; les 5 entreprises ont pourtant GB dans la base. Erreur du LLM, pas du code.
8. **Base d'entreprises datée** (Open Food Facts) : Unilever y a encore des glaces, activité dont il
   est sorti ; les yaourts Nestlé en France sont produits par une coentreprise avec Lactalis.

**Règles de l'étape 5** (V3) : 0 rejet pour « nombre absent des faits » avec les deux modèles
(contrôle pas trop strict) ; 2 faux rejets du « sens de variation » avec Groq, corrigés (la règle
confondait « augmenter le dosage » et une hausse de prix) ; fenêtres d'action remises à « inconnu »
faute de date dans les faits : 5 avec Groq, 11 avec `qwen3:8b`, qui invente plus volontiers une
échéance.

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

---

## 6. Retours des commerciaux

- **Stockage** : table `retours` (fiche, avis utile / pas utile, commentaire facultatif, profil
  facultatif, date). Tous les avis sont conservés ; le **dernier** compte. `veille/repository.py`.
- **Garde-fous** : aucune donnée personnelle (le profil est un ciblage, pas une personne) ; le
  commentaire n'est **jamais** envoyé au LLM (aucun module LLM ne lit la table) ; l'interface
  rappelle de ne saisir ni nom ni coordonnées ; refusé en mode démo (409).
- **Exploitation actuelle** : KPI « taux de fiches utiles » ; page `/admin/retours` (avis,
  commentaire, fiche) ; signalements de doublons comptés dans le calibrage du regroupement.
- **Exploitation prévue** :
  1. **ajuster les profils** (un commercial qui rejette toujours un type d'opportunité) ;
  2. **ajuster les prompts et les règles** à partir des commentaires relus par l'équipe Data ;
  3. **recalibrer le seuil du filtre** sur les fiches jugées inutiles (faux positifs) ;
  4. à terme, **entraîner un classifieur** de pertinence sur les avis accumulés (quelques centaines
     nécessaires), en remplacement ou en complément des embeddings.

---

## 7. Cadrage par pays

- **Ce qui existe** : l'étape 3 extrait les pays où les produits sont touchés (codes ISO, `UE`,
  `MONDE`) ; la base d'entreprises connaît leurs pays de commercialisation (nombre de produits par
  pays, Open Food Facts) ; la jointure exige un pays commun quand l'actualité est localisée. GDELT
  donne le pays du média (`sourcecountry`), aujourd'hui non utilisé.
- **Évolution prévue** : un critère « pays » dans les profils (« mes clients en France et en
  Allemagne »), appliqué à la restitution comme les autres critères.
- **Pièges** :
  1. **pays du média ≠ pays concerné** : un média américain parle d'une réglementation européenne ;
     filtrer par `sourcecountry` ferait perdre l'essentiel ;
  2. **origine des matières premières** : la récolte de cacao en Côte d'Ivoire touche les
     chocolatiers du monde entier ; pour cette famille, le pays est un pays d'origine, pas un marché
     (critère pays neutralisé, `veille/match.py`) ;
  3. **impacts mondiaux** : une tendance ou une pénurie n'a pas de pays ; « MONDE » ne doit pas
     exclure les profils localisés ;
  4. **biais des données** : Open Food Facts est surtout alimenté en France, les autres pays sont
     sous-représentés.

---

## 8. Scalabilité

**Chiffres mesurés** (VERIFICATION.md, point f) :

| Mesure | Valeur |
|---|---|
| Appels LLM par article analysé | 3 (4 si l'entreprise citée doit être imposée) ; 0 pour un article écarté |
| Jetons par appel | ≈ 2 000 en entrée, ≈ 500 en sortie ; ≈ 7 500 par article |
| Durée par article | Groq : 12 s (43 s avec pause de quota) ; Ollama local : 112 à 140 s |
| Collecte réelle (01/12, 3 passages) | 133 collectés, 119 nouveaux, 36 retenus (30 %) |
| File | 36 articles analysés en 77 min (bascules et attentes de quota comprises) |
| Quotas Groq gratuits | 1 000 requêtes/jour, 8 000 jetons/min, quota journalier de jetons atteint en une après-midi |

**Ce qui passe déjà à l'échelle** :

- **une analyse pour tous les profils** : 100 commerciaux coûtent autant qu'un seul ;
- **regroupement** : une analyse par événement, pas par article ;
- **filtre sans LLM** : 70 % des articles sont écartés en millisecondes, sans appel payant ;
- **fournisseur par configuration** : passer à une offre payante ou à un autre fournisseur =
  changer `.env`, aucun code.

**Goulots d'étranglement** :

| Goulot | Pourquoi | Évolution |
|---|---|---|
| Quotas LLM | Offres gratuites : quelques dizaines d'articles par jour | API payante (≈ 7 500 jetons par article) |
| Traitement en série | Une analyse à la fois (file unique) | Workers parallèles, file de messages |
| GDELT | Limite de débit, refus depuis une IP partagée, réponses vides, 2 h 15 de retard | Source sous licence (agence, agrégateur payant) |
| SQLite | Un seul écrivain, une seule machine | PostgreSQL |
| Base d'entreprises | 45 groupes, échantillons Open Food Facts | CRM Givaudan (clients réels, contacts, historique) |
| Machine locale | Mise en veille = collecte arrêtée | Serveur ou conteneur dans le cloud |

---

## 9. Le back-office

- **À quoi il sert** : piloter la qualité de la veille et régler ce qui doit l'être (seuil de
  regroupement), sans toucher au code.
- **Qui l'utilise** : l'équipe Data uniquement. Jamais intégré à la plateforme des commerciaux ;
  protégé par un jeton (`ADMIN_TOKEN`), puisque l'API peut être exposée via ngrok.
- **Ce qu'il affiche** (menu commun) :
  - `/admin` : KPI (cartes, courbes par jour, tableau, définitions) ;
  - `/admin/sante` : passages de collecte, réponses des sources (articles, vide, refus), bascules et
    appels LLM, file d'attente ;
  - `/admin/clusters` : seuil appliqué et proposé, paires incertaines à annoter, doublons signalés ;
  - `/admin/retours` : avis des commerciaux, commentaires, fiches concernées.

## 10. Les KPI

| KPI | Définition | Limite |
|---|---|---|
| Taux de pertinence | Articles retenus par le filtre / articles collectés | Dépend du seuil et des profils actifs |
| Taux de correspondance | Actualités retenues et traitées avec ≥ 1 opportunité validée rattachée à une division / actualités retenues traitées | La file en attente n'est pas au dénominateur |
| Entreprises avec opportunité | Entreprises distinctes avec ≥ 1 opportunité justifiée (raison + source) | Ne dit rien de la qualité de l'hypothèse |
| Entreprises sourcées | Part des entreprises avec une source | Garde-fou : 100 % des fiches citent leur source ; une source citée n'est pas une garantie d'exactitude |
| Taux de fiches utiles | Fiches jugées utiles / fiches notées (dernier avis) | Seules les fiches lues et notées comptent |
| Santé de la collecte | Articles par source, réponses GDELT (1re et 2e tentative), bascules et appels LLM, articles regroupés, fiches sur titre seul, file | Indicateurs techniques, pas de qualité |

---

## 11. Données et RGPD

| Donnée | Source | Licence / conditions |
|---|---|---|
| Actualités | GDELT (libre, citer GDELT) ; Google News RSS en repli | Google News : usage non commercial ; source sous contrat nécessaire en production |
| Texte des articles | Sites des médias | Lu en mémoire pour l'analyse, jamais republié ; fiches limitées à de courtes citations sourcées |
| Entreprises | Open Food Facts, Open Beauty Facts | ODbL (attribution, partage à l'identique de la base dérivée) |

- **Envoyé au LLM hébergé** : titre et texte d'**actualités publiques**, faits extraits, liste des
  entreprises rattachées (issue de bases publiques). Le contenu des articles est encadré comme une
  donnée, et une consigne qu'il contient n'est pas exécutée. Limite (test I1c) : quand la page est
  inaccessible et l'analyse forcée, le titre saisi peut influencer l'analyse (il devient un « fait »
  et impose une entreprise via la jointure), sans fuite ni action.
- **Jamais envoyé** : commentaires et avis des commerciaux, profils, clés d'API, et un texte saisi
  dans `/analyze` (utilisé seulement avec un LLM local).
- **Titre saisi dans `/analyze`** : le titre et le texte sont relus sur la page publique de
  l'article ; le titre saisi ne sert qu'en repli (page inaccessible), tronqué à 300 caractères, et
  il est alors envoyé au LLM comme titre de l'article.
- **Formulation retenue** : fournisseur d'IA hébergé (Groq aujourd'hui, Mistral en cible, hébergé
  en Europe), sur des actualités publiques uniquement, sans donnée personnelle.
- **En production** : offre payante avec engagement de non-réutilisation des données ;
  entraînement sur les données désactivé dans la console du fournisseur.


### Où sont stockées les hypothèses, et combien de temps

| Contexte | Où | Table et colonnes |
|---|---|---|
| Usage réel (collecte continue, `/analyze`, `/opportunities`) | SQLite `data/veille.db` (`VEILLE_DB`) | `fiches` : `id` (`<article>--<entreprise>`), `article_id`, `cree_le`, `date_signal`, `data` (fiche complète en JSON : signal, faits, chaîne d'impact, entreprise, hypothèse, fenêtre, question, confiance, sources, groupe). L'actualité est dans `articles` (`statut`, `filtre`, `texte_analyse`, `llm_fournisseurs`, `bascules_llm`, `cluster_id`…) ; les avis dans `retours` (`fiche_id`, `utile`, `commentaire`, `profil_id`, `cree_le`). |
| Mode démo (`DEMO_MODE=true`) | Fichiers versionnés `data/demo/opportunities.json` et `data/demo/analyze/<id>.json` | Aucune écriture en base : les fiches sont relues, les avis refusés (409). |
| Évaluation (`eval/run_eval.py`) | Base de l'API interrogée (pour la V3 : une base temporaire, `VEILLE_DB`) ; puis `eval/hypotheses_to_rate*.csv` (fiches conservées, notées) et `eval/results*.json` (métriques) | Mêmes tables qu'en usage réel. |

**Hypothèses rejetées par l'étape 5 et hypothèses en surnombre**

- **Pas en base.** Les rejets (étape 3 et étape 5, avec leur motif) sont renvoyés dans
  `diagnostic.rejets_validation` de la réponse API, mais `articles` n'en garde pas la liste :
  seuls `texte_analyse`, `llm_fournisseurs` et `bascules_llm` sont enregistrés.
- **Les hypothèses en surnombre** (une seule gardée par entreprise, la première valide) sont écartées
  **sans trace**, ni dans le diagnostic ni en base.
- **Où on les retrouve quand même** :
  - **cache LLM** `data/cache/llm/<clé>.json` (non versionné) : la réponse brute de chaque appel,
    donc **toutes** les hypothèses proposées, rejetées et en surnombre comprises (jusqu'à 10 par
    actualité, 2 pour une même entreprise). C'est ce qui a permis de rejouer les contrôles sans
    nouvel appel ;
  - **démo** : `diagnostic.rejets_validation` est figé dans chaque `data/demo/analyze/<id>.json` ;
  - **évaluation** : `eval/results*.json`, rubrique `etape5.rejets` (rejets des règles de l'étape 5,
    avec l'actualité et le motif).

**Durée de conservation : aucune purge.**

- La base n'est jamais purgée : aucun `DELETE` sur `articles`, `fiches`, `retours`, `passages`,
  `paires` (seul un profil peut être supprimé). Une nouvelle analyse remplace le contenu d'une fiche
  de même identifiant, mais ne supprime pas les fiches qu'elle ne produit plus. Tous les avis sont
  gardés, le dernier compte.
- Caches disque (`data/cache/`) : le délai de validité (1 h pour GDELT et Google News, 7 jours pour
  le texte des articles, illimité pour le LLM) dit seulement quand une entrée n'est plus **relue** ;
  les fichiers ne sont jamais supprimés.
- En production : fixer une durée de conservation par table (notamment `retours`, qui contient des
  commentaires libres) et purger les caches, dans le cadre de l'analyse d'impact RGPD.

---

## 12. Les 10 questions probables du jury

1. **« Comment savez-vous qu'une actualité est pertinente ? »** — Par similarité sémantique entre son
   titre et des descriptions types de 4 familles, au-dessus de 0,50 et au-dessus des
   contre-exemples. Précision mesurée : 100 % en V3 sur le jeu d'évaluation de 20 actualités, avec un
   rappel de 84,6 % ; une page d'accueil de média passe pourtant le filtre (test P2b).
2. **« Le LLM n'invente-t-il pas des faits ou des clients ? »** — Les faits doivent être cités, et la
   citation est contrôlée par recouvrement de mots (≥ 70 %) avec l'article ; les entreprises viennent
   d'une jointure déterministe, pas du LLM ; toute hypothèse citant une entreprise ou un nombre absent
   des entrées est rejetée, mais la fenêtre d'action n'est contrôlée que sur ses années : une durée
   inventée (« 0-24 mois », test H1a) passe, et une échéance n'est jamais comparée à la date du jour
   (H1b). 100 % des fiches citent leur source ; une source citée n'est pas une garantie d'exactitude.
3. **« Pourquoi pas un LLM pour tout ? »** — Le filtre doit trier des centaines de titres en
   secondes, de façon reproductible ; la jointure doit être vérifiable. Le LLM n'intervient que là où
   il faut comprendre et rédiger (3 appels par article retenu).
4. **« Vos 20 actualités suffisent-elles ? »** — Non pour optimiser, oui pour détecter les défauts :
   elles ont révélé le contresens sur les prix, les hypothèses hors métier, les fenêtres d'action
   fausses. Les règles de l'étape 5 ont supprimé les hypothèses sur l'emballage ; le contresens sur
   les prix et les échéances déjà passées restent (limites 5 et 6). Un jeu de test séparé annoté par Givaudan est la
   prochaine étape.
5. **« Qui a annoté, et est-ce fiable ? »** — Un LLM indépendant du pipeline, sans expert métier :
   nous le disons dans le README. C'est un accord avec un généraliste ; les retours des commerciaux
   prendront le relais.
6. **« Combien ça coûte, combien ça tient ? »** — ≈ 7 500 jetons par article analysé, 3 appels ;
   70 % des articles écartés sans LLM ; une seule analyse pour tous les profils et par événement.
   Le goulot est le quota gratuit, levé par une offre payante.
7. **« Et les données personnelles ? »** — Aucune : actualités publiques et bases publiques vers le
   LLM ; les commentaires des commerciaux ne quittent jamais la base.
8. **« Comment le système s'améliore-t-il ? »** — Avis des commerciaux (fiches utiles), annotation
   des paires et doublons (seuil de regroupement), puis ajustement des profils, des prompts, du
   seuil, et à terme un classifieur entraîné sur ces avis.
9. **« Pourquoi une fiche affiche-t-elle "inconnu" ? »** — Parce que le système préfère dire qu'il ne
   sait pas : une fenêtre d'action sans date dans les faits devient « inconnu » au lieu d'être
   devinée (limite : une durée inventée passe quand les faits contiennent une autre date, test H1a) ; la confiance est plafonnée à « moyen » si seul le titre a été lu.
10. **« Que faut-il pour passer en production ? »** — Une source d'actualités sous licence, une API
    LLM payante, un serveur (la collecte s'arrête si la machine se met en veille), PostgreSQL, le CRM
    à la place d'Open Food Facts, et un jeu d'évaluation annoté par les experts.

---

## 13. Commandes pour la démo

```bash
cd hackathon_data_app && source .venv/bin/activate

# Vérifier l'environnement (Ollama, bge-m3, clés LLM présentes)
python -m veille.check_env

# Démo fiable, sans réseau ni LLM : jeu d'évaluation analysé par Groq, figé (data/demo/)
DEMO_MODE=true caffeinate -i python -m veille.api      # http://localhost:8001/docs

# Pipeline réel (LLM hébergé, collecte continue)
CONTINUOUS_MODE=true caffeinate -i python -m veille.api

# Back-office : ouvrir une fois dans le navigateur (le jeton est dans .env, ADMIN_TOKEN)
open "http://localhost:8001/admin?token=$(grep '^ADMIN_TOKEN=' .env | cut -d= -f2-)"

# Exemples d'appels
curl -s "http://localhost:8001/report?limite=3"
curl -s -X POST http://localhost:8001/analyze -H 'Content-Type: application/json' -d '{"url": "<url d’article>"}'

# Exposer l'API (autre terminal) ; ajouter l'en-tête ngrok-skip-browser-warning: 1 aux appels
ngrok http 8001
```

Jeu de démo : **le jeu d'évaluation (20 actualités réelles, texte complet), analysé par Groq**
(`openai/gpt-oss-120b`) lors de l'évaluation V3 ; reconstruit à partir des réponses en cache, sans
nouvel appel LLM ni fiche retouchée. 11 retenues, 52 fiches : ce sont exactement les 52 hypothèses
notées (31 plausibles). Le dire au jury : la démo montre la qualité des fiches, pas la collecte. Un
exemple de collecte réelle (116 actualités Google News, 19 fiches sur titre seul) est conservé dans
`data/exemple_collecte_google_news/`.
Provenance : `scripts/demo_eval_groq.py` reconstruit la démo depuis le cache Groq de l'évaluation
(aucun appel LLM ; `--dry-run` pour vérifier) ; `scripts/demo_googlenews.py` a construit l'exemple
de collecte réelle. `caffeinate -i` (macOS) empêche la mise en
veille pendant la démo. Le mode démo renvoie 409 aux
avis des commerciaux (fiches figées, non stockées) : le dire si on montre ce bouton.

Démonstration du Swagger : plan pas à pas (routes, corps JSON, réponses attendues) dans
`scripts/DEMO_SWAGGER.md`. Enregistrement automatique (Playwright, vrais appels à Groq, MP4 de 4 à
6 min dans `demo_video/`) : `python scripts/demo_swagger_video.py --reinitialiser`.

---

## 14. Visite guidée du code (pour s'entraîner)

Une étape à la fois, sur un article réel. Commandes utiles :

| Étape | Commande ou point d'entrée |
|---|---|
| 2. Filtre | `python -m veille.filter "Le prix du cacao s'envole"` (scores par famille) |
| 1 à 5 | `POST /analyze` avec une URL : la réponse contient `filtre`, `analyse` (faits, impact), `entreprises`, `fiches` et `diagnostic` (appels LLM, rejets) |
| 4. Jointure | `veille/match.py`, `match()` : lire la `raison` de chaque entreprise |
| 5. Règles | `tests/test_rules5.py` : un test par règle, dont le cas n03 |
| Regroupement | `tests/test_cluster.py`, `/admin/clusters` |
| Continu | `python -m veille.worker --once` (un passage, vide la file) |
