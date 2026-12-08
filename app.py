"""Interface web VériLigne (Flask).

Lancement : python app.py  puis ouvrir http://127.0.0.1:5000
"""

import os
from pathlib import Path

from flask import Flask, Response, abort, flash, redirect, render_template, request, url_for

from veriligne.analyse import analyser, anomalies_en_csv, xml_corrige
from veriligne.base import charger_import, enregistrer, lister_imports
from veriligne.parser import ErreurXML

RACINE = Path(__file__).resolve().parent
EXEMPLE = RACINE / "data" / "exemple_lignes.xml"


def creer_app(db: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-veriligne")
    app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 Mo
    app.config["DB"] = db or os.environ.get("VERILIGNE_DB", str(RACINE / "veriligne.db"))

    @app.get("/")
    def accueil():
        return render_template("index.html", imports=lister_imports(app.config["DB"]))

    @app.post("/analyser")
    def lancer_analyse():
        if request.form.get("exemple"):
            nom, contenu = EXEMPLE.name, EXEMPLE.read_bytes()
        else:
            fichier = request.files.get("fichier")
            if not fichier or not fichier.filename:
                flash("Choisissez un fichier XML.")
                return redirect(url_for("accueil"))
            if not fichier.filename.lower().endswith(".xml"):
                flash("Seuls les fichiers .xml sont acceptés.")
                return redirect(url_for("accueil"))
            nom, contenu = Path(fichier.filename).name, fichier.read()
        try:
            resultat = analyser(contenu)
        except ErreurXML as exc:
            flash(str(exc))
            return redirect(url_for("accueil"))
        import_id = enregistrer(app.config["DB"], nom, contenu, resultat)
        return redirect(url_for("rapport", import_id=import_id))

    def _charger(import_id: int) -> dict:
        donnees = charger_import(app.config["DB"], import_id)
        if donnees is None:
            abort(404)
        return donnees

    @app.get("/rapport/<int:import_id>")
    def rapport(import_id):
        return render_template("rapport.html", **_charger(import_id))

    @app.get("/rapport/<int:import_id>/anomalies.csv")
    def export_csv(import_id):
        d = _charger(import_id)
        return Response(anomalies_en_csv(d["anomalies"]), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename=anomalies_{import_id}.csv"})

    @app.get("/rapport/<int:import_id>/corrige.xml")
    def export_xml(import_id):
        d = _charger(import_id)
        contenu = xml_corrige(d["import"]["contenu_xml"], d["anomalies"])
        return Response(contenu, mimetype="application/xml",
                        headers={"Content-Disposition": f"attachment; filename=corrige_{import_id}.xml"})

    @app.errorhandler(413)
    def trop_gros(_):
        flash("Fichier trop volumineux (5 Mo maximum).")
        return redirect(url_for("accueil"))

    return app


if __name__ == "__main__":
    creer_app().run(debug=True)
