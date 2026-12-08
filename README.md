# Ty&Dar — opravená verzia

Táto verzia opravuje hlavné príčiny, pre ktoré pôvodná aplikácia nevykazovala reálne zbierky:

- scraper už nevkladá napevno zadané „evergreen“ programy ani všeobecné profily organizácií;
- zdroje sú obmedzené na konkrétne katalógy zbierok: Donio.sk, Donio.cz, Znesnáze21.cz a projekty Darujme.cz;
- cieľ, vyzbieraná suma, počet darcov a termín sa ukladajú iba vtedy, keď ich stránka skutočne zverejní; chýbajúce hodnoty ostanú `NULL`;
- záznamy sa aktualizujú podľa stabilného identifikátora, nie iba pri prvom importe;
- odstraňuje sa pevne nastavených 14 dní a falošné ukážkové dáta vo frontende;
- frontend zobrazuje jasnú chybu pri nedostupnej databáze a už neprepne potichu do demo režimu;
- opravené je rozlišovanie filtrov CZ/SK/WORLD a newsletter sa zapisuje cez bezpečnú databázovú funkciu;
- opravený je Service Worker a PWA manifest.

## Overené zdroje a obmedzenia

Použité katalógy sú verejné stránky so samostatnými stránkami konkrétnych zbierok. ĽudiaĽuďom.sk zatiaľ nie je zapojené: jeho aktuálny zoznam je načítavaný dynamicky a stabilný dátový endpoint nebol v tejto oprave potvrdený. Darujme.cz sa číta cez `/projekty` a stránky `/projekt/<id>`; adresáre organizácií sa zámerne nesťahujú.

Scraper je založený na HTML stránkach, nie na oficiálnych API. Ak prevádzkovateľ webu zmení štruktúru stránky alebo začne blokovať automatizovaný prístup, daný zdroj môže vyžadovať úpravu parsera. Import preto vypíše počty kandidátov, chyby a uložené záznamy do GitHub Actions logu. Nezverejnené hodnoty sa nenahrádzajú odhadom. Ak sa lokalita nedá spoľahlivo určiť alebo príbeh nemožno bezpečne zaradiť do jednej z piatich kategórií, zbierka sa nezaradí do geografického výberu; nebude jej domyslená vzdialenosť ani kategória.

## Nasadenie

1. Rozbaľ tento balík a nahraj obsah do koreňového priečinka repozitára `peternovotnysnv/tydarapp` na vetvu `main`. Zachovaj priečinok `.github/workflows` a `assets`.
2. V Supabase otvor **SQL Editor** a spusti celý súbor `schema.sql`. Je navrhnutý ako opakovateľná migrácia pre existujúcu tabuľku.
3. V súbore `cleanup_legacy.sql` najprv spusti iba `SELECT`. Skontroluj výsledok. Mazací blok je zakomentovaný zámerne; odkomentuj ho až po potvrdení, že ide iba o staré generické profily/ukážkové programy.
4. V GitHub → Settings → Secrets and variables → Actions nastav:
   - `SUPABASE_URL` = `https://hndfkltyjamokwmodzxg.supabase.co`
   - `SUPABASE_SERVICE_KEY` = tajný `service_role`/secret kľúč zo Supabase
5. **Nikdy nevkladaj `SUPABASE_SERVICE_KEY` do `index.html`.** Frontend používa iba verejný `sb_publishable_...` kľúč z pôvodnej projektovej dokumentácie. Ak si tento kľúč v Supabase medzičasom zmenil, aktualizuj `SUPABASE_ANON_KEY` v `index.html`.
6. Po nahratí súborov spusti GitHub Actions workflow **Aktualizacia zbierok TyDar** ručne cez **Run workflow**. Ďalšie spustenia sú naplánované každých 6 hodín.
7. Ak je Vercel napojený na vetvu `main`, frontend sa nasadí automaticky po pushnutí zmien.

`GEMINI_API_KEY` už nie je potrebný. AI sa odstránila zo spracovania základných polí, pretože pôvodný model vedel dopĺňať domyslené kategórie/lokality a nebol zdrojom finančných údajov.

## Newsletter

Prihlásenie sa ukladá do `newsletter_subscribers` cez RPC `subscribe_newsletter`. Samotné automatické rozosielanie e-mailov ešte nie je aktivované — na to treba pripojiť e-mailového poskytovateľa a jeho tajné kľúče. Rozhranie to preto aj výslovne uvádza a netvrdí, že e-mail už bol odoslaný.

## Testy

Lokálne:

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python -m py_compile scraper.py
```

Frontendový JavaScript bol skontrolovaný cez `node --check`. Automatické testy scraperu zahŕňajú parsovanie CZK/EUR súm, termínu, počtu darcov, extrakciu lokality a povolené kategórie.

## Dôležité kľúče

`sb_publishable_...` je určený pre klientsku aplikáciu a musí byť chránený pravidlami RLS. Tajný `service_role` kľúč patrí výlučne do GitHub Actions Secrets. V tomto balíku nie sú žiadne tajné serverové kľúče.
