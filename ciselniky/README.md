# Číselníky

`ruian_casti_obci.tsv` – části obcí z RÚIAN (kód, název, obec, kód obce, okres). Převzato z Mapy matrik
([ondrnovy/mapa-matrik](https://github.com/ondrnovy/mapa-matrik), `ciselniky/ruian_casti_obci.tsv`, stav k 12. 11. 2026).
Zdroj: ČÚZK, číselníky ISÚI (`UI_CAST_OBCE`, `UI_OBEC`, `UI_OKRES`, https://services.cuzk.cz/sestavy/cis/), otevřená
data pod licencí CC BY 4.0. Obnovení: zkopírovat aktuální soubor z Mapy matrik.

`tools/web.py` podle něj u stejnojmenných obcí pozná okres a soubory obcí na webu pojmenuje `<obec>-<okres>`.

`ruian_casti_obci_body.tsv` – definiční body částí obcí (kód, zeměpisná šířka a délka ve WGS84) pro mapu čtení na webu.
Zdroj: mapová služba ČÚZK RÚIAN, vrstva CastObce (https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/MapServer/11),
otevřená data pod licencí CC BY 4.0, stav k 1. 12. 2026. Obnovení: `python tools/ruian_body.py`.

`fary.tsv` – farní kostely (farnost jako v `kniha.yaml`, okres, zeměpisná šířka a délka, položka Wikidat) pro fary,
jejichž zápisy obec neuvádějí a jejichž obec je velká: mapa čtení dá zápisy ke kostelu, ne do středu obce (pražské
Nové Město má čtyři fary). Souřadnice z Wikidat (CC0), stav k 1. 12. 2026.
