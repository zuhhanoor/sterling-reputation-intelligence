"""
Sterling - Phase 3 prototype (early stand-alone test): Tone/Topic Classifier & 0-100 Reputation Score
The finished version now lives in tone_analyzer.py and database.py (whole-word matching, negation, averaged score).
Rule: Score is a transparent guide/indicator, not a verdict. Every score cites its driving mentions.
"""
import json
from datetime import datetime, timezone


TONE_KEYWORDS = {
    "Positive": [
        "praise", "welcomed", "growth", "milestone", "partnership", "charity",
        "innovation", "record", "breakthrough", "success", "support", "grateful"
    ],
    "Review": [
        "lawsuit", "investigation", "criticism", "controversy", "backlash",
        "fine", "probe", "delay", "concern", "risk", "warning", "dispute"
    ],
}

TOPIC_KEYWORDS = {
    "Philanthropy & Impact": ["foundation", "charity", "grant", "donation", "community", "climate"],
    "Business & Deals": ["deal", "investment", "earnings", "merger", "ipo", "revenue", "market", "contract"],
    "Leadership & Governance": ["ceo", "board", "statement", "policy", "executive", "interview"],
    "Legal & Regulatory": ["regulator", "sec", "antitrust", "court", "lawsuit", "compliance"],
}


def classify_tone(text: str) -> str:
    low = (text or "").lower()
    pos_hits = sum(1 for kw in TONE_KEYWORDS["Positive"] if kw in low)
    rev_hits = sum(1 for kw in TONE_KEYWORDS["Review"] if kw in low)
    if rev_hits > pos_hits:
        return "Review"
    if pos_hits > rev_hits:
        return "Positive"
    return "Neutral"


def classify_topic(text: str) -> str:
    low = (text or "").lower()
    best_topic = "General Coverage"
    best_score = 0
    for topic, kws in TOPIC_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in low)
        if hits > best_score:
            best_score = hits
            best_topic = topic
    return best_topic


def compute_reputation_score(subject_name: str, mentions: list[dict], base_score: int = 75) -> dict:
    """
    Computes a transparent 0-100 score from mentions:
    - Positive mention: +4 pts
    - Neutral mention:  0 pts
    - Review mention:   -7 pts
    Returns score + top driving stories (why score moved).
    """
    delta_total = 0.0
    analyzed_mentions = []

    for m in mentions:
        combined = f"{m.get('title', '')} {m.get('snippet', '')}"
        tone = classify_tone(combined)
        topic = classify_topic(combined)

        if tone == "Positive":
            impact = 4.0
        elif tone == "Review":
            impact = -7.0
        else:
            impact = 0.0

        delta_total += impact
        item = dict(m)
        item["tone"] = tone
        item["topic"] = topic
        item["score_impact"] = impact
        analyzed_mentions.append(item)

    raw_score = base_score + delta_total
    final_score = round(max(0.0, min(100.0, raw_score)), 1)

    # Sort biggest movers (absolute impact) first
    drivers = sorted(
        [x for x in analyzed_mentions if x["score_impact"] != 0.0],
        key=lambda x: abs(x["score_impact"]),
        reverse=True
    )[:5]

    return {
        "subject_name": subject_name,
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "reputation_score_0_100": final_score,
        "base_score": base_score,
        "net_delta": round(delta_total, 1),
        "total_mentions_analyzed": len(analyzed_mentions),
        "tone_breakdown": {
            "Positive": sum(1 for x in analyzed_mentions if x["tone"] == "Positive"),
            "Neutral": sum(1 for x in analyzed_mentions if x["tone"] == "Neutral"),
            "Review": sum(1 for x in analyzed_mentions if x["tone"] == "Review"),
        },
        "top_score_drivers": [
            {
                "mention_id": d.get("mention_id"),
                "title": d.get("title"),
                "source_name": d.get("source_name"),
                "url": d.get("url"),
                "tone": d.get("tone"),
                "topic": d.get("topic"),
                "score_impact": d.get("score_impact"),
            }
            for d in drivers
        ],
        "analyzed_mentions": analyzed_mentions,
    }


if __name__ == "__main__":
    # Sample test run using illustrative public-style headlines
    sample_mentions = [
        {
            "mention_id": "m_001",
            "title": "Foundation grant draws wide praise for clean energy initiative",
            "snippet": "Community leaders welcomed the new grant announcement.",
            "source_name": "Public Business Wire",
            "source_type": "News",
            "url": "https://example.com/news-1",
            "published_at": "2026-12-01T10:00:00Z",
        },
        {
            "mention_id": "m_002",
            "title": "Regulator opens routine review into market filing details",
            "snippet": "Analysts note the filing is under standard review.",
            "source_name": "Market Watch Blog",
            "source_type": "Blog",
            "url": "https://example.com/blog-2",
            "published_at": "2026-12-01T14:30:00Z",
        },
        {
            "mention_id": "m_003",
            "title": "Executive interview highlights long-term R&D growth plans",
            "snippet": "Full video clip shared publicly after conference talk.",
            "source_name": "Public Video Channel",
            "source_type": "Video",
            "url": "https://example.com/video-3",
            "published_at": "2026-12-01T18:00:00Z",
        },
    ]

    result = compute_reputation_score("Elon Musk", sample_mentions)
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sample_reputation_score.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print("Sample Score (0-100):", result["reputation_score_0_100"])
    print("Net Delta:", result["net_delta"])
    print("Tone Breakdown:", result["tone_breakdown"])
    print("Top Drivers:", len(result["top_score_drivers"]))
