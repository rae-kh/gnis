# Global Narrative Intelligence System — Full Project Outline

> **Course:** Big Data | **Stack:** Guardian API · PostgreSQL · FastAPI · PySpark · AWS S3 · EMR · OpenLayers

---

## Table of Contents

1. [Current State Assessment](#1-current-state-assessment)
2. [Layer 1 — Data Ingestion](#2-layer-1--data-ingestion)
3. [Layer 2 — Hadoop / MapReduce](#3-layer-2--hadoop--mapreduce)
4. [Layer 3 — NLP Pipeline Upgrades](#4-layer-3--nlp-pipeline-upgrades)
5. [Layer 4 — AWS Integration](#5-layer-4--aws-integration-detailed)
6. [Layer 5 — Graph Analysis](#6-layer-5--graph-analysis)
7. [Layer 6 — Frontend](#7-layer-6--frontend-major-gap)
8. [Layer 7 — Prediction Module](#8-layer-7--prediction-module)
9. [Exact Next Steps (in order)](#9-exact-next-steps-in-order)
10. [What Will Make This Stand Out](#10-what-will-make-this-stand-out)

---

## 1. Current State Assessment

### What's Working and Good

| File | Status | Notes |
|---|---|---|
| `fetch_guardian.py` | ✅ Good | Clean, multi-query, paginated |
| `tone_analysis.py` | ✅ Functional | TextBlob works but limited |
| `analyze_frames.py` | ✅ Functional | Keyword scoring is reasonable |
| `scrape_fulltext.py` | ✅ Smart | newspaper3k is the right call |
| `main.py` (FastAPI) | ✅ Good | Well-structured endpoints |
| `scheduler.py` | ✅ Works | But only runs locally |
| `pyspark_analysis.py` | ⚠️ Partial | Runs locally via pandas→Spark workaround |

### What Needs Fixing

| File | Problem |
|---|---|
| `main.js` (OpenLayers) | Still the boilerplate Islamabad demo — no connection to real database |
| `points.geojson` | Hardcoded dummy data, not live from backend |
| `assign_countries.py` | **Does not exist** — referenced in `scheduler.py` but never written |
| `pyspark_analysis.py` | pandas → Spark workaround defeats the purpose; Spark should read from S3 or HDFS |

---

## 2. Layer 1 — Data Ingestion

### What You Have

Guardian API + NewsAPI fetching directly into PostgreSQL.

### What It Needs — S3 Raw Storage

You should be writing raw fetched data to **AWS S3 as JSON files** before touching PostgreSQL. The flow should be:

```
Guardian API → Raw JSON → S3 bucket (raw/) → Processed → S3 (processed/) → PostgreSQL
```

This is what makes it a Big Data system. Your S3 bucket structure should look like:

```
s3://your-bucket/
  raw/
    guardian/2026-04-29/article_batch_001.json
    newsapi/2026-04-29/article_batch_001.json
  processed/
    frames/
    tone/
  spark-output/
    frame_distribution.csv
    sentiment_by_country.csv
```

Add `boto3` to your requirements and after each Guardian fetch, call `s3.put_object()` with the raw JSON before saving to PostgreSQL. This is a one-function addition to `fetch_guardian.py`:

```python
import boto3, json

s3 = boto3.client('s3')

def upload_to_s3(articles, query, date_str):
    key = f"raw/guardian/{date_str}/{query}_batch.json"
    s3.put_object(
        Bucket=os.getenv("S3_BUCKET"),
        Key=key,
        Body=json.dumps(articles)
    )
```

### GDELT — Your Strongest Big Data Move

Your project plan mentions GDELT and it's genuinely the right call. The GDELT 2.0 Event Database publishes a new 15-minute CSV to a **public S3 bucket** constantly. You can point Spark directly at it with no API key:

```python
spark.read.csv("s3://gdelt-open-data/v2/events/...")
```

This demonstrates true Big Data ingestion at scale and will impress course evaluators considerably. GDELT gives you 100+ languages, geolocation built-in, and millions of records — something the Guardian API alone cannot match.

---

## 3. Layer 2 — Hadoop / MapReduce

This is your **weakest layer** and it is a course requirement. Your `pyspark_analysis.py` does Spark aggregations, but there is no Hadoop MapReduce job at all.

### Recommended MapReduce Job — Word Co-occurrence

This is simple to implement, meaningful, and feeds directly into your graph analysis layer.

- **Map phase:** For each article, emit every pair of words that appear together
- **Reduce phase:** Count how often each pair co-occurs across the entire corpus
- **Output:** Goes to S3 as CSV, then Spark reads it for graph and visualization

```python
from mrjob.job import MRJob

class CoOccurrence(MRJob):
    def mapper(self, _, line):
        data = json.loads(line)
        words = data['content'].lower().split()
        words = [w for w in words if len(w) > 4]  # filter short words
        for i, w1 in enumerate(words):
            for w2 in words[i+1:i+6]:             # window of 5
                yield tuple(sorted([w1, w2])), 1

    def reducer(self, pair, counts):
        yield pair, sum(counts)
```

### Alternative — Topic Frequency per Country

- **Map phase:** Emit `(country, topic)` pairs from each article
- **Reduce phase:** Count occurrences per country-topic combination
- **Output:** Powers the choropleth map layer

### Running on AWS EMR

Submit your job as an EMR Step rather than running locally. EMR reads from S3 and writes results back to S3. Screenshot the EMR console — this is your proof for the course.

---

## 4. Layer 3 — NLP Pipeline Upgrades

### 4.1 Sentiment — Upgrade TextBlob

TextBlob is too weak for news text. Two better options:

**VADER** (easier, already in your NLTK install):
```python
from nltk.sentiment.vader import SentimentIntensityAnalyzer
sid = SentimentIntensityAnalyzer()
scores = sid.polarity_scores(text)  # returns compound, pos, neg, neu
```

**Transformer model** (more accurate, you already have `transformers` in requirements):
```python
from transformers import pipeline
classifier = pipeline("sentiment-analysis",
                      model="cardiffnlp/twitter-roberta-base-sentiment")
```

Store results in a `sentiment_v2` column alongside your existing TextBlob scores so you can compare methods.

### 4.2 NER — Completely Missing, Required by Project Plan

None of your scripts implement Named Entity Recognition. Add spaCy to extract people, organizations, and locations from article text. This feeds both your GIS layer and your graph layer.

**Install:**
```bash
pip install spacy
python -m spacy download en_core_web_sm
```

**New file — `extract_entities.py`:**
```python
import spacy
nlp = spacy.load("en_core_web_sm")

def extract_entities(text):
    doc = nlp(text)
    return [
        {"text": ent.text, "label": ent.label_}
        for ent in doc.ents
        if ent.label_ in ("GPE", "ORG", "PERSON", "LOC")
    ]
```

**New database table:**
```sql
CREATE TABLE article_entities (
    id          SERIAL PRIMARY KEY,
    article_id  INTEGER REFERENCES articles(id),
    entity_text TEXT,
    entity_type TEXT   -- GPE, ORG, PERSON, LOC
);
```

### 4.3 Topic Modeling — LDA (Listed in Plan, Not Implemented)

Use `gensim` for LDA. Run it over your corpus and extract 10–15 topics. Each topic is a cluster of words. Map articles to topics probabilistically.

```python
from gensim import corpora, models

dictionary = corpora.Dictionary(tokenized_docs)
corpus = [dictionary.doc2bow(doc) for doc in tokenized_docs]
lda_model = models.LdaModel(corpus, num_topics=12, id2word=dictionary, passes=10)
```

This gives you a "what is being discussed" layer that's distinct from your keyword frame analysis.

### 4.4 Country Assignment — `assign_countries.py` Is Missing

Your FastAPI `/map/data` endpoint depends on `a.country` but you have no script that populates this column. Write it using your NER output:

```python
import pycountry

def resolve_country(entity_text):
    try:
        return pycountry.countries.search_fuzzy(entity_text)[0].alpha_2
    except:
        return None

# For each article, find GPE entities, resolve to ISO codes
# Store the most-mentioned country as articles.country
```

For Guardian articles, the `webUrl` often contains country-level section hints as a fallback.

---

## 5. Layer 4 — AWS Integration (Detailed)

### Services You Need and How to Use Each

| AWS Service | Purpose | Priority |
|---|---|---|
| S3 | Raw data storage, Spark I/O, all outputs | ⭐ Essential |
| EMR | Run Hadoop MapReduce + PySpark at scale | ⭐ Essential |
| RDS | Cloud-hosted PostgreSQL | 🔵 Optional but clean |
| Lambda + EventBridge | Replace your local `scheduler.py` | 🔵 Optional |

### S3 — Central Storage Hub

Everything flows through S3. Add boto3 to all fetch and processing scripts. The key principle: **write to S3 first, then process.**

### EMR — Replacing Local Spark

Change your `pyspark_analysis.py` to read from S3 instead of pandas:

```python
# Instead of: df = spark.createDataFrame(df_pandas)
# Do this:
df = spark.read.json("s3://your-bucket/raw/guardian/")
```

Submit as an EMR Step:
```bash
aws emr add-steps --cluster-id j-XXXXX \
  --steps Type=Spark,Name="Frame Analysis",\
  Args=[--deploy-mode,cluster,s3://your-bucket/pyspark_analysis.py]
```

### Lambda — Cloud Scheduler

Your `scheduler.py` stops when your laptop closes. An EventBridge rule triggering a Lambda function is the AWS-native replacement:

```
EventBridge (cron: every 6 hours)
    → Lambda function
        → Triggers EMR Step (fetch + process pipeline)
```

**Minimum viable AWS integration for the course:** S3 for storage + EMR for at least one Spark or MapReduce job. That alone satisfies the Big Data + cloud requirement.

---

## 6. Layer 5 — Graph Analysis

This is a **course requirement that is completely unimplemented.** Build an entity-relationship graph from your NER and co-occurrence data.

### Graph Structure

| Element | Examples |
|---|---|
| **Nodes** | Countries, Organizations, Topics, People |
| **Edges** | Co-occurrence in same article, Topic dominates Country, Entity mentions Entity |

### Implementation with NetworkX

```python
import networkx as nx
import json

G = nx.Graph()

# Add entity nodes from article_entities table
# Add edges from co-occurrence MapReduce output

# Compute metrics
degree_centrality    = nx.degree_centrality(G)
betweenness          = nx.betweenness_centrality(G)
communities          = nx.community.greedy_modularity_communities(G)

# Export for frontend
graph_data = nx.node_link_data(G)
with open("graph_data.json", "w") as f:
    json.dump(graph_data, f)
```

### Graph Metrics to Compute and Report

- **Degree centrality:** Which entities are most connected (most discussed alongside others)
- **Betweenness centrality:** Which entities bridge different topic clusters
- **Community detection:** Which topics and countries naturally cluster together
- **Hub entities:** Organizations or countries that appear across many different topic frames

The graph JSON gets served by a new FastAPI endpoint `/graph/data` and rendered in the frontend as a D3.js force-directed network.

---

## 7. Layer 6 — Frontend (Major Gap)

Your current frontend is the OpenLayers starter template with hardcoded Islamabad points. It needs to become your actual dashboard.

### 7.1 Map Layer — Connect to Real Data

Replace the hardcoded `points.geojson` with a fetch from your API:

```javascript
// In main.js, replace static GeoJSON source with:
fetch('http://localhost:8000/map/data')
  .then(r => r.json())
  .then(data => {
    const features = data.map(d => new Feature({
      geometry: new Point(fromLonLat(countryCoords[d.country])),
      sentiment: d.sentiment,
      frame: d.dominant_frame,
      count: d.article_count
    }));
    vectorSource.addFeatures(features);
  });
```

**Map layers to build:**

- **Choropleth layer:** Color countries by dominant sentiment (red = negative, green = positive, grey = neutral)
- **Bubble layer:** Circle size = article count, color = dominant frame
- **Layer toggle:** Switch between sentiment view, frame view, and intensity view
- **Popup on country click:** Top frame, article count, dominant sentiment, trending topics

### 7.2 Sidebar — Article Feed

Pull live from `/articles` endpoint:

- Article list: title, source badge, frame badge, sentiment indicator
- Click to expand: frame breakdown bar chart + keyword highlights from `/articles/{id}/highlights`
- Filter controls: by topic, by country, by sentiment, by date range

### 7.3 Charts Panel

| Chart | Data Source | Type |
|---|---|---|
| Frame distribution | `/frames/distribution` | Horizontal bar chart |
| Sentiment over time | New `/trends/sentiment` endpoint | Line chart |
| Topic frequency | Spark output from S3 | Bar chart |
| Entity network | `/graph/data` | D3 force-directed graph |

### 7.4 New FastAPI Endpoint Needed

Add a time-series endpoint to `main.py`:

```python
@app.get("/trends/sentiment")
def get_sentiment_trend(topic: str = None, days: int = 30):
    # GROUP BY DATE(published_at), sentiment_label
    # WHERE query_used = topic (optional filter)
    # Returns: [{date, positive_count, negative_count, neutral_count}]
```

---

## 8. Layer 7 — Prediction Module

### Option A — Sentiment Trend Forecasting (More Technical)

For each topic, you have sentiment scores over time. Use ARIMA to forecast the next 7-day sentiment trend:

```python
from statsmodels.tsa.arima.model import ARIMA

model = ARIMA(sentiment_series, order=(1, 1, 1))
forecast = model.fit().forecast(steps=7)
```

Expose as `/predict/sentiment-trend?topic=economy`. This is more technically impressive.

### Option B — Trending Topic Detection (More Explainable)

Track article counts per topic week-over-week. Flag topics with >20% growth as "trending." Simple, explainable, and defensible in a presentation:

```python
@app.get("/predict/trending")
def get_trending_topics():
    # Compare this week vs last week article counts per topic
    # Return topics with highest week-over-week growth rate
```

**Recommendation:** Implement Option B first (it's a few SQL queries), then add Option A if time allows. For a course project, being able to clearly explain your prediction logic matters more than model complexity.

---

## 9. Exact Next Steps (in order)

### Phase 1 — Fix Broken Pieces (Do This First)

- [ ] Write `assign_countries.py` using NER + pycountry
- [ ] Connect OpenLayers map to FastAPI backend (replace hardcoded GeoJSON)
- [ ] Add `/trends/sentiment` time-series endpoint to `main.py`
- [ ] Add `/graph/data` endpoint to `main.py`

### Phase 2 — Add AWS S3 (30–60 minutes)

- [ ] Install boto3, create an S3 bucket with the folder structure above
- [ ] Add `upload_to_s3()` to `fetch_guardian.py` after each batch
- [ ] Modify `pyspark_analysis.py` to read from S3 instead of pandas workaround

### Phase 3 — Add NER (1–2 hours)

- [ ] Install spaCy, download `en_core_web_sm`
- [ ] Write `extract_entities.py`
- [ ] Create `article_entities` table in PostgreSQL
- [ ] Run on all existing articles, use results to populate `articles.country`

### Phase 4 — Write One MapReduce Job (2–3 hours)

- [ ] Install mrjob
- [ ] Write word co-occurrence MapReduce job
- [ ] Test locally on a sample of articles
- [ ] Submit to AWS EMR and screenshot the cluster console

### Phase 5 — Graph Analysis (2–3 hours)

- [ ] Use NetworkX on entity + co-occurrence data
- [ ] Compute centrality metrics
- [ ] Export `graph_data.json` to S3 and serve from FastAPI

### Phase 6 — Polish the Frontend (3–5 hours)

- [ ] Implement sentiment choropleth on the map
- [ ] Build article feed sidebar
- [ ] Add frame breakdown charts per article
- [ ] Add D3.js force-directed graph for entity relationships
- [ ] Add topic trend line charts

### Phase 7 — GDELT + Prediction (if time permits)

- [ ] Point Spark at public GDELT S3 bucket, run sentiment aggregation by country
- [ ] Implement trending topic prediction endpoint
- [ ] (Optional) Add ARIMA sentiment forecasting

---

## 10. What Will Make This Stand Out

| Improvement | Effort | Impact |
|---|---|---|
| Choropleth sentiment map | Medium | Very high — it's what evaluators see first |
| AWS S3 + EMR integration | Low–Medium | High — satisfies the core Big Data requirement |
| NER-based entity extraction | Medium | High — connects map, graph, and country layers |
| GDELT as data source | Low | Very high — true Big Data scale, zero API cost |
| Graph analysis with NetworkX | Medium | High — unique and visually impressive |
| ARIMA trend forecasting | High | Medium — impressive but hard to explain quickly |

### The Honest Priority

The project plan is well-designed. The gap right now is that **several layers exist only on paper:**

- The frontend doesn't talk to the backend
- The backend has a missing script (`assign_countries.py`)
- The Big Data infrastructure (S3/EMR) hasn't been wired in

**Closing those gaps is more valuable than adding new features.** A complete, working system with S3 + EMR + a live choropleth map will score better than an incomplete system with ten half-built features.

---

*Generated April 2026 — Global Narrative Intelligence System, Big Data Course Project*
