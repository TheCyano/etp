"""Sonde ponctuelle : vérifie ce que les sources externes renvoient vraiment (lancée dans GitHub Actions)."""
import json, urllib.request, urllib.parse, gzip, io, csv, sys
UA = {"User-Agent": "etp-reunion-probe"}
def get(url, raw=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
        b = r.read()
    return b if raw else json.loads(b)

print("==== OPEN-METEO forecast ====")
D = "et0_fao_evapotranspiration,shortwave_radiation_sum,temperature_2m_max,temperature_2m_min,relative_humidity_2m_max,relative_humidity_2m_min,relative_humidity_2m_mean,wind_speed_10m_mean"
for models in ["best_match", "ecmwf_ifs", "ecmwf_ifs025", "meteofrance_arpege_world", "meteofrance_seamless", "gfs_global", "icon_global", "ukmo_global_deterministic_10km"]:
    q = dict(latitude="-21.320,-21.21", longitude="55.425,55.57", elevation="21,1560", daily=D, timezone="Indian/Reunion",
             wind_speed_unit="ms", past_days=3, forecast_days=2, models=models)
    try:
        r = get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q))
        r = r if isinstance(r, list) else [r]
        for loc in r:
            d = loc["daily"]
            print(models, "elev", loc.get("elevation"), {k: d[k] for k in ["time", "et0_fao_evapotranspiration", "shortwave_radiation_sum", "relative_humidity_2m_mean", "wind_speed_10m_mean"] if k in d})
    except Exception as e:
        print(models, "ERREUR", str(e)[:200])

print("==== OPEN-METEO historical-forecast ====")
for models in ["best_match", "ecmwf_ifs", "meteofrance_arpege_world"]:
    q = dict(latitude="-21.320", longitude="55.425", elevation="21", daily=D, timezone="Indian/Reunion", wind_speed_unit="ms",
             start_date="2024-12-01", end_date="2024-12-03", models=models)
    try:
        r = get("https://historical-forecast-api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q))
        print(models, {k: v for k, v in r["daily"].items()})
    except Exception as e:
        print(models, "ERREUR", str(e)[:200])
print("==== OPEN-METEO archive (ERA5-Land) ====")
q = dict(latitude="-21.320", longitude="55.425", elevation="21", daily=D, timezone="Indian/Reunion", wind_speed_unit="ms",
         start_date="2024-12-01", end_date="2024-12-03")
try:
    print(get("https://archive-api.open-meteo.com/v1/archive?" + urllib.parse.urlencode(q))["daily"])
except Exception as e:
    print("ERREUR", str(e)[:200])

print("==== DATA.GOUV MF quotidien 974 ====")
meta = get("https://www.data.gouv.fr/api/1/datasets/6569b51ae64326786e4e8e1a/")
for res in meta["resources"]:
    if "_974_" in res["url"]:
        print(res["url"], res.get("filesize"))
print("==== DATA.GOUV MF horaire 974 ====")
try:
    s = get("https://www.data.gouv.fr/api/1/datasets/?q=donnees+climatologiques+de+base+horaires&organization=534fff8ea3a7292c64a77f02")
    for ds in s["data"][:5]:
        print(ds["id"], ds["title"])
        for res in ds["resources"]:
            if "_974_" in res["url"]:
                print("   ", res["url"], res.get("filesize"))
except Exception as e:
    print("ERREUR", e)
print("==== DATA.GOUV AROME OM Réunion ====")
try:
    a = get("https://www.data.gouv.fr/api/1/datasets/paquets-arome-outre-mer-reunion-mayotte-resolution-0-025deg/")
    print(a.get("description", "")[:1500])
    print(len(a["resources"]), "ressources")
    for res in a["resources"][:60]:
        print(res["title"], "|", res["url"], "|", res.get("filesize"), "|", res.get("last_modified"))
except Exception as e:
    print("ERREUR", e)
