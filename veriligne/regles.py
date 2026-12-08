"""Règles métier de contrôle des données patrimoniales.

Chaque règle produit des `Anomalie`. Quand c'est possible, une valeur de correction
est suggérée pour faciliter le renseignement des données manquantes.
"""

from __future__ import annotations

import statistics
from collections import Counter
from dataclasses import dataclass, asdict
from datetime import date

from .geo import distance_m
from .parser import Ligne, Reseau

ERREUR = "erreur"
AVERTISSEMENT = "avertissement"
SUSPECT = "suspect"  # signalé par la détection d'anomalies (IA)

HAUTEUR_MIN, HAUTEUR_MAX = 10.0, 90.0
PORTEE_MIN, PORTEE_MAX = 50.0, 1200.0
FRANCE_LAT = (41.0, 51.5)
FRANCE_LON = (-5.5, 10.0)
ECART_PORTEE_MAX = 0.20      # 20 % d'écart toléré entre longueur déclarée et distance GPS
CONTROLE_MAX_ANS = 6
ETATS = {"bon", "moyen", "degrade", "critique"}

LIBELLES = {
    "R01": "Identifiant de pylône en double",
    "R02": "Champ obligatoire manquant",
    "R03": "Hauteur hors plage",
    "R04": "Position hors France métropolitaine",
    "R05": "Année de pose incohérente",
    "R06": "Portée vers un pylône inexistant",
    "R07": "Longueur de portée incohérente avec le GPS",
    "R08": "Contrôle ancien sur pylône dégradé",
    "R09": "Longueur de portée hors plage",
    "R10": "État non reconnu",
    "IA01": "Valeur atypique (détection IA)",
}


@dataclass
class Anomalie:
    code: str
    severite: str
    ligne_id: str
    objet: str
    message: str
    ligne_source: int | None = None
    champ: str | None = None
    valeur_suggeree: str | None = None

    @property
    def libelle(self) -> str:
        return LIBELLES.get(self.code, self.code)

    def en_dict(self) -> dict:
        d = asdict(self)
        d["libelle"] = self.libelle
        return d


def _suggerer_hauteur(ligne: Ligne) -> float | None:
    valeurs = [p.hauteur for p in ligne.pylones
               if p.hauteur is not None and HAUTEUR_MIN <= p.hauteur <= HAUTEUR_MAX]
    return round(statistics.median(valeurs), 1) if valeurs else None


def _suggerer_position(ligne: Ligne, index: int) -> tuple[float, float] | None:
    """Interpole la position à partir des pylônes voisins (milieu du segment)."""
    pylones = ligne.pylones
    if 0 < index < len(pylones) - 1:
        av, ap = pylones[index - 1], pylones[index + 1]
        if None not in (av.lat, av.lon, ap.lat, ap.lon):
            return round((av.lat + ap.lat) / 2, 5), round((av.lon + ap.lon) / 2, 5)
    return None


def controler_ligne(ligne: Ligne, aujourd_hui: date) -> list[Anomalie]:
    anomalies: list[Anomalie] = []

    def ajouter(code, severite, objet, message, source=None, champ=None, suggestion=None):
        anomalies.append(Anomalie(code, severite, ligne.id, objet, message, source, champ, suggestion))

    # R01 : doublons d'identifiants
    for pid, nb in Counter(p.id for p in ligne.pylones).items():
        if nb > 1:
            ajouter("R01", ERREUR, pid, f"L'identifiant {pid} apparaît {nb} fois sur la ligne.")

    hauteur_mediane = _suggerer_hauteur(ligne)

    for i, p in enumerate(ligne.pylones):
        src = p.ligne_source

        # R02 + suggestions : champs manquants
        if p.hauteur is None:
            sugg = f"{hauteur_mediane}" if hauteur_mediane else None
            msg = "Hauteur non renseignée."
            if sugg:
                msg += f" Valeur suggérée : {sugg} m (médiane de la ligne)."
            ajouter("R02", ERREUR, p.id, msg, src, "hauteur", sugg)
        if p.lat is None or p.lon is None:
            pos = _suggerer_position(ligne, i)
            sugg = f"{pos[0]},{pos[1]}" if pos else None
            msg = "Position GPS non renseignée."
            if pos:
                msg += f" Position interpolée entre les pylônes voisins : {pos[0]}, {pos[1]}."
            ajouter("R02", ERREUR, p.id, msg, src, "position", sugg)
        if p.annee_pose is None:
            ajouter("R02", ERREUR, p.id, "Année de pose non renseignée.", src, "anneePose")
        if p.etat is None:
            ajouter("R02", ERREUR, p.id, "État non renseigné.", src, "etat")

        # R03 : hauteur plausible
        if p.hauteur is not None and not HAUTEUR_MIN <= p.hauteur <= HAUTEUR_MAX:
            msg = f"Hauteur de {p.hauteur} m hors de la plage [{HAUTEUR_MIN:.0f} ; {HAUTEUR_MAX:.0f}] m."
            if hauteur_mediane:
                msg += f" Valeur suggérée : {hauteur_mediane} m (médiane de la ligne)."
            ajouter("R03", ERREUR, p.id, msg, src, "hauteur",
                    f"{hauteur_mediane}" if hauteur_mediane else None)

        # R04 : coordonnées en France métropolitaine
        if p.lat is not None and p.lon is not None:
            if not (FRANCE_LAT[0] <= p.lat <= FRANCE_LAT[1] and FRANCE_LON[0] <= p.lon <= FRANCE_LON[1]):
                msg = f"Coordonnées ({p.lat}, {p.lon}) hors de la France métropolitaine."
                if FRANCE_LAT[0] <= p.lon <= FRANCE_LAT[1] and FRANCE_LON[0] <= p.lat <= FRANCE_LON[1]:
                    pos = (p.lon, p.lat)
                    msg += f" Latitude et longitude probablement inversées : {pos[0]}, {pos[1]}."
                else:
                    pos = _suggerer_position(ligne, i)
                    if pos:
                        msg += f" Position interpolée : {pos[0]}, {pos[1]}."
                ajouter("R04", ERREUR, p.id, msg, src, "position", f"{pos[0]},{pos[1]}" if pos else None)

        # R05 : année de pose cohérente
        if p.annee_pose is not None:
            if ligne.mise_en_service and p.annee_pose < ligne.mise_en_service:
                ajouter("R05", AVERTISSEMENT, p.id,
                        f"Pose en {p.annee_pose}, avant la mise en service de la ligne ({ligne.mise_en_service}).", src)
            if p.annee_pose > aujourd_hui.year:
                ajouter("R05", ERREUR, p.id, f"Année de pose {p.annee_pose} dans le futur.", src)

        # R10 : état reconnu
        if p.etat is not None and p.etat not in ETATS:
            ajouter("R10", ERREUR, p.id,
                    f"État « {p.etat} » non reconnu (attendu : {', '.join(sorted(ETATS))}).", src, "etat")

        # R08 : contrôle trop ancien sur un pylône dégradé
        if p.etat in {"degrade", "critique"}:
            if p.dernier_controle is None:
                ajouter("R08", AVERTISSEMENT, p.id, f"Pylône {p.etat} sans date de dernier contrôle.", src)
            else:
                age = (aujourd_hui - p.dernier_controle).days / 365.25
                if age > CONTROLE_MAX_ANS:
                    ajouter("R08", AVERTISSEMENT, p.id,
                            f"Pylône {p.etat}, dernier contrôle le {p.dernier_controle:%d/%m/%Y} "
                            f"(il y a {age:.0f} ans) : contrôle à planifier.", src)

    # Règles sur les portées
    par_id = {p.id: p for p in ligne.pylones}
    doublons = {pid for pid, nb in Counter(p.id for p in ligne.pylones).items() if nb > 1}
    for po in ligne.portees:
        nom = f"{po.de} → {po.a}"
        manquants = [x for x in (po.de, po.a) if x not in par_id]
        if manquants:
            ajouter("R06", ERREUR, nom, f"La portée référence un pylône inexistant : {', '.join(manquants)}.",
                    po.ligne_source)
            continue
        if po.longueur is None:
            ajouter("R02", ERREUR, nom, "Longueur de portée non renseignée.", po.ligne_source, "longueur")
            continue
        if not PORTEE_MIN <= po.longueur <= PORTEE_MAX:
            ajouter("R09", ERREUR, nom,
                    f"Longueur de {po.longueur:.0f} m hors de la plage [{PORTEE_MIN:.0f} ; {PORTEE_MAX:.0f}] m.",
                    po.ligne_source)
        if po.de in doublons or po.a in doublons:
            continue  # extrémité ambiguë : la comparaison GPS n'aurait pas de sens
        a, b = par_id[po.de], par_id[po.a]
        if None not in (a.lat, a.lon, b.lat, b.lon):
            gps = distance_m(a.lat, a.lon, b.lat, b.lon)
            if gps > 0 and abs(po.longueur - gps) / gps > ECART_PORTEE_MAX and gps < 5 * PORTEE_MAX:
                ajouter("R07", AVERTISSEMENT, nom,
                        f"Longueur déclarée {po.longueur:.0f} m, distance GPS {gps:.0f} m "
                        f"(écart {abs(po.longueur - gps) / gps:.0%}).",
                        po.ligne_source, "longueur", f"{gps:.0f}")
    return anomalies


def controler(reseau: Reseau, aujourd_hui: date | None = None) -> list[Anomalie]:
    aujourd_hui = aujourd_hui or date.today()
    resultats: list[Anomalie] = []
    for ligne in reseau.lignes:
        resultats.extend(controler_ligne(ligne, aujourd_hui))
    return resultats
