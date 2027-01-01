#!/usr/bin/env python3
"""Generate a dark, self-hosted GitHub profile activity dashboard.

Uses only Python's standard library. The workflow supplies GITHUB_TOKEN and
GITHUB_USERNAME; no third-party statistics service is required.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API_URL = "https://api.github.com/graphql"
USERNAME = os.environ.get("GITHUB_USERNAME", "0xdeadc10wn")
TOKEN = os.environ.get("GITHUB_TOKEN")
OUTPUT = Path("assets/live-dashboard.svg")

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
        languages(first: 10, orderBy: { field: SIZE, direction: DESC }) {
          edges { size node { name } }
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
        weeks {
          contributionDays { contributionCount date }
        }
      }
    }
  }
}
"""


def request_github_stats() -> dict:
    if not TOKEN:
        raise RuntimeError("GITHUB_TOKEN is missing.")
    now = dt.datetime.now(dt.timezone.utc)
    start = now - dt.timedelta(days=365)
    variables = {
        "login": USERNAME,
        "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "to": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    body = json.dumps({"query": QUERY, "variables": variables}).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "profile-telemetry-generator",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach GitHub API: {exc}") from exc

    if payload.get("errors"):
        messages = "; ".join(item.get("message", "GraphQL error") for item in payload["errors"])
        raise RuntimeError(f"GitHub GraphQL error: {messages}")
    user = (payload.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user {USERNAME!r} was not returned.")
    return user


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def text(x: float, y: float, value: object, size: int = 12,
         fill: str = "#dceaff", weight: str = "normal",
         anchor: str = "start", spacing: float = 0) -> str:
    return (
        f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}" '
        f'letter-spacing="{spacing}" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">'
        f'{esc(value)}</text>'
    )


def rect(x: float, y: float, width: float, height: float,
         fill: str = "#0b162b", stroke: str = "#2a4b79",
         radius: int = 8) -> str:
    return (
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" '
        f'rx="{radius}" fill="{fill}" stroke="{stroke}"/>'
    )


def count(value: int) -> str:
    return f"{value:,}"


def build_dashboard(user: dict) -> str:
    collection = user["contributionsCollection"]
    calendar = collection["contributionCalendar"]
    repositories = user["repositories"]
    repo_nodes = repositories.get("nodes") or []

    totals = {
        "contributions": calendar.get("totalContributions", 0),
        "commits": collection.get("totalCommitContributions", 0),
        "repos": repositories.get("totalCount", 0),
        "followers": user.get("followers", {}).get("totalCount", 0),
        "pull_requests": collection.get("totalPullRequestContributions", 0),
        "issues": collection.get("totalIssueContributions", 0),
        "reviews": collection.get("totalPullRequestReviewContributions", 0),
    }

    language_bytes: dict[str, int] = {}
    for repo in repo_nodes:
        for edge in (repo.get("languages") or {}).get("edges", []):
            language = edge["node"]["name"]
            language_bytes[language] = language_bytes.get(language, 0) + edge.get("size", 0)
    language_total = sum(language_bytes.values())
    languages = sorted(language_bytes.items(), key=lambda item: item[1], reverse=True)[:5]

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="480" viewBox="0 0 1200 480" role="img" aria-labelledby="title desc">',
        '<title id="title">Live GitHub activity dashboard for 0xdeadc10wn</title>',
        '<desc id="desc">Public GitHub contributions, commit count, public repository count, followers, contribution calendar and language breakdown for the rolling 365-day period.</desc>',
        '<defs><linearGradient id="accent" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#48b2ff"/><stop offset="1" stop-color="#a580ff"/></linearGradient><pattern id="grid" width="22" height="22" patternUnits="userSpaceOnUse"><path d="M22 0H0V22" fill="none" stroke="#45638c" stroke-opacity=".1"/></pattern></defs>',
        '<rect width="1200" height="480" rx="14" fill="#060b18" stroke="#294775"/>',
        '<rect width="1200" height="480" rx="14" fill="url(#grid)"/>',
        text(30, 35, "GITHUB / ACTIVITY MONITOR", 17, "#dceaff", "bold", spacing=1.4),
        text(1170, 34, f"{USERNAME} · PUBLIC DATA", 10, "#79bfff", anchor="end", spacing=1.2),
        '<path d="M30 48H1170" stroke="#294775"/>',
    ]

    cards = [
        ("CONTRIBUTIONS / 365 DAYS", totals["contributions"]),
        ("COMMITS / 365 DAYS", totals["commits"]),
        ("PUBLIC REPOSITORIES", totals["repos"]),
        ("FOLLOWERS", totals["followers"]),
    ]
    x_positions = [30, 318, 606, 894]
    widths = [270, 270, 270, 276]
    for (label, value), x, width in zip(cards, x_positions, widths):
        parts.append(rect(x, 66, width, 82))
        parts.append(text(x + 20, 91, label, 10, "#8aa5cf", spacing=1.1))
        parts.append(text(x + 20, 126, count(value), 25, "#e2efff", "bold"))

    # Contribution calendar
    parts.extend([
        rect(30, 166, 720, 202),
        text(52, 194, "CONTRIBUTION CALENDAR", 10, "#8aa5cf", spacing=1.2),
        text(728, 194, "ROLLING 365 DAYS", 9, "#617da9", anchor="end", spacing=1),
    ])
    day_labels = ["S", "M", "T", "W", "T", "F", "S"]
    for row, label in enumerate(day_labels):
        if row in (1, 3, 5):
            parts.append(text(52, 235 + row * 13, label, 8, "#627da7"))
    palette = ["#111c32", "#17365c", "#1e5689", "#287dbb", "#61baff"]
    weeks = calendar.get("weeks") or []
    cell = 8
    gap = 3
    start_x = 76
    start_y = 218
    for week_index, week in enumerate(weeks[-53:]):
        for day in week.get("contributionDays", []):
            try:
                date = dt.date.fromisoformat(day["date"])
            except (KeyError, ValueError):
                continue
            row = (date.weekday() + 1) % 7  # Sunday-first calendar
            amount = day.get("contributionCount", 0)
            level = 0 if amount == 0 else 1 if amount <= 2 else 2 if amount <= 5 else 3 if amount <= 9 else 4
            x = start_x + week_index * (cell + gap)
            y = start_y + row * (cell + gap)
            parts.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{palette[level]}">'
                f'<title>{esc(date.isoformat())}: {amount} contributions</title></rect>'
            )
    if not weeks:
        parts.append(text(76, 260, "No contribution calendar data returned.", 12, "#94a9ca"))

    # Language breakdown from up to the 100 most recently updated public owned repositories.
    parts.extend([
        rect(768, 166, 402, 202),
        text(790, 194, "LANGUAGE MIX", 10, "#8aa5cf", spacing=1.2),
        text(1148, 194, "PUBLIC REPOS", 9, "#617da9", anchor="end", spacing=1),
    ])
    language_colors = ["#48b2ff", "#8d88ff", "#b27cff", "#54d4e7", "#779bd8"]
    if languages and language_total:
        for index, (name, size) in enumerate(languages):
            y = 229 + index * 27
            percentage = (size / language_total) * 100
            bar_width = 205
            parts.append(text(790, y, name, 10, "#dceaff"))
            parts.append(text(1148, y, f"{percentage:.1f}%", 10, "#9eb5d8", anchor="end"))
            parts.append(rect(790, y + 7, bar_width, 5, "#17243b", "#17243b", 3))
            fill_width = max(2, bar_width * percentage / 100)
            parts.append(f'<rect x="790" y="{y + 7}" width="{fill_width:.1f}" height="5" rx="3" fill="{language_colors[index]}"/>')
    else:
        parts.append(text(790, 250, "Language data not available yet.", 12, "#94a9ca"))
    parts.append(text(790, 343, "Calculated from up to 100 public owned repos.", 8, "#617da9"))

    # Additional contribution types
    parts.extend([
        rect(30, 386, 1140, 64),
        text(50, 411, "PULL REQUESTS", 9, "#7796c2", spacing=1),
        text(50, 435, count(totals["pull_requests"]), 18, "#e2efff", "bold"),
        text(330, 411, "ISSUES", 9, "#7796c2", spacing=1),
        text(330, 435, count(totals["issues"]), 18, "#e2efff", "bold"),
        text(610, 411, "CODE REVIEWS", 9, "#7796c2", spacing=1),
        text(610, 435, count(totals["reviews"]), 18, "#e2efff", "bold"),
        text(1150, 411, "DATA WINDOW", 9, "#7796c2", anchor="end", spacing=1),
        text(1150, 435, "ROLLING 365 DAYS", 11, "#a9c0e3", anchor="end"),
        text(30, 469, "PUBLIC CONTRIBUTIONS ONLY · LANGUAGE MIX FROM LATEST 100 PUBLIC OWNED REPOSITORIES", 8, "#617da9", spacing=.7),
        text(1170, 469, "AUTO-REFRESH TWICE DAILY · UTC", 8, "#617da9", anchor="end", spacing=.7),
        "</svg>",
    ])
    return "\n".join(parts)


def main() -> int:
    try:
        user = request_github_stats()
        svg = build_dashboard(user)
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(svg, encoding="utf-8")
        print(f"Updated {OUTPUT} for {USERNAME}.")
        return 0
    except Exception as exc:
        print(f"Profile statistics update failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
