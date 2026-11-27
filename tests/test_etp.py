import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from etp import et0_penman_monteith, wind_10m_to_2m, extraterrestrial_radiation  # noqa: E402
import build_data  # noqa: E402


class FaoExamples(unittest.TestCase):
    def test_wind_conversion_example14(self):
        # FAO-56 exemple 14 : 3,2 m/s à 10 m -> 2,4 m/s à 2 m
        self.assertAlmostEqual(wind_10m_to_2m(3.2), 2.4, places=1)

    def test_ra_example8(self):
        # FAO-56 exemple 8 : 20°S, 3 septembre (jour 246) -> Ra = 32,2
        self.assertAlmostEqual(extraterrestrial_radiation(-20, 246), 32.2, delta=0.1)

    def test_et0_example18_brussels(self):
        # FAO-56 exemple 18 : Bruxelles, 6 juillet -> ET0 = 3,9 mm/jour
        et0, est = et0_penman_monteith(
            tmin=12.3, tmax=21.5, lat=50.8, alt=100, doy=187,
            rs=22.07, u2=2.078, rh_min=63, rh_max=84)
        self.assertAlmostEqual(et0, 3.9, delta=0.05)
        self.assertEqual(est, [])

    def test_estimates_are_flagged(self):
        et0, est = et0_penman_monteith(tmin=20, tmax=29, lat=-21.3, alt=20, doy=330)
        self.assertGreater(et0, 3)
        self.assertLess(et0, 7)
        self.assertEqual(set(est), {"humidité", "rayonnement", "vent"})


class Parsing(unittest.TestCase):
    RR = ("NUM_POSTE;NOM_USUEL;LAT;LON;ALTI;AAAAMMJJ;RR;QRR;TN;QTN;TX;QTX;TM;QTM;FFM;QFFM\n"
          "97418110;GILLOT-AEROPORT;-20.892;55.528;8;20261125;1.2;1;22.1;1;29.4;1;25.6;1;5.1;1\n"
          "97499999;STATION VIDE;-21.0;55.5;100;20261125;0;1;;;;;;;;\n")
    AUTRES = ("NUM_POSTE;NOM_USUEL;LAT;LON;ALTI;AAAAMMJJ;UN;QUN;UX;QUX;UM;QUM;GLOT;QGLOT;ETPMON;QETPMON;ETPGRILLE;QETPGRILLE\n"
              "97418110;GILLOT-AEROPORT;-20.892;55.528;8;20261125;55;1;88;1;70;1;2450;1;;;;\n")

    def test_merge_and_compute(self):
        rows = build_data.merge_rows(build_data.read_csv_text(self.RR),
                                     build_data.read_csv_text(self.AUTRES))
        stations = build_data.build_stations(rows, keep_days=60)
        by_id = {s["id"]: s for s in stations}
        gillot = by_id["97418110"]["days"][0]
        self.assertEqual(gillot["src"], "calc")
        self.assertEqual(gillot["est"], [])
        self.assertGreater(gillot["etp"], 3)
        vide = by_id["97499999"]["days"][0]
        self.assertIsNone(vide["etp"])
        self.assertIsNone(vide["src"])

    def test_published_value_wins(self):
        autres = self.AUTRES.replace("2450;1;;;;", "2450;1;4.7;1;;")
        rows = build_data.merge_rows(build_data.read_csv_text(self.RR),
                                     build_data.read_csv_text(autres))
        day = {s["id"]: s for s in build_data.build_stations(rows, 60)}["97418110"]["days"][0]
        self.assertEqual(day["etp"], 4.7)
        self.assertEqual(day["src"], "mf")


class Names(unittest.TestCase):
    def test_pretty(self):
        self.assertEqual(build_data.pretty_name("LE DIMITILE_SAPC"), "Le Dimitile (SAPC)")
        self.assertEqual(build_data.pretty_name("LIGNE-PARADIS - CIRAD"), "Ligne-Paradis (CIRAD)")
        self.assertEqual(build_data.pretty_name("PLAINE DES PALMISTES"), "Plaine des Palmistes")


if __name__ == "__main__":
    unittest.main()
