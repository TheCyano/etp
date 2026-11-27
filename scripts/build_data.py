"""Robot quotidien : récupère les données Météo-France de La Réunion sur data.gouv.fr,
complète l'ETP manquante (FAO-56) et écrit site/data/etp.json.

Usage :  python scripts/build_data.py            (télécharge les vraies données)
         python scripts/build_data.py --days 60  (nombre de jours gardés par station)
Uniquement la bibliothèque standard Python : rien à installer.
"""
import argparse, csv, datetime as dt, gzip, io, json, os, sys, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from etp import et0_penman_monteith, wind_10m_to_2m  # noqa: E402
import enhance  # noqa: E402

DATASET_API = "https://www.data.gouv.fr/api/1/datasets/6569b51ae64326786e4e8e1a/"
DEPT = "974"
OUT = os.path.join(os.path.dirname(__file__), "..", "site", "data", "etp.json")
UA = {"User-Agent": "etp-reunion/1.0 (site libre et gratuit)"}


# ---------- téléchargement ----------
def http_get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def find_resources():
    """Trouve les deux fichiers « récents » du 974 : RR-T-Vent et autres-parametres."""
    meta = json.loads(http_get(DATASET_API))
    found = {}
    rank = lambda n: ("latest" in n, n)  # on préfère le fichier « latest », sinon la période la plus récente
    for res in meta.get("resources", []):
        url = res.get("url", "")
        name = url.rsplit("/", 1)[-1]
        if f"_{DEPT}_" not in name:
            continue
        kind = "rr" if "RR-T-Vent" in name else "autres" if "autres" in name else None
        if kind and (kind not in found or rank(name) > rank(found[kind].rsplit("/", 1)[-1])):
            found[kind] = url
    if set(found) != {"rr", "autres"}:
        raise SystemExit(f"Fichiers 974 introuvables sur data.gouv (trouvés : {found})")
    return found


def download_csv(url):
    raw = http_get(url)
    if url.endswith(".gz"):
        raw = gzip.decompress(raw)
    return read_csv_text(raw.decode("utf-8", errors="replace"))


# ---------- lecture ----------
def read_csv_text(text):
    return list(csv.DictReader(io.StringIO(text), delimiter=";"))


def num(v):
    if v is None:
        return None
    v = v.strip().replace(",", ".")
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def merge_rows(rr_rows, autres_rows):
    """Fusionne les deux fichiers par (station, date)."""
    merged = {}
    for row in rr_rows + autres_rows:
        key = (row["NUM_POSTE"].strip(), row["AAAAMMJJ"].strip())
        merged.setdefault(key, {}).update({k: v for k, v in row.items() if v not in (None, "")})
    return merged


# ---------- calcul ----------
def day_record(row, lat, alt):
    date = dt.datetime.strptime(row["AAAAMMJJ"], "%Y%m%d").date()
    tn, tx, tm = num(row.get("TN")), num(row.get("TX")), num(row.get("TM"))
    rr, um, un, ux = num(row.get("RR")), num(row.get("UM")), num(row.get("UN")), num(row.get("UX"))
    ffm, glot = num(row.get("FFM")), num(row.get("GLOT"))
    published = num(row.get("ETPMON"))
    if published is None:
        published = num(row.get("ETPGRILLE"))

    rec = {"date": date.isoformat(), "rr": rr, "tn": tn, "tx": tx, "tm": tm,
           "um": um, "un": un, "ux": ux, "ffm": ffm, "glot": glot, "etp": None, "src": None, "est": []}
    if published is not None:
        rec.update(etp=round(published, 1), src="mf")
    elif tn is not None and tx is not None and tx >= tn:
        et0, est = et0_penman_monteith(
            tmin=tn, tmax=tx, lat=lat, alt=alt, doy=date.timetuple().tm_yday,
            rs=glot * 0.01 if glot is not None else None,          # J/cm² -> MJ/m²
            u2=wind_10m_to_2m(ffm) if ffm is not None else None,    # vent mesuré à 10 m
            rh_min=un, rh_max=ux, rh_mean=um)
        rec.update(etp=round(et0, 1), src="calc", est=est)
    return rec


def pretty_name(raw):
    """« LE DIMITILE_SAPC » -> « Le Dimitile (SAPC) », « LIGNE-PARADIS - CIRAD » -> « Ligne-Paradis (CIRAD) »."""
    name = raw.strip().title()
    for net in ("Sapc", "Cirad"):
        for sep in ("_", " - ", "-", " "):
            if name.endswith(sep + net):
                return f"{name[: -len(sep + net)].strip()} ({net.upper()})"
    return name.replace("D'", "d'").replace(" De ", " de ").replace(" Des ", " des ").replace(" A ", " à ")


def build_stations(merged, keep_days):
    stations = {}
    for (poste, _), row in sorted(merged.items()):
        lat, lon, alt = num(row.get("LAT")), num(row.get("LON")), num(row.get("ALTI")) or 0
        if lat is None or lon is None:
            continue
        st = stations.setdefault(poste, {
            "id": poste, "name": pretty_name(row.get("NOM_USUEL", poste)),
            "lat": lat, "lon": lon, "alt": alt, "days": []})
        st["days"].append(day_record(row, lat, alt))
    out = []
    for st in stations.values():
        st["days"] = sorted(st["days"], key=lambda d: d["date"])[-keep_days:]
        out.append(st)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    args = ap.parse_args()

    urls = find_resources()
    print("Téléchargement :", urls)
    merged = merge_rows(download_csv(urls["rr"]), download_csv(urls["autres"]))
    stations = build_stations(merged, args.days)

    # on ne garde que les stations actives (au moins une mesure sur les 30 derniers jours)
    latest = max(d["date"] for s in stations for d in s["days"])
    cutoff = (dt.date.fromisoformat(latest) - dt.timedelta(days=30)).isoformat()
    stations = [s for s in stations if s["days"] and s["days"][-1]["date"] >= cutoff]

    # amélioration : modèles météo + correction par les stations Météo-France voisines
    fiab = None
    try:
        params = {}
        pp = os.path.join(os.path.dirname(__file__), "model_params.json")
        if os.path.exists(pp):
            v = json.load(open(pp)).get("correction_voisins", {}).get("C_ensemble", {}).get("reglage")
            if v:  # ex. "L15_H700_k0.75"
                L, H, k = v.split("_")
                params["voisins"] = {"L": float(L[1:]), "H": float(H[1:]), "k": float(k[1:])}
        om = enhance.fetch_openmeteo(stations)
        ar = enhance.load_arome()
        print(f"Open-Meteo : {len(om)} stations | AROME : {len(ar)} stations")
        fiab = enhance.enhance(stations, om, ar, params)
    except Exception as e:  # le site reste à jour même si une source externe tombe
        print("Amélioration impossible aujourd'hui :", repr(e))

    payload = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "latest_date": latest,
        "demo": False,
        "source": "Météo-France — Données climatologiques de base quotidiennes (data.gouv.fr, Licence Ouverte 2.0)",
        "source_url": "https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-quotidiennes",
        "stations": stations,
        "fiabilite": fiab,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    n_mf = sum(d["src"] == "mf" for s in stations for d in s["days"])
    n_calc = sum(d["src"] == "calc" for s in stations for d in s["days"])
    print(f"{len(stations)} stations, {n_mf} valeurs Météo-France, {n_calc} valeurs calculées -> {OUT}")


if __name__ == "__main__":
    main()
