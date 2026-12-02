# Číselníky

`ruian_casti_obci.tsv` – části obcí z RÚIAN (kód, název, obec, kód obce, okres). Převzato z Mapy matrik
([ondrnovy/mapa-matrik](https://github.com/ondrnovy/mapa-matrik), `ciselniky/ruian_casti_obci.tsv`, stav k 12. 11. 2026).
Zdroj: ČÚZK, číselníky ISÚI (`UI_CAST_OBCE`, `UI_OBEC`, `UI_OKRES`, https://services.cuzk.cz/sestavy/cis/), otevřená
data pod licencí CC BY 4.0. Obnovení: zkopírovat aktuální soubor z Mapy matrik.

`tools/web.py` podle něj u stejnojmenných obcí pozná okres a soubory obcí na webu pojmenuje `<obec>-<okres>`.

`ruian_casti_obci_body.tsv` – definiční body částí obcí (kód, zeměpisná šířka a délka ve WGS84) pro mapu čtení na webu.
Zdroj: mapová služba ČÚZK RÚIAN, vrstva CastObce (https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/MapServer/11),
otevřená data pod licencí CC BY 4.0, stav k 1. 12. 2026. Obnovení: `python tools/ruian_body.py`.

`fary.tsv` – místa, kde se matriky vedly (farní kostel, evangelický kostel, synagoga nebo jiné sídlo židovské obce,
nemocnice, matriční úřad): fara, okres, zeměpisná šířka a délka, položka Wikidat, stav (`overeno`, nebo `navrh`
z `python tools/mista.py kostely`) a zdroj. Fara je obec, u fary se světcem i on („Žižkov – sv. Roch“), bez čísla
knihy, signatury a let (`nazev_fary` v `tools/web.py`); řádek platí pro všechny knihy fary a na pádu světce nezáleží.
Židovská obec, evangelická fara a civilní matrika mají druh za pomlčkou („Kolín – židovská obec“, „Pozděchov –
evangelická fara“, „Kralovice – civilní matrika“), aby se nepletly s katolickou farou téže obce (`fara_knihy`).
Mapa čtení dává zápisy bez dohledatelné obce k farnímu kostelu, ne do středu obce (pražské Nové Město má čtyři fary).
Souřadnice z Wikidat (CC0); návrh vybírá kostel světce z názvu fary (fara se světcem jiný nedostane), jinak nejbližší
zasvěcený kostel do 2 km od farní obce (u evangelické fary evangelický, u židovské obce synagoga); u středu velkého
města jen kostel světce.
Řádek platí pro faru toho jména ve všech archivech: jméno, které v různých archivech leží na různých místech (Čistá
u Rakovníka a u Litomyšle), návrh nedostane. Kde bod farní obce neodpovídá faře (Strahov RÚIAN v Praze nezná),
patří řádek doplnit ručně; `kostely` existující řádky nepřepisuje a návrhy far, které index už nemá, smaže.

`mista.tsv` – kam patří jméno obce, jak ho píšou zápisy jedné fary (fara = archiv/klíč fary, u knihy bez fary
archiv/kniha): kód části obce z RÚIAN (`obec:<kód>` u celé obce, `wikidata:<Q>` u místa mimo RÚIAN), název, okres,
souřadnice, stav a zdroj. Mapa čtení bere polohu odtud a odhaduje jen jména, která v tabulce ještě nejsou. Stavy:
`navrh` (odhad podle RÚIAN; `python tools/mista.py navrhni` ho přepočítá), `wikidata` (zaniklá osada, německé jméno,
místo za hranicí z `python tools/mista.py wikidata`), `chybi` (nenalezeno, zápisy leží u fary; „Wikidata nic“ ve
zdroji = Wikidata se už prohledala), `overeno` (zkontroloval člověk, ručně opravené souřadnice) a `fara` (místo nejde
určit, zápisy patří k faře); ověřené a „fara“ nikdo nepřepíše. Souřadnice míst z Wikidat (CC0).
