import json, urllib.request, collections, os, re
UA = {"User-Agent": "etp-reunion-probe"}
def get(url, raw=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        b = r.read()
    return b if raw else json.loads(b)
res = []
page = 1
while True:
    a = get(f"https://www.data.gouv.fr/api/2/datasets/paquets-arome-outre-mer-reunion-mayotte-resolution-0-025deg/resources/?page={page}&page_size=200")
    res += a["data"]
    if not a.get("next_page"): break
    page += 1
print(len(res), "ressources")
pk = collections.Counter(); runs = collections.Counter(); sizes = collections.defaultdict(list)
for r in res:
    m = re.search(r"__0025__(\w+?)__(\d+H)__(\S+?)\.grib2", r["title"])
    if m:
        pk[m.group(1)] += 1; runs[m.group(3)] += 1; sizes[m.group(1)].append(r.get("filesize") or 0)
print("paquets:", dict(pk)); print("runs:", dict(runs))
for k, v in sizes.items(): print(k, "taille moy Mo", round(sum(v)/len(v)/1e6, 1))
for r in res:
    if "grib2" not in r["title"]: print("AUTRE:", r["title"], r["url"])
# examiner les paquets SP* (surface)
import eccodes
for k in sorted(pk):
    if k.startswith("HP"): continue
    cand = [r for r in res if f"__{k}__" in r["title"] and ("__003H__" in r["title"] or "__00H" in r["title"] or "__000H__" in r["title"] or "H06H" in r["title"])]
    if not cand: cand = [r for r in res if f"__{k}__" in r["title"]]
    r = cand[0]; print("\n####", k, r["title"])
    b = get(r["url"], raw=True); open("/tmp/x.grib2", "wb").write(b)
    with open("/tmp/x.grib2", "rb") as f:
        n = 0
        while True:
            h = eccodes.codes_grib_new_from_file(f)
            if h is None: break
            g = lambda key: eccodes.codes_get(h, key) if eccodes.codes_is_defined(h, key) else None
            print(g("shortName"), "|", g("name"), "|", g("typeOfLevel"), g("level"), "|", g("stepType"), g("stepRange"), "|", g("units"), "| grille", g("Ni"), g("Nj"))
            eccodes.codes_release(h); n += 1
        print(n, "messages")
