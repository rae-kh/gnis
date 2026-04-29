"""
ML-based frame classification using pheinisch/MediaFrame-Roberta-recall.

This model is trained on the Media Frames Corpus (Boydstun et al., 2015) and
predicts one of 15 frames from news text. It replaces the CAMEO-code heuristic
with a learned classifier.

Usage:
    python classify_frames_ml.py              # classify all unclassified articles
    python classify_frames_ml.py --all        # re-classify everything
    python classify_frames_ml.py --batch 32   # larger GPU batches
"""

import os
import sys
import time
from dotenv import load_dotenv
import psycopg2

load_dotenv()

MODEL_ID = "pheinisch/MediaFrame-Roberta-recall"
BATCH_SIZE = int(
    sys.argv[sys.argv.index("--batch") + 1] if "--batch" in sys.argv else 16
)
RECLASSIFY_ALL = "--all" in sys.argv

# 15 MFC frame labels exactly as the model outputs them
MFC_FRAMES = [
    "economic",
    "capacity and resources",
    "morality",
    "fairness and equality",
    "legality, constitutionality and jurisprudence",
    "policy prescription and evaluation",
    "crime and punishment",
    "security and defense",
    "health and safety",
    "quality of life",
    "cultural identity",
    "public opinion",
    "political",
    "external regulation and reputation",
    "other",
]


def get_db():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def build_text(title, description):
    parts = [title or "", description or ""]
    return " ".join(p for p in parts if p).strip()[:512]


def main():
    print(f"Loading model: {MODEL_ID} ...")
    from transformers import pipeline

    classifier = pipeline(
        "text-classification",
        model=MODEL_ID,
        truncation=True,
        max_length=512,
        device=-1,
    )
    print("Model loaded.")

    conn = get_db()
    cur = conn.cursor()

    if RECLASSIFY_ALL:
        cur.execute("SELECT id, title, description FROM articles ORDER BY id")
    else:
        cur.execute(
            """
            SELECT a.id, a.title, a.description
            FROM articles a
            WHERE NOT EXISTS (
                SELECT 1 FROM article_frames af
                WHERE af.article_id = a.id
                  AND af.frame_label = ANY(%s)
            )
            ORDER BY a.id
            """,
            (MFC_FRAMES,),
        )

    rows = cur.fetchall()
    total = len(rows)
    print(f"Articles to classify: {total}")

    if total == 0:
        print("Nothing to do. Run with --all to re-classify existing frames.")
        cur.close()
        conn.close()
        return

    t0 = time.time()
    for batch_start in range(0, total, BATCH_SIZE):
        batch = rows[batch_start : batch_start + BATCH_SIZE]
        texts = [build_text(r[1], r[2]) for r in batch]

        results = classifier(texts)

        for (art_id, _, _), result in zip(batch, results):
            label = result["label"].lower()
            score = round(result["score"], 4)

            if label not in MFC_FRAMES:
                label = "other"

            # Insert or update the ML-predicted dominant frame
            cur.execute(
                """
                INSERT INTO article_frames (article_id, frame_label, score, is_dominant)
                VALUES (%s, %s, %s, true)
                ON CONFLICT (article_id, frame_label)
                DO UPDATE SET score = EXCLUDED.score, is_dominant = true
                """,
                (art_id, label, score),
            )
            # Demote any previous dominant frame that differs
            cur.execute(
                """
                UPDATE article_frames
                SET is_dominant = false
                WHERE article_id = %s AND frame_label != %s
                """,
                (art_id, label),
            )

        conn.commit()
        done = min(batch_start + BATCH_SIZE, total)
        elapsed = time.time() - t0
        per = elapsed / done
        remaining = (total - done) * per
        print(
            f"  {done}/{total}  ({done/total*100:.0f}%)  "
            f"elapsed {elapsed:.0f}s  ETA {remaining:.0f}s"
        )

    cur.close()
    conn.close()
    print(f"Done. Classified {total} articles in {time.time()-t0:.0f}s.")


if __name__ == "__main__":
    main()
