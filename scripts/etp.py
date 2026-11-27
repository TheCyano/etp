"""Calcul de l'évapotranspiration de référence ET0 (FAO-56 Penman-Monteith, pas journalier).

Référence : Allen R.G., Pereira L.S., Raes D., Smith M. (1998).
Crop evapotranspiration - FAO Irrigation and drainage paper 56.
Toutes les équations sont numérotées comme dans le document FAO-56.
"""
import math

SIGMA = 4.903e-9  # constante de Stefan-Boltzmann, MJ K-4 m-2 jour-1


def svp(t):
    """Pression de vapeur saturante (kPa) à t °C — éq. 11."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def wind_10m_to_2m(u10, z=10.0):
    """Ramène une vitesse de vent mesurée à z mètres à 2 m — éq. 47."""
    return u10 * 4.87 / math.log(67.8 * z - 5.42)


def extraterrestrial_radiation(lat_deg, doy):
    """Rayonnement extraterrestre Ra (MJ m-2 jour-1) — éq. 21 à 25."""
    phi = math.radians(lat_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi / 365 * doy)
    delta = 0.409 * math.sin(2 * math.pi / 365 * doy - 1.39)
    x = max(-1.0, min(1.0, -math.tan(phi) * math.tan(delta)))
    ws = math.acos(x)
    return (24 * 60 / math.pi) * 0.0820 * dr * (
        ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws)
    )


def et0_penman_monteith(*, tmin, tmax, lat, alt, doy,
                        rs=None, u2=None, rh_min=None, rh_max=None, rh_mean=None,
                        krs=0.19):
    """ET0 journalière (mm/jour).

    Paramètres obligatoires : tmin, tmax (°C), lat (degrés, négatif au sud), alt (m), doy (jour de l'année).
    Facultatifs (estimés selon FAO-56 s'ils manquent, et signalés dans `estimated`) :
      rs  rayonnement global MJ m-2 jour-1 (sinon éq. 50, Hargreaves, krs=0.19 pour une île)
      u2  vent à 2 m, m/s (sinon 2 m/s, valeur par défaut FAO)
      rh_min/rh_max ou rh_mean en % (sinon point de rosée ≈ tmin, éq. 48)

    Retourne (et0_mm, liste_des_paramètres_estimés).
    """
    estimated = []
    tmean = (tmax + tmin) / 2
    p = 101.3 * ((293 - 0.0065 * alt) / 293) ** 5.26          # éq. 7
    gamma = 0.665e-3 * p                                         # éq. 8
    delta = 4098 * svp(tmean) / (tmean + 237.3) ** 2             # éq. 13
    es = (svp(tmax) + svp(tmin)) / 2                             # éq. 12

    if rh_min is not None and rh_max is not None:
        ea = (svp(tmin) * rh_max / 100 + svp(tmax) * rh_min / 100) / 2   # éq. 17
    elif rh_mean is not None:
        ea = rh_mean / 100 * es                                           # éq. 19
    else:
        ea = svp(tmin)                                                    # éq. 48
        estimated.append("humidité")

    ra = extraterrestrial_radiation(lat, doy)
    if rs is None:
        rs = krs * math.sqrt(max(tmax - tmin, 0)) * ra                    # éq. 50
        estimated.append("rayonnement")
    rso = (0.75 + 2e-5 * alt) * ra                                        # éq. 37
    rns = (1 - 0.23) * rs                                                 # éq. 38
    ratio = min(rs / rso, 1.0) if rso > 0 else 0.0
    rnl = SIGMA * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 \
        * (0.34 - 0.14 * math.sqrt(max(ea, 0))) * (1.35 * ratio - 0.35)  # éq. 39
    rn = rns - rnl                                                        # éq. 40
    g = 0.0  # flux de chaleur du sol négligeable au pas journalier (éq. 42)

    if u2 is None:
        u2 = 2.0
        estimated.append("vent")

    num = 0.408 * delta * (rn - g) + gamma * (900 / (tmean + 273)) * u2 * (es - ea)
    den = delta + gamma * (1 + 0.34 * u2)
    return max(num / den, 0.0), estimated
