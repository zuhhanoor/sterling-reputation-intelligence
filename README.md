# STERLING — Reputation Intelligence for Public Figures (Working Prototype)

**Sterling** monitors public news for 25 high-profile public figures, scores each story from **-2 to +2**, computes a smoothed reputation standing from **0 to 100**, and provides a role-based dashboard where analysts draft responses that only publish after an approver signs them off.

Everything runs locally with **Python**—no external database or complex setup required.

---

## 1. Quick Start

* **Windows:** Double-click `start_windows.bat` *(if Windows SmartScreen appears, click **More info > Run anyway**)*.
* **macOS:** Open Terminal in the project folder and run `python3 backend_server.py` *(or right-click `start_mac.command` > **Open**)*.
* **Manual (Linux/Windows/Mac):**
  ```bash
  python backend_server.py
  ```

Keep the terminal window open while using Sterling. Once running, open:
* **Public Website:** `http://127.0.0.1:8000`
* **Management Dashboard:** `http://127.0.0`

---

## 2. Demo Dashboard Accounts

| Role | Username | Password | Permissions |
| :--- | :--- | :--- | :--- |
| **Approver** | `admin` | `sterling123` | View all data, review, and approve response drafts |
| **Analyst** | `analyst` | `analyst123` | View all data and write response drafts (cannot approve) |

---

## 3. How It Works

1. **Database Initialization:** On first launch, Sterling automatically creates `sterling.db` preloaded with 25 watchlist figures, 5 sample stories, 1 sample draft, and both demo accounts.
2. **Automated News Collection:** ~20 seconds after startup (and every 30 minutes thereafter), `news_collector.py` fetches live Google News headlines for all 25 figures and filters duplicates.
3. **On-Demand Updates:** Click **"Collect news now"** on any individual profile page to fetch fresh stories immediately.
4. **Clean Reset:** Stop the server, delete `sterling.db`, and restart to restore the clean initial state.

---

## 4. Scoring & Standing Formula

* **Story Tone Score (`-2` to `+2`):** Calculated from positive minus negative tone indicators, capped at `±2` (`+2` Strongly Positive, `+1` Positive, `0` Neutral, `-1` Negative, `-2` Strongly Negative).
* **Reputation Standing (`0` to `100`):** Evaluated across a person's latest 50 stories using a smoothed ratio so single outlier articles do not skew the score:

$$\text{Standing} = 50 + 50 \times \frac{P - N}{P + N + 2}$$

*(where $P$ = total positive points and $N$ = total negative points)*

| Score Range | Standing Label |
| :--- | :--- |
| **70 – 100** | Strong |
| **56 – 69** | Positive |
| **45 – 55** | Balanced |
| **31 – 44** | Strained |
| **0 – 30** | Under Pressure |

---

## 5. Project Structure

* `backend_server.py` — HTTP server, REST API endpoints (`/api/...`), and session authentication
* `database.py` — SQLite schema, sample data seeding, story storage, and standing calculations
* `tone_analyzer.py` — Sentiment/tone scoring engine with explainable keyword attribution
* `news_collector.py` — Scheduled Google News RSS collector and deduplication pipeline
* `auth.py` — Salted password hashing, session management, and role-based access control
* `index.html`, `login.html`, `dashboard.html` — Public portal and analyst/approver web interfaces
* `dashboard.js`, `site.js`, `effects.js`, `sterling.css` — Frontend UI logic and styling
* `watchlist.csv` / `watchlist.json` — Watchlist of 25 public figures
* `phase2_collector_prototype.py` & `phase3_scoring_prototype.py` — Early standalone development prototypes

---

## 6. Environment Configuration 

Set any of these environment variables before starting the server to customize runtime behavior:
* `STERLING_AUTO_COLLECT=0` — Disable background news polling
* `STERLING_INTERVAL_MINUTES=30` — Change collection interval (default: 30 mins)
* `STERLING_PORT=8000` — Change local server port (default: 8000)
