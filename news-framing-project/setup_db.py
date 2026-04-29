"""
Create all database tables. Run this once before the pipeline.

Usage:
    python setup_db.py
"""

import psycopg2
import os
from dotenv import load_dotenv

load_dotenv()

DB_NAME = os.getenv("DB_NAME", "news_framing")

def base_conn():
    """Connect to the default 'postgres' DB to create/check our database."""
    return psycopg2.connect(
        dbname="postgres",
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )

def app_conn():
    return psycopg2.connect(
        dbname=DB_NAME,
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )

# ── Step 1: create database if missing ───────────────────────────────────────
conn = base_conn()
conn.autocommit = True
cur = conn.cursor()
cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
if not cur.fetchone():
    cur.execute(f'CREATE DATABASE "{DB_NAME}"')
    print(f"Created database: {DB_NAME}")
else:
    print(f"Database already exists: {DB_NAME}")
cur.close()
conn.close()

# ── Step 2: create tables ─────────────────────────────────────────────────────
conn = app_conn()
cur = conn.cursor()

cur.execute("""
    CREATE TABLE IF NOT EXISTS articles (
        id               SERIAL PRIMARY KEY,
        title            TEXT,
        description      TEXT,
        content          TEXT,
        source_name      TEXT,
        author           TEXT,
        url              TEXT UNIQUE,
        published_at     TIMESTAMP,
        query_used       TEXT,
        country          TEXT DEFAULT 'Unknown',
        gdelt_event_id   BIGINT,
        goldstein_scale  FLOAT,
        avg_tone         FLOAT,
        num_mentions     INTEGER,
        quad_class       INTEGER,
        actor1_name      TEXT,
        actor2_name      TEXT,
        action_geo_lat   FLOAT,
        action_geo_long  FLOAT
    )
""")

cur.execute("""
    CREATE TABLE IF NOT EXISTS article_frames (
        id          SERIAL PRIMARY KEY,
        article_id  INTEGER REFERENCES articles(id) ON DELETE CASCADE,
        frame_label TEXT,
        score       FLOAT,
        is_dominant BOOLEAN,
        UNIQUE(article_id, frame_label)
    )
""")

cur.execute("""
    CREATE TABLE IF NOT EXISTS article_tone (
        id               SERIAL PRIMARY KEY,
        article_id       INTEGER REFERENCES articles(id) ON DELETE CASCADE,
        sentiment_score  FLOAT,
        sentiment_label  TEXT,
        intensity_score  FLOAT,
        intensity_label  TEXT,
        UNIQUE(article_id)
    )
""")

cur.execute("""
    CREATE TABLE IF NOT EXISTS article_entities (
        id          SERIAL PRIMARY KEY,
        article_id  INTEGER REFERENCES articles(id) ON DELETE CASCADE,
        entity_text TEXT NOT NULL,
        entity_type TEXT NOT NULL
    )
""")

# Indexes
cur.execute("ALTER TABLE articles ADD COLUMN IF NOT EXISTS image_url TEXT")
cur.execute("ALTER TABLE articles ADD COLUMN IF NOT EXISTS scraped_title TEXT")

cur.execute("CREATE INDEX IF NOT EXISTS idx_articles_country   ON articles(country)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_articles_query     ON articles(query_used)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published_at)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_ae_article         ON article_entities(article_id)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_frames_article     ON article_frames(article_id)")
cur.execute("CREATE INDEX IF NOT EXISTS idx_tone_article       ON article_tone(article_id)")

conn.commit()
cur.close()
conn.close()
print("All tables ready.")
