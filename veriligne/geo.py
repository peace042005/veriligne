"""Calculs géographiques simples (distance et déplacement sur la sphère terrestre)."""

import math

RAYON_TERRE_M = 6_371_000


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance en mètres entre deux points GPS (formule de haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * RAYON_TERRE_M * math.asin(math.sqrt(a))


def deplacer(lat: float, lon: float, cap_deg: float, distance: float) -> tuple[float, float]:
    """Point atteint en partant de (lat, lon) selon un cap (en degrés) et une distance (m)."""
    d = distance / RAYON_TERRE_M
    cap = math.radians(cap_deg)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(cap))
    l2 = l1 + math.atan2(math.sin(cap) * math.sin(d) * math.cos(p1),
                         math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), math.degrees(l2)
