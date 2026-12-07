import os
import re
import json
import time
import urllib.parse
import requests
from bs4 import BeautifulSoup
from supabase import create_client, Client
import google.generativeai as genai

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("gemini-2.5-flash")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "sk-SK,sk;q=0.9,cs-CZ;q=0.8,cs;q=0.7"
}

SOURCES = [
    {
        "platform": "donio.sk",
        "catalog_urls": ["https://www.donio.sk/pribehy"],
        "country": "SK",
        "currency": "EUR",
        "recipient_default": "clovek",
        "link_pattern": r"^https://www\.donio\.sk/[a-z0-9-]+$",
        "exclude": ["pribehy", "o-nas", "kontakt", "blog", "login", "registracia", "faq", "podmienky", "gdpr", "pre-firmy"]
    },
    {
        "platform": "donio.cz",
        "catalog_urls": ["https://www.donio.cz/pribehy"],
        "country": "CZ",
        "currency": "CZK",
        "recipient_default": "clovek",
        "link_pattern": r"^https://www\.donio\.cz/[a-z0-9-]+$",
        "exclude": ["pribehy", "o-nas", "kontakt", "blog", "login", "registrace", "faq", "podminky", "gdpr", "pro-firmy"]
    },
    {
        "platform": "ludialudom.sk",
        "catalog_urls": ["https://www.ludialudom.sk/vyzvy"],
        "country": "SK",
        "currency": "EUR",
        "recipient_default": "clovek",
        "link_pattern": r"^https://www\.ludialudom\.sk/vyzvy/detail/.+",
        "exclude": []
    },
    {
        "platform": "znesnaze21.cz",
        "catalog_urls": ["https://www.znesnaze21.cz/sbirky"],
        "country": "CZ",
        "currency": "CZK",
        "recipient_default": "clovek",
        "link_pattern": r"^https://www\.znesnaze21\.cz/sbirka/.+",
        "exclude": []
    },
    {
        "platform": "darujme.sk",
        "catalog_urls": ["https://www.darujme.sk/vyzvy/", "https://www.darujme.sk/organizacie/"],
        "country": "SK",
        "currency": "EUR",
        "recipient_default": "organizacia",
        "link_pattern": r"^https://(www\.)?darujme\.sk/(vyzva|organizacia)/.+",
        "exclude": []
    },
    {
        "platform": "darujme.cz",
        "catalog_urls": ["https://www.darujme.cz/projekty", "https://www.darujme.cz/organizace"],
        "country": "CZ",
        "currency": "CZK",
        "recipient_default": "organizacia",
        "link_pattern": r"^https://www\.darujme\.cz/(projekt|vyzva|organizace)/.+",
        "exclude": []
    }
]

EVERGREEN_PROGRAMS = [
    {
        "external_id": "dobryanjel.sk:system-pomoci",
        "source_platform": "dobryanjel.sk",
        "source_url": "https://www.dobryanjel.sk/chcem-pomahat/",
        "title": "Pravidelná mesačná pomoc rodinám s deťmi v ťažkej chorobe (Dobrý anjel)",
        "summary": "Systém Dobrý anjel rozdeľuje príspevky darcov do posledného centa rodinám po celom Slovensku, kde dieťa alebo rodič bojuje so závažným ochorením.",
        "full_story": "Dobrý anjel spája ľudí, ktorí chcú pravidelne pomáhať rodinám v núdzi na Slovensku. Príspevky sa posielajú rodinám každý mesiac v plnej výške.",
        "image_url": "https://images.unsplash.com/photo-1511895426328-dc8714191300?auto=format&fit=crop&w=800&q=80",
        "category": "deti",
        "recipient_type": "organizacia",
        "country": "SK",
        "city": "Celé Slovensko",
        "location": None,
        "currency": "EUR"
    },
    {
        "external_id": "dobryandel.cz:system-pomoci",
        "source_platform": "dobryandel.cz",
        "source_url": "https://www.dobryandel.cz/chci-pomahat/",
        "title": "Pravidelná pomoc rodinám s dětmi v těžké životní situaci (Dobrý anděl)",
        "summary": "Dobrý anděl každý měsíc rozděluje příspěvky dárců do posledního haléře rodinám v Česku, které zasáhla vážná nemoc dítěte nebo rodiče.",
        "full_story": "Příspěvky Dobrých andělů pomáhají rodinám pokrýt náklady na léčbu, speciální stravu, rehabilitace i běžný chod domácnosti během léčby.",
        "image_url": "https://images.unsplash.com/photo-1511895426328-dc8714191300?auto=format&fit=crop&w=800&q=80",
        "category": "deti",
        "recipient_type": "organizacia",
        "country": "CZ",
        "city": "Celé Česko",
        "location": None,
        "currency": "CZK"
    },
    {
        "external_id": "clovekvtisni.cz:skutecna-pomoc-svet",
        "source_platform": "clovekvtisni.cz",
        "source_url": "https://www.skutecnapomoc.cz/",
        "title": "Školy, pitná voda a humanitární pomoc ve světě (Skutečná pomoc)",
        "summary": "Člověk v tísni pomáhá se stavbou škol, přístupem k pitné vodě a obživou v rozvojových zemích i s humanitární pomocí na Ukrajině.",
        "full_story": "Skutečná pomoc umožňuje darovat konkrétní a ověřenou pomoc do zahraničí – od školních pomůcek a vzdělávání dětí až po krizovou pomoc zasaženým komunitám.",
        "image_url": "https://images.unsplash.com/photo-1488521787991-ed7bbaae773c?auto=format&fit=crop&w=800&q=80",
        "category": "vzdelavanie",
        "recipient_type": "organizacia",
        "country": "WORLD",
        "city": "Zahraničie · Afrika, Ázia a Ukrajina",
        "location": None,
        "currency": "CZK"
    },
    {
        "external_id": "magna.sk:humanitarna-pomoc",
        "source_platform": "magna.sk",
        "source_url": "https://www.magna.sk/darujte/",
        "title": "Zdravotnícka a humanitárna pomoc deťom v krízových oblastiach (MAGNA)",
        "summary": "Slovenská humanitárna organizácia MAGNA poskytuje lekársku starostlivosť, lieky a výživu deťom v humanitárnych krízach a rozvojových krajinách.",
        "full_story": "Tímy MAGNA pôsobia priamo v teréne v zahraničí, kde pomáhajú podvyživeným a chorým deťom a budujú zdravotnícku pomoc pre komunity v núdzi.",
        "image_url": "https://images.unsplash.com/photo-1542810634-71277d95dcbb?auto=format&fit=crop&w=800&q=80",
        "category": "kriza",
        "recipient_type": "organizacia",
        "country": "WORLD",
        "city": "Zahraničie · Humanitárne misie",
        "location": None,
        "currency": "EUR"
    },
    {
        "external_id": "clovekvohrozeni.sk:pomoc-vo-svete",
        "source_platform": "clovekvohrozeni.sk",
        "source_url": "https://clovekvohrozeni.sk/podporte-nas/",
        "title": "Vzdelávanie a rozvojová pomoc v zahraničí (Človek v ohrození)",
        "summary": "Slovenská organizácia Človek v ohrození podporuje prístup detí ku kvalitnému vzdelaniu, bezpečie a obnovu po humanitárnych krízach v zahraničí.",
        "full_story": "Projekty sa zameriavajú na vzdelávanie, komunitný rozvoj a humanitárnu pomoc ľuďom zasiahnutým konfliktami a klimatickými zmenami mimo Slovenska.",
        "image_url": "https://images.unsplash.com/photo-1509062522246-3755977927d7?auto=format&fit=crop&w=800&q=80",
        "category": "vzdelavanie",
        "recipient_type": "organizacia",
        "country": "WORLD",
        "city": "Zahraničie · Vzdelávanie a krízy",
        "location": None,
        "currency": "EUR"
    },
    {
        "external_id": "slobodazvierat.sk:utulok",
        "source_platform": "slobodazvierat.sk",
        "source_url": "https://slobodazvierat.sk/podporte-nas/",
        "title": "Starostlivosť o zachránené a opustené zvieratá (Sloboda zvierat)",
        "summary": "Najväčší slovenský útulok ročne zachráni stovky týraných a opustených psov a mačiek. Príspevok pomáha pokryť krmivo, očkovanie a veterinárne operácie.",
        "full_story": "Sloboda zvierat prevádzkuje útulok a sieť regionálnych centier, ktoré zabezpečujú záchranu a adopciu zvierat.",
        "image_url": "https://images.unsplash.com/photo-1548199973-03cce0bbc87b?auto=format&fit=crop&w=800&q=80",
        "category": "zvierata",
        "recipient_type": "organizacia",
        "country": "SK",
        "city": "Bratislava",
        "location": "POINT(17.0715 48.1812)",
        "currency": "EUR"
    }
]

def geocode_city(city: str, country: str):
    """Prevedie nazov mesta v CZ/SK na GPS suradnice cez OpenStreetMap Nominatim."""
    if country == "WORLD" or not city or any(w in city.lower() for w in ["celé slovensko", "celé česko", "zahraničie", "neznáme", "celá sr", "celá čr"]):
        return None
    try:
        country_name = "Slovakia" if country == "SK" else "Czech Republic"
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": f"{city}, {country_name}", "format": "json", "limit": 1},
            headers={"User-Agent": "TyDarRadarBot/1.0"},
            timeout=10
        )
        data = resp.json()
        if data:
            lat = float(data[0]["lat"])
            lon = float(data[0]["lon"])
            time.sleep(1.1)
            return f"POINT({lon} {lat})"
    except Exception as e:
        print(f"Chyba geokodovania pre {city}: {e}")
    return None

def analyze_with_ai(title: str, raw_text: str, source_country: str, default_recipient: str) -> dict:
    """Vytiahne scope ('LOCAL' alebo 'WORLD'), lokalitu/krajinu, kategoriu a 2-vetove zhrnutie."""
    prompt = f"""
    Analyzuj nasledujuci text charitativnej zbierky (zdrojova krajina: {source_country}) a vrat CISTY JSON bez markdownu.
    Nazov: {title}
    Text: {raw_text[:2500]}

    Vrat JSON s tymito klucmi:
    - "scope": "WORLD" ak ide o zahranicnu pomoc / humanitarnu pomoc / vzdelavanie / misiu v inej krajine mimo {source_country} (napr. Ukrajina, Afrika, India, Gaza, rozvojove krajiny), inak "LOCAL"
    - "city": ak je scope "WORLD", napis nazov cielovej krajiny alebo regionu (napr. "Ukrajina", "Keňa", "Zahraničie"); ak je "LOCAL", napis najpresnejsie mesto alebo obec v {source_country} (alebo "Celé Slovensko" / "Celé Česko")
    - "category": presne jedna z hodnot: "zvierata", "deti", "seniori", "kriza", "priroda", "vzdelavanie"
    - "recipient_type": "clovek" (konkretny clovek/rodina) alebo "organizacia" (utulok, nadacia, obec, skola, humanitarna organizacia)
    - "summary": ludske, prirodzene zhrnutie v 2 kratkych vetach bez klise a bez zmienky o AI (v jazyku povodneho textu)
    """
    try:
        response = model.generate_content(prompt)
        clean = response.text.strip().removeprefix("```json").removesuffix("```").strip()
        return json.loads(clean)
    except Exception as e:
        print(f"AI chyba pri '{title}': {e}")
        return {
            "scope": "LOCAL",
            "city": "Celé Slovensko" if source_country == "SK" else "Celé Česko",
            "category": "kriza",
            "recipient_type": default_recipient,
            "summary": raw_text[:190].strip() + "..."
        }

def seed_evergreen_programs():
    for prog in EVERGREEN_PROGRAMS:
        prog_copy = dict(prog)
        prog_copy["status"] = "active"
        supabase.table("campaigns").upsert(prog_copy, on_conflict="external_id").execute()
    print(f"Overenych {len(EVERGREEN_PROGRAMS)} dlhodobych a zahranicnych programov pomoci.")

def scrape_source(src: dict, max_new_per_source: int = 10):
    platform = src["platform"]
    print(f"--- Spracovavam zdroj: {platform} ---")
    candidate_links = set()

    for cat_url in src["catalog_urls"]:
        try:
            resp = requests.get(cat_url, headers=HEADERS, timeout=15)
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.find_all("a", href=True):
                full_url = urllib.parse.urljoin(cat_url, a["href"]).split("?")[0].rstrip("/")
                slug = full_url.split("/")[-1]
                if slug in src["exclude"]:
                    continue
                if re.match(src["link_pattern"], full_url):
                    candidate_links.add(full_url)
        except Exception as e:
            print(f"Chyba pri nacitani katalogu {cat_url}: {e}")

    print(f"Najdenych {len(candidate_links)} odkazov na {platform}")
    added_count = 0

    for link in list(candidate_links):
        if added_count >= max_new_per_source:
            break

        ext_id = f"{platform}:{link.split('/')[-1]}"
        existing = supabase.table("campaigns").select("id").eq("external_id", ext_id).execute()
        if existing.data:
            continue

        try:
            page = requests.get(link, headers=HEADERS, timeout=15)
            if page.status_code != 200:
                continue
            psoup = BeautifulSoup(page.text, "html.parser")
            og_title = psoup.find("meta", property="og:title")
            og_desc = psoup.find("meta", property="og:description")
            og_img = psoup.find("meta", property="og:image")

            if not og_title or not og_desc:
                continue

            title = og_title["content"].split("|")[0].split("–")[0].strip()
            raw_desc = og_desc["content"].strip()
            image_url = og_img["content"] if og_img else ""

            if len(title) < 5 or len(raw_desc) < 20:
                continue

            ai_data = analyze_with_ai(title, raw_desc, src["country"], src["recipient_default"])
            is_world = str(ai_data.get("scope", "LOCAL")).upper() == "WORLD"
            final_country = "WORLD" if is_world else src["country"]
            point_wkt = None if is_world else geocode_city(ai_data["city"], src["country"])

            record = {
                "external_id": ext_id,
                "source_platform": platform,
                "source_url": link,
                "title": title,
                "summary": ai_data["summary"],
                "full_story": raw_desc,
                "image_url": image_url,
                "category": ai_data["category"],
                "recipient_type": ai_data.get("recipient_type", src["recipient_default"]),
                "country": final_country,
                "city": ai_data["city"],
                "location": point_wkt,
                "currency": src["currency"],
                "days_left": 14,
                "status": "active"
            }
            supabase.table("campaigns").upsert(record, on_conflict="external_id").execute()
            added_count += 1
            print(f"[{platform}] Ulozena ({final_country}): {title} ({ai_data['city']})")
            time.sleep(1.2)
        except Exception as e:
            print(f"Chyba pri detaile {link}: {e}")

if __name__ == "__main__":
    seed_evergreen_programs()
    for source in SOURCES:
        scrape_source(source, max_new_per_source=10)
    print("Aktualizacia vsetkych CZ/SK a zahranicnych zdrojov dokoncena.")
