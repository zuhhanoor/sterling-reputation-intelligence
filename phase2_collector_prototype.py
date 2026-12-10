"""
Sterling - Phase 2 prototype (early stand-alone test): Public Feed Collector & Deduplicator
The finished version of this logic now lives in news_collector.py and database.py.
Rule: Public sources only (RSS / public Atom feeds). No login, paywall bypass, or private data.
"""
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode
import xml.etree.ElementTree as ET
from urllib.request import Request, urlopen


def canonical_url(raw_url: str) -> str:
    """Strip common tracking query params so duplicate links normalize cleanly."""
    if not raw_url:
        return ""
    parsed = urlparse(raw_url.strip())
    tracking_prefixes = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "source")
    clean_params = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not k.lower().startswith(tracking_prefixes)
    ]
    cleaned = parsed._replace(
        scheme=parsed.scheme.lower() or "https",
        netloc=parsed.netloc.lower(),
        query=urlencode(clean_params),
        fragment=""
    )
    return urlunparse(cleaned)


def normalize_title(title: str) -> str:
    """Lowercase and strip punctuation/extra spaces for near-duplicate detection."""
    t = re.sub(r"[^a-z0-9\s]", " ", (title or "").lower())
    return re.sub(r"\s+", " ", t).strip()


def make_mention_id(url: str, title: str, published_at: str) -> str:
    key = f"{canonical_url(url)}|{normalize_title(title)}|{published_at.strip()}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def fetch_xml_feed(feed_url: str, timeout: int = 12) -> str:
    req = Request(
        feed_url,
        headers={"User-Agent": "Sterling-Prototype/0.1 (+public-feed-monitor)"}
    )
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_rss_or_atom(xml_text: str, source_name: str, source_type: str = "News") -> list[dict]:
    items = []
    root = ET.fromstring(xml_text)
    now_iso = datetime.now(timezone.utc).isoformat()

    # RSS <item>
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        desc = re.sub(r"<[^>]+>", " ", item.findtext("description") or "")
        desc = re.sub(r"\s+", " ", desc).strip()[:300]
        if title or link:
            items.append({
                "title": title,
                "url": canonical_url(link),
                "source_name": source_name,
                "source_type": source_type,
                "published_at": pub_date,
                "fetched_at": now_iso,
                "snippet": desc,
            })

    # Atom <entry>
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//atom:entry", ns):
        title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        link_el = entry.find("atom:link", ns)
        link = link_el.attrib.get("href", "").strip() if link_el is not None else ""
        pub_date = (
            entry.findtext("atom:updated", default="", namespaces=ns)
            or entry.findtext("atom:published", default="", namespaces=ns)
            or ""
        ).strip()
        summary = re.sub(r"<[^>]+>", " ", entry.findtext("atom:summary", default="", namespaces=ns) or "")
        summary = re.sub(r"\s+", " ", summary).strip()[:300]
        if title or link:
            items.append({
                "title": title,
                "url": canonical_url(link),
                "source_name": source_name,
                "source_type": source_type,
                "published_at": pub_date,
                "fetched_at": now_iso,
                "snippet": summary,
            })

    return items


def deduplicate_mentions(raw_mentions: list[dict], subject_name: str) -> list[dict]:
    seen_ids = set()
    seen_titles = set()
    clean = []

    for m in raw_mentions:
        norm_t = normalize_title(m.get("title", ""))
        mid = make_mention_id(m.get("url", ""), m.get("title", ""), m.get("published_at", ""))
        title_key = f"{norm_t}|{m.get('source_name', '').lower()}"

        if mid in seen_ids or (norm_t and title_key in seen_titles):
            continue

        seen_ids.add(mid)
        if norm_t:
            seen_titles.add(title_key)

        record = dict(m)
        record["mention_id"] = mid
        record["subject_name"] = subject_name
        record["public_source_verified"] = True
        clean.append(record)

    return clean


if __name__ == "__main__":
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "data", "watchlist.json"), "r", encoding="utf-8") as f:
        watchlist = json.load(f)

    # Example public RSS feeds (replace/add verified public RSS URLs you want to test)
    public_feeds = [
        # ("Example Public Tech Feed", "https://example.com/rss.xml", "Blog"),
    ]

    print(f"Loaded {len(watchlist)} people for the Sterling watchlist.")
    print("Top 5 profiles:", [p["person_name"] for p in watchlist[:5]])

    all_collected = []
    for src_name, feed_url, src_type in public_feeds:
        try:
            xml_data = fetch_xml_feed(feed_url)
            parsed = parse_rss_or_atom(xml_data, src_name, src_type)
            all_collected.extend(parsed)
            time.sleep(0.5)
        except Exception as exc:
            print(f"[WARN] Skipped {src_name}: {exc}")

    # Filter mentions matching any watchlist profile name
    matched_by_subject = {}
    for prof in watchlist:
        name = prof["person_name"]
        terms = [t.lower() for t in prof.get("search_terms", [name]) if t]
        hits = [
            item for item in all_collected
            if any(term in (item["title"] + " " + item["snippet"]).lower() for term in terms)
        ]
        deduped = deduplicate_mentions(hits, subject_name=name)
        if deduped:
            matched_by_subject[name] = deduped

    with open(os.path.join(here, "mentions_deduped.json"), "w", encoding="utf-8") as f:
        json.dump(matched_by_subject, f, indent=2, ensure_ascii=False)

    print("Phase 2 collector run complete. Matched subjects:", len(matched_by_subject))
