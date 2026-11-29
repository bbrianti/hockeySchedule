import csv
from datetime import date, datetime, timedelta, timezone
import html
import json
import os
import urllib.parse
import urllib.request
from typing import Any

BASE_URL = "https://pub-api.play.spordle.com/api/sp"
TEAM_ID = 185735
OFFICE_ID = 5922
TEAM_NAME = "BARONS PIERREFONDS"


def _build_headers() -> dict[str, str]:
    api_key = os.environ.get("SPORDLE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Missing SPORDLE_API_KEY environment variable. "
            "Set it locally or add it as a GitHub Actions secret."
        )
    return {
        "accept": "application/json, text/plain, */*",
        "accept-language": "fr;en",
        "authorization": f"API-Key {api_key}",
        "cache-control": "no-cache",
        "origin": "https://page.spordle.com",
        "pragma": "no-cache",
        "referer": "https://page.spordle.com/",
        "user-agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/155.0.0.0 Safari/537.36"
        ),
        "x-page-type": "ASSOCIATION",
    }


def get_json(endpoint: str, filter_obj: dict[str, Any]) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode(
        {"filter": json.dumps(filter_obj, separators=(",", ":"))}
    )
    url = f"{BASE_URL}/{endpoint}?{query}"
    req = urllib.request.Request(url, headers=_build_headers(), method="GET")

    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return payload["data"]
    return []


def fetch_games(team_id: int, start_date: str, end_date: str) -> list[dict[str, Any]]:
    filter_obj = {
        "order": ["startTime ASC", "number ASC"],
        "where": {
            "and": [
                {"date": {"between": [start_date, end_date]}},
                {"or": [{"awayTeamId": team_id}, {"homeTeamId": team_id}]},
            ]
        },
        "include": [
            "surface",
            "office",
            "category",
            "awayTeam",
            "homeTeam",
        ],
    }
    return get_json("games", filter_obj)


def fetch_practices(
    team_id: int, office_id: int, start_date: str, end_date: str
) -> list[dict[str, Any]]:
    filter_obj = {
        "where": {
            "date": {"between": [start_date, end_date]},
            "venue": {"neq": None},
            "or": [
                {"officeId": {"inq": [office_id]}},
                {"secondaryOfficeId": office_id},
            ],
            "teams": {"id": team_id},
        },
        "fields": {"recurrence": False},
        "include": ["practiceType", "surface", "teams"],
    }
    return get_json("practices", filter_obj)


def _extract_venue(surface: dict[str, Any]) -> tuple[str, str]:
    venue_obj = surface.get("venue") if isinstance(surface.get("venue"), dict) else {}
    venue_name = (venue_obj.get("name") or "").strip()
    address_parts = [
        (venue_obj.get("address") or "").strip(),
        (venue_obj.get("city") or "").strip(" ,"),
    ]
    venue_address = ", ".join(p for p in address_parts if p)
    return venue_name, venue_address


def normalize_schedule(
    games: list[dict[str, Any]],
    practices: list[dict[str, Any]],
    team_id: int = TEAM_ID,
    upcoming_only: bool = True,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    now_utc = datetime.now(timezone.utc)

    for g in games:
        home_team = g.get("homeTeam") or {}
        away_team = g.get("awayTeam") or {}
        surface = g.get("surface") or {}
        category = g.get("category") or {}
        venue_name, venue_address = _extract_venue(surface)

        items.append(
            {
                "kind": "game",
                "id": g.get("id"),
                "number": g.get("number") or "",
                "date": g.get("date") or "",
                "startTime": g.get("startTime") or "",
                "endTime": g.get("endTime") or "",
                "timezone": g.get("timezone") or "America/Toronto",
                "subtype": category.get("name") or "",
                "title": f"{away_team.get('name', g.get('awayTeamId'))} @ {home_team.get('name', g.get('homeTeamId'))}",
                "isHome": g.get("homeTeamId") == team_id,
                "venue": venue_name,
                "venueAddress": venue_address,
                "surface": surface.get("name") or "",
                "notes": (g.get("comments") or "").strip(),
            }
        )

    for p in practices:
        surface = p.get("surface") or {}
        practice_type = p.get("practiceType") or {}
        venue_name, venue_address = _extract_venue(surface)

        items.append(
            {
                "kind": "practice",
                "id": p.get("id"),
                "number": "",
                "date": p.get("date") or "",
                "startTime": p.get("startTime") or "",
                "endTime": p.get("endTime") or "",
                "timezone": p.get("timezone") or "America/Toronto",
                "subtype": practice_type.get("name") or "",
                "title": p.get("name") or practice_type.get("name") or "Practice",
                "isHome": True,
                "venue": venue_name,
                "venueAddress": venue_address,
                "surface": surface.get("name") or "",
                "notes": (p.get("comments") or "").strip(),
            }
        )

    if upcoming_only:
        filtered: list[dict[str, Any]] = []
        for item in items:
            end_str = item.get("endTime") or item.get("startTime")
            if end_str:
                try:
                    end_dt = datetime.fromisoformat(end_str.replace("Z", "+00:00"))
                    if end_dt < now_utc:
                        continue
                except ValueError:
                    pass
            filtered.append(item)
        items = filtered

    items.sort(
        key=lambda x: (
            str(x.get("startTime") or x.get("date") or ""),
            str(x.get("kind") or ""),
        )
    )
    return items


def render_html(items: list[dict[str, Any]], team_name: str, updated_at: str) -> str:
    data_json = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    safe_team = html.escape(team_name)
    safe_updated = html.escape(updated_at)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{safe_team} — Upcoming Schedule</title>
  <style>
    :root {{
      --bg: #f4f6f9;
      --surface: #ffffff;
      --text: #111827;
      --muted: #6b7280;
      --border: #e5e7eb;
      --navy: #0f172a;
      --game-bg: #dbeafe;
      --game-fg: #1d4ed8;
      --practice-bg: #d1fae5;
      --practice-fg: #047857;
      --home-bg: #fef3c7;
      --home-fg: #b45309;
      --away-bg: #f3f4f6;
      --away-fg: #374151;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    header {{
      background: var(--navy);
      color: #fff;
      padding: 1.75rem 1rem;
    }}
    .container {{
      max-width: 860px;
      margin: 0 auto;
      padding: 0 1rem;
    }}
    header h1 {{
      margin: 0 0 0.25rem;
      font-size: 1.5rem;
      font-weight: 700;
      letter-spacing: 0.02em;
    }}
    header p {{
      margin: 0;
      color: #cbd5e1;
      font-size: 0.9rem;
    }}
    main {{
      padding: 1.5rem 0 3rem;
    }}
    .next-up {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-left: 4px solid #2563eb;
      border-radius: 10px;
      padding: 1rem 1.25rem;
      margin-bottom: 1.25rem;
      box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
    }}
    .next-up-label {{
      font-size: 0.75rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: #2563eb;
      margin-bottom: 0.35rem;
    }}
    .controls {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 1.25rem;
    }}
    .tabs {{
      display: inline-flex;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 0.2rem;
      gap: 0.2rem;
    }}
    .tab {{
      border: none;
      background: transparent;
      padding: 0.45rem 0.9rem;
      border-radius: 6px;
      font-size: 0.9rem;
      font-weight: 500;
      color: var(--muted);
      cursor: pointer;
    }}
    .tab.active {{
      background: var(--navy);
      color: #fff;
    }}
    .search {{
      flex: 1 1 220px;
      max-width: 300px;
      padding: 0.5rem 0.75rem;
      border: 1px solid var(--border);
      border-radius: 8px;
      font-size: 0.9rem;
      background: var(--surface);
    }}
    .list {{
      display: flex;
      flex-direction: column;
      gap: 0.75rem;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 1rem 1.25rem;
      display: grid;
      grid-template-columns: 140px 1fr;
      gap: 1rem;
      align-items: start;
      box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
    }}
    .when {{
      border-right: 1px solid var(--border);
      padding-right: 1rem;
    }}
    .date-main {{
      font-weight: 700;
      font-size: 0.95rem;
    }}
    .time-range {{
      color: var(--muted);
      font-size: 0.85rem;
      margin-top: 0.15rem;
    }}
    .badges {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.4rem;
      margin-bottom: 0.4rem;
    }}
    .badge {{
      display: inline-block;
      font-size: 0.75rem;
      font-weight: 600;
      padding: 0.15rem 0.55rem;
      border-radius: 999px;
    }}
    .badge-game {{ background: var(--game-bg); color: var(--game-fg); }}
    .badge-practice {{ background: var(--practice-bg); color: var(--practice-fg); }}
    .badge-home {{ background: var(--home-bg); color: var(--home-fg); }}
    .badge-away {{ background: var(--away-bg); color: var(--away-fg); }}
    .badge-sub {{ background: #f3f4f6; color: #4b5563; }}
    .title {{
      font-size: 1.05rem;
      font-weight: 600;
      margin: 0 0 0.3rem;
    }}
    .location {{
      font-size: 0.9rem;
      color: #374151;
    }}
    .notes {{
      font-size: 0.85rem;
      color: var(--muted);
      margin-top: 0.35rem;
    }}
    .empty {{
      text-align: center;
      padding: 2.5rem 1rem;
      color: var(--muted);
      background: var(--surface);
      border: 1px dashed var(--border);
      border-radius: 10px;
    }}
    @media (max-width: 600px) {{
      .card {{
        grid-template-columns: 1fr;
        gap: 0.5rem;
      }}
      .when {{
        border-right: none;
        border-bottom: 1px solid var(--border);
        padding-right: 0;
        padding-bottom: 0.5rem;
        display: flex;
        justify-content: space-between;
        align-items: baseline;
      }}
      .search {{ max-width: 100%; }}
    }}
  </style>
</head>
<body>
  <header>
    <div class="container">
      <h1>{safe_team}</h1>
      <p>Upcoming Games &amp; Practices &middot; Updated {safe_updated} &middot; <a href="schedule.ics" style="color:#93c5fd;">Subscribe (.ics)</a></p>
    </div>
  </header>

  <main class="container">
    <div id="next-up"></div>

    <div class="controls">
      <div class="tabs" role="tablist">
        <button class="tab active" data-filter="all">All (<span id="count-all">0</span>)</button>
        <button class="tab" data-filter="game">Games (<span id="count-game">0</span>)</button>
        <button class="tab" data-filter="practice">Practices (<span id="count-practice">0</span>)</button>
      </div>
      <input id="search" class="search" type="search" placeholder="Filter by team, arena, or notes...">
    </div>

    <div id="schedule-list" class="list"></div>
  </main>

  <script>
    const SCHEDULE = {data_json};

    function formatDate(iso, tz) {{
      if (!iso) return "";
      const d = new Date(iso);
      return new Intl.DateTimeFormat("en-US", {{
        weekday: "short",
        month: "short",
        day: "numeric",
        timeZone: tz || "America/Toronto"
      }}).format(d);
    }}

    function formatTime(iso, tz) {{
      if (!iso) return "";
      const d = new Date(iso);
      return new Intl.DateTimeFormat("en-US", {{
        hour: "numeric",
        minute: "2-digit",
        timeZone: tz || "America/Toronto"
      }}).format(d);
    }}

    function escapeHtml(str) {{
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }}

    function renderCard(item) {{
      const tz = item.timezone || "America/Toronto";
      const dateStr = formatDate(item.startTime, tz) || item.date;
      const startStr = formatTime(item.startTime, tz);
      const endStr = formatTime(item.endTime, tz);
      const timeRange = startStr && endStr ? `${{startStr}} – ${{endStr}}` : startStr;

      const kindBadge = item.kind === "game"
        ? `<span class="badge badge-game">Game${{item.number ? " #" + escapeHtml(item.number) : ""}}</span>`
        : `<span class="badge badge-practice">Practice</span>`;

      const homeAwayBadge = item.kind === "game"
        ? (item.isHome
            ? `<span class="badge badge-home">Home</span>`
            : `<span class="badge badge-away">Away</span>`)
        : "";

      const subBadge = item.subtype
        ? `<span class="badge badge-sub">${{escapeHtml(item.subtype)}}</span>`
        : "";

      const locParts = [item.venue, item.surface].filter(Boolean).map(escapeHtml);
      const locHtml = locParts.length ? `<div class="location">${{locParts.join(" &middot; ")}}</div>` : "";
      const addrHtml = item.venueAddress
        ? `<div class="notes">${{escapeHtml(item.venueAddress)}}</div>`
        : "";
      const notesHtml = item.notes && item.notes !== item.title
        ? `<div class="notes">${{escapeHtml(item.notes)}}</div>`
        : "";

      return `
        <article class="card">
          <div class="when">
            <div class="date-main">${{escapeHtml(dateStr)}}</div>
            <div class="time-range">${{escapeHtml(timeRange)}}</div>
          </div>
          <div>
            <div class="badges">${{kindBadge}}${{homeAwayBadge}}${{subBadge}}</div>
            <h2 class="title">${{escapeHtml(item.title)}}</h2>
            ${{locHtml}}
            ${{addrHtml}}
            ${{notesHtml}}
          </div>
        </article>
      `;
    }}

    const nextUpEl = document.getElementById("next-up");
    if (SCHEDULE.length > 0) {{
      const first = SCHEDULE[0];
      const tz = first.timezone || "America/Toronto";
      const when = `${{formatDate(first.startTime, tz)}} at ${{formatTime(first.startTime, tz)}}`;
      const where = [first.venue, first.surface].filter(Boolean).join(" · ");
      nextUpEl.innerHTML = `
        <div class="next-up">
          <div class="next-up-label">Next Up</div>
          <div class="title">${{escapeHtml(first.title)}}</div>
          <div class="location">${{escapeHtml(when)}}${{where ? " &middot; " + escapeHtml(where) : ""}}</div>
        </div>
      `;
    }}

    document.getElementById("count-all").textContent = SCHEDULE.length;
    document.getElementById("count-game").textContent = SCHEDULE.filter(i => i.kind === "game").length;
    document.getElementById("count-practice").textContent = SCHEDULE.filter(i => i.kind === "practice").length;

    let activeFilter = "all";
    const listEl = document.getElementById("schedule-list");
    const searchEl = document.getElementById("search");

    function renderList() {{
      const q = searchEl.value.trim().toLowerCase();
      const filtered = SCHEDULE.filter(item => {{
        if (activeFilter !== "all" && item.kind !== activeFilter) return false;
        if (!q) return true;
        const haystack = [
          item.title, item.venue, item.surface, item.subtype, item.notes, item.number
        ].join(" ").toLowerCase();
        return haystack.includes(q);
      }});

      listEl.innerHTML = filtered.length
        ? filtered.map(renderCard).join("")
        : `<div class="empty">No upcoming events match your filter.</div>`;
    }}

    document.querySelectorAll(".tab").forEach(btn => {{
      btn.addEventListener("click", () => {{
        document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        activeFilter = btn.dataset.filter;
        renderList();
      }});
    }});

    searchEl.addEventListener("input", renderList);
    renderList();
  </script>
</body>
</html>
"""


def _ics_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _ics_fold(line: str, limit: int = 75) -> str:
    """Fold an iCalendar line to <= 75 UTF-8 octets per RFC 5545."""
    raw = line.encode("utf-8")
    if len(raw) <= limit:
        return line
    chunks: list[str] = []
    start = 0
    max_bytes = limit
    while start < len(line):
        end = start
        byte_count = 0
        while end < len(line):
            ch_bytes = len(line[end].encode("utf-8"))
            if byte_count + ch_bytes > max_bytes:
                break
            byte_count += ch_bytes
            end += 1
        chunks.append(line[start:end])
        start = end
        max_bytes = limit - 1  # account for leading space on continuation lines
    return "\r\n ".join(chunks)


def _format_ics_utc(iso_str: str) -> str:
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(timezone.utc)
    return dt.strftime("%Y%m%dT%H%M%SZ")


def render_ics(items: list[dict[str, Any]], team_name: str) -> str:
    """Render normalized schedule items as an RFC 5545 iCalendar (.ics) feed."""
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//HockeySchedule//Spordle//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(team_name)}",
        "X-WR-TIMEZONE:America/Toronto",
        "REFRESH-INTERVAL;VALUE=DURATION:PT6H",
        "X-PUBLISHED-TTL:PT6H",
    ]

    for item in items:
        start_iso = item.get("startTime")
        end_iso = item.get("endTime") or start_iso
        if not start_iso:
            continue

        kind = item.get("kind") or "event"
        uid = f"spordle-{kind}-{item.get('id')}@hockeyschedule"
        summary_prefix = "Game: " if kind == "game" else "Practice: "
        summary = f"{summary_prefix}{item.get('title') or ''}"

        loc_parts = [item.get("venue"), item.get("surface"), item.get("venueAddress")]
        location = ", ".join(p for p in loc_parts if p)

        desc_parts = []
        if item.get("number"):
            desc_parts.append(f"Game #{item['number']}")
        if item.get("subtype"):
            desc_parts.append(item["subtype"])
        if item.get("surface"):
            desc_parts.append(f"Surface: {item['surface']}")
        if item.get("notes") and item.get("notes") != item.get("title"):
            desc_parts.append(item["notes"])

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{dtstamp}",
                f"DTSTART:{_format_ics_utc(start_iso)}",
                f"DTEND:{_format_ics_utc(end_iso)}",
                f"SUMMARY:{_ics_escape(summary)}",
            ]
        )
        if location:
            lines.append(f"LOCATION:{_ics_escape(location)}")
        if desc_parts:
            lines.append(f"DESCRIPTION:{_ics_escape(' | '.join(desc_parts))}")
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(line) for line in lines) + "\r\n"


def save_outputs(
    games: list[dict[str, Any]],
    practices: list[dict[str, Any]],
    combined: list[dict[str, Any]],
) -> None:
    with open("spordle_raw.json", "w", encoding="utf-8") as f:
        json.dump({"games": games, "practices": practices}, f, indent=2, ensure_ascii=False)

    fieldnames = [
        "kind",
        "id",
        "number",
        "date",
        "startTime",
        "endTime",
        "timezone",
        "subtype",
        "title",
        "isHome",
        "venue",
        "venueAddress",
        "surface",
        "notes",
    ]
    with open("spordle_schedule.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(combined)

    updated_at = datetime.now().strftime("%Y-%m-%d %I:%M %p")
    page_html = render_html(combined, TEAM_NAME, updated_at)
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(page_html)

    ics_content = render_ics(combined, TEAM_NAME)
    with open("schedule.ics", "w", encoding="utf-8", newline="") as f:
        f.write(ics_content)


if __name__ == "__main__":
    today = date.today()
    start_date = today.isoformat()
    end_date = (today + timedelta(days=150)).isoformat()

    games = fetch_games(TEAM_ID, start_date, end_date)
    practices = fetch_practices(TEAM_ID, OFFICE_ID, start_date, end_date)
    combined = normalize_schedule(games, practices, TEAM_ID, upcoming_only=True)

    save_outputs(games, practices, combined)
    print(
        f"Fetched {len(games)} games and {len(practices)} practices "
        f"({len(combined)} upcoming) -> index.html, schedule.ics, spordle_raw.json & spordle_schedule.csv"
    )
