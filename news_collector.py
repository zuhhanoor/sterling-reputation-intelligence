"""
Sterling - automatic news collector.

Every 30 minutes (and whenever someone presses "Collect now" in the dashboard) this:
  1. Goes through every person on the watchlist.
  2. Reads the public Google News RSS feed for their name. Public feeds only: no logins, no paywalls.
  3. Stores each new story with its tone, topic and points. Stories already stored are skipped.
  4. Writes a summary of the run to the collector_runs table and the activity log.

If the laptop has no internet, the run stops after the first failure and says so,
instead of waiting on 25 failed requests.
"""

import os
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from database import get_db, log_audit, now_iso, store_story

FEED_URL_TEMPLATE = os.environ.get(
    "STERLING_FEED_URL",
    "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en",
)
AUTO_COLLECT = os.environ.get("STERLING_AUTO_COLLECT", "1") != "0"
INTERVAL_MINUTES = int(os.environ.get("STERLING_INTERVAL_MINUTES", "30"))
FIRST_RUN_DELAY_SECONDS = int(os.environ.get("STERLING_FIRST_RUN_DELAY", "20"))
MAX_STORIES_PER_PERSON = 15
PAUSE_BETWEEN_PEOPLE_SECONDS = 1.0
USER_AGENT = "Mozilla/5.0 (compatible; SterlingPrototype/1.0; public-rss-reader)"

ATOM = "{http://www.w3.org/2005/Atom}"


def search_name(person_name):
    """'Charles Koch & family' -> 'Charles Koch' (news rarely uses the '& family' form)."""
    return re.sub(r"\s*(&|and)\s+family$", "", person_name, flags=re.I).strip()


def feed_url_for(person_name):
    return FEED_URL_TEMPLATE.format(query=urllib.parse.quote_plus(f'"{search_name(person_name)}"'))


def fetch_feed(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_feed(xml_bytes, default_source="Public RSS feed"):
    """Reads RSS <item> and Atom <entry> elements into simple dictionaries."""
    root = ET.fromstring(xml_bytes)
    items = []
    for item in root.iter("item"):
        source_el = item.find("source")
        items.append({
            "title": (item.findtext("title") or "").strip(),
            "url": (item.findtext("link") or "").strip(),
            "published": (item.findtext("pubDate") or "").strip(),
            "source": (source_el.text or "").strip() if source_el is not None and source_el.text else default_source,
            "snippet": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", item.findtext("description") or "")).strip()[:300],
        })
    for entry in root.iter(ATOM + "entry"):
        link = entry.find(ATOM + "link")
        items.append({
            "title": (entry.findtext(ATOM + "title") or "").strip(),
            "url": link.attrib.get("href", "").strip() if link is not None else "",
            "published": (entry.findtext(ATOM + "published") or entry.findtext(ATOM + "updated") or "").strip(),
            "source": default_source,
            "snippet": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", entry.findtext(ATOM + "summary") or "")).strip()[:300],
        })
    return [i for i in items if i["title"] or i["url"]]


def ingest_items(conn, subject, items, source_type="News", limit=None):
    added = skipped = 0
    for it in items[:limit] if limit else items:
        if store_story(conn, subject, it["title"], it["url"] or it["title"], it["source"], source_type, it["published"], it["snippet"]):
            added += 1
        else:
            skipped += 1
    conn.commit()
    return added, skipped


class NewsCollector:
    def __init__(self):
        self._run_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.next_run_at = None
        self.current = None   # description of a run in progress

    # ---- background schedule -------------------------------------------------
    def start(self):
        if not AUTO_COLLECT:
            return
        self.next_run_at = datetime.now(timezone.utc) + timedelta(seconds=FIRST_RUN_DELAY_SECONDS)
        threading.Thread(target=self._loop, name="sterling-collector", daemon=True).start()

    def _loop(self):
        delay = FIRST_RUN_DELAY_SECONDS
        while not self._stop.is_set():
            self._wake.wait(timeout=delay)
            self._wake.clear()
            if self._stop.is_set():
                break
            self.run(trigger="scheduled")
            delay = INTERVAL_MINUTES * 60
            self.next_run_at = datetime.now(timezone.utc) + timedelta(seconds=delay)

    def stop(self):
        self._stop.set()
        self._wake.set()

    # ---- one run ---------------------------------------------------------------
    def run(self, trigger="manual", subject=None, actor="system"):
        """Collects news for one person (subject) or everyone. Returns a summary dict."""
        if not self._run_lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "message": "A collection run is already in progress. Try again in a minute."}
        conn = get_db()
        try:
            if subject:
                people = [subject]
            else:
                people = [r["person_name"] for r in conn.execute("SELECT person_name FROM watchlist ORDER BY rank_in_us")]
            run_id = conn.execute(
                "INSERT INTO collector_runs (trigger, started_by, started_at, message) VALUES (?, ?, ?, ?)",
                (trigger, actor, now_iso(), "Running"),
            ).lastrowid
            conn.commit()

            checked = added = skipped = errors = 0
            message = ""
            for i, person in enumerate(people):
                self.current = f"Collecting news for {person} ({i + 1} of {len(people)})"
                try:
                    items = parse_feed(fetch_feed(feed_url_for(person)), default_source="Google News")
                    a, s = ingest_items(conn, person, items, limit=MAX_STORIES_PER_PERSON)
                    added += a
                    skipped += s
                    checked += 1
                except Exception as exc:  # network down, feed changed, etc.
                    errors += 1
                    message = f"Could not read the news feed for {person}: {exc}"
                    if checked == 0:
                        message = "No internet connection, or Google News could not be reached. " + message
                        break
                if len(people) > 1:
                    time.sleep(PAUSE_BETWEEN_PEOPLE_SECONDS)

            if not message:
                message = f"Checked {checked} {'person' if checked == 1 else 'people'}, added {added} new stories, skipped {skipped} duplicates."
            elif checked:
                message = f"Checked {checked}, added {added}, skipped {skipped}. {errors} failed. Last error: {message}"
            conn.execute(
                """UPDATE collector_runs SET finished_at = ?, people_checked = ?, stories_added = ?,
                   duplicates_skipped = ?, errors = ?, message = ? WHERE id = ?""",
                (now_iso(), checked, added, skipped, errors, message, run_id),
            )
            log_audit(conn, "NEWS_COLLECTED", actor, f"{trigger.capitalize()} run: {message}")
            conn.commit()
            return {"ok": errors == 0 or checked > 0, "people_checked": checked, "stories_added": added,
                    "duplicates_skipped": skipped, "errors": errors, "message": message}
        finally:
            self.current = None
            conn.close()
            self._run_lock.release()

    def run_in_background(self, actor):
        if self._run_lock.locked():
            return {"ok": False, "busy": True, "message": "A collection run is already in progress."}
        threading.Thread(target=self.run, kwargs={"trigger": "manual", "actor": actor}, daemon=True).start()
        return {"ok": True, "started": True, "message": "Collection for all 25 people has started. It takes about a minute."}

    def status(self, conn):
        runs = [dict(r) for r in conn.execute("SELECT * FROM collector_runs ORDER BY id DESC LIMIT 10")]
        return {
            "auto_collect": AUTO_COLLECT,
            "interval_minutes": INTERVAL_MINUTES,
            "running": self._run_lock.locked(),
            "current": self.current,
            "next_run_at": self.next_run_at.isoformat(timespec="seconds") if (AUTO_COLLECT and self.next_run_at) else None,
            "source": "Google News public RSS search, one feed per person",
            "recent_runs": runs,
        }
