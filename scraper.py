"""Ty&Dar scraper.

Only imports individual fundraising campaigns with a real source page and at
least one source-published fundraising metric. Missing values stay NULL; this
script never invents amounts, dates, donors, or locations.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

LOG = logging.getLogger("tydar.scraper")

HEADERS = {
    "User-Agent": "TyDarRadar/2.0 (+https://tydarapp.vercel.app; campaign indexer)",
    "Accept-Language": "sk-SK,sk;q=0.9,cs-CZ;q=0.8,cs;q=0.7,en;q=0.5",
}

# Catalogue routes below were checked against the live public sites. We use
# charity/fundraising listings only, never organisation directory pages.
SOURCES: list[dict[str, Any]] = [
    {
        "platform": "donio.sk",
        "catalog_urls": ["https://donio.sk/prebiehajuce"],
        "country": "SK",
        "currency": "EUR",
        "link_pattern": re.compile(r"^https://(?:www\.)?donio\.sk/[a-z0-9][a-z0-9-]*/?$", re.I),
        "exclude": {"prebiehajuce", "dokoncene", "nastartuj-projekt", "o-nas", "kontakt", "prihlasenie", "registracia"},
    },
    {
        "platform": "donio.cz",
        "catalog_urls": ["https://donio.cz/probihajici"],
        "country": "CZ",
        "currency": "CZK",
        "link_pattern": re.compile(r"^https://(?:www\.)?donio\.cz/[a-z0-9][a-z0-9-]*/?$", re.I),
        "exclude": {"probihajici", "dokoncene", "komercni-projekty", "o-nas", "kontakt", "prihlaseni", "registrace"},
    },
    {
        "platform": "znesnaze21.cz",
        "catalog_urls": ["https://www.znesnaze21.cz/sbirky"],
        "country": "CZ",
        "currency": "CZK",
        "link_pattern": re.compile(r"^https://(?:www\.)?znesnaze21\.cz/sbirka/[a-z0-9-]+/?$", re.I),
        "exclude": set(),
    },
    {
        "platform": "darujme.cz",
        "catalog_urls": ["https://www.darujme.cz/projekty"],
        "country": "CZ",
        "currency": "CZK",
        "link_pattern": re.compile(r"^https://(?:www\.)?darujme\.cz/projekt/\d+/?$", re.I),
        "exclude": set(),
    },
]

WORLD_TERMS = {
    "ukraj": "Ukrajina",
    "gaza": "Gaza",
    "palest": "Palestína",
    "nepál": "Nepál",
    "nepal": "Nepál",
    "sýri": "Sýria",
    "syria": "Sýria",
    "afrik": "Afrika",
    "keň": "Keňa",
    "kenya": "Keňa",
    "india": "India",
    "indii": "India",
    "pakistan": "Pakistan",
    "tureck": "Turecko",
    "maroko": "Maroko",
    "zahranič": "Zahraničie",
    "zahranic": "Zahraničie",
}

CATEGORY_KEYWORDS = {
    "zvierata": ("zvier", "zvíř", "pes", "psí", "psik", "mačk", "kočk", "útul", "utul", "kone", "koní", "zvířat", "zvirat", "srnč", "koť", "kotě", "labk", "tlap"),
    "deti": ("dieťa", "dieťať", "deti", "dítě", "děti", "dcér", "dcera", "syn", "chlapec", "dievč", "holči", "rodin", "mami", "mamink", "otec", "otcov"),
    "vzdelavanie": ("škola", "skola", "škol", "vzděl", "vzdel", "študent", "student", "učeb", "učiteľ", "ucitel", "štipend", "stipend", "kurz", "knižnic", "knihovn"),
    "priroda": ("prírod", "prirod", "les", "strom", "ekolog", "krajina", "životné prostredie", "zivotni prostredi", "voda", "záchranná stanica", "zachranna stanice", "biodiverz"),
    "kriza": ("vojna", "vojnov", "humanit", "povod", "požiar", "pozar", "nehod", "úraz", "uraz", "chorob", "rakovin", "liečb", "lecba", "rehabilit", "operáci", "operaci", "nemoc", "zdrav", "bezdomov", "núdz", "nouz", "kríz", "kriz"),
}

CITY_SKIP = {
    "zahraničie", "zahranici", "slovensko", "česko", "cesko", "česká republika", "ceska republika",
    "svet", "život", "zivot", "pomoc", "rodina", "rodiny", "ľudia", "ludia", "všetci", "vsetci",
}


def make_session() -> requests.Session:
    session = requests.Session()
    retry = Retry(
        total=4,
        connect=4,
        read=4,
        backoff_factor=0.7,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=8)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(HEADERS)
    return session


def normalize_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("\xa0", " ").replace("\u202f", " ")).strip()


def parse_amount(raw: str | None) -> float | None:
    if not raw:
        return None
    value = re.sub(r"[^0-9,\.\-]", "", raw.replace("\xa0", " ").replace("\u202f", " ").replace(" ", ""))
    if not value:
        return None
    if "," in value and "." in value:
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")
    elif "," in value:
        tail = value.rsplit(",", 1)[-1]
        value = value.replace(",", ".") if len(tail) in (1, 2) else value.replace(",", "")
    elif "." in value:
        tail = value.rsplit(".", 1)[-1]
        if len(tail) == 3:
            value = value.replace(".", "")
    try:
        return float(value)
    except ValueError:
        return None


def first_meta(soup: BeautifulSoup, *selectors: tuple[str, str]) -> str | None:
    for attr, key in selectors:
        node = soup.find("meta", attrs={attr: key})
        if node and node.get("content"):
            return normalize_text(node.get("content"))
    return None


def extract_metrics(text: str, default_currency: str) -> dict[str, Any]:
    text = normalize_text(text)
    money = r"([0-9][0-9\s\u00a0\u202f.,]*)\s*(Kč|CZK|€|EUR)?"
    raised_match = re.search(r"(?:Vybr[aá]no|Z[ií]sk[aá]n[eé]|Z[ií]sk[aá]no|Vyzbieran[eé]|Vyzb[ií]ran[eé])\s*" + money, text, re.I)
    raised = parse_amount(raised_match.group(1)) if raised_match else None
    currency = default_currency
    if raised_match and raised_match.group(2):
        currency = "EUR" if raised_match.group(2) in ("€", "EUR") else "CZK"

    target_match = None
    if raised_match:
        # Read the target only from the same amount statement, never from an
        # unrelated number elsewhere on the campaign page.
        suffix = text[raised_match.end():raised_match.end() + 120]
        # A target is accepted only when the following amount has an explicit
        # currency marker. This prevents "od 73 darcov" being parsed as a goal.
        target_match = re.search(
            r"\b(?:z|od)\s*([0-9][0-9\s\u00a0\u202f.,]*?)\s*(?:Kč|CZK|€|EUR)(?=$|[\s.,0-9%])",
            suffix,
            re.I,
        )
    target = parse_amount(target_match.group(1)) if target_match and target_match.group(1) else None

    days_match = re.search(
        r"(?:zbýv[aá]|zbývaj[ií]|do ukončen(?:ia|[ií])|do ukoncen(?:ia|[ií])|konč[ií]\s+za|konci\s+za|zost[aá]va|zost[aá]vaj[uú])\s*(\d+)\s*(?:dn[iíůy]|de[nň]|d[eě]n|dny|dní|d[uú]ň|dni)",
        text,
        re.I,
    )
    days_left = int(days_match.group(1)) if days_match else None

    donor_patterns = (
        r"(?:od\s+|darcovia\s+|dárc[ií]\s+|darc[ií]\s+|přispělo\s+|přispěli\s+|prispelo\s+|prispeli\s+)([0-9][0-9\s\u00a0\u202f]*)\s*(?:darcov|dárc[uů]|prispievateľov|přispěvatel[uů]|podporovatel[uů]|ľudí|lidí|lid[eé])?",
        r"([0-9][0-9\s\u00a0\u202f]*)\s*(?:darcov|dárc[uů]|prispievateľov|přispěvatel[uů]|podporovatel[uů]|ľudí|lidí|lid[eé])",
        r"(?:Darcovia|Dárc[ií]|Darc[ií])\s*([0-9][0-9\s\u00a0\u202f]*)",
    )
    donors = None
    for pattern in donor_patterns:
        donor_match = re.search(pattern, text, re.I)
        if donor_match:
            val = parse_amount(donor_match.group(1))
            if val is not None:
                donors = int(val)
                break

    return {
        "raised_amount": raised,
        "target_amount": target,
        "currency": currency,
        "days_left": days_left,
        "donors_count": donors,
    }


def extract_city(soup: BeautifulSoup, title: str, platform: str, body_text: str) -> str:
    """Use explicit place text where available; otherwise return unknown."""
    if platform == "znesnaze21.cz":
        lines = [normalize_text(line) for line in soup.get_text("\n", strip=True).splitlines()]
        try:
            idx = next(i for i, line in enumerate(lines) if line.casefold() == title.casefold())
        except StopIteration:
            idx = -1
        if idx >= 0:
            for candidate in lines[idx + 1:idx + 5]:
                low = candidate.casefold()
                if not candidate or len(candidate) > 70:
                    continue
                if any(x in low for x in ("sbírku organizuje", "sbirku organizuje", "dárc", "darcu", "rodina a děti", "život bez bariér")):
                    continue
                if re.fullmatch(r"[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][A-Za-zÁ-ž .'-]{1,55}", candidate):
                    return candidate

    # Donio does not expose a dedicated city field on every page. We only
    # accept a candidate that is explicitly present in source text; geocoding
    # below must then confirm it is a Czech/Slovak settlement.
    candidates = re.findall(
        r"\b(?:z|ze|v|ve|u)\s+([A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][A-Za-zÁ-ž.'-]+(?:\s+[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][A-Za-zÁ-ž.'-]+){0,2})",
        body_text[:5000],
    )
    for candidate in candidates:
        candidate = normalize_text(candidate).strip(".,:;()")
        if candidate.casefold() not in CITY_SKIP and len(candidate) >= 3:
            return candidate
    return "Lokalita neuvedená"


def classify_campaign(title: str, summary: str, story: str) -> str | None:
    text = f"{title} {summary} {story[:3000]}".casefold()
    scores = {category: sum(1 for word in words if word in text) for category, words in CATEGORY_KEYWORDS.items()}
    best = max(scores, key=scores.get)
    # If none of the five supported categories has evidence in the source text,
    # skip the page instead of arbitrarily labelling it as a crisis fundraiser.
    return best if scores[best] else None


def detect_world_country(text: str) -> str | None:
    lowered = text.casefold()
    for token, label in WORLD_TERMS.items():
        if token in lowered:
            return label
    return None


def extract_story(soup: BeautifulSoup, title: str, description: str | None) -> str:
    main = soup.find("main") or soup.find("article") or soup.body or soup
    paragraphs = []
    for node in main.find_all(["p", "h2", "h3", "li"]):
        value = normalize_text(node.get_text(" ", strip=True))
        if len(value) >= 35 and value.casefold() != title.casefold():
            if not any(skip in value.casefold() for skip in ("cookies", "ochrana osobních údajů", "ochrana osobnych udajov", "přihlásit", "prihlásiť")):
                paragraphs.append(value)
    story = "\n\n".join(dict.fromkeys(paragraphs))
    if len(story) < 40:
        story = description or normalize_text(main.get_text(" ", strip=True))
    return story[:16000]


def extract_campaign(soup: BeautifulSoup, url: str, source: dict[str, Any]) -> dict[str, Any] | None:
    title_node = soup.find("h1")
    title = normalize_text(title_node.get_text(" ", strip=True)) if title_node else first_meta(soup, ("property", "og:title"))
    if not title:
        return None

    description = first_meta(soup, ("property", "og:description"), ("name", "description"))
    story = extract_story(soup, title, description)
    if len(story) < 25:
        return None

    body_text = normalize_text((soup.find("main") or soup.body or soup).get_text(" ", strip=True))
    metrics = extract_metrics(body_text[:9000], source["currency"])
    # A true fundraising value is the minimum proof that this is a concrete
    # fundraising page, rather than a generic organisation profile.
    if metrics["raised_amount"] is None:
        return None

    lowered = body_text.casefold()
    closed_markers = (
        "sbírka je uzavřena", "sbirka je uzavrena", "sbírka byla ukončena", "sbirka byla ukoncena",
        "výzva je ukončená", "vyzva je ukoncena", "kampaň sa skončila", "kampan sa skoncila",
        "ukončená sbírka", "ukoncena sbirka",
    )
    status = "completed" if any(marker in lowered for marker in closed_markers) else "active"

    image_url = first_meta(soup, ("property", "og:image"))
    if image_url:
        image_url = urljoin(url, image_url)
    else:
        image = (soup.find("main") or soup.body or soup).find("img", src=True)
        image_url = urljoin(url, image["src"]) if image else None

    summary = description or ""
    if len(summary) < 35:
        first_paragraph = next((p for p in story.splitlines() if len(p.strip()) >= 40), "")
        summary = first_paragraph or story[:240]
    summary = summary[:500]

    world_city = detect_world_country(f"{title} {summary} {story[:2500]}")
    city = extract_city(soup, title, source["platform"], story)
    country = source["country"]
    if world_city and any(term in f"{title} {summary}".casefold() for term in ("ukrajin", "gaza", "nepál", "nepal", "zahrani", "afrik", "keň", "keny", "palest")):
        country = "WORLD"
        city = world_city

    category = classify_campaign(title, summary, story)
    if category is None:
        return None
    recipient_type = "organizacia" if any(word in f"{title} {summary}".casefold() for word in ("útul", "utul", "spolek", "spolok", "nadac", "organizac", "škola", "skola", "centrum", "klub")) else "clovek"
    parsed = urlparse(url)
    canonical_host = parsed.netloc.lower()
    if canonical_host.startswith("www."):
        canonical_host = canonical_host[4:]
    canonical_url = urlunparse(("https", canonical_host, parsed.path.rstrip("/"), "", "", ""))
    slug = hashlib.sha256(canonical_url.encode("utf-8")).hexdigest()[:20]

    return {
        "external_id": f"{source['platform']}:{slug}",
        "source_platform": source["platform"],
        "source_url": canonical_url,
        "title": title[:300],
        "summary": summary,
        "full_story": story,
        "image_url": image_url,
        "category": category,
        "recipient_type": recipient_type,
        "country": country,
        "city": city[:150],
        "currency": metrics["currency"],
        "target_amount": metrics["target_amount"],
        "raised_amount": metrics["raised_amount"],
        "days_left": metrics["days_left"],
        "donors_count": metrics["donors_count"],
        "status": status,
    }


def geocode_city(session: requests.Session, city: str, country: str, cache: dict[str, str | None]) -> str | None:
    if country == "WORLD" or not city or city == "Lokalita neuvedená" or city.casefold() in CITY_SKIP:
        return None
    key = f"{country}:{city.casefold()}"
    if key in cache:
        return cache[key]
    country_code = "sk" if country == "SK" else "cz"
    try:
        response = session.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": city, "countrycodes": country_code, "format": "jsonv2", "limit": 3, "addressdetails": 1},
            timeout=15,
        )
        response.raise_for_status()
        results = response.json()
        point = None
        for result in results:
            address = result.get("address", {})
            place_type = (result.get("addresstype") or result.get("type") or "").casefold()
            if any(k in address for k in ("city", "town", "village", "municipality", "hamlet")) or place_type in ("city", "town", "village", "municipality", "hamlet"):
                point = f"POINT({float(result['lon'])} {float(result['lat'])})"
                break
        cache[key] = point
        time.sleep(1.05)
        return point
    except Exception as exc:
        LOG.warning("Geokódovanie lokality %s zlyhalo: %s", city, exc)
        cache[key] = None
        time.sleep(1.05)
        return None


def canonical_candidate(url: str, catalog_url: str, source: dict[str, Any]) -> str | None:
    absolute = urljoin(catalog_url, url)
    parsed = urlparse(absolute)
    if parsed.scheme != "https":
        return None
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/")
    absolute = urlunparse(("https", host, path, "", "", ""))
    if not source["link_pattern"].match(absolute):
        return None
    slug = path.rsplit("/", 1)[-1].casefold()
    if slug in source["exclude"]:
        return None
    # Darujme's project detail pages are campaign-level pages; organisation
    # directories and donor challenges are deliberately excluded.
    return absolute


def collect_candidate_links(soup: BeautifulSoup, catalog_url: str, source: dict[str, Any]) -> set[str]:
    links: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        candidate = canonical_candidate(anchor["href"], catalog_url, source)
        if candidate:
            links.add(candidate)
    return links


def scrape_source(session: requests.Session, supabase: Any, source: dict[str, Any], geocode_cache: dict[str, str | None], max_items: int = 60) -> dict[str, Any]:
    platform = source["platform"]
    LOG.info("--- Zdroj: %s ---", platform)
    links: set[str] = set()
    successful_catalogs = 0

    for catalog_url in source["catalog_urls"]:
        try:
            response = session.get(catalog_url, timeout=25)
            response.raise_for_status()
            successful_catalogs += 1
            soup = BeautifulSoup(response.text, "html.parser")
            found = collect_candidate_links(soup, response.url, source)
            links.update(found)
            LOG.info("%s: katalóg %s — %d kandidátov", platform, response.url, len(found))
        except requests.RequestException as exc:
            LOG.error("%s: katalóg sa nepodarilo načítať (%s): %s", platform, catalog_url, exc)

    if not successful_catalogs or not links:
        LOG.error("%s: katalóg sa načítal, ale neobsahuje rozpoznané odkazy na kampane. Možná zmena HTML štruktúry.", platform)
        return {"platform": platform, "ok": False, "candidates": len(links), "saved": 0, "completed": 0, "errors": 1}

    saved = 0
    completed = 0
    errors = 0
    for link in sorted(links)[:max_items]:
        try:
            response = session.get(link, timeout=25)
            if response.status_code == 404:
                continue
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            record = extract_campaign(soup, response.url, source)
            if not record:
                continue
            record["location"] = geocode_city(session, record["city"], record["country"], geocode_cache)
            now = datetime.now(timezone.utc).isoformat()
            record["last_seen_at"] = now
            record["updated_at"] = now
            supabase.table("campaigns").upsert(record, on_conflict="external_id").execute()
            if record["status"] == "completed":
                completed += 1
            else:
                saved += 1
            LOG.info("%s [%s] %s — raised=%s target=%s donors=%s days=%s", platform, record["status"], record["title"], record["raised_amount"], record["target_amount"], record["donors_count"], record["days_left"])
            time.sleep(0.35)
        except (requests.RequestException, ValueError, KeyError) as exc:
            errors += 1
            LOG.warning("%s: chyba pri spracovaní %s: %s", platform, link, exc)
        except Exception as exc:  # Includes Supabase/PostgREST errors; continue with the other pages.
            errors += 1
            LOG.exception("%s: uloženie %s zlyhalo: %s", platform, link, exc)

    LOG.info("%s: kandidáti=%d, aktívne uložené/aktualizované=%d, ukončené=%d, chyby=%d", platform, len(links), saved, completed, errors)
    return {"platform": platform, "ok": True, "candidates": len(links), "saved": saved, "completed": completed, "errors": errors}


def main() -> int:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(asctime)s %(levelname)s %(message)s")
    database_url = os.getenv("SUPABASE_URL", "").strip()
    service_key = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
    if not database_url or not service_key:
        LOG.error("Chýba SUPABASE_URL alebo SUPABASE_SERVICE_KEY v prostredí.")
        return 2

    try:
        from supabase import create_client
    except ImportError:
        LOG.error("Chýba balík supabase. Nainštaluj requirements.txt.")
        return 2

    client = create_client(database_url, service_key)
    session = make_session()
    geocode_cache: dict[str, str | None] = {}
    results = [scrape_source(session, client, source, geocode_cache) for source in SOURCES]
    active_sources = sum(1 for result in results if result["ok"])
    if not active_sources:
        LOG.error("Zlyhali všetky katalógy; databáza nebola aktualizovaná.")
        return 1

    totals = {
        "saved": sum(result["saved"] for result in results),
        "completed": sum(result["completed"] for result in results),
        "errors": sum(result.get("errors", 0) for result in results),
    }
    LOG.info("Hotovo. Katalógy OK: %d/%d; aktívne: %d; ukončené: %d; chyby: %d", active_sources, len(SOURCES), totals["saved"], totals["completed"], totals["errors"])
    if totals["saved"] + totals["completed"] == 0:
        LOG.error("Nenašla sa žiadna zbierka s overiteľnými údajmi. Databáza zostala nezmenená; skontroluj logy a parser.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
