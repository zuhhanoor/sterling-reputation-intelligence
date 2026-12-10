"""
Sterling - local server (Python standard library + SQLite, nothing to install).

Run:   python backend_server.py
Open:  http://127.0.0.1:8000           (public website)
       http://127.0.0.1:8000/dashboard (sign in: admin / sterling123)

Files:
  backend_server.py   this file: web server, pages and the /api/ links
  database.py         tables, sample data, storing stories, the reputation score
  tone_analyzer.py    positive / neutral / negative detection with evidence
  news_collector.py   automatic Google News collection every 30 minutes
  auth.py             passwords, sign-in sessions and roles

House rules enforced here:
  1. Public sources only   - only public http(s) RSS feeds are read; nothing behind a login.
  2. No fake activity      - nothing is ever posted anywhere; there is no posting code.
  3. No deleting or hiding - there is no delete for stories, drafts or the activity log.
  4. Human approval        - drafts start as PENDING_APPROVAL; only a signed-in approver can approve.
"""

import hashlib
import json
import os
import sys
import urllib.parse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Make sure Python finds the other Sterling files that sit next to this one.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import auth  # noqa: E402
from database import (BASE_DIR, compute_score, get_db, init_db, log_audit, now_iso,
                      people_overview, story_dict)
from news_collector import AUTO_COLLECT, INTERVAL_MINUTES, NewsCollector, fetch_feed, ingest_items, parse_feed
from tone_analyzer import analyze_tone, classify_topic

HOST = "127.0.0.1"
PORT = int(os.environ.get("STERLING_PORT", "8000"))
APP_NAME = "Sterling"
SHOWCASE_PERSON = "Elon Musk"   # the person shown on the public website
WEB_DIR = os.path.join(BASE_DIR, "web")
ASSETS = {  # the only files the server will hand out, with their types
    "sterling.css": "text/css; charset=utf-8",
    "effects.js": "text/javascript; charset=utf-8",
    "site.js": "text/javascript; charset=utf-8",
    "dashboard.js": "text/javascript; charset=utf-8",
}

collector = NewsCollector()


class SterlingHandler(BaseHTTPRequestHandler):
    server_version = "Sterling/1.0"

    # ---- helpers ---------------------------------------------------------------
    def log_message(self, fmt, *args):
        sys.stdout.write("%s  %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, status, body, content_type, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload, status=200, extra_headers=None):
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", extra_headers)

    def _page(self, filename):
        path = os.path.join(WEB_DIR, filename)
        with open(path, "rb") as f:
            self._send(200, f.read(), "text/html; charset=utf-8")

    def _redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _body(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        if length > 100_000:
            raise ValueError("Request too large")
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data

    def _token(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookie.get(auth.SESSION_COOKIE)
        return morsel.value if morsel else None

    def _user(self, conn):
        return auth.user_for_token(conn, self._token())

    # ---- GET -------------------------------------------------------------------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            return self._page("index.html")
        if path.lstrip("/") in ASSETS:   # the stylesheet and scripts used by the pages
            name = path.lstrip("/")
            with open(os.path.join(WEB_DIR, name), "rb") as f:
                return self._send(200, f.read(), ASSETS[name])

        conn = get_db()
        try:
            user = self._user(conn)
            if path == "/login":
                return self._redirect("/dashboard") if user else self._page("login.html")
            if path == "/dashboard":
                return self._page("dashboard.html") if user else self._redirect("/login")

            # Public data for the website's live statement (no sign-in needed)
            if path == "/api/public/summary":
                s = compute_score(conn, SHOWCASE_PERSON)
                return self._json({
                    "app": APP_NAME,
                    "subject_name": SHOWCASE_PERSON,
                    "score": s["score"],
                    "band": s["band"],
                    "stories_in_score": s["stories_in_score"],
                    "positive_points": s["positive_points"],
                    "negative_points": s["negative_points"],
                    "tone_breakdown": s["tone_breakdown"],
                    "statement": [{"title": m["title"], "source_name": m["source_name"], "source_type": m["source_type"],
                                   "tone": m["tone"], "points": int(m["score_impact"]), "published_at": m["published_at"]}
                                  for m in s["stories"][:8]],
                    "as_of": now_iso(),
                })

            if not path.startswith("/api/"):
                return self._json({"error": "Not found"}, 404)
            if not user:
                return self._json({"error": "Please sign in first.", "sign_in": "/login"}, 401)

            if path == "/api/me":
                return self._json(user)

            if path == "/api/status":
                counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                          for t in ("watchlist", "mentions", "drafts", "access_requests", "audit_log", "users")}
                return self._json({
                    "service": f"{APP_NAME} local server", "status": "running", "signed_in_as": user,
                    "house_rules": {"public_sources_only": True, "no_fake_activity": True,
                                    "no_deleting_or_hiding": True, "human_approval_required": True},
                    "auto_collect": AUTO_COLLECT, "collect_every_minutes": INTERVAL_MINUTES,
                    "counts": counts,
                })

            if path == "/api/overview":
                people = people_overview(conn)
                scored = [p["score"] for p in people if p["score"] is not None]
                return self._json({
                    "kpis": {
                        "people_monitored": len(people),
                        "stories_collected": conn.execute("SELECT COUNT(*) FROM mentions").fetchone()[0],
                        "real_stories": conn.execute("SELECT COUNT(*) FROM mentions WHERE is_sample = 0").fetchone()[0],
                        "drafts_pending": conn.execute("SELECT COUNT(*) FROM drafts WHERE status = 'PENDING_APPROVAL'").fetchone()[0],
                        "access_requests": conn.execute("SELECT COUNT(*) FROM access_requests").fetchone()[0],
                        "average_score": round(sum(scored) / len(scored), 1) if scored else None,
                    },
                    "people": people,
                    "collector": collector.status(conn),
                })

            if path == "/api/watchlist":
                rows = conn.execute("SELECT * FROM watchlist ORDER BY rank_in_us").fetchall()
                items = []
                for r in rows:
                    d = dict(r)
                    d["search_terms"] = json.loads(d.pop("search_terms_json") or "[]")
                    items.append(d)
                return self._json({"count": len(items), "profiles": items})

            if path == "/api/score":
                subject = (qs.get("subject", [SHOWCASE_PERSON])[0]).strip()
                return self._json(compute_score(conn, subject))

            if path == "/api/mentions":
                subject = (qs.get("subject", [""])[0]).strip()
                tone = (qs.get("tone", [""])[0]).strip()
                sql, args = "SELECT * FROM mentions WHERE 1=1", []
                if subject:
                    sql += " AND subject_name = ?"
                    args.append(subject)
                if tone in ("Positive", "Neutral", "Negative"):
                    sql += " AND tone = ?"
                    args.append(tone)
                sql += " ORDER BY published_at DESC LIMIT 200"
                return self._json({"stories": [story_dict(r) for r in conn.execute(sql, args)]})

            if path == "/api/drafts":
                rows = conn.execute("SELECT * FROM drafts ORDER BY created_at DESC").fetchall()
                return self._json({"drafts": [dict(r) for r in rows], "can_approve": user["role"] == "approver"})

            if path == "/api/access-requests":
                rows = conn.execute("SELECT * FROM access_requests ORDER BY submitted_at DESC").fetchall()
                return self._json({"requests": [dict(r) for r in rows]})

            if path == "/api/audit-log":
                rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 100").fetchall()
                return self._json({"events": [dict(r) for r in rows]})

            if path == "/api/collector":
                return self._json(collector.status(conn))

            return self._json({"error": "Not found"}, 404)
        finally:
            conn.close()

    # ---- POST ------------------------------------------------------------------
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path.rstrip("/")
        try:
            data = self._body()
        except (ValueError, UnicodeDecodeError):
            return self._json({"error": "The request was not valid JSON."}, 400)

        conn = get_db()
        try:
            # -- Public: early access form -------------------------------------
            if path == "/api/access-requests":
                name = str(data.get("name") or "").strip()[:200]
                email = str(data.get("email") or "").strip()[:200]
                note = str(data.get("note") or "").strip()[:2000]
                if not name or "@" not in email:
                    return self._json({"error": "Enter your full name and a work email address."}, 400)
                submitted = now_iso()
                req_id = "req_" + hashlib.sha256(f"{email}|{submitted}".encode("utf-8")).hexdigest()[:12]
                conn.execute(
                    "INSERT INTO access_requests (request_id, full_name, work_email, note, submitted_at) VALUES (?, ?, ?, ?, ?)",
                    (req_id, name, email, note, submitted),
                )
                log_audit(conn, "EARLY_ACCESS_REQUEST", email, f"Early access request from {name}.")
                conn.commit()
                return self._json({"ok": True, "request_id": req_id,
                                   "message": "Request received. We reply to every request personally."}, 201)

            # -- Public: sign in / sign out --------------------------------------
            if path == "/api/login":
                user = auth.check_login(conn, data.get("username"), data.get("password"))
                if not user:
                    log_audit(conn, "SIGN_IN_FAILED", str(data.get("username") or "?")[:60], "Wrong username or password.")
                    conn.commit()
                    return self._json({"error": "That username and password don't match. Check both and try again."}, 401)
                token = auth.create_session(conn, user["username"])
                log_audit(conn, "SIGNED_IN", user["username"], f"{user['display_name']} signed in ({user['role']}).")
                conn.commit()
                return self._json({"ok": True, "user": {"username": user["username"], "display_name": user["display_name"],
                                                        "role": user["role"]}},
                                  extra_headers={"Set-Cookie": auth.session_cookie(token)})

            if path == "/api/logout":
                token = self._token()
                user = auth.user_for_token(conn, token)
                if token:
                    auth.end_session(conn, token)
                if user:
                    log_audit(conn, "SIGNED_OUT", user["username"], f"{user['display_name']} signed out.")
                conn.commit()
                return self._json({"ok": True}, extra_headers={"Set-Cookie": auth.session_cookie("", 0)})

            # -- Everything below needs a signed-in user ----------------------------
            user = self._user(conn)
            if not user:
                return self._json({"error": "Please sign in first.", "sign_in": "/login"}, 401)

            if path == "/api/drafts":
                subject = str(data.get("subject_name") or "").strip()
                content = str(data.get("content") or "").strip()[:5000]
                draft_type = str(data.get("draft_type") or "Public statement").strip()[:60]
                if not subject or not content:
                    return self._json({"error": "Choose a person and write the draft text."}, 400)
                created = now_iso()
                did = "draft_" + hashlib.sha256(f"{subject}|{created}|{content[:40]}".encode("utf-8")).hexdigest()[:12]
                conn.execute(
                    """INSERT INTO drafts (draft_id, subject_name, mention_id, draft_type, content, status, created_at, created_by)
                       VALUES (?, ?, ?, ?, ?, 'PENDING_APPROVAL', ?, ?)""",
                    (did, subject, data.get("mention_id"), draft_type, content, created, user["display_name"]),
                )
                log_audit(conn, "DRAFT_CREATED", user["username"], f"Draft {did} for {subject} saved, waiting for approval.")
                conn.commit()
                return self._json({"ok": True, "draft_id": did, "status": "PENDING_APPROVAL"}, 201)

            if path == "/api/drafts/approve":
                if user["role"] != "approver":
                    log_audit(conn, "APPROVAL_BLOCKED", user["username"], f"{user['display_name']} tried to approve a draft without approver rights.")
                    conn.commit()
                    return self._json({"error": "Only an approver can approve drafts. Sign in as an approver."}, 403)
                draft_id = str(data.get("draft_id") or "").strip()
                row = conn.execute("SELECT * FROM drafts WHERE draft_id = ?", (draft_id,)).fetchone()
                if not row:
                    return self._json({"error": "That draft doesn't exist."}, 404)
                if row["status"] == "APPROVED_BY_HUMAN":
                    return self._json({"error": "This draft is already approved."}, 409)
                edited = data.get("content")
                final_text = edited.strip()[:5000] if isinstance(edited, str) and edited.strip() else row["content"]
                approved_at = now_iso()
                conn.execute(
                    "UPDATE drafts SET content = ?, status = 'APPROVED_BY_HUMAN', approved_at = ?, approved_by = ? WHERE draft_id = ?",
                    (final_text, approved_at, user["display_name"], draft_id),
                )
                log_audit(conn, "DRAFT_APPROVED", user["username"], f"{user['display_name']} approved draft {draft_id} for {row['subject_name']}.")
                conn.commit()
                return self._json({"ok": True, "draft_id": draft_id, "status": "APPROVED_BY_HUMAN",
                                   "approved_by": user["display_name"], "approved_at": approved_at})

            if path == "/api/collect":
                subject = str(data.get("subject_name") or "").strip()
                if subject:
                    if not conn.execute("SELECT 1 FROM watchlist WHERE person_name = ?", (subject,)).fetchone():
                        return self._json({"error": "That person is not on the watchlist."}, 404)
                    result = collector.run(trigger="manual", subject=subject, actor=user["username"])
                    return self._json(result, 200 if result.get("ok") else 503)
                result = collector.run_in_background(actor=user["username"])
                return self._json(result, 202 if result.get("ok") else 409)

            if path == "/api/ingest-rss":
                subject = str(data.get("subject_name") or "").strip()
                feed_url = str(data.get("feed_url") or "").strip()
                if not subject or not feed_url.startswith(("http://", "https://")):
                    return self._json({"error": "Give a person's name and a public http or https feed link."}, 400)
                try:
                    items = parse_feed(fetch_feed(feed_url), default_source=str(data.get("source_name") or "Public RSS feed"))
                except Exception as exc:
                    return self._json({"error": f"Could not read that feed: {exc}"}, 502)
                added, skipped = ingest_items(conn, subject, items, source_type=str(data.get("source_type") or "News"))
                log_audit(conn, "FEED_READ", user["username"], f"Read {feed_url} for {subject}: {added} new, {skipped} duplicates.")
                conn.commit()
                return self._json({"ok": True, "inserted": added, "skipped_duplicates": skipped})

            if path == "/api/analyze":
                text = str(data.get("text") or "").strip()[:2000]
                if not text:
                    return self._json({"error": "Type a headline to analyse."}, 400)
                result = analyze_tone(text)
                result["topic"] = classify_topic(text)
                return self._json(result)

            if path == "/api/assistant":
                subject = str(data.get("subject_name") or SHOWCASE_PERSON).strip()
                s = compute_score(conn, subject)
                if not s["stories"]:
                    answer = f"No stories are stored for {subject} yet. Press Collect now on their page."
                else:
                    tb = s["tone_breakdown"]
                    answer = (f"Across the latest {s['stories_in_score']} stories about {subject}: {tb['Positive']} positive, "
                              f"{tb['Neutral']} neutral and {tb['Negative']} negative. Standing is {s['score']} out of 100 ({s['band']}).")
                return self._json({"subject_name": subject, "question": data.get("question"), "answer": answer,
                                   "cited_sources": [{"title": m["title"], "source_name": m["source_name"], "url": m["url"],
                                                      "tone": m["tone"]} for m in s["stories"][:5]]})

            return self._json({"error": "Not found"}, 404)
        finally:
            conn.close()


def main():
    init_db(auth.seed_users)
    try:
        server = ThreadingHTTPServer((HOST, PORT), SterlingHandler)
    except OSError:
        print(f"Port {PORT} is already in use. Close the other window running Sterling, then try again.")
        raise SystemExit(1)
    collector.start()
    print("=" * 60)
    print(f" {APP_NAME} is running")
    print(f" Website:    http://{HOST}:{PORT}")
    print(f" Dashboard:  http://{HOST}:{PORT}/dashboard")
    print(" Sign in:    admin / sterling123   (approver)")
    print("             analyst / analyst123  (viewer)")
    if AUTO_COLLECT:
        print(f" News:       collected automatically every {INTERVAL_MINUTES} minutes (needs internet)")
    print(" Stop:       press Ctrl+C in this window")
    print("=" * 60, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Sterling.")
        collector.stop()
        server.server_close()


if __name__ == "__main__":
    main()
