"""Banc d'essai : quelle méthode donne l'ETP la plus proche de la vraie valeur Météo-France ?

On prend les stations où Météo-France publie l'ETP (la « vérité terrain »), on fait comme si
elles ne mesuraient que la température, et on compare chaque méthode à la vraie valeur.
Les corrections sont ajustées en laissant de côté la station testée (validation croisée par
station) : l'erreur annoncée est donc celle qu'on aurait sur une station inconnue.

Sorties : site/data/validation.json (rapport) et scripts/model_params.json (coefficients retenus).
"""
import datetime as dt, json, math, os, statistics as stats, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import build_data as bd  # noqa: E402
from etp import et0_penman_monteith, wind_10m_to_2m  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
START = "2022-01-01"   # début des archives de prévisions Open-Meteo
OM_DAILY = ("et0_fao_evapotranspiration,shortwave_radiation_sum,temperature_2m_max,temperature_2m_min,"
            "relative_humidity_2m_max,relative_humidity_2m_min,relative_humidity_2m_mean,wind_speed_10m_mean,precipitation_sum")


MODELS = ["best_match", "icon_global", "gfs_global", "meteofrance_arpege_world", "ukmo_global_deterministic_10km"]


def om_history(lat, lon, alt, start, end):
    q = dict(latitude=lat, longitude=lon, elevation=alt, daily=OM_DAILY, timezone="Indian/Reunion",
             wind_speed_unit="ms", start_date=start, end_date=end, models=",".join(MODELS))
    url = "https://historical-forecast-api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q)
    for attempt in range(4):
        try:
            d = json.loads(bd.http_get(url))["daily"]
            time.sleep(3)
            return {t: {k: d[k][i] for k in d if k != "time"} for i, t in enumerate(d["time"])}
        except Exception as e:  # limite de débit : on patiente
            print("  Open-Meteo, nouvel essai :", str(e)[:120]); time.sleep(20 * (attempt + 1))
    return {}


def load_mf():
    meta = json.loads(bd.http_get(bd.DATASET_API))
    urls = [r["url"] for r in meta["resources"] if "_974_" in r["url"] and ("latest" in r["url"] or "previous-1950" in r["url"])]
    rr, au = [], []
    for u in urls:
        print("MF :", u.rsplit("/", 1)[-1])
        rows = [r for r in bd.download_csv(u) if r["AAAAMMJJ"] >= START.replace("-", "")]
        (rr if "RR-T-Vent" in u else au).extend(rows)
    return bd.merge_rows(rr, au)


def err(pairs):
    e = [p - y for p, y in pairs]
    if not e:
        return None
    return {"n": len(e), "mae": round(sum(map(abs, e)) / len(e), 3), "biais": round(sum(e) / len(e), 3),
            "rmse": round(math.sqrt(sum(x * x for x in e) / len(e)), 3)}


def fit_linear(X, y):
    """Moindres carrés y = b0 + b1*x1 + ... (petite élimination de Gauss, sans numpy)."""
    k = len(X[0]) + 1
    A = [[0.0] * k for _ in range(k)]; B = [0.0] * k
    for xi, yi in zip(X, y):
        v = [1.0] + list(xi)
        for i in range(k):
            B[i] += v[i] * yi
            for j in range(k):
                A[i][j] += v[i] * v[j]
    for i in range(k):  # élimination
        p = max(range(i, k), key=lambda r: abs(A[r][i])); A[i], A[p] = A[p], A[i]; B[i], B[p] = B[p], B[i]
        for r in range(i + 1, k):
            f = A[r][i] / A[i][i]
            for c in range(i, k):
                A[r][c] -= f * A[i][c]
            B[r] -= f * B[i]
    b = [0.0] * k
    for i in reversed(range(k)):
        b[i] = (B[i] - sum(A[i][c] * b[c] for c in range(i + 1, k))) / A[i][i]
    return b


def main():
    merged = load_mf()
    stations = {}
    for (poste, date), row in merged.items():
        lat, lon = bd.num(row.get("LAT")), bd.num(row.get("LON"))
        if lat is None:
            continue
        st = stations.setdefault(poste, {"id": poste, "name": bd.pretty_name(row.get("NOM_USUEL", poste)), "lat": lat, "lon": lon,
                                         "alt": bd.num(row.get("ALTI")) or 0, "rows": {}})
        st["rows"][date] = row
    truth = {p: s for p, s in stations.items()
             if sum(bd.num(r.get("ETPMON")) is not None for r in s["rows"].values()) >= 200}
    print(f"{len(stations)} stations, {len(truth)} avec ETP Météo-France sur au moins 200 jours")
    with_rad = {p: s for p, s in stations.items() if sum(bd.num(r.get("GLOT")) is not None for r in s["rows"].values()) >= 200}

    end = max(d for s in truth.values() for d in s["rows"])
    end = f"{end[:4]}-{end[4:6]}-{end[6:]}"
    recs = []  # un enregistrement par (station de vérité, jour)
    for p, st in sorted(truth.items()):
        print("Open-Meteo :", st["name"])
        om = om_history(st["lat"], st["lon"], st["alt"], START, end)
        # station voisine la plus proche qui mesure le rayonnement (pour la méthode « rayonnement emprunté »)
        nb = min((s for q, s in with_rad.items() if q != p), default=None,
                 key=lambda s: (s["lat"] - st["lat"]) ** 2 + (s["lon"] - st["lon"]) ** 2)
        for date, row in st["rows"].items():
            y = bd.num(row.get("ETPMON"))
            tn, tx = bd.num(row.get("TN")), bd.num(row.get("TX"))
            iso = f"{date[:4]}-{date[4:6]}-{date[6:]}"
            o = om.get(iso)
            if y is None or tn is None or tx is None or tx < tn or not o:
                continue
            doy = dt.date.fromisoformat(iso).timetuple().tm_yday
            kw = dict(tmin=tn, tmax=tx, lat=st["lat"], alt=st["alt"], doy=doy)
            r = {"st": p, "date": iso, "y": y, "alt": st["alt"], "doy": doy}
            r["A_temp"] = et0_penman_monteith(**kw)[0]
            cs, bs = [], []
            for m in MODELS:
                g = lambda k: o.get(f"{k}_{m}")
                if g("et0_fao_evapotranspiration") is not None:
                    bs.append(g("et0_fao_evapotranspiration")); r[f"B_{m}"] = bs[-1]
                if None not in (g("shortwave_radiation_sum"), g("relative_humidity_2m_min"), g("relative_humidity_2m_max"), g("wind_speed_10m_mean")):
                    cs.append(et0_penman_monteith(**kw, rs=g("shortwave_radiation_sum"), u2=wind_10m_to_2m(g("wind_speed_10m_mean")),
                                                  rh_min=g("relative_humidity_2m_min"), rh_max=g("relative_humidity_2m_max"))[0])
                    r[f"C_{m}"] = cs[-1]
            if len(cs) >= 3:
                r["C_ensemble"] = sum(cs) / len(cs)
                r["C_mediane"] = stats.median(cs)
            if len(bs) >= 3:
                r["B_ensemble"] = sum(bs) / len(bs)
            o = {k[: -len("_best_match")]: v for k, v in o.items() if k.endswith("_best_match")}
            if o.get("et0_fao_evapotranspiration") is None:
                recs.append(r); continue
            r["B_om"] = o["et0_fao_evapotranspiration"]
            rs = o.get("shortwave_radiation_sum")
            if rs is not None:
                r["D_om_rad"] = et0_penman_monteith(**kw, rs=rs)[0]
                if o.get("relative_humidity_2m_min") is not None and o.get("wind_speed_10m_mean") is not None:
                    r["C_om_rad_hum_vent"] = et0_penman_monteith(**kw, rs=rs, u2=wind_10m_to_2m(o["wind_speed_10m_mean"]),
                                                                 rh_min=o["relative_humidity_2m_min"], rh_max=o["relative_humidity_2m_max"])[0]
                    r["E_om_rad_hum"] = et0_penman_monteith(**kw, rs=rs, rh_min=o["relative_humidity_2m_min"],
                                                            rh_max=o["relative_humidity_2m_max"])[0]
            if nb and nb["rows"].get(date) and bd.num(nb["rows"][date].get("GLOT")) is not None:
                r["G_rad_voisin"] = et0_penman_monteith(**kw, rs=bd.num(nb["rows"][date]["GLOT"]) * 0.01)[0]
            # contrôle : notre Penman-Monteith avec TOUTES les mesures de la station
            glot, um, ffm = bd.num(row.get("GLOT")), bd.num(row.get("UM")), bd.num(row.get("FFM"))
            if glot is not None and ffm is not None and (um is not None or bd.num(row.get("UN")) is not None):
                r["F_mesures_completes"] = et0_penman_monteith(**kw, rs=glot * 0.01, u2=wind_10m_to_2m(ffm), rh_mean=um,
                                                               rh_min=bd.num(row.get("UN")), rh_max=bd.num(row.get("UX")))[0]
            recs.append(r)
    print(len(recs), "jours de comparaison")

    for r in recs:
        if "C_ensemble" in r:
            r["H_melange_temp_ens"] = (r["A_temp"] + r["C_ensemble"]) / 2
    methods = sorted({k for r in recs for k in r if k[:2] in ("A_", "B_", "C_", "D_", "E_", "G_", "H_")}) + ["F_mesures_completes"]
    report = {"periode": [START, end], "stations_verite": [truth[p]["name"] for p in sorted(truth)], "jours": len(recs),
              "brut": {}, "corrige": {}, "par_station": {}, "coefficients": {}}
    for m in methods:
        report["brut"][m] = err([(r[m], r["y"]) for r in recs if m in r])

    # correction linéaire y = a + b*X + c*alt_km + saison (cos/sin), validée en laissant chaque station de côté
    def feats(r, m):
        return [r[m], r["alt"] / 1000, math.cos(2 * math.pi * r["doy"] / 365), math.sin(2 * math.pi * r["doy"] / 365)]
    ids = sorted({r["st"] for r in recs})
    for m in methods[:-1]:
        rows = [r for r in recs if m in r]
        pairs, per = [], {}
        for s in ids:
            train = [r for r in rows if r["st"] != s]; test = [r for r in rows if r["st"] == s]
            if not test or len(train) < 100:
                continue
            b = fit_linear([feats(r, m) for r in train], [r["y"] for r in train])
            pp = [(max(0.0, b[0] + sum(bi * xi for bi, xi in zip(b[1:], feats(r, m)))), r["y"]) for r in test]
            pairs += pp; per[truth[s]["name"]] = err(pp)
        report["corrige"][m] = err(pairs)
        report["par_station"][m] = per
        b = fit_linear([feats(r, m) for r in rows], [r["y"] for r in rows])
        report["coefficients"][m] = [round(x, 5) for x in b]

    # correction par les voisins : l'erreur du modèle mesurée le même jour aux stations Météo-France proches
    pos = {p: (truth[p]["lat"], truth[p]["lon"], truth[p]["alt"]) for p in truth}
    by_day = {}
    for r in recs:
        by_day.setdefault(r["date"], []).append(r)
    def km(a, b):
        return math.hypot((pos[a][0] - pos[b][0]) * 111, (pos[a][1] - pos[b][1]) * 104)
    best_nb = {}
    for m in ("C_ensemble", "C_best_match", "B_ensemble", "C_om_rad_hum_vent"):
        res_m = {}
        for L in (8, 15, 30):
            for H in (300, 700, 2000):
                for kk in (0.5, 0.75, 1.0):
                    pairs, per = [], {}
                    for d, rows in by_day.items():
                        for r in rows:
                            if m not in r:
                                continue
                            num_, den = 0.0, 0.0
                            for n in rows:
                                if n["st"] == r["st"] or m not in n:
                                    continue
                                w = math.exp(-km(r["st"], n["st"]) / L) * math.exp(-abs(pos[r["st"]][2] - pos[n["st"]][2]) / H)
                                num_ += w * (n["y"] - n[m]); den += w
                            p_ = r[m] + (kk * num_ / den if den > 1e-6 else 0.0)
                            pairs.append((max(0.0, p_), r["y"])); per.setdefault(truth[r["st"]]["name"], []).append((max(0.0, p_), r["y"]))
                    res_m[f"L{L}_H{H}_k{kk}"] = (err(pairs), {k: err(v)["mae"] for k, v in per.items()})
        key = min(res_m, key=lambda k: res_m[k][0]["mae"])
        best_nb[m] = {"reglage": key, "global": res_m[key][0], "par_station": res_m[key][1],
                      "tous": {k: v[0]["mae"] for k, v in res_m.items()}}
        print("Correction voisins", m, key, res_m[key][0])
    report["correction_voisins"] = best_nb

    # décalage de jour (vérifie que les journées Open-Meteo et Météo-France sont alignées)
    by = {(r["st"], r["date"]): r for r in recs}
    for shift in (-1, 0, 1):
        pp = []
        for (s, d), r in by.items():
            d2 = (dt.date.fromisoformat(d) + dt.timedelta(days=shift)).isoformat()
            if (s, d2) in by:
                pp.append((by[(s, d2)]["B_om"], r["y"]))
        report.setdefault("alignement_jours", {})[str(shift)] = err(pp)

    print("BRUT  ", {k: v["mae"] for k, v in report["brut"].items() if v})
    print("CORRIGE", {k: v["mae"] for k, v in report["corrige"].items() if v})
    for m in ("A_temp", "C_om_rad_hum_vent", "C_ensemble"):
        print("Par station,", m, ":", {k: v["mae"] for k, v in report["par_station"].get(m, {}).items() if v})
    os.makedirs(os.path.join(ROOT, "site", "data"), exist_ok=True)
    report["genere_le"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    with open(os.path.join(ROOT, "site", "data", "validation.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    with open(os.path.join(ROOT, "scripts", "model_params.json"), "w", encoding="utf-8") as f:
        json.dump({"coefficients": report["coefficients"], "corrige": report["corrige"], "brut": report["brut"],
                   "correction_voisins": {k: {"reglage": v["reglage"], "global": v["global"]} for k, v in best_nb.items()},
                   "features": "[X, alt_km, cos(2πj/365), sin(2πj/365)]", "genere_le": report["genere_le"]}, f, indent=1)


if __name__ == "__main__":
    main()
