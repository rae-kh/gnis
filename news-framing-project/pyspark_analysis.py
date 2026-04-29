"""
PySpark Data Cleaning Pipeline — GNIS
======================================
Full ETL cleaning pass on the articles table, run locally via Spark.

Cleaning stages (in order):
  1.  Load          — pull all articles + joined data from PostgreSQL
  2.  Schema audit  — count nulls / type anomalies per column
  3.  Bot-page wipe — null out content/title scraped from Cloudflare/bot pages
  4.  Deduplication — remove exact URL duplicates; flag near-duplicate titles
  5.  URL validity  — must start with http:// or https://
  6.  Title quality — must have at least one usable title (≥ 10 chars)
  7.  Content clean — strip HTML entities, control chars, normalise whitespace
  8.  Short-content — flag (not delete) articles whose body < 80 words
  9.  Country codes — flag unknown/missing country
  10. Frame sanity  — flag articles with no frame assigned
  11. Report        — full before/after breakdown per stage
  12. Write-back    — apply nulls and deletes to PostgreSQL

Run:
    python pyspark_analysis.py              # full clean + write-back
    python pyspark_analysis.py --dry-run    # report only, no DB writes
"""

import os
import re
import sys
import unicodedata

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import BooleanType, StringType
from pyspark.sql.window import Window

load_dotenv()

DRY_RUN = "--dry-run" in sys.argv

DB_ARGS = dict(
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST", "localhost"),
    port=os.getenv("DB_PORT", "5432"),
)

# ── Spark session (local, no S3 / EMR) ───────────────────────────────────────
spark = (
    SparkSession.builder
    .appName("GNIS_Cleaning")
    .master("local[*]")
    .config("spark.driver.memory", "2g")
    .config("spark.sql.shuffle.partitions", "8")
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")
print("✓ Spark session started (local mode)\n")

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 1 — LOAD
# ══════════════════════════════════════════════════════════════════════════════
print("=" * 60)
print("STAGE 1 — Load from PostgreSQL")
print("=" * 60)

conn = psycopg2.connect(**DB_ARGS)
raw_df = pd.read_sql(
    """
    SELECT
        a.id,
        a.title,
        a.scraped_title,
        a.source_name,
        a.url,
        a.published_at::text      AS published_at,
        a.country,
        a.query_used              AS topic,
        a.description,
        a.content,
        a.image_url,
        a.goldstein_scale,
        a.num_mentions,
        a.avg_tone,
        a.actor1_name,
        a.actor2_name,
        af.frame_label,
        af.is_dominant,
        at2.sentiment_label,
        at2.sentiment_score,
        at2.intensity_label
    FROM articles a
    LEFT JOIN article_frames af  ON a.id = af.article_id AND af.is_dominant = true
    LEFT JOIN article_tone   at2 ON a.id = at2.article_id
    """,
    conn,
)
conn.close()

total_raw = len(raw_df)
df = spark.createDataFrame(raw_df)
print(f"  Loaded {total_raw:,} rows across {len(raw_df.columns)} columns")

# Track removal counts per stage
stage_stats = {}

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 2 — SCHEMA AUDIT
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 2 — Schema / null audit")
print("=" * 60)

audit_cols = ["id", "title", "scraped_title", "url", "content",
              "country", "frame_label", "sentiment_label"]
null_counts = df.select([
    F.sum(F.col(c).isNull().cast("int")).alias(c) for c in audit_cols
]).collect()[0].asDict()

for col_name, nulls in null_counts.items():
    pct = nulls / total_raw * 100
    flag = "  ⚠" if pct > 40 else ""
    print(f"  {col_name:<20} {nulls:>6} null  ({pct:5.1f}%){flag}")

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 3 — BOT-PAGE DETECTION
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 3 — Bot-page / Cloudflare detection")
print("=" * 60)

BOT_SIGNALS = [
    "just a moment", "checking your browser", "please wait…",
    "ddos protection", "cloudflare ray id", "enable javascript and cookies",
    "access denied", "403 forbidden", "captcha", "are you a human",
    "robot check", "verify you are human", "cf-browser-verification",
    "this page is protected", "security check",
]

# Regex of all signals  (applied to first 500 chars of content/scraped_title)
bot_pattern = "|".join(re.escape(s) for s in BOT_SIGNALS)

@F.udf(returnType=BooleanType())
def is_bot_content(text):
    if not text:
        return False
    return bool(re.search(bot_pattern, text[:600].lower()))

# Flag rows whose content or scraped_title looks like a bot page
df = df.withColumn(
    "_bot_content", is_bot_content(F.col("content"))
).withColumn(
    "_bot_title", is_bot_content(F.col("scraped_title"))
)

bot_content_ids = [r.id for r in df.filter(F.col("_bot_content")).select("id").collect()]
bot_title_ids   = [r.id for r in df.filter(F.col("_bot_title")).select("id").collect()]

print(f"  Bot-page content detected:       {len(bot_content_ids):>5} articles")
print(f"  Bot-page scraped_title detected: {len(bot_title_ids):>5} articles")

# Null out the bad fields (not delete the row — article metadata stays)
df = df \
    .withColumn("content",       F.when(F.col("_bot_content"), F.lit(None)).otherwise(F.col("content"))) \
    .withColumn("scraped_title", F.when(F.col("_bot_title"),   F.lit(None)).otherwise(F.col("scraped_title"))) \
    .drop("_bot_content", "_bot_title")

stage_stats["bot_content_nulled"] = len(bot_content_ids)
stage_stats["bot_title_nulled"]   = len(bot_title_ids)

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 4 — DEDUPLICATION
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 4 — Deduplication")
print("=" * 60)

before_dedup = df.count()

# Exact URL deduplicate — keep the row with highest num_mentions
w_url = Window.partitionBy("url").orderBy(F.desc(F.coalesce("num_mentions", F.lit(0))))
df_deduped_url = (
    df.filter(F.col("url").isNotNull())
      .withColumn("_rn", F.row_number().over(w_url))
      .filter(F.col("_rn") == 1)
      .drop("_rn")
)
# Rows with null URL are kept as-is
df_null_url = df.filter(F.col("url").isNull())
df = df_deduped_url.union(df_null_url)

url_dupes = before_dedup - df.count()
print(f"  Exact URL duplicates removed:    {url_dupes:>5}")

# Near-duplicate titles — same normalised title (lowercased, stripped)
@F.udf(returnType=StringType())
def norm_title(t):
    if not t:
        return None
    t = unicodedata.normalize("NFKC", t).lower().strip()
    t = re.sub(r"[^a-z0-9 ]", "", t)
    t = re.sub(r"\s+", " ", t)
    return t[:120]  # compare first 120 chars

best_title_col = F.coalesce(F.col("scraped_title"), F.col("title"))
df = df.withColumn("_norm_title", norm_title(best_title_col))

w_title = Window.partitionBy("_norm_title").orderBy(F.desc(F.coalesce("num_mentions", F.lit(0))))
df_with_rn = df.filter(F.col("_norm_title").isNotNull()) \
               .withColumn("_rn", F.row_number().over(w_title))

title_dupes = df_with_rn.filter(F.col("_rn") > 1).count()
df = df_with_rn.filter(F.col("_rn") == 1).drop("_rn") \
     .union(df.filter(F.col("_norm_title").isNull()))
df = df.drop("_norm_title")

print(f"  Near-duplicate titles removed:   {title_dupes:>5}")
stage_stats["url_dupes_removed"]   = url_dupes
stage_stats["title_dupes_removed"] = title_dupes

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 5 — URL VALIDITY
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 5 — URL validity")
print("=" * 60)

invalid_url = df.filter(
    F.col("url").isNull() |
    ~F.col("url").rlike(r"^https?://[^\s]{10,}")
).count()

df = df.filter(
    F.col("url").isNotNull() &
    F.col("url").rlike(r"^https?://[^\s]{10,}")
)
print(f"  Articles removed (bad/null URL): {invalid_url:>5}")
stage_stats["invalid_url_removed"] = invalid_url

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 6 — TITLE QUALITY
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 6 — Title quality")
print("=" * 60)

best = F.coalesce(F.col("scraped_title"), F.col("title"))
no_title = df.filter(F.length(best) < 10).count()
df = df.filter(F.length(best) >= 10)
print(f"  Articles removed (no title):     {no_title:>5}")
stage_stats["no_title_removed"] = no_title

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 7 — TEXT NORMALISATION
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 7 — Text normalisation")
print("=" * 60)

@F.udf(returnType=StringType())
def clean_text(text):
    if not text:
        return text
    # Unicode normalise (handles â€™ → ', Ã© → é style mojibake)
    text = unicodedata.normalize("NFKC", text)
    # Strip null / control chars
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    # Collapse multiple whitespace
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

df = df \
    .withColumn("content",       clean_text(F.col("content"))) \
    .withColumn("scraped_title", clean_text(F.col("scraped_title"))) \
    .withColumn("title",         clean_text(F.col("title")))

print("  Applied to: content, scraped_title, title")

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 8 — SHORT-CONTENT FLAG
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 8 — Short-content audit")
print("=" * 60)

@F.udf(returnType="int")
def word_count(text):
    if not text:
        return 0
    return len(text.split())

df = df.withColumn("_word_count", word_count(F.col("content")))
short_content = df.filter((F.col("_word_count") < 80) & F.col("content").isNotNull()).count()
no_content    = df.filter(F.col("content").isNull()).count()
print(f"  Articles with content < 80 words:  {short_content:>5}  (flagged, not removed)")
print(f"  Articles with no content at all:   {no_content:>5}  (headline-only, ok)")
df = df.drop("_word_count")

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 9 — COUNTRY-CODE AUDIT
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 9 — Country-code audit")
print("=" * 60)

missing_country = df.filter(
    F.col("country").isNull() |
    (F.col("country") == "") |
    (F.col("country") == "Unknown")
).count()
print(f"  Articles with unknown/null country: {missing_country:>5}  (kept, flagged)")

top_countries = df.groupBy("country").count().orderBy(F.desc("count")).limit(10)
print("  Top 10 countries in clean dataset:")
top_countries.show(10, truncate=False)

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 10 — FRAME SANITY
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 10 — Frame assignment audit")
print("=" * 60)

no_frame = df.filter(F.col("frame_label").isNull()).count()
print(f"  Articles with no frame assigned:   {no_frame:>5}")

frame_dist = df.filter(F.col("frame_label").isNotNull()) \
               .groupBy("frame_label").count() \
               .orderBy(F.desc("count"))
print("  Frame distribution:")
frame_dist.show(20, truncate=False)

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 11 — FULL REPORT
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 11 — Summary report")
print("=" * 60)

final_count = df.count()
removed     = total_raw - final_count

print(f"  Input rows:                {total_raw:>7,}")
print(f"  Output rows:               {final_count:>7,}")
print(f"  Total removed:             {removed:>7,}  ({removed/total_raw*100:.1f}%)")
print()
print(f"  Bot content nulled:        {stage_stats.get('bot_content_nulled',0):>7,}")
print(f"  Bot title nulled:          {stage_stats.get('bot_title_nulled',0):>7,}")
print(f"  URL duplicates removed:    {stage_stats.get('url_dupes_removed',0):>7,}")
print(f"  Title duplicates removed:  {stage_stats.get('title_dupes_removed',0):>7,}")
print(f"  Invalid URL removed:       {stage_stats.get('invalid_url_removed',0):>7,}")
print(f"  No-title removed:          {stage_stats.get('no_title_removed',0):>7,}")

# Sentiment breakdown
print("\n  Sentiment distribution (clean dataset):")
df.groupBy("sentiment_label").count().orderBy(F.desc("count")).show()

print("\n  Topic distribution:")
df.groupBy("topic").count().orderBy(F.desc("count")).show()

# ══════════════════════════════════════════════════════════════════════════════
# STAGE 12 — WRITE-BACK
# ══════════════════════════════════════════════════════════════════════════════
print("\n" + "=" * 60)
print("STAGE 12 — Write-back to PostgreSQL")
print("=" * 60)

if DRY_RUN:
    print("  --dry-run flag set: skipping all DB writes.")
else:
    conn = psycopg2.connect(**DB_ARGS)
    cur  = conn.cursor()

    # 1. Null out bot-page content
    if bot_content_ids:
        cur.execute(
            "UPDATE articles SET content = NULL WHERE id = ANY(%s)",
            (bot_content_ids,)
        )
        print(f"  Nulled content for {len(bot_content_ids)} bot-page articles")

    # 2. Null out bot-page scraped titles
    if bot_title_ids:
        cur.execute(
            "UPDATE articles SET scraped_title = NULL WHERE id = ANY(%s)",
            (bot_title_ids,)
        )
        print(f"  Nulled scraped_title for {len(bot_title_ids)} bot-page articles")

    # 3. Delete exact URL duplicates and near-title duplicates
    #    Build the set of IDs to KEEP from the cleaned Spark DataFrame
    keep_ids = [row.id for row in df.select("id").collect()]

    cur.execute(
        "DELETE FROM article_frames  WHERE article_id NOT IN (SELECT unnest(%s::int[]))",
        (keep_ids,)
    )
    cur.execute(
        "DELETE FROM article_tone    WHERE article_id NOT IN (SELECT unnest(%s::int[]))",
        (keep_ids,)
    )
    cur.execute(
        "DELETE FROM article_entities WHERE article_id NOT IN (SELECT unnest(%s::int[]))",
        (keep_ids,)
    )
    cur.execute(
        "DELETE FROM articles WHERE id NOT IN (SELECT unnest(%s::int[]))",
        (keep_ids,)
    )
    print(f"  Deleted {removed} articles that failed quality checks")
    print(f"  {final_count:,} clean articles remain")

    conn.commit()
    cur.close()
    conn.close()
    print("  ✓ Write-back complete")

spark.stop()
print("\n✓ Cleaning pipeline finished.\n")
