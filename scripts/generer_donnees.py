"""Génère un fichier XML de démonstration (données FICTIVES) avec des erreurs volontaires.

Usage : python scripts/generer_donnees.py [sortie.xml]

Les pylônes sont placés le long d'un tracé réaliste (portées de 180 à 550 m selon la
tension), puis des défauts typiques sont injectés pour tester les contrôles.
"""

import random
import sys
from datetime import date, timedelta
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from veriligne.geo import deplacer  # noqa: E402

# tension : (hauteur min, hauteur max, portée min, portée max)
GABARITS = {63: (20, 28, 180, 300), 90: (22, 32, 220, 350),
            225: (30, 45, 300, 450), 400: (45, 65, 380, 550)}
CONDUCTEURS = {63: "ALMELEC 148", 90: "ALMELEC 228", 225: "ASTER 570", 400: "AZALEE 865"}

LIGNES = [
    # id, nom, tension, mise en service, départ (lat, lon), cap, nb pylônes
    ("L-LYO-001", "Lyon Sud - Vénissieux", 225, 1978, (45.712, 4.842), 110, 42),
    ("L-LYO-002", "Saint-Priest - Chassieu", 63, 1969, (45.700, 4.940), 20, 38),
    ("L-GRE-001", "Grenoble Nord - Voreppe", 400, 1985, (45.215, 5.690), 300, 40),
    ("L-VAL-001", "Valence - Romans", 90, 1972, (44.933, 4.892), 60, 36),
    ("L-ANN-001", "Annecy - Rumilly", 225, 1981, (45.899, 6.129), 250, 40),
]


def construire(graine: int = 2027) -> etree._Element:
    rnd = random.Random(graine)
    racine = etree.Element("reseau", dateExport="2026-12-01")
    for lid, nom, tension, mes, (lat, lon), cap, nb in LIGNES:
        hmin, hmax, pmin, pmax = GABARITS[tension]
        el_l = etree.SubElement(racine, "ligne", id=lid, nom=nom, tension=str(tension))
        etree.SubElement(el_l, "miseEnService").text = str(mes)
        el_p = etree.SubElement(el_l, "pylones")
        el_po = etree.SubElement(el_l, "portees")
        positions, longueurs = [(lat, lon)], []
        for _ in range(nb - 1):
            d = rnd.uniform(pmin, pmax)
            cap_local = cap + rnd.uniform(-8, 8)
            positions.append(deplacer(*positions[-1], cap_local, d))
            longueurs.append(d)
        for i, (la, lo) in enumerate(positions, start=1):
            ancrage = i in (1, nb) or rnd.random() < 0.1
            p = etree.SubElement(el_p, "pylone", id=f"P-{i:03d}",
                                 type="ancrage" if ancrage else rnd.choice(["treillis", "treillis", "tubulaire"]))
            etree.SubElement(p, "hauteur", unite="m").text = f"{rnd.uniform(hmin, hmax):.1f}"
            etree.SubElement(p, "position", lat=f"{la:.5f}", lon=f"{lo:.5f}")
            etree.SubElement(p, "anneePose").text = str(mes + (rnd.randint(0, 40) if rnd.random() < 0.15 else 0))
            etat = rnd.choices(["bon", "moyen", "degrade", "critique"], [60, 28, 10, 2])[0]
            etree.SubElement(p, "etat").text = etat
            controle = date(2026, 11, 1) - timedelta(days=rnd.randint(30, 5 * 365))
            etree.SubElement(p, "dernierControle").text = controle.isoformat()
        for i, d in enumerate(longueurs, start=1):
            po = etree.SubElement(el_po, "portee", de=f"P-{i:03d}", a=f"P-{i + 1:03d}")
            etree.SubElement(po, "longueur", unite="m").text = f"{d * rnd.uniform(0.99, 1.01):.0f}"
            etree.SubElement(po, "conducteur").text = CONDUCTEURS[tension]
    injecter_defauts(racine)
    return racine


def _pylone(racine, lid, pid):
    return racine.xpath("/reseau/ligne[@id=$l]/pylones/pylone[@id=$p]", l=lid, p=pid)[0]


def injecter_defauts(r: etree._Element) -> None:
    """Défauts volontaires, documentés dans le README."""
    # L-LYO-001 : hauteur manquante, hauteur aberrante (saisie en décimètres)
    p = _pylone(r, "L-LYO-001", "P-007"); p.remove(p.find("hauteur"))
    _pylone(r, "L-LYO-001", "P-015").find("hauteur").text = "385.0"

    # L-LYO-002 : identifiant dupliqué, portée vers un pylône inexistant,
    # pylône de 57 m sur une ligne 63 kV (plausible en soi, mais atypique → IA)
    _pylone(r, "L-LYO-002", "P-021").set("id", "P-020")
    r.xpath("/reseau/ligne[@id='L-LYO-002']/portees/portee")[-1].set("a", "P-999")
    _pylone(r, "L-LYO-002", "P-030").find("hauteur").text = "57.0"

    # L-GRE-001 : latitude et longitude inversées, pylône de 22 m sur du 400 kV (→ IA)
    pos = _pylone(r, "L-GRE-001", "P-018").find("position")
    lat, lon = pos.get("lat"), pos.get("lon")
    pos.set("lat", lon); pos.set("lon", lat)
    _pylone(r, "L-GRE-001", "P-031").find("hauteur").text = "22.0"

    # L-VAL-001 : pose avant la mise en service, portée mal saisie, état hors nomenclature
    _pylone(r, "L-VAL-001", "P-005").find("anneePose").text = "1958"
    lg = r.xpath("/reseau/ligne[@id='L-VAL-001']/portees/portee[@de='P-012']/longueur")[0]
    lg.text = str(round(float(lg.text) * 1.6))
    _pylone(r, "L-VAL-001", "P-027").find("etat").text = "a verifier"

    # L-ANN-001 : position manquante, pylône critique non contrôlé depuis 2015
    p = _pylone(r, "L-ANN-001", "P-012"); p.remove(p.find("position"))
    p = _pylone(r, "L-ANN-001", "P-033")
    p.find("etat").text = "critique"
    p.find("dernierControle").text = "2015-03-18"


def main() -> None:
    sortie = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data" / "exemple_lignes.xml"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    arbre = etree.ElementTree(construire())
    arbre.write(str(sortie), xml_declaration=True, encoding="UTF-8", pretty_print=True)
    print(f"Fichier généré : {sortie}")


if __name__ == "__main__":
    main()
