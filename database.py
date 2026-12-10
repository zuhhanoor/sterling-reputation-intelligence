"""
Sterling - database (SQLite), sample data, story storage and the reputation score.

Everything is stored in one file, sterling.db, next to this script.
Delete that file (with the server stopped) to start again from clean sample data.
"""

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from tone_analyzer import analyze_tone, classify_topic

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "sterling.db")
WATCHLIST_JSON = os.path.join(BASE_DIR, "data", "watchlist.json")

SCORE_WINDOW = 50        # the standing uses each person's latest 50 stories
SMOOTHING = 2            # stops one or two stories from swinging a standing to 0 or 100
SCORING_VERSION = "2"    # version 2: story points -2..+2 and net-sentiment standing


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def log_audit(conn, event_type, actor, details):
    conn.execute(
        "INSERT INTO audit_log (event_type, actor, details, created_at) VALUES (?, ?, ?, ?)",
        (event_type, actor, details, now_iso()),
    )


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlist (
    profile_id TEXT PRIMARY KEY,
    rank_in_us INTEGER,
    global_rank INTEGER,
    person_name TEXT NOT NULL UNIQUE,
    net_worth_billions REAL,
    category TEXT,
    wealth_source TEXT,
    organization TEXT,
    location TEXT,
    search_terms_json TEXT
);
CREATE TABLE IF NOT EXISTS mentions (
    mention_id TEXT PRIMARY KEY,
    subject_name TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    published_at TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    snippet TEXT,
    tone TEXT NOT NULL,
    topic TEXT NOT NULL,
    score_impact REAL NOT NULL,
    tone_evidence_json TEXT,
    is_sample INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_mentions_subject ON mentions (subject_name, published_at);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    subject_name TEXT NOT NULL,
    mention_id TEXT,
    draft_type TEXT NOT NULL,
    content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
    created_at TEXT NOT NULL,
    created_by TEXT,
    approved_at TEXT,
    approved_by TEXT
);
CREATE TABLE IF NOT EXISTS access_requests (
    request_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    work_email TEXT NOT NULL,
    note TEXT,
    submitted_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'NEW'
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS collector_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger TEXT NOT NULL,
    started_by TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    people_checked INTEGER DEFAULT 0,
    stories_added INTEGER DEFAULT 0,
    duplicates_skipped INTEGER DEFAULT 0,
    errors INTEGER DEFAULT 0,
    message TEXT
);
"""


def init_db(seed_users_fn):
    """Creates the tables and, on the very first start, fills in the sample data."""
    conn = get_db()
    conn.executescript(SCHEMA)
    conn.commit()
    fresh = conn.execute("SELECT COUNT(*) FROM mentions").fetchone()[0] == 0
    _seed_watchlist(conn)
    _seed_samples(conn)
    seed_users_fn(conn)
    if fresh:   # a brand-new database already uses the current rules
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('scoring_version', ?)", (SCORING_VERSION,))
    _upgrade(conn)
    conn.commit()
    conn.close()


def _load_watchlist_file():
    with open(WATCHLIST_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


def _insert_watchlist(conn, profiles):
    for p in profiles:
        conn.execute(
            """INSERT OR REPLACE INTO watchlist
               (profile_id, rank_in_us, global_rank, person_name, net_worth_billions, category,
                wealth_source, organization, location, search_terms_json)
               VALUES (?, ?, NULL, ?, NULL, ?, ?, ?, '', ?)""",
            (p["profile_id"], p.get("order"), p["person_name"], p.get("category", ""),
             p.get("known_for", ""), p.get("known_for", ""), json.dumps(p.get("search_terms", [p["person_name"]]))),
        )


def _seed_watchlist(conn):
    if conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0] > 0:
        return
    profiles = _load_watchlist_file()
    _insert_watchlist(conn, profiles)
    log_audit(conn, "WATCHLIST_LOADED", "system", f"Loaded {len(profiles)} people into the watchlist.")


def _upgrade(conn):
    """Brings a database made by an older Sterling version up to date, without losing anything."""
    row = conn.execute("SELECT value FROM meta WHERE key = 'scoring_version'").fetchone()
    if row and row[0] == SCORING_VERSION:
        return
    # 1. Refresh the watchlist from the file (names, what each person is known for).
    profiles = _load_watchlist_file()
    conn.execute("DELETE FROM watchlist")
    _insert_watchlist(conn, profiles)
    # 2. Re-score every stored story with the current tone rules.
    rows = conn.execute("SELECT mention_id, title, snippet FROM mentions").fetchall()
    for r in rows:
        tone, topic, points, evidence = _analyse_story(r["title"], r["snippet"])
        conn.execute("UPDATE mentions SET tone = ?, topic = ?, score_impact = ?, tone_evidence_json = ? WHERE mention_id = ?",
                     (tone, topic, points, json.dumps(evidence), r["mention_id"]))
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('scoring_version', ?)", (SCORING_VERSION,))
    if rows:
        log_audit(conn, "STORIES_RESCORED", "system", f"Updated the watchlist and re-scored {len(rows)} stored stories with the current rules.")
    conn.commit()


SAMPLE_STORIES = [
    ("Elon Musk", "Foundation and clean-energy milestone draws wide praise",
     "https://public-news.example.org/clean-energy-milestone", "Sample Business Wire", "News",
     "Analysts and community leaders welcomed the new clean-energy milestone."),
    ("Elon Musk", "Analysts split on latest quarterly delivery and market outlook",
     "https://tech-digest.example.org/quarterly-outlook", "Sample Tech Digest", "Blog",
     "Market commentary remains balanced ahead of the quarterly filing."),
    ("Elon Musk", "Interview clip circulating widely across public video channels",
     "https://video-wire.example.org/conference-interview", "Sample Video Wire", "Video",
     "Full public interview clip shared after a technology summit."),
    ("Jeff Bezos", "Space and cloud infrastructure partnership welcomed by researchers",
     "https://science-daily.example.org/cloud-research", "Sample Science News", "News",
     "A university consortium praised expanded cloud research grants."),
    ("Bill Gates", "Global health foundation grant supports vaccine logistics",
     "https://global-health.example.org/grant-update", "Sample Health Press", "News",
     "A new charity grant targets cold-chain distribution improvements."),
]


def _seed_samples(conn):
    if conn.execute("SELECT COUNT(*) FROM mentions").fetchone()[0] == 0:
        # Samples are dated three days back, so real news collected later appears above them.
        older = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(timespec="seconds")
        for subject, title, url, source, stype, snippet in SAMPLE_STORIES:
            store_story(conn, subject, title, url, source, stype, older, snippet, is_sample=True)
        log_audit(conn, "SAMPLE_STORIES_ADDED", "system", f"Added {len(SAMPLE_STORIES)} sample stories (example.org links).")

    if conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0:
        conn.execute(
            """INSERT INTO drafts (draft_id, subject_name, mention_id, draft_type, content, status, created_at, created_by)
               VALUES (?, ?, ?, ?, ?, 'PENDING_APPROVAL', ?, ?)""",
            ("draft_demo_01", "Elon Musk", None, "Public statement",
             "We are grateful for the interest in our recent investment. Our priority is to grow responsibly "
             "and to support the communities we serve.", now_iso(), "system"),
        )


# ---------------------------------------------------------------------------
# Storing stories (used by the sample data, the collector and manual feeds)
# ---------------------------------------------------------------------------
def to_iso_date(value):
    """Turns an RSS/Atom date into ISO format so stories sort correctly. Falls back to now."""
    value = (value or "").strip()
    if not value:
        return now_iso()
    try:
        return parsedate_to_datetime(value).astimezone(timezone.utc).isoformat(timespec="seconds")
    except (TypeError, ValueError, IndexError):
        pass
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat(timespec="seconds")
    except ValueError:
        return now_iso()


def story_fingerprint(subject, url, title):
    return hashlib.sha256(f"{subject}|{url.strip()}|{title.strip().lower()}".encode("utf-8")).hexdigest()[:16]


def _analyse_story(title, snippet):
    """Tone, topic, points and evidence for one story.
    News feeds often repeat the headline inside the summary; only the extra words are analysed,
    so the same word is never counted twice."""
    headline = re.sub(r"\s+-\s+[^-]+$", "", title or "").strip()   # drop the " - Reuters" ending
    extra = snippet or ""
    if headline and headline.lower() in extra.lower():
        start = extra.lower().index(headline.lower())
        extra = extra[:start] + extra[start + len(headline):]
    analysis = analyze_tone(f"{title}. {extra}")
    return analysis["tone"], classify_topic(f"{title} {extra}"), analysis["points"], analysis["evidence"]


def store_story(conn, subject, title, url, source_name, source_type, published, snippet, is_sample=False):
    """Saves one story unless it is a duplicate. Returns True if it was new."""
    mid = story_fingerprint(subject, url, title)
    if conn.execute("SELECT 1 FROM mentions WHERE mention_id = ?", (mid,)).fetchone():
        return False
    tone, topic, points, evidence = _analyse_story(title, snippet)
    conn.execute(
        """INSERT INTO mentions (mention_id, subject_name, title, url, source_name, source_type, published_at,
                                 fetched_at, snippet, tone, topic, score_impact, tone_evidence_json, is_sample)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (mid, subject, title, url, source_name, source_type if source_type in ("News", "Blog", "Video") else "News",
         to_iso_date(published), now_iso(), (snippet or "")[:300], tone, topic, points,
         json.dumps(evidence), 1 if is_sample else 0),
    )
    return True


# ---------------------------------------------------------------------------
# The reputation score
# ---------------------------------------------------------------------------
def score_from_points(points):
    """
    The standing, from 0 to 100, uses the "net sentiment" idea common in media monitoring.

    Each story has points from -2 to +2. Over a person's latest 50 stories:
        P = all positive points added up
        N = all negative points added up (as a positive number)
        standing = 50 + 50 x (P - N) / (P + N + 2)

    50 means balanced or neutral coverage. Above 50 leans positive, below 50 leans negative.
    The "+ 2" keeps one or two stories from pushing anyone straight to 0 or 100.
    """
    if not points:
        return None
    pos = sum(p for p in points if p > 0)
    neg = -sum(p for p in points if p < 0)
    return int(round(50 + 50 * (pos - neg) / (pos + neg + SMOOTHING)))


def band(score):
    """A plain-words label for a standing."""
    if score is None:
        return "No stories yet"
    if score >= 70:
        return "Strong"
    if score >= 56:
        return "Positive"
    if score >= 45:
        return "Balanced"
    if score >= 31:
        return "Strained"
    return "Under pressure"


def latest_stories(conn, subject, limit=SCORE_WINDOW):
    return conn.execute(
        "SELECT * FROM mentions WHERE subject_name = ? ORDER BY published_at DESC, fetched_at DESC LIMIT ?",
        (subject, limit),
    ).fetchall()


def story_dict(row):
    d = dict(row)
    d["tone_evidence"] = json.loads(d.pop("tone_evidence_json") or "[]")
    d["is_sample"] = bool(d.get("is_sample"))
    return d


def compute_score(conn, subject):
    rows = latest_stories(conn, subject)
    points = [int(r["score_impact"]) for r in rows]
    channels = {}
    for channel in ("News", "Blog", "Video"):
        ch_points = [int(r["score_impact"]) for r in rows if r["source_type"] == channel]
        channels[channel] = {"score": score_from_points(ch_points), "stories": len(ch_points)}
    drivers = sorted([r for r in rows if int(r["score_impact"]) != 0], key=lambda r: abs(int(r["score_impact"])), reverse=True)[:5]
    total_all = conn.execute("SELECT COUNT(*) FROM mentions WHERE subject_name = ?", (subject,)).fetchone()[0]
    score = score_from_points(points)
    return {
        "subject_name": subject,
        "score": score,
        "band": band(score),
        "stories_in_score": len(rows),
        "stories_total": total_all,
        "positive_points": sum(p for p in points if p > 0),
        "negative_points": -sum(p for p in points if p < 0),
        "tone_breakdown": {t: sum(1 for r in rows if r["tone"] == t) for t in ("Positive", "Neutral", "Negative")},
        "channels": channels,
        "top_drivers": [story_dict(r) for r in drivers],
        "stories": [story_dict(r) for r in rows],
        "latest_story_at": rows[0]["published_at"] if rows else None,
        "method": "Net sentiment of the latest 50 stories: 50 + 50 x (P - N) / (P + N + 2), where P and N are the "
                  "positive and negative story points added up. 50 is balanced.",
        "disclaimer": "An indicator, not a verdict or legal advice.",
    }


def people_overview(conn):
    people = []
    for w in conn.execute("SELECT * FROM watchlist ORDER BY rank_in_us").fetchall():
        rows = latest_stories(conn, w["person_name"])
        score = score_from_points([int(r["score_impact"]) for r in rows])
        people.append({
            "person_name": w["person_name"],
            "order": w["rank_in_us"],
            "known_for": w["organization"],
            "category": w["category"],
            "score": score,
            "band": band(score),
            "stories": conn.execute("SELECT COUNT(*) FROM mentions WHERE subject_name = ?", (w["person_name"],)).fetchone()[0],
            "positive": sum(1 for r in rows if r["tone"] == "Positive"),
            "neutral": sum(1 for r in rows if r["tone"] == "Neutral"),
            "negative": sum(1 for r in rows if r["tone"] == "Negative"),
            "latest_story_at": rows[0]["published_at"] if rows else None,
        })
    return people
