"""
GDELT 2.0 ingestion — completely free, zero API keys required.

GDELT publishes a new 15-minute event CSV every 15 minutes covering
global news in 100+ languages, with geolocation, tone, and CAMEO
event codes already computed.

  Public web download: http://data.gdeltproject.org/gdeltv2/

Run:
    python fetch_gdelt.py                  # latest ~1 hour (4 files)
    python fetch_gdelt.py --files 8        # latest ~2 hours
    python fetch_gdelt.py --days 60        # one file per day for past 60 days
    python fetch_gdelt.py --days 60 --per-day 3  # 3 files per day (morning/noon/evening)
"""

import csv
import io
import os
import re
import sys
import urllib.parse
import zipfile
from datetime import datetime, timedelta

import psycopg2
import requests
from dotenv import load_dotenv

load_dotenv()

N_FILES  = int(sys.argv[sys.argv.index("--files")   + 1]) if "--files"   in sys.argv else 4
N_DAYS   = int(sys.argv[sys.argv.index("--days")    + 1]) if "--days"    in sys.argv else 0
PER_DAY  = int(sys.argv[sys.argv.index("--per-day") + 1]) if "--per-day" in sys.argv else 1

# ── GDELT 2.0 column layout (61 columns, tab-separated) ──────────────────────
GDELT_COLS = [
    "GLOBALEVENTID", "SQLDATE", "MonthYear", "Year", "FractionDate",
    "Actor1Code", "Actor1Name", "Actor1CountryCode", "Actor1KnownGroupCode",
    "Actor1EthnicCode", "Actor1Religion1Code", "Actor1Religion2Code",
    "Actor1Type1Code", "Actor1Type2Code", "Actor1Type3Code",
    "Actor2Code", "Actor2Name", "Actor2CountryCode", "Actor2KnownGroupCode",
    "Actor2EthnicCode", "Actor2Religion1Code", "Actor2Religion2Code",
    "Actor2Type1Code", "Actor2Type2Code", "Actor2Type3Code",
    "IsRootEvent", "EventCode", "EventBaseCode", "EventRootCode",
    "QuadClass", "GoldsteinScale", "NumMentions", "NumSources", "NumArticles",
    "AvgTone",
    "Actor1Geo_Type", "Actor1Geo_FullName", "Actor1Geo_CountryCode",
    "Actor1Geo_ADM1Code", "Actor1Geo_ADM2Code", "Actor1Geo_Lat", "Actor1Geo_Long",
    "Actor1Geo_FeatureID",
    "Actor2Geo_Type", "Actor2Geo_FullName", "Actor2Geo_CountryCode",
    "Actor2Geo_ADM1Code", "Actor2Geo_ADM2Code", "Actor2Geo_Lat", "Actor2Geo_Long",
    "Actor2Geo_FeatureID",
    "ActionGeo_Type", "ActionGeo_FullName", "ActionGeo_CountryCode",
    "ActionGeo_ADM1Code", "ActionGeo_ADM2Code", "ActionGeo_Lat", "ActionGeo_Long",
    "ActionGeo_FeatureID",
    "DATEADDED", "SOURCEURL",
]

# Map CAMEO event root code → our frame labels
CAMEO_TO_FRAME = {
    "01": "political",
    "02": "political",
    "03": "policy prescription and evaluation",
    "04": "policy prescription and evaluation",
    "05": "external regulation and reputation",
    "06": "capacity and resources",
    "07": "fairness and equality",
    "08": "policy prescription and evaluation",
    "09": "legality, constitutionality and jurisprudence",
    "10": "public opinion",
    "11": "morality",
    "12": "political",
    "13": "security and defense",
    "14": "public opinion",
    "15": "security and defense",
    "16": "external regulation and reputation",
    "17": "security and defense",
    "18": "crime and punishment",
    "19": "security and defense",
    "20": "security and defense",
}

# Map CAMEO root code → topic label
CAMEO_TO_TOPIC = {
    "01": "politics",   "02": "politics",   "03": "politics",
    "04": "politics",   "05": "politics",   "06": "economy",
    "07": "human rights", "08": "politics", "09": "crime",
    "10": "politics",   "11": "human rights", "12": "politics",
    "13": "security",   "14": "politics",   "15": "security",
    "16": "politics",   "17": "security",   "18": "crime",
    "19": "security",   "20": "security",
}

QUAD_LABELS = {
    "1": "Verbal Cooperation",  "2": "Material Cooperation",
    "3": "Verbal Conflict",     "4": "Material Conflict",
}

# GDELT uses FIPS 10-4 country codes — convert the ones that differ from ISO-2
FIPS_TO_ISO = {
    "UK": "GB", "GM": "DE", "RS": "RU", "AS": "AU",
    "SP": "ES", "UP": "UA", "PO": "PT", "EI": "IE", "SW": "SE",
    "NO": "NO", "FI": "FI", "DA": "DK", "IC": "IS", "BE": "BE",
    "NL": "NL", "LU": "LU", "SZ": "CH", "AU": "AT", "HU": "HU",
    "PL": "PL", "EZ": "CZ", "LO": "SK", "HR": "HR", "RI": "RS",
    "BU": "BG", "RO": "RO", "GR": "GR", "TU": "TR", "IS": "IL",
    "LE": "LB", "JO": "JO", "KU": "KW", "TC": "AE", "QA": "QA",
    "BA": "BH", "MU": "OM", "YM": "YE", "SY": "SY", "IZ": "IQ",
    "AF": "AF", "PK": "PK", "IN": "IN", "BG": "BD", "CE": "LK",
    "NP": "NP", "CH": "CN", "TW": "TW", "HK": "HK", "KS": "KR",
    "KN": "KP", "JA": "JP", "BM": "MM", "TH": "TH", "VM": "VN",
    "CB": "KH", "LA": "LA", "MY": "MY", "SN": "SG", "RP": "PH",
    "ID": "ID", "NZ": "NZ", "EG": "EG", "LY": "LY", "TS": "TN",
    "AG": "DZ", "MO": "MA", "SU": "SD", "SO": "SO", "ET": "ET",
    "UG": "UG", "KE": "KE", "TZ": "TZ", "ZI": "ZW", "SF": "ZA",
    "NI": "NG", "GH": "GH", "CI": "CI", "AO": "AO",
    "MZ": "MZ", "BR": "BR", "AR": "AR", "CL": "CL", "CO": "CO",
    "VE": "VE", "PE": "PE", "MX": "MX", "CA": "CA", "CU": "CU",
    "US": "US", "FR": "FR", "IT": "IT", "SA": "SA", "IR": "IR",
    # Extended FIPS mappings
    "AJ": "AZ", "AM": "AM", "BF": "BF", "CD": "TD", "CS": "CR",
    "CT": "CF", "CY": "CY", "DJ": "DJ", "GA": "GM", "GJ": "GD",
    "JM": "JM", "KV": "XK", "LS": "LS", "MG": "MN", "MI": "MW",
    "ML": "ML", "MT": "MT", "NU": "NI", "OM": "OM", "PP": "PG",
    "RQ": "PR", "RW": "RW", "ST": "LC", "WA": "NA", "ZA": "ZM",
    "AZ": "AZ", "CM": "CM", "SB": "SB", "TG": "TG", "TO": "TO",
}


_TRACKING_PARAMS = {
    'utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content',
    'utm_id', 'ref', 'fbclid', 'gclid', 'msclkid', 'twclid', 'mc_cid',
    'mc_eid', 'source', 'referrer', '_ga', 'yclid',
}


def normalize_url(url: str) -> str:
    """Strip tracking params and trailing slash so the same article isn't stored twice."""
    try:
        p = urllib.parse.urlparse(url.strip())
        qs = {k: v for k, v in urllib.parse.parse_qs(p.query).items()
              if k.lower() not in _TRACKING_PARAMS}
        clean = p._replace(query=urllib.parse.urlencode(qs, doseq=True), fragment='')
        return urllib.parse.urlunparse(clean).rstrip('/')
    except Exception:
        return url.strip()


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def safe_float(val):
    try:
        return float(val) if val and val.strip() else None
    except (ValueError, TypeError):
        return None


def safe_int(val):
    try:
        return int(val) if val and val.strip() else None
    except (ValueError, TypeError):
        return None


def fips_to_iso(code):
    if not code:
        return "Unknown"
    code = code.strip().upper()
    return FIPS_TO_ISO.get(code, code)


GDELT_BASE = "http://data.gdeltproject.org/gdeltv2"


def get_latest_gdelt_urls(n=4):
    """
    Return URLs for the N most recent GDELT 2.0 export files.
    lastupdate.txt only contains the single latest file, so we compute
    previous 15-minute-interval timestamps from the latest filename.
    """
    resp = requests.get(
        f"{GDELT_BASE}/lastupdate.txt", timeout=30
    )
    resp.raise_for_status()

    latest_url = None
    for line in resp.text.strip().splitlines():
        parts = line.strip().split()
        if len(parts) == 3 and "export.CSV.zip" in parts[2]:
            latest_url = parts[2]
            break

    if not latest_url:
        return []

    match = re.search(r"(\d{14})\.export", latest_url)
    if not match:
        return [latest_url]

    base_dt = datetime.strptime(match.group(1), "%Y%m%d%H%M%S")

    urls = []
    for i in range(n):
        dt = base_dt - timedelta(minutes=15 * i)
        ts = dt.strftime("%Y%m%d%H%M%S")
        urls.append(f"{GDELT_BASE}/{ts}.export.CSV.zip")
    return urls


def get_historical_gdelt_urls(n_days, per_day=1):
    """
    Return URLs for past n_days days.  For each day, per_day evenly-spaced
    15-minute-slot timestamps are chosen (morning / noon / evening etc.).
    GDELT archives every 15 minutes starting at 000000; slots must align to
    the nearest 15-minute boundary (minutes 00, 15, 30, 45).
    """
    # Slot offsets spread across the day for the requested per_day count
    if per_day == 1:
        hours = [12]
    elif per_day == 2:
        hours = [6, 18]
    elif per_day == 3:
        hours = [6, 12, 18]
    elif per_day == 4:
        hours = [3, 9, 15, 21]
    else:
        step = 24 // per_day
        hours = [step * i for i in range(per_day)]

    today = datetime.utcnow().date()
    urls = []
    for day_offset in range(1, n_days + 1):
        day = today - timedelta(days=day_offset)
        for h in hours:
            dt = datetime(day.year, day.month, day.day, h, 0, 0)
            ts = dt.strftime("%Y%m%d%H%M%S")
            urls.append(f"{GDELT_BASE}/{ts}.export.CSV.zip")
    return urls


def download_and_parse(url):
    """Download one GDELT zip, return the top events sorted by NumMentions."""
    print(f"  Downloading {url.split('/')[-1]} ...")
    resp = requests.get(url, timeout=90)
    resp.raise_for_status()

    rows = []
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        csv_name = z.namelist()[0]
        with z.open(csv_name) as f:
            reader = csv.reader(
                io.TextIOWrapper(f, encoding="utf-8", errors="replace"),
                delimiter="\t",
            )
            for raw in reader:
                if len(raw) < len(GDELT_COLS):
                    continue
                row = dict(zip(GDELT_COLS, raw))

                # Root events only
                if row.get("IsRootEvent") != "1":
                    continue
                # Must have a source URL
                if not row.get("SOURCEURL", "").strip():
                    continue
                # Must have enough coverage
                mentions = safe_int(row.get("NumMentions")) or 0
                if mentions < 3:
                    continue
                # Must have Actor1Name AND a valid QuadClass — otherwise
                # build_title() would produce "GDELT Event XXXXXXXX" which
                # is meaningless to display.
                if not (row.get("Actor1Name") or "").strip():
                    continue
                if row.get("QuadClass", "").strip() not in QUAD_LABELS:
                    continue

                rows.append(row)

    # Sort by NumMentions descending — most significant events first
    rows.sort(key=lambda r: safe_int(r.get("NumMentions")) or 0, reverse=True)
    # Cap at 500 per file to keep DB manageable
    rows = rows[:500]
    print(f"    -> {len(rows)} significant events")
    return rows


def build_title(row):
    a1 = (row.get("Actor1Name") or "").title().strip()
    a2 = (row.get("Actor2Name") or "").title().strip()
    quad = QUAD_LABELS.get(row.get("QuadClass", ""), "")
    loc = (row.get("ActionGeo_FullName") or "").strip()

    if a1 and a2 and quad:
        title = f"{a1}: {quad} toward {a2}"
    elif a1 and quad:
        title = f"{a1}: {quad}"
    else:
        title = f"GDELT Event {row.get('GLOBALEVENTID', '')}"

    if loc:
        title += f" [{loc}]"
    return title[:500]


def save_events(rows, filename):
    conn = get_db_connection()
    cur = conn.cursor()
    saved = 0

    for row in rows:
        url = normalize_url(row.get("SOURCEURL", ""))
        if not url:
            continue

        sql_date = row.get("SQLDATE", "")
        try:
            published_at = datetime.strptime(sql_date[:8], "%Y%m%d")
        except ValueError:
            published_at = None

        country = fips_to_iso(
            row.get("ActionGeo_CountryCode")
            or row.get("Actor1Geo_CountryCode")
            or row.get("Actor2Geo_CountryCode")
        )

        root_code  = (row.get("EventRootCode") or "").strip()
        topic      = CAMEO_TO_TOPIC.get(root_code, "politics")
        frame      = CAMEO_TO_FRAME.get(root_code, "political")
        title      = build_title(row)
        avg_tone   = safe_float(row.get("AvgTone"))
        goldstein  = safe_float(row.get("GoldsteinScale"))
        mentions   = safe_int(row.get("NumMentions"))
        quad_cls   = safe_int(row.get("QuadClass"))
        event_id   = safe_int(row.get("GLOBALEVENTID"))
        lat        = safe_float(row.get("ActionGeo_Lat"))
        lon        = safe_float(row.get("ActionGeo_Long"))
        a1         = (row.get("Actor1Name") or "").strip()[:200]
        a2         = (row.get("Actor2Name") or "").strip()[:200]

        description = (
            f"{QUAD_LABELS.get(str(quad_cls or ''), 'Event')} | "
            f"Goldstein: {goldstein} | Mentions: {mentions} | "
            f"Actor1: {a1} | Actor2: {a2} | Location: {row.get('ActionGeo_FullName','')}"
        )

        try:
            cur.execute(
                """
                INSERT INTO articles
                    (title, description, content, source_name, author,
                     url, published_at, query_used, country,
                     gdelt_event_id, goldstein_scale, avg_tone,
                     num_mentions, quad_class, actor1_name, actor2_name,
                     action_geo_lat, action_geo_long)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (url) DO NOTHING
                RETURNING id
                """,
                (title, description, "", "GDELT", None,
                 url, published_at, topic, country,
                 event_id, goldstein, avg_tone,
                 mentions, quad_cls, a1, a2, lat, lon),
            )
            result = cur.fetchone()
            if not result:
                continue
            article_id = result[0]

            # Frame — derived directly from CAMEO code (no keyword scoring needed)
            cur.execute(
                """
                INSERT INTO article_frames (article_id, frame_label, score, is_dominant)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (article_id, frame_label) DO NOTHING
                """,
                (article_id, frame, 1.0, True),
            )

            # Tone — derived from AvgTone (GDELT already computed this)
            if avg_tone is not None:
                # Soft normalisation: t / (|t| + 10)  →  never hard-clips to exactly ±1
                # avg_tone ±10 → ±0.5,  ±20 → ±0.67,  ±30 → ±0.75
                normalized = round(avg_tone / (abs(avg_tone) + 10), 3)
                sentiment_label = (
                    "positive" if normalized > 0.05
                    else "negative" if normalized < -0.05
                    else "neutral"
                )
                intensity = abs(normalized)
                intensity_label = (
                    "intense" if intensity > 0.5
                    else "moderate" if intensity > 0.2
                    else "calm"
                )
                cur.execute(
                    """
                    INSERT INTO article_tone
                        (article_id, sentiment_score, sentiment_label,
                         intensity_score, intensity_label)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (article_id) DO NOTHING
                    """,
                    (article_id, round(normalized, 3), sentiment_label,
                     round(intensity, 3), intensity_label),
                )
            saved += 1

        except Exception as e:
            print(f"    Error saving event: {e}")
            continue

    conn.commit()
    cur.close()
    conn.close()
    print(f"    Saved {saved} new events")
    return saved


# ── Main ──────────────────────────────────────────────────────────────────────
if N_DAYS > 0:
    print(f"Fetching historical GDELT data: {N_DAYS} days back, {PER_DAY} file(s)/day "
          f"({N_DAYS * PER_DAY} total files)...")
    urls = get_historical_gdelt_urls(N_DAYS, PER_DAY)
else:
    print(f"Fetching {N_FILES} latest GDELT files (~{N_FILES * 15} minutes of global news)...")
    urls = get_latest_gdelt_urls(N_FILES)

total = 0
failed = 0
for url in urls:
    filename = url.split("/")[-1].replace(".export.CSV.zip", "")
    try:
        rows = download_and_parse(url)
        total += save_events(rows, filename)
    except Exception as e:
        print(f"  Skipping {filename}: {e}")
        failed += 1
        continue

print(f"\nDone — {total} new GDELT events stored."
      + (f" ({failed} files skipped)" if failed else ""))
