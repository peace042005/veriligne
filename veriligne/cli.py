"""Ligne de commande : python -m veriligne.cli data/exemple_lignes.xml [--csv rapport.csv]"""

import argparse
import sys
from pathlib import Path

from .analyse import analyser, anomalies_en_csv, xml_corrige
from .base import enregistrer
from .parser import ErreurXML

COULEURS = {"erreur": "\033[31m", "avertissement": "\033[33m", "suspect": "\033[35m"}
RAZ = "\033[0m"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Contrôle qualité de données patrimoniales XML")
    ap.add_argument("fichier", type=Path)
    ap.add_argument("--csv", type=Path, help="exporter les anomalies en CSV")
    ap.add_argument("--corrige", type=Path, help="écrire un XML avec les valeurs suggérées")
    ap.add_argument("--db", default="veriligne.db", help="base SQLite d'historique")
    ap.add_argument("--sans-ia", action="store_true", help="désactiver la détection IA")
    args = ap.parse_args(argv)

    contenu = args.fichier.read_bytes()
    try:
        res = analyser(contenu, avec_ia=not args.sans_ia)
    except ErreurXML as exc:
        print(exc, file=sys.stderr)
        return 2

    s = res.synthese
    print(f"\n{args.fichier.name} : {s['lignes']} lignes, {s['pylones']} pylônes, {s['portees']} portées")
    print(f"Écarts au schéma XSD : {s['erreurs_xsd']}")
    for e in res.erreurs_xsd:
        print(f"  l.{e['ligne']} : {e['message']}")
    print(f"Anomalies : {s['erreurs']} erreurs, {s['avertissements']} avertissements, "
          f"{s['suspects']} suspects (IA) — {s['suggestions']} corrections suggérées")
    for a in res.anomalies:
        print(f"  {COULEURS[a.severite]}[{a.code}]{RAZ} {a.ligne_id} / {a.objet} : {a.message}")
    print(f"\nTaux de pylônes sans erreur : {s['qualite']} %")

    import_id = enregistrer(args.db, args.fichier.name, contenu, res)
    print(f"Analyse n°{import_id} enregistrée dans {args.db}")
    dicts = [a.en_dict() for a in res.anomalies]
    if args.csv:
        args.csv.write_text(anomalies_en_csv(dicts), encoding="utf-8")
        print(f"CSV écrit : {args.csv}")
    if args.corrige:
        args.corrige.write_bytes(xml_corrige(contenu, dicts))
        print(f"XML corrigé écrit : {args.corrige}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
