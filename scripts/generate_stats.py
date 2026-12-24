#!/usr/bin/env python3
"""Generate a Minimalist Dark (Tokyo Night) GitHub stats SVG card."""

from __future__ import annotations

import html
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

GRAPHQL_ENDPOINT = "https://api.github.com/graphql"
USERNAME = os.environ.get("GITHUB_ACTOR", "JNP101")
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "stats-card.svg"

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
      }
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC) {
      totalCount
      nodes {
        name
        isFork
        stargazerCount
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""

DEFAULT_LANG_COLORS = {
    "Python": "#3572A5",
    "Shell": "#89e051",
    "C++": "#f34b7d",
    "C": "#7aa2f7",
    "Rust": "#dea584",
    "TypeScript": "#3178c6",
    "CSS": "#bb9af7",
}

COLOR_OVERRIDES = {
    "C": "#7aa2f7",
    "CSS": "#bb9af7",
}


def fetch_github_stats(token: str) -> dict:
    payload = json.dumps({"query": QUERY, "variables": {"login": USERNAME}}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_ENDPOINT,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{USERNAME}-profile-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
    return data["data"]["user"]


def compute_languages(repos: list[dict]) -> list[tuple[str, float, str]]:
    # Weight original repositories higher so personal configs/tools aren't drowned by large upstream forks,
    # while still reflecting active systems work in C++/C forks.
    totals: dict[str, float] = {}
    colors: dict[str, str] = {}
    for repo in repos:
        is_fork = repo.get("isFork", False)
        edges = repo.get("languages", {}).get("edges", [])
        repo_total = sum(edge["size"] for edge in edges) or 1
        weight = 0.25 if is_fork else 1.0
        for edge in edges:
            name = edge["node"]["name"]
            if name in {"HTML", "Makefile", "LLVM", "Objective-C", "Objective-C++"}:
                continue
            share = (edge["size"] / repo_total) * weight
            totals[name] = totals.get(name, 0.0) + share
            colors[name] = (
                COLOR_OVERRIDES.get(name)
                or edge["node"].get("color")
                or DEFAULT_LANG_COLORS.get(name, "#7aa2f7")
            )

    grand_total = sum(totals.values()) or 1.0
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
    top_sum = sum(val for _, val in ranked) or grand_total
    return [(name, (val / top_sum) * 100.0, colors[name]) for name, val in ranked]


def render_svg(user: dict) -> str:
    contrib = user["contributionsCollection"]
    total_contributions = contrib["contributionCalendar"]["totalContributions"]
    total_commits = contrib["totalCommitContributions"]
    restricted_contributions = contrib.get("restrictedContributionsCount", 0)
    repos = user["repositories"]["nodes"]
    public_repos = user["repositories"]["totalCount"]

    langs = compute_languages(repos)
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d UTC")

    # Build stacked language bar (aligned with divider line: 478 -> 874)
    bar_x = 478
    bar_y = 92
    bar_w = 396
    bar_segments = []
    cur_x = float(bar_x)
    for idx, (name, pct, color) in enumerate(langs):
        seg_w = (pct / 100.0) * bar_w
        if idx == len(langs) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        bar_segments.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w, 1.0):.2f}" height="8" fill="{html.escape(color)}"/>'
        )
        cur_x += seg_w

    # Build 2-column language legend
    legend_items = []
    for idx, (name, pct, color) in enumerate(langs):
        col = idx % 2
        row = idx // 2
        lx = 478 + col * 198
        ly = 124 + row * 24
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="4" fill="{html.escape(color)}"/>'
            f'<text x="{lx + 15}" y="{ly}" fill="#c9d1d9" font-size="12.5" '
            f'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif">'
            f'{html.escape(name)} <tspan fill="#8b949e">{pct:.1f}%</tspan></text>'
        )

    return f"""<svg width="900" height="210" viewBox="0 0 900 210" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="GitHub Stats and Languages">
  <defs>
    <clipPath id="lang-bar-clip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="8" rx="4"/>
    </clipPath>
  </defs>

  <!-- Left Card: GitHub Overview -->
  <rect x="0.75" y="0.75" width="438.5" height="208.5" rx="12" fill="#0d1117" stroke="#30363d" stroke-width="1.5"/>
  <text x="24" y="34" fill="#7aa2f7" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12" font-weight="600" letter-spacing="0.06em">GITHUB OVERVIEW</text>
  <line x1="24" y1="48" x2="416" y2="48" stroke="#21262d" stroke-width="1"/>

  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif">
    <!-- Row 1 -->
    <text x="24" y="78" fill="#8b949e" font-size="12.5">Contributions (1Y)</text>
    <text x="24" y="102" fill="#e6edf3" font-size="22" font-weight="700">{total_contributions:,}</text>

    <text x="234" y="78" fill="#8b949e" font-size="12.5">Public Repositories</text>
    <text x="234" y="102" fill="#e6edf3" font-size="22" font-weight="700">{public_repos}</text>

    <!-- Row 2 -->
    <text x="24" y="138" fill="#8b949e" font-size="12.5">Public Commits (1Y)</text>
    <text x="24" y="162" fill="#7dcfff" font-size="20" font-weight="700">{total_commits:,}</text>

    <text x="234" y="138" fill="#8b949e" font-size="12.5">Private Contributions</text>
    <text x="234" y="162" fill="#bb9af7" font-size="20" font-weight="700">{restricted_contributions:,}</text>
  </g>

  <text x="24" y="191" fill="#565f89" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">@{html.escape(USERNAME)} · synced {html.escape(updated_at)}</text>

  <!-- Right Card: Primary Stack -->
  <rect x="454.75" y="0.75" width="444.5" height="208.5" rx="12" fill="#0d1117" stroke="#30363d" stroke-width="1.5"/>
  <text x="478" y="34" fill="#7dcfff" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12" font-weight="600" letter-spacing="0.06em">LANGUAGE DISTRIBUTION</text>
  <line x1="478" y1="48" x2="874" y2="48" stroke="#21262d" stroke-width="1"/>

  <text x="478" y="75" fill="#8b949e" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif" font-size="12.5">Weighted across active public repositories</text>

  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="8" rx="4" fill="#161b22"/>
  <g clip-path="url(#lang-bar-clip)">
    {''.join(bar_segments)}
  </g>

  {''.join(legend_items)}
</svg>
"""


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN or GH_TOKEN environment variable is required.")
    user = fetch_github_stats(token)
    svg = render_svg(user)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
