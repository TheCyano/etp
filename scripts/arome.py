"""Collecte AROME Outre-Mer (Météo-France, maille 2,5 km) aux points des stations.

Chaque jour, on lit le run de 00 UTC et on calcule, pour chaque station, les journées locales
(La Réunion = UTC+4, une journée locale va de 20 UTC la veille à 20 UTC) :
  - aujourd'hui  : échéances 1 à 20 h   (les 4 premières heures de nuit manquent : sans effet sur le rayonnement)
  - demain       : échéances 21 à 44 h
Paramètres : rayonnement solaire reçu, température (min/max, corrigée de l'altitude), humidité, vent, pluie.
Résultat : site/data/arome/<date du run>.json   (nécessite : pip install eccodes numpy)
"""
import datetime as dt, json, math, os, sys, urllib.request

import eccodes
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from etp import et0_penman_monteith, wind_10m_to_2m  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(ROOT, "site", "data", "arome")
API = "https://www.data.gouv.fr/api/2/datasets/paquets-arome-outre-mer-reunion-mayotte-resolution-0-025deg/resources/?page={}&page_size=200"
UA = {"User-Agent": "etp-reunion/1.0"}
LAPSE = 0.0065  # °C par mètre


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        return r.read()


def list_resources():
    res, page = [], 1
    while True:
        a = json.loads(get(API.format(page)))
        res += a["data"]
        if not a.get("next_page"):
            return res
        page += 1


def read_grib(blob, wanted):
    """{(shortName, stepRange): tableau 2D} pour les champs voulus."""
    out, grid = {}, None
    path = "/tmp/arome.grib2"
    open(path, "wb").write(blob)
    with open(path, "rb") as f:
        while True:
            h = eccodes.codes_grib_new_from_file(f)
            if h is None:
                break
            name = eccodes.codes_get(h, "shortName")
            if name in wanted:
                ni, nj = eccodes.codes_get(h, "Ni"), eccodes.codes_get(h, "Nj")
                grid = (eccodes.codes_get(h, "latitudeOfFirstGridPointInDegrees"), eccodes.codes_get(h, "longitudeOfFirstGridPointInDegrees"),
                        eccodes.codes_get(h, "iDirectionIncrementInDegrees"), ni, nj)
                out[name] = eccodes.codes_get_values(h).reshape(nj, ni)
            eccodes.codes_release(h)
    return out, grid


def pick_points(stations, h, lsm, grid):
    """Pour chaque station : le point de grille terrestre voisin dont l'altitude est la plus proche."""
    lat0, lon0, d, ni, nj = grid
    pts = {}
    for s in stations:
        j0, i0 = round((lat0 - s["lat"]) / d), round((s["lon"] - lon0) / d)
        best = None
        for dj in (-1, 0, 1):
            for di in (-1, 0, 1):
                j, i = j0 + dj, i0 + di
                if not (0 <= j < nj and 0 <= i < ni) or lsm[j, i] < 0.5:
                    continue
                score = abs(h[j, i] - s["alt"]) + 300 * math.hypot(dj, di)  # 300 m d'écart ~ une maille
                if best is None or score < best[0]:
                    best = (score, j, i)
        if best:
            pts[s["id"]] = (best[1], best[2], float(h[best[1], best[2]]))
    return pts


def main():
    stations = json.load(open(os.path.join(ROOT, "site", "data", "etp.json"), encoding="utf-8"))["stations"]
    res = list_resources()
    files = {r["title"]: r["url"] for r in res if r["title"].endswith(".grib2")}
    runs = sorted({t.rsplit("__", 1)[-1][:-6] for t in files})
    run = runs[-1]
    print("Run AROME :", run, "|", len(files), "fichiers")
    const_url = next(r["url"] for r in res if "CONSTANT" in r["title"])
    c, grid = read_grib(get(const_url), {"h", "lsm"})
    pts = pick_points(stations, c["h"], c["lsm"], grid)
    print(len(pts), "stations placées sur la grille")

    def fname(pk, step):
        return f"arome-om-INDIEN__0025__{pk}__{step:03d}H__{run}.grib2"

    series = {sid: {"t2": {}, "rh": {}, "ws": {}, "tmin": {}, "tmax": {}, "ssrd": {}, "tp": {}} for sid in pts}
    for step in range(0, 45):
        for pk, wanted in (("SP1", {"2t", "2r", "10si", "ssrd", "tp"}), ("SP2", {"min_2t", "max_2t"})):
            if step == 0 and pk == "SP2":
                continue
            url = files.get(fname(pk, step))
            if not url:
                print("  manquant :", fname(pk, step)); continue
            f, _ = read_grib(get(url), wanted)
            for sid, (j, i, _) in pts.items():
                s = series[sid]
                if "2t" in f: s["t2"][step] = float(f["2t"][j, i]) - 273.15
                if "2r" in f: s["rh"][step] = float(f["2r"][j, i])
                if "10si" in f: s["ws"][step] = float(f["10si"][j, i])
                if "ssrd" in f: s["ssrd"][step] = float(f["ssrd"][j, i])
                if "tp" in f: s["tp"][step] = float(f["tp"][j, i])
                if "min_2t" in f: s["tmin"][step] = float(f["min_2t"][j, i]) - 273.15
                if "max_2t" in f: s["tmax"][step] = float(f["max_2t"][j, i]) - 273.15
        print("  échéance", step, "ok")
    for s in series.values():  # à l'échéance 0, les cumuls valent 0
        s["ssrd"].setdefault(0, 0.0); s["tp"].setdefault(0, 0.0)

    run_dt = dt.datetime.strptime(run, "%Y-%m-%dT%H:%M:%SZ")
    day0 = (run_dt + dt.timedelta(hours=4)).date()  # journée locale contenant le début du run
    windows = {day0.isoformat(): (0, 20), (day0 + dt.timedelta(days=1)).isoformat(): (20, 44)}
    out = {"run": run, "source": "Météo-France AROME Outre-Mer 0,025° (data.gouv.fr, Licence Ouverte 2.0)", "stations": {}}
    st_by = {s["id"]: s for s in stations}
    for sid, s in series.items():
        st, (_, _, hgrid) = st_by[sid], pts[sid]
        corr = (hgrid - st["alt"]) * LAPSE  # ramène la température à l'altitude de la station
        days = {}
        for day, (a, b) in windows.items():
            hrs = range(a + 1, b + 1)
            if not all(k in s["tmax"] and k in s["rh"] and k in s["ws"] for k in hrs) or a not in s["ssrd"] or b not in s["ssrd"]:
                continue
            tmax = max(s["tmax"][k] for k in hrs) + corr
            tmin = min(s["tmin"][k] for k in hrs) + corr
            rh = [s["rh"][k] for k in hrs]
            rs = (s["ssrd"][b] - s["ssrd"][a]) / 1e6
            ws = sum(s["ws"][k] for k in hrs) / len(hrs)
            rr = max(0.0, s["tp"].get(b, 0) - s["tp"].get(a, 0))
            doy = dt.date.fromisoformat(day).timetuple().tm_yday
            et0, _ = et0_penman_monteith(tmin=tmin, tmax=tmax, lat=st["lat"], alt=st["alt"], doy=doy, rs=rs,
                                         u2=wind_10m_to_2m(ws), rh_min=min(rh), rh_max=max(rh))
            days[day] = {"tn": round(tmin, 1), "tx": round(tmax, 1), "rh_min": round(min(rh)), "rh_max": round(max(rh)),
                         "rh_mean": round(sum(rh) / len(rh)), "ws10": round(ws, 2), "rs": round(rs, 2), "rr": round(rr, 1),
                         "et0": round(et0, 2), "lead_h": [a, b]}
        out["stations"][sid] = {"alt_grille": round(hgrid), "jours": days}
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, run[:10] + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("->", path)


if __name__ == "__main__":
    main()
