"""
Tone analysis using VADER (upgraded from TextBlob).
VADER is already part of nltk — just needs the lexicon downloaded once:
    python -c "import nltk; nltk.download('vader_lexicon')"
"""

import psycopg2
import nltk
from nltk.sentiment.vader import SentimentIntensityAnalyzer
from dotenv import load_dotenv
import os

load_dotenv()

nltk.download("vader_lexicon", quiet=True)
sid = SentimentIntensityAnalyzer()

INTENSITY_KEYWORDS = [
    "crisis", "catastrophe", "disaster", "emergency", "urgent", "critical",
    "shocking", "alarming", "devastating", "horrific", "terrifying", "explosive",
    "unprecedented", "massive", "huge", "enormous", "extreme", "severe",
    "deadly", "fatal", "dangerous", "threatening", "warning", "alert",
    "breaking", "dramatic", "chaos", "panic", "fear", "outrage",
    "scandal", "controversy", "clash", "war", "attack", "collapse", "failure",
    "worst", "record", "never before", "first time", "historic", "landmark",
]


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def analyze_tone(text):
    if not text:
        return 0, "neutral", 0, "calm"

    scores = sid.polarity_scores(text)
    compound = round(scores["compound"], 3)

    if compound >= 0.05:
        sentiment_label = "positive"
    elif compound <= -0.05:
        sentiment_label = "negative"
    else:
        sentiment_label = "neutral"

    text_lower = text.lower()
    intensity_count = sum(text_lower.count(kw) for kw in INTENSITY_KEYWORDS)
    intensity_score = round(min(intensity_count / 15.0, 1.0), 3)

    if intensity_count >= 8:
        intensity_label = "intense"
    elif intensity_count >= 3:
        intensity_label = "moderate"
    else:
        intensity_label = "calm"

    return compound, sentiment_label, intensity_score, intensity_label


def save_tone(article_id, sentiment_score, sentiment_label, intensity_score, intensity_label):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO article_tone
            (article_id, sentiment_score, sentiment_label, intensity_score, intensity_label)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (article_id) DO UPDATE SET
            sentiment_score  = EXCLUDED.sentiment_score,
            sentiment_label  = EXCLUDED.sentiment_label,
            intensity_score  = EXCLUDED.intensity_score,
            intensity_label  = EXCLUDED.intensity_label
        """,
        (article_id, sentiment_score, sentiment_label, intensity_score, intensity_label),
    )
    conn.commit()
    cursor.close()
    conn.close()


def soft_norm(t):
    """Map avg_tone smoothly to (-1, 1) without hard-clamping.
    avg_tone ±10 → ±0.5, ±20 → ±0.67, ±30 → ±0.75 — never exactly ±1."""
    if t is None:
        return None
    t = float(t)
    return round(t / (abs(t) + 10), 3)


conn = get_db_connection()
cursor = conn.cursor()
cursor.execute("SELECT id, title, description, content, source_name, avg_tone FROM articles")
articles = cursor.fetchall()
cursor.close()
conn.close()

print(f"Analyzing tone for {len(articles)} articles...")

errors = 0
for i, (article_id, title, description, content, source_name, avg_tone) in enumerate(articles):
    try:
        if source_name == 'GDELT' and avg_tone is not None:
            score = soft_norm(avg_tone)
            label = "positive" if score >= 0.05 else "negative" if score <= -0.05 else "neutral"
            intensity = abs(score)
            intens_lbl = "intense" if intensity > 0.5 else "moderate" if intensity > 0.2 else "calm"
            sentiment_score, sentiment_label, intensity_score, intensity_label = score, label, intensity, intens_lbl
        else:
            text = f"{title or ''} {description or ''} {content or ''}".strip()
            sentiment_score, sentiment_label, intensity_score, intensity_label = analyze_tone(text)

        save_tone(article_id, sentiment_score, sentiment_label, intensity_score, intensity_label)
        print(f"{i+1}/{len(articles)} | {title[:45]}")
        print(f"         Sentiment: {sentiment_label} ({sentiment_score}) | Intensity: {intensity_label} ({intensity_score})")
    except Exception as e:
        errors += 1
        print(f"{i+1}/{len(articles)} | ERROR on article {article_id}: {e}")

print(f"\nDone! Tone analysis complete. Errors: {errors}")
