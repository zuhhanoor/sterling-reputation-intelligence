// Sterling dashboard. Every page here reads from the server's /api/ links.
// Pages: overview, person, stories, drafts, requests (early access), activity, collection, tester.
(function () {
  "use strict";

  var main = document.getElementById("main");
  var me = null, watchlist = null, pollTimer = null;

  // ---------------------------------------------------------------- helpers
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  // Google News headlines end with " - Publisher"; the publisher is already shown underneath.
  function cleanTitle(title, source) {
    var t = String(title || ""), end = " - " + (source || "");
    return source && t.slice(-end.length) === end ? t.slice(0, -end.length) : t;
  }
  function safeUrl(u) { return /^https?:\/\//i.test(u || "") ? u : null; }
  function signed(p) { p = Number(p); return p > 0 ? "+" + p : p < 0 ? "−" + Math.abs(p) : "0"; }
  function fmt(iso) {
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d)) return esc(iso);
    var opts = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
    if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    return d.toLocaleString("en-GB", opts);
  }
  // A glowing ring that fills to the standing (0 to 100), with the number in the middle.
  function ring(score, inner) {
    var C = 2 * Math.PI * 42, pct = score == null ? 0 : Math.max(0, Math.min(100, score)) / 100;
    return '<span class="ring" role="img" aria-label="Standing ' + (score == null ? "not available" : score + " out of 100") + '">' +
      '<svg viewBox="0 0 100 100" width="100%" height="100%" aria-hidden="true"><circle class="track" cx="50" cy="50" r="42" fill="none" stroke-width="9"/>' +
      (score == null ? "" : '<circle class="arc" cx="50" cy="50" r="42" fill="none" stroke="url(#ringGrad)" stroke-width="9" stroke-linecap="round" stroke-dasharray="' +
        C.toFixed(1) + '" stroke-dashoffset="' + (C * (1 - pct)).toFixed(1) + '"/>') +
      '</svg><span class="val"><b>' + (score == null ? "--" : score) + "</b>" + (inner || "") + "</span></span>";
  }
  function standing(score, bandText) {
    if (score == null) return '<span class="faint">No stories yet</span>';
    return '<span class="standing-cell">' + ring(score) + '<span class="band">' + esc(bandText || "") + "</span></span>";
  }
  function tone(t) { return '<span class="tone ' + esc(t) + '">' + esc(t) + '</span>'; }
  function mix(p, u, n, wide) {
    var total = p + u + n, label = "Positive " + p + ", neutral " + u + ", negative " + n;
    if (!total) return '<div class="mix empty' + (wide ? " wide" : "") + '" role="img" aria-label="No stories yet"></div>';
    var seg = function (cls, v, name) { return v ? '<span class="' + cls + '" style="flex:' + v + '" title="' + name + ': ' + v + '"></span>' : ""; };
    return '<div class="mix' + (wide ? " wide" : "") + '" role="img" aria-label="' + label + '" title="' + label + '">' +
      seg("p", p, "Positive") + seg("u", u, "Neutral") + seg("n", n, "Negative") + "</div>";
  }
  function legend(counts) {
    var c = counts || {};
    var item = function (cls, name) { return '<span class="tone ' + cls + '">' + name + (counts ? " " + (c[cls] || 0) : "") + "</span>"; };
    return '<div class="legend">' + item("Positive", "Positive") + item("Neutral", "Neutral") + item("Negative", "Negative") + "</div>";
  }
  function evidence(list) {
    if (!list || !list.length) return '<span class="faint">No tone words</span>';
    return '<div class="evidence">' + list.map(function (e) {
      return '<span class="chip" title="' + esc(e.note) + '">' + esc(e.word) + " " + signed(e.effect) + "</span>";
    }).join("") + "</div>";
  }
  function head(title, sub, tools) {
    return '<div class="page-head"><div><h1>' + esc(title) + "</h1>" + (sub ? "<p>" + sub + "</p>" : "") + "</div>" +
      (tools ? '<div class="tools">' + tools + "</div>" : "") + "</div>";
  }
  function toast(text) {
    var t = document.getElementById("toast");
    t.textContent = text;
    t.classList.add("show");
    clearTimeout(t._h);
    t._h = setTimeout(function () { t.classList.remove("show"); }, 4200);
  }
  function api(path, body) {
    var opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    return fetch(path, opts).then(function (r) {
      if (r.status === 401) { location.href = "/login"; throw new Error("signed out"); }
      return r.json().then(function (j) { if (!r.ok) { var e = new Error(j.error || j.message || "Something went wrong."); e.data = j; throw e; } return j; });
    });
  }
  function storyRows(stories, withPerson) {
    if (!stories.length) return '<p class="empty">No stories match. Collect news, or change the filters.</p>';
    return '<div class="table-scroll"><table class="data"><thead><tr><th>Published</th>' + (withPerson ? "<th>Person</th>" : "") +
      '<th>Headline</th><th>Topic</th><th>Tone</th><th class="num">Points</th><th>Why</th></tr></thead><tbody>' +
      stories.map(function (m) {
        var url = safeUrl(m.url);
        var title = url ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(cleanTitle(m.title, m.source_name)) + "</a>" : esc(cleanTitle(m.title, m.source_name));
        return "<tr><td class='faint'>" + fmt(m.published_at) + "</td>" +
          (withPerson ? '<td><a class="text-link" href="#person/' + encodeURIComponent(m.subject_name) + '">' + esc(m.subject_name) + "</a></td>" : "") +
          '<td class="headline">' + title + '<div class="faint">' + esc(m.source_name) + ", " + esc(m.source_type) +
          (m.is_sample ? ' <span class="chip sample">Sample</span>' : "") + "</div></td>" +
          "<td class='faint'>" + esc(m.topic) + "</td><td>" + tone(m.tone) + '</td><td class="num points">' + signed(m.score_impact) +
          "</td><td>" + evidence(m.tone_evidence) + "</td></tr>";
      }).join("") + "</tbody></table></div>";
  }
  function getWatchlist() {
    if (watchlist) return Promise.resolve(watchlist);
    return api("/api/watchlist").then(function (d) { watchlist = d.profiles; return watchlist; });
  }
  function refreshDraftCount() {
    api("/api/overview").then(function (d) {
      var el = document.getElementById("nav-drafts"), n = d.kpis.drafts_pending;
      el.hidden = !n; el.textContent = n;
    }).catch(function () {});
  }
  function stopPolling() { clearTimeout(pollTimer); pollTimer = null; }

  // ---------------------------------------------------------------- pages
  var pages = {};

  pages.overview = function () {
    return api("/api/overview").then(function (d) {
      var k = d.kpis, c = d.collector, last = c.recent_runs[0];
      var sortBy = sessionStorageGet("sort") || "list";
      var people = d.people.slice();
      var val = function (p, empty) { return p.score == null ? empty : p.score; };
      if (sortBy === "low") people.sort(function (a, b) { return val(a, 999) - val(b, 999); });
      if (sortBy === "high") people.sort(function (a, b) { return val(b, -1) - val(a, -1); });

      var collectLine = c.running
        ? '<div class="notice warn"><span class="spinner"></span>Collecting news now. ' + esc(c.current || "") + "</div>"
        : '<div class="notice">' + (c.auto_collect ? "News is collected automatically every " + c.interval_minutes + " minutes." : "Automatic collection is off.") +
          (last ? " Last run " + fmt(last.started_at) + ": " + esc(last.message) : " The first run starts shortly after the server starts.") +
          (c.next_run_at ? " Next run " + fmt(c.next_run_at) + "." : "") + "</div>";

      main.innerHTML = head("Overview", "How the press is treating the " + k.people_monitored + " people on the watchlist, from the latest stories.",
          '<button class="button" id="collect-all" type="button">Collect news now</button>') +
        '<div class="tiles">' +
          tile("People monitored", k.people_monitored, "Chosen from Forbes billionaire lists") +
          tile("Stories collected", k.stories_collected, k.real_stories + " from live news, " + (k.stories_collected - k.real_stories) + " samples") +
          tile("Drafts waiting for approval", k.drafts_pending, '<a class="text-link" href="#drafts">Review drafts</a>') +
          tile("Early access requests", k.access_requests, '<a class="text-link" href="#requests">See requests</a>') +
        "</div>" +
        '<div class="panel">' + collectLine + "</div>" +
        '<div class="panel"><div class="panel-head"><div><h2>Standing across the watchlist</h2><p>50 is balanced coverage. Select a person to see every story behind their number.</p></div>' +
          '<div class="segmented" role="group" aria-label="Sort people"><button type="button" data-sort="list" aria-pressed="' + (sortBy === "list") + '">Watchlist order</button>' +
          '<button type="button" data-sort="low" aria-pressed="' + (sortBy === "low") + '">Lowest first</button>' +
          '<button type="button" data-sort="high" aria-pressed="' + (sortBy === "high") + '">Highest first</button></div></div>' +
          legend() +
          '<div class="table-scroll" style="margin-top:14px"><table class="data"><thead><tr><th>Person</th><th>Standing</th>' +
          '<th class="num">Stories</th><th>Tone of latest stories</th><th>Latest story</th></tr></thead><tbody>' +
          people.map(function (p) {
            return '<tr class="link" data-person="' + esc(p.person_name) + '" tabindex="0">' +
              "<td><strong>" + esc(p.person_name) + '</strong><div class="faint">' + esc(p.known_for) + "</div></td>" +
              "<td>" + standing(p.score, p.band) + '</td><td class="num">' + p.stories + "</td>" +
              "<td>" + mix(p.positive, p.neutral, p.negative) + '</td><td class="faint">' + (fmt(p.latest_story_at) || "None yet") + "</td></tr>";
          }).join("") + "</tbody></table></div></div>";

      document.getElementById("nav-drafts").hidden = !k.drafts_pending;
      document.getElementById("nav-drafts").textContent = k.drafts_pending;
      document.getElementById("collect-all").addEventListener("click", collectAll);
      [].forEach.call(main.querySelectorAll("[data-sort]"), function (b) {
        b.addEventListener("click", function () { sessionStorageSet("sort", b.getAttribute("data-sort")); pages.overview(); });
      });
      [].forEach.call(main.querySelectorAll("tr[data-person]"), function (tr) {
        var go = function () { location.hash = "#person/" + encodeURIComponent(tr.getAttribute("data-person")); };
        tr.addEventListener("click", go);
        tr.addEventListener("keydown", function (e) { if (e.key === "Enter") go(); });
      });
      if (c.running) { stopPolling(); pollTimer = setTimeout(function () { if (route().name === "overview") pages.overview(); }, 4000); }
    });
  };
  function tile(label, value, sub) {
    return '<div class="tile" data-tilt="6"><span class="orb-dot" aria-hidden="true"></span><p class="label">' + esc(label) +
      '</p><p class="value grad-text">' + esc(value) + '</p><p class="sub">' + sub + "</p></div>";
  }
  function sessionStorageGet(k) { try { return sessionStorage.getItem("sterling." + k); } catch (e) { return null; } }
  function sessionStorageSet(k, v) { try { sessionStorage.setItem("sterling." + k, v); } catch (e) { /* not available */ } }

  function collectAll() {
    var b = document.getElementById("collect-all");
    if (b) { b.disabled = true; b.textContent = "Collecting..."; }
    api("/api/collect", {}).then(function (r) { toast(r.message); })
      .catch(function (e) { toast(e.message); })
      .then(function () { setTimeout(function () { renderRoute(); }, 1200); });
  }

  pages.person = function (name) {
    return Promise.all([api("/api/score?subject=" + encodeURIComponent(name)), getWatchlist()]).then(function (res) {
      var s = res[0], w = res[1].filter(function (p) { return p.person_name === name; })[0];
      if (!w) { main.innerHTML = head("Person not found", "That name isn't on the watchlist.") + '<a class="text-link" href="#overview">Back to the overview</a>'; return; }
      var tb = s.tone_breakdown, ch = s.channels, P = s.positive_points, N = s.negative_points;
      var working = s.score == null ? "No stories yet, so there is no standing. Press Collect news now." :
        "Here: positive points P = " + P + ", negative points N = " + N + ", so the standing is 50 + 50 × (" + P + " − " + N + ") ÷ (" + P + " + " + N + " + 2) = " + s.score + ".";
      main.innerHTML =
        '<p style="margin-bottom:16px"><a class="text-link" href="#overview">All people</a></p>' +
        '<div class="person-head edge"><div><h1>' + esc(name) + '</h1><div class="facts"><span>Known for ' + esc(w.organization) + "</span><span>" + esc(w.category) + "</span><span>" +
          s.stories_total + " stories stored</span></div>" +
          '<div class="tools"><button class="button" id="collect-one" type="button">Collect news now</button>' +
          '<a class="button quiet" href="#drafts?subject=' + encodeURIComponent(name) + '">Draft a reply</a></div></div>' +
          '<div class="big-ring">' + ring(s.score, "<span>out of 100</span>") + '<div><span class="band-chip">' + esc(s.band) + "</span></div>" +
          '<p class="basis">From the latest ' + s.stories_in_score + " stories</p></div></div>" +
        '<div class="channels">' +
          ["News", "Blog", "Video"].map(function (key) {
            var c = ch[key], label = key === "Blog" ? "Blogs" : key;
            return '<div class="channel" data-tilt="6">' + ring(c.score) + '<div><p class="label">' + label + '</p><p class="sub">' +
              (c.stories ? c.stories + (c.stories === 1 ? " story" : " stories") : "No " + label.toLowerCase() + " stories yet") + "</p></div></div>";
          }).join("") + "</div>" +
        '<div class="panel"><div class="panel-head"><div><h2>How this standing is worked out</h2><p>Each story scores from −2 to +2. ' + esc(working) + "</p></div></div>" +
          mix(tb.Positive, tb.Neutral, tb.Negative, true) + legend(tb) + "</div>" +
        '<div class="panel"><div class="panel-head"><h2>Stories that moved the standing most</h2></div>' +
          (s.top_drivers.length ? storyRows(s.top_drivers, false) : '<p class="empty">No positive or negative stories yet.</p>') + "</div>" +
        '<div class="panel"><div class="panel-head"><div><h2>Every story in the standing</h2><p>' + s.stories_total + " stored in total. The standing uses the latest 50.</p></div></div>" +
          storyRows(s.stories, false) + "</div>";

      document.getElementById("collect-one").addEventListener("click", function () {
        var b = this;
        b.disabled = true; b.textContent = "Collecting...";
        api("/api/collect", { subject_name: name }).then(function (r) { toast(r.message); })
          .catch(function (e) { toast(e.message); })
          .then(function () { if (route().name === "person") pages.person(name); });
      });
    });
  };

  pages.stories = function (params) {
    var subject = params.subject || "", t = params.tone || "";
    return Promise.all([api("/api/mentions?subject=" + encodeURIComponent(subject) + "&tone=" + encodeURIComponent(t)), getWatchlist()]).then(function (res) {
      var stories = res[0].stories;
      main.innerHTML = head("Stories", "Every stored story with its tone, points and the words that decided it. Newest first, up to 200.") +
        '<div class="panel"><div class="filters"><label class="sr-only" for="f-person">Person</label><select id="f-person"><option value="">All people</option>' +
        res[1].map(function (p) { return '<option' + (p.person_name === subject ? " selected" : "") + ">" + esc(p.person_name) + "</option>"; }).join("") +
        '</select><div class="segmented" role="group" aria-label="Tone">' +
        ["", "Positive", "Neutral", "Negative"].map(function (v) {
          return '<button type="button" data-tone="' + v + '" aria-pressed="' + (v === t) + '">' + (v || "All tones") + "</button>";
        }).join("") + "</div></div>" + storyRows(stories, true) + "</div>";
      var go = function (s2, t2) { location.hash = "#stories?subject=" + encodeURIComponent(s2) + "&tone=" + encodeURIComponent(t2); };
      document.getElementById("f-person").addEventListener("change", function () { go(this.value, t); });
      [].forEach.call(main.querySelectorAll("[data-tone]"), function (b) { b.addEventListener("click", function () { go(subject, b.getAttribute("data-tone")); }); });
    });
  };

  pages.drafts = function (params) {
    return Promise.all([api("/api/drafts"), getWatchlist()]).then(function (res) {
      var drafts = res[0].drafts, can = res[0].can_approve, people = res[1];
      var pre = params.subject || "";
      main.innerHTML = head("Drafts", "Replies are saved as drafts and wait for an approver. Nothing is ever sent from Sterling.") +
        '<div class="panel"><div class="panel-head"><h2>Write a draft</h2></div><form id="draft-form" class="form-grid">' +
          '<div class="field"><label for="d-person">Person</label><select id="d-person" required>' +
            people.map(function (p) { return "<option" + (p.person_name === pre ? " selected" : "") + ">" + esc(p.person_name) + "</option>"; }).join("") + "</select></div>" +
          '<div class="field"><label for="d-type">Type</label><select id="d-type"><option>Public statement</option><option>Social media post</option><option>Press reply</option><option>Op-ed</option></select></div>' +
          '<div class="field full"><label for="d-text">Draft text</label><textarea id="d-text" required placeholder="Write the reply here. An approver will review it before anything is used."></textarea></div>' +
          '<div class="full"><button class="button" type="submit">Save draft</button></div></form></div>' +
        '<div class="panel"><div class="panel-head"><h2>All drafts</h2><p>' + (can ? "You can approve drafts." : "You are a viewer. Only an approver can approve drafts.") + "</p></div>" +
        (drafts.length ? drafts.map(function (d) {
          var pending = d.status === "PENDING_APPROVAL";
          var status = pending ? '<span class="status">Waiting for approval</span>'
            : '<span class="status approved">Approved by ' + esc(d.approved_by) + " on " + fmt(d.approved_at) + "</span>";
          var action = "";
          if (pending && can) {
            action = '<div class="field"><label for="e-' + esc(d.draft_id) + '">Edit before approving (optional)</label><textarea id="e-' + esc(d.draft_id) + '">' + esc(d.content) + "</textarea></div>" +
              '<div><button class="button" type="button" data-approve="' + esc(d.draft_id) + '">Approve draft</button></div>';
          } else if (pending) {
            action = '<p class="notice">Only an approver can approve this draft. You are signed in as ' + esc(me.display_name) + " (viewer).</p>";
          }
          return '<div class="draft"><div class="meta"><strong>' + esc(d.subject_name) + "</strong><span>" + esc(d.draft_type) + "</span><span>Written by " +
            esc(d.created_by || "unknown") + " on " + fmt(d.created_at) + "</span>" + status + "</div>" +
            (pending && can ? "" : "<blockquote>" + esc(d.content) + "</blockquote>") + action + "</div>";
        }).join("") : '<p class="empty">No drafts yet. Write the first one above.</p>') + "</div>";

      document.getElementById("draft-form").addEventListener("submit", function (e) {
        e.preventDefault();
        var text = document.getElementById("d-text").value.trim();
        if (!text) { toast("Write the draft text first."); return; }
        api("/api/drafts", { subject_name: document.getElementById("d-person").value, draft_type: document.getElementById("d-type").value, content: text })
          .then(function () { toast("Draft saved. It is waiting for approval."); pages.drafts({}); refreshDraftCount(); })
          .catch(function (err) { toast(err.message); });
      });
      [].forEach.call(main.querySelectorAll("[data-approve]"), function (b) {
        b.addEventListener("click", function () {
          var id = b.getAttribute("data-approve");
          b.disabled = true;
          api("/api/drafts/approve", { draft_id: id, content: document.getElementById("e-" + id).value })
            .then(function (r) { toast("Draft approved by " + r.approved_by + "."); pages.drafts({}); refreshDraftCount(); })
            .catch(function (err) { toast(err.message); b.disabled = false; });
        });
      });
    });
  };

  pages.requests = function () {
    return api("/api/access-requests").then(function (d) {
      main.innerHTML = head("Early access", "Requests sent through the form on the public website.") +
        '<div class="panel">' + (d.requests.length ? '<div class="table-scroll"><table class="data"><thead><tr><th>Received</th><th>Name</th><th>Email</th><th>Who it is for</th></tr></thead><tbody>' +
          d.requests.map(function (r) {
            return "<tr><td class='faint'>" + fmt(r.submitted_at) + "</td><td>" + esc(r.full_name) + "</td><td>" + esc(r.work_email) + "</td><td>" + (esc(r.note) || '<span class="faint">No note</span>') + "</td></tr>";
          }).join("") + "</tbody></table></div>"
          : '<p class="empty">No requests yet. They appear here when someone sends the form on the <a class="text-link" href="/#access">website</a>.</p>') + "</div>";
    });
  };

  var EVENT_NAMES = {
    WATCHLIST_LOADED: "Watchlist loaded", SAMPLE_STORIES_ADDED: "Sample stories added", USERS_CREATED: "Accounts created",
    SIGNED_IN: "Signed in", SIGNED_OUT: "Signed out", SIGN_IN_FAILED: "Sign-in failed", DRAFT_CREATED: "Draft saved",
    DRAFT_APPROVED: "Draft approved", APPROVAL_BLOCKED: "Approval blocked", NEWS_COLLECTED: "News collected",
    FEED_READ: "Feed read", EARLY_ACCESS_REQUEST: "Early access request"
  };
  pages.activity = function () {
    return api("/api/audit-log").then(function (d) {
      main.innerHTML = head("Activity log", "Every important action, newest first. Entries are never edited or deleted.") +
        '<div class="panel"><div class="table-scroll"><table class="data"><thead><tr><th>When</th><th>What happened</th><th>By</th><th>Details</th></tr></thead><tbody>' +
        d.events.map(function (e) {
          return "<tr><td class='faint'>" + fmt(e.created_at) + "</td><td>" + esc(EVENT_NAMES[e.event_type] || e.event_type) + "</td><td>" + esc(e.actor) + "</td><td class='faint'>" + esc(e.details) + "</td></tr>";
        }).join("") + "</tbody></table></div></div>";
    });
  };

  pages.collection = function () {
    return api("/api/collector").then(function (c) {
      main.innerHTML = head("News collection", "Sterling reads the public Google News feed for each person on the watchlist and stores only stories it hasn't seen before.",
          '<button class="button" id="collect-all" type="button"' + (c.running ? " disabled" : "") + ">" + (c.running ? "Collecting..." : "Collect now for everyone") + "</button>") +
        '<div class="tiles">' +
          tile("Automatic collection", c.auto_collect ? "On" : "Off", c.auto_collect ? "Every " + c.interval_minutes + " minutes" : "Turned off in settings") +
          tile("Next run", c.next_run_at ? new Date(c.next_run_at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) : "--", c.running ? "Running now" : "Scheduled") +
          tile("Stories per person per run", "Up to 15", "Duplicates are skipped") +
          tile("Source", "Google News", "Public RSS search, one feed per person") +
        "</div>" +
        (c.running ? '<div class="panel"><div class="notice warn">Collecting now. ' + esc(c.current || "") + "</div></div>" : "") +
        '<div class="panel"><div class="panel-head"><h2>Recent runs</h2></div>' +
        (c.recent_runs.length ? '<div class="table-scroll"><table class="data"><thead><tr><th>Started</th><th>Started by</th><th class="num">People checked</th><th class="num">Stories added</th><th class="num">Duplicates skipped</th><th>Result</th></tr></thead><tbody>' +
          c.recent_runs.map(function (r) {
            return "<tr><td class='faint'>" + fmt(r.started_at) + "</td><td>" + (r.trigger === "scheduled" ? "Schedule" : esc(r.started_by || "A person")) + '</td><td class="num">' + r.people_checked +
              '</td><td class="num">' + r.stories_added + '</td><td class="num">' + r.duplicates_skipped + "</td><td class='faint'>" + esc(r.message) + "</td></tr>";
          }).join("") + "</tbody></table></div>" : '<p class="empty">No runs yet. Press Collect now, or wait for the first scheduled run.</p>') + "</div>";
      document.getElementById("collect-all").addEventListener("click", collectAll);
      if (c.running) { stopPolling(); pollTimer = setTimeout(function () { if (route().name === "collection") pages.collection(); }, 3000); }
    });
  };

  var EXAMPLES = ["The product launch was not a success", "Court finds no evidence of fraud", "Foundation pledge draws wide praise",
    "Shareholders define a fine plan for the second quarter", "Regulators open probe into the latest deal"];
  pages.tester = function () {
    main.innerHTML = head("Tone tester", "Type any headline to see how Sterling reads it, and which words decide the tone.") +
      '<div class="panel"><form id="tester-form"><div class="field"><label for="t-text">Headline</label><textarea id="t-text" style="min-height:72px"></textarea></div>' +
      '<div style="margin-top:14px"><button class="button" type="submit">Check tone</button></div></form>' +
      '<p class="faint" style="margin-top:20px">Try one of these:</p><div class="examples">' +
      EXAMPLES.map(function (e) { return '<button type="button">' + esc(e) + "</button>"; }).join("") + "</div>" +
      '<div id="t-result" class="tester-result" aria-live="polite"></div></div>';
    var form = document.getElementById("tester-form"), box = document.getElementById("t-text");
    var run = function () {
      var text = box.value.trim();
      if (!text) { toast("Type a headline first."); return; }
      api("/api/analyze", { text: text }).then(function (r) {
        document.getElementById("t-result").innerHTML =
          '<div class="verdict">' + tone(r.tone) + '<span class="points">' + signed(r.points) + (Math.abs(r.points) === 1 ? " point" : " points") + "</span><span class='faint'>Topic: " + esc(r.topic) + "</span></div>" +
          (r.evidence.length ? '<table class="data"><thead><tr><th>Word</th><th class="num">Effect</th><th>Why</th></tr></thead><tbody>' +
            r.evidence.map(function (e) { return "<tr><td>" + esc(e.word) + '</td><td class="num">' + signed(e.effect) + "</td><td class='faint'>" + esc(e.note) + "</td></tr>"; }).join("") +
            "</tbody></table><p class='faint'>Positive words minus negative words = " + signed(r.net) + ". Story points are that number, capped between −2 and +2.</p>"
            : "<p class='faint'>No tone words found, so this reads as neutral.</p>");
      }).catch(function (e) { toast(e.message); });
    };
    form.addEventListener("submit", function (e) { e.preventDefault(); run(); });
    [].forEach.call(main.querySelectorAll(".examples button"), function (b) { b.addEventListener("click", function () { box.value = b.textContent; run(); }); });
  };

  // ---------------------------------------------------------------- router
  function route() {
    // Split first, decode each piece after, so names containing "&" (like "Charles Koch & family") stay whole.
    var h = (location.hash || "#overview").slice(1);
    var q = h.indexOf("?"), params = {};
    var path = q >= 0 ? h.slice(0, q) : h;
    if (q >= 0) h.slice(q + 1).split("&").forEach(function (kv) {
      var i = kv.indexOf("=");
      if (i > 0) params[decodeURIComponent(kv.slice(0, i))] = decodeURIComponent(kv.slice(i + 1));
    });
    if (path.indexOf("person/") === 0) return { name: "person", arg: decodeURIComponent(path.slice(7)), params: params };
    return { name: pages[path] ? path : "overview", params: params };
  }
  function renderRoute() {
    stopPolling();
    var r = route();
    [].forEach.call(document.querySelectorAll(".sidebar nav a"), function (a) {
      var active = a.getAttribute("data-route") === r.name || (r.name === "person" && a.getAttribute("data-route") === "overview");
      if (active) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    var p = r.name === "person" ? pages.person(r.arg) : pages[r.name](r.params);
    Promise.resolve(p).then(function () {
      if (window.SterlingFX) window.SterlingFX.enhance(main);
      main.focus({ preventScroll: true }); window.scrollTo(0, 0);
    })
      .catch(function (e) { if (e.message !== "signed out") main.innerHTML = head("Something went wrong", esc(e.message)) + '<button class="button quiet" onclick="location.reload()">Reload the page</button>'; });
  }

  document.getElementById("sign-out").addEventListener("click", function () {
    api("/api/logout", {}).catch(function () {}).then(function () { location.href = "/login"; });
  });
  window.addEventListener("hashchange", renderRoute);

  api("/api/me").then(function (u) {
    me = u;
    document.getElementById("who-name").textContent = u.display_name;
    document.getElementById("who-role").textContent = u.role === "approver" ? "Approver: can approve drafts" : "Viewer: can read and draft";
    renderRoute();
  }).catch(function () {});
})();
