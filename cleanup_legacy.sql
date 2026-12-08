-- PREHLAD ZASTARANYCH/ZLYCH ZAZNAMOV
-- Najprv spusti iba tento SELECT a skontroluj vysledok.
-- Mazanie je zamerne zakomentovane; databazu bez kontroly nemenime.

SELECT id, external_id, source_platform, source_url, title, status
FROM public.campaigns
WHERE external_id IN (
    'dobryanjel.sk:system-pomoci',
    'dobryandel.cz:system-pomoci',
    'clovekvtisni.cz:skutecna-pomoc-svet',
    'magna.sk:humanitarna-pomoc',
    'clovekvohrozeni.sk:pomoc-vo-svete',
    'slobodazvierat.sk:utulok'
)
OR source_url ~* '^https?://(www\.)?darujme\.(cz|sk)/(organizace|organizacie)/'
ORDER BY source_platform, title;

/*
-- AŽ PO KONTROLE VÝSLEDKU SELECTU môžeš odkomentovať tento blok:
BEGIN;
DELETE FROM public.campaigns
WHERE external_id IN (
    'dobryanjel.sk:system-pomoci',
    'dobryandel.cz:system-pomoci',
    'clovekvtisni.cz:skutecna-pomoc-svet',
    'magna.sk:humanitarna-pomoc',
    'clovekvohrozeni.sk:pomoc-vo-svete',
    'slobodazvierat.sk:utulok'
)
OR source_url ~* '^https?://(www\.)?darujme\.(cz|sk)/(organizace|organizacie)/';
COMMIT;
*/
