"""Crée preview.html : le site avec les données embarquées (pour un aperçu en un seul fichier)."""
import os
root = os.path.join(os.path.dirname(__file__), "..")
html = open(os.path.join(root, "site", "index.html"), encoding="utf-8").read()
data = open(os.path.join(root, "site", "data", "etp.json"), encoding="utf-8").read().replace("</", "<\\/")
tag = '<script id="embedded-data" type="application/json">null</script>'
assert tag in html
out = os.path.join(root, "preview.html")
open(out, "w", encoding="utf-8").write(html.replace(tag, tag.replace("null", data)))
print("->", out)
