"""Chaîne complète d'analyse d'un fichier XML : XSD → lecture → règles → IA → synthèse."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date

from lxml import etree

from .anomalies import detecter_suspects
from .parser import Reseau, charger_arbre, lire_reseau, valider_xsd
from .regles import AVERTISSEMENT, ERREUR, SUSPECT, Anomalie, controler


@dataclass
class ResultatAnalyse:
    reseau: Reseau
    erreurs_xsd: list[dict]
    anomalies: list[Anomalie]
    synthese: dict = field(default_factory=dict)


def _synthese(reseau: Reseau, anomalies: list[Anomalie], erreurs_xsd: list[dict]) -> dict:
    pylones = reseau.pylones
    en_erreur = {(a.ligne_id, a.objet) for a in anomalies if a.severite == ERREUR}
    ok = sum(1 for p in pylones if (p.ligne_id, p.id) not in en_erreur)
    par_ligne = []
    for l in reseau.lignes:
        total = len(l.pylones)
        sains = sum(1 for p in l.pylones if (l.id, p.id) not in en_erreur)
        par_ligne.append({
            "id": l.id, "nom": l.nom, "tension": l.tension, "pylones": total,
            "anomalies": sum(1 for a in anomalies if a.ligne_id == l.id),
            "qualite": round(100 * sains / total, 1) if total else 0.0,
        })
    return {
        "lignes": len(reseau.lignes),
        "pylones": len(pylones),
        "portees": sum(len(l.portees) for l in reseau.lignes),
        "erreurs_xsd": len(erreurs_xsd),
        "erreurs": sum(1 for a in anomalies if a.severite == ERREUR),
        "avertissements": sum(1 for a in anomalies if a.severite == AVERTISSEMENT),
        "suspects": sum(1 for a in anomalies if a.severite == SUSPECT),
        "suggestions": sum(1 for a in anomalies if a.valeur_suggeree),
        "qualite": round(100 * ok / len(pylones), 1) if pylones else 0.0,
        "par_ligne": par_ligne,
    }


def analyser(contenu: bytes, aujourd_hui: date | None = None, avec_ia: bool = True) -> ResultatAnalyse:
    erreurs_xsd = valider_xsd(contenu)
    reseau = lire_reseau(contenu)
    anomalies = controler(reseau, aujourd_hui)
    if avec_ia:
        anomalies += detecter_suspects(reseau)
    ordre = {ERREUR: 0, AVERTISSEMENT: 1, SUSPECT: 2}
    anomalies.sort(key=lambda a: (ordre[a.severite], a.ligne_id, a.objet, a.code))
    return ResultatAnalyse(reseau, erreurs_xsd, anomalies, _synthese(reseau, anomalies, erreurs_xsd))


def anomalies_en_csv(anomalies: list[dict]) -> str:
    colonnes = ["severite", "code", "libelle", "ligne_id", "objet", "message",
                "ligne_source", "champ", "valeur_suggeree"]
    tampon = io.StringIO()
    ecrivain = csv.DictWriter(tampon, fieldnames=colonnes, delimiter=";", extrasaction="ignore")
    ecrivain.writeheader()
    ecrivain.writerows(anomalies)
    return "﻿" + tampon.getvalue()  # BOM pour une ouverture correcte dans Excel


def xml_corrige(contenu: bytes, anomalies: list[dict]) -> bytes:
    """Applique les valeurs suggérées (hauteur, position, longueur) dans une copie du XML.

    Chaque valeur ajoutée porte l'attribut source="suggestion-veriligne" pour rester
    traçable : rien n'est modifié sans que ce soit visible.
    """
    racine = charger_arbre(contenu)
    for a in anomalies:
        valeur, champ = a.get("valeur_suggeree"), a.get("champ")
        if not valeur or champ not in {"hauteur", "position", "longueur"}:
            continue
        if champ == "longueur":
            de, _, vers = a["objet"].partition(" → ")
            cibles = racine.xpath("/reseau/ligne[@id=$l]/portees/portee[@de=$d and @a=$a]",
                                  l=a["ligne_id"], d=de, a=vers)
        else:
            cibles = racine.xpath("/reseau/ligne[@id=$l]/pylones/pylone[@id=$p]",
                                  l=a["ligne_id"], p=a["objet"])
        if len(cibles) != 1:  # identifiant ambigu (doublon) : on ne touche à rien
            continue
        cible = cibles[0]
        if champ == "position":
            lat, lon = valeur.split(",")
            el = cible.find("position")
            if el is None:
                el = etree.Element("position")
                hauteur = cible.find("hauteur")
                if hauteur is not None:
                    hauteur.addnext(el)
                else:
                    cible.insert(0, el)
            el.set("lat", lat)
            el.set("lon", lon)
        else:
            el = cible.find(champ)
            if el is None:
                el = etree.Element(champ, unite="m")
                cible.insert(0, el)
            el.text = valeur
        el.set("source", "suggestion-veriligne")
    # Re-lecture sans les blancs pour obtenir une indentation propre des éléments ajoutés
    brut = etree.tostring(racine, encoding="UTF-8")
    propre = etree.fromstring(brut, etree.XMLParser(remove_blank_text=True, resolve_entities=False))
    return etree.tostring(propre, xml_declaration=True, encoding="UTF-8", pretty_print=True)
