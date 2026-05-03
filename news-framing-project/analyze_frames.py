"""
Frame classification — same keywords and whole-word matching as the live
highlights endpoint in main.py, so card labels always match panel bars.

Run:
    python analyze_frames.py           # only unscored articles
    python analyze_frames.py --all     # re-score every article
"""

import os
import re
import sys
import psycopg2
from dotenv import load_dotenv

load_dotenv()

RERUN_ALL = "--all" in sys.argv

# ── Shared keyword list (mirrors main.py FRAME_KEYWORDS exactly) ──────────────
FRAME_KEYWORDS = {
    "economic": [
        "economy", "economic", "economics", "gdp", "gross domestic product",
        "inflation", "deflation", "recession", "depression", "boom", "bust",
        "growth", "contraction", "stagnation", "recovery",
        "market", "markets", "stock", "stocks", "share", "shares", "equity",
        "financial", "finance", "fiscal", "monetary", "banking", "bank", "banks",
        "interest rate", "exchange rate", "currency", "dollar", "euro", "pound",
        "bond", "bonds", "hedge fund", "capital", "investment", "investor",
        "cost", "costs", "price", "prices", "pricing", "fee", "fees", "charge",
        "expense", "expenditure", "afford", "affordable", "affordability",
        "cheap", "expensive", "costly", "premium", "discount", "value",
        "trade", "tariff", "tariffs", "export", "exports", "import", "imports",
        "trade deficit", "trade surplus", "trade war", "protectionism",
        "free trade", "commerce", "commercial", "supply chain",
        "business", "businesses", "company", "companies", "corporation",
        "industry", "industries", "manufacturing", "retail", "wholesale",
        "entrepreneur", "startup", "merger", "acquisition", "bankruptcy",
        "job", "jobs", "employment", "unemployment", "worker", "workers",
        "workforce", "labor", "labour", "hire", "hiring", "layoff", "layoffs",
        "wage", "wages", "salary", "salaries", "income", "earnings", "paycheck",
        "minimum wage", "living wage", "pay gap",
        "budget", "tax", "taxes", "taxation", "taxpayer", "revenue", "spending",
        "debt", "deficit", "surplus", "subsidy", "subsidies", "grant", "loan",
        "credit", "interest", "austerity", "stimulus", "bailout",
        "wealth", "rich", "poor", "poverty", "profit", "profits", "loss",
        "losses", "billionaire", "millionaire", "income inequality",
        "cost of living", "disposable income", "pension", "savings",
    ],
    "capacity and resources": [
        "infrastructure", "facility", "facilities", "building", "buildings",
        "hospital", "hospitals", "school", "schools", "road", "roads",
        "bridge", "bridges", "power grid", "water supply", "sewage",
        "transport", "network", "networks", "system", "systems",
        "staff", "staffing", "workforce", "manpower", "personnel", "employee",
        "employees", "volunteer", "volunteers", "shortage", "understaffed",
        "overworked", "overwhelmed", "burnout", "training", "skills",
        "expertise", "skilled", "unskilled", "recruitment", "retention",
        "supply", "supplies", "resource", "resources", "material", "materials",
        "equipment", "tool", "tools", "technology", "technology gap",
        "land", "space", "housing", "stockpile", "inventory",
        "funding", "funds", "underfunded", "budget", "allocation", "grant",
        "aid", "investment", "overstretched", "stretched thin", "capacity",
        "available", "availability", "access", "accessible", "inaccessible",
        "shortage", "shortfall", "deficit", "bottleneck", "constraint",
        "limited", "limitation", "scarcity", "scarce", "abundant",
        "distribution", "provision", "deliver", "delivery", "rollout",
        "beds", "ventilators", "ambulance", "firefighter", "first responder",
        "food bank", "shelter", "renewable energy", "clean energy",
        "broadband", "internet access", "digital divide",
    ],
    "morality": [
        "moral", "morality", "morals", "immoral", "immorality", "amoral",
        "ethical", "ethics", "unethical", "bioethics",
        "conscience", "virtuous", "virtue", "vice", "wicked", "evil",
        "righteous", "righteousness", "corrupt", "corruption",
        "religious", "religion", "faith", "god", "divine", "sacred", "holy",
        "church", "mosque", "temple", "synagogue", "bible", "quran", "torah",
        "scripture", "prayer", "pray", "worship", "spiritual", "spirituality",
        "christian", "muslim", "jewish", "hindu", "buddhist",
        "pastor", "priest", "imam", "rabbi", "clergy", "diocese",
        "blasphemy", "salvation", "redemption", "sin", "sinful", "confession",
        "value", "values", "principle", "principles", "integrity", "honesty",
        "honest", "dishonest", "deceit", "deceitful", "lie", "lying",
        "truth", "truthful", "respect", "dignity", "humility", "compassion",
        "empathy", "kindness", "generosity", "selfishness", "greed",
        "duty", "obligation", "responsibility", "accountability",
        "shame", "shameful", "honor", "dishonor", "taboo", "decent", "indecent",
        "offensive", "obscene", "depravity", "perversion",
        "traditional values", "family values", "conservative values",
        "abortion", "euthanasia", "capital punishment", "death penalty",
        "stem cell", "cloning", "genetic engineering", "animal rights",
        "right to life", "pro-life", "pro-choice", "sanctity",
    ],
    "fairness and equality": [
        "fair", "fairness", "unfair", "unfairness", "equal", "equality",
        "unequal", "inequality", "equitable", "equity", "inequity",
        "just", "justice", "unjust", "injustice", "impartial", "partial",
        "balance", "balanced", "imbalance", "bias", "biased", "neutral",
        "discrimination", "discriminatory", "discriminate", "prejudice",
        "racism", "racist", "sexism", "sexist", "homophobia", "xenophobia",
        "bigotry", "bigot", "stereotype", "stereotyping",
        "rights", "civil rights", "human rights", "minority rights",
        "representation", "underrepresented", "marginalized", "excluded",
        "privilege", "privileged", "disadvantaged", "oppressed", "oppression",
        "disenfranchised", "inclusion", "inclusive", "diversity",
        "women", "woman", "gender", "race", "racial", "ethnic", "ethnicity",
        "minority", "minorities", "indigenous", "native", "disability",
        "disabled", "lgbtq", "gay", "lesbian", "transgender", "nonbinary",
        "black", "white", "hispanic", "latino", "asian", "immigrant",
        "equal opportunity", "level playing field", "barrier", "barriers",
        "affirmative action", "quota", "meritocracy", "merit",
        "equal pay", "pay gap", "wage gap", "glass ceiling",
        "redistribution", "wealth gap", "income inequality", "disparity",
        "disparities", "gap", "divide", "underserved",
    ],
    "legality, constitutionality and jurisprudence": [
        "legal", "illegal", "illegality", "lawful", "unlawful", "law", "laws",
        "lawsuit", "lawsuits", "litigation", "litigate", "sue",
        "court", "courts", "judge", "judges", "jury", "trial", "hearing",
        "verdict", "ruling", "decision", "order", "injunction", "appeal",
        "constitution", "constitutional", "unconstitutional", "amendment",
        "first amendment", "second amendment", "fourth amendment",
        "bill of rights", "supreme court", "high court", "federal court",
        "circuit court", "appellate", "precedent", "case law",
        "attorney", "lawyer", "lawyers", "counsel", "barrister", "solicitor",
        "prosecutor", "defendant", "plaintiff", "petitioner",
        "jurisdiction", "statute", "statutes", "ordinance", "regulation",
        "compliance", "violation", "breach", "settlement", "subpoena",
        "indicted", "indictment", "conviction", "convicted", "acquittal",
        "acquitted", "sentence", "sentencing", "probation", "parole",
        "bail", "warrant", "search warrant", "arrest warrant",
        "rights", "freedom", "freedoms", "liberty", "liberties", "civil liberties",
        "due process", "equal protection", "free speech", "freedom of speech",
        "right to bear arms", "privacy rights", "search and seizure",
        "authority", "mandate", "executive order", "veto", "ban",
        "prohibition", "permit", "license", "authorized", "unauthorized",
        "regulatory", "enforcement", "enforce", "overrule", "overturn",
    ],
    "policy prescription and evaluation": [
        "policy", "policies", "program", "programs", "initiative", "initiatives",
        "plan", "plans", "planning", "strategy", "strategies",
        "approach", "approaches", "proposal", "proposals",
        "reform", "reforms", "overhaul", "restructure", "redesign",
        "bill", "legislation", "act", "statute", "regulation", "rule",
        "directive", "framework", "guidelines", "mandate", "standard",
        "implement", "implementation", "enforce", "enforcement", "roll out",
        "launch", "introduce", "expand", "scale", "pilot", "test", "trial",
        "deploy", "adopt", "enact", "pass", "sign into law",
        "effective", "effectiveness", "ineffective", "evaluate", "evaluation",
        "assess", "assessment", "review", "audit", "monitor", "oversight",
        "accountability", "transparent", "transparency", "benchmark",
        "result", "results", "outcome", "outcomes", "impact", "success",
        "failure", "evidence-based", "data-driven",
        "government", "administration", "federal", "state", "local",
        "department", "agency", "office", "committee", "commission",
        "fund", "allocate", "invest", "spend", "cut", "reduce", "increase",
        "prioritize", "target", "focus",
        "solution", "solutions", "remedy", "address", "tackle", "fix", "solve",
        "response", "respond", "action", "intervene", "intervention",
        "recommendation", "recommend", "suggest", "propose", "advocate",
    ],
    "crime and punishment": [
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
        "kidnapping", "abduction",
        "cybercrime", "hacking", "hack", "ransomware", "phishing",
        "money laundering", "tax evasion",
        "police", "officer", "officers", "cop", "cops", "sheriff",
        "detective", "agent", "fbi", "cia", "dea", "atf", "interpol",
        "law enforcement", "patrol", "swat", "constable",
        "arrest", "arrested", "detain", "detained", "custody",
        "chase", "pursuit", "crackdown", "raid", "sting",
        "prison", "jail", "incarcerated", "inmate", "prisoner", "detainee",
        "convicted", "guilty", "not guilty", "acquitted",
        "parole", "probation", "penalty", "punishment", "fine",
        "execution", "capital punishment", "death penalty", "life sentence",
        "sentence", "sentencing", "conviction",
        "investigation", "investigate", "suspect", "fugitive", "wanted",
        "missing", "victim", "victims", "perpetrator", "offender",
        "evidence", "forensic", "witness", "testimony", "confession",
    ],
    "security and defense": [
        "military", "army", "navy", "air force", "marine", "marines",
        "soldier", "soldiers", "troops", "forces", "battalion", "brigade",
        "combat", "battlefield", "front line", "war", "warfare", "armed conflict",
        "invasion", "occupation", "siege", "offensive", "counteroffensive",
        "insurgency", "guerrilla", "resistance", "rebel", "militia",
        "weapon", "weapons", "arms", "gun", "guns", "rifle", "firearm",
        "missile", "missiles", "bomb", "bombs", "nuclear", "chemical weapon",
        "biological weapon", "drone", "drones", "airstrike", "air strike",
        "ammunition", "tank", "tanks", "artillery", "warship", "submarine",
        "fighter jet", "aircraft carrier",
        "threat", "threats", "danger", "dangerous", "risk", "attack",
        "terrorism", "terrorist", "extremism", "extremist", "radical",
        "hostile", "hostility", "aggression", "aggressive",
        "cyber attack", "cyberwarfare", "disinformation",
        "security", "defense", "defence", "national security", "homeland",
        "intelligence", "spy", "espionage", "surveillance", "classified",
        "secret", "covert", "undercover", "counterintelligence",
        "nato", "alliance", "ally", "allies", "coalition", "border security",
        "border", "checkpoint",
        "ceasefire", "peace", "truce", "peace talks", "negotiation",
        "casualty", "casualties", "killed", "wounded", "death toll",
        "refugee", "displaced", "displacement", "evacuation",
        "coup", "uprising", "civil war", "revolution",
    ],
    "health and safety": [
        "health", "healthcare", "medical", "medicine", "hospital", "hospitals",
        "clinic", "clinics", "doctor", "doctors", "physician", "specialist",
        "nurse", "nurses", "paramedic", "pharmacist", "dentist",
        "patient", "patients", "care", "treatment", "treatments",
        "surgery", "operation", "procedure", "therapy", "rehabilitation",
        "disease", "diseases", "illness", "condition", "disorder",
        "cancer", "tumor", "diabetes", "heart disease", "stroke", "heart attack",
        "alzheimer", "dementia", "parkinson", "arthritis", "asthma",
        "covid", "coronavirus", "pandemic", "epidemic", "endemic",
        "outbreak", "flu", "influenza", "pneumonia", "tuberculosis",
        "virus", "bacterial", "infection", "infected", "contagious",
        "hiv", "aids", "hepatitis", "malaria", "measles",
        "public health", "sanitation", "hygiene", "contamination",
        "air pollution", "water pollution", "food safety", "nutrition",
        "obesity", "overweight", "malnourished", "malnutrition",
        "mental health", "depression", "anxiety", "ptsd", "schizophrenia",
        "suicide", "self-harm", "addiction", "substance abuse",
        "opioid", "overdose", "alcohol", "smoking", "tobacco",
        "vaccine", "vaccines", "vaccination", "immunization", "booster",
        "medication", "drug", "prescription", "antibiotic", "antiviral",
        "diagnosis", "symptom", "symptoms", "test", "screening", "scan",
        "safety", "safe", "unsafe", "hazard", "hazardous", "risk",
        "accident", "injury", "injuries", "fatality", "fatalities",
        "emergency", "ambulance", "fire", "disaster", "evacuation",
        "protective gear", "mask", "seatbelt", "helmet", "recall",
        "workplace safety", "occupational health",
    ],
    "quality of life": [
        "wellbeing", "well-being", "welfare", "happiness", "life satisfaction",
        "quality of life", "standard of living", "living standards",
        "prosperity", "flourishing", "fulfillment", "comfort", "comfortable",
        "life expectancy", "healthy life", "work-life balance",
        "poverty", "poor", "wealthy", "wealth", "afford", "affordable",
        "housing", "homeless", "homelessness", "rent", "mortgage",
        "food security", "food insecurity", "hunger", "starving",
        "basic needs", "necessities", "struggling", "hardship",
        "middle class", "working class", "cost of living",
        "social services", "welfare benefits", "welfare state", "social security",
        "pension", "retirement", "elderly care", "senior", "seniors",
        "childcare", "child care", "nursery", "daycare",
        "disability benefits", "unemployment benefits",
        "education", "school", "schooling", "university", "college",
        "learning", "literacy", "skill", "skills", "training",
        "upward mobility", "social mobility", "equal opportunity",
        "aspiration", "hope", "future", "potential", "dream",
        "community", "neighborhood", "urban", "rural", "city", "town",
        "parks", "recreation", "leisure", "arts", "culture", "entertainment",
        "green space", "environment", "clean environment", "pollution",
        "noise", "overcrowding",
        "stress", "anxiety", "burden", "struggle", "deprivation", "despair",
        "decline", "deteriorate", "worsen", "crisis", "suffering",
    ],
    "cultural identity": [
        "culture", "cultural", "tradition", "traditional", "traditions",
        "heritage", "customs", "custom", "practice", "practices",
        "ritual", "rituals", "ceremony", "ceremonies", "festival",
        "celebration", "art", "arts", "music", "literature", "cuisine",
        "architecture", "craft", "folklore",
        "identity", "identities", "national identity", "cultural identity",
        "ethnic identity", "racial identity", "sense of belonging",
        "indigenous", "native", "aboriginal", "tribal", "tribe",
        "ancestry", "roots",
        "language", "languages", "dialect", "bilingual", "multilingual",
        "minority language", "mother tongue", "official language", "linguistic",
        "immigrant", "immigrants", "immigration", "migration", "migrants",
        "refugee", "asylum", "assimilation", "integration", "multicultural",
        "multiculturalism", "diaspora", "foreign", "foreigner", "expat",
        "nationalism", "nationalist", "patriotism", "patriotic", "patriot",
        "national pride", "homeland", "nativism", "nativist",
        "flag", "anthem", "national symbol", "sovereignty",
        "community", "communities", "ethnic group", "minority", "majority",
        "race", "racial", "religion", "religious group",
        "values", "norms", "lifestyle", "way of life", "worldview",
        "conservative", "liberal", "progressive",
    ],
    "public opinion": [
        "poll", "polls", "survey", "surveys", "polling", "opinion poll",
        "approval rating", "disapproval rating", "favorability",
        "popularity", "unpopular", "popular", "gallup", "pew research",
        "opinion", "opinions", "public opinion", "sentiment", "perception",
        "attitude", "attitudes", "view", "views", "belief", "beliefs",
        "feeling", "feelings", "mood", "consensus", "public mood",
        "support", "oppose", "opposition", "approval", "disapproval",
        "majority opinion", "minority view", "grassroots", "popular support",
        "backlash", "criticism", "outrage", "anger", "frustration",
        "satisfaction", "dissatisfaction", "trust", "distrust", "mistrust",
        "confidence", "skepticism", "cynicism",
        "protest", "protests", "protester", "protesters", "demonstration",
        "demonstrations", "rally", "rallies", "march", "marching",
        "petition", "petitions", "boycott", "strike", "civil unrest",
        "public debate", "discourse", "conversation", "narrative",
        "media coverage", "social media", "twitter", "viral", "trending",
        "hashtag", "online reaction",
        "voter", "voters", "constituent", "constituents", "citizen", "citizens",
        "public", "people", "community", "society", "demographic",
        "young people", "youth", "elderly", "women voters", "suburban",
    ],
    "political": [
        "political", "politics", "politician", "politicians",
        "party", "parties", "democrat", "republican", "labour", "tory",
        "liberal", "conservative", "bipartisan", "partisan",
        "ideology", "ideological", "left-wing", "right-wing", "centrist",
        "government", "administration", "federal", "state",
        "president", "prime minister", "chancellor", "premier",
        "minister", "secretary", "cabinet", "official",
        "parliament", "congress", "senate", "house of representatives",
        "assembly", "legislature", "legislative", "lawmaker",
        "governor", "mayor", "council", "committee", "caucus",
        "election", "elections", "vote", "votes", "voting", "voter", "voters",
        "ballot", "campaign", "candidate", "candidates", "primary",
        "polling station", "electoral", "electorate", "swing state",
        "referendum", "plebiscite", "by-election",
        "legislation", "bill", "veto", "filibuster", "debate",
        "coalition", "majority", "opposition", "cross-party",
        "lobby", "lobbying", "lobbyist", "special interest",
        "pressure group", "advocacy", "activist",
        "grassroots", "progressive", "reactionary", "populist",
        "nationalist", "socialist", "libertarian",
        "power", "authority", "control", "governance", "democracy",
        "autocracy", "dictatorship", "regime", "coup", "crisis",
        "political will", "mandate", "lame duck",
    ],
    "external regulation and reputation": [
        "international", "global", "world", "foreign", "overseas", "abroad",
        "bilateral", "multilateral", "diplomatic", "diplomacy", "diplomat",
        "embassy", "ambassador", "consul", "consulate",
        "united nations", "un", "european union", "eu", "nato", "wto",
        "imf", "world bank", "g7", "g20", "who", "unicef", "unhcr",
        "international court", "icc", "icj", "osce", "asean", "au",
        "foreign policy", "foreign affairs", "state department",
        "secretary of state", "national interest", "geopolitical",
        "geopolitics", "superpower", "great power", "soft power", "hard power",
        "sanction", "sanctions", "embargo", "trade war", "trade deal",
        "treaty", "agreement", "accord", "pact", "convention", "protocol",
        "compliance", "violation", "breach", "ratify",
        "paris agreement", "climate deal", "nuclear deal", "arms treaty",
        "reputation", "image", "standing", "credibility", "influence",
        "leadership", "ally", "allies", "alliance", "rival", "adversary",
        "competitor", "isolationism", "multilateralism",
        "tariff", "trade barrier", "extraterritorial", "sovereignty",
        "territorial dispute", "border dispute", "annexation",
        "foreign aid", "development aid", "peacekeeping",
    ],
    "other": [],
}

TITLE_WEIGHT = 5  # each title hit counts as this many body hits


def _ww(kw, text):
    """Whole-word match — same as main.py get_highlights()."""
    return bool(re.search(r'\b' + re.escape(kw) + r'\b', text))


def score_frames(title, body):
    title_lower = title.lower()
    body_lower  = body.lower()

    frame_scores = {}
    for frame, keywords in FRAME_KEYWORDS.items():
        if not keywords:
            frame_scores[frame] = 0.0
            continue
        title_hits = sum(1 for kw in keywords if _ww(kw, title_lower))
        body_hits  = sum(1 for kw in keywords if _ww(kw, body_lower))
        weighted   = title_hits * TITLE_WEIGHT + body_hits
        frame_scores[frame] = round(weighted / len(keywords), 6)

    max_score = max(frame_scores.values()) if frame_scores else 1.0
    if max_score > 0:
        frame_scores = {f: round(s / max_score, 4) for f, s in frame_scores.items()}

    return frame_scores


def get_db_connection():
    return psycopg2.connect(
        dbname=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST"),
        port=os.getenv("DB_PORT"),
    )


def save_frames(cursor, article_id, scores):
    dominant = max((f for f in scores if f != "other"), key=lambda f: scores[f], default="other")
    for frame, score in scores.items():
        cursor.execute(
            """
            INSERT INTO article_frames (article_id, frame_label, score, is_dominant)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (article_id, frame_label) DO UPDATE
                SET score = EXCLUDED.score, is_dominant = EXCLUDED.is_dominant
            """,
            (article_id, frame, score, frame == dominant),
        )


conn   = get_db_connection()
cursor = conn.cursor()

if RERUN_ALL:
    cursor.execute("SELECT id, title, description, content FROM articles ORDER BY id")
else:
    cursor.execute("""
        SELECT a.id, a.title, a.description, a.content
        FROM articles a
        WHERE NOT EXISTS (
            SELECT 1 FROM article_frames af WHERE af.article_id = a.id
        )
        ORDER BY a.id
    """)

articles = cursor.fetchall()
print(f"Scoring frames for {len(articles)} articles (whole-word matching)...")

for i, (article_id, title, description, content) in enumerate(articles):
    title_text = (title or "").strip()
    body_text  = f"{description or ''} {content or ''}".strip()
    scores     = score_frames(title_text, body_text)
    save_frames(cursor, article_id, scores)

    if (i + 1) % 100 == 0:
        conn.commit()
        dominant = max((f for f in scores if f != "other"), key=lambda f: scores[f], default="—")
        print(f"  {i+1}/{len(articles)} | dominant: {dominant}")

conn.commit()
cursor.close()
conn.close()
print("Done — frame analysis complete.")
