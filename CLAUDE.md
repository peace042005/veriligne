# VériLigne — mémoire du projet

Projet personnel de Marcella Chanhoun (BUT 3 Informatique, IUT Nord Franche-Comté), créé en décembre 2026
pour sa candidature au stage « Analyste de Données Patrimoniales et IA » chez RTE à Lyon (réf. REF4872V).
Dépôt GitHub : https://github.com/peace042005/veriligne

## But

Contrôle qualité et aide au renseignement des données patrimoniales de lignes électriques aériennes
(pylônes, portées, conducteurs) fournies en XML. Les données sont **fictives** : ne jamais présenter
le projet comme utilisant de vraies données RTE.

## Stack

Python 3.12 · lxml (XSD, XPath) · scikit-learn (Isolation Forest) · SQLite · Flask + Jinja2 · pytest ·
GitHub Actions. Interface et code en français (noms de variables, messages, README).

## Architecture

- `schema/lignes.xsd` : schéma XSD (structure, types, énumérations : tensions 63/90/150/225/400 kV,
  états bon/moyen/degrade/critique, types treillis/tubulaire/ancrage).
- `veriligne/parser.py` : `valider_xsd()` et `lire_reseau()` (extraction XPath tolérante : champ absent → `None`).
  Parseur sécurisé (`resolve_entities=False`, `no_network=True`) contre les attaques XXE.
- `veriligne/regles.py` : règles métier R01–R10 et classe `Anomalie` (code, sévérité, ligne, objet, message,
  ligne_source, champ, valeur_suggeree). Sévérités : `erreur`, `avertissement`, `suspect`.
- `veriligne/anomalies.py` : détection IA `IA01` (Isolation Forest sur tension, hauteur, portée moyenne),
  confirmée seulement si l'écart à la médiane du groupe de tension dépasse 3,5 MAD ; message explicatif.
- `veriligne/analyse.py` : chaîne complète `analyser()`, synthèse (score qualité = % de pylônes sans erreur),
  export CSV (`;`, BOM pour Excel), `xml_corrige()` qui applique les suggestions avec `source="suggestion-veriligne"`.
- `veriligne/base.py` : historique SQLite (tables imports, lignes, pylones, anomalies, erreurs_xsd ; vue
  `v_anomalies_par_ligne`).
- `veriligne/geo.py` : distance haversine et déplacement GPS.
- `veriligne/cli.py` : ligne de commande.
- `app.py` : application Flask (`creer_app(db)`), routes `/`, `/analyser`, `/rapport/<id>`,
  `/rapport/<id>/anomalies.csv`, `/rapport/<id>/corrige.xml`.
- `templates/`, `static/style.css` : pages d'accueil et de rapport.
- `scripts/generer_donnees.py` : génère `data/exemple_lignes.xml` (5 lignes, 196 pylônes, graine fixe 2027)
  avec des défauts volontaires documentés dans le README.
- `tests/test_veriligne.py` : 18 tests.

## Règles métier

R01 doublon d'identifiant · R02 champ manquant (suggestion : médiane de la ligne / interpolation GPS) ·
R03 hauteur hors [10 ; 90] m · R04 position hors France (détecte l'inversion lat/lon) · R05 année de pose
incohérente · R06 portée vers un pylône inexistant · R07 longueur ≠ distance GPS (> 20 %) · R08 pylône
dégradé/critique non contrôlé depuis plus de 6 ans · R09 portée hors [50 ; 1200] m · R10 état non reconnu ·
IA01 valeur atypique.

## Commandes

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py                         # http://127.0.0.1:5000
python -m pytest -v
python -m veriligne.cli data/exemple_lignes.xml --csv anomalies.csv --corrige corrige.xml
python scripts/generer_donnees.py     # régénère le jeu d'exemple
```

## Historique

- 08/12/2026 : création du projet, publication sur GitHub.
- 08/12/2026 : le lien texte de la page d'accueil devient un bouton « Tester avec le jeu de données d'exemple ».

## Conventions

- Garder les tests verts (`python -m pytest`) avant chaque commit ; la CI GitHub Actions les relance.
- Toute nouvelle règle : ajouter son code et son libellé dans `LIBELLES` (regles.py), un test, et une ligne
  dans le tableau du README.
- Aucune modification de donnée sans traçabilité (attribut `source`).
