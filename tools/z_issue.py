"""Převod issue z formuláře „Nové čtení“ na data v knihy/ (pro workflow cteni-z-issue.yml).

    python -I tools/z_issue.py <událost issues (JSON)> <složka pro pr.md a chyby.md>

Pole „Knihy a zápisy“: řádek s odkazem na knihu na portálu archivu (nebo <archiv>/<kniha> knihy, která v indexu
je), u nové knihy za odkazem název a roky; pod ním zápisy té knihy, sloupce oddělené tabulátorem: snimek, datum,
typ, obec, osoby, ostatni, jistota. Sloupec cetl je u všech zápisů text pole „Kdo a čím četl“, odkaz zůstává prázdný.

Text issue je nedůvěryhodný: skript z něj jen zapisuje do knihy/<archiv>/<kniha>/ (složka vzniká z odkazu podle
vzorů níže, nikdy z volného textu) a co z něj vrací do komentářů, escapuje.
Návratový kód: 0 převedeno (pr.md), 1 chyby ve formuláři (chyby.md), 2 issue není z formuláře, nic se nedělá.
"""
import html
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
KNIHY = ROOT / "knihy"
HLAVICKA = ["snimek", "datum", "typ", "obec", "osoby", "ostatni", "jistota", "cetl", "odkaz"]
POLE_ZAPISY = "Knihy a zápisy"
POLE_CETL = "Kdo a čím četl"
MAX_ZAPISU = 10000
ZWSP = "​"

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# (archiv, vzor odkazu, složka z id, kanonická url z id). Id je celé id knihy na portálu; složka nové knihy se
# odvodí z id stejně jako u knih, které už v indexu jsou.
PORTALY = [
    ("soapraha", re.compile(r"ebadatelna\.soapraha\.cz/(?:d/|pages/MatrikaPage/matrikaId/)(\d+)"),
     lambda i: i, "https://ebadatelna.soapraha.cz/pages/MatrikaPage/matrikaId/{}"),
    ("mza", re.compile(r"mza\.cz/actapublica/matrika/detail/(\d+)"),
     lambda i: i, "https://www.mza.cz/actapublica/matrika/detail/{}"),
    ("familysearch", re.compile(r"familysearch\.org/(?:[a-z]{2}/)?search/film/(\d{6,9})"),
     lambda i: i.zfill(9), "https://www.familysearch.org/search/film/{}"),
    ("portafontium", re.compile(r"portafontium\.eu/register/(soap-pn/[a-z0-9]+(?:-[a-z0-9]+)*)(?=[/?#]|$)"),
     lambda i: i.split("/")[1], "https://www.portafontium.eu/register/{}"),
    ("soatrebon", re.compile(r"digi\.ceskearchivy\.cz/(\d+)(?=[/?#]|$)"),
     lambda i: i, "https://digi.ceskearchivy.cz/{}"),
    ("vca", re.compile(rf"aron\.vychodoceskearchivy\.cz/apu/({UUID})", re.I),
     lambda i: i[:8].lower(), "https://aron.vychodoceskearchivy.cz/apu/{}"),
    ("zaopava", re.compile(rf"digi\.archives\.cz/da/(?:permalink\?xid=|permalink/|vysledekDetail/)({UUID})", re.I),
     lambda i: i[:8].lower(), "https://digi.archives.cz/da/permalink?xid={}"),
    ("ahmp", re.compile(r"katalog\.ahmp\.cz/pragapublica/permalink\?xid=([0-9a-f]{32})", re.I),
     lambda i: i[:8].lower(), "https://katalog.ahmp.cz/pragapublica/permalink?xid={}"),
]
ARCHIV_KNIHA = re.compile(r"^([a-z]+)/([A-Za-z0-9][A-Za-z0-9._-]{0,79})(?=\s|$)")
ROKY = re.compile(r"\b(1[0-9]{3})\s*[–-]\s*(1[0-9]{3})\b")
DATUM = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def bezpecne(text):
    """Text z issue do komentáře: bez HTML, bez označení lidí (@) a odkazů na issues (#)."""
    return html.escape(str(text)).replace("@", "@" + ZWSP).replace("#", "#" + ZWSP)


def pole_formulare(telo):
    """{nadpis pole: text} z těla issue, které GitHub skládá z formuláře jako „### Nadpis\\n\\ntext“."""
    telo = (telo or "").replace("\r\n", "\n")
    return {m[1].strip(): m[2].strip() for m in re.finditer(r"^### (.+?)\n(.*?)(?=^### |\Z)", telo, re.S | re.M)}


def id_z_odkazu(text):
    """(archiv, id, složka, kanonická url) podle prvního známého odkazu v textu, jinak None."""
    for archiv, vzor, slozka, url in PORTALY:
        if m := vzor.search(text):
            ident = m[1].zfill(9) if archiv == "familysearch" else m[1].lower()
            return archiv, ident, slozka(m[1]), url.format(ident)
    return None


def knihy_v_indexu():
    """{(archiv, id knihy na portálu): složka} knih, které už v indexu jsou; složka se z url odvodit nemusí."""
    znamo = {}
    for ky in KNIHY.glob("*/*/kniha.yaml"):
        try:
            meta = yaml.safe_load(ky.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        if isinstance(meta, dict) and (z := id_z_odkazu(str(meta.get("url") or ""))) and z[0] == ky.parent.parent.name:
            znamo.setdefault((z[0], z[1]), ky.parent.name)
    return znamo


def radky_tsv(p):
    if not p.exists():
        return set()
    return {"\t".join(c.strip() for c in r.split("\t")[:7]) for r in p.read_text(encoding="utf-8").splitlines()[1:]}


def nacti(zapisy, znamo):
    """Rozdělí pole „Knihy a zápisy“ na knihy. Vrací ([kniha], [chyba]); kniha = dict archiv, kniha, nova, nazev,
    roky, url, radky."""
    knihy, chyby, kniha = [], [], None
    text = re.sub(r"^```[a-z]*\n|\n```$", "", zapisy.strip())
    for n, radek in enumerate(text.split("\n"), 1):
        if not radek.strip():
            continue
        bunky = radek.split("\t")
        while len(bunky) > 7 and not bunky[-1].strip():
            bunky.pop()
        if len(bunky) >= 6:
            if bunky[0].strip().lower() in ("snimek", "snímek"):
                continue
            if kniha is None:
                chyby.append(f"řádek {n}: zápis bez knihy – nad zápisy patří řádek s odkazem na knihu")
            elif len(bunky) != 7:
                chyby.append(f"řádek {n}: {len(bunky)} sloupců místo 7 (snimek, datum, typ, obec, osoby, ostatni, "
                             f"jistota): {radek[:80]}")
            else:
                kniha["radky"].append([b.strip() for b in bunky])
            continue
        radek = radek.strip()
        if m := ARCHIV_KNIHA.match(radek):
            if not (KNIHY / m[1] / m[2] / "kniha.yaml").exists():
                chyby.append(f"řádek {n}: kniha {m[0]} v indexu není – u nové knihy napište odkaz na portál archivu")
                kniha = None
                continue
            kniha = {"archiv": m[1], "kniha": m[2], "nova": False, "radky": []}
        elif z := id_z_odkazu(radek):
            archiv, ident, slozka, url = z
            popis = re.sub(r"https?://\S+", " ", radek).strip(" \t|,;:–-")
            if (archiv, ident) in znamo:
                kniha = {"archiv": archiv, "kniha": znamo[(archiv, ident)], "nova": False, "radky": []}
            elif not popis:
                chyby.append(f"řádek {n}: kniha {archiv}/{slozka} v indexu ještě není – za odkaz napište její název "
                             f"a roky (např. „Poděbrady 71, Z 1893–1909“)")
                kniha = None
                continue
            else:
                r = ROKY.search(popis)
                kniha = {"archiv": archiv, "kniha": slozka, "nova": True, "nazev": popis,
                         "roky": f"{r[1]}–{r[2]}" if r else "", "url": url, "radky": []}
        elif re.search(r"https?://", radek):
            chyby.append(f"řádek {n}: odkaz na knihu se nepodařilo rozpoznat – použijte adresu knihy na portálu "
                         f"archivu (eBadatelna, Acta Publica, ARON, FamilySearch, Porta fontium …) nebo "
                         f"<archiv>/<kniha> z indexu: {radek[:80]}")
            kniha = None
            continue
        else:
            chyby.append(f"řádek {n}: není to odkaz na knihu ani zápis se sloupci oddělenými tabulátorem: "
                         f"{radek[:80]}")
            continue
        stejna = next((k for k in knihy if (k["archiv"], k["kniha"]) == (kniha["archiv"], kniha["kniha"])), None)
        if stejna:
            kniha = stejna
        else:
            knihy.append(kniha)
    return knihy, chyby


def zapis(knihy, cetl, cislo):
    """Zapíše knihy do knihy/; vrací {(archiv, kniha): (přidáno, už v indexu)}."""
    vysledek = {}
    for k in knihy:
        d = KNIHY / k["archiv"] / k["kniha"]
        d.mkdir(parents=True, exist_ok=True)
        if k["nova"] and not (d / "kniha.yaml").exists():
            pole = {"archiv": k["archiv"], "kniha": k["kniha"], "nazev": k["nazev"], "roky": k["roky"],
                    "url": k["url"],
                    "poznamka": f"zápisy z formuláře Nové čtení (issue #{cislo}); jen vybrané zápisy, ne celá kniha"}
            (d / "kniha.yaml").write_text(
                "".join(f"{p}: {json.dumps(h, ensure_ascii=False)}\n" for p, h in pole.items() if h),
                encoding="utf-8", newline="\n")
        tsv = d / "precteno.tsv"
        stare = radky_tsv(tsv)
        nove = [r for r in k["radky"] if "\t".join(r) not in stare]
        if nove:
            if not tsv.exists():
                tsv.write_text("\t".join(HLAVICKA) + "\n", encoding="utf-8", newline="\n")
            obsah = tsv.read_text(encoding="utf-8")
            if not obsah.endswith("\n"):
                obsah += "\n"
            obsah += "".join("\t".join(r + [cetl, ""]) + "\n" for r in nove)
            tsv.write_text(obsah, encoding="utf-8", newline="\n")
        vysledek[(k["archiv"], k["kniha"])] = (len(nove), len(k["radky"]) - len(nove))
    return vysledek


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    udalost, ven = Path(sys.argv[1]), Path(sys.argv[2])
    issue = json.loads(udalost.read_text(encoding="utf-8"))["issue"]
    cislo, autor = int(issue["number"]), str(issue["user"]["login"])
    pole = pole_formulare(issue.get("body"))
    if POLE_ZAPISY not in pole:
        print("issue není z formuláře Nové čtení (chybí pole „Knihy a zápisy“)")
        return 2
    ven.mkdir(parents=True, exist_ok=True)
    cetl = " ".join(pole.get(POLE_CETL, "").split())
    knihy, chyby = nacti(pole[POLE_ZAPISY], knihy_v_indexu())
    if not DATUM.search(cetl):
        chyby.append(f"pole „{POLE_CETL}“ potřebuje jméno, čím se četlo a datum čtení, např. "
                     f"„Jan Novák + claude-opus-5-5/xhigh 2026-11-05“ (je tam: „{cetl[:80]}“)")
    pocet = sum(len(k["radky"]) for k in knihy)
    if not pocet and not chyby:
        chyby.append("ve formuláři není žádný zápis")
    if pocet > MAX_ZAPISU:
        chyby.append(f"{pocet} zápisů – víc než {MAX_ZAPISU} pošlete prosím jako pull request")
    if chyby:
        (ven / "chyby.md").write_text("\n".join(f"- {bezpecne(c)}" for c in chyby) + "\n", encoding="utf-8")
        print("\n".join(chyby))
        return 1
    vysledek = zapis(knihy, cetl, cislo)
    tabulka = ["| kniha | přidáno | už v indexu | |", "|---|---|---|---|"]
    for k in knihy:
        pridano, bylo = vysledek[(k["archiv"], k["kniha"])]
        popis = f"nová kniha: {bezpecne(k['nazev'])}" if k["nova"] else ""
        tabulka.append(f"| {k['archiv']}/{k['kniha']} | {pridano} | {bylo} | {popis.replace('|', '/')} |")
    pr = [f"Zápisy z formuláře Nové čtení v issue #{cislo} (přispěvatel: {bezpecne(autor)}), převedené automaticky.",
          "", *tabulka, "", f"Četl: {bezpecne(cetl)}", "", f"<!-- prispevatel-issue: {bezpecne(autor)} -->",
          f"Closes #{cislo}"]
    (ven / "pr.md").write_text("\n".join(pr) + "\n", encoding="utf-8")
    print("\n".join(pr))
    return 0


if __name__ == "__main__":
    sys.exit(main())
