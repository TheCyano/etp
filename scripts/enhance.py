"""Amélioration de l'ETP des stations qui ne la mesurent pas.

Principe (choisi d'après le banc d'essai scripts/validate.py) :
 1. Température mesurée par la station + rayonnement, humidité et vent de modèles météo
    (moyenne de 5 modèles mondiaux via Open-Meteo, et AROME Outre-Mer 2,5 km quand il est disponible)
    -> formule FAO-56 Penman-Monteith.
 2. Correction du jour par les stations Météo-France voisines : on mesure, le même jour, l'erreur
    de la méthode là où la vraie ETP est connue, et on la reporte (pondérée par la distance et l'altitude).
 3. Chaque jour, le robot recalcule l'erreur réelle de chaque méthode sur les 60 derniers jours, en
    laissant de côté la station testée, et garde la meilleure. L'erreur affichée est cette erreur mesurée.
"""
import datetime as dt, glob, json, math, os, time, urllib.parse, urllib.request

from etp import et0_penman_monteith, wind_10m_to_2m

ROOT = os.path.join(os.path.dirname(__file__), "..")
MODELS = ["best_match", "icon_global", "gfs_global", "meteofrance_arpege_world", "ukmo_global_deterministic_10km"]
OM_DAILY = ("et0_fao_evapotranspiration,shortwave_radiation_sum,temperature_2m_max,temperature_2m_min,"
            "relative_humidity_2m_max,relative_humidity_2m_min,wind_speed_10m_mean")
UA = {"User-Agent": "etp-reunion/1.0 (site libre et gratuit)"}
MIN_DAYS_NEW_METHOD = 20   # jours de recul avant qu'une méthode (ex. AROME) puisse être choisie


def _get(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return json.loads(r.read())
        except Exception as e:
            print("  Open-Meteo, nouvel essai :", str(e)[:100]); time.sleep(15 * (attempt + 1))
    return None


def fetch_openmeteo(stations, past_days=62, forecast_days=3):
    """{station_id: {date: {model: {var: val}}}}, par paquets de 20 stations."""
    out = {}
    for i in range(0, len(stations), 20):
        chunk = stations[i:i + 20]
        q = dict(latitude=",".join(f"{s['lat']:.4f}" for s in chunk), longitude=",".join(f"{s['lon']:.4f}" for s in chunk),
                 elevation=",".join(str(round(s["alt"])) for s in chunk), daily=OM_DAILY, timezone="Indian/Reunion",
                 wind_speed_unit="ms", past_days=past_days, forecast_days=forecast_days, models=",".join(MODELS))
        r = _get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q))
        if r is None:
            continue
        for s, loc in zip(chunk, r if isinstance(r, list) else [r]):
            d = loc["daily"]
            per = out.setdefault(s["id"], {})
            for j, t in enumerate(d["time"]):
                for m in MODELS:
                    vals = {k: d.get(f"{k}_{m}", [None] * len(d["time"]))[j] for k in OM_DAILY.split(",")}
                    if any(v is not None for v in vals.values()):
                        per.setdefault(t, {})[m] = vals
        time.sleep(2)
    return out


def load_arome():
    """{station_id: {date: rec}} en gardant, pour chaque jour, la prévision la plus courte échéance."""
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "site", "data", "arome", "*.json"))):
        try:
            run = json.load(open(path, encoding="utf-8"))
        except Exception:
            continue
        for sid, st in run["stations"].items():
            for day, rec in st["jours"].items():
                cur = out.setdefault(sid, {}).get(day)
                if cur is None or rec["lead_h"][0] <= cur["lead_h"][0]:
                    out[sid][day] = rec
    return out


# ---------- méthodes candidates ----------
def _pm(st, day, tn, tx, rs, ws10, rh_min, rh_max, meas):
    """Penman-Monteith avec la température de la station ; humidité et vent mesurés s'ils existent, sinon modèle."""
    doy = dt.date.fromisoformat(day).timetuple().tm_yday
    kw = dict(tmin=tn, tmax=tx, lat=st["lat"], alt=st["alt"], doy=doy, rs=rs)
    if meas.get("glot") is not None:
        kw["rs"] = meas["glot"] * 0.01
    if meas.get("ffm") is not None:
        kw["u2"] = wind_10m_to_2m(meas["ffm"])
    elif ws10 is not None:
        kw["u2"] = wind_10m_to_2m(ws10)
    if meas.get("un") is not None and meas.get("ux") is not None:
        kw.update(rh_min=meas["un"], rh_max=meas["ux"])
    elif meas.get("um") is not None:
        kw["rh_mean"] = meas["um"]
    elif rh_min is not None and rh_max is not None:
        kw.update(rh_min=rh_min, rh_max=rh_max)
    return et0_penman_monteith(**kw)[0]


def candidates(st, day, rec, om_day, ar_day, as_truth=False):
    """Valeurs possibles d'ETP pour une station-jour. as_truth : on fait comme si la station n'avait que T."""
    meas = {} if as_truth else {k: rec.get(k) for k in ("glot", "ffm", "um")} | {"un": rec.get("un"), "ux": rec.get("ux")}
    tn, tx = rec.get("tn"), rec.get("tx")
    has_t = tn is not None and tx is not None and tx >= tn
    c = {}
    if om_day:
        cs, bs = [], []
        for m, v in om_day.items():
            if v.get("et0_fao_evapotranspiration") is not None:
                bs.append(v["et0_fao_evapotranspiration"])
            if has_t and v.get("shortwave_radiation_sum") is not None:
                cs.append(_pm(st, day, tn, tx, v["shortwave_radiation_sum"], v.get("wind_speed_10m_mean"),
                              v.get("relative_humidity_2m_min"), v.get("relative_humidity_2m_max"), meas))
        if len(cs) >= 3:
            c["ens"] = sum(cs) / len(cs)
        if len(bs) >= 3:
            c["modele_ens"] = sum(bs) / len(bs)
    if ar_day:
        if has_t:
            c["arome"] = _pm(st, day, tn, tx, ar_day["rs"], ar_day["ws10"], ar_day["rh_min"], ar_day["rh_max"], meas)
            if "ens" in c:
                c["arome_ens"] = (c["arome"] + c["ens"]) / 2
        c["modele_arome"] = ar_day["et0"]
        if "modele_ens" in c:
            c["modele_arome_ens"] = (c["modele_arome"] + c["modele_ens"]) / 2
    return c


LABELS = {
    "ens": "Température station + 5 modèles météo",
    "arome": "Température station + AROME 2,5 km",
    "arome_ens": "Température station + AROME et 5 modèles",
    "modele_ens": "Modèles météo (pas de mesure à la station)",
    "modele_arome": "AROME 2,5 km (pas de mesure à la station)",
    "modele_arome_ens": "AROME et 5 modèles (pas de mesure à la station)",
}


def enhance(stations, om, arome, params, window_days=60):
    """Complète les journées sans ETP mesurée/calculée complète. Modifie `stations` en place.
    Retourne le résumé de fiabilité (erreurs mesurées)."""
    nb = params.get("voisins", {"L": 15, "H": 700, "k": 0.75})
    st_by = {s["id"]: s for s in stations}

    def km(a, b):
        return math.hypot((a["lat"] - b["lat"]) * 111, (a["lon"] - b["lon"]) * 104)

    def weight(a, b):
        return math.exp(-km(a, b) / nb["L"]) * math.exp(-abs(a["alt"] - b["alt"]) / nb["H"])

    # 1) valeurs candidates, pour toutes les stations, et version « température seule » aux stations Météo-France
    days = sorted({d["date"] for s in stations for d in s["days"]})
    cand, cand_truth, truth = {}, {}, {}
    for s in stations:
        for d in s["days"]:
            key = (s["id"], d["date"])
            o, a = om.get(s["id"], {}).get(d["date"]), arome.get(s["id"], {}).get(d["date"])
            cand[key] = candidates(s, d["date"], d, o, a)
            if d.get("src") == "mf":
                truth[key] = d["etp"]
                cand_truth[key] = candidates(s, d["date"], d, o, a, as_truth=True)

    def neighbour_corr(target, day, method, exclude=None):
        num = den = 0.0
        for n in stations:
            if n["id"] in (target["id"], exclude):
                continue
            k = (n["id"], day)
            if k in truth and method in cand_truth.get(k, {}):
                w = weight(target, n)
                num += w * (truth[k] - cand_truth[k][method]); den += w
        return nb["k"] * num / den if den > 1e-6 else 0.0

    # 2) erreur réelle de chaque méthode (station de vérité laissée de côté), sur la fenêtre récente
    recent = set(days[-window_days:])
    errs = {}  # méthode -> {station_id: [erreurs absolues]}
    for (sid, day), y in truth.items():
        if day not in recent:
            continue
        for m, v in cand_truth[(sid, day)].items():
            p = max(0.0, v + neighbour_corr(st_by[sid], day, m))
            errs.setdefault(m, {}).setdefault(sid, []).append(abs(p - y))
    summary = {}
    for m, per in errs.items():
        allv = [e for v in per.values() for e in v]
        ndays = len({d for (sid, d) in truth if d in recent and m in cand_truth[(sid, d)]})
        summary[m] = {"mae": round(sum(allv) / len(allv), 3), "n": len(allv), "jours": ndays,
                      "par_station": {st_by[k]["name"]: round(sum(v) / len(v), 2) for k, v in per.items()}}
    eligible = {m: v for m, v in summary.items() if v["jours"] >= MIN_DAYS_NEW_METHOD}
    with_t = sorted((m for m in eligible if not m.startswith("modele")), key=lambda m: eligible[m]["mae"])
    no_t = sorted((m for m in eligible if m.startswith("modele")), key=lambda m: eligible[m]["mae"])
    print("Erreur mesurée (60 j, station laissée de côté) :", {m: v["mae"] for m, v in summary.items()})
    print("Ordre retenu avec température :", with_t, "| sans :", no_t)

    def local_err(st, m):
        """Erreur typique de la méthode aux 3 stations Météo-France les plus proches."""
        per = errs.get(m, {})
        near = sorted((k for k in per), key=lambda k: km(st, st_by[k]))[:3]
        if not near:
            return summary.get(m, {}).get("mae")
        return round(sum(sum(per[k]) / len(per[k]) for k in near) / len(near), 2)

    # 3) application aux journées sans ETP fiable
    for s in stations:
        for d in s["days"]:
            if d.get("src") == "mf" or (d.get("src") == "calc" and not d.get("est")):
                continue
            c = cand.get((s["id"], d["date"]), {})
            for order in (with_t, no_t):
                m = next((m for m in order if m in c), None)
                if m:
                    d.update(etp=round(max(0.0, c[m] + neighbour_corr(s, d["date"], m)), 1),
                             src="model" if m.startswith("modele") else "hybrid", meth=m, err=local_err(s, m), est=[])
                    break
        last = next((d for d in reversed(s["days"]) if d.get("meth")), None)
        s["err"] = last["err"] if last else None

    # 4) prévisions (aujourd'hui, demain) : modèles seuls, corrigés du biais récent des stations voisines
    today = dt.date.fromisoformat(days[-1]) + dt.timedelta(days=1)
    fdays = [(today + dt.timedelta(days=i)).isoformat() for i in (0, 1)]
    bias_window = set(days[-14:])
    for s in stations:
        fc = []
        for fd in fdays:
            c = candidates(s, fd, {}, om.get(s["id"], {}).get(fd), arome.get(s["id"], {}).get(fd))
            m = next((m for m in no_t if m in c), None) or next((m for m in ("modele_arome_ens", "modele_ens", "modele_arome") if m in c), None)
            if not m:
                continue
            num = den = 0.0
            for (sid, day), y in truth.items():
                if day in bias_window and m in cand_truth[(sid, day)] and sid != s["id"]:
                    w = weight(s, st_by[sid]); num += w * (y - cand_truth[(sid, day)][m]); den += w
            corr = num / den if den > 1e-6 else 0.0
            fc.append({"date": fd, "etp": round(max(0.0, c[m] + corr), 1), "meth": m,
                       "err": local_err(s, m), "rr": None})
        s["forecast"] = fc
    return {"methodes": summary, "ordre_avec_temperature": with_t, "ordre_sans": no_t,
            "voisins": nb, "fenetre_jours": window_days, "libelles": LABELS}
