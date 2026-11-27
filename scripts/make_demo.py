"""Génère des données de DÉMONSTRATION (fictives) au même format que build_data.py,
pour prévisualiser le site sans accès à data.gouv. Le fichier est marqué "demo": true."""
import datetime as dt, json, math, os, random, sys

sys.path.insert(0, os.path.dirname(__file__))
from etp import et0_penman_monteith, wind_10m_to_2m  # noqa: E402

# Positions approximatives, noms de lieux réels, valeurs inventées.
STATIONS = [
    ("Saint-Denis Gillot", -20.89, 55.53, 8, "mf", 0.5),
    ("Le Port", -20.94, 55.29, 9, "mf", 0.2),
    ("Saint-Gilles", -21.05, 55.23, 20, "calc", 0.2),
    ("Colimaçons", -21.13, 55.30, 798, "calc", 0.5),
    ("Étang Saint-Leu", -21.17, 55.31, 429, "calc", 0.35),
    ("Étang-Salé les Bains", -21.27, 55.34, 5, "mf", 0.25),
    ("Pierrefonds", -21.32, 55.42, 21, "mf", 0.3),
    ("Ligne Paradis", -21.32, 55.48, 156, "calc", 0.4),
    ("Le Tampon", -21.27, 55.52, 550, "calc", 0.6),
    ("Plaine des Cafres", -21.21, 55.57, 1560, "mf", 0.9),
    ("Cilaos", -21.13, 55.47, 1200, "calc", 0.7),
    ("Salazie", -21.03, 55.54, 476, "calc", 1.1),
    ("Saint-Benoît", -21.06, 55.72, 43, "mf", 1.4),
    ("Sainte-Rose", -21.13, 55.79, 50, "calc", 1.5),
    ("Saint-Joseph", -21.38, 55.62, 30, "calc", 0.9),
    ("Plaine des Makes", -21.20, 55.41, 980, "none", 0.6),
]


def main():
    rnd = random.Random(974)
    end = dt.date(2026, 11, 26)
    days = [end - dt.timedelta(days=i) for i in range(59, -1, -1)]
    # une météo commune à l'île (passages pluvieux), modulée par station
    island_wet = [max(0, rnd.gauss(0, 1)) for _ in days]
    stations = []
    for i, (name, lat, lon, alt, mode, wetness) in enumerate(STATIONS):
        recs = []
        for k, d in enumerate(days):
            lapse = alt * 0.0065
            tx = round(30.5 - lapse + rnd.gauss(0, 1.0) - island_wet[k] * 1.2, 1)
            tn = round(22.0 - lapse + rnd.gauss(0, 0.8), 1)
            um = round(min(98, 66 + wetness * 12 + island_wet[k] * 7 + rnd.gauss(0, 4)))
            ffm = round(max(0.5, 4.5 - alt / 800 + rnd.gauss(0, 1.1)), 1)
            glot = round(max(800, 2600 - island_wet[k] * 520 - wetness * 250 + rnd.gauss(0, 180)))
            rain_p = 0.12 + wetness * 0.25 + island_wet[k] * 0.25
            rr = round(rnd.expovariate(1 / (3 + wetness * 9)), 1) if rnd.random() < rain_p else 0.0
            etp, est = et0_penman_monteith(
                tmin=tn, tmax=tx, lat=lat, alt=alt, doy=d.timetuple().tm_yday,
                rs=glot * 0.01, u2=wind_10m_to_2m(ffm), rh_mean=um)
            rec = {"date": d.isoformat(), "rr": rr, "tn": tn, "tx": tx, "tm": round((tn + tx) / 2, 1),
                   "um": um, "ffm": ffm, "glot": glot, "etp": round(etp, 1), "src": mode, "est": []}
            if mode == "none":
                rec.update(etp=None, src=None, um=None, ffm=None, glot=None)
            recs.append(rec)
        stations.append({"id": f"demo-{i:02d}", "name": name, "lat": lat, "lon": lon, "alt": alt, "days": recs})
    payload = {
        "generated_at": dt.datetime(2026, 11, 27, 6, 0, tzinfo=dt.timezone.utc).isoformat(timespec="minutes"),
        "latest_date": end.isoformat(), "demo": True,
        "source": "Données de démonstration (fictives) — remplacées par les données Météo-France une fois le robot lancé",
        "source_url": "https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-quotidiennes",
        "stations": stations,
    }
    out = os.path.join(os.path.dirname(__file__), "..", "site", "data", "etp.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    print("démo ->", out, os.path.getsize(out), "octets")


if __name__ == "__main__":
    main()
