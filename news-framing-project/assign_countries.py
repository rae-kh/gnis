"""
Populate articles.country from GPE entities extracted by extract_entities.py.
Run after extract_entities.py has populated the article_entities table.
"""

import psycopg2
import pycountry
from collections import Counter
from dotenv import load_dotenv
import os

load_dotenv()

# Common GPE mentions that pycountry misses or gets wrong
MANUAL_OVERRIDES = {
    "america": "US",
    "usa": "US",
    "the united states": "US",
    "united states": "US",
    "u.s.": "US",
    "us": "US",
    "united kingdom": "GB",
    "uk": "GB",
    "britain": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "europe": "EU",
    "eu": "EU",
    "russia": "RU",
    "china": "CN",
    "south korea": "KR",
    "north korea": "KP",
    "iran": "IR",
    "taiwan": "TW",
    "hong kong": "HK",
    "palestine": "PS",
    "west bank": "PS",
    "gaza": "PS",
    "gaza strip": "PS",
    "venezuela": "VE",
    "syria": "SY",
    "myanmar": "MM",
    "burma": "MM",
}


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def resolve_country(gpe_text):
    key = gpe_text.lower().strip()
    if key in MANUAL_OVERRIDES:
        return MANUAL_OVERRIDES[key]
    try:
        results = pycountry.countries.search_fuzzy(gpe_text)
        if results:
            return results[0].alpha_2
    except LookupError:
        pass
    return None


conn = get_db_connection()
cursor = conn.cursor()

# Ensure the column exists
cursor.execute(
    "ALTER TABLE articles ADD COLUMN IF NOT EXISTS country TEXT DEFAULT 'Unknown'"
)
conn.commit()

cursor.execute(
    "SELECT DISTINCT article_id FROM article_entities WHERE entity_type = 'GPE'"
)
article_ids = [row[0] for row in cursor.fetchall()]
print(f"Assigning countries for {len(article_ids)} articles with GPE entities...")

updated = 0
for article_id in article_ids:
    cursor.execute(
        "SELECT entity_text FROM article_entities WHERE article_id = %s AND entity_type = 'GPE'",
        (article_id,),
    )
    gpe_texts = [row[0] for row in cursor.fetchall()]
    resolved = [resolve_country(g) for g in gpe_texts]
    resolved = [c for c in resolved if c]

    if resolved:
        top_country = Counter(resolved).most_common(1)[0][0]
        cursor.execute(
            "UPDATE articles SET country = %s WHERE id = %s",
            (top_country, article_id),
        )
        updated += 1

conn.commit()
cursor.close()
conn.close()
print(f"Done — assigned countries to {updated} articles.")
