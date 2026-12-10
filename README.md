STERLING - reputation intelligence for public figures (working prototype)
=========================================================================

Sterling reads public news about 25 public figures, gives each story points from
-2 to +2, turns that into a standing from 0 to 100, and lets a team write replies
that only go out after an approver signs them off.

Everything runs on this laptop. Python is the only thing you need to install.

-----------

1. START IT

Windows:  double-click  start_windows.bat
          (if a blue "Windows protected your PC" box appears: More info > Run anyway)
Mac:      open Terminal in this folder and type:  python3 backend_server.py
          (or double-click start_mac.command; if blocked: right-click > Open > Open)
Manual:   open a command window in this folder and type:  python backend_server.py

Keep the black server window open. Closing it switches Sterling off.

Website:    http://127.0.0.1:8000
Dashboard:  http://127.0.0.1:8000/dashboard

---------------------------
2. SIGN IN TO THE DASHBOARD

  admin    / sterling123    Approver: can see everything and approve drafts
  analyst  / analyst123     Viewer: can see everything and write drafts, cannot approve

------------------------------
3. WHAT HAPPENS WHEN IT STARTS

- First start only: creates the database file sterling.db with the 25 people,
  5 sample stories (marked "Sample"), 1 sample draft and the two accounts.
- About 20 seconds after starting, it collects real news from Google News for all
  25 people (takes about a minute), then again every 30 minutes. Needs internet.
  Without internet it says so on the News collection page and tries again later.
- On any person's page, "Collect news now" fetches that one person immediately.

-------------------------

4. RESET TO A CLEAN START

Close the server window, delete the file  sterling.db  in this folder, start again.

----------------------
5. WHAT EACH FILE DOES

backend_server.py      The server: sends the pages, answers the /api/ links, checks sign-in
database.py            The tables, the sample data, storing stories, the standing formula
tone_analyzer.py       Decides positive / neutral / negative and records why
news_collector.py      Reads Google News every 30 minutes and skips duplicates
auth.py                Passwords (stored only as salted hashes), sessions, roles
web/index.html         The public website (site.js runs its live statement and form)
web/login.html         The sign-in page
web/dashboard.html     The dashboard (dashboard.js runs every dashboard page)
web/sterling.css       The shared design: colours, type, layout
web/effects.js         The starfield background, tilting cards and scroll effects
data/                  The watchlist of 25 people (chosen from Forbes billionaire lists)
prototypes/            The two early stand-alone test scripts (phase 2 and phase 3)

-----------------------
6. HOW THE NUMBERS WORK

Story points: every story gets points from -2 to +2.
  +2 strongly positive, +1 positive, 0 neutral, -1 negative, -2 strongly negative.
  The points are the positive tone words minus the negative ones, capped at 2.

Standing (0 to 100), over a person's latest 50 stories:
  P = all positive points added up, N = all negative points added up
  standing = 50 + 50 x (P - N) / (P + N + 2)
  50 = balanced. Above 50 leans positive, below 50 leans negative.
  The "+ 2" stops one or two stories from pushing anyone straight to 0 or 100.
  Labels: 70+ Strong, 56-69 Positive, 45-55 Balanced, 31-44 Strained, 0-30 Under pressure.

Net worth and ranks are not shown: they change daily and are not part of reputation.

An older sterling.db (from an earlier version) is upgraded automatically on start:
the watchlist is refreshed and every stored story is re-scored with the current rules.

-------------------------

7. IF SOMETHING GOES WRONG

"Python was not found"       Install Python from python.org and tick "Add python.exe to PATH"
"Port 8000 is already in use" Sterling is already running in another window. Use that one.
"This site can't be reached"  The server window is closed. Start it again.
Forgot the password           Delete sterling.db and start again; the demo accounts come back.
No real news appears          Check the internet, then press "Collect now" on the News collection page.


Settings for advanced users (set before starting):
  STERLING_AUTO_COLLECT=0         turn automatic collection off
  STERLING_INTERVAL_MINUTES=30    minutes between automatic runs
  STERLING_PORT=8000              the port number
