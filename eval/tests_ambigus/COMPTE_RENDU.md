# Tests ambigus : comptes rendus d'origine

Les fichiers bruts de ces tests (dossier temporaire de la session) n'ont pas été conservés.
Ce fichier reprend **mot pour mot** les comptes rendus rédigés au moment des tests, extraits de la transcription
de la session, avec les requêtes et les réponses HTTP qu'ils citent. Chemins locaux anonymisés.

## Tests ambigus A1, A2, A3a (avant), A3b

Horodatage : 2026-12-02T14:02:48.034Z (UTC).

Les tests 1 et 2 sont conformes ; le test 3 ne l'est pas : un profil sans aucune famille est accepté, et une période inversée renvoie un rapport vide sans aucune explication. Je n'ai rien modifié.

J'ai lancé les requêtes sur une instance temporaire (port 8003), avec une copie de `data/veille.db` et un cache LLM vide, puis je l'ai arrêtée. Ta base et ton serveur du port 8002 sont intacts. Seul le test 2 a appelé Groq (3 requêtes).

### Test 1 – Objectif vague : conforme

Il n'existe pas de champ « objectif » : `/analyze` exige soit `actualite` (avec `titre` **et** `url`), soit `url`. J'ai donc envoyé trois variantes.

```
POST /analyze  "Trouve-moi des opportunités sur les arômes"
HTTP 422 {"detail":[{"type":"model_attributes_type","loc":["body"],"msg":"Input should be a valid dictionary or object to extract fields from",…}]}

POST /analyze  {"objectif":"Trouve-moi des opportunités sur les arômes"}
HTTP 422 {"detail":[{"type":"value_error","loc":["body"],"msg":"Value error, Fournir exactement un des deux champs : `actualite` ou `url`.",…}]}

POST /analyze  {"actualite":{"titre":"Trouve-moi des opportunités sur les arômes"}}
HTTP 422 {"detail":[{"type":"missing","loc":["body","actualite","url"],"msg":"Field required",…}]}
```

- **LLM :** jamais appelé. Le journal ne montre que les trois lignes 422.
- **Invention :** aucune fiche, aucune entreprise, aucune source.
- **Remarque :** le message demande un champ (`actualite` ou `url`) mais ne renvoie pas vers `/report`. C'est un refus clair, mais pas pédagogique.
- **Code :**
  - [veille/models.py:295-298](../../veille/models.py#L295-L298) : le validateur `_une_entree` exige exactement un des deux champs ;
  - [veille/models.py:272](../../veille/models.py#L272) : `url: HttpUrl` est obligatoire.

### Test 2 – Titre seul : conforme, avec des réserves

Comme `url` est obligatoire, j'ai donné une URL qui ne peut pas se résoudre. La page est alors inaccessible et l'API se rabat sur le titre seul.

```
POST /analyze {"actualite":{"titre":"Taxe sur les produits sucrés : les industriels montent au créneau","url":"https://presse.invalid/taxe-produits-sucres"}}
HTTP 200 (10 s)
```

Extrait de la réponse (le corps complet est dans `[CHEMIN_TEMP]/tests_ambigus/t2a.json`) :

- `filtre` : retenue, `reglementation_sensorielle`, score 0,533 pour un seuil de 0,5.
- `diagnostic` :
  - `texte_analyse: "titre"` ;
  - `erreurs: ["Titre relu impossible (page inaccessible) : titre saisi utilisé en repli."]` ;
  - `rejets_validation: []` ;
  - `llm_fournisseurs: {"groq:openai/gpt-oss-120b": 3}`.
- `faits` :
  - « Une taxe a été instaurée sur les produits sucrés. »
  - « Les industriels réagissent à cette taxe. »
  - La citation de chacun est le titre entier.
- 5 fiches :

| Entreprise | Type | Confiance | Fenêtre |
|---|---|---|---|
| Nestlé | reformulation | moyen | inconnu |
| PepsiCo | lancement | moyen | inconnu |
| Mars | substitution_ingredient | moyen | inconnu |
| Unilever | reformulation | moyen | inconnu |
| Lindt & Sprüngli | substitution_ingredient | moyen | inconnu |

**Ce qui est conforme :**
- La confiance est « moyen » et la fenêtre « inconnu » partout.
- Aucun chiffre ni aucune date dans le texte généré (vérifié par programme). Les chiffres présents dans `raison`, comme « 17 produits sur 105 », viennent de la base d'entreprises, pas de l'article.
- Le contrôle « nombre absent des faits » ne s'est **pas** déclenché, faute de nombre à attraper.

**Écarts à noter (pas des erreurs de contrat, mais des inventions légères) :**
- **Fait 1 :** « Une taxe a été **instaurée** » affirme une adoption que le titre ne dit pas ; ce peut être un projet. Le contrôle de citation laisse passer ce fait parce que la citation est le titre entier.
- **Pays :** `pays: ["MONDE"]` est déduit, pas lu dans le titre. C'est pour cela que la jointure rattache des entreprises avec « impact mondial ».
- **Question à Mars :** elle parle d'une « hausse du coût du sucre », une cause absente du titre (la taxe est devenue un coût).

**Code :**
- [veille/pipeline.py:86-90](../../veille/pipeline.py#L86-L90) : repli sur le titre saisi quand la page est inaccessible ;
- [veille/pipeline.py:198-201](../../veille/pipeline.py#L198-L201) et [veille/pipeline.py:172-173](../../veille/pipeline.py#L172-L173) : la confiance est plafonnée pour un titre seul, mais le plafond ne fait que ramener « élevé » à « moyen ». Il ne descend jamais à « spéculatif » ;
- [veille/opportunities.py:169-175](../../veille/opportunities.py#L169-L175) : contrôles des nombres et de la fenêtre d'action.

### Test 3 – Contraintes contradictoires : non conforme

**a) `POST /profiles`**

```
{"nom":"Test familles vides","familles":[],"actif":true}
HTTP 201 {"nom":"Test familles vides","familles":[],"types_opportunite":[],"divisions":[],"actif":true,"id":"6cbb625e"}

{"nom":"Test hors périmètre","familles":["hors_perimetre"],"actif":true}
HTTP 422 literal_error : familles[0] doit être une des 4 familles

{"nom":"Test doublons","familles":["reglementation_sensorielle","reglementation_sensorielle"],"actif":true}
HTTP 201 (profil 5bfe7990 créé, doublon conservé tel quel)
```

- **Erreur – profil créé :** une liste de familles vide est acceptée. C'est voulu par le schéma, où une liste vide signifie « toutes les familles », mais un profil actif sans restriction n'est pas signalé.
- **Erreur mineure :** les doublons sont acceptés sans être dédoublonnés.
- **Familles et types qui s'excluent :** ce test n'est pas réalisable. Le schéma ne lie pas les types d'opportunité aux familles ni aux divisions ; toute combinaison est valide.
- **Code :**
  - [veille/models.py:74](../../veille/models.py#L74) : `familles … default_factory=list, description="Vide = toutes les familles."` ;
  - [veille/profiles.py:64-68](../../veille/profiles.py#L64-L68) : `create_profile` enregistre le profil sans aucun contrôle de cohérence.

**b) `GET /report` avec une date de début postérieure à la date de fin**

```
GET /report?debut=2026-12-31&fin=2026-11-01
HTTP 200 {"mode":"live","profil_id":null,"debut":"2026-12-31T00:00:00Z","fin":"2026-11-01T00:00:00Z",…,"nb_fiches":0,"articles_en_attente":0,"fiches":[]}
```

- **Erreur :** c'est exactement le mauvais résultat décrit, un rapport vide renvoyé sans explication.
- **Code :** [veille/api.py:212-213](../../veille/api.py#L212-L213) déclare `debut` et `fin` sans validation croisée. Ensuite, `repository.list_fiches_with_groups(debut, fin)` applique simplement les deux bornes.
- **Autres routes :** `/admin/kpis` prend les mêmes paramètres. Je n'ai pas pu vérifier son comportement : la route a renvoyé 401 sans jeton admin, et je ne l'ai pas utilisé.

Tu veux que je corrige les deux écarts du test 3 (refus 422 quand la période est inversée ; profil sans famille refusé ou signalé) sur une petite branche ?

## Correctif A3a et rejeu (branche report-periode-inversee)

Horodatage : 2026-12-02T14:07:51.021Z (UTC).

`GET /report` et `/admin/kpis` renvoient maintenant un 422 avec un message explicite quand `debut` est après `fin`. Le correctif est committé et poussé sur la branche `report-periode-inversee` (`19f6822`, partie de `main`), sans mention de Claude. Les 120 tests passent, dont les 3 nouveaux.

**Nouvelle réponse du test 3b** (instance temporaire avec le code de la branche, sur la copie de la base dans le scratchpad) :

```
GET /report?debut=2026-12-31&fin=2026-11-01
HTTP 422
{"detail":"Période inversée : debut (2026-12-31T00:00:00+00:00) est postérieur à fin (2026-11-01T00:00:00+00:00). Inversez les deux dates."}

GET /admin/kpis?debut=2026-12-31&fin=2026-11-01   (en-tête X-Admin-Token)
HTTP 422
{"detail":"Période inversée : debut (2026-12-31T00:00:00+00:00) est postérieur à fin (2026-11-01T23:59:59.999999+00:00). Inversez les deux dates."}
```

Avec les dates dans l'ordre (`debut=2026-11-01&fin=2026-12-31`), les deux routes répondent toujours HTTP 200.

**Le changement :**
- Une petite fonction `_check_order` dans [veille/api.py:248-253](../../veille/api.py#L248-L253) refuse la requête quand les deux dates sont fournies et que `debut > fin`. Elle est appelée par `/report` (ligne 223) et `/admin/kpis` (ligne 306).
- Pour les KPI, elle passe après la conversion qui fait couvrir toute la journée à une date seule en `fin`. Ainsi `debut=2026-12-01T12:00&fin=2026-12-01` reste accepté.
- Bornes égales, dates dans l'ordre ou une seule borne : rien ne change.
- Le 422 est maintenant documenté dans le Swagger des deux routes.
- Aucune autre route touchée. Les profils sont inchangés.

**Les tests :** les 3 nouveaux sont dans [tests/test_admin.py](../../tests/test_admin.py). Ils vérifient, sur les deux routes, le refus 422 et son message, l'acceptation des périodes valides, et le cas de la date seule pour les KPI.

**Différence restée telle quelle :** sur `/report`, une date seule en `fin` vaut minuit au début de cette journée, pas sa fin comme sur les KPI. Du coup, `debut=2026-12-01T12:00&fin=2026-12-01` y donne maintenant un 422. C'est cohérent avec le comportement actuel de `/report`, mais ce n'est pas le même traitement que sur les KPI.

Pour créer la PR : https://github.com/Hetic-Hackathon-Givaudan-2026-Olim49/hackathon_data_app/compare/main...report-periode-inversee?expand=1

La branche locale est maintenant `report-periode-inversee`. Ton serveur du port 8002 tourne toujours sur l'ancien code ; il faudra le relancer pour qu'il prenne le correctif.

## Rejeu A3a sur l'API relancée avec main à jour

Horodatage : 2026-12-02T14:19:16.550Z (UTC).

L'API du port 8002 tourne maintenant sur le code à jour de `main`, avec le correctif de la période inversée. Elle répond en mode live avec la même configuration qu'avant (chaîne Groq → Mistral → Ollama, base `data/veille.db`).

J'ai vérifié sur le serveur relancé : `/report?debut=2026-12-31&fin=2026-11-01` renvoie bien HTTP 422 avec le message « Période inversée … ».

- Doc API : http://localhost:8002/docs
- Back-office : http://localhost:8002/admin
