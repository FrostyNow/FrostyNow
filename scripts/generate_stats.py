#!/usr/bin/env python3
"""Generate minimal light/dark GitHub stats SVG cards with a 12-month activity chart."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import urllib.request

USERNAME = os.environ.get("GH_USERNAME", "FrostyNow")
TOKEN = os.environ.get("STATS_TOKEN") or os.environ.get("GITHUB_TOKEN")
OUT_DIR = pathlib.Path(__file__).resolve().parent.parent / "assets"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    createdAt
    followers {
      totalCount
    }
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100) {
      totalCount
      nodes {
        stargazerCount
      }
    }
    pullRequests {
      totalCount
    }
    issues {
      totalCount
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
      totalCommitContributions
      restrictedContributionsCount
    }
  }
}
"""

THEMES = {
    "light": {
        "bg": "#ffffff",
        "border": "#d0d7de",
        "title": "#1f2328",
        "muted": "#656d76",
        "value": "#1f2328",
        "divider": "#e8ecef",
        "grid": "#eff2f5",
        "accent": "#0969da",
        "bar": "#9cc3f5",
        "bar_zero": "#eaeef2",
        "bar_peak": "#0969da",
    },
    "dark": {
        "bg": "#0d1117",
        "border": "#30363d",
        "title": "#e6edf3",
        "muted": "#8b949e",
        "value": "#e6edf3",
        "divider": "#21262d",
        "grid": "#1c2128",
        "accent": "#58a6ff",
        "bar": "#1f6feb",
        "bar_zero": "#21262d",
        "bar_peak": "#58a6ff",
    },
}

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def aggregate_last_12_months(weeks: list[dict]) -> list[tuple[str, int]]:
    """Aggregate daily contribution counts into the most recent 12 calendar months."""
    totals: dict[tuple[int, int], int] = {}
    latest_date: dt.date | None = None

    for week in weeks:
        for day in week.get("contributionDays", []):
            d = dt.date.fromisoformat(day["date"])
            key = (d.year, d.month)
            totals[key] = totals.get(key, 0) + int(day["contributionCount"])
            if latest_date is None or d > latest_date:
                latest_date = d

    if latest_date is None:
        latest_date = dt.datetime.now(dt.timezone.utc).date()

    # Build ordered list of the 12 months ending at latest_date's month.
    year, month = latest_date.year, latest_date.month
    keys: list[tuple[int, int]] = []
    for _ in range(12):
        keys.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    keys.reverse()

    return [(MONTH_NAMES[m - 1], totals.get((y, m), 0)) for y, m in keys]


def fetch_graphql_stats() -> dict:
    if not TOKEN:
        raise RuntimeError("No STATS_TOKEN or GITHUB_TOKEN set")

    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": USERNAME}}).encode(
        "utf-8"
    )
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-stats-card",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")

    user = data["data"]["user"]
    contrib = user["contributionsCollection"]
    calendar = contrib["contributionCalendar"]
    stars = sum(node["stargazerCount"] for node in user["repositories"]["nodes"])
    commits = contrib["totalCommitContributions"] + contrib["restrictedContributionsCount"]

    return {
        "login": user["login"],
        "since": user["createdAt"][:4],
        "contributions": calendar["totalContributions"],
        "monthly": aggregate_last_12_months(calendar.get("weeks", [])),
        "commits": commits,
        "prs": user["pullRequests"]["totalCount"],
        "issues": user["issues"]["totalCount"],
        "stars": stars,
        "repos": user["repositories"]["totalCount"],
        "followers": user["followers"]["totalCount"],
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }


def fetch_rest_fallback() -> dict:
    """Fallback using public REST API when no token is available."""
    headers = {"User-Agent": f"{USERNAME}-stats-card"}

    def get_json(url: str):
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))

    user = get_json(f"https://api.github.com/users/{USERNAME}")
    repos = get_json(f"https://api.github.com/users/{USERNAME}/repos?per_page=100")
    owned = [r for r in repos if not r.get("fork")]
    stars = sum(r.get("stargazers_count", 0) for r in owned)

    return {
        "login": user["login"],
        "since": user["created_at"][:4],
        "contributions": None,
        "monthly": [],
        "commits": None,
        "prs": None,
        "issues": None,
        "stars": stars,
        "repos": len(owned),
        "followers": user.get("followers", 0),
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }


def fmt(value: int | None) -> str:
    if value is None:
        return "—"
    return f"{value:,}"


def render_bar_chart(monthly: list[tuple[str, int]], t: dict, font: str, mono: str) -> str:
    if not monthly:
        return ""

    chart_x = 24
    chart_w = 512
    chart_top = 154
    chart_h = 68
    chart_bottom = chart_top + chart_h
    mid_y = chart_top + chart_h / 2

    max_val = max((count for _, count in monthly), default=0)
    scale_max = max(max_val, 1)

    n = len(monthly)
    slot_w = chart_w / n
    bar_w = 24

    parts = [
        f'  <text x="{chart_x}" y="132" font-family="{font}" font-size="11.5" font-weight="600" fill="{t["muted"]}">Monthly contributions</text>',
        f'  <line x1="{chart_x}" y1="{mid_y:.1f}" x2="{chart_x + chart_w}" y2="{mid_y:.1f}" stroke="{t["grid"]}" stroke-width="1" stroke-dasharray="3,3" />',
        f'  <line x1="{chart_x}" y1="{chart_bottom}" x2="{chart_x + chart_w}" y2="{chart_bottom}" stroke="{t["divider"]}" stroke-width="1" />',
    ]

    for idx, (label, count) in enumerate(monthly):
        cx = chart_x + idx * slot_w + slot_w / 2
        bx = cx - bar_w / 2

        if count == 0:
            bh = 3.0
            by = chart_bottom - bh
            fill = t["bar_zero"]
        else:
            bh = max(4.0, (count / scale_max) * chart_h)
            by = chart_bottom - bh
            fill = t["bar_peak"] if count == max_val else t["bar"]

        parts.append(
            f'  <rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w}" height="{bh:.1f}" rx="3" fill="{fill}">'
            f"<title>{html.escape(label)}: {count:,}</title></rect>"
        )
        parts.append(
            f'  <text x="{cx:.1f}" y="{chart_bottom + 15}" text-anchor="middle" '
            f'font-family="{mono}" font-size="10" fill="{t["muted"]}">{html.escape(label)}</text>'
        )

        # Label peak value right above the tallest bar.
        if max_val > 0 and count == max_val:
            label_y = max(chart_top - 4, by - 5)
            parts.append(
                f'  <text x="{cx:.1f}" y="{label_y:.1f}" text-anchor="middle" '
                f'font-family="{mono}" font-size="10" font-weight="600" fill="{t["accent"]}">{count:,}</text>'
            )

    return "\n".join(parts)


def render_svg(stats: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    login = html.escape(stats["login"])
    since = html.escape(stats["since"])
    updated = html.escape(stats["updated"])

    font = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    mono = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

    if stats["contributions"] is not None:
        cells = [
            ("Contributions (1y)", fmt(stats["contributions"])),
            ("Stars", fmt(stats["stars"])),
            ("Repositories", fmt(stats["repos"])),
            ("Pull Requests", fmt(stats["prs"])),
        ]
    else:
        cells = [
            ("Public Repos", fmt(stats["repos"])),
            ("Stars", fmt(stats["stars"])),
            ("Followers", fmt(stats["followers"])),
            ("Member Since", since),
        ]

    metric_xs = [24, 164, 294, 424]
    metric_nodes = []
    for x, (label, val) in zip(metric_xs, cells):
        metric_nodes.append(
            f'  <text x="{x}" y="70" font-family="{font}" font-size="11.5" '
            f'fill="{t["muted"]}">{html.escape(label)}</text>\n'
            f'  <text x="{x}" y="92" font-family="{mono}" font-size="18" '
            f'font-weight="600" fill="{t["value"]}">{html.escape(val)}</text>'
        )

    monthly = stats.get("monthly") or []
    has_chart = len(monthly) > 0
    height = 264 if has_chart else 128
    chart_svg = ""
    if has_chart:
        chart_svg = (
            f'\n  <line x1="24" y1="110" x2="536" y2="110" stroke="{t["divider"]}" stroke-width="1" />\n'
            + render_bar_chart(monthly, t, font, mono)
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="560" height="{height}" viewBox="0 0 560 {height}" role="img" aria-label="{login} GitHub stats">
  <rect x="0.5" y="0.5" width="559" height="{height - 1}" rx="8" fill="{t['bg']}" stroke="{t['border']}" />
  <circle cx="28" cy="28" r="4" fill="{t['accent']}" />
  <text x="40" y="32" font-family="{font}" font-size="14" font-weight="600" fill="{t['title']}">{login}</text>
  <text x="536" y="32" text-anchor="end" font-family="{mono}" font-size="11" fill="{t['muted']}">since {since}</text>
  <line x1="24" y1="48" x2="536" y2="48" stroke="{t['divider']}" stroke-width="1" />
{chr(10).join(metric_nodes)}{chart_svg}
  <text x="536" y="{height - 10}" text-anchor="end" font-family="{mono}" font-size="10" fill="{t['muted']}">updated {updated}</text>
</svg>
"""


def main() -> None:
    try:
        stats = fetch_graphql_stats()
    except Exception as exc:
        print(f"GraphQL fetch failed ({exc}); falling back to public REST API.")
        stats = fetch_rest_fallback()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("light", "dark"):
        svg = render_svg(stats, name)
        out_path = OUT_DIR / f"stats-{name}.svg"
        out_path.write_text(svg, encoding="utf-8")
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
