"""
Export articles from PostgreSQL to articles.jsonl for the MapReduce job.

Usage:
    python export_articles_jsonl.py
    python mapreduce_cooccurrence.py articles.jsonl -o output/cooccurrence/
"""

import psycopg2
import json
import os
from dotenv import load_dotenv

load_dotenv()


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


conn = get_db_connection()
cursor = conn.cursor()
cursor.execute("SELECT id, title, query_used, country, content FROM articles")
rows = cursor.fetchall()
cursor.close()
conn.close()

output_path = os.path.join(os.path.dirname(__file__), "articles.jsonl")
with open(output_path, "w", encoding="utf-8") as f:
    for row in rows:
        record = {
            "id": row[0],
            "title": row[1] or "",
            "query_used": row[2] or "",
            "country": row[3] or "Unknown",
            "content": row[4] or "",
        }
        f.write(json.dumps(record) + "\n")

print(f"Exported {len(rows)} articles to {output_path}")
