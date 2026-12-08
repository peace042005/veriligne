"""Lecture et validation des fichiers XML de données patrimoniales.

- `valider_xsd` contrôle la structure et les types avec le schéma XSD.
- `lire_reseau` extrait les données avec XPath, de façon tolérante : un champ
  absent ou illisible devient `None`, pour que les règles métier puissent le signaler
  au lieu de bloquer toute l'analyse.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from lxml import etree

SCHEMA_PAR_DEFAUT = Path(__file__).resolve().parent.parent / "schema" / "lignes.xsd"


class ErreurXML(Exception):
    """Le fichier n'est pas un XML bien formé."""


@dataclass
class Pylone:
    id: str
    ligne_id: str
    type: str | None
    hauteur: float | None
    lat: float | None
    lon: float | None
    annee_pose: int | None
    etat: str | None
    dernier_controle: date | None
    ligne_source: int | None = None  # numéro de ligne dans le fichier XML


@dataclass
class Portee:
    ligne_id: str
    de: str
    a: str
    longueur: float | None
    conducteur: str | None
    ligne_source: int | None = None


@dataclass
class Ligne:
    id: str
    nom: str
    tension: int | None
    mise_en_service: int | None
    pylones: list[Pylone] = field(default_factory=list)
    portees: list[Portee] = field(default_factory=list)


@dataclass
class Reseau:
    date_export: date | None
    lignes: list[Ligne]

    @property
    def pylones(self) -> list[Pylone]:
        return [p for l in self.lignes for p in l.pylones]


def _parser_securise() -> etree.XMLParser:
    # Pas de résolution d'entités ni d'accès réseau : protège contre les attaques XXE.
    return etree.XMLParser(resolve_entities=False, no_network=True, remove_comments=True)


def charger_arbre(contenu: bytes) -> etree._Element:
    try:
        return etree.fromstring(contenu, _parser_securise())
    except etree.XMLSyntaxError as exc:
        raise ErreurXML(f"XML mal formé : {exc}") from exc


def valider_xsd(contenu: bytes, chemin_xsd: Path = SCHEMA_PAR_DEFAUT) -> list[dict]:
    """Renvoie la liste des écarts au schéma XSD (vide si le fichier est conforme)."""
    racine = charger_arbre(contenu)
    schema = etree.XMLSchema(etree.parse(str(chemin_xsd), _parser_securise()))
    schema.validate(racine)
    return [{"ligne": e.line, "message": e.message} for e in schema.error_log]


def _float(valeur: str) -> float | None:
    try:
        return float(valeur) if valeur.strip() else None
    except ValueError:
        return None


def _int(valeur: str) -> int | None:
    try:
        return int(valeur) if valeur.strip() else None
    except ValueError:
        return None


def _date(valeur: str) -> date | None:
    try:
        return date.fromisoformat(valeur.strip()) if valeur.strip() else None
    except ValueError:
        return None


def lire_reseau(contenu: bytes) -> Reseau:
    racine = charger_arbre(contenu)
    lignes = []
    for el in racine.xpath("/reseau/ligne"):
        lid = el.get("id", "?")
        ligne = Ligne(
            id=lid,
            nom=el.get("nom", ""),
            tension=_int(el.get("tension", "")),
            mise_en_service=_int(el.xpath("string(miseEnService)")),
        )
        for p in el.xpath("pylones/pylone"):
            etat = p.xpath("string(etat)").strip() or None
            ligne.pylones.append(Pylone(
                id=p.get("id", "?"),
                ligne_id=lid,
                type=p.get("type"),
                hauteur=_float(p.xpath("string(hauteur)")),
                lat=_float(p.xpath("string(position/@lat)")),
                lon=_float(p.xpath("string(position/@lon)")),
                annee_pose=_int(p.xpath("string(anneePose)")),
                etat=etat,
                dernier_controle=_date(p.xpath("string(dernierControle)")),
                ligne_source=p.sourceline,
            ))
        for po in el.xpath("portees/portee"):
            ligne.portees.append(Portee(
                ligne_id=lid,
                de=po.get("de", "?"),
                a=po.get("a", "?"),
                longueur=_float(po.xpath("string(longueur)")),
                conducteur=po.xpath("string(conducteur)").strip() or None,
                ligne_source=po.sourceline,
            ))
        lignes.append(ligne)
    return Reseau(date_export=_date(racine.get("dateExport", "")), lignes=lignes)
