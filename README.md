# VériLigne

**Contrôle qualité et aide au renseignement des données patrimoniales de lignes électriques aériennes.**

VériLigne analyse un fichier XML décrivant des lignes aériennes (pylônes, portées, conducteurs) et :

1. **valide la structure** du fichier avec un schéma **XSD** ;
2. **extrait les données avec XPath** (lecture tolérante : un champ manquant ne bloque pas l'analyse) ;
3. applique **10 règles métier** : champs manquants, doublons, hauteurs aberrantes, coordonnées hors de France, portée incohérente avec la distance GPS, pylône dégradé non contrôlé depuis plus de 6 ans… ;
4. repère avec un modèle d'**IA (Isolation Forest)** les valeurs *plausibles mais atypiques* que les règles ne voient pas, avec une explication lisible ;
5. **suggère des corrections** (médiane de la ligne, interpolation GPS, inversion latitude/longitude) et génère un **XML corrigé traçable** (`source="suggestion-veriligne"`) ;
6. **historise** chaque analyse dans une base **SQL** et l'affiche dans une **interface web Flask**, avec export CSV.

> Les données sont **fictives**, générées par `scripts/generer_donnees.py`.

![Rapport d'analyse](docs/rapport.png)

## Démarrage rapide

```bash
git clone https://github.com/peace042005/veriligne.git
cd veriligne
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt

python app.py                    # puis ouvrir http://127.0.0.1:5000
```

Sur la page d'accueil, cliquez sur « essayer avec le jeu de données d'exemple ».

### En ligne de commande

```bash
python -m veriligne.cli data/exemple_lignes.xml --csv anomalies.csv --corrige corrige.xml
```

### Tests

```bash
python -m pytest -v              # 18 tests, également lancés par GitHub Actions
```

## Architecture

```
veriligne/
├── schema/lignes.xsd          # Schéma XSD : structure, types, énumérations
├── veriligne/
│   ├── parser.py              # Validation XSD + extraction XPath (parseur protégé contre XXE)
│   ├── regles.py              # Règles métier R01–R10 et suggestions de correction
│   ├── anomalies.py           # Détection IA (Isolation Forest, scikit-learn)
│   ├── analyse.py             # Chaîne complète, synthèse, export CSV, XML corrigé
│   ├── base.py                # Historique SQLite (tables, index, vue de synthèse)
│   ├── geo.py                 # Distance GPS (haversine)
│   └── cli.py                 # Ligne de commande
├── app.py                     # Interface web Flask
├── templates/ static/         # Pages HTML (Jinja2) et CSS
├── scripts/generer_donnees.py # Génération du jeu de données fictif
└── tests/                     # Tests pytest
```

## Les contrôles

| Code | Contrôle | Sévérité | Suggestion |
|------|----------|----------|------------|
| R01 | Identifiant de pylône en double | erreur | — |
| R02 | Champ obligatoire manquant | erreur | hauteur (médiane), position (interpolation) |
| R03 | Hauteur hors de [10 ; 90] m | erreur | médiane de la ligne |
| R04 | Position hors France métropolitaine | erreur | inversion lat/lon détectée |
| R05 | Pose avant la mise en service ou dans le futur | avertissement / erreur | — |
| R06 | Portée vers un pylône inexistant | erreur | — |
| R07 | Longueur de portée ≠ distance GPS (écart > 20 %) | avertissement | distance GPS |
| R08 | Pylône dégradé ou critique non contrôlé depuis plus de 6 ans | avertissement | — |
| R09 | Longueur de portée hors de [50 ; 1200] m | erreur | — |
| R10 | État hors nomenclature | erreur | — |
| IA01 | Valeur atypique pour la tension de la ligne | suspect | vérification humaine |

### Pourquoi deux niveaux (XSD puis règles métier) ?

Le **XSD** garantit que le fichier respecte le format attendu (types, valeurs autorisées, ordre des éléments).
Mais un fichier peut être parfaitement valide et contenir des données fausses : une hauteur de 385 m, une portée
de 397 m entre deux pylônes distants de 248 m… Les **règles métier** vérifient le sens des données.

### Pourquoi une IA en plus des règles ?

Un pylône de 57 m respecte la règle « entre 10 et 90 m ». Mais sur une ligne 63 kV, où les pylônes mesurent
habituellement 20 à 28 m, c'est très probablement une erreur de saisie. L'Isolation Forest apprend la
relation entre tension, hauteur et longueur des portées, et isole les pylônes qui s'en écartent.
Pour limiter les fausses alertes, un suspect n'est retenu que s'il s'écarte nettement de la médiane de son
groupe (plus de 3,5 écarts absolus médians), et le message explique quelle valeur pose question.

## Jeu de données d'exemple

5 lignes (63 à 400 kV, région Auvergne-Rhône-Alpes), 196 pylônes et 191 portées, avec des défauts volontaires :
hauteur manquante, hauteur saisie en décimètres, identifiant dupliqué, portée vers un pylône inexistant,
latitude et longitude inversées, portée mal saisie, état hors nomenclature, position manquante, pylône
critique non contrôlé depuis 2015, et deux hauteurs atypiques que seule l'IA détecte.
Tous ces défauts sont retrouvés par l'outil.

## Pistes d'amélioration

- Base PostgreSQL / PostGIS pour les requêtes géographiques
- Carte interactive des pylônes (Leaflet)
- Assistant LLM pour reformuler les anomalies et rédiger des fiches de correction
- Import de plusieurs formats (CSV, GeoJSON)

## Stack

Python 3.12 · lxml (XSD, XPath) · scikit-learn · SQLite · Flask · Jinja2 · pytest · GitHub Actions

---
Projet personnel réalisé par **Marcella Chanhoun** — [Portfolio](https://portfolio-marcella-chanhoun.vercel.app/) · [GitHub](https://github.com/peace042005)
