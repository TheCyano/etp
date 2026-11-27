import json, urllib.request, eccodes
UA = {"User-Agent": "etp-reunion-probe"}
def get(url, raw=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        b = r.read()
    return b if raw else json.loads(b)
def dump(url):
    open("/tmp/x.grib2", "wb").write(get(url, raw=True))
    with open("/tmp/x.grib2", "rb") as f:
        while True:
            h = eccodes.codes_grib_new_from_file(f)
            if h is None: break
            g = lambda k: eccodes.codes_get(h, k) if eccodes.codes_is_defined(h, k) else None
            print("  ", g("shortName"), "|", g("name"), "|", g("typeOfLevel"), g("level"), "|", g("stepType"), g("stepRange"), "|", g("units"),
                  "| d1", g("parameterCategory"), g("parameterNumber"), "| lat0", g("latitudeOfFirstGridPointInDegrees"), "lon0", g("longitudeOfFirstGridPointInDegrees"), "dx", g("iDirectionIncrementInDegrees"))
            eccodes.codes_release(h)
base = "https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net/pnt/2026-11-27T00:00:00Z/arome-om/INDIEN/0025/{p}/arome-om-INDIEN__0025__{p}__{s}__2026-11-27T00:00:00Z.grib2"
for p in ["SP1", "SP2", "SP3"]:
    for s in ["003H", "024H"]:
        print("####", p, s); dump(base.format(p=p, s=s))
print("#### CONSTANT")
dump("https://www.data.gouv.fr/fr/datasets/r/1c1fe4da-b768-47a2-91a4-5b11ec79314d")
