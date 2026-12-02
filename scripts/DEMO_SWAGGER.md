# Démonstration du Swagger : plan pas à pas

Plan de secours pour enregistrer la démo à la main, et aide-mémoire pour la soutenance. Le script
`scripts/demo_swagger_video.py` filme exactement ce scénario (voir son en-tête pour l'installation).

## Préparer (5 minutes avant)

1. Ollama lancé : `ollama list` doit montrer `bge-m3` (et `qwen3:8b` pour le secours).
2. Base du passage réel du 01/12 remise à zéro (profils, avis et analyses ajoutés par une prise précédente
   effacés) :
   ```bash
   cp data/veille_passage_2026-12-01.original.db data/veille_passage_2026-12-01.db
   rm -f data/veille_passage_2026-12-01.db-wal data/veille_passage_2026-12-01.db-shm
   ```
   (`data/veille_passage_2026-12-01.original.db` est créée au premier lancement du script.)
3. API en mode normal sur cette base, Groq puis Ollama, cache LLM vide pour que l'analyse soit un vrai appel :
   ```bash
   VEILLE_DB=data/veille_passage_2026-12-01.db LLM_PROVIDER=groq LLM_FALLBACK=ollama \
   CACHE_DIR=/tmp/veille_demo_cache DEMO_MODE=false python -m veille.api
   ```
4. Un passage de collecte récent pour la page « santé » (collecte et file, sans analyse LLM) :
   ```bash
   VEILLE_DB=data/veille_passage_2026-12-01.db python -c "from veille.worker import Worker; Worker().collect_once()"
   ```
5. Ouvrir http://localhost:8001/docs. Pour chaque route : cliquer sur la route, « Try it out », remplir,
   « Execute ».

Si Groq est épuisé (HTTP 429 au contrôle, ou `llm_fournisseurs` = `ollama:qwen3:8b` dans la réponse de
l'étape 4) : l'analyse bascule sur Ollama, plus lente (environ 2 min) ; le dire, c'est la bascule prévue.

## Étapes

### Introduction (à dire)

API de veille par impact, mode normal, données d'un passage réel de collecte (01/12), modèle Groq
`openai/gpt-oss-120b`, Ollama en secours.

### 1. État de l'API : `GET /health`

- Paramètres : aucun.
- On doit voir : `"statut": "ok"`, `"mode": "live"`, `ollama_joignable: true`, `modeles_manquants: []`,
  `llm_chain` : `groq:openai/gpt-oss-120b` puis `ollama:qwen3:8b`, `llm_keys.groq: true` (présence de la
  clé seulement, jamais sa valeur).

### 2. Profil de ciblage : `POST /profiles`, puis `GET /profiles`

Corps :
```json
{
  "nom": "Réglementation · Fragrance & Beauty · reformulation",
  "familles": ["reglementation_sensorielle"],
  "types_opportunite": ["reformulation"],
  "divisions": ["Fragrance & Beauty"],
  "actif": true
}
```
- On doit voir : HTTP 201 et le profil avec son `id` (à copier pour les étapes 3 et 5).
- `GET /profiles` : le profil « tout » (sans restriction) et le nouveau profil.

### 3. Rapport : `GET /report`

a. Sans profil : `limite` = `2`.
- On doit voir : `"mode": "live"`, `nb_fiches`, `articles_en_attente` (articles retenus par le passage de
  collecte, pas encore analysés), puis des fiches complètes. Faire défiler une fiche : `signal` (titre,
  média, date, URL), `faits` (énoncé + citation de l'article), `chaine_impact`, `entreprise` (`raison`
  et `source` vérifiable), `opportunite` (type, division, hypothèse, fenêtre d'action, question client,
  confiance), `sources`.

b. Avec profil : `profil_id` = l'`id` de l'étape 2, `limite` = `100`.
- On doit voir : seulement des fiches `"famille": "reglementation_sensorielle"`, division Fragrance &
  Beauty, type reformulation : 4 fiches dans le passage du 01/12 (décret espagnol sur les arômes des
  cigarettes électroniques).

### 4. Analyse en direct : `POST /analyze`

Corps (actualité n17 du jeu d'évaluation) :
```json
{
  "actualite": {
    "titre": "Allergènes parfumés : ce que l'échéance européenne du 31 juillet 2026 change pour les marques",
    "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/",
    "langue": "fr",
    "date": "2026-07-13T00:00:00"
  }
}
```
- Attente : 15 à 60 s avec Groq (lecture de la page, 3 appels à l'IA, contrôles) ; 25 s lors de la prise
  de test du 02/12.
- On doit voir : `filtre.retenue: true`, famille `reglementation_sensorielle` ; `analyse.faits` avec des
  citations de l'article ; `entreprises` rattachées avec leur raison ; `fiches` (une par entreprise,
  type reformulation, division Fragrance & Beauty) ; `diagnostic` : `texte_analyse: "article"`,
  `llm_fournisseurs: {"groq:openai/gpt-oss-120b": 3}` (ou plus), `json_valides: 3`, et
  `rejets_validation` : faits dont la citation est introuvable, fenêtres d'action corrigées… (liste
  parfois vide : prise de test du 02/12, 5 fiches, aucun rejet).
- Bascule possible, et c'est normal : Groq refuse parfois une sortie (`HTTP 400 json_validate_failed`) ;
  l'appel passe alors à Ollama. On le voit dans `llm_fournisseurs` (par exemple Groq × 2, Ollama × 1) et
  dans `bascules_llm` (« 3a-faits : bascule groq → ollama… »). Observé lors d'une prise du 02/12 : 70 s
  d'attente au lieu de 25 s. Le dire au jury : c'est la bascule prévue, tracée dans le diagnostic.
- Noter l'`id` d'une fiche (forme `<article>--<entreprise>`, par exemple `…--coty`) pour l'étape 5.

### 5. Retours du commercial

a. Avis : `POST /opportunities/{fiche_id}/feedback`, `fiche_id` = une fiche de l'étape 4.
```json
{
  "utile": true,
  "commentaire": "Piste à proposer : échéance claire et reformulation des parfums.",
  "profil_id": "<id du profil de l'étape 2>"
}
```
- On doit voir : HTTP 201, `id` du retour, `utile: true`. Ne jamais mettre de nom ni de coordonnées dans
  le commentaire ; il n'est jamais envoyé à l'IA.

b. Doublon : `POST /opportunities/{fiche_id}/doublon`, `fiche_id` = `e4248df12489cf60--coty`.
```json
{ "fiche_id": "77bf5df158468e97--coty" }
```
- Deux articles du passage sur le même décret espagnol (arômes des cigarettes électroniques).
- On doit voir : HTTP 201 et la `cle` de la paire (`77bf5df158468e97|e4248df12489cf60`).

### 6. Back-office

Se connecter une fois sans filmer : ouvrir `http://localhost:8001/admin?token=<ADMIN_TOKEN>` (le jeton est
dans `.env`) ; la page redirige vers `/admin`, sans le jeton dans l'adresse (cookie de 8 h). Ne jamais
filmer la barre d'adresse à ce moment-là.

- **KPI** (`/admin`) : cartes (articles collectés, pertinents, correspondance, fiches utiles…), courbes
  par jour, tableau par jour. L'avis de l'étape 5 compte dans « fiches utiles ».
- **Santé de la collecte** (`/admin/sante`) : le passage de collecte lancé avant la démo, avec la réponse
  de chaque source (GDELT : articles, vide ou refus ; Google News en repli) et les erreurs.
- **Regroupement** (`/admin/clusters`) : seuil 0,75, paires à annoter, et la table « Doublons signalés
  par les commerciaux » avec la paire de l'étape 5b.
- **Retours des commerciaux** (`/admin/retours`) : l'avis de l'étape 5a, avec son commentaire, le profil
  et la fiche concernée.

### Conclusion (à dire)

Limites connues : Mistral inactif (offre non activée : Groq en principal), GDELT refusé depuis certains
réseaux (Google News prend le relais, analyse alors sur le titre seul), et des erreurs restent dans les
hypothèses (59,6 % plausibles sur le jeu d'évaluation avec Groq : contresens sur le sens des prix,
échéances déjà passées). Chaque fiche porte sa confiance et ses sources : elle se relit avant d'appeler le
client.
