import functools
import ipaddress
import json
import os
import re
import socket
import urllib.parse
from collections import defaultdict
from datetime import datetime, timedelta

import psycopg2
import requests as req_lib
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

load_dotenv()
app = FastAPI(title="GNIS API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


# ── Articles ──────────────────────────────────────────────────────────────────

_BOT_FILTER = """(
    -- Must have a real title
    a.title IS NOT NULL
    AND a.title != ''
    AND a.title != '[Removed]'

    -- Block bot-challenge scraped titles
    AND (a.scraped_title IS NULL OR (
        a.scraped_title NOT ILIKE '%%just a moment%%'
        AND a.scraped_title NOT ILIKE '%%access denied%%'
        AND a.scraped_title NOT ILIKE '%%403 forbidden%%'
        AND a.scraped_title NOT ILIKE '%%you%%ve been blocked%%'
        AND a.scraped_title NOT ILIKE '%%are you a human%%'
        AND a.scraped_title NOT ILIKE '%%checking your browser%%'
    ))

    -- Block bot-challenge content
    AND (a.content IS NULL OR a.content = '' OR (
        a.content NOT ILIKE '%%just a moment%%'
        AND a.content NOT ILIKE '%%checking your browser%%'
        AND a.content NOT ILIKE '%%you%%ve been blocked%%'
        AND a.content NOT ILIKE '%%access denied%%'
        AND a.content NOT ILIKE '%%enable javascript%%'
        AND a.content NOT ILIKE '%%are you a human%%'
        AND a.content NOT ILIKE '%%cloudflare ray id%%'
        AND a.content NOT ILIKE '%%ddos protection%%'
        AND a.content NOT ILIKE '%%robot check%%'
    ))

    -- Block GDELT ghost events (no actor = fallback "GDELT Event XXXXX" title)
    -- Non-GDELT sources (Guardian, NewsAPI) legitimately have no actor name.
    AND (
        a.source_name != 'GDELT'
        OR (a.actor1_name IS NOT NULL AND a.actor1_name != '')
    )
    AND a.title NOT LIKE 'GDELT Event %%'

    -- Hide GDELT articles where scraping failed — synthetic event titles are not useful
    AND (a.source_name != 'GDELT' OR a.scraped_title IS NOT NULL)

    -- Block known paywall domains (NewsAPI leaks teasers from these)
    AND a.url NOT ILIKE '%%wsj.com%%'
    AND a.url NOT ILIKE '%%nytimes.com%%'
    AND a.url NOT ILIKE '%%ft.com%%'
    AND a.url NOT ILIKE '%%washingtonpost.com%%'
    AND a.url NOT ILIKE '%%bloomberg.com%%'
    AND a.url NOT ILIKE '%%economist.com%%'
    AND a.url NOT ILIKE '%%thetimes.co.uk%%'
    AND a.url NOT ILIKE '%%telegraph.co.uk%%'
    AND a.url NOT ILIKE '%%foreignpolicy.com%%'
    AND a.url NOT ILIKE '%%hbr.org%%'

    -- Block paywall teasers: non-GDELT articles with a very short description
    -- are almost always snippet-only placeholders rather than real content.
    AND (
        a.source_name = 'GDELT'
        OR LENGTH(COALESCE(a.description, '')) >= 80
    )
)"""


@app.get("/articles")
def get_articles(
    topic: str = None,
    country: str = None,
    sentiment: str = None,
    frame: str = None,
    date_from: str = None,
    date_to: str = None,
    sort: str = "desc",
    limit: int = 48,
    offset: int = 0,
):
    conn = get_db_connection()
    cursor = conn.cursor()

    filters = ["1=1", _BOT_FILTER]
    params = []
    if topic:
        filters.append("a.query_used = %s")
        params.append(topic)
    if country:
        filters.append("a.country = %s")
        params.append(country)
    if sentiment:
        filters.append("at.sentiment_label = %s")
        params.append(sentiment)
    if frame:
        filters.append("af.frame_label = %s")
        params.append(frame)
    if date_from:
        filters.append("DATE(a.published_at) >= %s")
        params.append(date_from)
    if date_to:
        filters.append("DATE(a.published_at) <= %s")
        params.append(date_to)

    dir_ = 'ASC' if sort == 'asc' else 'DESC'
    cursor.execute(
        f"""
        SELECT id, title, source_name, published_at,
               query_used, country, description,
               frame_label, sentiment_label, intensity_label,
               goldstein_scale, num_mentions, quad_class,
               actor1_name, actor2_name, url, avg_tone,
               image_url, scraped_title, sentiment_score
        FROM (
            SELECT
                a.id, a.title, a.source_name, a.published_at,
                a.query_used, a.country, a.description,
                af.frame_label,
                at.sentiment_label, at.intensity_label,
                a.goldstein_scale, a.num_mentions, a.quad_class,
                a.actor1_name, a.actor2_name, a.url, a.avg_tone,
                a.image_url, a.scraped_title, at.sentiment_score,
                ROW_NUMBER() OVER (
                    PARTITION BY COALESCE(a.scraped_title, a.url)
                    ORDER BY a.num_mentions DESC NULLS LAST, a.id ASC
                ) AS _rn
            FROM articles a
            LEFT JOIN LATERAL (
                SELECT frame_label FROM article_frames
                WHERE article_id = a.id AND is_dominant = true
                ORDER BY score DESC LIMIT 1
            ) af ON true
            LEFT JOIN article_tone at ON a.id = at.article_id
            WHERE {' AND '.join(filters)}
        ) _deduped
        WHERE _rn = 1
        ORDER BY published_at {dir_} NULLS LAST, id {dir_}
        LIMIT %s OFFSET %s
        """,
        params + [limit, offset],
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()

    result = []
    for r in rows:
        image_url = r[17]
        # Null out image URLs that would be blocked by the proxy (private/reserved
        # IP). The card shows a gradient background instead — no row is skipped so
        # the offset stays exact across pages and duplicates cannot occur.
        if image_url and not _safe_image_url(image_url):
            image_url = None
        result.append({
            "id": r[0], "title": r[1], "source_name": r[2],
            "published_at": str(r[3]), "topic": r[4], "country": r[5],
            "description": r[6], "dominant_frame": r[7],
            "sentiment_label": r[8], "intensity_label": r[9],
            "goldstein_scale": r[10], "num_mentions": r[11],
            "quad_class": r[12], "actor1": r[13], "actor2": r[14],
            "url": r[15], "avg_tone": r[16], "image_url": image_url,
            "scraped_title": r[18], "sentiment_score": r[19],
        })
    return result


@app.get("/articles/{article_id}/frames")
def get_article_frames(article_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT frame_label, score, is_dominant FROM article_frames WHERE article_id = %s ORDER BY score DESC",
        (article_id,),
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return [{"frame_label": r[0], "score": round(r[1], 3), "is_dominant": r[2]} for r in rows]


@app.get("/articles/{article_id}/tone")
def get_article_tone(article_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT sentiment_score, sentiment_label, intensity_score, intensity_label FROM article_tone WHERE article_id = %s",
        (article_id,),
    )
    row = cursor.fetchone()
    if row:
        cursor.close()
        conn.close()
        return {"sentiment_score": row[0], "sentiment_label": row[1], "intensity_score": row[2], "intensity_label": row[3]}
    # No pre-computed tone — fall back to GDELT avg_tone (already scaled ~-100..+100, normalise to -1..+1)
    cursor.execute("SELECT avg_tone, title, description, content FROM articles WHERE id = %s", (article_id,))
    art = cursor.fetchone()
    cursor.close()
    conn.close()
    if art:
        avg_tone = art[0]
        if avg_tone is not None:
            t = float(avg_tone)
            score = round(t / (abs(t) + 10), 3)
            label = "positive" if score >= 0.05 else "negative" if score <= -0.05 else "neutral"
            return {"sentiment_score": score, "sentiment_label": label, "intensity_score": 0, "intensity_label": "calm"}
        # No avg_tone either — run VADER in real-time on whatever text exists
        text = " ".join(filter(None, [art[1], art[2], art[3]])).strip()
        if text:
            from nltk.sentiment.vader import SentimentIntensityAnalyzer
            import nltk
            nltk.download("vader_lexicon", quiet=True)
            sia = SentimentIntensityAnalyzer()
            compound = round(sia.polarity_scores(text)["compound"], 3)
            label = "positive" if compound >= 0.05 else "negative" if compound <= -0.05 else "neutral"
            return {"sentiment_score": compound, "sentiment_label": label, "intensity_score": 0, "intensity_label": "calm"}
    return {"sentiment_score": 0, "sentiment_label": "neutral", "intensity_score": 0, "intensity_label": "calm"}


@app.get("/articles/{article_id}/content")
def get_article_content(article_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT title, description, content, url FROM articles WHERE id = %s", (article_id,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    if not row:
        return {"content": ""}
    return {"title": row[0], "description": row[1], "content": row[2] or "", "url": row[3]}


FRAME_KEYWORDS = {
    "economic": [
        # Core macro
        "economy", "economic", "economics", "gdp", "gross domestic product",
        "inflation", "deflation", "recession", "depression", "boom", "bust",
        "growth", "contraction", "stagnation", "recovery",
        # Markets and finance
        "market", "markets", "stock", "stocks", "share", "shares", "equity",
        "financial", "finance", "fiscal", "monetary", "banking", "bank", "banks",
        "interest rate", "exchange rate", "currency", "dollar", "euro", "pound",
        "bond", "bonds", "hedge fund", "capital", "investment", "investor",
        # Costs and prices
        "cost", "costs", "price", "prices", "pricing", "fee", "fees", "charge",
        "expense", "expenditure", "afford", "affordable", "affordability",
        "cheap", "expensive", "costly", "premium", "discount", "value",
        # Trade
        "trade", "tariff", "tariffs", "export", "exports", "import", "imports",
        "trade deficit", "trade surplus", "trade war", "protectionism",
        "free trade", "commerce", "commercial", "supply chain",
        # Business
        "business", "businesses", "company", "companies", "corporation",
        "industry", "industries", "manufacturing", "retail", "wholesale",
        "entrepreneur", "startup", "merger", "acquisition", "bankruptcy",
        # Employment
        "job", "jobs", "employment", "unemployment", "worker", "workers",
        "workforce", "labor", "labour", "hire", "hiring", "layoff", "layoffs",
        "wage", "wages", "salary", "salaries", "income", "earnings", "paycheck",
        "minimum wage", "living wage", "pay gap",
        # Public finance
        "budget", "tax", "taxes", "taxation", "taxpayer", "revenue", "spending",
        "debt", "deficit", "surplus", "subsidy", "subsidies", "grant", "loan",
        "credit", "interest", "austerity", "stimulus", "bailout",
        # Wealth
        "wealth", "rich", "poor", "poverty", "profit", "profits", "loss",
        "losses", "billionaire", "millionaire", "income inequality",
        "cost of living", "disposable income", "pension", "savings",
    ],
    "capacity and resources": [
        # Infrastructure
        "infrastructure", "facility", "facilities", "building", "buildings",
        "hospital", "hospitals", "school", "schools", "road", "roads",
        "bridge", "bridges", "power grid", "water supply", "sewage",
        "transport", "network", "networks", "system", "systems",
        # Human resources
        "staff", "staffing", "workforce", "manpower", "personnel", "employee",
        "employees", "volunteer", "volunteers", "shortage", "understaffed",
        "overworked", "overwhelmed", "burnout", "training", "skills",
        "expertise", "skilled", "unskilled", "recruitment", "retention",
        # Physical resources
        "supply", "supplies", "resource", "resources", "material", "materials",
        "equipment", "tool", "tools", "technology", "technology gap",
        "land", "space", "housing", "stockpile", "inventory",
        # Financial resources
        "funding", "funds", "underfunded", "budget", "allocation", "grant",
        "aid", "investment", "overstretched", "stretched thin", "capacity",
        # Access and availability
        "available", "availability", "access", "accessible", "inaccessible",
        "shortage", "shortfall", "deficit", "bottleneck", "constraint",
        "limited", "limitation", "scarcity", "scarce", "abundant",
        "distribution", "provision", "deliver", "delivery", "rollout",
        # Specific domains
        "beds", "ventilators", "ambulance", "firefighter", "first responder",
        "food bank", "shelter", "renewable energy", "clean energy",
        "broadband", "internet access", "digital divide",
    ],
    "morality": [
        # Core moral terms
        "moral", "morality", "morals", "immoral", "immorality", "amoral",
        "ethical", "ethics", "unethical", "bioethics",
        "conscience", "virtuous", "virtue", "vice", "wicked", "evil",
        "righteous", "righteousness", "corrupt", "corruption",
        # Religious
        "religious", "religion", "faith", "god", "divine", "sacred", "holy",
        "church", "mosque", "temple", "synagogue", "bible", "quran", "torah",
        "scripture", "prayer", "pray", "worship", "spiritual", "spirituality",
        "christian", "muslim", "jewish", "hindu", "buddhist",
        "pastor", "priest", "imam", "rabbi", "clergy", "diocese",
        "blasphemy", "salvation", "redemption", "sin", "sinful", "confession",
        # Values
        "value", "values", "principle", "principles", "integrity", "honesty",
        "honest", "dishonest", "deceit", "deceitful", "lie", "lying",
        "truth", "truthful", "respect", "dignity", "humility", "compassion",
        "empathy", "kindness", "generosity", "selfishness", "greed",
        "duty", "obligation", "responsibility", "accountability",
        # Social norms
        "shame", "shameful", "honor", "dishonor", "taboo", "decent", "indecent",
        "offensive", "obscene", "depravity", "perversion",
        "traditional values", "family values", "conservative values",
        # Ethical debates
        "abortion", "euthanasia", "capital punishment", "death penalty",
        "stem cell", "cloning", "genetic engineering", "animal rights",
        "right to life", "pro-life", "pro-choice", "sanctity",
    ],
    "fairness and equality": [
        # Core terms
        "fair", "fairness", "unfair", "unfairness", "equal", "equality",
        "unequal", "inequality", "equitable", "equity", "inequity",
        "just", "justice", "unjust", "injustice", "impartial", "partial",
        "balance", "balanced", "imbalance", "bias", "biased", "neutral",
        # Discrimination
        "discrimination", "discriminatory", "discriminate", "prejudice",
        "racism", "racist", "sexism", "sexist", "homophobia", "xenophobia",
        "bigotry", "bigot", "stereotype", "stereotyping",
        # Rights and representation
        "rights", "civil rights", "human rights", "minority rights",
        "representation", "underrepresented", "marginalized", "excluded",
        "privilege", "privileged", "disadvantaged", "oppressed", "oppression",
        "disenfranchised", "inclusion", "inclusive", "diversity",
        # Groups
        "women", "woman", "gender", "race", "racial", "ethnic", "ethnicity",
        "minority", "minorities", "indigenous", "native", "disability",
        "disabled", "lgbtq", "gay", "lesbian", "transgender", "nonbinary",
        "black", "white", "hispanic", "latino", "asian", "immigrant",
        # Opportunity
        "equal opportunity", "level playing field", "barrier", "barriers",
        "access", "affirmative action", "quota", "meritocracy", "merit",
        "equal pay", "pay gap", "wage gap", "glass ceiling",
        # Distribution
        "redistribution", "wealth gap", "income inequality", "disparity",
        "disparities", "gap", "divide", "underserved",
    ],
    "legality, constitutionality and jurisprudence": [
        # Legal system
        "legal", "illegal", "illegality", "lawful", "unlawful", "law", "laws",
        "lawsuit", "lawsuits", "litigation", "litigate", "sue",
        "court", "courts", "judge", "judges", "jury", "trial", "hearing",
        "verdict", "ruling", "decision", "order", "injunction", "appeal",
        # Constitutional
        "constitution", "constitutional", "unconstitutional", "amendment",
        "first amendment", "second amendment", "fourth amendment",
        "bill of rights", "supreme court", "high court", "federal court",
        "circuit court", "appellate", "precedent", "case law",
        # Legal professionals
        "attorney", "lawyer", "lawyers", "counsel", "barrister", "solicitor",
        "prosecutor", "defendant", "plaintiff", "petitioner",
        # Process
        "jurisdiction", "statute", "statutes", "ordinance", "regulation",
        "compliance", "violation", "breach", "settlement", "subpoena",
        "indicted", "indictment", "conviction", "convicted", "acquittal",
        "acquitted", "sentence", "sentencing", "probation", "parole",
        "bail", "warrant", "search warrant", "arrest warrant",
        # Rights and freedoms
        "rights", "freedom", "freedoms", "liberty", "liberties", "civil liberties",
        "due process", "equal protection", "free speech", "freedom of speech",
        "right to bear arms", "privacy rights", "search and seizure",
        # Government authority
        "authority", "mandate", "executive order", "veto", "ban",
        "prohibition", "permit", "license", "authorized", "unauthorized",
        "regulatory", "enforcement", "enforce", "overrule", "overturn",
    ],
    "policy prescription and evaluation": [
        # Policy
        "policy", "policies", "program", "programs", "initiative", "initiatives",
        "plan", "plans", "planning", "strategy", "strategies",
        "approach", "approaches", "proposal", "proposals",
        "reform", "reforms", "overhaul", "restructure", "redesign",
        # Legislation
        "bill", "legislation", "act", "statute", "regulation", "rule",
        "directive", "framework", "guidelines", "mandate", "standard",
        # Implementation
        "implement", "implementation", "enforce", "enforcement", "roll out",
        "launch", "introduce", "expand", "scale", "pilot", "test", "trial",
        "deploy", "adopt", "enact", "pass", "sign into law",
        # Evaluation
        "effective", "effectiveness", "ineffective", "evaluate", "evaluation",
        "assess", "assessment", "review", "audit", "monitor", "oversight",
        "accountability", "transparent", "transparency", "benchmark",
        "result", "results", "outcome", "outcomes", "impact", "success",
        "failure", "evidence-based", "data-driven",
        # Government
        "government", "administration", "federal", "state", "local",
        "department", "agency", "office", "committee", "commission",
        "fund", "allocate", "invest", "spend", "cut", "reduce", "increase",
        "prioritize", "target", "focus",
        # Solutions
        "solution", "solutions", "remedy", "address", "tackle", "fix", "solve",
        "response", "respond", "action", "intervene", "intervention",
        "recommendation", "recommend", "suggest", "propose", "advocate",
    ],
    "crime and punishment": [
        # Crimes
        "crime", "criminal", "crimes", "offense", "offenses", "felony", "misdemeanor",
        "murder", "homicide", "manslaughter", "killing", "kill",
        "shoot", "shooting", "gun violence", "stabbing", "knife attack",
        "assault", "battery", "attack", "violence", "violent",
        "robbery", "theft", "stealing", "steal", "burglary", "shoplifting",
        "arson", "vandalism", "trespassing",
        "fraud", "scam", "embezzlement", "bribery", "extortion", "corruption",
        "drug", "drugs", "trafficking", "drug dealing", "smuggling",
        "cartel", "gang", "organized crime", "mob",
        "terrorism", "terrorist", "bomb", "explosion", "hostage",
        "rape", "sexual assault", "abuse", "domestic violence",
        "kidnapping", "abduction", "trafficking",
        "cybercrime", "hacking", "hack", "ransomware", "phishing",
        "money laundering", "tax evasion",
        # Law enforcement
        "police", "officer", "officers", "cop", "cops", "sheriff",
        "detective", "agent", "fbi", "cia", "dea", "atf", "interpol",
        "law enforcement", "patrol", "swat", "constable",
        "arrest", "arrested", "detain", "detained", "custody",
        "chase", "pursuit", "crackdown", "raid", "sting",
        # Justice
        "prison", "jail", "incarcerated", "inmate", "prisoner", "detainee",
        "convicted", "guilty", "not guilty", "acquitted",
        "parole", "probation", "penalty", "punishment", "fine",
        "execution", "capital punishment", "death penalty", "life sentence",
        "sentence", "sentencing", "conviction",
        # Investigation
        "investigation", "investigate", "suspect", "fugitive", "wanted",
        "missing", "victim", "victims", "perpetrator", "offender",
        "evidence", "forensic", "witness", "testimony", "confession",
    ],
    "security and defense": [
        # Military
        "military", "army", "navy", "air force", "marine", "marines",
        "soldier", "soldiers", "troops", "forces", "battalion", "brigade",
        "combat", "battlefield", "front line", "war", "warfare", "armed conflict",
        "invasion", "occupation", "siege", "offensive", "counteroffensive",
        "insurgency", "guerrilla", "resistance", "rebel", "militia",
        # Weapons
        "weapon", "weapons", "arms", "gun", "guns", "rifle", "firearm",
        "missile", "missiles", "bomb", "bombs", "nuclear", "chemical weapon",
        "biological weapon", "drone", "drones", "airstrike", "air strike",
        "ammunition", "tank", "tanks", "artillery", "warship", "submarine",
        "fighter jet", "aircraft carrier",
        # Threats
        "threat", "threats", "danger", "dangerous", "risk", "attack",
        "terrorism", "terrorist", "extremism", "extremist", "radical",
        "hostile", "hostility", "aggression", "aggressive",
        "cyber attack", "cyberwarfare", "disinformation",
        # National security
        "security", "defense", "defence", "national security", "homeland",
        "intelligence", "spy", "espionage", "surveillance", "classified",
        "secret", "covert", "undercover", "counterintelligence",
        "nato", "alliance", "ally", "allies", "coalition", "border security",
        "border", "checkpoint",
        # Peace
        "ceasefire", "peace", "truce", "peace talks", "negotiation",
        "casualty", "casualties", "killed", "wounded", "death toll",
        "refugee", "displaced", "displacement", "evacuation",
        "coup", "uprising", "civil war", "revolution",
    ],
    "health and safety": [
        # Healthcare
        "health", "healthcare", "medical", "medicine", "hospital", "hospitals",
        "clinic", "clinics", "doctor", "doctors", "physician", "specialist",
        "nurse", "nurses", "paramedic", "pharmacist", "dentist",
        "patient", "patients", "care", "treatment", "treatments",
        "surgery", "operation", "procedure", "therapy", "rehabilitation",
        # Diseases
        "disease", "diseases", "illness", "illness", "condition", "disorder",
        "cancer", "tumor", "diabetes", "heart disease", "stroke", "heart attack",
        "alzheimer", "dementia", "parkinson", "arthritis", "asthma",
        "covid", "coronavirus", "pandemic", "epidemic", "endemic",
        "outbreak", "flu", "influenza", "pneumonia", "tuberculosis",
        "virus", "bacterial", "infection", "infected", "contagious",
        "hiv", "aids", "hepatitis", "malaria", "measles",
        # Public health
        "public health", "sanitation", "hygiene", "contamination",
        "air pollution", "water pollution", "food safety", "nutrition",
        "obesity", "overweight", "malnourished", "malnutrition",
        "mental health", "depression", "anxiety", "ptsd", "schizophrenia",
        "suicide", "self-harm", "addiction", "substance abuse",
        "opioid", "overdose", "alcohol", "smoking", "tobacco",
        # Interventions
        "vaccine", "vaccines", "vaccination", "immunization", "booster",
        "medication", "drug", "prescription", "antibiotic", "antiviral",
        "diagnosis", "symptom", "symptoms", "test", "screening", "scan",
        # Safety
        "safety", "safe", "unsafe", "hazard", "hazardous", "risk",
        "accident", "injury", "injuries", "fatality", "fatalities",
        "emergency", "ambulance", "fire", "disaster", "evacuation",
        "protective gear", "mask", "seatbelt", "helmet", "recall",
        "workplace safety", "occupational health",
    ],
    "quality of life": [
        # Wellbeing
        "wellbeing", "well-being", "welfare", "happiness", "life satisfaction",
        "quality of life", "standard of living", "living standards",
        "prosperity", "flourishing", "fulfillment", "comfort", "comfortable",
        "life expectancy", "healthy life", "work-life balance",
        # Economic wellbeing
        "poverty", "poor", "wealthy", "wealth", "afford", "affordable",
        "housing", "homeless", "homelessness", "rent", "mortgage",
        "food security", "food insecurity", "hunger", "starving",
        "basic needs", "necessities", "struggling", "hardship",
        "middle class", "working class", "cost of living",
        # Social services
        "social services", "welfare benefits", "welfare state", "social security",
        "pension", "retirement", "elderly care", "senior", "seniors",
        "childcare", "child care", "nursery", "daycare",
        "disability benefits", "unemployment benefits",
        # Education and opportunity
        "education", "school", "schooling", "university", "college",
        "learning", "literacy", "skill", "skills", "training",
        "upward mobility", "social mobility", "equal opportunity",
        "aspiration", "hope", "future", "potential", "dream",
        # Community and environment
        "community", "neighborhood", "urban", "rural", "city", "town",
        "parks", "recreation", "leisure", "arts", "culture", "entertainment",
        "green space", "environment", "clean environment", "pollution",
        "noise", "overcrowding",
        # Threats
        "stress", "anxiety", "burden", "struggle", "deprivation", "despair",
        "decline", "deteriorate", "worsen", "crisis", "suffering",
    ],
    "cultural identity": [
        # Culture
        "culture", "cultural", "tradition", "traditional", "traditions",
        "heritage", "customs", "custom", "practice", "practices",
        "ritual", "rituals", "ceremony", "ceremonies", "festival",
        "celebration", "art", "arts", "music", "literature", "cuisine",
        "architecture", "craft", "folklore",
        # Identity
        "identity", "identities", "national identity", "cultural identity",
        "ethnic identity", "racial identity", "sense of belonging",
        "indigenous", "native", "aboriginal", "tribal", "tribe",
        "ancestry", "roots", "heritage",
        # Language
        "language", "languages", "dialect", "bilingual", "multilingual",
        "minority language", "mother tongue", "english", "spanish",
        "official language", "linguistic",
        # Immigration
        "immigrant", "immigrants", "immigration", "migration", "migrants",
        "refugee", "asylum", "assimilation", "integration", "multicultural",
        "multiculturalism", "diaspora", "foreign", "foreigner", "expat",
        # Nationalism
        "nationalism", "nationalist", "patriotism", "patriotic", "patriot",
        "national pride", "homeland", "nativism", "nativist",
        "flag", "anthem", "national symbol", "sovereignty",
        # Social group
        "community", "communities", "ethnic group", "minority", "majority",
        "race", "racial", "religion", "religious group",
        "values", "norms", "lifestyle", "way of life", "worldview",
        "conservative", "liberal", "progressive", "traditional",
    ],
    "public opinion": [
        # Polling
        "poll", "polls", "survey", "surveys", "polling", "opinion poll",
        "approval rating", "disapproval rating", "favorability",
        "popularity", "unpopular", "popular", "gallup", "pew research",
        # Sentiment
        "opinion", "opinions", "public opinion", "sentiment", "perception",
        "attitude", "attitudes", "view", "views", "belief", "beliefs",
        "feeling", "feelings", "mood", "consensus", "public mood",
        # Support/opposition
        "support", "oppose", "opposition", "approval", "disapproval",
        "majority opinion", "minority view", "grassroots", "popular support",
        "backlash", "criticism", "outrage", "anger", "frustration",
        "satisfaction", "dissatisfaction", "trust", "distrust", "mistrust",
        "confidence", "skepticism", "cynicism",
        # Protest
        "protest", "protests", "protester", "protesters", "demonstration",
        "demonstrations", "rally", "rallies", "march", "marching",
        "petition", "petitions", "boycott", "strike", "civil unrest",
        # Media/discourse
        "public debate", "discourse", "conversation", "narrative",
        "media coverage", "social media", "twitter", "viral", "trending",
        "hashtag", "online reaction",
        # Demographics
        "voter", "voters", "constituent", "constituents", "citizen", "citizens",
        "public", "people", "community", "society", "demographic",
        "young people", "youth", "elderly", "women voters", "suburban",
    ],
    "political": [
        # Core
        "political", "politics", "politician", "politicians",
        "party", "parties", "democrat", "republican", "labour", "tory",
        "liberal", "conservative", "bipartisan", "partisan",
        "ideology", "ideological", "left-wing", "right-wing", "centrist",
        # Government
        "government", "administration", "federal", "state",
        "president", "prime minister", "chancellor", "premier",
        "minister", "secretary", "cabinet", "official",
        "parliament", "congress", "senate", "house of representatives",
        "assembly", "legislature", "legislative", "lawmaker",
        "governor", "mayor", "council", "committee", "caucus",
        # Elections
        "election", "elections", "vote", "votes", "voting", "voter", "voters",
        "ballot", "campaign", "candidate", "candidates", "primary", "caucus",
        "polling station", "electoral", "electorate", "swing state",
        "referendum", "plebiscite", "by-election",
        # Process
        "legislation", "bill", "veto", "filibuster", "debate",
        "coalition", "majority", "opposition", "cross-party",
        "lobby", "lobbying", "lobbyist", "special interest",
        "pressure group", "advocacy", "activist",
        # Movements
        "grassroots", "progressive", "reactionary", "populist",
        "nationalist", "socialist", "libertarian",
        # Power
        "power", "authority", "control", "governance", "democracy",
        "autocracy", "dictatorship", "regime", "coup", "crisis",
        "political will", "mandate", "lame duck",
    ],
    "external regulation and reputation": [
        # International relations
        "international", "global", "world", "foreign", "overseas", "abroad",
        "bilateral", "multilateral", "diplomatic", "diplomacy", "diplomat",
        "embassy", "ambassador", "consul", "consulate",
        # Bodies
        "united nations", "un", "european union", "eu", "nato", "wto",
        "imf", "world bank", "g7", "g20", "who", "unicef", "unhcr",
        "international court", "icc", "icj", "osce", "asean", "au",
        # Foreign policy
        "foreign policy", "foreign affairs", "state department",
        "secretary of state", "national interest", "geopolitical",
        "geopolitics", "superpower", "great power", "soft power", "hard power",
        # Agreements
        "sanction", "sanctions", "embargo", "trade war", "trade deal",
        "treaty", "agreement", "accord", "pact", "convention", "protocol",
        "compliance", "violation", "breach", "ratify",
        "paris agreement", "climate deal", "nuclear deal", "arms treaty",
        # Reputation
        "reputation", "image", "standing", "credibility", "influence",
        "leadership", "ally", "allies", "alliance", "rival", "adversary",
        "competitor", "isolationism", "multilateralism",
        # Specific issues
        "tariff", "trade barrier", "extraterritorial", "sovereignty",
        "territorial dispute", "border dispute", "annexation",
        "foreign aid", "development aid", "peacekeeping",
    ],
    "other": [],
}


@app.get("/articles/{article_id}/highlights")
def get_highlights(article_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT title, description, content, scraped_title FROM articles WHERE id = %s",
        (article_id,),
    )
    row = cursor.fetchone()
    cursor.execute(
        "SELECT frame_label FROM article_frames WHERE article_id = %s AND is_dominant = true",
        (article_id,),
    )
    frame_row = cursor.fetchone()
    cursor.close()
    conn.close()

    if not row:
        return {"highlights": {}, "dominant_frame": None, "dominant_keywords": [],
                "frame_scores": {}, "display_text": ""}

    dominant_frame = frame_row[0] if frame_row else None

    # Use scraped (real) title when available; fall back to GDELT title
    real_title = (row[3] or row[0] or "").strip()
    description = (row[1] or "").strip()
    content = (row[2] or "").strip()

    # Build analysis text: real title + description + content
    text_lower = f"{real_title} {description} {content}".lower()

    # Build display text: prefer scraped body content; fall back to og:description or title
    is_gdelt_desc = (
        " | goldstein:" in description.lower()
        or bool(re.match(r"(verbal|material|physical|procedural)\s", description.lower()))
    )
    if content:
        display_text = content
    elif not is_gdelt_desc and description:
        display_text = description
    elif real_title:
        display_text = real_title
    else:
        display_text = ""

    def _whole_word_match(kw, text):
        return bool(re.search(r'\b' + re.escape(kw) + r'\b', text))

    title_lower = real_title.lower()
    body_lower  = f"{description} {content}".lower()
    TITLE_WEIGHT = 5  # each title hit counts as 5 body hits

    found = {}
    frame_scores = {}
    for frame, keywords in FRAME_KEYWORDS.items():
        if not keywords:
            frame_scores[frame] = 0.0
            continue
        title_hits = {kw for kw in keywords if _whole_word_match(kw, title_lower)}
        body_hits  = {kw for kw in keywords if _whole_word_match(kw, body_lower)}
        all_hits   = title_hits | body_hits
        if all_hits:
            found[frame] = sorted(all_hits, key=len, reverse=True)[:10]
        weighted = len(title_hits) * TITLE_WEIGHT + len(body_hits - title_hits)
        frame_scores[frame] = round(weighted / len(keywords), 4)

    # Normalise scores to 0–1 relative to the highest-scoring frame
    max_score = max(frame_scores.values()) if frame_scores else 1.0
    if max_score > 0:
        frame_scores = {f: round(s / max_score, 4) for f, s in frame_scores.items()}

    dominant_keywords = []
    if dominant_frame and dominant_frame in FRAME_KEYWORDS:
        dominant_keywords = [kw for kw in FRAME_KEYWORDS[dominant_frame] if _whole_word_match(kw, text_lower)]

    return {
        "highlights": found,
        "dominant_frame": dominant_frame,
        "dominant_keywords": dominant_keywords[:12],
        "frame_scores": frame_scores,
        "display_text": display_text,
    }


@app.get("/articles/{article_id}/entities")
def get_article_entities(article_id: int):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT entity_text, entity_type, COUNT(*) AS mentions
        FROM article_entities
        WHERE article_id = %s
        GROUP BY entity_text, entity_type
        ORDER BY mentions DESC
        LIMIT 20
        """,
        (article_id,),
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return [{"text": r[0], "type": r[1], "mentions": r[2]} for r in rows]


# ── Image proxy ───────────────────────────────────────────────────────────────
# Fetches images server-side so browser hotlink-protection (403) is bypassed.

_PROXY_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
}


@functools.lru_cache(maxsize=2048)
def _safe_hostname(hostname: str) -> bool:
    """DNS + SSRF check, cached per hostname so repeated lookups are free."""
    try:
        ip = ipaddress.ip_address(socket.gethostbyname(hostname))
        return not (ip.is_private or ip.is_loopback or ip.is_reserved)
    except socket.gaierror:
        # Transient DNS failure — let the actual fetch attempt handle it
        # (it will 502 if the domain is truly unreachable, not 400)
        return True
    except Exception:
        return False


def _safe_image_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        return _safe_hostname(parsed.hostname)
    except Exception:
        return False


@app.get("/proxy/image")
def proxy_image(url: str = Query(...)):
    if not _safe_image_url(url):
        raise HTTPException(400, "Invalid or blocked URL")
    try:
        origin = "/".join(url.split("/")[:3])
        r = req_lib.get(
            url, timeout=8,
            headers={**_PROXY_HEADERS, "Referer": origin + "/"},
            stream=False,
        )
        ct = r.headers.get("content-type", "image/jpeg")
        if not ct.startswith("image/"):
            raise HTTPException(502, "Not an image")
        return Response(
            content=r.content,
            media_type=ct,
            headers={"Cache-Control": "public, max-age=86400"},
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Could not fetch image")


# ── Frames ────────────────────────────────────────────────────────────────────

@app.get("/frames/distribution")
def get_frame_distribution():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT frame_label, COUNT(*) AS count, AVG(score) AS avg_score
        FROM article_frames
        WHERE is_dominant = true
        GROUP BY frame_label
        ORDER BY count DESC
        """
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return [{"frame_label": r[0], "count": r[1], "avg_score": round(r[2], 3)} for r in rows]


# ── Map ───────────────────────────────────────────────────────────────────────

@app.get("/map/data")
def get_map_data():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT
            country,
            frame_label,
            sentiment_label,
            intensity_label,
            COUNT(*) AS article_count
        FROM (
            SELECT DISTINCT ON (COALESCE(a.scraped_title, a.url))
                a.country,
                af.frame_label,
                at.sentiment_label,
                at.intensity_label
            FROM articles a
            LEFT JOIN LATERAL (
                SELECT frame_label FROM article_frames
                WHERE article_id = a.id AND is_dominant = true
                ORDER BY score DESC LIMIT 1
            ) af ON true
            LEFT JOIN article_tone at ON a.id = at.article_id
            WHERE a.country NOT IN ('Unknown') AND a.country IS NOT NULL
            ORDER BY COALESCE(a.scraped_title, a.url), a.num_mentions DESC NULLS LAST
        ) _deduped
        GROUP BY country, frame_label, sentiment_label, intensity_label
        ORDER BY article_count DESC
        """
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return [
        {
            "country": r[0], "dominant_frame": r[1],
            "sentiment": r[2], "intensity": r[3], "article_count": r[4],
        }
        for r in rows
    ]


# ── Trends ────────────────────────────────────────────────────────────────────

@app.get("/trends/sentiment")
def get_sentiment_trend(topic: str = None, days: int = 30):
    conn = get_db_connection()
    cursor = conn.cursor()
    cutoff = datetime.now() - timedelta(days=days)

    params = [cutoff]
    extra = ""
    if topic:
        extra = "AND a.query_used = %s"
        params.append(topic)

    cursor.execute(
        f"""
        SELECT DATE(a.published_at) AS date, at.sentiment_label, COUNT(*) AS cnt
        FROM articles a
        JOIN article_tone at ON a.id = at.article_id
        WHERE a.published_at >= %s {extra}
        GROUP BY DATE(a.published_at), at.sentiment_label
        ORDER BY date
        """,
        params,
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()

    data = defaultdict(lambda: {"positive": 0, "negative": 0, "neutral": 0})
    for date_val, sentiment, cnt in rows:
        data[str(date_val)][sentiment] = cnt
    return [{"date": d, **counts} for d, counts in sorted(data.items())]


# ── Graph ─────────────────────────────────────────────────────────────────────

@app.get("/graph/data")
def get_graph_data():
    graph_path = os.path.join(os.path.dirname(__file__), "graph_data.json")
    if not os.path.exists(graph_path):
        return {"nodes": [], "links": [], "message": "Run graph_analysis.py first"}
    with open(graph_path) as f:
        return json.load(f)


# ── Prediction ────────────────────────────────────────────────────────────────

@app.get("/predict/trending")
def get_trending_topics():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        WITH this_week AS (
            SELECT query_used, COUNT(*) AS cnt
            FROM articles
            WHERE published_at >= NOW() - INTERVAL '7 days'
            GROUP BY query_used
        ),
        last_week AS (
            SELECT query_used, COUNT(*) AS cnt
            FROM articles
            WHERE published_at >= NOW() - INTERVAL '14 days'
              AND published_at <  NOW() - INTERVAL '7 days'
            GROUP BY query_used
        )
        SELECT
            t.query_used,
            t.cnt                                                           AS this_week,
            COALESCE(l.cnt, 0)                                              AS last_week,
            ROUND(
                (t.cnt - COALESCE(l.cnt, 0))::NUMERIC
                / GREATEST(COALESCE(l.cnt, 1), 1) * 100,
                1
            )                                                               AS growth_pct
        FROM this_week t
        LEFT JOIN last_week l ON t.query_used = l.query_used
        ORDER BY growth_pct DESC
        LIMIT 10
        """
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return [
        {"topic": r[0], "this_week": r[1], "last_week": r[2], "growth_pct": float(r[3])}
        for r in rows
    ]
