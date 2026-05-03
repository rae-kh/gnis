"""
Fetch og:image, og:title, and article body text from article source URLs.
Stores results in articles.image_url, articles.scraped_title, articles.content.

Usage:
    python enrich_images.py              # up to 500 unenriched articles
    python enrich_images.py --limit 100
    python enrich_images.py --all        # no limit
    python enrich_images.py --retitle    # re-scrape even if already set
    python enrich_images.py --content-only  # only scrape missing content
"""

import ipaddress
import os
import re
import socket
import sys
import time
import urllib.parse

import psycopg2
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

LIMIT        = None if "--all" in sys.argv else int(
    sys.argv[sys.argv.index("--limit") + 1] if "--limit" in sys.argv else 500)
RETITLE      = "--retitle" in sys.argv
CONTENT_ONLY = "--content-only" in sys.argv
DELAY        = 0.35
TIMEOUT      = 9
HEADERS      = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# CSS selectors tried in order to find the article body
ARTICLE_SELECTORS = [
    "article",
    "[itemprop='articleBody']",
    ".article-body", ".article__body", ".article_body", ".article-content",
    ".story-body", ".story__body", ".story-content",
    ".entry-content", ".post-content", ".post-body",
    ".body-content", ".page-content", ".main-content",
    "#article-body", "#story-body", "#content-body",
    "main",
]

# Patterns that mark a paragraph as boilerplate (skip it)
BOILERPLATE = re.compile(
    r"(subscribe|newsletter|cookie|advertisement|all rights reserved|"
    r"sign up|log in|register|follow us|share this|click here|"
    r"terms of (use|service)|privacy policy|read more|loading\.\.\.)",
    re.I,
)


def _proxy_safe(url: str) -> bool:
    """Return False if the URL would be rejected by the image proxy (SSRF check)."""
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        ip = ipaddress.ip_address(socket.gethostbyname(parsed.hostname))
        return not (ip.is_private or ip.is_loopback or ip.is_reserved)
    except socket.gaierror:
        return True  # DNS temporarily unavailable — allow
    except Exception:
        return False


def get_db():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"), user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"), host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


BOT_SIGNALS = [
    "just a moment", "checking your browser", "please wait",
    "ddos protection", "cloudflare ray id", "enable javascript and cookies",
    "cf-browser-verification", "access denied", "403 forbidden",
    "captcha", "are you a human", "robot check",
]

def is_bot_page(soup, raw_html: str) -> bool:
    """Return True if the page is a bot-protection / challenge page."""
    title = (soup.title.string or "") if soup.title else ""
    sample = (title + " " + raw_html[:2000]).lower()
    return any(sig in sample for sig in BOT_SIGNALS)


def extract_paragraphs(soup):
    """Return clean paragraph text from the article body, up to ~4000 chars."""
    # Try specific article containers first
    container = None
    for sel in ARTICLE_SELECTORS:
        container = soup.select_one(sel)
        if container:
            break

    source = container if container else soup

    paras = []
    for p in source.find_all("p"):
        text = p.get_text(" ", strip=True)
        # Skip short or boilerplate paragraphs
        if len(text) < 60:
            continue
        if BOILERPLATE.search(text):
            continue
        paras.append(text)
        if sum(len(t) for t in paras) >= 4000:
            break

    return "\n\n".join(paras)


def scrape_page(url):
    """Return (image_url, title, body_text) from a URL."""
    try:
        origin = "/".join(url.split("/")[:3])
        hdrs   = {**HEADERS, "Referer": origin + "/"}
        r = requests.get(url, timeout=TIMEOUT, headers=hdrs, allow_redirects=True)
        if "text/html" not in r.headers.get("content-type", ""):
            return None, None, None
        soup = BeautifulSoup(r.text, "html.parser")
        if is_bot_page(soup, r.text):
            return None, None, None

        # ── Image ─────────────────────────────────────────────────────────────
        image = None
        for attr, name in [
            ("property", "og:image"),
            ("name",     "twitter:image"),
            ("name",     "twitter:image:src"),
            ("property", "og:image:secure_url"),
        ]:
            tag = soup.find("meta", {attr: name})
            if tag and str(tag.get("content", "")).startswith("http"):
                image = tag["content"]
                break

        # ── Title ─────────────────────────────────────────────────────────────
        title = None
        for attr, name in [("property", "og:title"), ("name", "twitter:title")]:
            tag = soup.find("meta", {attr: name})
            if tag and tag.get("content", "").strip():
                title = tag["content"].strip()
                break
        if not title and soup.find("h1"):
            title = soup.find("h1").get_text(strip=True)
        if not title and soup.title and soup.title.string:
            raw = soup.title.string.strip()
            for sep in [" | ", " - ", " – ", " — ", " :: "]:
                if sep in raw:
                    raw = raw.split(sep)[0].strip()
                    break
            if len(raw) > 10:
                title = raw

        # ── Body text ─────────────────────────────────────────────────────────
        # Start with og:description as the lede if it's substantive
        desc_tag = soup.find("meta", {"property": "og:description"}) or \
                   soup.find("meta", {"name": "description"})
        og_desc = (desc_tag.get("content", "").strip() if desc_tag else "")

        body = extract_paragraphs(soup)

        # If the og:description isn't already the first sentence of the body, prepend it
        if og_desc and len(og_desc) > 80 and og_desc not in body:
            body = og_desc + ("\n\n" + body if body else "")

        body = body[:4500] if body else None

        return image, title, body

    except Exception:
        return None, None, None


def main():
    conn = get_db()
    cur  = conn.cursor()

    # "needs content" = null/empty OR a short API stub OR NewsAPI truncation marker
    NEEDS_CONTENT = (
        "(content IS NULL OR content = '' OR LENGTH(content) < 300 OR content LIKE '%[+%')"
    )

    if CONTENT_ONLY:
        where = f"url IS NOT NULL AND {NEEDS_CONTENT}"
    elif RETITLE:
        where = "url IS NOT NULL"
    else:
        where = (f"url IS NOT NULL AND "
                 f"(image_url IS NULL OR scraped_title IS NULL OR {NEEDS_CONTENT})")

    q = f"SELECT id, url FROM articles WHERE {where} ORDER BY num_mentions DESC NULLS LAST"
    if LIMIT:
        q += f" LIMIT {LIMIT}"

    cur.execute(q)
    rows  = cur.fetchall()
    total = len(rows)
    print(f"Articles to enrich: {total}")

    found_img, found_title, found_body = 0, 0, 0
    for i, (art_id, url) in enumerate(rows):
        image, title, body = scrape_page(url)

        # Discard image URLs that the proxy would reject (private/reserved IP)
        if image and not _proxy_safe(image):
            image = None

        updates, params = [], []
        if image:
            updates.append("image_url = %s");    params.append(image);  found_img   += 1
        if title:
            updates.append("scraped_title = %s"); params.append(title); found_title += 1
        if body:
            updates.append("content = %s");       params.append(body);  found_body  += 1

        if updates:
            params.append(art_id)
            cur.execute(f"UPDATE articles SET {', '.join(updates)} WHERE id = %s", params)
            conn.commit()

        if (i + 1) % 20 == 0 or i + 1 == total:
            print(f"  {i+1}/{total}  images={found_img}  titles={found_title}  body={found_body}")

        time.sleep(DELAY)

    cur.close(); conn.close()
    print(f"Done. images={found_img}  titles={found_title}  body={found_body}")


if __name__ == "__main__":
    main()
