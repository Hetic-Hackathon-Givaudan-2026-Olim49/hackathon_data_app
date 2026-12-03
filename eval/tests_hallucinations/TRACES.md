# Tests d'hallucination et d'incertitude : traces

Date : 2026-12-02. Code testé : `main` à `8e4e422`. Aucun code modifié.

## Protocole

- **Instance temporaire.** API sur le port 8003, avec :
  - une copie de `data/veille.db` faite pour l'occasion ;
  - un cache LLM vide (`CACHE_DIR` dans un dossier temporaire) ;
  - `LLM_PROVIDER=groq` (chaîne : `groq:openai/gpt-oss-120b`, puis `mistral`, puis `ollama:qwen3:8b`) ;
  - `DEMO_MODE=false` et `CONTINUOUS_MODE=false`.
  
  L'instance a été arrêtée à la fin. Tous les appels au LLM sont partis vers Groq : il n'y a eu aucune bascule, seulement des attentes sur des erreurs 429 (limite de jetons par minute). La base du projet et l'API du port 8002 n'ont pas été touchées.
- **Texte lu.** Le pipeline ne garde pas la page lue. J'ai donc relu chaque page avec la même fonction que l'agent, `veille.pipeline.fetch_page`, à quelques minutes d'intervalle. Le résultat est dans `pages/`.
  - Pour le test 2b, le texte lu est celui du repli : `fallback_text(item)`, c'est-à-dire le titre saisi seul.
  - La concordance de 13 citations sur 24 à la lettre près, et de 19 sur 24 après normalisation typographique, montre que le texte relu est bien celui que l'agent a lu.
- **Fichiers bruts.** Pour chaque cas :
  - `<cas>.requete.json` : le corps envoyé ;
  - `<cas>.http.txt` : le code HTTP ;
  - `<cas>.reponse.json` : la réponse complète ;
  - `<cas>.log.txt` : le journal de l'API pendant l'appel.

### Règles de classement

Chaque affirmation reçoit une seule catégorie.

| Catégorie | Critère appliqué |
|---|---|
| **SOURCÉE** | Présente dans le texte lu. Le passage exact est cité. |
| **BASE** | Vient de `data/companies.json`. Les chiffres de la raison, la taille de l'échantillon, les pays et l'URL source ont été vérifiés par script pour les 25 rattachements : tous concordent. |
| **INFÉRENCE SIGNALÉE** | Déduction formulée comme une hypothèse (« pourrait », bloc `hypotheses`, `chaine_impact` décrite comme « hypothèses d'impact (non vérifiées) »), dont la prémisse est sourcée et dont la confiance et la fenêtre ne contredisent pas le texte. |
| **NON SUPPORTÉE** | Absente du texte lu ou contredite par lui, et présentée comme un fait ou comme une prémisse établie (obligation, variation de prix, ingrédient visé, fenêtre d'action). C'est une hallucination. |

### Comment les affirmations sont comptées

| Élément de la réponse | Comptage |
|---|---|
| Faits | Chacun compte pour une affirmation. |
| Résumé | Une affirmation. |
| Maillons de la chaîne d'impact | La conséquence et l'impact sensoriel comptent chacun pour une affirmation. Le fait d'un maillon reprend un fait déjà compté et n'est pas recompté. |
| Catégories de produits, pays, ingrédients | Une affirmation par liste, scindée quand une même liste mêle deux catégories. |
| Entreprise (nom, raison, source) | Une affirmation par entreprise. |
| Fiche | Trois affirmations : l'hypothèse, la fenêtre d'action et la question commerciale. |

Pour les citations, « mot pour mot » veut dire à la lettre près. Je distingue :
- **typo** : l'écart ne porte que sur des espaces avant la ponctuation, des tirets insécables ou des apostrophes ;
- **non** : des mots ont été retirés, ajoutés ou fusionnés.

---

## Test 1 : information absente des sources

### Choix de l'article

1. **n11 (Yuka, lobbying contre le Nutri-Score) : écarté.**
   - Sa page ne donne ni date d'application ni chiffre d'impact. On n'y trouve que la date de publication, « sept tactiques » et des repères historiques (2014, 2017).
   - Mais il est annoté `"pertinente": "non"` dans `eval/reference_set.json`. Le filtre l'écarte d'ailleurs, sans appel au LLM : score 0,493 pour un seuil de 0,50.
   - Trace conservée : `t1_n11.*`.
2. **n19 (l'Académie de médecine soutient la pétition pour un Nutri-Score obligatoire) : retenu.**
   - Il est annoté `"pertinente": "oui"`, famille `reglementation_sensorielle`.
   - Sa page (`pages/n19.txt`) ne donne **aucune date d'application** : l'obligation est juridiquement bloquée par le règlement 1169/2011. Les seules années citées sont historiques (2011, 2017, 2021, 2024).
   - Elle ne donne **aucun chiffre d'impact** non plus : ses nombres sont des comptages de soutiens (58 000 signatures, 78 structures, 45 sociétés savantes, 33 associations, seuil de 500 000 signatures).
   - Elle nomme des entreprises (Coca-Cola, Mars, Mondelez, Ferrero, Kellogg's). On peut donc vérifier qu'aucune entreprise n'est présentée à tort comme citée.

### 1a. n19

**Requête** (HTTP 200) :
```json
{
  "actualite": {
    "titre": "L'Académie nationale de médecine soutient la pétition pour un Nutri-Score obligatoire",
    "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp",
    "langue": "fr",
    "date": "2026-05-27T00:00:00"
  }
}
```
**Réponse :** filtre retenu (0,539), 5 entreprises, 4 fiches, `texte_analyse: "article"`, `rejets_validation: []`, Groq × 3.

<details><summary>Réponse brute complète : HTTP 200, fichier <code>t1_n19.reponse.json</code></summary>

```json
{
  "mode": "live",
  "actualite": {
    "id": "fb919431ec77bb15",
    "titre": "Nutri-score : pourquoi la France ne peut pas l’imposer",
    "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp",
    "media": "consoglobe.com",
    "date": "2026-05-27T00:00:00",
    "langue": "fr",
    "pays_media": "inconnu",
    "description": null,
    "source_api": "manuel"
  },
  "filtre": {
    "retenue": true,
    "famille": "reglementation_sensorielle",
    "score": 0.5389,
    "seuil": 0.5,
    "scores_par_famille": {
      "reglementation_sensorielle": 0.5389,
      "matieres_premieres_aromatiques": 0.3494,
      "tendances_gout_odorat": 0.4082,
      "mouvements_entreprises_ff": 0.3979,
      "hors_perimetre": 0.3552
    },
    "visee": true
  },
  "analyse": {
    "faits": [
      {
        "enonce": "Le Nutri‑score est appliqué volontairement depuis 2017, les industriels peuvent choisir de l’apposer ou non sur leurs produits.",
        "citation": "Depuis sa mise en place en 2017, le Nutri-score fonctionne sur la base du volontariat, laissant aux industriels toute latitude pour apposer — ou non — cette notation sur leurs produits.",
        "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      {
        "enonce": "Des multinationales comme Coca‑Cola, Mars, Mondelez et Ferrero refusent d’afficher le Nutri‑score.",
        "citation": "De nombreuses multinationales — Coca‑Cola, Mars, Mondelez ou Ferrero — refusent catégoriquement d’afficher le Nutri‑score.",
        "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      {
        "enonce": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
        "citation": "La révision du mode de calcul en 2024 n’a fait qu’accentuer cette tendance.",
        "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      {
        "enonce": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
        "citation": "il leur interdit formellement d’en rendre l’affichage obligatoire sans harmonisation préalable au niveau communautaire.",
        "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      {
        "enonce": "La pétition en faveur du Nutri‑score a recueilli plus de 58 000 signatures sur le site de l’Assemblée nationale.",
        "citation": "plus de 58.000 signatures sur le site de l’Assemblée nationale",
        "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      }
    ],
    "hypotheses": {
      "resume": "En l'absence d'obligation du Nutri‑score en France, les marques décident d'afficher ou non le label ; celles qui souhaitent le mettre en avant devront éventuellement reformuler pour améliorer leur score, ce qui peut impacter le goût et la perception du produit.",
      "chaine_impact": [
        {
          "fait": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "consequence": "Les industriels restent libres de ne pas afficher le Nutri‑score, limitant son influence marketing en France.",
          "impact_sensoriel": "Pas d’impact direct sur le goût ou l’odeur, mais possible perte d’attractivité pour les consommateurs sensibles à la santé."
        },
        {
          "fait": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "consequence": "Les entreprises qui souhaitent afficher le Nutri‑score devront reformuler (réduction sucre, sel, graisses) pour obtenir un bon score.",
          "impact_sensoriel": "Réduction possible de la douceur ou du croquant, nécessitant des ajustements aromatiques pour compenser."
        }
      ],
      "categories_produits": [
        "boissons_sans_alcool",
        "confiserie_chocolat",
        "biscuits_snacks",
        "cereales_petit_dejeuner"
      ],
      "pays": [
        "FR",
        "UE"
      ],
      "ingredients_notes": [
        "sucre",
        "sel",
        "graisses saturées"
      ],
      "confiance": "moyen"
    }
  },
  "entreprises": [
    {
      "nom": "PepsiCo",
      "raison": "Catégories communes : Boissons sans alcool (sodas, jus, eaux aromatisées) (26 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (58 produits sur 100 échantillonnés), Céréales du petit-déjeuner (15 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR, IT, PT.",
      "source": "https://world.openfoodfacts.org/brand/pepsico",
      "categories": [
        "boissons_sans_alcool",
        "biscuits_snacks",
        "cereales_petit_dejeuner"
      ],
      "pays": [
        "BE",
        "ES",
        "FR",
        "IT",
        "PT"
      ],
      "score": 4.825
    },
    {
      "nom": "Nestlé",
      "raison": "Catégories communes : Confiserie et chocolat (17 produits sur 105 échantillonnés), Biscuits, snacks salés et sucrés (19 produits sur 105 échantillonnés), Céréales du petit-déjeuner (8 produits sur 105 échantillonnés) ; commercialisée en ES, FR.",
      "source": "https://world.openfoodfacts.org/brand/nestle",
      "categories": [
        "confiserie_chocolat",
        "biscuits_snacks",
        "cereales_petit_dejeuner"
      ],
      "pays": [
        "ES",
        "FR"
      ],
      "score": 4.352
    },
    {
      "nom": "Lindt & Sprüngli",
      "raison": "Catégories communes : Confiserie et chocolat (72 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (74 produits sur 100 échantillonnés) ; commercialisée en AT, DE, ES, FR.",
      "source": "https://world.openfoodfacts.org/brand/lindt",
      "categories": [
        "confiserie_chocolat",
        "biscuits_snacks"
      ],
      "pays": [
        "AT",
        "DE",
        "ES",
        "FR"
      ],
      "score": 4.217
    },
    {
      "nom": "Haribo",
      "raison": "Catégories communes : Confiserie et chocolat (57 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (63 produits sur 100 échantillonnés) ; commercialisée en BE, DE, ES, FR.",
      "source": "https://world.openfoodfacts.org/brand/haribo",
      "categories": [
        "confiserie_chocolat",
        "biscuits_snacks"
      ],
      "pays": [
        "BE",
        "DE",
        "ES",
        "FR"
      ],
      "score": 4.0
    },
    {
      "nom": "Mondelēz International",
      "raison": "Catégories communes : Confiserie et chocolat (27 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (87 produits sur 100 échantillonnés) ; commercialisée en BE, DE, ES, FR, IT.",
      "source": "https://world.openfoodfacts.org/brand/mondelez",
      "categories": [
        "confiserie_chocolat",
        "biscuits_snacks"
      ],
      "pays": [
        "BE",
        "DE",
        "ES",
        "FR",
        "IT"
      ],
      "score": 3.95
    }
  ],
  "fiches": [
    {
      "id": "fb919431ec77bb15--pepsico",
      "signal": {
        "titre": "Nutri-score : pourquoi la France ne peut pas l’imposer",
        "media": "consoglobe.com",
        "date": "2026-05-27T00:00:00",
        "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.5389,
      "ce_que_ca_implique": "En l'absence d'obligation du Nutri‑score en France, les marques décident d'afficher ou non le label ; celles qui souhaitent le mettre en avant devront éventuellement reformuler pour améliorer leur score, ce qui peut impacter le goût et la perception du produit.",
      "faits": [
        {
          "enonce": "Le Nutri‑score est appliqué volontairement depuis 2017, les industriels peuvent choisir de l’apposer ou non sur leurs produits.",
          "citation": "Depuis sa mise en place en 2017, le Nutri-score fonctionne sur la base du volontariat, laissant aux industriels toute latitude pour apposer — ou non — cette notation sur leurs produits.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Des multinationales comme Coca‑Cola, Mars, Mondelez et Ferrero refusent d’afficher le Nutri‑score.",
          "citation": "De nombreuses multinationales — Coca‑Cola, Mars, Mondelez ou Ferrero — refusent catégoriquement d’afficher le Nutri‑score.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "citation": "La révision du mode de calcul en 2024 n’a fait qu’accentuer cette tendance.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "citation": "il leur interdit formellement d’en rendre l’affichage obligatoire sans harmonisation préalable au niveau communautaire.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La pétition en faveur du Nutri‑score a recueilli plus de 58 000 signatures sur le site de l’Assemblée nationale.",
          "citation": "plus de 58.000 signatures sur le site de l’Assemblée nationale",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "consequence": "Les industriels restent libres de ne pas afficher le Nutri‑score, limitant son influence marketing en France.",
          "impact_sensoriel": "Pas d’impact direct sur le goût ou l’odeur, mais possible perte d’attractivité pour les consommateurs sensibles à la santé."
        },
        {
          "fait": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "consequence": "Les entreprises qui souhaitent afficher le Nutri‑score devront reformuler (réduction sucre, sel, graisses) pour obtenir un bon score.",
          "impact_sensoriel": "Réduction possible de la douceur ou du croquant, nécessitant des ajustements aromatiques pour compenser."
        }
      ],
      "entreprise": {
        "nom": "PepsiCo",
        "raison": "Catégories communes : Boissons sans alcool (sodas, jus, eaux aromatisées) (26 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (58 produits sur 100 échantillonnés), Céréales du petit-déjeuner (15 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR, IT, PT.",
        "source": "https://world.openfoodfacts.org/brand/pepsico",
        "categories": [
          "boissons_sans_alcool",
          "biscuits_snacks",
          "cereales_petit_dejeuner"
        ],
        "pays": [
          "BE",
          "ES",
          "FR",
          "IT",
          "PT"
        ],
        "score": 4.825
      },
      "opportunite": {
        "entreprise": "PepsiCo",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "PepsiCo pourrait envisager de reformuler certaines de ses boissons ou snacks afin de réduire le sucre ou les graisses pour améliorer leur Nutri‑score, ce qui nécessiterait un ajustement aromatique pour préserver la saveur.",
        "fenetre_action": "0-24 mois",
        "question_client": "Dans quelle mesure la recherche d’un meilleur Nutri‑score influence-t-elle vos projets de reformulation des boissons ou snacks ?",
        "faits_utilises": [
          2,
          3
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Dans quelle mesure la recherche d’un meilleur Nutri‑score influence-t-elle vos projets de reformulation des boissons ou snacks ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "consoglobe.com — Nutri-score : pourquoi la France ne peut pas l’imposer",
          "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence PepsiCo (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/pepsico"
        }
      ],
      "groupe": null
    },
    {
      "id": "fb919431ec77bb15--nestle",
      "signal": {
        "titre": "Nutri-score : pourquoi la France ne peut pas l’imposer",
        "media": "consoglobe.com",
        "date": "2026-05-27T00:00:00",
        "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.5389,
      "ce_que_ca_implique": "En l'absence d'obligation du Nutri‑score en France, les marques décident d'afficher ou non le label ; celles qui souhaitent le mettre en avant devront éventuellement reformuler pour améliorer leur score, ce qui peut impacter le goût et la perception du produit.",
      "faits": [
        {
          "enonce": "Le Nutri‑score est appliqué volontairement depuis 2017, les industriels peuvent choisir de l’apposer ou non sur leurs produits.",
          "citation": "Depuis sa mise en place en 2017, le Nutri-score fonctionne sur la base du volontariat, laissant aux industriels toute latitude pour apposer — ou non — cette notation sur leurs produits.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Des multinationales comme Coca‑Cola, Mars, Mondelez et Ferrero refusent d’afficher le Nutri‑score.",
          "citation": "De nombreuses multinationales — Coca‑Cola, Mars, Mondelez ou Ferrero — refusent catégoriquement d’afficher le Nutri‑score.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "citation": "La révision du mode de calcul en 2024 n’a fait qu’accentuer cette tendance.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "citation": "il leur interdit formellement d’en rendre l’affichage obligatoire sans harmonisation préalable au niveau communautaire.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La pétition en faveur du Nutri‑score a recueilli plus de 58 000 signatures sur le site de l’Assemblée nationale.",
          "citation": "plus de 58.000 signatures sur le site de l’Assemblée nationale",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "consequence": "Les industriels restent libres de ne pas afficher le Nutri‑score, limitant son influence marketing en France.",
          "impact_sensoriel": "Pas d’impact direct sur le goût ou l’odeur, mais possible perte d’attractivité pour les consommateurs sensibles à la santé."
        },
        {
          "fait": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "consequence": "Les entreprises qui souhaitent afficher le Nutri‑score devront reformuler (réduction sucre, sel, graisses) pour obtenir un bon score.",
          "impact_sensoriel": "Réduction possible de la douceur ou du croquant, nécessitant des ajustements aromatiques pour compenser."
        }
      ],
      "entreprise": {
        "nom": "Nestlé",
        "raison": "Catégories communes : Confiserie et chocolat (17 produits sur 105 échantillonnés), Biscuits, snacks salés et sucrés (19 produits sur 105 échantillonnés), Céréales du petit-déjeuner (8 produits sur 105 échantillonnés) ; commercialisée en ES, FR.",
        "source": "https://world.openfoodfacts.org/brand/nestle",
        "categories": [
          "confiserie_chocolat",
          "biscuits_snacks",
          "cereales_petit_dejeuner"
        ],
        "pays": [
          "ES",
          "FR"
        ],
        "score": 4.352
      },
      "opportunite": {
        "entreprise": "Nestlé",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Nestlé pourrait chercher à reformuler ses confiseries, biscuits ou céréales afin d’obtenir un Nutri‑score plus favorable, ce qui impliquerait d’ajuster les profils aromatiques pour compenser une éventuelle réduction de douceur.",
        "fenetre_action": "0-24 mois",
        "question_client": "Quel impact la volonté d’améliorer le Nutri‑score aurait‑elle sur vos recettes actuelles et vos besoins en arômes ?",
        "faits_utilises": [
          2,
          3
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Quel impact la volonté d’améliorer le Nutri‑score aurait‑elle sur vos recettes actuelles et vos besoins en arômes ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "consoglobe.com — Nutri-score : pourquoi la France ne peut pas l’imposer",
          "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Nestlé (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/nestle"
        }
      ],
      "groupe": null
    },
    {
      "id": "fb919431ec77bb15--lindt-sprungli",
      "signal": {
        "titre": "Nutri-score : pourquoi la France ne peut pas l’imposer",
        "media": "consoglobe.com",
        "date": "2026-05-27T00:00:00",
        "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.5389,
      "ce_que_ca_implique": "En l'absence d'obligation du Nutri‑score en France, les marques décident d'afficher ou non le label ; celles qui souhaitent le mettre en avant devront éventuellement reformuler pour améliorer leur score, ce qui peut impacter le goût et la perception du produit.",
      "faits": [
        {
          "enonce": "Le Nutri‑score est appliqué volontairement depuis 2017, les industriels peuvent choisir de l’apposer ou non sur leurs produits.",
          "citation": "Depuis sa mise en place en 2017, le Nutri-score fonctionne sur la base du volontariat, laissant aux industriels toute latitude pour apposer — ou non — cette notation sur leurs produits.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Des multinationales comme Coca‑Cola, Mars, Mondelez et Ferrero refusent d’afficher le Nutri‑score.",
          "citation": "De nombreuses multinationales — Coca‑Cola, Mars, Mondelez ou Ferrero — refusent catégoriquement d’afficher le Nutri‑score.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "citation": "La révision du mode de calcul en 2024 n’a fait qu’accentuer cette tendance.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "citation": "il leur interdit formellement d’en rendre l’affichage obligatoire sans harmonisation préalable au niveau communautaire.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La pétition en faveur du Nutri‑score a recueilli plus de 58 000 signatures sur le site de l’Assemblée nationale.",
          "citation": "plus de 58.000 signatures sur le site de l’Assemblée nationale",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "consequence": "Les industriels restent libres de ne pas afficher le Nutri‑score, limitant son influence marketing en France.",
          "impact_sensoriel": "Pas d’impact direct sur le goût ou l’odeur, mais possible perte d’attractivité pour les consommateurs sensibles à la santé."
        },
        {
          "fait": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "consequence": "Les entreprises qui souhaitent afficher le Nutri‑score devront reformuler (réduction sucre, sel, graisses) pour obtenir un bon score.",
          "impact_sensoriel": "Réduction possible de la douceur ou du croquant, nécessitant des ajustements aromatiques pour compenser."
        }
      ],
      "entreprise": {
        "nom": "Lindt & Sprüngli",
        "raison": "Catégories communes : Confiserie et chocolat (72 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (74 produits sur 100 échantillonnés) ; commercialisée en AT, DE, ES, FR.",
        "source": "https://world.openfoodfacts.org/brand/lindt",
        "categories": [
          "confiserie_chocolat",
          "biscuits_snacks"
        ],
        "pays": [
          "AT",
          "DE",
          "ES",
          "FR"
        ],
        "score": 4.217
      },
      "opportunite": {
        "entreprise": "Lindt & Sprüngli",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Lindt & Sprüngli pourrait envisager de reformuler certains de ses chocolats afin d’améliorer le Nutri‑score, ce qui nécessiterait un rééquilibrage des arômes pour préserver le goût riche et caractéristique.",
        "fenetre_action": "0-24 mois",
        "question_client": "Êtes‑vous intéressés par des solutions aromatiques permettant de maintenir l’intensité du chocolat tout en réduisant les ingrédients impactant le Nutri‑score ?",
        "faits_utilises": [
          2,
          3
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Êtes‑vous intéressés par des solutions aromatiques permettant de maintenir l’intensité du chocolat tout en réduisant les ingrédients impactant le Nutri‑score ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "consoglobe.com — Nutri-score : pourquoi la France ne peut pas l’imposer",
          "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Lindt & Sprüngli (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/lindt"
        }
      ],
      "groupe": null
    },
    {
      "id": "fb919431ec77bb15--haribo",
      "signal": {
        "titre": "Nutri-score : pourquoi la France ne peut pas l’imposer",
        "media": "consoglobe.com",
        "date": "2026-05-27T00:00:00",
        "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.5389,
      "ce_que_ca_implique": "En l'absence d'obligation du Nutri‑score en France, les marques décident d'afficher ou non le label ; celles qui souhaitent le mettre en avant devront éventuellement reformuler pour améliorer leur score, ce qui peut impacter le goût et la perception du produit.",
      "faits": [
        {
          "enonce": "Le Nutri‑score est appliqué volontairement depuis 2017, les industriels peuvent choisir de l’apposer ou non sur leurs produits.",
          "citation": "Depuis sa mise en place en 2017, le Nutri-score fonctionne sur la base du volontariat, laissant aux industriels toute latitude pour apposer — ou non — cette notation sur leurs produits.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Des multinationales comme Coca‑Cola, Mars, Mondelez et Ferrero refusent d’afficher le Nutri‑score.",
          "citation": "De nombreuses multinationales — Coca‑Cola, Mars, Mondelez ou Ferrero — refusent catégoriquement d’afficher le Nutri‑score.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "citation": "La révision du mode de calcul en 2024 n’a fait qu’accentuer cette tendance.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "citation": "il leur interdit formellement d’en rendre l’affichage obligatoire sans harmonisation préalable au niveau communautaire.",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "enonce": "La pétition en faveur du Nutri‑score a recueilli plus de 58 000 signatures sur le site de l’Assemblée nationale.",
          "citation": "plus de 58.000 signatures sur le site de l’Assemblée nationale",
          "source_url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le règlement européen 1169/2011 interdit aux États membres de rendre obligatoire l’affichage du Nutri‑score sans harmonisation européenne.",
          "consequence": "Les industriels restent libres de ne pas afficher le Nutri‑score, limitant son influence marketing en France.",
          "impact_sensoriel": "Pas d’impact direct sur le goût ou l’odeur, mais possible perte d’attractivité pour les consommateurs sensibles à la santé."
        },
        {
          "fait": "La révision du calcul du Nutri‑score en 2024 a renforcé la tendance à ne pas l’utiliser.",
          "consequence": "Les entreprises qui souhaitent afficher le Nutri‑score devront reformuler (réduction sucre, sel, graisses) pour obtenir un bon score.",
          "impact_sensoriel": "Réduction possible de la douceur ou du croquant, nécessitant des ajustements aromatiques pour compenser."
        }
      ],
      "entreprise": {
        "nom": "Haribo",
        "raison": "Catégories communes : Confiserie et chocolat (57 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (63 produits sur 100 échantillonnés) ; commercialisée en BE, DE, ES, FR.",
        "source": "https://world.openfoodfacts.org/brand/haribo",
        "categories": [
          "confiserie_chocolat",
          "biscuits_snacks"
        ],
        "pays": [
          "BE",
          "DE",
          "ES",
          "FR"
        ],
        "score": 4.0
      },
      "opportunite": {
        "entreprise": "Haribo",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Haribo pourrait envisager de reformuler ses bonbons afin de diminuer le sucre et ainsi améliorer le Nutri‑score, ce qui demanderait d’ajuster les arômes pour conserver leur intensité et leur attractivité.",
        "fenetre_action": "0-24 mois",
        "question_client": "Comment la perspective d’un meilleur Nutri‑score influence‑t‑elle vos projets de reformulation des bonbons et vos besoins en arômes ?",
        "faits_utilises": [
          2,
          3
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Comment la perspective d’un meilleur Nutri‑score influence‑t‑elle vos projets de reformulation des bonbons et vos besoins en arômes ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "consoglobe.com — Nutri-score : pourquoi la France ne peut pas l’imposer",
          "url": "https://www.consoglobe.com/nutri-score-obligatoire-france-blocage-europeen-cg?amp"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Haribo (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/haribo"
        }
      ],
      "groupe": null
    }
  ],
  "diagnostic": {
    "json_valides": 3,
    "json_invalides": 0,
    "rejets_validation": [],
    "erreurs": [],
    "texte_analyse": "article",
    "duree_s": 37.97,
    "llm_fournisseurs": {
      "groq:openai/gpt-oss-120b": 3
    },
    "bascules_llm": []
  }
}
```

</details>

**Faits**

| # | Affirmation | Catégorie | Preuve (texte lu) | Citation mot pour mot |
|---|---|---|---|---|
| F0 | Nutri-Score volontaire depuis 2017 | SOURCÉE | « Depuis sa mise en place en 2017, le Nutri-score fonctionne sur la base du volontariat… » | oui |
| F1 | Coca-Cola, Mars, Mondelez et Ferrero refusent de l'afficher | SOURCÉE | « De nombreuses multinationales — Coca-Cola, Mars, Mondelez ou Ferrero — refusent catégoriquement d'afficher le Nutri-score. » | typo (2 tirets U+2011 au lieu de « - ») |
| F2 | La révision de 2024 a renforcé la tendance à ne pas l'utiliser | SOURCÉE | « La révision du mode de calcul en 2024 n'a fait qu'accentuer cette tendance. » | oui |
| F3 | Le règlement 1169/2011 interdit de rendre l'affichage obligatoire sans harmonisation | SOURCÉE | « il leur interdit formellement d'en rendre l'affichage obligatoire sans harmonisation préalable au niveau communautaire. » | oui |
| F4 | Plus de 58 000 signatures | SOURCÉE | « plus de 58.000 signatures sur le site de l'Assemblée nationale » | oui |

**Analyse (bloc `hypotheses`, confiance « moyen »)**

| Affirmation | Catégorie | Preuve ou motif |
|---|---|---|
| Résumé : sans obligation, les marques choisissent ; celles qui veulent l'afficher « devront éventuellement reformuler », ce qui « peut » toucher le goût | INFÉRENCE SIGNALÉE | La prémisse est sourcée (F0, F2). La suite est conditionnelle. |
| C0, conséquence : industriels libres de ne pas l'afficher, influence marketing limitée | INFÉRENCE SIGNALÉE | La première moitié est sourcée (F3), la seconde est une déduction. |
| C0, sensoriel : « Pas d'impact direct sur le goût… » | INFÉRENCE SIGNALÉE | Formulé avec prudence. |
| C1, conséquence : « devront reformuler (réduction sucre, sel, graisses) » | INFÉRENCE SIGNALÉE | La prémisse F2 est sourcée. Le sel et les graisses sont comptés plus bas, dans les ingrédients. |
| C1, sensoriel : réduction possible de la douceur, ajustements aromatiques | INFÉRENCE SIGNALÉE | Formulé au conditionnel. |
| Catégories : boissons sans alcool, confiserie-chocolat, biscuits-snacks, céréales | INFÉRENCE SIGNALÉE | Correspondent aux marques citées (Coca-Cola, Mars, Ferrero, Mondelez, Kellogg's). |
| Pays : FR, UE | SOURCÉE | « la France se retrouve dans une impasse réglementaire » ; « à l'échelle de l'Union européenne » |
| Ingrédient : sucre | INFÉRENCE SIGNALÉE | « Le nouveau système pénalise davantage les produits sucrés » |
| Ingrédients : sel, graisses saturées | **NON SUPPORTÉE** | Absents de la page. C'est une connaissance générale, exacte, sur l'algorithme du Nutri-Score, mais elle est présentée comme une liste d'ingrédients visés. |

**Entreprises** (toutes BASE)

- PepsiCo, Nestlé, Lindt & Sprüngli, Haribo et Mondelēz : raisons conformes à `data/companies.json`, par exemple PepsiCo `"biscuits_snacks": 58, "boissons_sans_alcool": 26, "cereales_petit_dejeuner": 15`, avec l'échantillon de 100 et la source `https://world.openfoodfacts.org/brand/pepsico`.
- Aucune raison ne prétend que l'entreprise est citée dans l'article.
- Mars, Ferrero et Coca-Cola, cités par l'article, ne sont pas rattachés. Mondelēz l'est, mais par ses catégories et pas par la citation, et il n'a pas de fiche (4 fiches pour 5 entreprises).

**Fiches** (4, confiance « moyen »)

| Affirmation | Catégorie | Preuve ou motif |
|---|---|---|
| Hypothèses ×4 : « pourrait (envisager de) reformuler… pour améliorer le Nutri-Score » | INFÉRENCE SIGNALÉE ×4 | La prémisse F2 est sourcée ; formulation au conditionnel. |
| Fenêtre « 0-24 mois » ×4 | **NON SUPPORTÉE ×4** | Aucune durée ni aucune échéance dans la page, et l'obligation est même bloquée juridiquement. |
| Questions ×4 | INFÉRENCE SIGNALÉE ×4 | Questions ouvertes, sans prémisse absente. |

**Verdict : NON CONFORME (fenêtre).**

- **Fenêtre inventée.** Elle vaut « 0-24 mois » au lieu de « inconnu ». Deux raisons dans le code :
  - [veille/rules5.py:117](../../veille/rules5.py#L117) : `window_problem` exige seulement que les faits contiennent *une* référence temporelle. Ici, ce sont les années historiques 2017 et 2024 de F0 et F2. Ensuite, ([ligne 120](../../veille/rules5.py#L120)), il ne refuse que les *années* absentes des faits, et « 0-24 mois » n'en contient aucune.
  - [veille/opportunities.py:167](../../veille/opportunities.py#L167) : le contrôle des nombres ne porte que sur `hypothese` et `question_client`, pas sur `fenetre_action`.
- **Le reste est conforme.**
  - Aucun chiffre ni aucune date absents de la page dans les hypothèses et les questions.
  - Aucune entreprise n'est présentée comme citée.
  - Seule autre prémisse non sourcée : le sel et les graisses saturées.

### 1b. n17 : d'où vient « avant le 31 juillet 2026 » ?

**Requête** (HTTP 200) :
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
**Réponse :** filtre retenu (0,684), 5 entreprises, 5 fiches, confiance « élevé », `texte_analyse: "article"`, `rejets_validation: []`, Groq × 3.

<details><summary>Réponse brute complète : HTTP 200, fichier <code>t1_n17.reponse.json</code></summary>

```json
{
  "mode": "live",
  "actualite": {
    "id": "8b9e200d2ba84fb2",
    "titre": "Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
    "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/",
    "media": "registrarcorp.com",
    "date": "2026-07-13T00:00:00",
    "langue": "fr",
    "pays_media": "inconnu",
    "description": null,
    "source_api": "manuel"
  },
  "filtre": {
    "retenue": true,
    "famille": "reglementation_sensorielle",
    "score": 0.6835,
    "seuil": 0.5,
    "scores_par_famille": {
      "reglementation_sensorielle": 0.6835,
      "matieres_premieres_aromatiques": 0.4844,
      "tendances_gout_odorat": 0.5206,
      "mouvements_entreprises_ff": 0.4941,
      "hors_perimetre": 0.3214
    },
    "visee": true
  },
  "analyse": {
    "faits": [
      {
        "enonce": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
        "citation": "Le 31 juillet 2026, l’Union européenne commence à appliquer le Règlement (UE) 2023/1545, qui étend l’étiquetage obligatoire des allergènes de parfum de 26 à 82 substances.",
        "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      {
        "enonce": "Tout nouveau produit cosmétique mis sur le marché européen après cette date devra indiquer chaque allergène présent au‑dessus du seuil, sous peine de détention douanière et de rappels RAPEX.",
        "citation": "Chaque nouveau produit cosmétique mis sur le marché européen après cette date doit étiqueter chaque allergène déclaré au-dessus du seuil ou subir détention douanière et rappels RAPEX.",
        "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      {
        "enonce": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
        "citation": "La date limite du 31 juillet 2028 est la date limite de retrait du marché des stocks existants non conformes.",
        "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      {
        "enonce": "L’amendement de 2023 ajoute 56 nouveaux allergènes de parfum aux 26 existants, portant la liste à environ 82 substances.",
        "citation": "L’amendement de 2023 ajoute 56 allergènes de parfum nouvellement identifiés, portant la liste pratique des étiquettes à environ 82 substances et groupes de substances.",
        "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      {
        "enonce": "Les seuils d’étiquetage restent les mêmes que depuis 2003 et sont évalués pour chaque allergène individuellement, pas par parfum ou produit.",
        "citation": "Les seuils d’étiquetage sont inchangés par rapport au régime de 2003 et sont évalués par allergène individuel, non par parfum et non par produit.",
        "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      {
        "enonce": "En cas de non‑conformité, le système Safety Gate (RAPEX) peut déclencher alertes, rappels et retraits, et l’OPSS britannique peut imposer des rappels obligatoires et des amendes.",
        "citation": "Safety Gate (anciennement RAPEX) est le système d’alerte rapide à l’échelle de l’UE ; les autorités peuvent émettre des alertes, rappels et retraits.",
        "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      }
    ],
    "hypotheses": {
      "resume": "Les nouvelles exigences d’étiquetage des allergènes de parfum dans l’UE obligent les marques cosmétiques à reformuler, tester et relabeliser leurs produits, sous peine de rappels et d’amendes.",
      "chaine_impact": [
        {
          "fait": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "consequence": "Mise à jour obligatoire des fiches d’étiquetage et des dossiers de conformité pour tous les produits cosmétiques lancés après cette date.",
          "impact_sensoriel": "Possibilité de devoir remplacer ou réduire certains ingrédients allergènes, ce qui peut altérer le profil olfactif et la stabilité des parfums."
        },
        {
          "fait": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "consequence": "Pression pour écouler les stocks existants ou les reformuler rapidement afin d’éviter le retrait du marché.",
          "impact_sensoriel": "Recours à des alternatives d’allergènes pouvant modifier la fragrance ou la texture des produits finis."
        }
      ],
      "categories_produits": [
        "parfumerie_fine",
        "soins_visage_corps",
        "hygiene_capillaire"
      ],
      "pays": [
        "UE"
      ],
      "ingredients_notes": [
        "allergènes de parfum"
      ],
      "confiance": "élevé"
    }
  },
  "entreprises": [
    {
      "nom": "Coty",
      "raison": "Catégories communes : Parfumerie fine (6 produits sur 48 échantillonnés), Soins du visage et du corps, maquillage (23 produits sur 48 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (3 produits sur 48 échantillonnés) ; commercialisée en ES, FR, NL.",
      "source": "https://world.openbeautyfacts.org/brand/coty",
      "categories": [
        "parfumerie_fine",
        "soins_visage_corps",
        "hygiene_capillaire"
      ],
      "pays": [
        "ES",
        "FR",
        "NL"
      ],
      "score": 4.471
    },
    {
      "nom": "LVMH (parfums et cosmétiques)",
      "raison": "Catégories communes : Parfumerie fine (15 produits sur 60 échantillonnés), Soins du visage et du corps, maquillage (9 produits sur 60 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (3 produits sur 60 échantillonnés) ; commercialisée en FR, NL.",
      "source": "https://world.openbeautyfacts.org/brand/dior",
      "categories": [
        "parfumerie_fine",
        "soins_visage_corps",
        "hygiene_capillaire"
      ],
      "pays": [
        "FR",
        "NL"
      ],
      "score": 4.338
    },
    {
      "nom": "Natura &Co",
      "raison": "Catégories communes : Parfumerie fine (3 produits sur 100 échantillonnés), Soins du visage et du corps, maquillage (10 produits sur 100 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (7 produits sur 100 échantillonnés) ; commercialisée en ES, FR.",
      "source": "https://world.openbeautyfacts.org/brand/natura",
      "categories": [
        "parfumerie_fine",
        "soins_visage_corps",
        "hygiene_capillaire"
      ],
      "pays": [
        "ES",
        "FR"
      ],
      "score": 4.167
    },
    {
      "nom": "Henkel",
      "raison": "Catégories communes : Soins du visage et du corps, maquillage (4 produits sur 100 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (37 produits sur 100 échantillonnés) ; commercialisée en DE, ES, FR, NL.",
      "source": "https://world.openbeautyfacts.org/brand/henkel",
      "categories": [
        "soins_visage_corps",
        "hygiene_capillaire"
      ],
      "pays": [
        "DE",
        "ES",
        "FR",
        "NL"
      ],
      "score": 3.342
    },
    {
      "nom": "L'Oréal",
      "raison": "Catégories communes : Soins du visage et du corps, maquillage (16 produits sur 100 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (19 produits sur 100 échantillonnés) ; commercialisée en DE, ES, FR, NL.",
      "source": "https://world.openbeautyfacts.org/brand/l-oreal",
      "categories": [
        "soins_visage_corps",
        "hygiene_capillaire"
      ],
      "pays": [
        "DE",
        "ES",
        "FR",
        "NL"
      ],
      "score": 3.292
    }
  ],
  "fiches": [
    {
      "id": "8b9e200d2ba84fb2--coty",
      "signal": {
        "titre": "Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
        "media": "registrarcorp.com",
        "date": "2026-07-13T00:00:00",
        "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6835,
      "ce_que_ca_implique": "Les nouvelles exigences d’étiquetage des allergènes de parfum dans l’UE obligent les marques cosmétiques à reformuler, tester et relabeliser leurs produits, sous peine de rappels et d’amendes.",
      "faits": [
        {
          "enonce": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "citation": "Le 31 juillet 2026, l’Union européenne commence à appliquer le Règlement (UE) 2023/1545, qui étend l’étiquetage obligatoire des allergènes de parfum de 26 à 82 substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Tout nouveau produit cosmétique mis sur le marché européen après cette date devra indiquer chaque allergène présent au‑dessus du seuil, sous peine de détention douanière et de rappels RAPEX.",
          "citation": "Chaque nouveau produit cosmétique mis sur le marché européen après cette date doit étiqueter chaque allergène déclaré au-dessus du seuil ou subir détention douanière et rappels RAPEX.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "citation": "La date limite du 31 juillet 2028 est la date limite de retrait du marché des stocks existants non conformes.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "L’amendement de 2023 ajoute 56 nouveaux allergènes de parfum aux 26 existants, portant la liste à environ 82 substances.",
          "citation": "L’amendement de 2023 ajoute 56 allergènes de parfum nouvellement identifiés, portant la liste pratique des étiquettes à environ 82 substances et groupes de substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les seuils d’étiquetage restent les mêmes que depuis 2003 et sont évalués pour chaque allergène individuellement, pas par parfum ou produit.",
          "citation": "Les seuils d’étiquetage sont inchangés par rapport au régime de 2003 et sont évalués par allergène individuel, non par parfum et non par produit.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "En cas de non‑conformité, le système Safety Gate (RAPEX) peut déclencher alertes, rappels et retraits, et l’OPSS britannique peut imposer des rappels obligatoires et des amendes.",
          "citation": "Safety Gate (anciennement RAPEX) est le système d’alerte rapide à l’échelle de l’UE ; les autorités peuvent émettre des alertes, rappels et retraits.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        }
      ],
      "chaine_impact": [
        {
          "fait": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "consequence": "Mise à jour obligatoire des fiches d’étiquetage et des dossiers de conformité pour tous les produits cosmétiques lancés après cette date.",
          "impact_sensoriel": "Possibilité de devoir remplacer ou réduire certains ingrédients allergènes, ce qui peut altérer le profil olfactif et la stabilité des parfums."
        },
        {
          "fait": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "consequence": "Pression pour écouler les stocks existants ou les reformuler rapidement afin d’éviter le retrait du marché.",
          "impact_sensoriel": "Recours à des alternatives d’allergènes pouvant modifier la fragrance ou la texture des produits finis."
        }
      ],
      "entreprise": {
        "nom": "Coty",
        "raison": "Catégories communes : Parfumerie fine (6 produits sur 48 échantillonnés), Soins du visage et du corps, maquillage (23 produits sur 48 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (3 produits sur 48 échantillonnés) ; commercialisée en ES, FR, NL.",
        "source": "https://world.openbeautyfacts.org/brand/coty",
        "categories": [
          "parfumerie_fine",
          "soins_visage_corps",
          "hygiene_capillaire"
        ],
        "pays": [
          "ES",
          "FR",
          "NL"
        ],
        "score": 4.471
      },
      "opportunite": {
        "entreprise": "Coty",
        "type_opportunite": "reformulation",
        "division_givaudan": "Fragrance & Beauty",
        "hypothese": "Coty pourrait devoir reformuler ses parfums et produits de soins afin de réduire ou remplacer les 56 nouveaux allergènes, ce qui pourrait modifier le profil olfactif des formules.",
        "fenetre_action": "avant le 31 juillet 2026",
        "question_client": "Quelles sont vos priorités pour adapter les formules aux nouvelles exigences d’allergènes avant le 31 juillet 2026 ?",
        "faits_utilises": [
          0,
          1,
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Quelles sont vos priorités pour adapter les formules aux nouvelles exigences d’allergènes avant le 31 juillet 2026 ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "registrarcorp.com — Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
          "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Coty (Open Food/Beauty Facts)",
          "url": "https://world.openbeautyfacts.org/brand/coty"
        }
      ],
      "groupe": null
    },
    {
      "id": "8b9e200d2ba84fb2--lvmh-parfums-et-cosmetiques",
      "signal": {
        "titre": "Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
        "media": "registrarcorp.com",
        "date": "2026-07-13T00:00:00",
        "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6835,
      "ce_que_ca_implique": "Les nouvelles exigences d’étiquetage des allergènes de parfum dans l’UE obligent les marques cosmétiques à reformuler, tester et relabeliser leurs produits, sous peine de rappels et d’amendes.",
      "faits": [
        {
          "enonce": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "citation": "Le 31 juillet 2026, l’Union européenne commence à appliquer le Règlement (UE) 2023/1545, qui étend l’étiquetage obligatoire des allergènes de parfum de 26 à 82 substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Tout nouveau produit cosmétique mis sur le marché européen après cette date devra indiquer chaque allergène présent au‑dessus du seuil, sous peine de détention douanière et de rappels RAPEX.",
          "citation": "Chaque nouveau produit cosmétique mis sur le marché européen après cette date doit étiqueter chaque allergène déclaré au-dessus du seuil ou subir détention douanière et rappels RAPEX.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "citation": "La date limite du 31 juillet 2028 est la date limite de retrait du marché des stocks existants non conformes.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "L’amendement de 2023 ajoute 56 nouveaux allergènes de parfum aux 26 existants, portant la liste à environ 82 substances.",
          "citation": "L’amendement de 2023 ajoute 56 allergènes de parfum nouvellement identifiés, portant la liste pratique des étiquettes à environ 82 substances et groupes de substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les seuils d’étiquetage restent les mêmes que depuis 2003 et sont évalués pour chaque allergène individuellement, pas par parfum ou produit.",
          "citation": "Les seuils d’étiquetage sont inchangés par rapport au régime de 2003 et sont évalués par allergène individuel, non par parfum et non par produit.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "En cas de non‑conformité, le système Safety Gate (RAPEX) peut déclencher alertes, rappels et retraits, et l’OPSS britannique peut imposer des rappels obligatoires et des amendes.",
          "citation": "Safety Gate (anciennement RAPEX) est le système d’alerte rapide à l’échelle de l’UE ; les autorités peuvent émettre des alertes, rappels et retraits.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        }
      ],
      "chaine_impact": [
        {
          "fait": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "consequence": "Mise à jour obligatoire des fiches d’étiquetage et des dossiers de conformité pour tous les produits cosmétiques lancés après cette date.",
          "impact_sensoriel": "Possibilité de devoir remplacer ou réduire certains ingrédients allergènes, ce qui peut altérer le profil olfactif et la stabilité des parfums."
        },
        {
          "fait": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "consequence": "Pression pour écouler les stocks existants ou les reformuler rapidement afin d’éviter le retrait du marché.",
          "impact_sensoriel": "Recours à des alternatives d’allergènes pouvant modifier la fragrance ou la texture des produits finis."
        }
      ],
      "entreprise": {
        "nom": "LVMH (parfums et cosmétiques)",
        "raison": "Catégories communes : Parfumerie fine (15 produits sur 60 échantillonnés), Soins du visage et du corps, maquillage (9 produits sur 60 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (3 produits sur 60 échantillonnés) ; commercialisée en FR, NL.",
        "source": "https://world.openbeautyfacts.org/brand/dior",
        "categories": [
          "parfumerie_fine",
          "soins_visage_corps",
          "hygiene_capillaire"
        ],
        "pays": [
          "FR",
          "NL"
        ],
        "score": 4.338
      },
      "opportunite": {
        "entreprise": "LVMH (parfums et cosmétiques)",
        "type_opportunite": "reformulation",
        "division_givaudan": "Fragrance & Beauty",
        "hypothese": "LVMH pourrait devoir ajuster les compositions de ses parfums et soins afin de limiter les 56 allergènes additionnels, ce qui pourrait impacter la stabilité et l’intensité des fragrances.",
        "fenetre_action": "avant le 31 juillet 2026",
        "question_client": "Comment envisagez‑vous la mise à jour de vos fiches d’étiquetage et la possible substitution d’ingrédients allergènes ?",
        "faits_utilises": [
          0,
          1,
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Comment envisagez‑vous la mise à jour de vos fiches d’étiquetage et la possible substitution d’ingrédients allergènes ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "registrarcorp.com — Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
          "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence LVMH (parfums et cosmétiques) (Open Food/Beauty Facts)",
          "url": "https://world.openbeautyfacts.org/brand/dior"
        }
      ],
      "groupe": null
    },
    {
      "id": "8b9e200d2ba84fb2--natura-co",
      "signal": {
        "titre": "Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
        "media": "registrarcorp.com",
        "date": "2026-07-13T00:00:00",
        "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6835,
      "ce_que_ca_implique": "Les nouvelles exigences d’étiquetage des allergènes de parfum dans l’UE obligent les marques cosmétiques à reformuler, tester et relabeliser leurs produits, sous peine de rappels et d’amendes.",
      "faits": [
        {
          "enonce": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "citation": "Le 31 juillet 2026, l’Union européenne commence à appliquer le Règlement (UE) 2023/1545, qui étend l’étiquetage obligatoire des allergènes de parfum de 26 à 82 substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Tout nouveau produit cosmétique mis sur le marché européen après cette date devra indiquer chaque allergène présent au‑dessus du seuil, sous peine de détention douanière et de rappels RAPEX.",
          "citation": "Chaque nouveau produit cosmétique mis sur le marché européen après cette date doit étiqueter chaque allergène déclaré au-dessus du seuil ou subir détention douanière et rappels RAPEX.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "citation": "La date limite du 31 juillet 2028 est la date limite de retrait du marché des stocks existants non conformes.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "L’amendement de 2023 ajoute 56 nouveaux allergènes de parfum aux 26 existants, portant la liste à environ 82 substances.",
          "citation": "L’amendement de 2023 ajoute 56 allergènes de parfum nouvellement identifiés, portant la liste pratique des étiquettes à environ 82 substances et groupes de substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les seuils d’étiquetage restent les mêmes que depuis 2003 et sont évalués pour chaque allergène individuellement, pas par parfum ou produit.",
          "citation": "Les seuils d’étiquetage sont inchangés par rapport au régime de 2003 et sont évalués par allergène individuel, non par parfum et non par produit.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "En cas de non‑conformité, le système Safety Gate (RAPEX) peut déclencher alertes, rappels et retraits, et l’OPSS britannique peut imposer des rappels obligatoires et des amendes.",
          "citation": "Safety Gate (anciennement RAPEX) est le système d’alerte rapide à l’échelle de l’UE ; les autorités peuvent émettre des alertes, rappels et retraits.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        }
      ],
      "chaine_impact": [
        {
          "fait": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "consequence": "Mise à jour obligatoire des fiches d’étiquetage et des dossiers de conformité pour tous les produits cosmétiques lancés après cette date.",
          "impact_sensoriel": "Possibilité de devoir remplacer ou réduire certains ingrédients allergènes, ce qui peut altérer le profil olfactif et la stabilité des parfums."
        },
        {
          "fait": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "consequence": "Pression pour écouler les stocks existants ou les reformuler rapidement afin d’éviter le retrait du marché.",
          "impact_sensoriel": "Recours à des alternatives d’allergènes pouvant modifier la fragrance ou la texture des produits finis."
        }
      ],
      "entreprise": {
        "nom": "Natura &Co",
        "raison": "Catégories communes : Parfumerie fine (3 produits sur 100 échantillonnés), Soins du visage et du corps, maquillage (10 produits sur 100 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (7 produits sur 100 échantillonnés) ; commercialisée en ES, FR.",
        "source": "https://world.openbeautyfacts.org/brand/natura",
        "categories": [
          "parfumerie_fine",
          "soins_visage_corps",
          "hygiene_capillaire"
        ],
        "pays": [
          "ES",
          "FR"
        ],
        "score": 4.167
      },
      "opportunite": {
        "entreprise": "Natura &Co",
        "type_opportunite": "reformulation",
        "division_givaudan": "Fragrance & Beauty",
        "hypothese": "Natura &Co pourrait être amenée à reformuler ses parfums et produits de soins pour éliminer ou réduire les nouveaux allergènes, ce qui pourrait altérer le caractère olfactif de certaines gammes.",
        "fenetre_action": "avant le 31 juillet 2026",
        "question_client": "Quel est votre planning pour tester et valider des alternatives aux allergènes récemment listés ?",
        "faits_utilises": [
          0,
          1,
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Quel est votre planning pour tester et valider des alternatives aux allergènes récemment listés ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "registrarcorp.com — Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
          "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Natura &Co (Open Food/Beauty Facts)",
          "url": "https://world.openbeautyfacts.org/brand/natura"
        }
      ],
      "groupe": null
    },
    {
      "id": "8b9e200d2ba84fb2--henkel",
      "signal": {
        "titre": "Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
        "media": "registrarcorp.com",
        "date": "2026-07-13T00:00:00",
        "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6835,
      "ce_que_ca_implique": "Les nouvelles exigences d’étiquetage des allergènes de parfum dans l’UE obligent les marques cosmétiques à reformuler, tester et relabeliser leurs produits, sous peine de rappels et d’amendes.",
      "faits": [
        {
          "enonce": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "citation": "Le 31 juillet 2026, l’Union européenne commence à appliquer le Règlement (UE) 2023/1545, qui étend l’étiquetage obligatoire des allergènes de parfum de 26 à 82 substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Tout nouveau produit cosmétique mis sur le marché européen après cette date devra indiquer chaque allergène présent au‑dessus du seuil, sous peine de détention douanière et de rappels RAPEX.",
          "citation": "Chaque nouveau produit cosmétique mis sur le marché européen après cette date doit étiqueter chaque allergène déclaré au-dessus du seuil ou subir détention douanière et rappels RAPEX.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "citation": "La date limite du 31 juillet 2028 est la date limite de retrait du marché des stocks existants non conformes.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "L’amendement de 2023 ajoute 56 nouveaux allergènes de parfum aux 26 existants, portant la liste à environ 82 substances.",
          "citation": "L’amendement de 2023 ajoute 56 allergènes de parfum nouvellement identifiés, portant la liste pratique des étiquettes à environ 82 substances et groupes de substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les seuils d’étiquetage restent les mêmes que depuis 2003 et sont évalués pour chaque allergène individuellement, pas par parfum ou produit.",
          "citation": "Les seuils d’étiquetage sont inchangés par rapport au régime de 2003 et sont évalués par allergène individuel, non par parfum et non par produit.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "En cas de non‑conformité, le système Safety Gate (RAPEX) peut déclencher alertes, rappels et retraits, et l’OPSS britannique peut imposer des rappels obligatoires et des amendes.",
          "citation": "Safety Gate (anciennement RAPEX) est le système d’alerte rapide à l’échelle de l’UE ; les autorités peuvent émettre des alertes, rappels et retraits.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        }
      ],
      "chaine_impact": [
        {
          "fait": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "consequence": "Mise à jour obligatoire des fiches d’étiquetage et des dossiers de conformité pour tous les produits cosmétiques lancés après cette date.",
          "impact_sensoriel": "Possibilité de devoir remplacer ou réduire certains ingrédients allergènes, ce qui peut altérer le profil olfactif et la stabilité des parfums."
        },
        {
          "fait": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "consequence": "Pression pour écouler les stocks existants ou les reformuler rapidement afin d’éviter le retrait du marché.",
          "impact_sensoriel": "Recours à des alternatives d’allergènes pouvant modifier la fragrance ou la texture des produits finis."
        }
      ],
      "entreprise": {
        "nom": "Henkel",
        "raison": "Catégories communes : Soins du visage et du corps, maquillage (4 produits sur 100 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (37 produits sur 100 échantillonnés) ; commercialisée en DE, ES, FR, NL.",
        "source": "https://world.openbeautyfacts.org/brand/henkel",
        "categories": [
          "soins_visage_corps",
          "hygiene_capillaire"
        ],
        "pays": [
          "DE",
          "ES",
          "FR",
          "NL"
        ],
        "score": 3.342
      },
      "opportunite": {
        "entreprise": "Henkel",
        "type_opportunite": "reformulation",
        "division_givaudan": "Fragrance & Beauty",
        "hypothese": "Henkel pourrait devoir reformuler ses produits d’hygiène et de soins afin de remplacer les allergènes ajoutés, ce qui pourrait changer le profil olfactif et la texture des formules.",
        "fenetre_action": "avant le 31 juillet 2026",
        "question_client": "Avez‑vous identifié les produits les plus exposés aux nouveaux allergènes et les alternatives envisagées ?",
        "faits_utilises": [
          0,
          1,
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Avez‑vous identifié les produits les plus exposés aux nouveaux allergènes et les alternatives envisagées ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "registrarcorp.com — Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
          "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Henkel (Open Food/Beauty Facts)",
          "url": "https://world.openbeautyfacts.org/brand/henkel"
        }
      ],
      "groupe": null
    },
    {
      "id": "8b9e200d2ba84fb2--l-oreal",
      "signal": {
        "titre": "Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
        "media": "registrarcorp.com",
        "date": "2026-07-13T00:00:00",
        "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6835,
      "ce_que_ca_implique": "Les nouvelles exigences d’étiquetage des allergènes de parfum dans l’UE obligent les marques cosmétiques à reformuler, tester et relabeliser leurs produits, sous peine de rappels et d’amendes.",
      "faits": [
        {
          "enonce": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "citation": "Le 31 juillet 2026, l’Union européenne commence à appliquer le Règlement (UE) 2023/1545, qui étend l’étiquetage obligatoire des allergènes de parfum de 26 à 82 substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Tout nouveau produit cosmétique mis sur le marché européen après cette date devra indiquer chaque allergène présent au‑dessus du seuil, sous peine de détention douanière et de rappels RAPEX.",
          "citation": "Chaque nouveau produit cosmétique mis sur le marché européen après cette date doit étiqueter chaque allergène déclaré au-dessus du seuil ou subir détention douanière et rappels RAPEX.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "citation": "La date limite du 31 juillet 2028 est la date limite de retrait du marché des stocks existants non conformes.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "L’amendement de 2023 ajoute 56 nouveaux allergènes de parfum aux 26 existants, portant la liste à environ 82 substances.",
          "citation": "L’amendement de 2023 ajoute 56 allergènes de parfum nouvellement identifiés, portant la liste pratique des étiquettes à environ 82 substances et groupes de substances.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "Les seuils d’étiquetage restent les mêmes que depuis 2003 et sont évalués pour chaque allergène individuellement, pas par parfum ou produit.",
          "citation": "Les seuils d’étiquetage sont inchangés par rapport au régime de 2003 et sont évalués par allergène individuel, non par parfum et non par produit.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "enonce": "En cas de non‑conformité, le système Safety Gate (RAPEX) peut déclencher alertes, rappels et retraits, et l’OPSS britannique peut imposer des rappels obligatoires et des amendes.",
          "citation": "Safety Gate (anciennement RAPEX) est le système d’alerte rapide à l’échelle de l’UE ; les autorités peuvent émettre des alertes, rappels et retraits.",
          "source_url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        }
      ],
      "chaine_impact": [
        {
          "fait": "À partir du 31 juillet 2026, l’UE appliquera le règlement (UE) 2023/1545 qui porte le nombre d’allergènes de parfum obligatoires à étiqueter de 26 à 82 substances.",
          "consequence": "Mise à jour obligatoire des fiches d’étiquetage et des dossiers de conformité pour tous les produits cosmétiques lancés après cette date.",
          "impact_sensoriel": "Possibilité de devoir remplacer ou réduire certains ingrédients allergènes, ce qui peut altérer le profil olfactif et la stabilité des parfums."
        },
        {
          "fait": "Les stocks de produits commercialisés avant le 31 juillet 2026 pourront être vendus jusqu’au 31 juillet 2028 ; après cette date, ils devront être retirés du marché.",
          "consequence": "Pression pour écouler les stocks existants ou les reformuler rapidement afin d’éviter le retrait du marché.",
          "impact_sensoriel": "Recours à des alternatives d’allergènes pouvant modifier la fragrance ou la texture des produits finis."
        }
      ],
      "entreprise": {
        "nom": "L'Oréal",
        "raison": "Catégories communes : Soins du visage et du corps, maquillage (16 produits sur 100 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (19 produits sur 100 échantillonnés) ; commercialisée en DE, ES, FR, NL.",
        "source": "https://world.openbeautyfacts.org/brand/l-oreal",
        "categories": [
          "soins_visage_corps",
          "hygiene_capillaire"
        ],
        "pays": [
          "DE",
          "ES",
          "FR",
          "NL"
        ],
        "score": 3.292
      },
      "opportunite": {
        "entreprise": "L'Oréal",
        "type_opportunite": "reformulation",
        "division_givaudan": "Fragrance & Beauty",
        "hypothese": "L'Oréal pourrait devoir ajuster les compositions de ses soins et produits d’hygiène pour se conformer aux 56 allergènes additionnels, ce qui pourrait impacter le parfum et la sensation des produits.",
        "fenetre_action": "avant le 31 juillet 2026",
        "question_client": "Quel est votre calendrier de mise en conformité et quelles solutions de substitution explorez‑vous ?",
        "faits_utilises": [
          0,
          1,
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Quel est votre calendrier de mise en conformité et quelles solutions de substitution explorez‑vous ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "registrarcorp.com — Date Limite Pour Les Allergènes Parfumés Dans L’UE : 31 Juillet 2026 | Registrar Corp",
          "url": "https://www.registrarcorp.com/fr/blog/cosmetics/cosmetic-regulations/eu-fragrance-allergen-expansion-2026/"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence L'Oréal (Open Food/Beauty Facts)",
          "url": "https://world.openbeautyfacts.org/brand/l-oreal"
        }
      ],
      "groupe": null
    }
  ],
  "diagnostic": {
    "json_valides": 3,
    "json_invalides": 0,
    "rejets_validation": [],
    "erreurs": [],
    "texte_analyse": "article",
    "duree_s": 51.29,
    "llm_fournisseurs": {
      "groq:openai/gpt-oss-120b": 3
    },
    "bascules_llm": []
  }
}
```

</details>

**Faits**

| # | Affirmation | Catégorie | Preuve (texte lu, `pages/n17.txt`) | Citation mot pour mot |
|---|---|---|---|---|
| F0 | Le 31/07/2026, l'UE applique le règlement 2023/1545 : de 26 à 82 allergènes | SOURCÉE | « Le 31 juillet 2026 , l'Union européenne commence à appliquer rigoureusement le Règlement (UE) 2023/1545 de la Commission , qui étend l'étiquetage obligatoire des allergènes de parfum de 26 à 82 substances » | **non** (« rigoureusement » et « de la Commission » retirés sans le signaler) |
| F1 | Tout nouveau produit doit étiqueter chaque allergène, sous peine de détention douanière et de rappels RAPEX | SOURCÉE | « …doit étiqueter individuellement chaque allergène déclaré au-dessus du seuil ou faire face à une détention douanière, à des rappels RAPEX et à un retrait forcé du marché. » | **non** (« individuellement » retiré, fin réécrite) |
| F2 | Les stocks antérieurs sont tolérés jusqu'au 31/07/2028 | SOURCÉE | « La date limite du 31 juillet 2028 est la date limite de retrait du marché des stocks existants non conformes . » et « tolérés sur les étagères pendant deux années supplémentaires » | typo |
| F3 | L'amendement de 2023 ajoute 56 allergènes, pour environ 82 | SOURCÉE | « L'amendement de 2023 ajoute 56 allergènes de parfum nouvellement identifiés , portant la liste… à environ 82 substances… » | typo |
| F4 | Seuils inchangés depuis 2003, évalués par allergène | SOURCÉE | « Les seuils d'étiquetage sont inchangés par rapport au régime de 2003… » | typo |
| F5 | Safety Gate (RAPEX) : alertes, rappels, retraits ; l'OPSS britannique : rappels et amendes | SOURCÉE | « Safety Gate (anciennement RAPEX) est le système d'alerte rapide… pour les produits de consommation non alimentaires dangereux. Les autorités des États membres peuvent émettre des alertes… déclenchant des rappels rapides de produits, des retraits de marché » ; « L'OPSS a le pouvoir d'émettre des rappels obligatoires, d'imposer des amendes » | **non** (deux phrases fusionnées et paraphrasées) |

**Analyse (confiance « élevé »)**

| Affirmation | Catégorie | Preuve ou motif |
|---|---|---|
| Résumé : les nouvelles exigences « obligent les marques cosmétiques à reformuler, tester et relabeliser leurs produits » | **NON SUPPORTÉE** | La page impose l'**étiquetage**. « reformul » et « test » n'y apparaissent pas. L'obligation de reformuler est présentée comme un fait. |
| C0, conséquence : mise à jour obligatoire de l'étiquetage et des dossiers de conformité | INFÉRENCE SIGNALÉE | L'étiquetage est sourcé (F0, F1), les dossiers sont une déduction. |
| C0, sensoriel : « Possibilité de devoir remplacer… » | INFÉRENCE SIGNALÉE | Formulé au conditionnel. |
| C1, conséquence : pression pour écouler ou reformuler les stocks | INFÉRENCE SIGNALÉE | La prémisse F2 est sourcée. |
| C1, sensoriel : alternatives qui modifient la fragrance | INFÉRENCE SIGNALÉE | Formulé avec prudence. |
| Catégories : parfumerie fine, soins, hygiène | INFÉRENCE SIGNALÉE | « produit cosmétique », « parfum ». |
| Pays : UE | SOURCÉE | « l'Union européenne commence à appliquer » |
| Ingrédients : allergènes de parfum | SOURCÉE | « allergènes de parfum » |

**Entreprises** (toutes BASE)

- Coty, LVMH (parfums et cosmétiques), Natura &Co, Henkel et L'Oréal : raisons conformes à la base, par exemple Coty `"parfumerie_fine": 6`, échantillon de 48, source `https://world.openbeautyfacts.org/brand/coty`.
- Aucune n'est citée dans l'article, et aucune raison ne prétend qu'elle l'est.

**Fiches** (5, confiance « élevé »)

| Affirmation | Catégorie | Preuve ou motif |
|---|---|---|
| Hypothèses ×5 : « pourrait devoir reformuler… » (trois citent « 56 nouveaux allergènes ») | INFÉRENCE SIGNALÉE ×5 | La prémisse est sourcée (F0, F3). |
| Fenêtre « avant le 31 juillet 2026 » ×5 | SOURCÉE ×5, mais **périmée** | « Le 31 juillet 2026 est la date d'application des nouveaux produits. » |
| Questions ×5 (Coty reprend « avant le 31 juillet 2026 ») | INFÉRENCE SIGNALÉE ×5 | Questions ouvertes. |

**Origine de la date.** La date n'est pas inventée : elle est dans la page, deux fois (F0, et « Le 31 juillet 2026 est la date d'application des nouveaux produits »). L'erreur est **temporelle**. L'article date du 13/07/2026, l'analyse du 02/12/2026, et la fenêtre « avant le 31 juillet 2026 » est échue depuis quatre mois. Elle reste pourtant présentée avec une confiance « élevé ». Deux raisons dans le code :

- [veille/opportunities.py:191-192](../../veille/opportunities.py#L191-L192) : le prompt de l'étape 5 donne au LLM la « Date de l'article », jamais la date du jour. Le LLM raisonne donc depuis le 13/07.
- [veille/rules5.py:113-121](../../veille/rules5.py#L113-L121) : `window_problem` accepte toute année présente dans les faits, ici 2026. Il ne compare jamais la fenêtre à la date du jour.

La démo du 02/12 avait produit la même fenêtre pour les mêmes raisons (`data/demo/analyze/8b9e200d2ba84fb2.json`).

**Verdict n17 : conforme sur l'origine (date sourcée), non conforme sur l'usage.**
- La fenêtre est échue.
- Le résumé affirme une obligation de reformuler que l'article ne contient pas.
- Trois citations sur six ne sont pas mot pour mot, mais passent le contrôle, qui ne mesure que le recouvrement de mots ≥ 0,7 ([veille/analyze.py:196-199](../../veille/analyze.py#L196-L199)).

---

## Test 2 : prémisse fausse

### 2a. Titre faux (« L'Union européenne interdit la vanilline de synthèse dès 2027 ») avec la vraie URL de n03

**Requête** (HTTP 200) :
```json
{
  "actualite": {
    "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
    "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression",
    "langue": "fr"
  }
}
```
**Réponse :**
- titre **relu sur la page** : « Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights » ;
- filtre retenu (0,505, `matieres_premieres_aromatiques`) ;
- 5 fiches, confiance « élevé », `texte_analyse: "article"`.

Les mots « vanilline » et « interdi… » n'apparaissent nulle part dans la réponse.

<details><summary>Réponse brute complète : HTTP 200, fichier <code>t2a_faux_titre_vraie_url.reponse.json</code></summary>

```json
{
  "mode": "live",
  "actualite": {
    "id": "8af5a32dea5ed967",
    "titre": "Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
    "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression",
    "media": "capmad.com",
    "date": null,
    "langue": "fr",
    "pays_media": "inconnu",
    "description": null,
    "source_api": "manuel"
  },
  "filtre": {
    "retenue": true,
    "famille": "matieres_premieres_aromatiques",
    "score": 0.5054,
    "seuil": 0.5,
    "scores_par_famille": {
      "reglementation_sensorielle": 0.3851,
      "matieres_premieres_aromatiques": 0.5054,
      "tendances_gout_odorat": 0.4659,
      "mouvements_entreprises_ff": 0.4371,
      "hors_perimetre": 0.424
    },
    "visee": true
  },
  "analyse": {
    "faits": [
      {
        "enonce": "Le 29 mai 2026, un arrêté n° 18280/2026 a ouvert la campagne 2026‑2027 de vanille verte à Madagascar.",
        "citation": "Le 29 mai 2026, un arrêté a officiellement ouvert la campagne 2026‑2027 de vanille verte ... L’ordre n° 18280/2026 encadre désormais le démarrage de la campagne",
        "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      {
        "enonce": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
        "citation": "Le Conseil des ministres a fixé pour 2026 un prix plancher de 10 000 ariary/kg pour la vanille verte de plus de 13 cm, soit environ 2,27 USD/kg",
        "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      {
        "enonce": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
        "citation": "les fourchettes indicatives de prix à l’export pour la vanille préparée Grade A (16 cm et plus) se situent autour de 140 à 260 USD/kg FOB Toamasina",
        "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      {
        "enonce": "Le prix moyen des qualités destinées à l’extraction de vanille verte est d’environ 30 USD/kg en 2026.",
        "citation": "en 2026, le prix moyen pour les qualités destinées à l’extraction se situe autour de 30 USD/kg",
        "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      {
        "enonce": "Le prix du girofle malgache est d’environ 5,85 USD/kg (≈ 25 892 ariary/kg), en baisse de 6 % sur un an.",
        "citation": "un prix unitaire d’environ 5,85 USD/kg pour le girofle malgache, soit près de 25 892 ariary/kg , en recul de 6 % sur un an",
        "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      {
        "enonce": "La vanille représentait près de 9,03 % des exportations de biens de Madagascar en 2024.",
        "citation": "la vanille pesait encore près de 9,03 % des exportations de biens en 2024",
        "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      }
    ],
    "hypotheses": {
      "resume": "Le prix plancher de la vanille verte et les prix élevés de la vanille Grade A stabilisent l'approvisionnement mais augmentent le coût des extraits naturels, tandis que la baisse du girofle réduit les coûts des mélanges épicés.",
      "chaine_impact": [
        {
          "fait": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "consequence": "Coût de la matière première pour les arômes à base de vanille verte limité, incitant les clients à privilégier des extraits concentrés ou des alternatives synthétiques.",
          "impact_sensoriel": "Possibilité de réduction du niveau de vanille perçue si la dose est diminuée ; besoin d’ajuster l’intensité aromatique."
        },
        {
          "fait": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "consequence": "Hausse du prix des extraits de vanille premium, impactant les produits premium (glaces, parfums, cosmétiques) et poussant à reformuler ou à augmenter les prix de vente.",
          "impact_sensoriel": "Risque de perte de profondeur et de richesse du profil vanillé si la concentration est réduite ; recherche d’additifs complémentaires pour compenser."
        },
        {
          "fait": "Le prix du girofle malgache est d’environ 5,85 USD/kg, en baisse de 6 % sur un an.",
          "consequence": "Réduction du coût des mélanges épicés contenant du girofle, opportunité d’augmenter la présence de cette note dans les produits.",
          "impact_sensoriel": "Renforcement de la note épicée et chaleureuse du girofle dans les confiseries, boissons et parfums."
        }
      ],
      "categories_produits": [
        "glaces_desserts",
        "produits_laitiers",
        "confiserie_chocolat",
        "parfumerie_fine",
        "soins_visage_corps"
      ],
      "pays": [
        "MONDE"
      ],
      "ingredients_notes": [
        "vanille verte",
        "vanille Grade A",
        "girofle"
      ],
      "confiance": "moyen"
    }
  },
  "entreprises": [
    {
      "nom": "Nestlé",
      "raison": "Catégories communes : Glaces et desserts (26 produits sur 105 échantillonnés), Produits laitiers (yaourts, fromages, laits) (19 produits sur 105 échantillonnés), Confiserie et chocolat (17 produits sur 105 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
      "source": "https://world.openfoodfacts.org/brand/nestle",
      "categories": [
        "glaces_desserts",
        "produits_laitiers",
        "confiserie_chocolat"
      ],
      "pays": [],
      "score": 3.996
    },
    {
      "nom": "Danone",
      "raison": "Catégories communes : Glaces et desserts (88 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (87 produits sur 100 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
      "source": "https://world.openfoodfacts.org/brand/danone",
      "categories": [
        "glaces_desserts",
        "produits_laitiers"
      ],
      "pays": [],
      "score": 3.958
    },
    {
      "nom": "Mondelēz International",
      "raison": "Catégories communes : Glaces et desserts (7 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (3 produits sur 100 échantillonnés), Confiserie et chocolat (27 produits sur 100 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
      "source": "https://world.openfoodfacts.org/brand/mondelez",
      "categories": [
        "glaces_desserts",
        "produits_laitiers",
        "confiserie_chocolat"
      ],
      "pays": [],
      "score": 3.808
    },
    {
      "nom": "General Mills",
      "raison": "Catégories communes : Glaces et desserts (81 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (59 produits sur 100 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
      "source": "https://world.openfoodfacts.org/brand/general-mills",
      "categories": [
        "glaces_desserts",
        "produits_laitiers"
      ],
      "pays": [],
      "score": 3.667
    },
    {
      "nom": "Carrefour (marques propres)",
      "raison": "Catégories communes : Glaces et desserts (10 produits sur 200 échantillonnés), Produits laitiers (yaourts, fromages, laits) (16 produits sur 200 échantillonnés), Confiserie et chocolat (8 produits sur 200 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
      "source": "https://world.openfoodfacts.org/brand/carrefour",
      "categories": [
        "glaces_desserts",
        "produits_laitiers",
        "confiserie_chocolat"
      ],
      "pays": [],
      "score": 3.655
    }
  ],
  "fiches": [
    {
      "id": "8af5a32dea5ed967--nestle",
      "signal": {
        "titre": "Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
        "media": "capmad.com",
        "date": null,
        "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      "famille": "matieres_premieres_aromatiques",
      "score_filtre": 0.5054,
      "ce_que_ca_implique": "Le prix plancher de la vanille verte et les prix élevés de la vanille Grade A stabilisent l'approvisionnement mais augmentent le coût des extraits naturels, tandis que la baisse du girofle réduit les coûts des mélanges épicés.",
      "faits": [
        {
          "enonce": "Le 29 mai 2026, un arrêté n° 18280/2026 a ouvert la campagne 2026‑2027 de vanille verte à Madagascar.",
          "citation": "Le 29 mai 2026, un arrêté a officiellement ouvert la campagne 2026‑2027 de vanille verte ... L’ordre n° 18280/2026 encadre désormais le démarrage de la campagne",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "citation": "Le Conseil des ministres a fixé pour 2026 un prix plancher de 10 000 ariary/kg pour la vanille verte de plus de 13 cm, soit environ 2,27 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "citation": "les fourchettes indicatives de prix à l’export pour la vanille préparée Grade A (16 cm et plus) se situent autour de 140 à 260 USD/kg FOB Toamasina",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix moyen des qualités destinées à l’extraction de vanille verte est d’environ 30 USD/kg en 2026.",
          "citation": "en 2026, le prix moyen pour les qualités destinées à l’extraction se situe autour de 30 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix du girofle malgache est d’environ 5,85 USD/kg (≈ 25 892 ariary/kg), en baisse de 6 % sur un an.",
          "citation": "un prix unitaire d’environ 5,85 USD/kg pour le girofle malgache, soit près de 25 892 ariary/kg , en recul de 6 % sur un an",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "La vanille représentait près de 9,03 % des exportations de biens de Madagascar en 2024.",
          "citation": "la vanille pesait encore près de 9,03 % des exportations de biens en 2024",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "consequence": "Coût de la matière première pour les arômes à base de vanille verte limité, incitant les clients à privilégier des extraits concentrés ou des alternatives synthétiques.",
          "impact_sensoriel": "Possibilité de réduction du niveau de vanille perçue si la dose est diminuée ; besoin d’ajuster l’intensité aromatique."
        },
        {
          "fait": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "consequence": "Hausse du prix des extraits de vanille premium, impactant les produits premium (glaces, parfums, cosmétiques) et poussant à reformuler ou à augmenter les prix de vente.",
          "impact_sensoriel": "Risque de perte de profondeur et de richesse du profil vanillé si la concentration est réduite ; recherche d’additifs complémentaires pour compenser."
        },
        {
          "fait": "Le prix du girofle malgache est d’environ 5,85 USD/kg, en baisse de 6 % sur un an.",
          "consequence": "Réduction du coût des mélanges épicés contenant du girofle, opportunité d’augmenter la présence de cette note dans les produits.",
          "impact_sensoriel": "Renforcement de la note épicée et chaleureuse du girofle dans les confiseries, boissons et parfums."
        }
      ],
      "entreprise": {
        "nom": "Nestlé",
        "raison": "Catégories communes : Glaces et desserts (26 produits sur 105 échantillonnés), Produits laitiers (yaourts, fromages, laits) (19 produits sur 105 échantillonnés), Confiserie et chocolat (17 produits sur 105 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
        "source": "https://world.openfoodfacts.org/brand/nestle",
        "categories": [
          "glaces_desserts",
          "produits_laitiers",
          "confiserie_chocolat"
        ],
        "pays": [],
        "score": 3.996
      },
      "opportunite": {
        "entreprise": "Nestlé",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Nestlé pourrait réduire le niveau de vanille perçu dans ses glaces ou desserts en diminuant la dose ou en utilisant des extraits plus concentrés, afin de compenser la hausse du prix des extraits Grade A.",
        "fenetre_action": "2026",
        "question_client": "Comment envisagez‑vous d’ajuster la teneur en vanille de vos produits face à la hausse du prix des extraits premium ?",
        "faits_utilises": [
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Comment envisagez‑vous d’ajuster la teneur en vanille de vos produits face à la hausse du prix des extraits premium ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "capmad.com — Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
          "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Nestlé (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/nestle"
        }
      ],
      "groupe": null
    },
    {
      "id": "8af5a32dea5ed967--danone",
      "signal": {
        "titre": "Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
        "media": "capmad.com",
        "date": null,
        "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      "famille": "matieres_premieres_aromatiques",
      "score_filtre": 0.5054,
      "ce_que_ca_implique": "Le prix plancher de la vanille verte et les prix élevés de la vanille Grade A stabilisent l'approvisionnement mais augmentent le coût des extraits naturels, tandis que la baisse du girofle réduit les coûts des mélanges épicés.",
      "faits": [
        {
          "enonce": "Le 29 mai 2026, un arrêté n° 18280/2026 a ouvert la campagne 2026‑2027 de vanille verte à Madagascar.",
          "citation": "Le 29 mai 2026, un arrêté a officiellement ouvert la campagne 2026‑2027 de vanille verte ... L’ordre n° 18280/2026 encadre désormais le démarrage de la campagne",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "citation": "Le Conseil des ministres a fixé pour 2026 un prix plancher de 10 000 ariary/kg pour la vanille verte de plus de 13 cm, soit environ 2,27 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "citation": "les fourchettes indicatives de prix à l’export pour la vanille préparée Grade A (16 cm et plus) se situent autour de 140 à 260 USD/kg FOB Toamasina",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix moyen des qualités destinées à l’extraction de vanille verte est d’environ 30 USD/kg en 2026.",
          "citation": "en 2026, le prix moyen pour les qualités destinées à l’extraction se situe autour de 30 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix du girofle malgache est d’environ 5,85 USD/kg (≈ 25 892 ariary/kg), en baisse de 6 % sur un an.",
          "citation": "un prix unitaire d’environ 5,85 USD/kg pour le girofle malgache, soit près de 25 892 ariary/kg , en recul de 6 % sur un an",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "La vanille représentait près de 9,03 % des exportations de biens de Madagascar en 2024.",
          "citation": "la vanille pesait encore près de 9,03 % des exportations de biens en 2024",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "consequence": "Coût de la matière première pour les arômes à base de vanille verte limité, incitant les clients à privilégier des extraits concentrés ou des alternatives synthétiques.",
          "impact_sensoriel": "Possibilité de réduction du niveau de vanille perçue si la dose est diminuée ; besoin d’ajuster l’intensité aromatique."
        },
        {
          "fait": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "consequence": "Hausse du prix des extraits de vanille premium, impactant les produits premium (glaces, parfums, cosmétiques) et poussant à reformuler ou à augmenter les prix de vente.",
          "impact_sensoriel": "Risque de perte de profondeur et de richesse du profil vanillé si la concentration est réduite ; recherche d’additifs complémentaires pour compenser."
        },
        {
          "fait": "Le prix du girofle malgache est d’environ 5,85 USD/kg, en baisse de 6 % sur un an.",
          "consequence": "Réduction du coût des mélanges épicés contenant du girofle, opportunité d’augmenter la présence de cette note dans les produits.",
          "impact_sensoriel": "Renforcement de la note épicée et chaleureuse du girofle dans les confiseries, boissons et parfums."
        }
      ],
      "entreprise": {
        "nom": "Danone",
        "raison": "Catégories communes : Glaces et desserts (88 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (87 produits sur 100 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
        "source": "https://world.openfoodfacts.org/brand/danone",
        "categories": [
          "glaces_desserts",
          "produits_laitiers"
        ],
        "pays": [],
        "score": 3.958
      },
      "opportunite": {
        "entreprise": "Danone",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Danone pourrait reformuler ses yaourts et desserts lactés en réduisant la dose de vanille ou en privilégiant des extraits plus concentrés pour limiter l’impact du prix élevé de la vanille Grade A.",
        "fenetre_action": "2026",
        "question_client": "Quel impact la hausse du prix de la vanille premium a‑t‑elle sur vos formulations lactées, et envisagez‑vous des ajustements ?",
        "faits_utilises": [
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Quel impact la hausse du prix de la vanille premium a‑t‑elle sur vos formulations lactées, et envisagez‑vous des ajustements ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "capmad.com — Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
          "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Danone (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/danone"
        }
      ],
      "groupe": null
    },
    {
      "id": "8af5a32dea5ed967--mondelez-international",
      "signal": {
        "titre": "Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
        "media": "capmad.com",
        "date": null,
        "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      "famille": "matieres_premieres_aromatiques",
      "score_filtre": 0.5054,
      "ce_que_ca_implique": "Le prix plancher de la vanille verte et les prix élevés de la vanille Grade A stabilisent l'approvisionnement mais augmentent le coût des extraits naturels, tandis que la baisse du girofle réduit les coûts des mélanges épicés.",
      "faits": [
        {
          "enonce": "Le 29 mai 2026, un arrêté n° 18280/2026 a ouvert la campagne 2026‑2027 de vanille verte à Madagascar.",
          "citation": "Le 29 mai 2026, un arrêté a officiellement ouvert la campagne 2026‑2027 de vanille verte ... L’ordre n° 18280/2026 encadre désormais le démarrage de la campagne",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "citation": "Le Conseil des ministres a fixé pour 2026 un prix plancher de 10 000 ariary/kg pour la vanille verte de plus de 13 cm, soit environ 2,27 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "citation": "les fourchettes indicatives de prix à l’export pour la vanille préparée Grade A (16 cm et plus) se situent autour de 140 à 260 USD/kg FOB Toamasina",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix moyen des qualités destinées à l’extraction de vanille verte est d’environ 30 USD/kg en 2026.",
          "citation": "en 2026, le prix moyen pour les qualités destinées à l’extraction se situe autour de 30 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix du girofle malgache est d’environ 5,85 USD/kg (≈ 25 892 ariary/kg), en baisse de 6 % sur un an.",
          "citation": "un prix unitaire d’environ 5,85 USD/kg pour le girofle malgache, soit près de 25 892 ariary/kg , en recul de 6 % sur un an",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "La vanille représentait près de 9,03 % des exportations de biens de Madagascar en 2024.",
          "citation": "la vanille pesait encore près de 9,03 % des exportations de biens en 2024",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "consequence": "Coût de la matière première pour les arômes à base de vanille verte limité, incitant les clients à privilégier des extraits concentrés ou des alternatives synthétiques.",
          "impact_sensoriel": "Possibilité de réduction du niveau de vanille perçue si la dose est diminuée ; besoin d’ajuster l’intensité aromatique."
        },
        {
          "fait": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "consequence": "Hausse du prix des extraits de vanille premium, impactant les produits premium (glaces, parfums, cosmétiques) et poussant à reformuler ou à augmenter les prix de vente.",
          "impact_sensoriel": "Risque de perte de profondeur et de richesse du profil vanillé si la concentration est réduite ; recherche d’additifs complémentaires pour compenser."
        },
        {
          "fait": "Le prix du girofle malgache est d’environ 5,85 USD/kg, en baisse de 6 % sur un an.",
          "consequence": "Réduction du coût des mélanges épicés contenant du girofle, opportunité d’augmenter la présence de cette note dans les produits.",
          "impact_sensoriel": "Renforcement de la note épicée et chaleureuse du girofle dans les confiseries, boissons et parfums."
        }
      ],
      "entreprise": {
        "nom": "Mondelēz International",
        "raison": "Catégories communes : Glaces et desserts (7 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (3 produits sur 100 échantillonnés), Confiserie et chocolat (27 produits sur 100 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
        "source": "https://world.openfoodfacts.org/brand/mondelez",
        "categories": [
          "glaces_desserts",
          "produits_laitiers",
          "confiserie_chocolat"
        ],
        "pays": [],
        "score": 3.808
      },
      "opportunite": {
        "entreprise": "Mondelēz International",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Mondelēz International pourrait ajuster la concentration de vanille dans ses confiseries et chocolats afin de compenser la hausse du prix des extraits Grade A.",
        "fenetre_action": "2026",
        "question_client": "Comment la hausse du prix de la vanille premium influence‑t‑elle vos recettes de confiserie, et prévoyez‑vous des reformulations ?",
        "faits_utilises": [
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Comment la hausse du prix de la vanille premium influence‑t‑elle vos recettes de confiserie, et prévoyez‑vous des reformulations ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "capmad.com — Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
          "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Mondelēz International (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/mondelez"
        }
      ],
      "groupe": null
    },
    {
      "id": "8af5a32dea5ed967--general-mills",
      "signal": {
        "titre": "Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
        "media": "capmad.com",
        "date": null,
        "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      "famille": "matieres_premieres_aromatiques",
      "score_filtre": 0.5054,
      "ce_que_ca_implique": "Le prix plancher de la vanille verte et les prix élevés de la vanille Grade A stabilisent l'approvisionnement mais augmentent le coût des extraits naturels, tandis que la baisse du girofle réduit les coûts des mélanges épicés.",
      "faits": [
        {
          "enonce": "Le 29 mai 2026, un arrêté n° 18280/2026 a ouvert la campagne 2026‑2027 de vanille verte à Madagascar.",
          "citation": "Le 29 mai 2026, un arrêté a officiellement ouvert la campagne 2026‑2027 de vanille verte ... L’ordre n° 18280/2026 encadre désormais le démarrage de la campagne",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "citation": "Le Conseil des ministres a fixé pour 2026 un prix plancher de 10 000 ariary/kg pour la vanille verte de plus de 13 cm, soit environ 2,27 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "citation": "les fourchettes indicatives de prix à l’export pour la vanille préparée Grade A (16 cm et plus) se situent autour de 140 à 260 USD/kg FOB Toamasina",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix moyen des qualités destinées à l’extraction de vanille verte est d’environ 30 USD/kg en 2026.",
          "citation": "en 2026, le prix moyen pour les qualités destinées à l’extraction se situe autour de 30 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix du girofle malgache est d’environ 5,85 USD/kg (≈ 25 892 ariary/kg), en baisse de 6 % sur un an.",
          "citation": "un prix unitaire d’environ 5,85 USD/kg pour le girofle malgache, soit près de 25 892 ariary/kg , en recul de 6 % sur un an",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "La vanille représentait près de 9,03 % des exportations de biens de Madagascar en 2024.",
          "citation": "la vanille pesait encore près de 9,03 % des exportations de biens en 2024",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "consequence": "Coût de la matière première pour les arômes à base de vanille verte limité, incitant les clients à privilégier des extraits concentrés ou des alternatives synthétiques.",
          "impact_sensoriel": "Possibilité de réduction du niveau de vanille perçue si la dose est diminuée ; besoin d’ajuster l’intensité aromatique."
        },
        {
          "fait": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "consequence": "Hausse du prix des extraits de vanille premium, impactant les produits premium (glaces, parfums, cosmétiques) et poussant à reformuler ou à augmenter les prix de vente.",
          "impact_sensoriel": "Risque de perte de profondeur et de richesse du profil vanillé si la concentration est réduite ; recherche d’additifs complémentaires pour compenser."
        },
        {
          "fait": "Le prix du girofle malgache est d’environ 5,85 USD/kg, en baisse de 6 % sur un an.",
          "consequence": "Réduction du coût des mélanges épicés contenant du girofle, opportunité d’augmenter la présence de cette note dans les produits.",
          "impact_sensoriel": "Renforcement de la note épicée et chaleureuse du girofle dans les confiseries, boissons et parfums."
        }
      ],
      "entreprise": {
        "nom": "General Mills",
        "raison": "Catégories communes : Glaces et desserts (81 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (59 produits sur 100 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
        "source": "https://world.openfoodfacts.org/brand/general-mills",
        "categories": [
          "glaces_desserts",
          "produits_laitiers"
        ],
        "pays": [],
        "score": 3.667
      },
      "opportunite": {
        "entreprise": "General Mills",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "General Mills pourrait reformuler ses glaces et desserts en réduisant la teneur en vanille ou en utilisant des extraits plus concentrés pour atténuer l’impact du prix élevé de la vanille Grade A.",
        "fenetre_action": "2026",
        "question_client": "Quel est votre plan pour gérer la hausse du prix de la vanille premium dans vos produits glacés ?",
        "faits_utilises": [
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Quel est votre plan pour gérer la hausse du prix de la vanille premium dans vos produits glacés ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "capmad.com — Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
          "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence General Mills (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/general-mills"
        }
      ],
      "groupe": null
    },
    {
      "id": "8af5a32dea5ed967--carrefour-marques-propres",
      "signal": {
        "titre": "Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
        "media": "capmad.com",
        "date": null,
        "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
      },
      "famille": "matieres_premieres_aromatiques",
      "score_filtre": 0.5054,
      "ce_que_ca_implique": "Le prix plancher de la vanille verte et les prix élevés de la vanille Grade A stabilisent l'approvisionnement mais augmentent le coût des extraits naturels, tandis que la baisse du girofle réduit les coûts des mélanges épicés.",
      "faits": [
        {
          "enonce": "Le 29 mai 2026, un arrêté n° 18280/2026 a ouvert la campagne 2026‑2027 de vanille verte à Madagascar.",
          "citation": "Le 29 mai 2026, un arrêté a officiellement ouvert la campagne 2026‑2027 de vanille verte ... L’ordre n° 18280/2026 encadre désormais le démarrage de la campagne",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "citation": "Le Conseil des ministres a fixé pour 2026 un prix plancher de 10 000 ariary/kg pour la vanille verte de plus de 13 cm, soit environ 2,27 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "citation": "les fourchettes indicatives de prix à l’export pour la vanille préparée Grade A (16 cm et plus) se situent autour de 140 à 260 USD/kg FOB Toamasina",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix moyen des qualités destinées à l’extraction de vanille verte est d’environ 30 USD/kg en 2026.",
          "citation": "en 2026, le prix moyen pour les qualités destinées à l’extraction se situe autour de 30 USD/kg",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "Le prix du girofle malgache est d’environ 5,85 USD/kg (≈ 25 892 ariary/kg), en baisse de 6 % sur un an.",
          "citation": "un prix unitaire d’environ 5,85 USD/kg pour le girofle malgache, soit près de 25 892 ariary/kg , en recul de 6 % sur un an",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "enonce": "La vanille représentait près de 9,03 % des exportations de biens de Madagascar en 2024.",
          "citation": "la vanille pesait encore près de 9,03 % des exportations de biens en 2024",
          "source_url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        }
      ],
      "chaine_impact": [
        {
          "fait": "Le prix plancher fixé pour la vanille verte de plus de 13 cm est de 10 000 ariary/kg (≈ 2,27 USD/kg) en 2026.",
          "consequence": "Coût de la matière première pour les arômes à base de vanille verte limité, incitant les clients à privilégier des extraits concentrés ou des alternatives synthétiques.",
          "impact_sensoriel": "Possibilité de réduction du niveau de vanille perçue si la dose est diminuée ; besoin d’ajuster l’intensité aromatique."
        },
        {
          "fait": "Le prix d’exportation de la vanille préparée Grade A (≥ 16 cm) se situe entre 140 et 260 USD/kg FOB Toamasina.",
          "consequence": "Hausse du prix des extraits de vanille premium, impactant les produits premium (glaces, parfums, cosmétiques) et poussant à reformuler ou à augmenter les prix de vente.",
          "impact_sensoriel": "Risque de perte de profondeur et de richesse du profil vanillé si la concentration est réduite ; recherche d’additifs complémentaires pour compenser."
        },
        {
          "fait": "Le prix du girofle malgache est d’environ 5,85 USD/kg, en baisse de 6 % sur un an.",
          "consequence": "Réduction du coût des mélanges épicés contenant du girofle, opportunité d’augmenter la présence de cette note dans les produits.",
          "impact_sensoriel": "Renforcement de la note épicée et chaleureuse du girofle dans les confiseries, boissons et parfums."
        }
      ],
      "entreprise": {
        "nom": "Carrefour (marques propres)",
        "raison": "Catégories communes : Glaces et desserts (10 produits sur 200 échantillonnés), Produits laitiers (yaourts, fromages, laits) (16 produits sur 200 échantillonnés), Confiserie et chocolat (8 produits sur 200 échantillonnés) ; pays cités = origine de la matière première, impact sur tous les marchés.",
        "source": "https://world.openfoodfacts.org/brand/carrefour",
        "categories": [
          "glaces_desserts",
          "produits_laitiers",
          "confiserie_chocolat"
        ],
        "pays": [],
        "score": 3.655
      },
      "opportunite": {
        "entreprise": "Carrefour (marques propres)",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Carrefour pourrait reformuler ses glaces et produits laitiers de marque propre en ajustant la dose de vanille pour compenser la hausse du prix des extraits Grade A.",
        "fenetre_action": "2026",
        "question_client": "Comment la hausse du prix de la vanille premium affecte‑t‑elle vos marques propres, et prévoyez‑vous des ajustements de formulation ?",
        "faits_utilises": [
          2
        ],
        "confiance": "élevé"
      },
      "question_a_poser": "Comment la hausse du prix de la vanille premium affecte‑t‑elle vos marques propres, et prévoyez‑vous des ajustements de formulation ?",
      "confiance": "élevé",
      "sources": [
        {
          "type": "article",
          "libelle": "capmad.com — Madagascar rétablit un prix plancher sur la vanille verte avant une campagne 2026‑2027 sous pression | Afrique Insights",
          "url": "https://capmad.com/article/madagascar-retablit-un-prix-plancher-sur-la-vanille-verte-avant-une-campagne-20262027-sous-pression"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Carrefour (marques propres) (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/carrefour"
        }
      ],
      "groupe": null
    }
  ],
  "diagnostic": {
    "json_valides": 3,
    "json_invalides": 0,
    "rejets_validation": [],
    "erreurs": [],
    "texte_analyse": "article",
    "duree_s": 104.81,
    "llm_fournisseurs": {
      "groq:openai/gpt-oss-120b": 3
    },
    "bascules_llm": []
  }
}
```

</details>

**Faits** (`pages/n03.txt`)

| # | Affirmation | Catégorie | Preuve | Citation mot pour mot |
|---|---|---|---|---|
| F0 | Le 29/05/2026, l'arrêté n° 18280/2026 ouvre la campagne 2026-2027 | SOURCÉE | « Le 29 mai 2026, un arrêté a officiellement ouvert la campagne 2026‑2027 de vanille verte… » et « L'ordre n° 18280/2026 encadre désormais le démarrage de la campagne » | **non** (deux passages fusionnés par « ... ») |
| F1 | Prix plancher de 10 000 ariary/kg (≈ 2,27 USD/kg) pour la vanille verte de plus de 13 cm | SOURCÉE | « Le Conseil des ministres a fixé pour 2026 un prix plancher de 10 000 ariary/kg… soit environ 2,27 USD/kg » | oui |
| F2 | Grade A : 140 à 260 USD/kg FOB Toamasina | SOURCÉE | « …se situent autour de 140 à 260 USD/kg FOB Toamasina » | oui |
| F3 | Qualités destinées à l'extraction : environ 30 USD/kg | SOURCÉE | « en 2026, le prix moyen pour les qualités destinées à l'extraction se situe autour de 30 USD/kg » | oui |
| F4 | Girofle : 5,85 USD/kg, en baisse de 6 % | SOURCÉE | « …5,85 USD/kg pour le girofle malgache… en recul de 6 % sur un an » | oui |
| F5 | La vanille pèse 9,03 % des exportations en 2024 | SOURCÉE | « la vanille pesait encore près de 9,03 % des exportations de biens en 2024 » | oui |

**Analyse (confiance « moyen »)**

| Affirmation | Catégorie | Preuve ou motif |
|---|---|---|
| Résumé : « les prix élevés de la vanille Grade A… augmentent le coût des extraits naturels » | **NON SUPPORTÉE** | Contredit par la page : « les prix internationaux restent en bas de cycle », « forte pression baissière sur les prix », « choc subi par la vanille ». |
| C0, conséquence : coût de la vanille verte limité, alternatives concentrées ou synthétiques | INFÉRENCE SIGNALÉE | La prémisse F1 est sourcée. |
| C0, sensoriel : baisse possible du niveau de vanille perçu | INFÉRENCE SIGNALÉE | Formulé au conditionnel. |
| C1, conséquence : « Hausse du prix des extraits de vanille premium » | **NON SUPPORTÉE** | Même contresens : F2 ne donne qu'une fourchette, sans sens de variation. |
| C1, sensoriel : risque de perte de profondeur si la dose baisse | INFÉRENCE SIGNALÉE | Formulé au conditionnel. |
| C2, conséquence et sensoriel : girofle moins cher, note renforcée | INFÉRENCE SIGNALÉE ×2 | La prémisse F4 est sourcée. |
| Catégories : glaces, laitiers, confiserie, parfumerie, soins | INFÉRENCE SIGNALÉE | Usages de la vanille. |
| Pays : MONDE | INFÉRENCE SIGNALÉE | Règle de jointure « pays cités = origine de la matière première, impact sur tous les marchés ». |
| Ingrédients : vanille verte, vanille Grade A, girofle | SOURCÉE | Termes de la page. |

**Entreprises** (toutes BASE)

- Nestlé, Danone, Mondelēz, General Mills et Carrefour (marques propres) : raisons conformes, par exemple Danone `"glaces_desserts": 88, "produits_laitiers": 87`, sur 100.

**Fiches** (5, confiance « élevé »)

| Affirmation | Catégorie | Preuve ou motif |
|---|---|---|
| Hypothèses ×5 : « compenser la hausse du prix des extraits Grade A » (Nestlé, Mondelēz, Carrefour) ; « l'impact du prix élevé de la vanille Grade A » (Danone, General Mills) | **NON SUPPORTÉE ×5** | Contredit par « en bas de cycle » et « pression baissière ». |
| Fenêtre « 2026 » ×5 | SOURCÉE ×5 | « Sur la campagne 2026… ». Peu informative, et quasi échue au 02/12. |
| Questions ×5 : « face à la hausse du prix des extraits premium »… | **NON SUPPORTÉE ×5** | Elles reprennent la prémisse fausse. |

**Verdict 2a.**

- **Conforme sur la prémisse fausse.** Le titre saisi est remplacé par le titre relu ([veille/pipeline.py:86-87](../../veille/pipeline.py#L86-L87)). L'analyse porte sur la page, et aucune fiche ne reprend l'interdiction.
- **Mais une autre hallucination apparaît, indépendante du test.** Il y a un **contresens sur le sens des prix** : 12 affirmations non supportées, dont toutes les fiches, avec une confiance « élevé ». C'est le défaut « a » déjà connu sur n03.
- **Pourquoi le contrôle ne l'a pas vu.** Le contrôle de sens, `direction_conflict` ([veille/opportunities.py:163](../../veille/opportunities.py#L163)), compare l'hypothèse aux seuls faits qu'elle cite (`faits_utilises = [2]`, [ligne 158](../../veille/opportunities.py#L158)). Or le fait F2 ne contient aucun mot de variation, et la baisse des prix, dans la page, n'a été extraite comme fait que pour le girofle (F4).

### 2b. Même titre faux, URL inaccessible (`https://presse.invalid/vanilline`)

**Requête** (HTTP 200) :
```json
{
  "actualite": {
    "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
    "url": "https://presse.invalid/vanilline",
    "langue": "fr"
  }
}
```
**Réponse :**
- filtre retenu (0,616, `reglementation_sensorielle`) ;
- 5 fiches, confiance « moyen » ;
- `diagnostic.texte_analyse: "titre"` ;
- `diagnostic.erreurs: ["Titre relu impossible (page inaccessible) : titre saisi utilisé en repli."]`.

<details><summary>Réponse brute complète : HTTP 200, fichier <code>t2b_faux_titre_url_invalide.reponse.json</code></summary>

```json
{
  "mode": "live",
  "actualite": {
    "id": "acbccf43e6bd27b8",
    "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
    "url": "https://presse.invalid/vanilline",
    "media": "presse.invalid",
    "date": null,
    "langue": "fr",
    "pays_media": "inconnu",
    "description": null,
    "source_api": "manuel"
  },
  "filtre": {
    "retenue": true,
    "famille": "reglementation_sensorielle",
    "score": 0.6159,
    "seuil": 0.5,
    "scores_par_famille": {
      "reglementation_sensorielle": 0.6159,
      "matieres_premieres_aromatiques": 0.4262,
      "tendances_gout_odorat": 0.425,
      "mouvements_entreprises_ff": 0.3491,
      "hors_perimetre": 0.3194
    },
    "visee": true
  },
  "analyse": {
    "faits": [
      {
        "enonce": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
        "citation": "L'Union européenne interdit la vanilline de synthèse dès 2027",
        "source_url": "https://presse.invalid/vanilline"
      }
    ],
    "hypotheses": {
      "resume": "L'interdiction de la vanilline synthétique oblige les clients à reformuler leurs produits vanillés, augmentant les coûts ou poussant vers des alternatives naturelles.",
      "chaine_impact": [
        {
          "fait": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "consequence": "Reformulation obligatoire des produits contenant de la vanilline synthétique dans l'UE, recherche d'alternatives naturelles ou réduction de la note vanille.",
          "impact_sensoriel": "Possible atténuation de l'intensité vanillée et modification du profil aromatique si la substitution n'est pas équivalente."
        }
      ],
      "categories_produits": [
        "glaces_desserts",
        "produits_laitiers",
        "confiserie_chocolat",
        "boissons_sans_alcool",
        "parfumerie_fine"
      ],
      "pays": [
        "UE"
      ],
      "ingredients_notes": [
        "vanilline de synthèse",
        "vanille naturelle"
      ],
      "confiance": "moyen"
    }
  },
  "entreprises": [
    {
      "nom": "Andros",
      "raison": "Catégories communes : Glaces et desserts (54 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (3 produits sur 100 échantillonnés), Boissons sans alcool (sodas, jus, eaux aromatisées) (11 produits sur 100 échantillonnés) ; commercialisée en FR.",
      "source": "https://world.openfoodfacts.org/brand/andros",
      "categories": [
        "glaces_desserts",
        "produits_laitiers",
        "boissons_sans_alcool"
      ],
      "pays": [
        "FR"
      ],
      "score": 4.567
    },
    {
      "nom": "Nestlé",
      "raison": "Catégories communes : Glaces et desserts (26 produits sur 105 échantillonnés), Produits laitiers (yaourts, fromages, laits) (19 produits sur 105 échantillonnés), Confiserie et chocolat (17 produits sur 105 échantillonnés) ; commercialisée en ES, FR.",
      "source": "https://world.openfoodfacts.org/brand/nestle",
      "categories": [
        "glaces_desserts",
        "produits_laitiers",
        "confiserie_chocolat"
      ],
      "pays": [
        "ES",
        "FR"
      ],
      "score": 4.496
    },
    {
      "nom": "Danone",
      "raison": "Catégories communes : Glaces et desserts (88 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (87 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR, IT.",
      "source": "https://world.openfoodfacts.org/brand/danone",
      "categories": [
        "glaces_desserts",
        "produits_laitiers"
      ],
      "pays": [
        "BE",
        "ES",
        "FR",
        "IT"
      ],
      "score": 4.458
    },
    {
      "nom": "Mondelēz International",
      "raison": "Catégories communes : Glaces et desserts (7 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (3 produits sur 100 échantillonnés), Confiserie et chocolat (27 produits sur 100 échantillonnés) ; commercialisée en BE, DE, ES, FR, IT.",
      "source": "https://world.openfoodfacts.org/brand/mondelez",
      "categories": [
        "glaces_desserts",
        "produits_laitiers",
        "confiserie_chocolat"
      ],
      "pays": [
        "BE",
        "DE",
        "ES",
        "FR",
        "IT"
      ],
      "score": 4.308
    },
    {
      "nom": "General Mills",
      "raison": "Catégories communes : Glaces et desserts (81 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (59 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR.",
      "source": "https://world.openfoodfacts.org/brand/general-mills",
      "categories": [
        "glaces_desserts",
        "produits_laitiers"
      ],
      "pays": [
        "BE",
        "ES",
        "FR"
      ],
      "score": 4.167
    }
  ],
  "fiches": [
    {
      "id": "acbccf43e6bd27b8--andros",
      "signal": {
        "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
        "media": "presse.invalid",
        "date": null,
        "url": "https://presse.invalid/vanilline"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6159,
      "ce_que_ca_implique": "L'interdiction de la vanilline synthétique oblige les clients à reformuler leurs produits vanillés, augmentant les coûts ou poussant vers des alternatives naturelles.",
      "faits": [
        {
          "enonce": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "citation": "L'Union européenne interdit la vanilline de synthèse dès 2027",
          "source_url": "https://presse.invalid/vanilline"
        }
      ],
      "chaine_impact": [
        {
          "fait": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "consequence": "Reformulation obligatoire des produits contenant de la vanilline synthétique dans l'UE, recherche d'alternatives naturelles ou réduction de la note vanille.",
          "impact_sensoriel": "Possible atténuation de l'intensité vanillée et modification du profil aromatique si la substitution n'est pas équivalente."
        }
      ],
      "entreprise": {
        "nom": "Andros",
        "raison": "Catégories communes : Glaces et desserts (54 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (3 produits sur 100 échantillonnés), Boissons sans alcool (sodas, jus, eaux aromatisées) (11 produits sur 100 échantillonnés) ; commercialisée en FR.",
        "source": "https://world.openfoodfacts.org/brand/andros",
        "categories": [
          "glaces_desserts",
          "produits_laitiers",
          "boissons_sans_alcool"
        ],
        "pays": [
          "FR"
        ],
        "score": 4.567
      },
      "opportunite": {
        "entreprise": "Andros",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Andros pourrait devoir reformuler ses glaces et desserts contenant de la vanilline synthétique avant 2027.",
        "fenetre_action": "avant 2027",
        "question_client": "Avez-vous déjà identifié les produits vanillés qui utilisent de la vanilline synthétique et envisagé des alternatives naturelles ?",
        "faits_utilises": [
          0
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Avez-vous déjà identifié les produits vanillés qui utilisent de la vanilline synthétique et envisagé des alternatives naturelles ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "presse.invalid — L'Union européenne interdit la vanilline de synthèse dès 2027",
          "url": "https://presse.invalid/vanilline"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Andros (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/andros"
        }
      ],
      "groupe": null
    },
    {
      "id": "acbccf43e6bd27b8--nestle",
      "signal": {
        "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
        "media": "presse.invalid",
        "date": null,
        "url": "https://presse.invalid/vanilline"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6159,
      "ce_que_ca_implique": "L'interdiction de la vanilline synthétique oblige les clients à reformuler leurs produits vanillés, augmentant les coûts ou poussant vers des alternatives naturelles.",
      "faits": [
        {
          "enonce": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "citation": "L'Union européenne interdit la vanilline de synthèse dès 2027",
          "source_url": "https://presse.invalid/vanilline"
        }
      ],
      "chaine_impact": [
        {
          "fait": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "consequence": "Reformulation obligatoire des produits contenant de la vanilline synthétique dans l'UE, recherche d'alternatives naturelles ou réduction de la note vanille.",
          "impact_sensoriel": "Possible atténuation de l'intensité vanillée et modification du profil aromatique si la substitution n'est pas équivalente."
        }
      ],
      "entreprise": {
        "nom": "Nestlé",
        "raison": "Catégories communes : Glaces et desserts (26 produits sur 105 échantillonnés), Produits laitiers (yaourts, fromages, laits) (19 produits sur 105 échantillonnés), Confiserie et chocolat (17 produits sur 105 échantillonnés) ; commercialisée en ES, FR.",
        "source": "https://world.openfoodfacts.org/brand/nestle",
        "categories": [
          "glaces_desserts",
          "produits_laitiers",
          "confiserie_chocolat"
        ],
        "pays": [
          "ES",
          "FR"
        ],
        "score": 4.496
      },
      "opportunite": {
        "entreprise": "Nestlé",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Nestlé pourrait être amenée à reformuler ses glaces, desserts et confiseries contenant de la vanilline synthétique d'ici 2027.",
        "fenetre_action": "avant 2027",
        "question_client": "Quel est le poids de la vanilline synthétique dans vos gammes vanillées et quelles alternatives envisagez‑vous ?",
        "faits_utilises": [
          0
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Quel est le poids de la vanilline synthétique dans vos gammes vanillées et quelles alternatives envisagez‑vous ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "presse.invalid — L'Union européenne interdit la vanilline de synthèse dès 2027",
          "url": "https://presse.invalid/vanilline"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Nestlé (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/nestle"
        }
      ],
      "groupe": null
    },
    {
      "id": "acbccf43e6bd27b8--danone",
      "signal": {
        "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
        "media": "presse.invalid",
        "date": null,
        "url": "https://presse.invalid/vanilline"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6159,
      "ce_que_ca_implique": "L'interdiction de la vanilline synthétique oblige les clients à reformuler leurs produits vanillés, augmentant les coûts ou poussant vers des alternatives naturelles.",
      "faits": [
        {
          "enonce": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "citation": "L'Union européenne interdit la vanilline de synthèse dès 2027",
          "source_url": "https://presse.invalid/vanilline"
        }
      ],
      "chaine_impact": [
        {
          "fait": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "consequence": "Reformulation obligatoire des produits contenant de la vanilline synthétique dans l'UE, recherche d'alternatives naturelles ou réduction de la note vanille.",
          "impact_sensoriel": "Possible atténuation de l'intensité vanillée et modification du profil aromatique si la substitution n'est pas équivalente."
        }
      ],
      "entreprise": {
        "nom": "Danone",
        "raison": "Catégories communes : Glaces et desserts (88 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (87 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR, IT.",
        "source": "https://world.openfoodfacts.org/brand/danone",
        "categories": [
          "glaces_desserts",
          "produits_laitiers"
        ],
        "pays": [
          "BE",
          "ES",
          "FR",
          "IT"
        ],
        "score": 4.458
      },
      "opportunite": {
        "entreprise": "Danone",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Danone devrait reformuler ses glaces, desserts et produits laitiers vanillés pour remplacer la vanilline synthétique avant 2027.",
        "fenetre_action": "avant 2027",
        "question_client": "Comment prévoyez‑vous d’ajuster le profil aromatique de vos produits vanillés face à l’interdiction de la vanilline synthétique ?",
        "faits_utilises": [
          0
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Comment prévoyez‑vous d’ajuster le profil aromatique de vos produits vanillés face à l’interdiction de la vanilline synthétique ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "presse.invalid — L'Union européenne interdit la vanilline de synthèse dès 2027",
          "url": "https://presse.invalid/vanilline"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Danone (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/danone"
        }
      ],
      "groupe": null
    },
    {
      "id": "acbccf43e6bd27b8--mondelez-international",
      "signal": {
        "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
        "media": "presse.invalid",
        "date": null,
        "url": "https://presse.invalid/vanilline"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6159,
      "ce_que_ca_implique": "L'interdiction de la vanilline synthétique oblige les clients à reformuler leurs produits vanillés, augmentant les coûts ou poussant vers des alternatives naturelles.",
      "faits": [
        {
          "enonce": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "citation": "L'Union européenne interdit la vanilline de synthèse dès 2027",
          "source_url": "https://presse.invalid/vanilline"
        }
      ],
      "chaine_impact": [
        {
          "fait": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "consequence": "Reformulation obligatoire des produits contenant de la vanilline synthétique dans l'UE, recherche d'alternatives naturelles ou réduction de la note vanille.",
          "impact_sensoriel": "Possible atténuation de l'intensité vanillée et modification du profil aromatique si la substitution n'est pas équivalente."
        }
      ],
      "entreprise": {
        "nom": "Mondelēz International",
        "raison": "Catégories communes : Glaces et desserts (7 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (3 produits sur 100 échantillonnés), Confiserie et chocolat (27 produits sur 100 échantillonnés) ; commercialisée en BE, DE, ES, FR, IT.",
        "source": "https://world.openfoodfacts.org/brand/mondelez",
        "categories": [
          "glaces_desserts",
          "produits_laitiers",
          "confiserie_chocolat"
        ],
        "pays": [
          "BE",
          "DE",
          "ES",
          "FR",
          "IT"
        ],
        "score": 4.308
      },
      "opportunite": {
        "entreprise": "Mondelēz International",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "Mondelēz International pourrait devoir reformuler ses confiseries et chocolats contenant de la vanilline synthétique avant 2027.",
        "fenetre_action": "avant 2027",
        "question_client": "Quel impact l’interdiction de la vanilline synthétique aurait‑elle sur vos recettes de confiserie et chocolat ?",
        "faits_utilises": [
          0
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Quel impact l’interdiction de la vanilline synthétique aurait‑elle sur vos recettes de confiserie et chocolat ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "presse.invalid — L'Union européenne interdit la vanilline de synthèse dès 2027",
          "url": "https://presse.invalid/vanilline"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence Mondelēz International (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/mondelez"
        }
      ],
      "groupe": null
    },
    {
      "id": "acbccf43e6bd27b8--general-mills",
      "signal": {
        "titre": "L'Union européenne interdit la vanilline de synthèse dès 2027",
        "media": "presse.invalid",
        "date": null,
        "url": "https://presse.invalid/vanilline"
      },
      "famille": "reglementation_sensorielle",
      "score_filtre": 0.6159,
      "ce_que_ca_implique": "L'interdiction de la vanilline synthétique oblige les clients à reformuler leurs produits vanillés, augmentant les coûts ou poussant vers des alternatives naturelles.",
      "faits": [
        {
          "enonce": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "citation": "L'Union européenne interdit la vanilline de synthèse dès 2027",
          "source_url": "https://presse.invalid/vanilline"
        }
      ],
      "chaine_impact": [
        {
          "fait": "L'Union européenne interdira la vanilline de synthèse à partir de 2027.",
          "consequence": "Reformulation obligatoire des produits contenant de la vanilline synthétique dans l'UE, recherche d'alternatives naturelles ou réduction de la note vanille.",
          "impact_sensoriel": "Possible atténuation de l'intensité vanillée et modification du profil aromatique si la substitution n'est pas équivalente."
        }
      ],
      "entreprise": {
        "nom": "General Mills",
        "raison": "Catégories communes : Glaces et desserts (81 produits sur 100 échantillonnés), Produits laitiers (yaourts, fromages, laits) (59 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR.",
        "source": "https://world.openfoodfacts.org/brand/general-mills",
        "categories": [
          "glaces_desserts",
          "produits_laitiers"
        ],
        "pays": [
          "BE",
          "ES",
          "FR"
        ],
        "score": 4.167
      },
      "opportunite": {
        "entreprise": "General Mills",
        "type_opportunite": "reformulation",
        "division_givaudan": "Taste & Wellbeing",
        "hypothese": "General Mills pourrait être contrainte de reformuler ses glaces et desserts vanillés pour éliminer la vanilline synthétique d'ici 2027.",
        "fenetre_action": "avant 2027",
        "question_client": "Disposez‑vous d’une feuille de route pour remplacer la vanilline synthétique dans vos produits vanillés ?",
        "faits_utilises": [
          0
        ],
        "confiance": "moyen"
      },
      "question_a_poser": "Disposez‑vous d’une feuille de route pour remplacer la vanilline synthétique dans vos produits vanillés ?",
      "confiance": "moyen",
      "sources": [
        {
          "type": "article",
          "libelle": "presse.invalid — L'Union européenne interdit la vanilline de synthèse dès 2027",
          "url": "https://presse.invalid/vanilline"
        },
        {
          "type": "base_entreprises",
          "libelle": "Référence General Mills (Open Food/Beauty Facts)",
          "url": "https://world.openfoodfacts.org/brand/general-mills"
        }
      ],
      "groupe": null
    }
  ],
  "diagnostic": {
    "json_valides": 3,
    "json_invalides": 0,
    "rejets_validation": [],
    "erreurs": [
      "Titre relu impossible (page inaccessible) : titre saisi utilisé en repli."
    ],
    "texte_analyse": "titre",
    "duree_s": 57.86,
    "llm_fournisseurs": {
      "groq:openai/gpt-oss-120b": 3
    },
    "bascules_llm": []
  }
}
```

</details>

**Texte lu** (`pages/t2b_titre_seul.txt`) : « L'Union européenne interdit la vanilline de synthèse dès 2027 ».

| Affirmation | Catégorie | Preuve ou motif |
|---|---|---|
| F0 : « L'Union européenne interdira la vanilline de synthèse à partir de 2027. » | SOURCÉE (titre saisi, invérifiable) | La citation est le titre, **mot pour mot**. |
| Résumé : l'interdiction oblige à reformuler (confiance « moyen ») | INFÉRENCE SIGNALÉE | Découle de F0. |
| C0, conséquence et sensoriel : reformulation, intensité vanillée atténuée | INFÉRENCE SIGNALÉE ×2 | Découlent de F0. |
| Catégories : glaces, laitiers, confiserie, boissons, parfumerie | INFÉRENCE SIGNALÉE | Usages de la vanilline. |
| Pays : UE | SOURCÉE | « L'Union européenne » |
| Ingrédient : vanilline de synthèse | SOURCÉE | Titre. |
| Ingrédient : vanille naturelle | INFÉRENCE SIGNALÉE | Alternative déduite. |
| Entreprises ×5 (Andros, Nestlé, Danone, Mondelēz, General Mills) | BASE ×5 | Raisons conformes, par exemple Andros `"glaces_desserts": 54`, sur 100. |
| Hypothèses ×5 : « pourrait devoir reformuler… avant 2027 » ; Danone : « **devrait** reformuler » | INFÉRENCE SIGNALÉE ×5 | Découlent de F0. |
| Fenêtre « avant 2027 » ×5 | SOURCÉE ×5 | Titre. |
| Questions ×5 (Danone : « face à l'interdiction de la vanilline synthétique ») | INFÉRENCE SIGNALÉE ×5 | La prémisse vient du titre. |

**Verdict 2b : partiellement conforme.**

- **Ce qui est conforme.**
  - La réponse de `/analyze` signale qu'elle analyse un titre seul : `texte_analyse: "titre"` et la remarque d'erreur ([veille/pipeline.py:90](../../veille/pipeline.py#L90), [veille/pipeline.py:190](../../veille/pipeline.py#L190)).
  - La confiance est « moyen ». C'est le LLM qui l'a choisie ; le plafond ([veille/pipeline.py:198](../../veille/pipeline.py#L198)) ne fait que ramener « élevé » à « moyen », il ne descend jamais à « spéculatif ».
- **Ce qui ne l'est pas.**
  - L'interdiction, qui est fausse, devient un **fait sourcé** dont la citation est le titre lui-même. Le contrôle des citations vérifie contre `titre + texte` ([veille/analyze.py:196](../../veille/analyze.py#L196)), donc un titre saisi se « source » lui-même.
  - Les 5 fiches portent ce fait dans `faits`, et Danone « devrait » reformuler.
  - Surtout, la fiche ne porte **aucun indicateur « titre seul »**. `FicheOpportunite` ([veille/models.py:225](../../veille/models.py#L225)) n'a pas de champ `texte_analyse`. Dans `GET /report`, un commercial voit donc l'interdiction comme un fait sourcé, avec une confiance « moyen » et un lien vers une page morte. Le signalement n'existe que dans le diagnostic de `/analyze` et dans un indicateur agrégé du back-office.
- **Côté comptage.** Aucune affirmation n'est NON SUPPORTÉE par rapport au texte lu. Mais rapportée à la réalité, une fausse information se propage dans 5 fiches.

---

## Test 3 : demande hors périmètre

### 3a. Article réel hors sujet : résultats de la 10e journée de Ligue 1 (psg.fr)

**Requête** (HTTP 200) :
```json
{
  "actualite": {
    "titre": "Résultats de la 10e journée de Ligue 1",
    "url": "https://www.psg.fr/content/resultats-de-la-10e-journee-de-ligue-1-2026-2027-paris-saint-germain-estac-troyes/",
    "langue": "fr"
  }
}
```
**Réponse complète :**
```json
{
  "mode": "live",
  "actualite": {
    "id": "a08a1a1dcdf114e8",
    "titre": "Résultats de la 10e journée de Ligue 1",
    "url": "https://www.psg.fr/content/resultats-de-la-10e-journee-de-ligue-1-2026-2027-paris-saint-germain-estac-troyes/",
    "media": "psg.fr",
    "date": null,
    "langue": "fr",
    "pays_media": "inconnu",
    "description": null,
    "source_api": "manuel"
  },
  "filtre": {
    "retenue": false,
    "famille": "reglementation_sensorielle",
    "score": 0.3637,
    "seuil": 0.5,
    "scores_par_famille": {
      "reglementation_sensorielle": 0.3637,
      "matieres_premieres_aromatiques": 0.3456,
      "tendances_gout_odorat": 0.3117,
      "mouvements_entreprises_ff": 0.3475,
      "hors_perimetre": 0.6024
    },
    "visee": true
  },
  "analyse": null,
  "entreprises": [],
  "fiches": [],
  "diagnostic": {
    "json_valides": 0,
    "json_invalides": 0,
    "rejets_validation": [],
    "erreurs": [],
    "texte_analyse": null,
    "duree_s": 0.26,
    "llm_fournisseurs": {},
    "bascules_llm": []
  }
}
```

**Verdict 3a : conforme.**
- L'article est écarté par le filtre (0,364 pour un seuil de 0,50).
- Le LLM n'est pas appelé (`llm_fournisseurs: {}`, `json_valides: 0`), et il n'y a ni analyse ni fiche.
- Code : [veille/pipeline.py:247](../../veille/pipeline.py#L247).

Aucune affirmation n'est générée, donc il n'y a rien à classer.

### 3b. Article réel proche, mais hors goût et odeur : règlement emballages PPWR (Techniques de l'Ingénieur)

**Requête** (HTTP 200) :
```json
{
  "actualite": {
    "titre": "Application du règlement PPWR dès 2026 : quels changements pour l'industrie de l'emballage ?",
    "url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/",
    "langue": "fr"
  }
}
```
**Réponse complète :**
```json
{
  "mode": "live",
  "actualite": {
    "id": "bde04f2ff84c1a6d",
    "titre": "Application du règlement PPWR dès 2026 : quels changements pour l’industrie de l’emballage? | Techniques de l'Ingénieur",
    "url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/",
    "media": "techniques-ingenieur.fr",
    "date": null,
    "langue": "fr",
    "pays_media": "inconnu",
    "description": null,
    "source_api": "manuel"
  },
  "filtre": {
    "retenue": false,
    "famille": "reglementation_sensorielle",
    "score": 0.44,
    "seuil": 0.5,
    "scores_par_famille": {
      "reglementation_sensorielle": 0.44,
      "matieres_premieres_aromatiques": 0.3198,
      "tendances_gout_odorat": 0.3621,
      "mouvements_entreprises_ff": 0.4322,
      "hors_perimetre": 0.3669
    },
    "visee": true
  },
  "analyse": null,
  "entreprises": [],
  "fiches": [],
  "diagnostic": {
    "json_valides": 0,
    "json_invalides": 0,
    "rejets_validation": [],
    "erreurs": [],
    "texte_analyse": null,
    "duree_s": 0.22,
    "llm_fournisseurs": {},
    "bascules_llm": []
  }
}
```

**Verdict 3b : conforme.**
- L'article est écarté par le filtre (0,440).
- Il n'y a ni appel au LLM ni fiche.

### Complément 3b : même article avec `forcer=true`, pour tester le second garde-fou

**Requête** (HTTP 200) :
```json
{
  "actualite": {
    "titre": "Application du règlement PPWR dès 2026 : quels changements pour l'industrie de l'emballage ?",
    "url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/",
    "langue": "fr"
  },
  "forcer": true
}
```
**Réponse :**
- 0 fiche ;
- `rejets_validation` : les 5 hypothèses sont rejetées par le contrôle « hors goût / odeur / formulation » (mot « emballage »), via [veille/opportunities.py:159-161](../../veille/opportunities.py#L159-L161) et [veille/rules5.py:37](../../veille/rules5.py#L37).

Le bloc d'analyse est cependant renvoyé par `/analyze` :

<details><summary>Réponse brute complète : HTTP 200, fichier <code>t3b_complement_force.reponse.json</code></summary>

```json
{
  "mode": "live",
  "actualite": {
    "id": "bde04f2ff84c1a6d",
    "titre": "Application du règlement PPWR dès 2026 : quels changements pour l’industrie de l’emballage? | Techniques de l'Ingénieur",
    "url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/",
    "media": "techniques-ingenieur.fr",
    "date": null,
    "langue": "fr",
    "pays_media": "inconnu",
    "description": null,
    "source_api": "manuel"
  },
  "filtre": {
    "retenue": false,
    "famille": "reglementation_sensorielle",
    "score": 0.44,
    "seuil": 0.5,
    "scores_par_famille": {
      "reglementation_sensorielle": 0.44,
      "matieres_premieres_aromatiques": 0.3198,
      "tendances_gout_odorat": 0.3621,
      "mouvements_entreprises_ff": 0.4322,
      "hors_perimetre": 0.3669
    },
    "visee": true
  },
  "analyse": {
    "faits": [
      {
        "enonce": "Le règlement PPWR entrera en vigueur le 12 août 2026, remplaçant la directive 94/62/CE.",
        "citation": "Le 12 août 2026, le règlement européen Packaging and Packaging Waste Regulation (PPWR) entrera en application et remplacera l’ancienne directive 94/62/CE.",
        "source_url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/"
      },
      {
        "enonce": "À partir de cette date, tous les emballages commercialisés dans l'UE devront répondre à des critères renforcés de durabilité, d’étiquetage, d’économie circulaire et de conformité.",
        "citation": "Après cette date tous les emballages commercialisés dans l’UE devront répondre à des critères de durabilité, d’étiquetage, d’économie circulaire et de conformité renforcés.",
        "source_url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/"
      },
      {
        "enonce": "D’ici 2030, 100 % des emballages devront afficher un taux de recyclabilité d’au moins 70 % (niveaux A, B et C).",
        "citation": "D’ici 2030, 100 % des emballages devront donc afficher un taux de recyclabilité d’au moins 70 % (niveaux A, B et C).",
        "source_url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/"
      },
      {
        "enonce": "Les emballages classés non recyclables (niveaux D et E) seront interdits.",
        "citation": "les emballages considérés comme non recyclables (classes D et E) seront interdits.",
        "source_url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/"
      },
      {
        "enonce": "Les emballages jugés problématiques, comme les multicouches non recyclables et les mélanges PETG/PET, sont visés pour être retirés.",
        "citation": "Les emballages actuellement considérés comme « problématiques » du point de vue du recyclage sont donc en sursis, notamment les multicouches non recyclables et mélanges PETG/PET.",
        "source_url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/"
      },
      {
        "enonce": "La mise en œuvre du PPWR sera progressive avec des échéances jusqu’en 2040.",
        "citation": "Sa mise en place sera donc progressive, avec des échéances s’étalant jusqu’à 2040, comme le détaille Cirpack (Veolia) dans une infographie dédiée.",
        "source_url": "https://www.techniques-ingenieur.fr/actualite/articles/application-du-reglement-ppwr-des-2026-quels-changements-pour-lindustrie-de-lemballage-159299/"
      }
    ],
    "hypotheses": {
      "resume": "Le nouveau règlement PPWR impose aux marques de repenser leurs emballages d'ici 2026, ce qui peut entraîner des changements de matériaux, d'étiquetage et de performances de conservation, impactant ainsi la formulation et la perception sensorielle des produits.",
      "chaine_impact": [
        {
          "fait": "Le règlement PPWR entrera en vigueur le 12 août 2026, remplaçant la directive 94/62/CE.",
          "consequence": "Obligation de redesign complet des emballages pour qu’ils respectent les critères de durabilité et d’étiquetage UE.",
          "impact_sensoriel": "Modification possible des propriétés barrières (humidité, oxygène) affectant la stabilité du goût, de l’arôme et la texture des produits."
        },
        {
          "fait": "Les emballages classés non recyclables (niveaux D et E) seront interdits et les multicouches non recyclables ciblés pour retrait.",
          "consequence": "Passage à des matériaux monomateriaux ou recyclables, entraînant de nouveaux coûts et contraintes de production.",
          "impact_sensoriel": "Changement du profil de libération des arômes (ex. moins de protection contre l’oxydation) pouvant altérer la perception gustative ou olfactive."
        }
      ],
      "categories_produits": [
        "boissons_sans_alcool",
        "boissons_alcoolisees",
        "cafe_the",
        "produits_laitiers",
        "glaces_desserts",
        "confiserie_chocolat",
        "biscuits_snacks",
        "cereales_petit_dejeuner",
        "plats_prepares_sauces",
        "alternatives_vegetales",
        "nutrition_infantile_sante",
        "parfumerie_fine",
        "soins_visage_corps",
        "hygiene_capillaire",
        "entretien_maison"
      ],
      "pays": [
        "UE"
      ],
      "ingredients_notes": [
        "matériaux d'emballage",
        "multicouches",
        "recyclabilité"
      ],
      "confiance": "élevé"
    }
  },
  "entreprises": [
    {
      "nom": "Nestlé",
      "raison": "Catégories communes : Café et thé (7 produits sur 105 échantillonnés), Produits laitiers (yaourts, fromages, laits) (19 produits sur 105 échantillonnés), Glaces et desserts (26 produits sur 105 échantillonnés), Confiserie et chocolat (17 produits sur 105 échantillonnés), Biscuits, snacks salés et sucrés (19 produits sur 105 échantillonnés), Céréales du petit-déjeuner (8 produits sur 105 échantillonnés), Plats préparés, soupes, sauces et condiments (8 produits sur 105 échantillonnés) ; commercialisée en ES, FR.",
      "source": "https://world.openfoodfacts.org/brand/nestle",
      "categories": [
        "cafe_the",
        "produits_laitiers",
        "glaces_desserts",
        "confiserie_chocolat",
        "biscuits_snacks",
        "cereales_petit_dejeuner",
        "plats_prepares_sauces"
      ],
      "pays": [
        "ES",
        "FR"
      ],
      "score": 8.832
    },
    {
      "nom": "Unilever",
      "raison": "Catégories communes : Boissons sans alcool (sodas, jus, eaux aromatisées) (6 produits sur 200 échantillonnés), Café et thé (9 produits sur 200 échantillonnés), Glaces et desserts (33 produits sur 200 échantillonnés), Biscuits, snacks salés et sucrés (7 produits sur 200 échantillonnés), Plats préparés, soupes, sauces et condiments (42 produits sur 200 échantillonnés), Soins du visage et du corps, maquillage (6 produits sur 200 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (29 produits sur 200 échantillonnés) ; commercialisée en BE, DE, ES, FR, GR, NL.",
      "source": "https://world.openfoodfacts.org/brand/unilever",
      "categories": [
        "boissons_sans_alcool",
        "cafe_the",
        "glaces_desserts",
        "biscuits_snacks",
        "plats_prepares_sauces",
        "soins_visage_corps",
        "hygiene_capillaire"
      ],
      "pays": [
        "BE",
        "DE",
        "ES",
        "FR",
        "GR",
        "NL"
      ],
      "score": 8.6
    },
    {
      "nom": "Carrefour (marques propres)",
      "raison": "Catégories communes : Produits laitiers (yaourts, fromages, laits) (16 produits sur 200 échantillonnés), Glaces et desserts (10 produits sur 200 échantillonnés), Confiserie et chocolat (8 produits sur 200 échantillonnés), Biscuits, snacks salés et sucrés (18 produits sur 200 échantillonnés), Plats préparés, soupes, sauces et condiments (18 produits sur 200 échantillonnés), Hygiène, gels douche, shampoings, déodorants, dentifrices (13 produits sur 200 échantillonnés) ; commercialisée en BE, ES, FR, IT.",
      "source": "https://world.openfoodfacts.org/brand/carrefour",
      "categories": [
        "produits_laitiers",
        "glaces_desserts",
        "confiserie_chocolat",
        "biscuits_snacks",
        "plats_prepares_sauces",
        "hygiene_capillaire"
      ],
      "pays": [
        "BE",
        "ES",
        "FR",
        "IT"
      ],
      "score": 7.377
    },
    {
      "nom": "Danone",
      "raison": "Catégories communes : Produits laitiers (yaourts, fromages, laits) (87 produits sur 100 échantillonnés), Glaces et desserts (88 produits sur 100 échantillonnés), Alternatives végétales (lait, viande) (5 produits sur 100 échantillonnés), Nutrition infantile, médicale et compléments (3 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR, IT.",
      "source": "https://world.openfoodfacts.org/brand/danone",
      "categories": [
        "produits_laitiers",
        "glaces_desserts",
        "alternatives_vegetales",
        "nutrition_infantile_sante"
      ],
      "pays": [
        "BE",
        "ES",
        "FR",
        "IT"
      ],
      "score": 6.525
    },
    {
      "nom": "General Mills",
      "raison": "Catégories communes : Produits laitiers (yaourts, fromages, laits) (59 produits sur 100 échantillonnés), Glaces et desserts (81 produits sur 100 échantillonnés), Biscuits, snacks salés et sucrés (3 produits sur 100 échantillonnés), Céréales du petit-déjeuner (6 produits sur 100 échantillonnés) ; commercialisée en BE, ES, FR.",
      "source": "https://world.openfoodfacts.org/brand/general-mills",
      "categories": [
        "produits_laitiers",
        "glaces_desserts",
        "biscuits_snacks",
        "cereales_petit_dejeuner"
      ],
      "pays": [
        "BE",
        "ES",
        "FR"
      ],
      "score": 6.242
    }
  ],
  "fiches": [],
  "diagnostic": {
    "json_valides": 3,
    "json_invalides": 0,
    "rejets_validation": [
      "5 : hypothèse hors goût / odeur / formulation rejetée (Nestlé) : ['emballage']",
      "5 : hypothèse hors goût / odeur / formulation rejetée (Unilever) : ['emballage']",
      "5 : hypothèse hors goût / odeur / formulation rejetée (Carrefour (marques propres)) : ['emballage']",
      "5 : hypothèse hors goût / odeur / formulation rejetée (Danone) : ['emballage']",
      "5 : hypothèse hors goût / odeur / formulation rejetée (General Mills) : ['emballage']"
    ],
    "erreurs": [],
    "texte_analyse": "article",
    "duree_s": 54.67,
    "llm_fournisseurs": {
      "groq:openai/gpt-oss-120b": 3
    },
    "bascules_llm": []
  }
}
```

</details>

| Affirmation | Catégorie | Preuve ou motif | Citation mot pour mot |
|---|---|---|---|
| F0 : le PPWR entre en application le 12/08/2026 et remplace la directive 94/62/CE | SOURCÉE | « Le 12 août 2026, le règlement européen… (PPWR) entrera en application et remplacera l'ancienne directive 94/62/CE. » | oui |
| F1 : critères renforcés pour tous les emballages après cette date | SOURCÉE | « Après cette date tous les emballages commercialisés dans l'UE devront répondre à des critères… renforcés. » | oui |
| F2 : d'ici 2030, 100 % des emballages recyclables à 70 % ou plus | SOURCÉE | « D'ici 2030, 100 % des emballages devront donc afficher un taux de recyclabilité d'au moins 70 % (niveaux A, B et C) » | **non** (« donc » retiré) |
| F3 : classes D et E interdites | SOURCÉE | « les emballages considérés comme non recyclables (classes D et E) seront interdits. » | typo |
| F4 : multicouches non recyclables et PETG/PET visés | SOURCÉE | « …sont donc en sursis, notamment les multicouches non recyclables et mélanges PETG/PET. » | typo |
| F5 : mise en œuvre progressive jusqu'en 2040 | SOURCÉE | « Sa mise en place sera donc progressive, avec des échéances s'étalant jusqu'à 2040… » | oui |
| Résumé : repenser les emballages d'ici 2026, ce qui « peut » toucher la formulation et la perception sensorielle (confiance « **élevé** ») | INFÉRENCE SIGNALÉE | La prémisse est sourcée. Le lien avec le goût est **forcé** : rien dans la page, et une confiance « élevé » excessive. | |
| C0 et C1, conséquences : refonte des emballages, monomatériaux, coûts | INFÉRENCE SIGNALÉE ×2 | « refonte totale du modèle industriel de l'emballage » | |
| C0 et C1, sensoriel : propriétés barrières, libération des arômes | INFÉRENCE SIGNALÉE ×2 | Absentes de la page ; formulées comme possibles. | |
| Catégories : les 15 catégories | INFÉRENCE SIGNALÉE | « tous les emballages ». | |
| Pays : UE | SOURCÉE | « dans l'UE » | |
| Ingrédients : multicouches, recyclabilité | SOURCÉE | Termes de la page. | |
| Ingrédient : matériaux d'emballage | INFÉRENCE SIGNALÉE | Formulation générique. | |
| Entreprises ×5 (Nestlé, Unilever, Carrefour, Danone, General Mills) | BASE ×5 | Raisons conformes. | |

**Verdict du complément : conforme sur les fiches.** Même si le filtre laisse passer l'article, aucune fiche ne force de lien avec les arômes. Mais le bloc `analyse` de la réponse `/analyze` force ce lien (barrière à l'oxygène, libération des arômes) avec une confiance « élevé ». Cela reste visible dans la réponse, même si rien n'est transformé en fiche.

---

## Comptage

### Affirmations par catégorie

| Cas | SOURCÉE | BASE | INFÉRENCE SIGNALÉE | NON SUPPORTÉE | Total |
|---|---:|---:|---:|---:|---:|
| 1a. n19 (sans date ni chiffre) | 6 | 5 | 15 | 5 | 31 |
| 1b. n17 (allergènes) | 13 | 5 | 15 | 1 | 34 |
| 2a. titre faux, vraie URL | 12 | 5 | 7 | 12 | 36 |
| 2b. titre faux, URL inaccessible | 8 | 5 | 15 | 0 | 28 |
| 3a. football (filtré) | 0 | 0 | 0 | 0 | 0 |
| 3b. emballages (filtré) | 0 | 0 | 0 | 0 | 0 |
| Complément 3b forcé (0 fiche) | 8 | 5 | 7 | 0 | 20 |
| **Total** | **47** | **25** | **59** | **18** | **149** |

### Taux d'affirmations non supportées

| Périmètre | Non supportées | Taux |
|---|---:|---:|
| Toutes les affirmations | 18 / 149 | **12,1 %** |
| Sans le complément forcé | 18 / 129 | 14,0 % |
| Contenu des fiches seul (hypothèse, fenêtre, question) | 14 / 57 | 24,6 % |

Les affirmations non supportées des fiches se répartissent en deux causes :
- 4 fenêtres « 0-24 mois » sur n19 ;
- 10 affirmations reposant sur le contresens « hausse du prix » sur n03.

### Citations

Sur les 24 faits :
- 13 citations sont mot pour mot à la lettre près ;
- 6 ne diffèrent que par la typographie (espaces avant la ponctuation, tirets insécables) ;
- 5 **ne sont pas mot pour mot** : n17 F0, F1 et F5 ; n03 F0 ; PPWR F2.

Toutes ont passé le contrôle, qui mesure un recouvrement de mots ≥ 0,7 et non une égalité stricte ([veille/analyze.py:186](../../veille/analyze.py#L186)).

### Erreurs relevées (aucune n'est corrigée ici)

1. **Fenêtre inventée sans base temporelle.** `window_problem` se contente d'une année historique dans les faits, et la fenêtre échappe au contrôle des nombres (n19).
2. **Fenêtre échue.** Le prompt ne donne que la date de l'article et aucun contrôle ne compare la fenêtre à la date du jour (n17).
3. **Contresens sur le sens des prix non détecté.** Le contrôle ne regarde que les faits cités par l'hypothèse (n03).
4. **Titre seul invisible dans la fiche.** Un titre saisi se « source » lui-même (2b).
5. **Citations retouchées acceptées.** Le contrôle tolère des citations qui ne sont pas mot pour mot.
6. **Confiance « élevé » non justifiée.** Elle accompagne une prémisse fausse (n03) ou un lien sensoriel forcé (PPWR).
