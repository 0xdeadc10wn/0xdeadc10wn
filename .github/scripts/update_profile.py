#!/usr/bin/env python3
"""Build self-hosted GitHub profile telemetry (JSON + animated SVG).

Only public account data is requested. No third-party statistics host is used.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

API_URL = "https://api.github.com/graphql"
USERNAME = os.environ.get("GITHUB_USERNAME", "0xdeadc10wn")
TOKEN = os.environ.get("GITHUB_TOKEN")
JSON_OUTPUT = Path("assets/github-activity.json")
SVG_OUTPUT = Path("assets/live-dashboard.svg")

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    followers { totalCount }
    repositories(
      first: 100
      ownerAffiliations: [OWNER]
      privacy: PUBLIC
      isFork: false
      orderBy: { field: UPDATED_AT, direction: DESC }
    ) {
      totalCount
      nodes {
        name
        url
        description
        pushedAt
        updatedAt
        stargazerCount
        forkCount
        primaryLanguage { name color }
        languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      totalIssueContributions
      totalPullRequestContributions
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date contributionLevel } }
      }
    }
  }
}
"""


def github_user() -> dict:
    if not TOKEN:
        raise RuntimeError("GITHUB_TOKEN is missing.")
    now = dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(days=365)
    variables = {
        "login": USERNAME,
        "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "to": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    payload = json.dumps({"query": QUERY, "variables": variables}).encode()
    request = urllib.request.Request(
        API_URL,
        data=payload,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "0xdeadc10wn-profile-telemetry",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API returned HTTP {exc.code}: {details}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach GitHub API: {exc}") from exc

    if result.get("errors"):
        messages = "; ".join(item.get("message", "GraphQL error") for item in result["errors"])
        raise RuntimeError(f"GitHub GraphQL error: {messages}")
    user = (result.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user {USERNAME!r} was not returned.")
    return user


def build_data(user: dict) -> dict:
    collection = user["contributionsCollection"]
    calendar = collection["contributionCalendar"]
    repo_connection = user["repositories"]
    repos = repo_connection.get("nodes") or []

    daily = []
    monthly_counts: dict[str, int] = defaultdict(int)
    for week in calendar.get("weeks", []):
        for day in week.get("contributionDays", []):
            date = dt.date.fromisoformat(day["date"])
            count = day.get("contributionCount", 0)
            daily.append({
                "date": date.isoformat(),
                "count": count,
                "level": day.get("contributionLevel", "NONE"),
                "month": date.strftime("%Y-%m"),
            })
            monthly_counts[date.strftime("%Y-%m")] += count
    daily.sort(key=lambda item: item["date"])

    monthly = [
        {"month": month, "label": dt.datetime.strptime(month, "%Y-%m").strftime("%b %Y"), "count": count}
        for month, count in sorted(monthly_counts.items())
    ]

    language_bytes: dict[str, int] = defaultdict(int)
    language_colors: dict[str, str] = {}
    for repo in repos:
        for edge in (repo.get("languages") or {}).get("edges", []):
            node = edge["node"]
            name = node["name"]
            language_bytes[name] += edge.get("size", 0)
            language_colors[name] = node.get("color") or "#7186a8"

    language_total = sum(language_bytes.values())
    languages = [
        {
            "name": name,
            "bytes": size,
            "share": round((size / language_total) * 100, 2) if language_total else 0,
            "color": language_colors.get(name, "#7186a8"),
        }
        for name, size in sorted(language_bytes.items(), key=lambda item: item[1], reverse=True)[:8]
    ]

    repo_items = []
    for repo in repos:
        primary = repo.get("primaryLanguage") or {}
        repo_items.append({
            "name": repo["name"],
            "url": repo["url"],
            "description": repo.get("description") or "No repository description.",
            "pushedAt": repo.get("pushedAt"),
            "updatedAt": repo.get("updatedAt"),
            "stars": repo.get("stargazerCount", 0),
            "forks": repo.get("forkCount", 0),
            "language": primary.get("name") or "Other",
            "languageColor": primary.get("color") or "#7186a8",
        })
    repo_items.sort(key=lambda item: item.get("pushedAt") or "", reverse=True)

    return {
        "meta": {
            "username": USERNAME,
            "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "periodDays": 365,
            "scope": "Public contributions; language data from up to 100 most recently updated public, non-fork repositories owned by this account.",
            "repositorySampleSize": len(repos),
        },
        "summary": {
            "contributions": calendar.get("totalContributions", 0),
            "commits": collection.get("totalCommitContributions", 0),
            "pullRequests": collection.get("totalPullRequestContributions", 0),
            "issues": collection.get("totalIssueContributions", 0),
            "reviews": collection.get("totalPullRequestReviewContributions", 0),
            "publicRepositories": repo_connection.get("totalCount", 0),
            "followers": user.get("followers", {}).get("totalCount", 0),
        },
        "daily": daily,
        "monthly": monthly,
        "languages": languages,
        "repositories": repo_items[:30],
    }


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def svg_text(x: float, y: float, value: object, size: int = 12,
             fill: str = "#dceaff", weight: str = "normal",
             anchor: str = "start", spacing: float = 0) -> str:
    return (
        f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}" letter-spacing="{spacing}" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">'
        f'{esc(value)}</text>'
    )


def dashboard_svg(data: dict) -> str:
    summary = data["summary"]
    monthly = data["monthly"]
    languages = data["languages"]
    daily = data["daily"]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="650" viewBox="0 0 1200 650" role="img" aria-labelledby="title desc">',
        '<title id="title">Live GitHub activity dashboard for 0xdeadc10wn</title>',
        '<desc id="desc">Public contribution statistics, a monthly activity trend, contribution heatmap, language breakdown and current public repository metrics.</desc>',
        '<defs>',
        '<linearGradient id="accent" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#42b8ff"/><stop offset=".55" stop-color="#718cff"/><stop offset="1" stop-color="#bb7cff"/></linearGradient>',
        '<linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#42aaff" stop-opacity=".28"/><stop offset="1" stop-color="#42aaff" stop-opacity="0"/></linearGradient>',
        '<pattern id="grid" width="22" height="22" patternUnits="userSpaceOnUse"><path d="M22 0H0V22" fill="none" stroke="#45638c" stroke-opacity=".11"/></pattern>',
        '<filter id="glow"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>',
        '</defs>',
        '<rect width="1200" height="650" rx="15" fill="#060b18" stroke="#294775"/>',
        '<rect width="1200" height="650" rx="15" fill="url(#grid)"/>',
        '<path d="M0 95H1200" stroke="#203b64"/>',
        '<rect x="0" y="0" width="1200" height="3" fill="url(#accent)"/>',
        '<rect x="0" y="50" width="3" height="590" fill="url(#accent)" opacity=".65"/>',
        '<rect x="-220" y="0" width="180" height="650" fill="#55aaff" opacity=".035">',
        '<animate attributeName="x" values="-220;1240" dur="11s" repeatCount="indefinite"/>',
        '</rect>',
        svg_text(30, 34, "GITHUB / ACTIVITY TELEMETRY", 17, "#e4efff", "bold", spacing=1.4),
        svg_text(1170, 32, f"{USERNAME}  /  PUBLIC DATA", 10, "#80beff", anchor="end", spacing=1.3),
        '<circle cx="31" cy="68" r="4" fill="#59d6b1" filter="url(#glow)"><animate attributeName="opacity" values=".35;1;.35" dur="2.4s" repeatCount="indefinite"/></circle>',
        svg_text(44, 72, "SYNCED FROM GITHUB GRAPHQL", 9, "#83a0ca", spacing=1.1),
        svg_text(1170, 72, f"UPDATED {data['meta']['generatedAt'][:16].replace('T', ' ')} UTC", 9, "#6984ad", anchor="end", spacing=.8),
    ]

    cards = [
        ("CONTRIBUTIONS / 365D", summary["contributions"]),
        ("COMMITS / 365D", summary["commits"]),
        ("PUBLIC REPOSITORIES", summary["publicRepositories"]),
        ("FOLLOWERS", summary["followers"]),
    ]
    x_positions = [30, 318, 606, 894]
    widths = [270, 270, 270, 276]
    for idx, ((label, value), x, width) in enumerate(zip(cards, x_positions, widths)):
        parts.extend([
            f'<rect x="{x}" y="110" width="{width}" height="82" rx="9" fill="#0b1730" stroke="#294a79"/>',
            f'<rect x="{x}" y="110" width="{width}" height="2" rx="1" fill="url(#accent)" opacity=".65"/>',
            svg_text(x + 18, 136, label, 9, "#84a1cd", spacing=1),
            svg_text(x + 18, 172, f"{value:,}", 25, "#e6f1ff", "bold"),
            f'<circle cx="{x + width - 20}" cy="132" r="3" fill="#6abfff"><animate attributeName="r" values="2.5;4;2.5" dur="{2.1 + idx * .3}s" repeatCount="indefinite"/></circle>',
        ])

    # Monthly activity graph
    parts.extend([
        '<rect x="30" y="210" width="730" height="260" rx="10" fill="#09152a" stroke="#294a79"/>',
        svg_text(52, 240, "ACTIVITY TREND", 10, "#8ba8d2", spacing=1.3),
        svg_text(738, 240, "MONTHLY CONTRIBUTIONS", 9, "#617fac", anchor="end", spacing=.8),
    ])
    plot_x, plot_y, plot_w, plot_h = 64, 270, 660, 148
    for gridline in range(4):
        y = plot_y + gridline * (plot_h / 3)
        parts.append(f'<path d="M{plot_x} {y:.1f}H{plot_x + plot_w}" stroke="#1c3356" stroke-dasharray="3 7"/>')
    values = [entry["count"] for entry in monthly[-12:]]
    labels = [entry["label"][:3] for entry in monthly[-12:]]
    if values:
        max_value = max(values) or 1
        points = []
        for index, value in enumerate(values):
            x = plot_x + (index * plot_w / max(1, len(values) - 1))
            y = plot_y + plot_h - ((value / max_value) * (plot_h - 12))
            points.append((x, y, value))
        point_str = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in points)
        area_path = f"M{points[0][0]:.1f},{plot_y + plot_h} L" + " L".join(f"{x:.1f},{y:.1f}" for x,y,_ in points) + f" L{points[-1][0]:.1f},{plot_y + plot_h} Z"
        parts.append(f'<path d="{area_path}" fill="url(#area)"/>')
        parts.append(f'<polyline points="{point_str}" fill="none" stroke="url(#accent)" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1100" stroke-dashoffset="1100"><animate attributeName="stroke-dashoffset" from="1100" to="0" dur="2.2s" fill="freeze"/></polyline>')
        for index, (x, y, value) in enumerate(points):
            parts.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="#b6dfff" stroke="#4baeff" stroke-width="2" filter="url(#glow)">'
                f'<title>{esc(labels[index])}: {value} contributions</title>'
                f'<animate attributeName="r" values="3.8;5;3.8" dur="{2 + (index % 4) * .25}s" repeatCount="indefinite"/>'
                f'</circle>'
            )
            parts.append(svg_text(x, 445, labels[index], 8, "#718bb4", anchor="middle"))
    else:
        parts.append(svg_text(394, 340, "Contribution trend will appear after the first sync.", 12, "#8ba4c9", anchor="middle"))

    # Language mix
    parts.extend([
        '<rect x="780" y="210" width="390" height="260" rx="10" fill="#09152a" stroke="#294a79"/>',
        svg_text(802, 240, "LANGUAGE MIX", 10, "#8ba8d2", spacing=1.3),
        svg_text(1148, 240, "PUBLIC REPOS", 9, "#617fac", anchor="end", spacing=.8),
    ])
    colors = ["#4ab7ff", "#7b8cff", "#b27cff", "#52d4db", "#83a8e8", "#5c7cae", "#a0b8dc", "#6b91c9"]
    for index, lang in enumerate(languages[:7]):
        y = 280 + index * 25
        color = lang.get("color") or colors[index % len(colors)]
        parts.append(f'<circle cx="809" cy="{y - 4}" r="4" fill="{esc(color)}"/>')
        parts.append(svg_text(823, y, lang["name"], 10, "#c9d9f1"))
        parts.append(svg_text(1148, y, f"{lang['share']:.1f}%", 10, "#8ba5cc", anchor="end"))
        parts.append(f'<rect x="823" y="{y + 6}" width="325" height="4" rx="2" fill="#172944"/>')
        parts.append(f'<rect x="823" y="{y + 6}" width="{325 * lang["share"] / 100:.1f}" height="4" rx="2" fill="{esc(color)}"/>')
    if not languages:
        parts.append(svg_text(802, 300, "Language data unavailable.", 12, "#8ba4c9"))

    # Compact contribution heatmap
    parts.extend([
        '<rect x="30" y="490" width="1140" height="130" rx="10" fill="#09152a" stroke="#294a79"/>',
        svg_text(52, 518, "CONTRIBUTION MAP", 10, "#8ba8d2", spacing=1.3),
        svg_text(1148, 518, "DAILY CONTRIBUTIONS · 365 DAYS", 9, "#617fac", anchor="end", spacing=.8),
    ])
    palette = {"NONE": "#12203a", "FIRST_QUARTILE": "#204a79", "SECOND_QUARTILE": "#286eaa", "THIRD_QUARTILE": "#3799d6", "FOURTH_QUARTILE": "#8bd4ff"}
    heatmap_days = daily[-365:]
    start_x, start_y, cell, gap = 53, 540, 12, 4
    first_date = dt.date.fromisoformat(heatmap_days[0]["date"]) if heatmap_days else None
    if first_date:
        # Align columns to calendar weeks; Sunday is the first row.
        base_sunday = first_date - dt.timedelta(days=(first_date.weekday() + 1) % 7)
        for day in heatmap_days:
            date = dt.date.fromisoformat(day["date"])
            offset = (date - base_sunday).days
            col, row = divmod(offset, 7)
            level = day.get("level", "NONE")
            x = start_x + col * (cell + gap)
            y = start_y + row * (cell + gap)
            if x + cell <= 1148:
                parts.append(
                    f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{palette.get(level, "#286eaa")}" stroke="#1a3456" stroke-width=".4">'
                    f'<title>{esc(day["date"])}: {day["count"]} contributions</title>'
                    f'<animate attributeName="opacity" values=".72;1;.72" dur="{3 + (col % 5) * .3}s" begin="{(col % 7) * .12}s" repeatCount="indefinite"/>'
                    f'</rect>'
                )
    parts.extend([
        '<rect x="30" y="638" width="1140" height="2" fill="url(#accent)" opacity=".75"/>',
        '</svg>',
    ])
    return "\n".join(parts)


def main() -> int:
    try:
        user = github_user()
        data = build_data(user)
        JSON_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        JSON_OUTPUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        SVG_OUTPUT.write_text(dashboard_svg(data), encoding="utf-8")
        print(f"Updated {JSON_OUTPUT} and {SVG_OUTPUT} for {USERNAME}.")
        return 0
    except Exception as exc:
        print(f"Profile telemetry update failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
