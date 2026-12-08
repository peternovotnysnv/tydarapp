from bs4 import BeautifulSoup

from scraper import extract_campaign, extract_metrics, classify_campaign, canonical_candidate, SOURCES


def test_parse_czk_amounts_and_donors():
    result = extract_metrics("Vybráno 885 155 Kč z 890 000 Kč / Zbývá 128 dnů / 1 144 dárců", "CZK")
    assert result["raised_amount"] == 885155
    assert result["target_amount"] == 890000
    assert result["days_left"] == 128
    assert result["currency"] == "CZK"
    assert result["donors_count"] == 1144


def test_parse_donio_euro_metrics_without_target():
    result = extract_metrics("Získané 1 649 € od 73 darcov. Do ukončenia 37 dní", "EUR")
    assert result["raised_amount"] == 1649
    assert result["target_amount"] is None
    assert result["donors_count"] == 73
    assert result["days_left"] == 37
    assert result["donors_count"] == 73
    assert result["currency"] == "EUR"


def test_no_invented_days_or_target():
    result = extract_metrics("Vybráno 20 000 Kč. Přispělo 35 lidí", "CZK")
    assert result["raised_amount"] == 20000
    assert result["target_amount"] is None
    assert result["days_left"] is None
    assert result["donors_count"] == 35


def test_znesnaze_detail_extracts_concrete_campaign():
    html = """
    <html><head><meta property='og:description' content='Pomozte rodině zvládnout náročnou situaci.'>
    <meta property='og:image' content='https://cdn.example.test/photo.jpg'></head><body>
    <main><h1>Zlom vteřiny změnil vše. Pomozte rodině</h1><p>Hradec Králové</p>
    <p>Sbírku organizuje David Novák</p><p>Vybráno 885 155 Kč z 890 000 Kč</p>
    <p>Zbývá 128 dnů</p><p>1 144 dárců</p>
    <p>Rodina potřebuje prostředky na rehabilitace a každodenní starostlivosť.</p></main>
    </body></html>
    """
    source = {"platform": "znesnaze21.cz", "country": "CZ", "currency": "CZK"}
    record = extract_campaign(BeautifulSoup(html, "html.parser"), "https://www.znesnaze21.cz/sbirka/test", source)
    assert record is not None
    assert record["raised_amount"] == 885155
    assert record["target_amount"] == 890000
    assert record["days_left"] == 128
    assert record["donors_count"] == 1144
    assert record["city"] == "Hradec Králové"
    assert record["source_url"] == "https://znesnaze21.cz/sbirka/test"


def test_categories_are_limited_to_five_supported_values():
    categories = {classify_campaign("Psí útulek", "Krmivo pre zvieratá", "Pomoc mačkám")}
    assert categories <= {"zvierata", "deti", "vzdelavanie", "kriza", "priroda"}


def test_parse_donio_compact_goal_and_percent():
    result = extract_metrics("Získané 28 397 €z 150 000 €18 %", "EUR")
    assert result["raised_amount"] == 28397
    assert result["target_amount"] == 150000
    assert result["currency"] == "EUR"


def test_detail_without_financial_metrics_is_not_imported():
    html = """
    <html><head><meta property='og:description' content='Pomoc a podpora pre rodinu v ťažkej situácii.'></head>
    <body><main><h1>Príbeh rodiny</h1><p>Konkrétny príbeh, ktorý prosí o pomoc a podporu.</p></main></body></html>
    """
    source = {"platform": "donio.sk", "country": "SK", "currency": "EUR"}
    record = extract_campaign(BeautifulSoup(html, "html.parser"), "https://donio.sk/pribeh-rodiny", source)
    assert record is None


def test_unclassifiable_story_is_not_arbitrarily_labelled_as_crisis():
    assert classify_campaign("Komunitný projekt", "Podpora miestnej iniciatívy", "Ďakujeme všetkým podporovateľom.") is None


def test_catalog_link_filter_accepts_campaigns_and_excludes_org_directories():
    znesnaze = next(source for source in SOURCES if source["platform"] == "znesnaze21.cz")
    darujme = next(source for source in SOURCES if source["platform"] == "darujme.cz")
    assert canonical_candidate("/sbirka/konkretna-zbierka", "https://www.znesnaze21.cz/sbirky", znesnaze) == "https://znesnaze21.cz/sbirka/konkretna-zbierka"
    assert canonical_candidate("https://www.darujme.cz/projekt/12345", "https://www.darujme.cz/projekty", darujme) == "https://darujme.cz/projekt/12345"
    assert canonical_candidate("https://www.darujme.cz/organizace/12345", "https://www.darujme.cz/projekty", darujme) is None
