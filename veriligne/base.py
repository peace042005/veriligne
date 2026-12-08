"""Historisation des analyses dans une base SQLite (adaptable à PostgreSQL)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime

from .analyse import ResultatAnalyse

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS imports (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_fichier   TEXT NOT NULL,
    date_analyse  TEXT NOT NULL,
    contenu_xml   BLOB NOT NULL,
    qualite       REAL NOT NULL,
    nb_erreurs_xsd INTEGER NOT NULL,
    synthese      TEXT NOT NULL   -- résumé JSON affiché dans le rapport
);
CREATE TABLE IF NOT EXISTS lignes (
    import_id       INTEGER NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    id              TEXT NOT NULL,
    nom             TEXT,
    tension_kv      INTEGER,
    mise_en_service INTEGER,
    PRIMARY KEY (import_id, id)
);
CREATE TABLE IF NOT EXISTS pylones (
    import_id   INTEGER NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    ligne_id    TEXT NOT NULL,
    id          TEXT NOT NULL,
    type        TEXT,
    hauteur_m   REAL,
    lat         REAL,
    lon         REAL,
    annee_pose  INTEGER,
    etat        TEXT,
    dernier_controle TEXT
);
CREATE TABLE IF NOT EXISTS anomalies (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    import_id       INTEGER NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    code            TEXT NOT NULL,
    libelle         TEXT NOT NULL,
    severite        TEXT NOT NULL CHECK (severite IN ('erreur', 'avertissement', 'suspect')),
    ligne_id        TEXT NOT NULL,
    objet           TEXT NOT NULL,
    message         TEXT NOT NULL,
    ligne_source    INTEGER,
    champ           TEXT,
    valeur_suggeree TEXT
);
CREATE TABLE IF NOT EXISTS erreurs_xsd (
    import_id INTEGER NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
    ligne     INTEGER,
    message   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_anomalies_import ON anomalies(import_id, severite);

-- Vue de synthèse : nombre d'anomalies par ligne et par sévérité
CREATE VIEW IF NOT EXISTS v_anomalies_par_ligne AS
SELECT import_id, ligne_id, severite, COUNT(*) AS nb
FROM anomalies GROUP BY import_id, ligne_id, severite;
"""


def connexion(chemin: str) -> sqlite3.Connection:
    con = sqlite3.connect(chemin)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA_SQL)
    return con


def enregistrer(chemin: str, nom_fichier: str, contenu: bytes, res: ResultatAnalyse) -> int:
    with closing(connexion(chemin)) as con, con:
        cur = con.execute(
            "INSERT INTO imports (nom_fichier, date_analyse, contenu_xml, qualite, nb_erreurs_xsd, synthese) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (nom_fichier, datetime.now().isoformat(timespec="seconds"), contenu,
             res.synthese["qualite"], len(res.erreurs_xsd),
             json.dumps(res.synthese, ensure_ascii=False)),
        )
        import_id = cur.lastrowid
        con.executemany(
            "INSERT OR IGNORE INTO lignes VALUES (?, ?, ?, ?, ?)",
            [(import_id, l.id, l.nom, l.tension, l.mise_en_service) for l in res.reseau.lignes],
        )
        con.executemany(
            "INSERT INTO pylones VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(import_id, p.ligne_id, p.id, p.type, p.hauteur, p.lat, p.lon, p.annee_pose, p.etat,
              p.dernier_controle.isoformat() if p.dernier_controle else None)
             for p in res.reseau.pylones],
        )
        con.executemany(
            "INSERT INTO anomalies (import_id, code, libelle, severite, ligne_id, objet, message, "
            "ligne_source, champ, valeur_suggeree) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(import_id, a.code, a.libelle, a.severite, a.ligne_id, a.objet, a.message,
              a.ligne_source, a.champ, a.valeur_suggeree) for a in res.anomalies],
        )
        con.executemany(
            "INSERT INTO erreurs_xsd VALUES (?, ?, ?)",
            [(import_id, e["ligne"], e["message"]) for e in res.erreurs_xsd],
        )
        return import_id


def lister_imports(chemin: str) -> list[dict]:
    with closing(connexion(chemin)) as con:
        lignes = con.execute(
            """SELECT i.id, i.nom_fichier, i.date_analyse, i.qualite, i.nb_erreurs_xsd,
                      (SELECT COUNT(*) FROM anomalies a WHERE a.import_id = i.id) AS nb_anomalies
               FROM imports i ORDER BY i.id DESC LIMIT 20"""
        ).fetchall()
        return [dict(r) for r in lignes]


def charger_import(chemin: str, import_id: int) -> dict | None:
    with closing(connexion(chemin)) as con:
        imp = con.execute("SELECT * FROM imports WHERE id = ?", (import_id,)).fetchone()
        if imp is None:
            return None
        anomalies = [dict(r) for r in con.execute(
            "SELECT * FROM anomalies WHERE import_id = ? ORDER BY id", (import_id,))]
        xsd = [dict(r) for r in con.execute(
            "SELECT ligne, message FROM erreurs_xsd WHERE import_id = ? ORDER BY ligne", (import_id,))]
        infos = dict(imp)
        infos["synthese"] = json.loads(infos["synthese"])
        return {"import": infos, "anomalies": anomalies, "erreurs_xsd": xsd}
