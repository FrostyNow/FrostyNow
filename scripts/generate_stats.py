#!/usr/bin/env python3
"""Generate minimal light/dark GitHub stats SVG cards without external dependencies."""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import urllib.error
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
        "accent": "#0969da",
    },
    "dark": {
        "bg": "#0d1117",
        "border": "#30363d",
        "title": "#e6edf3",
        "muted": "#8b949e",
        "value": "#e6edf3",
        "divider": "#21262d",
        "accent": "#58a6ff",
    },
}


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
    stars = sum(node["stargazerCount"] for node in user["repositories"]["nodes"])
    commits = contrib["totalCommitContributions"] + contrib["restrictedContributionsCount"]

    return {
        "login": user["login"],
        "since": user["createdAt"][:4],
        "contributions": contrib["contributionCalendar"]["totalContributions"],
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


def render_svg(stats: dict, theme_name: str) -> str:
    t = THEMES[theme_name]
    login = html.escape(stats["login"])
    since = html.escape(stats["since"])
    updated = html.escape(stats["updated"])

    # Keep the layout compact and easy to scan.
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

    # 2x2 grid positions
    positions = [
        (24, 68),
        (236, 68),
        (24, 114),
        (236, 114),
    ]

    font = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    mono = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

    cell_nodes = []
    for (x, y), (label, val) in zip(positions, cells):
        cell_nodes.append(
            f'  <text x="{x}" y="{y}" font-family="{font}" font-size="11.5" '
            f'fill="{t["muted"]}">{html.escape(label)}</text>\n'
            f'  <text x="{x}" y="{y + 20}" font-family="{mono}" font-size="16" '
            f'font-weight="600" fill="{t["value"]}">{html.escape(val)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="440" height="162" viewBox="0 0 440 162" role="img" aria-label="{login} GitHub stats">
  <rect x="0.5" y="0.5" width="439" height="161" rx="8" fill="{t['bg']}" stroke="{t['border']}" />
  <circle cx="28" cy="28" r="4" fill="{t['accent']}" />
  <text x="40" y="32" font-family="{font}" font-size="14" font-weight="600" fill="{t['title']}">{login}</text>
  <text x="416" y="32" text-anchor="end" font-family="{mono}" font-size="11" fill="{t['muted']}">since {since}</text>
  <line x1="24" y1="48" x2="416" y2="48" stroke="{t['divider']}" stroke-width="1" />
{chr(10).join(cell_nodes)}
  <text x="416" y="149" text-anchor="end" font-family="{mono}" font-size="10" fill="{t['muted']}">updated {updated}</text>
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
