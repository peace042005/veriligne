from datetime import date
from pathlib import Path

import pytest

from app import creer_app
from veriligne.analyse import analyser, xml_corrige
from veriligne.geo import deplacer, distance_m
from veriligne.parser import ErreurXML, lire_reseau, valider_xsd

RACINE = Path(__file__).resolve().parent.parent
EXEMPLE = (RACINE / "data" / "exemple_lignes.xml").read_bytes()
AUJOURDHUI = date(2026, 12, 8)


def xml_ligne(pylones: str, portees: str = "", tension: int = 225) -> bytes:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<reseau dateExport="2026-12-01">
  <ligne id="L-TST-001" nom="Test" tension="{tension}">
    <miseEnService>1980</miseEnService>
    <pylones>{pylones}</pylones>
    <portees>{portees}</portees>
  </ligne>
</reseau>""".encode()


def pylone(pid="P-001", hauteur="35.0", lat="45.70000", lon="4.80000", annee="1980",
           etat="bon", controle="2024-01-01"):
    h = f'<hauteur unite="m">{hauteur}</hauteur>' if hauteur is not None else ""
    pos = f'<position lat="{lat}" lon="{lon}"/>' if lat is not None else ""
    return (f'<pylone id="{pid}" type="treillis">{h}{pos}<anneePose>{annee}</anneePose>'
            f'<etat>{etat}</etat><dernierControle>{controle}</dernierControle></pylone>')


def codes(contenu: bytes) -> list[str]:
    return [a.code for a in analyser(contenu, AUJOURDHUI, avec_ia=False).anomalies]


# --- Géographie ---------------------------------------------------------------

def test_distance_et_deplacement_sont_coherents():
    lat, lon = deplacer(45.75, 4.85, 90, 1000)
    assert distance_m(45.75, 4.85, lat, lon) == pytest.approx(1000, rel=1e-3)


# --- XML / XSD ---------------------------------------------------------------

def test_exemple_lu_correctement():
    reseau = lire_reseau(EXEMPLE)
    assert len(reseau.lignes) == 5
    assert len(reseau.pylones) == 196


def test_xml_mal_forme_leve_une_erreur():
    with pytest.raises(ErreurXML):
        analyser(b"<reseau><ligne></reseau>")


def test_xsd_accepte_un_fichier_valide():
    assert valider_xsd(xml_ligne(pylone())) == []


def test_xsd_refuse_un_etat_inconnu():
    erreurs = valider_xsd(xml_ligne(pylone(etat="cassé")))
    assert erreurs and "enumeration" in erreurs[0]["message"]


def test_entites_externes_non_resolues():
    xxe = b"""<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>
<reseau dateExport="2026-12-01"><ligne id="L-TST-001" nom="&x;" tension="63"/></reseau>"""
    # Le fichier est soit refusé, soit lu sans que l'entité externe soit chargée.
    try:
        reseau = lire_reseau(xxe)
    except ErreurXML:
        return
    assert "root:" not in reseau.lignes[0].nom


# --- Règles métier -----------------------------------------------------------

def test_hauteur_manquante_avec_suggestion():
    contenu = xml_ligne(pylone("P-001", "30.0") + pylone("P-002", None) + pylone("P-003", "40.0"))
    anomalie = next(a for a in analyser(contenu, AUJOURDHUI, False).anomalies if a.code == "R02")
    assert anomalie.champ == "hauteur" and anomalie.valeur_suggeree == "35.0"


def test_doublon_detecte():
    assert "R01" in codes(xml_ligne(pylone("P-001") + pylone("P-001")))


def test_hauteur_hors_plage():
    assert "R03" in codes(xml_ligne(pylone(hauteur="385.0")))


def test_lat_lon_inversees():
    a = next(a for a in analyser(xml_ligne(pylone(lat="4.8", lon="45.7")), AUJOURDHUI, False).anomalies
             if a.code == "R04")
    assert a.valeur_suggeree == "45.7,4.8"


def test_pose_avant_mise_en_service():
    assert "R05" in codes(xml_ligne(pylone(annee="1950")))


def test_portee_vers_pylone_inexistant():
    portee = '<portee de="P-001" a="P-999"><longueur unite="m">300</longueur><conducteur>X</conducteur></portee>'
    assert "R06" in codes(xml_ligne(pylone(), portee))


def test_longueur_incoherente_avec_gps():
    lat2, lon2 = deplacer(45.7, 4.8, 90, 300)
    pyl = pylone("P-001") + pylone("P-002", lat=f"{lat2:.5f}", lon=f"{lon2:.5f}")
    bonne = '<portee de="P-001" a="P-002"><longueur unite="m">302</longueur><conducteur>X</conducteur></portee>'
    fausse = bonne.replace(">302<", ">520<")
    assert "R07" not in codes(xml_ligne(pyl, bonne))
    assert "R07" in codes(xml_ligne(pyl, fausse))


def test_controle_ancien_sur_pylone_critique():
    assert "R08" in codes(xml_ligne(pylone(etat="critique", controle="2015-01-01")))
    assert "R08" not in codes(xml_ligne(pylone(etat="bon", controle="2015-01-01")))


# --- Détection IA ------------------------------------------------------------

def test_ia_signale_les_pylones_atypiques_injectes():
    suspects = {(a.ligne_id, a.objet) for a in analyser(EXEMPLE, AUJOURDHUI).anomalies if a.code == "IA01"}
    assert ("L-LYO-002", "P-030") in suspects   # 57 m sur une ligne 63 kV
    assert ("L-GRE-001", "P-031") in suspects   # 22 m sur une ligne 400 kV
    assert len(suspects) <= 5                   # pas de fausse alerte en masse


# --- Correction XML ----------------------------------------------------------

def test_xml_corrige_reduit_les_erreurs_et_reste_tracable():
    res = analyser(EXEMPLE, AUJOURDHUI)
    corrige = xml_corrige(EXEMPLE, [a.en_dict() for a in res.anomalies])
    assert b'source="suggestion-veriligne"' in corrige
    apres = analyser(corrige, AUJOURDHUI, avec_ia=False)
    assert apres.synthese["erreurs"] < res.synthese["erreurs"]
    assert len(apres.erreurs_xsd) < len(res.erreurs_xsd)


# --- Interface web -----------------------------------------------------------

@pytest.fixture
def client(tmp_path):
    app = creer_app(db=str(tmp_path / "test.db"))
    app.config["TESTING"] = True
    return app.test_client()


def test_parcours_web_complet(client):
    assert client.get("/").status_code == 200
    rep = client.post("/analyser", data={"exemple": "1"})
    assert rep.status_code == 302
    page = client.get(rep.headers["Location"])
    assert "Rapport #1" in page.get_data(as_text=True)
    assert client.get("/rapport/1/anomalies.csv").status_code == 200
    assert client.get("/rapport/1/corrige.xml").data.startswith(b"<?xml")
    assert client.get("/rapport/99").status_code == 404


def test_refus_fichier_non_xml(client):
    from io import BytesIO
    rep = client.post("/analyser", data={"fichier": (BytesIO(b"x"), "cv.pdf")},
                      content_type="multipart/form-data", follow_redirects=True)
    assert "Seuls les fichiers .xml" in rep.get_data(as_text=True)
