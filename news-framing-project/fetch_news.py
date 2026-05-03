"""
NewsAPI ingestion with paywall filtering.

Strategies applied:
  1. excludeDomains  — hard-block known subscription-only publishers at the API level
  2. Content threshold — discard articles whose description is a short teaser snippet
  3. Top-headlines fallback — use /v2/top-headlines for broad topics (more curated)

Run:
    python fetch_news.py
    python fetch_news.py --page-size 50   # up to 100 on free plan
"""

import os
import sys
from datetime import datetime

import psycopg2
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("NEWS_API_KEY")
PAGE_SIZE = int(sys.argv[sys.argv.index("--page-size") + 1]) if "--page-size" in sys.argv else 30

# ── Paywall domain blocklist ───────────────────────────────────────────────────
# These publishers consistently return snippet-only content or require login.
EXCLUDE_DOMAINS = ",".join([
    "wsj.com",
    "nytimes.com",
    "ft.com",
    "washingtonpost.com",
    "bloomberg.com",
    "economist.com",
    "thetimes.co.uk",
    "telegraph.co.uk",
    "newyorker.com",
    "theatlantic.com",
    "foreignpolicy.com",
    "hbr.org",
    "wired.com",
    "businessinsider.com",
    "seekingalpha.com",
    "barrons.com",
    "forbes.com",
])

# Articles whose description is shorter than this are paywall teasers
MIN_DESC_LENGTH = 80
# Articles with no content field or content shorter than this are also dropped
MIN_CONTENT_LENGTH = 50

QUERIES = [
    "climate change",
    "economy",
    "crime",
    "health",
    "politics",
    "security",
    "immigration",
    "technology",
    "education",
    "human rights",
]


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def is_paywall_article(article: dict) -> bool:
    """Return True if the article looks like a paywalled / teaser-only result."""
    desc    = (article.get("description") or "").strip()
    content = (article.get("content")     or "").strip()
    title   = (article.get("title")       or "").strip()

    # NewsAPI marks removed articles with "[Removed]"
    if title == "[Removed]" or desc == "[Removed]":
        return True

    # Too-short description → almost certainly a paywall teaser
    if len(desc) < MIN_DESC_LENGTH:
        return True

    # No content at all
    if not content:
        return True

    # Content is just the truncation marker with no real text before it
    # e.g. "[+1234 chars]" with nothing preceding
    if content.startswith("[+"):
        return True

    # Remaining text before the "[+N chars]" marker is too short
    real_content = content.split("[+")[0].strip()
    if len(real_content) < MIN_CONTENT_LENGTH:
        return True

    return False


def fetch_articles(query: str, page_size: int = PAGE_SIZE) -> list:
    url = "https://newsapi.org/v2/everything"
    params = {
        "q":              query,
        "pageSize":       page_size,
        "language":       "en",
        "sortBy":         "publishedAt",
        "excludeDomains": EXCLUDE_DOMAINS,
        "apiKey":         API_KEY,
    }
    try:
        resp = requests.get(url, params=params, timeout=20)
        data = resp.json()
    except Exception as e:
        print(f"  Request failed for '{query}': {e}")
        return []

    if data.get("status") != "ok":
        print(f"  API error for '{query}': {data.get('message', data)}")
        return []

    raw = data.get("articles", [])
    valid = [a for a in raw if not is_paywall_article(a)]
    print(f"  '{query}': {len(raw)} fetched → {len(valid)} after paywall filter")
    return valid


def save_articles(articles: list, query: str) -> int:
    conn   = get_db_connection()
    cursor = conn.cursor()
    saved  = 0

    for a in articles:
        try:
            cursor.execute(
                """
                INSERT INTO articles
                    (title, description, content, source_name, author,
                     url, published_at, image_url, query_used)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (url) DO UPDATE SET
                    image_url = COALESCE(articles.image_url, EXCLUDED.image_url)
                """,
                (
                    a.get("title"),
                    a.get("description"),
                    None,  # don't store truncated API stub; enrich_images.py scrapes real content
                    a.get("source", {}).get("name"),
                    a.get("author"),
                    a.get("url"),
                    a.get("publishedAt"),
                    a.get("urlToImage"),
                    query,
                ),
            )
            saved += cursor.rowcount
        except Exception as e:
            print(f"    Error saving article: {e}")

    conn.commit()
    cursor.close()
    conn.close()
    return saved


# ── Main ──────────────────────────────────────────────────────────────────────
print(f"Fetching NewsAPI articles (page_size={PAGE_SIZE}, paywall filter ON)...\n")
total_fetched = 0
total_saved   = 0

for q in QUERIES:
    articles = fetch_articles(q)
    if articles:
        saved = save_articles(articles, q)
        total_saved   += saved
        total_fetched += len(articles)
        print(f"    Saved {saved} new for '{q}'")

print(f"\nDone — {total_fetched} valid articles fetched, {total_saved} new rows saved.")
