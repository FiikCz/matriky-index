"""Tabulka míst a farních kostelů pro mapu čtení.

    python tools/mista.py navrhni      # ciselniky/mista.tsv: každé jméno obce ze zápisů každé fary a kam patří
    python tools/mista.py wikidata     # jména, která RÚIAN nezná (stav „chybi“): návrh místa z Wikidat poblíž fary
    python tools/mista.py kostely      # ciselniky/fary.tsv: farní kostel každé fary z Wikidat

ciselniky/mista.tsv má řádek pro každou dvojici (fara, obec): fara = archiv/klíč fary (u knihy bez fary archiv/kniha),
obec = klíč jména obce, jak ho píšou zápisy (napsano = nejčastější tvar). Stav:
  navrh    odhad podle RÚIAN (tools/web.py, Umisteni.odhad); `navrhni` ho pokaždé přepočítá,
  wikidata místo mimo RÚIAN z Wikidat (zaniklá osada, německé jméno, místo za hranicí); `navrhni` ho nechá,
  chybi    místo se nenašlo; zápisy leží přibližně u fary,
  overeno  místo zkontroloval člověk (opravené ručně: misto, nazev, okres, lat, lon); nikdo ho nepřepíše,
  fara     místo nejde určit a zápisy patří k faře; nikdo ho nepřepíše.
misto je kód části obce z RÚIAN, „obec:<kód obce>“ u celé obce, nebo „wikidata:<Q>“. Web (tools/web.py) bere polohu
z tabulky a odhaduje jen u dvojic, které v ní ještě nejsou.

Wikidata (CC0) se ptají jedním dotazem po druhém s pauzou; souřadnice obcí z RÚIAN jsou z ciselniky/.
"""
import argparse
import collections
import csv
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import web  # noqa: E402

UA = {"User-Agent": "matriky-index-mapa/1.0 (https://github.com/pe-pan/matriky-index)"}
API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
PAUZA = 0.5  # s mezi dotazy na Wikidata
DO_FARY_KM = 25  # místo z Wikidat se bere jen do této vzdálenosti od fary
KOSTEL_KM = 2  # farní kostel se hledá do této vzdálenosti od bodu farní obce
DRZET = ("overeno", "fara", "wikidata")
NIC = "Wikidata nic"  # značka u místa „chybi“, které se už ve Wikidatech hledalo
SLOUPCE_FAR = ("farnost", "okres", "lat", "lon", "wikidata", "stav", "zdroj")


def knihy_indexu():
    """[(id knihy, archiv, jméno fary, klíče obcí knihy, řádky precteno, fara z převodu do Mapy matrik)] všech
    knih indexu."""
    out = []
    for meta_path in sorted(web.REPO.glob("knihy/*/*/kniha.yaml")):
        d = meta_path.parent
        archiv = d.parent.name
        if archiv == "testy":
            continue
        meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
        rows = [(r + [""])[:9] for r in web.read_tsv(d / "precteno.tsv") if len(r) >= 8]
        fara, jmeno = web.fara_knihy(archiv, d, meta)
        out.append((f"{archiv}/{d.name}", archiv, jmeno, web.obce_knihy(meta, rows, fara), rows, fara))
    return out


def umisteni(knihy, mista):
    return web.Umisteni([k[:4] for k in knihy], web.nacti_ruian(), web.nacti_polohy(), web.nacti_fary(), mista)


def zapis_tsv(path, sloupce, radky):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(sloupce)
        for r in radky:
            w.writerow([r.get(s, "") for s in sloupce])


def navrhni():
    knihy = knihy_indexu()
    stare = web.nacti_mista()
    drzene = {k: r for k, r in stare.items() if r["stav"] in DRZET}
    um = umisteni(knihy, drzene)
    napsano = collections.defaultdict(collections.Counter)
    dvojice = {}
    for i, (_, _, _, _, rows, _) in enumerate(knihy):
        fara = um.kontext(i)["fara"]
        for r in rows:
            for klic, nazev in web.obce_zapisu(r[3]).items():
                napsano[(fara, klic)][nazev] += 1
                dvojice.setdefault((fara, klic), i)
    radky = []
    for (fara, klic), i in dvojice.items():
        jak = napsano[(fara, klic)].most_common(1)[0][0]
        if (fara, klic) in drzene:
            radky.append({**drzene[(fara, klic)], "napsano": jak})
            continue
        bod, zdroj = um.obec(i, klic)
        bod_fary = um.kontext(i)["bod_fary"]
        if bod:
            km = f", {web.vzdalenost(bod, bod_fary):.0f} km od fary" if bod_fary else ""
            radky.append({"fara": fara, "obec": klic, "napsano": jak, "misto": bod[5], "nazev": bod[4],
                          "okres": bod[0], "lat": bod[2], "lon": bod[3], "stav": "navrh", "zdroj": f"{zdroj}{km}"})
        else:
            hledano = NIC in stare.get((fara, klic), {}).get("zdroj", "")
            radky.append({"fara": fara, "obec": klic, "napsano": jak, "stav": "chybi",
                          "zdroj": f"{zdroj}; {NIC} do {DO_FARY_KM} km od fary" if hledano else zdroj})
    radky.sort(key=lambda r: (r["fara"], r["obec"]))
    zapis_tsv(web.MISTA, web.SLOUPCE_MIST, radky)
    print(f"{web.MISTA}: {len(radky)} dvojic fara × obec,",
          ", ".join(f"{s} {n}" for s, n in collections.Counter(r["stav"] for r in radky).most_common()))


def dotaz(url, params, accept="application/json"):
    """JSON z Wikidat; po 429/503 počká podle Retry-After (nejvýš třikrát)."""
    for pokus in range(4):
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers={**UA, "Accept": accept})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                time.sleep(PAUZA)
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or pokus == 3:
                raise
            time.sleep(int(e.headers.get("Retry-After") or 30))
    return None


def cisty_nazev(text):
    """Jméno obce bez poznámek, nejistot a čísla domu: „Hoglova huť 7“ → „Hoglova huť“."""
    text = re.sub(r"\([^)]*\)|\[[^\]]*\]|[?„“…]", " ", text)
    return " ".join(re.sub(r"\s+(?:č\.\s*p\.|čp\.|č\.|Nr\.?|No\.?)?\s*\d.*$", "", text).split())


# Lidské sídlo (vesnice, osada …) nebo správní celek (obec v Česku je ve Wikidatech správní celek, ne sídlo).
MISTO_TRIDY = ("Q486972", "Q56061")
_sidla = {}


def je_sidlo(trida):
    """Je třída Wikidat sídlem nebo správním celkem? (Hraniční přechod Istebna–Bukovec není vesnice Istebna.)"""
    if trida not in _sidla:
        ask = " UNION ".join(f"{{ wd:{trida} wdt:P279* wd:{t} }}" for t in MISTO_TRIDY)
        odpoved = dotaz(SPARQL, {"query": f"ASK {{ {ask} }}", "format": "json"}, "application/sparql-results+json")
        _sidla[trida] = bool(odpoved and odpoved.get("boolean"))
    return _sidla[trida]


def misto_z_wikidat(nazev, bod_fary):
    """(id, název, lat, lon, km od fary) nejbližšího sídla jménem nazev do DO_FARY_KM od fary, nebo None."""
    ids = []
    for jazyk in ("cs", "de", "pl"):
        for x in dotaz(API, {"action": "wbsearchentities", "search": nazev, "language": jazyk, "uselang": "cs",
                             "type": "item", "limit": 10, "format": "json"}).get("search", []):
            if x["id"] not in ids:
                ids.append(x["id"])
    if not ids:
        return None
    entity = dotaz(API, {"action": "wbgetentities", "ids": "|".join(ids[:50]), "props": "labels|claims",
                         "languages": "cs|de|pl|en", "format": "json"}).get("entities", {})
    nejlepsi = None
    for q, e in entity.items():
        souradnice = (e.get("claims", {}).get("P625") or [{}])[0].get("mainsnak", {}).get("datavalue", {}).get("value")
        if not souradnice:
            continue
        bod = ("", "", souradnice["latitude"], souradnice["longitude"], "", "")
        km = web.vzdalenost(bod, bod_fary)
        tridy = [c.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id")
                 for c in e.get("claims", {}).get("P31", [])]
        if km <= DO_FARY_KM and (not nejlepsi or km < nejlepsi[4]) and any(t and je_sidlo(t) for t in tridy):
            stitky = e.get("labels", {})
            jmeno = next((stitky[j]["value"] for j in ("cs", "de", "pl", "en") if j in stitky), nazev)
            nejlepsi = (q, jmeno, round(souradnice["latitude"], 5), round(souradnice["longitude"], 5), km)
    return nejlepsi


def wikidata():
    knihy = knihy_indexu()
    mista = web.nacti_mista()
    um = umisteni(knihy, {k: r for k, r in mista.items() if r["stav"] in DRZET})
    fara_knihy = {}
    for i in range(len(knihy)):
        fara_knihy.setdefault(um.kontext(i)["fara"], i)
    chybi = [r for r in mista.values() if r["stav"] == "chybi" and NIC not in r["zdroj"]]
    nalezeno = 0
    for n, r in enumerate(chybi, 1):
        i = fara_knihy.get(r["fara"])
        bod_fary = um.kontext(i)["bod_fary"] if i is not None else None
        nazev = cisty_nazev(r["napsano"])
        if not bod_fary or len(nazev) < 3:
            continue
        try:
            nalez = misto_z_wikidat(nazev, bod_fary)
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"  {r['fara']} {nazev}: {e}", file=sys.stderr)
            continue
        if nalez:
            q, jmeno, lat, lon, km = nalez
            r.update({"misto": f"wikidata:{q}", "nazev": jmeno, "okres": "", "lat": lat, "lon": lon, "stav": "wikidata",
                      "zdroj": f"Wikidata {q} „{jmeno}“, {km:.0f} km od fary"})
            nalezeno += 1
        else:
            r["zdroj"] = f"{r['zdroj']}; {NIC} do {DO_FARY_KM} km od fary"
        if n % 25 == 0:
            zapis_tsv(web.MISTA, web.SLOUPCE_MIST, sorted(mista.values(), key=lambda x: (x["fara"], x["obec"])))
            print(f"  {n}/{len(chybi)}, nalezeno {nalezeno}", flush=True)
    zapis_tsv(web.MISTA, web.SLOUPCE_MIST, sorted(mista.values(), key=lambda x: (x["fara"], x["obec"])))
    print(f"{web.MISTA}: z {len(chybi)} chybějících míst nalezeno ve Wikidatech {nalezeno}")


SVETEC = re.compile(r"\bsv(?:at[éáý]\w*)?\.?\s+([A-ZČŘŠŽ][a-zá-ž]+)")
NE_KOSTEL = re.compile(r"kapl|synagog|modlitebn|boží muka|kříž(?!e)|hřbitov", re.I)
EVANG = re.compile(r"evang|sbor|toleranční", re.I)
# Katolický kostel nese zasvěcení; „Kostel Naproti“ v Čelákovicích je sbor jiné církve, ne farní kostel.
ZASVECENY = re.compile(r"svat|\bsv\.|Panny Marie|Nanebevzetí|Narození|Nejsvětější|Božího|Těla|Ducha|Proměnění"
                       r"|Povýšení|Jména", re.I)
VELKA_OBEC = 10  # obec s víc částmi je město: kostel u jejího středu by byl náhodný
STEJNA_FARA_KM = 5  # body jedné fary z různých archivů leží blíž; dál jde o dvě fary stejného jména


def kmen_patrona(jmeno):
    """Kmen světce ze jména fary, jak ho nese klíč fary („Žižkov – sv. Roch“ → „roch“, „Strahov – Nanebevzetí
    P. Marie“ → „nane“), jinak prázdné."""
    if " – " not in jmeno or not web._patron(jmeno.partition(" – ")[2]):
        return ""
    kmen = web.klic_fary(jmeno)[len(web.obec_fary(jmeno)) + 1:]
    return kmen.removeprefix("sv-")


def kostel(fara, bod, jen_svetec=False, patron=""):
    """(id, název, lat, lon, m od bodu obce) farního kostela, nebo None. Fara se světcem ve jméně (patron: kmen jeho
    jména) dostane jen jeho kostel; jinak kostel světce z popisu fary, nebo nejbližší zasvěcený kostel, u evangelické
    fary nejbližší evangelický (i toleranční modlitebna), u židovské obce nejbližší synagoga. S jen_svetec (bod je
    střed města) jen kostel světce."""
    zidovska = "židovská obec" in fara
    evangelicka = not zidovska and bool(EVANG.search(fara))
    vzor = ("synagog" if zidovska else "(^|[^a-zá-ž])(kostel|chrám|bazilika|katedrála)([^a-zá-ž]|$)|sbor"
            + ("|modlitebn" if evangelicka else ""))
    # Podle českého názvu, ne podle třídy stavby: procházení podtříd kostela v Praze nestihne časový limit dotazu.
    dotaz_sparql = f"""SELECT DISTINCT ?item ?nazev ?coord ?dist WHERE {{
      SERVICE wikibase:around {{ ?item wdt:P625 ?coord. bd:serviceParam wikibase:center "Point({bod[3]} {bod[2]})"^^geo:wktLiteral.
        bd:serviceParam wikibase:radius "{KOSTEL_KM}". bd:serviceParam wikibase:distance ?dist. }}
      ?item rdfs:label ?nazev. FILTER(LANG(?nazev) = "cs")
      FILTER(REGEX(?nazev, "{vzor}", "i"))
    }} ORDER BY ?dist"""
    vysledky = dotaz(SPARQL, {"query": dotaz_sparql, "format": "json"}, "application/sparql-results+json")
    kandidati = {}
    for v in vysledky["results"]["bindings"]:
        q, jmeno = v["item"]["value"].rsplit("/", 1)[1], v["nazev"]["value"]
        if q in kandidati or (not zidovska and NE_KOSTEL.search(jmeno)
                              and not (evangelicka and "modlitebn" in jmeno.lower())):
            continue
        lon, lat = map(float, re.findall(r"-?\d+\.?\d*", v["coord"]["value"])[:2])
        kandidati[q] = (q, jmeno, round(lat, 5), round(lon, 5), round(float(v["dist"]["value"]) * 1000))
    kandidati = list(kandidati.values())
    if zidovska:
        # Ve středu města se synagog najde víc a ta nejbližší ke středu nemusí patřit obci z názvu knihy.
        return kandidati[0] if kandidati and not jen_svetec else None
    kandidati = [k for k in kandidati if bool(EVANG.search(k[1])) == evangelicka]
    if patron:
        # Bod obce bývá jinde než fara (Strahov RÚIAN v Praze nezná): kostel jiného světce by byl jinde.
        return next((k for k in kandidati if patron in web.klic_obce(k[1])), None)
    if m := SVETEC.search(fara):
        kmen = web.klic_obce(m[1])[:4]
        jeho = [k for k in kandidati if kmen in web.klic_obce(k[1])]
        if jeho:
            return jeho[0]
    if jen_svetec:
        return None
    if not evangelicka:
        kandidati = [k for k in kandidati if ZASVECENY.search(k[1])] or kandidati
    return kandidati[0] if kandidati else None


def kostely():
    knihy = knihy_indexu()
    stare = {web.klic_fary(r[0]): dict(zip(SLOUPCE_FAR, r + [""] * len(SLOUPCE_FAR)))
             for r in web.read_tsv(web.FARY) if len(r) >= 4}
    for r in stare.values():
        r["stav"] = r["stav"] or "overeno"
    # Body far podle odhadu, bez navržených kostelů: z nich se pozná, které fary návrh mít smějí.
    um = web.Umisteni([k[:4] for k in knihy], web.nacti_ruian(), web.nacti_polohy(),
                      {f: b for f, b in web.nacti_fary().items() if stare[f]["stav"] != "navrh"}, web.nacti_mista())
    casti_obce = collections.Counter(b[1] for body in um.polohy[0].values() for b in body)
    body, popisy = collections.defaultdict(dict), {}
    for i, k in enumerate(knihy):
        kontext = um.kontext(i)
        if farnost := kontext["farnost"]:
            body[farnost].setdefault(k[1], kontext["bod_fary"])
            # Evangelickou faru prozradí někdy jen převod do Mapy matrik.
            popisy.setdefault(farnost, (kontext["jmeno_fary"], f"{kontext['jmeno_fary']} {k[5] or ''}"))
    fary, navrhy = {}, {}
    for farnost, podle_archivu in body.items():
        b = list(podle_archivu.values())
        # Řádek tabulky platí pro faru toho jména ve všech archivech: stejné jméno na různých místech (Svojšice
        # u Kolína a u Sušice) kostel nedostane.
        if not all(b) or any(web.vzdalenost(x, b[0]) > STEJNA_FARA_KM for x in b):
            continue
        if "civilní" in popisy[farnost][0]:
            continue  # matriční úřad v kostele nesídlil; jeho budovu zapisuje jen člověk
        if farnost in stare:
            navrhy[farnost] = stare[farnost]
        else:
            fary[farnost] = (*popisy[farnost], b[0])
    # Návrh fary, kterou index už nemá nebo která je víceznačná, odpadne; ověřené řádky zůstanou.
    stare = {f: r for f, r in stare.items() if r["stav"] != "navrh"} | navrhy
    nalezeno = 0
    for n, (farnost, (nazev, cela, bod)) in enumerate(sorted(fary.items()), 1):
        try:
            nalez = kostel(cela, bod, bod[5].startswith("obec:") and casti_obce[bod[1]] > VELKA_OBEC,
                           kmen_patrona(nazev))
        except (urllib.error.URLError, TimeoutError, KeyError) as e:
            print(f"  {nazev}: {e}", file=sys.stderr)
            continue
        if nalez:
            q, jmeno, lat, lon, m = nalez
            stare[farnost] = {"farnost": nazev, "okres": bod[0], "lat": lat, "lon": lon, "wikidata": q, "stav": "navrh",
                              "zdroj": f"Wikidata „{jmeno}“, {m} m od bodu obce {bod[4]}"}
            nalezeno += 1
        if n % 25 == 0:
            zapis_tsv(web.FARY, SLOUPCE_FAR, sorted(stare.values(), key=lambda r: r["farnost"]))
            print(f"  {n}/{len(fary)}, nalezeno {nalezeno}", flush=True)
    zapis_tsv(web.FARY, SLOUPCE_FAR, sorted(stare.values(), key=lambda r: r["farnost"]))
    print(f"{web.FARY}: z {len(fary)} far bez kostela nalezeno ve Wikidatech {nalezeno}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("prikaz", choices=("navrhni", "wikidata", "kostely"))
    {"navrhni": navrhni, "wikidata": wikidata, "kostely": kostely}[ap.parse_args().prikaz]()


if __name__ == "__main__":
    main()
