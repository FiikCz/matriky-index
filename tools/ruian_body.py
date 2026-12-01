"""Definiční body částí obcí z RÚIAN do ciselniky/ruian_casti_obci_body.tsv (kod, lat, lon ve WGS84).

    python tools/ruian_body.py

Zdroj: mapová služba ČÚZK RÚIAN (vrstva CastObce), otevřená data pod licencí CC BY 4.0; ČÚZK souřadnice převede do
WGS84 sám (outSR=4326). Body potřebuje tools/web.py pro mapu čtení; obnovit stačí, když přibudou části obcí
v ciselniky/ruian_casti_obci.tsv.
"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

VRSTVA = "https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/MapServer/11/query"
CIL = Path(__file__).resolve().parent.parent / "ciselniky" / "ruian_casti_obci_body.tsv"
STRANKA = 5000


def stahni(posun):
    dotaz = urllib.parse.urlencode({"where": "1=1", "outFields": "kod", "returnGeometry": "true", "outSR": 4326,
                                    "orderByFields": "kod", "resultOffset": posun, "resultRecordCount": STRANKA,
                                    "f": "json"})
    with urllib.request.urlopen(f"{VRSTVA}?{dotaz}", timeout=120) as r:
        data = json.load(r)
    if "error" in data:
        raise SystemExit(f"ČÚZK: {data['error']}")
    return data.get("features", [])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    body, posun = {}, 0
    while True:
        prvky = stahni(posun)
        for p in prvky:
            g = p.get("geometry") or {}
            if "x" in g and "y" in g:
                body[int(p["attributes"]["kod"])] = (round(g["y"], 5), round(g["x"], 5))
        if len(prvky) < STRANKA:
            break
        posun += STRANKA
        time.sleep(1)
    CIL.write_text("kod\tlat\tlon\n" + "".join(f"{k}\t{la}\t{lo}\n" for k, (la, lo) in sorted(body.items())),
                   encoding="utf-8", newline="\n")
    print(f"{CIL}: {len(body)} částí obcí")


if __name__ == "__main__":
    main()
