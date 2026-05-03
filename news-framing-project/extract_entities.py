"""
NER extraction — uses spaCy if available, falls back to NLTK NE chunker.

NLTK setup (already done if you ran the install commands):
    python -c "import nltk; nltk.download('maxent_ne_chunker_tab'); nltk.download('words'); nltk.download('averaged_perceptron_tagger_eng'); nltk.download('punkt_tab')"

spaCy setup (optional upgrade, requires DLL-capable environment):
    pip install spacy && python -m spacy download en_core_web_sm
"""

import psycopg2
import nltk
from dotenv import load_dotenv
import os

load_dotenv()

# Download NLTK data silently if missing
for resource in ("maxent_ne_chunker_tab", "words", "averaged_perceptron_tagger_eng", "punkt_tab"):
    nltk.download(resource, quiet=True)

KEPT_LABELS = {"GPE", "ORG", "PERSON", "LOC", "FACILITY"}

# Try spaCy first; gracefully fall back to NLTK if unavailable
try:
    import spacy
    nlp = spacy.load("en_core_web_sm")

    def extract_entities(text):
        if not text:
            return []
        doc = nlp(text[:100_000])
        return [
            {"text": ent.text.strip(), "label": ent.label_}
            for ent in doc.ents
            if ent.label_ in KEPT_LABELS and len(ent.text.strip()) > 1
        ]

    print("Using spaCy for NER.")

except Exception:
    print("spaCy unavailable — using NLTK NE chunker.")

    def extract_entities(text):
        if not text:
            return []
        results = []
        try:
            tokens = nltk.word_tokenize(text[:50_000])
            tagged = nltk.pos_tag(tokens)
            tree = nltk.ne_chunk(tagged, binary=False)
            seen = set()
            for subtree in tree:
                if not hasattr(subtree, "label"):
                    continue
                label = subtree.label()
                if label not in KEPT_LABELS:
                    continue
                entity_text = " ".join(token for token, _ in subtree).strip()
                if len(entity_text) > 1 and entity_text not in seen:
                    seen.add(entity_text)
                    results.append({"text": entity_text, "label": label})
        except Exception:
            pass
        return results


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def create_table_if_missing(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS article_entities (
            id          SERIAL PRIMARY KEY,
            article_id  INTEGER REFERENCES articles(id) ON DELETE CASCADE,
            entity_text TEXT NOT NULL,
            entity_type TEXT NOT NULL
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_ae_article ON article_entities(article_id)"
    )


def commit_batch(conn, cursor):
    """Commit, then close and reopen connection to avoid timeout on long runs."""
    conn.commit()
    cursor.close()
    conn.close()
    new_conn = get_db_connection()
    new_cursor = new_conn.cursor()
    return new_conn, new_cursor


conn = get_db_connection()
cursor = conn.cursor()
create_table_if_missing(cursor)
conn.commit()

cursor.execute("SELECT id, title, description, content FROM articles ORDER BY id")
articles = cursor.fetchall()
print(f"Running NER on {len(articles)} articles...")

BATCH = 100
for i, (article_id, title, desc, content) in enumerate(articles):
    text = f"{title or ''} {desc or ''} {content or ''}"
    entities = extract_entities(text)

    try:
        cursor.execute("DELETE FROM article_entities WHERE article_id = %s", (article_id,))
        for ent in entities:
            cursor.execute(
                "INSERT INTO article_entities (article_id, entity_text, entity_type) VALUES (%s, %s, %s)",
                (article_id, ent["text"], ent["label"]),
            )
    except psycopg2.OperationalError:
        conn, cursor = commit_batch(conn, cursor)
        cursor.execute("DELETE FROM article_entities WHERE article_id = %s", (article_id,))
        for ent in entities:
            cursor.execute(
                "INSERT INTO article_entities (article_id, entity_text, entity_type) VALUES (%s, %s, %s)",
                (article_id, ent["text"], ent["label"]),
            )

    if (i + 1) % BATCH == 0:
        conn, cursor = commit_batch(conn, cursor)
        print(f"  {i+1}/{len(articles)} processed")

conn.commit()
cursor.close()
conn.close()
print("NER extraction complete.")
