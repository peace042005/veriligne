"""Détection d'anomalies par apprentissage automatique (Isolation Forest).

Les règles métier repèrent les valeurs impossibles. L'Isolation Forest repère les
valeurs *possibles mais atypiques* : par exemple un pylône de 58 m sur une ligne
63 kV, où les pylônes mesurent habituellement 20 à 28 m. Ces cas sont signalés comme
« suspects » pour vérification humaine, avec une explication lisible.
"""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from .parser import Reseau
from .regles import Anomalie, HAUTEUR_MAX, HAUTEUR_MIN, SUSPECT

MIN_ECHANTILLONS = 30
# Écart minimal à la médiane du groupe (en nombre de MAD) pour confirmer un suspect :
# évite de signaler des pylônes que le modèle isole mais qui restent ordinaires.
SEUIL_ECART = 3.5
NOMS = {"hauteur": ("hauteur", "m"), "portee": ("portée moyenne adjacente", "m")}


def _portee_moyenne(ligne) -> dict[str, float]:
    longueurs: dict[str, list[float]] = {}
    for po in ligne.portees:
        if po.longueur is not None:
            longueurs.setdefault(po.de, []).append(po.longueur)
            longueurs.setdefault(po.a, []).append(po.longueur)
    return {pid: float(np.mean(v)) for pid, v in longueurs.items()}


def _explication(valeurs: dict[str, float], groupe: list[dict[str, float]],
                 tension: int) -> tuple[float, str]:
    """Indique la caractéristique la plus éloignée de la normale du groupe (même tension)."""
    meilleur, score_max, mediane_ref = None, -1.0, 0.0
    for cle in ("hauteur", "portee"):
        serie = np.array([g[cle] for g in groupe])
        med = float(np.median(serie))
        mad = float(np.median(np.abs(serie - med))) or 1.0
        score = abs(valeurs[cle] - med) / mad
        if score > score_max:
            meilleur, score_max, mediane_ref = cle, score, med
    nom, unite = NOMS[meilleur]
    return score_max, (f"{nom.capitalize()} de {valeurs[meilleur]:.0f} {unite} atypique pour une ligne {tension} kV "
            f"(médiane : {mediane_ref:.0f} {unite}). À vérifier sur le terrain ou dans les plans.")


def detecter_suspects(reseau: Reseau, contamination: float = 0.05,
                      graine: int = 42) -> list[Anomalie]:
    lignes_obs, X = [], []
    for ligne in reseau.lignes:
        if ligne.tension is None:
            continue
        portees = _portee_moyenne(ligne)
        for p in ligne.pylones:
            # On ignore les pylônes incomplets ou déjà en erreur : les règles s'en chargent.
            if p.hauteur is None or not HAUTEUR_MIN <= p.hauteur <= HAUTEUR_MAX or p.id not in portees:
                continue
            obs = {"hauteur": p.hauteur, "portee": portees[p.id]}
            lignes_obs.append((ligne, p, obs))
            X.append([ligne.tension, p.hauteur, portees[p.id]])

    if len(X) < MIN_ECHANTILLONS:
        return []

    X = StandardScaler().fit_transform(np.array(X))
    modele = IsolationForest(n_estimators=300, contamination=contamination, random_state=graine)
    predictions = modele.fit_predict(X)
    scores = modele.score_samples(X)

    resultats = []
    for (ligne, p, obs), pred, score in zip(lignes_obs, predictions, scores):
        if pred != -1:
            continue
        groupe = [o for (l, _, o) in lignes_obs if l.tension == ligne.tension]
        ecart, texte = _explication(obs, groupe, ligne.tension)
        if ecart < SEUIL_ECART:
            continue
        resultats.append(Anomalie(
            code="IA01",
            severite=SUSPECT,
            ligne_id=ligne.id,
            objet=p.id,
            message=texte + f" (score d'anomalie : {-score:.2f})",
            ligne_source=p.ligne_source,
        ))
    return resultats
