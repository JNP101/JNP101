#!/usr/bin/env python3
"""Generate themed SVG assets and README.md for JNP101 GitHub profile."""

from __future__ import annotations

import argparse
import html
import json
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from themes import THEMES

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"
TEMPLATE_PATH = ROOT_DIR / "templates" / "README.md.tmpl"
README_PATH = ROOT_DIR / "README.md"
THEME_FILE = ROOT_DIR / "theme.txt"

GRAPHQL_ENDPOINT = "https://api.github.com/graphql"
REST_API = "https://api.github.com"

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

HIDDEN_REPO_KEYWORDS = ("kku",)


def api_request(url: str, token: str, payload: dict | None = None) -> dict | list:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "JNP101-profile-generator",
    }
    if payload is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        url, data=data, headers=headers, method="POST" if payload else "GET"
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_github_stats(username: str, token: str) -> dict:
    resp = api_request(
        GRAPHQL_ENDPOINT,
        token,
        payload={"query": QUERY, "variables": {"login": username}},
    )
    assert isinstance(resp, dict)
    if "errors" in resp:
        raise RuntimeError(f"GitHub GraphQL error: {resp['errors']}")
    return resp["data"]["user"]


def fetch_recent_activity(username: str, token: str, limit: int = 5) -> str:
    try:
        events = api_request(f"{REST_API}/users/{username}/events/public?per_page=30", token)
    except Exception:
        return "- No recent public activity fetched."

    if not isinstance(events, list):
        return "- No recent public activity fetched."

    lines: list[str] = []
    seen_keys: set[tuple[str, str, str]] = set()
    for ev in events:
        repo_name = ev.get("repo", {}).get("name", "")
        if not repo_name or any(k in repo_name.lower() for k in HIDDEN_REPO_KEYWORDS):
            continue
        ev_type = ev.get("type", "")
        payload = ev.get("payload", {})
        created = ev.get("created_at", "")[:10]
        repo_url = f"https://github.com/{repo_name}"

        desc = ""
        if ev_type == "PushEvent":
            branch = (payload.get("ref") or "").replace("refs/heads/", "") or "main"
            commits = payload.get("commits") or []
            if commits:
                msg = (commits[-1].get("message") or "").splitlines()[0].strip()
                if len(msg) > 60:
                    msg = msg[:57] + "..."
                desc = f"Pushed to [`{repo_name}`]({repo_url}) (`{branch}`) — *{msg}*"
            else:
                desc = f"Pushed updates to [`{repo_name}`]({repo_url}) (`{branch}`)"
        elif ev_type == "CreateEvent":
            ref_type = payload.get("ref_type", "repository")
            ref = payload.get("ref")
            target = f"`{ref}` in " if ref else ""
            desc = f"Created {ref_type} {target}[`{repo_name}`]({repo_url})"
        elif ev_type == "PullRequestEvent":
            action = payload.get("action", "updated")
            pr_num = payload.get("number", "")
            desc = f"{action.capitalize()} PR #{pr_num} in [`{repo_name}`]({repo_url})"
        elif ev_type == "ReleaseEvent":
            tag = payload.get("release", {}).get("tag_name", "")
            desc = f"Released `{tag}` on [`{repo_name}`]({repo_url})"
        elif ev_type == "WatchEvent":
            desc = f"Starred [`{repo_name}`]({repo_url})"
        elif ev_type == "ForkEvent":
            desc = f"Forked [`{repo_name}`]({repo_url})"

        if not desc:
            continue

        dedup_key = (ev_type, repo_name, created)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        lines.append(f"- `{created}` · {desc}")
        if len(lines) >= limit:
            break

    return "\n".join(lines) if lines else "- Quiet on the public feed for now."


def compute_languages(repos: list[dict], theme: dict) -> list[tuple[str, float, str]]:
    color_overrides = {
        "C": theme["primary"],
        "CSS": theme["accent"],
        "Shell": theme["green"],
        "Python": theme["secondary"],
        "C++": theme["red"],
    }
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
                color_overrides.get(name)
                or edge["node"].get("color")
                or theme["primary"]
            )

    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
    top_sum = sum(val for _, val in ranked) or 1.0
    return [(name, (val / top_sum) * 100.0, colors[name]) for name, val in ranked]


def render_banner_svg(username: str, theme: dict) -> str:
    return f"""<svg width="900" height="220" viewBox="0 0 900 220" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Laxzo GitHub Profile Banner">
  <defs>
    <linearGradient id="bg-grad" x1="0" y1="0" x2="900" y2="220" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{theme['bg']}"/>
      <stop offset="55%" stop-color="{theme['bg_mid']}"/>
      <stop offset="100%" stop-color="{theme['bg_end']}"/>
    </linearGradient>
    <radialGradient id="glow-primary" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(740 50) rotate(135) scale(260 180)">
      <stop offset="0%" stop-color="{theme['primary']}" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="{theme['primary']}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glow-accent" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(180 190) rotate(20) scale(240 140)">
      <stop offset="0%" stop-color="{theme['accent']}" stop-opacity="0.11"/>
      <stop offset="100%" stop-color="{theme['accent']}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="32" height="32" patternUnits="userSpaceOnUse">
      <path d="M 32 0 L 0 0 0 32" fill="none" stroke="{theme['border']}" stroke-opacity="0.22" stroke-width="1"/>
    </pattern>
    <linearGradient id="accent-line" x1="56" y1="0" x2="260" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{theme['primary']}"/>
      <stop offset="50%" stop-color="{theme['secondary']}"/>
      <stop offset="100%" stop-color="{theme['accent']}" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <rect width="900" height="220" rx="14" fill="url(#bg-grad)"/>
  <rect width="900" height="220" rx="14" fill="url(#grid)"/>
  <rect width="900" height="220" rx="14" fill="url(#glow-primary)"/>
  <rect width="900" height="220" rx="14" fill="url(#glow-accent)"/>
  <rect x="0.75" y="0.75" width="898.5" height="218.5" rx="13.25" stroke="{theme['border']}" stroke-opacity="0.85" stroke-width="1.5"/>

  <circle cx="58" cy="48" r="4" fill="{theme['primary']}"/>
  <text x="72" y="52" fill="{theme['secondary']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="13" letter-spacing="0.06em">~/jnp101</text>
  <text x="152" y="52" fill="{theme['dim']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="13">·</text>
  <text x="166" y="52" fill="{theme['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="12" letter-spacing="0.04em">theme: {html.escape(theme['label'].lower())}</text>

  <text x="56" y="106" fill="{theme['text']}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="40" font-weight="700" letter-spacing="-0.02em">Laxzo</text>
  <text x="180" y="106" fill="{theme['primary']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="20" font-weight="500">@{html.escape(username)}</text>

  <rect x="56" y="122" width="210" height="2" rx="1" fill="url(#accent-line)"/>

  <text x="56" y="152" fill="{theme['text_body']}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif" font-size="16" font-weight="400">
    Linux &amp; ARM64 Tinkering · Wayland Desktops · Automation Scripts
  </text>

  <g font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="11.5">
    <rect x="56" y="170" width="96" height="24" rx="6" fill="{theme['surface']}" stroke="{theme['border']}"/>
    <text x="104" y="186" text-anchor="middle" fill="{theme['primary']}">Linux / OS</text>

    <rect x="162" y="170" width="118" height="24" rx="6" fill="{theme['surface']}" stroke="{theme['border']}"/>
    <text x="221" y="186" text-anchor="middle" fill="{theme['secondary']}">Wayland / C++</text>

    <rect x="290" y="170" width="128" height="24" rx="6" fill="{theme['surface']}" stroke="{theme['border']}"/>
    <text x="354" y="186" text-anchor="middle" fill="{theme['accent']}">Python / Shell</text>
  </g>

  <g transform="translate(620, 44)">
    <rect width="228" height="132" rx="10" fill="{theme['term_bg']}" fill-opacity="0.90" stroke="{theme['border']}" stroke-width="1"/>
    <line x1="0" y1="26" x2="228" y2="26" stroke="{theme['divider']}" stroke-width="1"/>
    <circle cx="16" cy="13" r="3.5" fill="{theme['red']}" fill-opacity="0.85"/>
    <circle cx="29" cy="13" r="3.5" fill="{theme['yellow']}" fill-opacity="0.85"/>
    <circle cx="42" cy="13" r="3.5" fill="{theme['green']}" fill-opacity="0.85"/>
    <text x="114" y="17" text-anchor="middle" fill="{theme['dim']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="10.5">status.sh</text>

    <text x="14" y="48" fill="{theme['primary']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="11">$ uname -m</text>
    <text x="14" y="65" fill="{theme['text_body']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="11">aarch64 / x86_64</text>

    <text x="14" y="87" fill="{theme['primary']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="11">$ focus --now</text>
    <text x="14" y="104" fill="{theme['green']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="11">postmarketOS · Wayland</text>
    <text x="14" y="120" fill="{theme['accent']}" font-family="ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="11">scripts · AI workflows</text>
  </g>
</svg>
"""


def render_stats_svg(username: str, user: dict, theme: dict) -> str:
    contrib = user["contributionsCollection"]
    total_contributions = contrib["contributionCalendar"]["totalContributions"]
    total_commits = contrib["totalCommitContributions"]
    restricted_contributions = contrib.get("restrictedContributionsCount", 0)
    repos = user["repositories"]["nodes"]
    public_repos = user["repositories"]["totalCount"]

    langs = compute_languages(repos, theme)
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d UTC")

    bar_x = 478
    bar_y = 92
    bar_w = 396
    bar_segments = []
    cur_x = float(bar_x)
    for idx, (_name, pct, color) in enumerate(langs):
        seg_w = (pct / 100.0) * bar_w
        if idx == len(langs) - 1:
            seg_w = (bar_x + bar_w) - cur_x
        bar_segments.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w, 1.0):.2f}" height="8" fill="{html.escape(color)}"/>'
        )
        cur_x += seg_w

    legend_items = []
    for idx, (name, pct, color) in enumerate(langs):
        col = idx % 2
        row = idx // 2
        lx = 478 + col * 198
        ly = 124 + row * 24
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="4" fill="{html.escape(color)}"/>'
            f'<text x="{lx + 15}" y="{ly}" fill="{theme["text_body"]}" font-size="12.5" '
            f'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif">'
            f'{html.escape(name)} <tspan fill="{theme["muted"]}">{pct:.1f}%</tspan></text>'
        )

    return f"""<svg width="900" height="210" viewBox="0 0 900 210" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="GitHub Stats and Languages">
  <defs>
    <clipPath id="lang-bar-clip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="8" rx="4"/>
    </clipPath>
  </defs>

  <rect x="0.75" y="0.75" width="438.5" height="208.5" rx="12" fill="{theme['card_bg']}" stroke="{theme['border']}" stroke-width="1.5"/>
  <text x="24" y="34" fill="{theme['primary']}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12" font-weight="600" letter-spacing="0.06em">GITHUB OVERVIEW</text>
  <line x1="24" y1="48" x2="416" y2="48" stroke="{theme['divider']}" stroke-width="1"/>

  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif">
    <text x="24" y="78" fill="{theme['muted']}" font-size="12.5">Contributions (1Y)</text>
    <text x="24" y="102" fill="{theme['text']}" font-size="22" font-weight="700">{total_contributions:,}</text>

    <text x="234" y="78" fill="{theme['muted']}" font-size="12.5">Public Repositories</text>
    <text x="234" y="102" fill="{theme['text']}" font-size="22" font-weight="700">{public_repos}</text>

    <text x="24" y="138" fill="{theme['muted']}" font-size="12.5">Public Commits (1Y)</text>
    <text x="24" y="162" fill="{theme['secondary']}" font-size="20" font-weight="700">{total_commits:,}</text>

    <text x="234" y="138" fill="{theme['muted']}" font-size="12.5">Private Contributions</text>
    <text x="234" y="162" fill="{theme['accent']}" font-size="20" font-weight="700">{restricted_contributions:,}</text>
  </g>

  <text x="24" y="191" fill="{theme['dim']}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">@{html.escape(username)} · synced {html.escape(updated_at)}</text>

  <rect x="454.75" y="0.75" width="444.5" height="208.5" rx="12" fill="{theme['card_bg']}" stroke="{theme['border']}" stroke-width="1.5"/>
  <text x="478" y="34" fill="{theme['secondary']}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12" font-weight="600" letter-spacing="0.06em">LANGUAGE DISTRIBUTION</text>
  <line x1="478" y1="48" x2="874" y2="48" stroke="{theme['divider']}" stroke-width="1"/>

  <text x="478" y="75" fill="{theme['muted']}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif" font-size="12.5">Weighted across active public repositories</text>

  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="8" rx="4" fill="{theme['surface']}"/>
  <g clip-path="url(#lang-bar-clip)">
    {''.join(bar_segments)}
  </g>

  {''.join(legend_items)}
</svg>
"""


def render_readme(theme_key: str, theme: dict, activity_md: str) -> str:
    tmpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    replacements = {
        "{{THEME_KEY}}": theme_key,
        "{{THEME_LABEL}}": theme["label"],
        "{{BG_HEX}}": theme["bg"].lstrip("#"),
        "{{BORDER_HEX}}": theme["border"].lstrip("#"),
        "{{DIVIDER_HEX}}": theme["divider"].lstrip("#"),
        "{{TEXT_HEX}}": theme["text"].lstrip("#"),
        "{{MUTED_HEX}}": theme["muted"].lstrip("#"),
        "{{PRIMARY_HEX}}": theme["primary"].lstrip("#"),
        "{{SECONDARY_HEX}}": theme["secondary"].lstrip("#"),
        "{{ACCENT_HEX}}": theme["accent"].lstrip("#"),
        "{{GREEN_HEX}}": theme["green"].lstrip("#"),
        "{{YELLOW_HEX}}": theme["yellow"].lstrip("#"),
        "{{RED_HEX}}": theme["red"].lstrip("#"),
        "{{RECENT_ACTIVITY}}": activity_md,
    }
    for key, val in replacements.items():
        tmpl = tmpl.replace(key, val)
    return tmpl


def resolve_theme_key(cli_theme: str | None) -> str:
    candidate = (cli_theme or "").strip()
    if not candidate or candidate == "keep-current":
        if THEME_FILE.exists():
            candidate = THEME_FILE.read_text(encoding="utf-8").strip()
    if candidate not in THEMES:
        candidate = "tokyo-night"
    return candidate


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--theme", default=os.environ.get("PROFILE_THEME", "keep-current"))
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN or GH_TOKEN environment variable is required.")

    username = os.environ.get("GITHUB_ACTOR", "JNP101")
    theme_key = resolve_theme_key(args.theme)
    theme = THEMES[theme_key]

    user = fetch_github_stats(username, token)
    activity_md = fetch_recent_activity(username, token, limit=5)

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "banner.svg").write_text(render_banner_svg(username, theme), encoding="utf-8")
    (ASSETS_DIR / "stats-card.svg").write_text(
        render_stats_svg(username, user, theme), encoding="utf-8"
    )
    THEME_FILE.write_text(theme_key + "\n", encoding="utf-8")
    README_PATH.write_text(render_readme(theme_key, theme, activity_md), encoding="utf-8")

    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as f:
            f.write(f"theme_key={theme_key}\n")
            f.write(f"snake_color={theme['snake_color']}\n")
            f.write(f"snake_dots={theme['snake_dots']}\n")

    print(f"Generated profile assets and README.md with theme: {theme_key}")


if __name__ == "__main__":
    main()
