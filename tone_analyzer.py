"""
Sterling - tone and topic analyzer (rule-based and fully explainable).

How a headline gets its tone:
  1. The text is split into whole lowercase words, so "fine" never matches inside "define"
     and "sec" never matches inside "second".
  2. Each word is looked up in a positive list and a negative list. Plurals and simple
     endings are recognised too ("praised", "praises", "praising" all count as "praise").
     A few strong words count double (for example "scandal", "fraud", "breakthrough").
  3. Negation: if "not", "no", "never", "without" and similar words appear up to three words
     before a tone word, the meaning changes:
        "not a success"  -> the positive word becomes negative
        "no lawsuit"     -> the negative word is cancelled (counts 0)
  4. Positive points minus negative points gives the net. The story's points are that net,
     capped between -2 and +2: +2 strongly positive, +1 positive, 0 neutral, -1 negative,
     -2 strongly negative.
  5. The words that decided the tone are returned as "evidence", so every label can be explained.
"""

import re

# ---------------------------------------------------------------------------
# Word lists. Weight 2 = strong word.
# ---------------------------------------------------------------------------
POSITIVE_WORDS = {
    # achievement and growth
    "success": 1, "successful": 1, "milestone": 1, "growth": 1, "grow": 1, "gain": 1, "rise": 1,
    "jump": 1, "surge": 1, "climb": 1, "rally": 1, "rebound": 1, "recover": 1, "recovery": 1,
    "boom": 1, "boost": 1, "beat": 1, "outperform": 1, "profit": 1, "profitable": 1, "expand": 1,
    "expansion": 1, "improve": 1, "improvement": 1, "upgrade": 1, "secure": 1, "thrive": 1,
    "strong": 1, "stronger": 1, "best": 1, "win": 1, "won": 1, "victory": 1, "award": 1,
    "landmark": 1, "innovation": 1, "innovative": 1, "visionary": 1,
    # praise and support
    "praise": 1, "hail": 1, "applaud": 1, "commend": 1, "celebrate": 1, "welcome": 1,
    "support": 1, "endorse": 1, "approve": 1, "approval": 1, "honor": 1, "honour": 1,
    "inspire": 1, "inspiring": 1, "hero": 1, "optimism": 1, "optimistic": 1, "confident": 1,
    "confidence": 1, "upbeat": 1, "bullish": 1, "partnership": 1, "grateful": 1,
    # giving
    "charity": 1, "charitable": 1, "donate": 1, "donation": 1, "philanthropy": 1,
    "philanthropic": 1, "pledge": 1, "gift": 1, "generous": 1, "rescue": 1,
    # strong positive (count double)
    "breakthrough": 2, "triumph": 2, "acclaim": 2, "soar": 2, "record-breaking": 2,
}

NEGATIVE_WORDS = {
    # markets and business trouble
    "fall": 1, "drop": 1, "slide": 1, "tumble": 1, "sink": 1, "slump": 1, "decline": 1,
    "loss": 1, "lose": 1, "slash": 1, "layoff": 1, "downgrade": 1, "weak": 1, "struggle": 1,
    "trouble": 1, "troubled": 1, "delay": 1, "recall": 1, "selloff": 1, "bearish": 1,
    "worst": 1, "fail": 1, "failure": 1, "flop": 1, "damage": 1, "damaging": 1, "backfire": 1,
    # legal and regulatory
    "probe": 1, "investigation": 1, "investigate": 1, "subpoena": 1, "scrutiny": 1, "sue": 1,
    "accuse": 1, "accusation": 1, "allege": 1, "allegation": 1, "fined": 1, "penalty": 1,
    "violation": 1, "violate": 1, "illegal": 1, "unlawful": 1, "ban": 1,
    # criticism and conflict
    "criticism": 1, "criticize": 1, "criticise": 1, "critic": 1, "slam": 1, "attack": 1,
    "mock": 1, "reject": 1, "condemn": 1, "blame": 1, "backlash": 1, "controversy": 1,
    "controversial": 1, "dispute": 1, "feud": 1, "clash": 1, "boycott": 1, "protest": 1,
    "fury": 1, "anger": 1, "angry": 1, "toxic": 1,
    # risk and worry
    "concern": 1, "worry": 1, "fear": 1, "risk": 1, "warn": 1, "warning": 1, "threat": 1,
    "threaten": 1, "chaos": 1, "turmoil": 1, "panic": 1, "exodus": 1,
    # people and security
    "fired": 1, "ousted": 1, "resign": 1, "quit": 1, "hack": 1, "breach": 1, "leak": 1,
    # strong negative (count double)
    "lawsuit": 2, "scandal": 2, "fraud": 2, "indict": 2, "indictment": 2, "convict": 2,
    "guilty": 2, "corruption": 2, "corrupt": 2, "bribe": 2, "misconduct": 2, "harassment": 2,
    "plunge": 2, "plummet": 2, "crash": 2, "collapse": 2, "crisis": 2, "bankrupt": 2,
    "bankruptcy": 2, "outrage": 2, "disaster": 2,
}

NEGATORS = {
    "not", "no", "never", "without", "nor", "neither", "cannot", "cant", "can't", "don't",
    "doesn't", "didn't", "isn't", "wasn't", "aren't", "weren't", "won't", "wouldn't",
    "shouldn't", "hardly", "lacks", "lack", "lacking", "none", "nothing",
}
NEGATION_WINDOW = 3  # how many words before a tone word we look for a negator

TOPIC_WORDS = {
    "Business & Deals": ["deal", "investment", "invest", "investor", "earnings", "merger",
                         "acquisition", "acquire", "ipo", "revenue", "market", "contract",
                         "stock", "share", "profit", "valuation", "funding", "sale",
                         "delivery", "deliveries", "quarter", "quarterly", "billion"],
    "Technology & Product": ["launch", "product", "ai", "rocket", "satellite", "software",
                             "chip", "app", "platform", "robot", "robotaxi", "model",
                             "technology", "tech", "release", "cloud", "data"],
    "Legal & Regulatory": ["regulator", "regulatory", "sec", "antitrust", "court", "lawsuit",
                           "compliance", "filing", "judge", "trial", "settlement", "sue",
                           "probe", "investigation", "fined", "penalty", "ftc", "doj"],
    "Leadership & Governance": ["ceo", "board", "statement", "executive", "interview",
                                "leadership", "chairman", "appoint", "resign", "succession",
                                "shareholder", "vote", "founder", "pay"],
    "Philanthropy & Impact": ["foundation", "charity", "charitable", "grant", "donation",
                              "donate", "community", "climate", "philanthropy", "pledge",
                              "nonprofit", "scholarship", "vaccine", "health"],
    "Politics & Government": ["government", "election", "president", "congress", "senate",
                              "campaign", "political", "administration", "lawmaker", "policy",
                              "minister", "tariff", "white"],
}

# Story points run from -2 to +2: the net of tone words, capped at 2 either way.
MAX_POINTS = 2


def _word_forms(base):
    """All simple forms of a base word: praise -> praises, praised, praising ..."""
    forms = {base, base + "s", base + "es", base + "ed", base + "d", base + "ing", base + "ly"}
    if base.endswith("e"):
        forms.add(base[:-1] + "ing")          # praise -> praising
    if base.endswith("y"):
        forms.add(base[:-1] + "ies")          # controversy -> controversies
        forms.add(base[:-1] + "ied")
    if len(base) <= 4 and base[-1] not in "aeiouy":
        forms.add(base + base[-1] + "ed")     # ban -> banned
        forms.add(base + base[-1] + "ing")    # win -> winning
    return forms


def _build_lookup(words):
    lookup = {}
    for base, weight in words.items():
        for form in _word_forms(base):
            lookup.setdefault(form, (base, weight))
    return lookup


_POS = _build_lookup(POSITIVE_WORDS)
_NEG = _build_lookup(NEGATIVE_WORDS)
_TOPIC = {topic: _build_lookup({w: 1 for w in words}) for topic, words in TOPIC_WORDS.items()}
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:['-][a-z]+)*")


def tokenize(text):
    text = (text or "").lower().replace("’", "'").replace("‘", "'")
    tokens = []
    for tok in _TOKEN_RE.findall(text):
        tokens.append(tok)
        if "-" in tok and tok not in _POS and tok not in _NEG:
            tokens.extend(tok.split("-"))   # "clean-energy" also counts as "clean" and "energy"
    return tokens


def analyze_tone(text):
    """Returns {"tone", "points", "net", "evidence": [...]} for a piece of text."""
    tokens = tokenize(text)
    positive = 0.0
    negative = 0.0
    evidence = []
    seen = set()   # each tone word counts once per story, even if it is repeated

    for i, tok in enumerate(tokens):
        hit = None
        if tok in _POS:
            hit = ("positive",) + _POS[tok]
        elif tok in _NEG:
            hit = ("negative",) + _NEG[tok]
        if not hit:
            continue
        polarity, base, weight = hit
        if base in seen:
            continue
        seen.add(base)

        window = tokens[max(0, i - NEGATION_WINDOW):i]
        negator = next((w for w in reversed(window) if w in NEGATORS), None)

        if negator and polarity == "positive":
            negative += weight
            evidence.append({"word": tok, "effect": -weight, "note": f'"{negator} ... {tok}" turns it negative'})
        elif negator and polarity == "negative":
            evidence.append({"word": tok, "effect": 0, "note": f'"{negator} ... {tok}" cancels it'})
        elif polarity == "positive":
            positive += weight
            evidence.append({"word": tok, "effect": weight, "note": "strong positive word" if weight > 1 else "positive word"})
        else:
            negative += weight
            evidence.append({"word": tok, "effect": -weight, "note": "strong negative word" if weight > 1 else "negative word"})

    net = positive - negative
    points = int(max(-MAX_POINTS, min(MAX_POINTS, net)))
    tone = "Positive" if points > 0 else "Negative" if points < 0 else "Neutral"
    return {"tone": tone, "points": points, "net": net, "evidence": evidence}


def classify_topic(text):
    tokens = tokenize(text)
    best_topic, best_hits = "General Coverage", 0
    for topic, lookup in _TOPIC.items():
        hits = sum(1 for t in tokens if t in lookup)
        if hits > best_hits:
            best_topic, best_hits = topic, hits
    return best_topic


if __name__ == "__main__":
    # Quick self-test: python tone_analyzer.py
    examples = [
        "Foundation grant draws wide praise for clean energy initiative",
        "Launch was not a success, analysts say",
        "Company says there is no lawsuit and no investigation",
        "Shareholders define a fine new plan for the second quarter",
        "Tesla stock plunges after fraud allegations",
        "Regulators open probe into latest deal",
    ]
    for e in examples:
        r = analyze_tone(e)
        print(f"{r['tone']:8} {r['points']:+d}  {e}")
        for ev in r["evidence"]:
            print(f"           {ev['effect']:+.0f} {ev['word']:12} {ev['note']}")
