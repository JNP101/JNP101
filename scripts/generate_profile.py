#!/usr/bin/env python3
"""Generate themed dark + light SVG assets and README.md for JNP101 GitHub profile."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import textwrap
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from themes import LIGHT_THEME, THEMES

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"
LIGHT_ASSETS_DIR = ASSETS_DIR / "light"
TEMPLATE_PATH = ROOT_DIR / "templates" / "README.md.tmpl"
README_PATH = ROOT_DIR / "README.md"
THEME_FILE = ROOT_DIR / "theme.txt"
ICON_PATHS_FILE = Path(__file__).resolve().parent / "icon_paths.json"

GRAPHQL_ENDPOINT = "https://api.github.com/graphql"
REST_API = "https://api.github.com"

QUERY = """
query($login: String!) {
  user(login: $login) {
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
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC) {
      totalCount
      nodes {
        name
        description
        isFork
        stargazerCount
        forkCount
        primaryLanguage {
          name
        }
      }
    }
  }
}
"""

HIDDEN_REPO_KEYWORDS = ("kku",)

FEATURED_REPOS = [
    {
        "name": "pipa-pmos-config",
        "description": "postmarketOS hardware, driver, systemd, and desktop configs for Xiaomi Pad 6 (xiaomi-pipa)",
        "tags": ["systemd", "CSS", "ARM64"],
        "language": "Shell",
    },
    {
        "name": "pipa-apk-repo",
        "description": "Automated aarch64 / musl .apk package repo built & signed with GitHub Actions",
        "tags": ["Alpine", "musl", "CI"],
        "language": "Shell",
    },
    {
        "name": "velocity-desktop",
        "description": "Glass-effect Wayland desktop environment fork tuned for tablet use",
        "tags": ["Wayland", "C", "GLSL"],
        "language": "C++",
    },
    {
        "name": "ios-pipa",
        "description": "Low-level kernel & driver bring-up experiments on SM8250-AC (xiaomi-pipa)",
        "tags": ["C", "LLVM", "SM8250"],
        "language": "C++",
    },
]


def load_icon_paths() -> dict[str, str]:
    if ICON_PATHS_FILE.exists():
        return json.loads(ICON_PATHS_FILE.read_text(encoding="utf-8"))
    return {}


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


def fetch_recent_activity(username: str, token: str, limit: int = 6) -> str:
    try:
        events = api_request(f"{REST_API}/users/{username}/events/public?per_page=50", token)
    except Exception:
        return "- No recent public activity fetched."

    if not isinstance(events, list):
        return "- No recent public activity fetched."

    # Sort strictly newest-first by timestamp
    sorted_events = sorted(
        events,
        key=lambda ev: ev.get("created_at", ""),
        reverse=True,
    )

    lines: list[str] = []
    seen_keys: set[tuple[str, str, str]] = set()
    for ev in sorted_events:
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


def compute_rank(total_contributions: int) -> tuple[str, float]:
    if total_contributions >= 1000:
        return "S", 0.96
    if total_contributions >= 600:
        return "A+", 0.88
    if total_contributions >= 300:
        return "A", 0.78
    if total_contributions >= 150:
        return "B+", 0.66
    if total_contributions >= 50:
        return "B", 0.52
    return "C", 0.36


def render_banner_svg(username: str, theme: dict, is_mono: bool, is_light: bool = False) -> str:
    if is_light:
        sky_top = "#e5e7eb"
        sky_mid = "#f3f4f6"
        sky_bot = "#ffffff"
        title_color = "#18181b"
        sub_color = "#52525b"
        far_hill = "#d4d4d8"
        mid_hill = "#71717a"
        near_hill = "#27272a"
        fore_hill = "#18181b"
        river_top = "#ffffff"
        river_mid = "#e4e4e7"
        river_bot = "#a1a1aa"
        glow_color = "#ffffff"
    elif is_mono:
        sky_top = "#6f7074"
        sky_mid = "#b8b9bd"
        sky_bot = "#e2e3e6"
        title_color = "#1f2024"
        sub_color = "#3a3c42"
        far_hill = "#333438"
        mid_hill = "#17171a"
        near_hill = "#070709"
        fore_hill = "#050507"
        river_top = "#f2f3f5"
        river_mid = "#c8c9ce"
        river_bot = "#5a5b62"
        glow_color = "#ffffff"
    else:
        sky_top = theme["bg_end"]
        sky_mid = theme["bg_mid"]
        sky_bot = theme["bg"]
        title_color = theme["text"]
        sub_color = theme["primary"]
        far_hill = theme["surface"]
        mid_hill = theme["term_bg"]
        near_hill = "#050608"
        fore_hill = "#040507"
        river_top = theme["secondary"]
        river_mid = theme["primary"]
        river_bot = theme["accent"]
        glow_color = theme["primary"]

    return f"""<svg width="900" height="260" viewBox="0 0 900 260" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Welcome to Laxzo's GitHub">
  <defs>
    <linearGradient id="sky" x1="450" y1="0" x2="450" y2="175" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{sky_top}"/>
      <stop offset="52%" stop-color="{sky_mid}"/>
      <stop offset="100%" stop-color="{sky_bot}"/>
    </linearGradient>
    <radialGradient id="mist" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(450 156) scale(360 72)">
      <stop offset="0%" stop-color="{glow_color}" stop-opacity="{0.42 if (is_mono or is_light) else 0.18}"/>
      <stop offset="100%" stop-color="{glow_color}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="river" x1="450" y1="158" x2="450" y2="260" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{river_top}" stop-opacity="0.95"/>
      <stop offset="48%" stop-color="{river_mid}" stop-opacity="0.72"/>
      <stop offset="100%" stop-color="{river_bot}" stop-opacity="0.22"/>
    </linearGradient>
    <linearGradient id="river-rim" x1="450" y1="158" x2="450" y2="260" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{river_top}" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="{river_top}" stop-opacity="0.08"/>
    </linearGradient>
    <clipPath id="banner-clip">
      <rect width="900" height="260" rx="10"/>
    </clipPath>
    <filter id="soft" x="-10%" y="-10%" width="120%" height="120%">
      <feGaussianBlur stdDeviation="1.4"/>
    </filter>
  </defs>

  <g clip-path="url(#banner-clip)">
    <rect width="900" height="260" fill="url(#sky)"/>
    <ellipse cx="450" cy="156" rx="360" ry="72" fill="url(#mist)"/>

    <text x="450" y="88" text-anchor="middle" fill="{title_color}" font-family="ui-monospace, 'JetBrains Mono', SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="25" font-weight="500" letter-spacing="0.03em">Welcome to Laxzo&apos;s GitHub</text>
    <text x="450" y="120" text-anchor="middle" fill="{sub_color}" font-family="ui-monospace, 'JetBrains Mono', SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="21" font-weight="500" letter-spacing="0.12em">&lt;/&gt;</text>

    <path d="M0 172 C100 144, 195 140, 290 158 C360 172, 405 162, 450 158 C510 154, 575 168, 650 150 C735 130, 825 144, 900 162 L900 260 L0 260 Z" fill="{far_hill}" opacity="0.65"/>
    <path d="M0 186 C110 152, 225 148, 350 172 C395 180, 428 176, 462 170 C540 156, 615 164, 710 152 C790 142, 855 156, 900 168 L900 260 L0 260 Z" fill="{mid_hill}"/>
    <path d="M0 186 C110 152, 225 148, 350 172 C395 180, 428 176, 462 170 C540 156, 615 164, 710 152 C790 142, 855 156, 900 168" fill="none" stroke="{glow_color}" stroke-opacity="0.22" stroke-width="2" filter="url(#soft)"/>
    <path d="M0 198 C95 170, 210 176, 330 202 C382 212, 412 222, 428 260 L0 260 Z" fill="{near_hill}"/>
    <path d="M900 192 C780 168, 660 178, 558 206 C512 218, 492 232, 478 260 L900 260 Z" fill="{near_hill}"/>

    <path d="M446 164 C462 169, 448 175, 424 182 C386 193, 396 202, 456 211 C526 222, 540 236, 486 260 L402 260 C464 238, 474 226, 422 215 C364 203, 360 191, 410 179 C436 173, 448 168, 440 164 Z" fill="url(#river)"/>
    <path d="M446 164 C462 169, 448 175, 424 182 C386 193, 396 202, 456 211 C526 222, 540 236, 486 260" fill="none" stroke="url(#river-rim)" stroke-width="1.2" opacity="0.6"/>

    <path d="M0 220 C120 206, 260 224, 385 260 L0 260 Z" fill="{fore_hill}" opacity="0.88"/>
    <path d="M900 218 C770 206, 635 224, 515 260 L900 260 Z" fill="{fore_hill}" opacity="0.88"/>
    <rect width="900" height="260" fill="none" stroke="{theme['border']}" stroke-width="1.5" rx="10"/>
  </g>
</svg>
"""


def render_astronaut_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    grid = [
        "....................",
        ".......wwwwww.......",
        "......wwwwwwww......",
        ".....wwvvvvvvww.....",
        ".....wvvssvvvvvw....",
        ".....wvsvvvvvvvw....",
        ".....wvvvvvvvvvw....",
        ".....wwvvvvvvww.....",
        "......wwwwwwww......",
        "...ww..ggwwgg..ww...",
        "..wwgggwwwwwwgggww..",
        "..ww.ggwwsswwgg.ww..",
        ".....ggwwwwwwgg.....",
        "......gwwggwwg......",
        "......ww....ww......",
        ".....ww......ww.....",
        ".....ww......ww.....",
        "....ss........ss....",
        "....dd........dd....",
        "....................",
    ]
    if is_light:
        palette = {
            "w": "#27272a",
            "s": "#52525b",
            "g": "#71717a",
            "d": "#a1a1aa",
            "v": "#e4e4e7",
        }
        bg = "#fafafa"
    else:
        palette = {
            "w": "#f4f4f5" if is_mono else theme["text"],
            "s": "#b4b4bc" if is_mono else theme["secondary"],
            "g": "#6e6e78" if is_mono else theme["muted"],
            "d": "#3c3c44" if is_mono else theme["dim"],
            "v": "#18181c" if is_mono else theme["term_bg"],
        }
        bg = "#030305" if is_mono else theme["term_bg"]

    px = 7
    ox, oy = 40, 38
    rects = []
    for r, row in enumerate(grid):
        for c, ch in enumerate(row):
            if ch in palette:
                rects.append(
                    f'<rect x="{ox + c * px}" y="{oy + r * px}" width="{px + 0.35}" height="{px + 0.35}" fill="{palette[ch]}"/>'
                )

    stars = [
        (24, 30, 1.4, 0.9, "0s"),
        (188, 36, 1.2, 0.7, "0.6s"),
        (46, 184, 1.5, 0.8, "1.1s"),
        (194, 170, 1.3, 0.9, "0.3s"),
        (164, 22, 1.0, 0.6, "1.5s"),
        (22, 118, 1.2, 0.7, "0.9s"),
        (202, 108, 1.1, 0.6, "1.8s"),
        (114, 198, 1.3, 0.7, "0.4s"),
        (78, 18, 1.0, 0.5, "1.3s"),
        (148, 192, 1.2, 0.6, "0.7s"),
    ]
    star_color = "#71717a" if is_light else palette["w"]
    star_elems = [
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{star_color}" opacity="{op}">'
        f'<animate attributeName="opacity" values="{op};0.2;{op}" dur="3.4s" begin="{delay}" repeatCount="indefinite"/>'
        f"</circle>"
        for cx, cy, r, op, delay in stars
    ]

    return f"""<svg width="220" height="220" viewBox="0 0 220 220" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Floating Pixel Astronaut">
  <rect x="0.75" y="0.75" width="218.5" height="218.5" rx="10" fill="{bg}" stroke="{theme['border']}" stroke-width="1.5"/>
  {''.join(star_elems)}
  <g transform="rotate(-14 110 110)">
    <g>
      <animateTransform attributeName="transform" type="translate" values="0,-5; 0,5; 0,-5" dur="4.2s" repeatCount="indefinite"/>
      {''.join(rects)}
    </g>
  </g>
</svg>
"""


def render_tech_stack_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Render clean local tech-stack icon grid using official Simple Icons paths (incl. Alpine Linux & Wayland)."""
    paths = load_icon_paths()
    items = [
        ("c", "C"),
        ("cpp", "C++"),
        ("python", "Python"),
        ("bash", "Bash"),
        ("typescript", "TS"),
        ("rust", "Rust"),
        ("linux", "Linux"),
        ("arch", "Arch"),
        ("alpine", "Alpine"),
        ("wayland", "Wayland"),
        ("docker", "Docker"),
        ("git", "Git"),
        ("github", "GitHub"),
        ("actions", "Actions"),
    ]

    cols = 7
    tile_w = 108
    tile_h = 72
    gap_x = 16
    gap_y = 14
    pad_x = 24
    pad_y = 18
    width = pad_x * 2 + cols * tile_w + (cols - 1) * gap_x
    rows = (len(items) + cols - 1) // cols
    height = pad_y * 2 + rows * tile_h + (rows - 1) * gap_y

    tile_bg = theme["surface"] if not is_light else "#f4f4f5"
    border = theme["border"]
    icon_color = theme["primary"] if not is_mono else (theme["text"] if not is_light else "#18181b")
    label_color = theme["muted"]

    accent_colors = {
        "c": theme["primary"],
        "cpp": theme["red"],
        "python": theme["secondary"],
        "bash": theme["green"],
        "typescript": theme["primary"],
        "rust": theme["yellow"],
        "linux": theme["text"],
        "arch": theme["secondary"],
        "alpine": theme["secondary"],
        "wayland": theme["yellow"],
        "docker": theme["primary"],
        "git": theme["red"],
        "github": theme["text"],
        "actions": theme["primary"],
    }

    tiles = []
    for idx, (key, label) in enumerate(items):
        col = idx % cols
        row = idx // cols
        x = pad_x + col * (tile_w + gap_x)
        y = pad_y + row * (tile_h + gap_y)
        d = paths.get(key, "")
        c = icon_color if is_mono else accent_colors.get(key, icon_color)
        tiles.append(
            f'<g transform="translate({x}, {y})">'
            f'<rect width="{tile_w}" height="{tile_h}" rx="10" fill="{tile_bg}" stroke="{border}" stroke-width="1"/>'
            f'<g transform="translate({tile_w / 2 - 13:.1f}, 14) scale(1.0833)">'
            f'<path d="{d}" fill="{c}"/>'
            f'</g>'
            f'<text x="{tile_w / 2:.1f}" y="57" text-anchor="middle" fill="{label_color}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11" font-weight="500">{html.escape(label)}</text>'
            f'</g>'
        )

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Languages and Tools including Alpine Linux and Wayland">
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="{theme['card_bg']}" stroke="{border}" stroke-width="1.5"/>
  {''.join(tiles)}
</svg>
"""


def render_stats_svg(username: str, user: dict, theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Match streak-stats aspect ratio exactly (495x195) for balanced side-by-side display."""
    contrib = user["contributionsCollection"]
    total_contributions = contrib["contributionCalendar"]["totalContributions"]
    total_commits = contrib["totalCommitContributions"]
    total_prs = contrib["totalPullRequestContributions"]
    total_issues = contrib["totalIssueContributions"]
    repo_nodes = user.get("repositories", {}).get("nodes") or []
    if repo_nodes:
        visible_repos = [
            n
            for n in repo_nodes
            if not any(k in (n.get("name") or "").lower() for k in HIDDEN_REPO_KEYWORDS)
        ]
        public_repos = len(visible_repos)
    else:
        public_repos = user["repositories"]["totalCount"]
    weeks = contrib["contributionCalendar"]["weeks"]
    all_days = [d for w in weeks for d in w["contributionDays"]]
    recent_31 = all_days[-31:] if len(all_days) >= 31 else all_days
    active_days_31 = sum(1 for d in recent_31 if d["contributionCount"] > 0)

    rank_letter, rank_ratio = compute_rank(total_contributions)
    radius = 40
    circ = 2 * 3.14159265 * radius
    dash_offset = circ * (1.0 - rank_ratio)

    ring_color = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    ring_track = theme["divider"] if is_light else ("#26262b" if is_mono else theme["surface"])
    accent = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"

    rows = [
        ("Total Contributions (1Y):", f"{total_contributions:,}"),
        ("Commits (1Y):", f"{total_commits:,}"),
        ("Active Days (31d):", f"{active_days_31} / {len(recent_31)}"),
        ("Public Repositories:", f"{public_repos}"),
        ("PRs / Issues:", f"{total_prs} / {total_issues}"),
    ]

    row_svg = []
    for idx, (label, value) in enumerate(rows):
        y = 73 + idx * 25
        row_svg.append(
            f'<circle cx="30" cy="{y - 4}" r="2.6" fill="{accent}"/>'
            f'<text x="42" y="{y}" fill="{theme["text_body"]}" font-size="13" font-weight="500">{html.escape(label)}</text>'
            f'<text x="306" y="{y}" text-anchor="end" fill="{theme["text"]}" font-size="13" font-weight="700">{html.escape(value)}</text>'
        )

    return f"""<svg width="495" height="195" viewBox="0 0 495 195" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Laxzo GitHub Stats">
  <rect x="0.75" y="0.75" width="493.5" height="193.5" rx="10" fill="{theme['card_bg']}" stroke="{theme['border']}" stroke-width="1.5"/>

  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif">
    <text x="26" y="36" fill="{theme['text']}" font-size="16" font-weight="700">Laxzo&apos;s GitHub Stats</text>
    {''.join(row_svg)}
  </g>

  <g transform="translate(402, 100)">
    <circle cx="0" cy="0" r="{radius}" stroke="{ring_track}" stroke-width="6" fill="none"/>
    <circle cx="0" cy="0" r="{radius}" stroke="{ring_color}" stroke-width="6" fill="none"
            stroke-linecap="round"
            stroke-dasharray="{circ:.2f}"
            stroke-dashoffset="{dash_offset:.2f}"
            transform="rotate(-90)"/>
    <text x="0" y="9" text-anchor="middle" fill="{theme['text']}" font-size="25" font-weight="700" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif">{html.escape(rank_letter)}</text>
  </g>

  <text x="402" y="164" text-anchor="middle" fill="{theme['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10">@{html.escape(username)}</text>
</svg>
"""


def render_specs_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Render clean fastfetch terminal card using official Arch Linux SVG vector logo."""
    paths = load_icon_paths()
    arch_d = paths.get("arch", "")
    width, height = 900, 240
    term_bg = theme["term_bg"]
    border = theme["border"]
    divider = theme["divider"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    text_body = theme["text_body"]
    muted = theme["muted"]

    palette = (
        ["#27272a", "#3f3f46", "#52525b", "#71717a", "#a1a1aa", "#d4d4d8", "#f4f4f5"]
        if is_mono and not is_light
        else (
            ["#18181b", "#3f3f46", "#52525b", "#71717a", "#a1a1aa", "#d4d4d8", "#e4e4e7"]
            if is_light
            else [theme["red"], theme["yellow"], theme["green"], theme["secondary"], theme["primary"], theme["accent"], theme["text"]]
        )
    )
    palette_rects = [
        f'<rect x="{214 + idx * 34}" y="202" width="26" height="10" rx="2.5" fill="{c}"/>'
        for idx, c in enumerate(palette)
    ]

    specs = [
        ("Desktop OS", "CachyOS (x86_64) · Linux kernel"),
        ("Tablet OS", "postmarketOS / Alpine (aarch64 · musl)"),
        ("Hardware", "MSI Vector 16 HX AI · Xiaomi Pad 6 (pipa)"),
        ("Compositor", "Hyprland (Wayland) · Velocity OS"),
        ("Shell / Term", "zsh, bash · kitty, foot"),
        ("Focus", "systemd tuning · ARM64 packaging · automation"),
    ]
    spec_svg = []
    for idx, (label, val) in enumerate(specs):
        y = 84 + idx * 19
        spec_svg.append(
            f'<text x="214" y="{y}" fill="{primary}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12" font-weight="700">{html.escape(label)}</text>'
            f'<text x="326" y="{y}" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">·</text>'
            f'<text x="342" y="{y}" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="12.5">{html.escape(val)}</text>'
        )

    if is_light:
        dot_colors = ("#a1a1aa", "#71717a", "#52525b")
    elif is_mono:
        dot_colors = ("#52525b", "#71717a", "#a1a1aa")
    else:
        dot_colors = (theme["red"], theme["yellow"], theme["green"])

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="System Specifications Fastfetch Card">
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="{term_bg}" stroke="{border}" stroke-width="1.5"/>

  <line x1="0" y1="36" x2="{width}" y2="36" stroke="{divider}" stroke-width="1"/>
  <circle cx="20" cy="18" r="4.5" fill="{dot_colors[0]}" opacity="0.9"/>
  <circle cx="36" cy="18" r="4.5" fill="{dot_colors[1]}" opacity="0.9"/>
  <circle cx="52" cy="18" r="4.5" fill="{dot_colors[2]}" opacity="0.9"/>
  <text x="{width / 2:.0f}" y="22" text-anchor="middle" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">laxzo@arch ~ fastfetch</text>

  <!-- Official Arch Linux vector logo -->
  <g transform="translate(56, 78) scale(4.6)">
    <path d="{arch_d}" fill="{primary}" opacity="0.92"/>
  </g>
  <line x1="188" y1="54" x2="188" y2="216" stroke="{divider}" stroke-width="1"/>

  <text x="214" y="60" fill="{primary}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13" font-weight="700">laxzo@workstation</text>
  <line x1="214" y1="68" x2="862" y2="68" stroke="{divider}" stroke-width="1"/>

  {''.join(spec_svg)}
  {''.join(palette_rects)}
</svg>
"""


def render_spotify_card_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Clean minimalist music card (no fake timestamp/typo)."""
    width, height = 440, 148
    card_bg = theme["card_bg"]
    border = theme["border"]
    divider = theme["divider"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    text_color = theme["text"]
    text_body = theme["text_body"]
    muted = theme["muted"]
    accent = primary if (is_mono or is_light) else "#1db954"

    eq_heights = [10, 18, 12, 22, 14, 8, 20, 12, 16, 9]
    eq_bars = []
    for idx, h in enumerate(eq_heights):
        bx = 122 + idx * 7
        dur = 1.1 + (idx % 4) * 0.25
        eq_bars.append(
            f'<rect x="{bx}" y="{118 - h}" width="4" height="{h}" rx="1.5" fill="{accent}" opacity="0.88">'
            f'<animate attributeName="height" values="{h};{max(4, h // 2)};{h}" dur="{dur:.2f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="y" values="{118 - h};{118 - max(4, h // 2)};{118 - h}" dur="{dur:.2f}s" repeatCount="indefinite"/>'
            f'</rect>'
        )

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Soundtrack Card">
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="{card_bg}" stroke="{border}" stroke-width="1.5"/>

  <rect x="20" y="30" width="88" height="88" rx="8" fill="{theme['surface']}" stroke="{border}" stroke-width="1"/>
  <circle cx="64" cy="74" r="30" fill="{theme['term_bg']}" stroke="{divider}" stroke-width="1.5"/>
  <circle cx="64" cy="74" r="24" fill="none" stroke="{theme['muted']}" stroke-width="0.7" opacity="0.45"/>
  <circle cx="64" cy="74" r="19" fill="none" stroke="{theme['muted']}" stroke-width="0.7" opacity="0.45"/>
  <circle cx="64" cy="74" r="14" fill="{theme['surface']}" stroke="{border}" stroke-width="1"/>
  <circle cx="64" cy="74" r="4.5" fill="{accent}"/>

  <g transform="translate(122, 28)">
    <g transform="scale(0.85)">
      <path d="M10 0C4.477 0 0 4.477 0 10c0 5.523 4.477 10 10 10s10-4.477 10-10c0-5.523-4.477-10-10-10zm4.586 14.424a.625.625 0 0 1-.86.208c-2.355-1.44-5.32-1.766-8.813-.967a.625.625 0 1 1-.278-1.22c3.818-.873 7.098-.507 9.743 1.118a.625.625 0 0 1 .208.861zm1.226-2.723a.782.782 0 0 1-1.077.257c-2.695-1.656-6.804-2.136-9.992-1.168a.781.781 0 1 1-.453-1.497c3.642-1.106 8.188-.574 11.265 1.331a.782.782 0 0 1 .257 1.077zm.105-2.835C12.69 6.91 7.375 6.732 4.292 7.669a.938.938 0 1 1-.543-1.794c3.54-1.074 9.42-.865 13.256 1.411a.938.938 0 1 1-.99 1.58z" fill="{accent}"/>
    </g>
    <text x="24" y="12.5" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" font-weight="600" letter-spacing="0.06em">SOUNDTRACK · CODING VIBE</text>
  </g>

  <text x="122" y="66" fill="{text_color}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="15" font-weight="700">Lo-Fi Beats &amp; Ambient</text>
  <text x="122" y="85" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="12">Late-night coding &amp; focus soundtrack</text>

  {''.join(eq_bars)}
  <text x="200" y="114" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">Spotify live sync ready</text>
</svg>
"""


def render_discord_card_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Clean Discord presence card with crisp avatar mark and balanced padding."""
    width, height = 440, 148
    card_bg = theme["card_bg"]
    border = theme["border"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    text_color = theme["text"]
    text_body = theme["text_body"]
    muted = theme["muted"]
    discord_color = primary if (is_mono or is_light) else "#5865f2"
    online_color = "#71717a" if is_light else ("#a1a1aa" if is_mono else "#23a55a")

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Discord Status Card">
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="{card_bg}" stroke="{border}" stroke-width="1.5"/>

  <!-- Monogram badge avatar -->
  <g transform="translate(20, 30)">
    <rect width="74" height="74" rx="16" fill="{theme['surface']}" stroke="{border}" stroke-width="1.5"/>
    <text x="37" y="46" text-anchor="middle" fill="{primary}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="24" font-weight="700">LX</text>
    <circle cx="64" cy="64" r="9" fill="{card_bg}"/>
    <circle cx="64" cy="64" r="5.5" fill="{online_color}"/>
  </g>

  <g transform="translate(114, 28)">
    <g transform="scale(0.75)">
      <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994.021-.041.001-.09-.041-.106a13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.929 1.793 8.18 1.793 12.061 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.894.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z" fill="{discord_color}"/>
    </g>
    <text x="26" y="12.5" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" font-weight="600" letter-spacing="0.06em">DISCORD · STATUS</text>
  </g>

  <text x="114" y="66" fill="{text_color}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="15" font-weight="700">Laxzo</text>
  <text x="166" y="66" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">@jnp101</text>

  <rect x="114" y="79" width="304" height="27" rx="6" fill="{theme['surface']}" stroke="{border}" stroke-width="1"/>
  <text x="126" y="96.5" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="11.5">Tinkering with Linux, Wayland &amp; scripts</text>

  <circle cx="118" cy="121" r="2.8" fill="{online_color}"/>
  <text x="126" y="124.5" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">Lanyard live sync ready</text>
</svg>
"""


def render_activity_graph_svg(username: str, user: dict, theme: dict, is_mono: bool, is_light: bool = False) -> str:
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    recent = days[-31:] if len(days) >= 31 else days
    if not recent:
        recent = [{"date": "2026-01-01", "contributionCount": 0}]

    width, height = 900, 260
    pad_l, pad_r, pad_t, pad_b = 58, 30, 54, 46
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    counts = [d["contributionCount"] for d in recent]
    max_val = max(counts) if max(counts) > 0 else 4
    # Always choose a multiple of 4 so the 5 horizontal grid ticks are exact clean integers
    step = 1 if max_val <= 12 else (2 if max_val <= 24 else 4)
    tick_step = max(1, ((max_val + 4 * step - 1) // (4 * step)) * step)
    y_max = tick_step * 4

    n = len(recent)
    pts: list[tuple[float, float]] = []
    for idx, d in enumerate(recent):
        x = pad_l + (idx / max(n - 1, 1)) * plot_w
        y = pad_t + plot_h - (d["contributionCount"] / y_max) * plot_h
        pts.append((x, y))

    line_parts = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
    y_base = pad_t + plot_h
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        xm = (x0 + x1) / 2.0
        line_parts.append(f"C {xm:.2f} {y0:.2f}, {xm:.2f} {y1:.2f}, {x1:.2f} {y1:.2f}")
    line_d = " ".join(line_parts)
    area_d = f"{line_d} L {pts[-1][0]:.2f} {y_base:.2f} L {pts[0][0]:.2f} {y_base:.2f} Z"

    line_color = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    area_color = theme["primary"] if (is_light or not is_mono) else "#e4e4e7"
    point_fill = theme["card_bg"]
    grid_color = theme["divider"]
    text_color = theme["text"]
    muted = theme["muted"]

    grid_svg = []
    for tick_i in range(5):
        val = tick_step * tick_i
        y = pad_t + plot_h - (tick_i / 4.0) * plot_h
        grid_svg.append(
            f'<line x1="{pad_l}" y1="{y:.2f}" x2="{width - pad_r}" y2="{y:.2f}" stroke="{grid_color}" stroke-width="1"/>'
            f'<text x="{pad_l - 10}" y="{y + 4:.2f}" text-anchor="end" fill="{muted}" font-size="10.5">{val}</text>'
        )

    x_labels = []
    for idx, d in enumerate(recent):
        x = pts[idx][0]
        grid_svg.append(
            f'<line x1="{x:.2f}" y1="{pad_t}" x2="{x:.2f}" y2="{y_base:.2f}" stroke="{grid_color}" stroke-opacity="0.55" stroke-width="1"/>'
        )
        day_num = d["date"].split("-")[-1].lstrip("0") or "0"
        x_labels.append(
            f'<text x="{x:.2f}" y="{y_base + 18:.2f}" text-anchor="middle" fill="{muted}" font-size="9.5">{html.escape(day_num)}</text>'
        )

    dots = [
        f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3.2" fill="{point_fill}" stroke="{line_color}" stroke-width="1.8"/>'
        for x, y in pts
    ]

    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d UTC")

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Laxzo Contribution Graph">
  <defs>
    <linearGradient id="area-grad" x1="0" y1="{pad_t}" x2="0" y2="{y_base}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{area_color}" stop-opacity="{0.22 if (is_mono or is_light) else 0.28}"/>
      <stop offset="100%" stop-color="{area_color}" stop-opacity="0.01"/>
    </linearGradient>
  </defs>

  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="{theme['card_bg']}" stroke="{theme['border']}" stroke-width="1.5"/>

  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif">
    <text x="{width / 2:.0f}" y="29" text-anchor="middle" fill="{text_color}" font-size="14.5" font-weight="600">Laxzo&apos;s Contribution Graph</text>
    <text x="{width - pad_r}" y="29" text-anchor="end" fill="{theme['dim']}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">last 31 days · {html.escape(updated_at)}</text>

    {''.join(grid_svg)}
    {''.join(x_labels)}

    <text x="{pad_l + plot_w / 2:.1f}" y="{height - 10}" text-anchor="middle" fill="{muted}" font-size="10.5">Days</text>
    <text transform="translate(18, {pad_t + plot_h / 2:.1f}) rotate(-90)" text-anchor="middle" fill="{muted}" font-size="10.5">Contributions</text>

    <path d="{area_d}" fill="url(#area-grad)"/>
    <path d="{line_d}" fill="none" stroke="{line_color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
    {''.join(dots)}
  </g>
</svg>
"""


def render_repo_card_svg(
    repo_meta: dict,
    live_node: dict | None,
    theme: dict,
    is_mono: bool,
    is_light: bool = False,
) -> str:
    width, height = 440, 132
    card_bg = theme["card_bg"]
    border = theme["border"]
    surface = theme["surface"]
    text_color = theme["text"]
    text_body = theme["text_body"]
    muted = theme["muted"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"

    name = repo_meta["name"]
    raw_desc = ((live_node or {}).get("description") or "").strip() or repo_meta["description"]
    wrapped = textwrap.wrap(raw_desc, width=56)
    if len(wrapped) > 2:
        line1 = wrapped[0]
        line2 = wrapped[1][:53].rstrip() + "..."
    elif len(wrapped) == 2:
        line1, line2 = wrapped[0], wrapped[1]
    elif len(wrapped) == 1:
        line1, line2 = wrapped[0], ""
    else:
        line1, line2 = "", ""

    live_lang = ((live_node or {}).get("primaryLanguage") or {}).get("name")
    lang = live_lang or repo_meta["language"]
    if is_mono or is_light:
        lang_color = primary
    else:
        lang_map = {
            "Shell": theme["green"],
            "C++": theme["primary"],
            "C": theme["secondary"],
            "Python": theme["yellow"],
        }
        lang_color = lang_map.get(lang, theme["accent"])

    stars = int((live_node or {}).get("stargazerCount") or 0)
    forks = int((live_node or {}).get("forkCount") or 0)

    pills_svg = []
    px = 20 + 12 + len(lang) * 6.8 + 16
    for tag in repo_meta.get("tags", [])[:3]:
        pw = max(34, int(len(tag) * 6.4 + 14))
        pills_svg.append(
            f'<rect x="{px:.1f}" y="97" width="{pw}" height="18" rx="4" fill="{surface}" stroke="{border}" stroke-width="1"/>'
            f'<text x="{px + pw / 2:.1f}" y="109" text-anchor="middle" fill="{muted}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">{html.escape(tag)}</text>'
        )
        px += pw + 6

    counts_parts = []
    if stars > 0:
        counts_parts.append(f"★ {stars}")
    if forks > 0:
        counts_parts.append(f"⑂ {forks}")
    counts_text = "  ".join(counts_parts)

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(name)} repository card">
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="{card_bg}" stroke="{border}" stroke-width="1.5"/>

  <g transform="translate(20, 20)">
    <path fill-rule="evenodd" d="M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 1 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 0 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 0 1 1-1h8zM5 12.25v3.25a.25.25 0 0 0 .4.2l1.45-1.087a.25.25 0 0 1 .3 0L8.6 15.7a.25.25 0 0 0 .4-.2v-3.25a.25.25 0 0 0-.25-.25h-3.5a.25.25 0 0 0-.25.25z" fill="{primary}"/>
  </g>
  <text x="44" y="32" fill="{text_color}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="14.5" font-weight="700">{html.escape(name)}</text>

  <text x="20" y="57" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="12">{html.escape(line1)}</text>
  <text x="20" y="75" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="12">{html.escape(line2)}</text>

  <circle cx="25" cy="106" r="4.5" fill="{lang_color}"/>
  <text x="35" y="109.5" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">{html.escape(lang)}</text>
  {''.join(pills_svg)}
  <text x="420" y="109.5" text-anchor="end" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">{html.escape(counts_text)}</text>
</svg>
"""


def render_divider_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    width, height = 900, 22
    border = theme["border"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-hidden="true">
  <defs>
    <linearGradient id="div-left" x1="0" y1="0" x2="424" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{border}" stop-opacity="0"/>
      <stop offset="100%" stop-color="{border}" stop-opacity="0.95"/>
    </linearGradient>
    <linearGradient id="div-right" x1="476" y1="0" x2="{width}" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{border}" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="{border}" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <line x1="0" y1="11" x2="424" y2="11" stroke="url(#div-left)" stroke-width="1.2"/>
  <line x1="476" y1="11" x2="{width}" y2="11" stroke="url(#div-right)" stroke-width="1.2"/>
  <polygon points="450,6 455,11 450,16 445,11" fill="none" stroke="{primary}" stroke-opacity="0.7" stroke-width="1.2"/>
  <circle cx="436" cy="11" r="1.6" fill="{border}"/>
  <circle cx="464" cy="11" r="1.6" fill="{border}"/>
</svg>
"""


def render_footer_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    width, height = 900, 72
    if is_light:
        bg = "#fafafa"
        far_hill = "#e4e4e7"
        mid_hill = "#d4d4d8"
        near_hill = "#a1a1aa"
        text_color = "#52525b"
    elif is_mono:
        bg = theme["card_bg"]
        far_hill = "#141418"
        mid_hill = "#1c1c21"
        near_hill = "#27272d"
        text_color = "#a1a1aa"
    else:
        bg = theme["card_bg"]
        far_hill = theme["surface"]
        mid_hill = theme["term_bg"]
        near_hill = theme["bg_end"]
        text_color = theme["muted"]

    caption = "Laxzo (@JNP101) · linux, arm64 & wayland"
    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Profile Footer">
  <defs>
    <clipPath id="footer-clip">
      <rect width="{width}" height="{height}" rx="10"/>
    </clipPath>
  </defs>
  <g clip-path="url(#footer-clip)">
    <rect width="{width}" height="{height}" fill="{bg}"/>
    <path d="M0 54 C140 38, 290 42, 450 52 C610 62, 760 38, 900 48 L900 {height} L0 {height} Z" fill="{far_hill}" opacity="0.7"/>
    <path d="M0 60 C180 46, 340 54, 480 58 C640 62, 780 48, 900 56 L900 {height} L0 {height} Z" fill="{mid_hill}" opacity="0.85"/>
    <path d="M0 66 C220 56, 420 64, 640 58 C760 55, 840 60, 900 63 L900 {height} L0 {height} Z" fill="{near_hill}" opacity="0.9"/>
    <text x="450" y="33" text-anchor="middle" fill="{text_color}" font-family="ui-monospace, 'JetBrains Mono', SFMono-Regular, Menlo, monospace" font-size="11.5">{html.escape(caption)}</text>
    <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="10" fill="none" stroke="{theme['border']}" stroke-width="1.5"/>
  </g>
</svg>
"""


def postprocess_3d_svg(svg_path: Path, theme: dict) -> bool:
    """Apply rounded border clip and theme-harmonized pie colors idempotently to profile-3d-contrib SVGs."""
    if not svg_path.exists():
        return False
    raw = svg_path.read_text(encoding="utf-8")

    # Strip any previous post-processing wrapper/defs so re-running is idempotent
    raw = re.sub(r'<defs id="jnp101-3d-defs">.*?</defs>', "", raw, flags=re.DOTALL)
    raw = re.sub(r'<g id="card-clip-3d-wrap"[^>]*>', "", raw)
    raw = raw.replace('</g><rect id="card-border-3d"', "<rect id=\"card-border-3d\"")
    raw = re.sub(r'<rect id="card-border-3d"[^>]*/>', "", raw)

    style_end_idx = raw.find("</style>")
    if style_end_idx == -1:
        return False
    head_end = style_end_idx + len("</style>")
    head = raw[:head_end]
    tail_idx = raw.rfind("</svg>")
    if tail_idx == -1:
        return False
    body = raw[head_end:tail_idx]
    tail = raw[tail_idx:]

    pie_colors = theme.get("pie_colors") or ["#f4f4f5", "#a1a1aa", "#71717a", "#52525b", "#3f3f46"]
    seen_hex: dict[str, str] = {}

    def replace_hex(match: re.Match[str]) -> str:
        orig = match.group(0)
        key = orig.lower()
        if key not in seen_hex:
            seen_hex[key] = pie_colors[len(seen_hex) % len(pie_colors)]
        return seen_hex[key]

    body = re.sub(r"#[0-9a-fA-F]{6}", replace_hex, body)

    defs_block = (
        '<defs id="jnp101-3d-defs">'
        '<clipPath id="card-clip-3d"><rect x="0" y="0" width="1280" height="850" rx="10"/></clipPath>'
        "</defs>"
    )
    border_rect = (
        f'<rect id="card-border-3d" x="0.75" y="0.75" width="1278.5" height="848.5" '
        f'rx="10" fill="none" stroke="{theme["border"]}" stroke-width="1.5"/>'
    )
    out = f'{head}{defs_block}<g id="card-clip-3d-wrap" clip-path="url(#card-clip-3d)">{body}</g>{border_rect}{tail}'
    svg_path.write_text(out, encoding="utf-8")
    return True


def write_3d_settings(theme: dict, is_mono: bool) -> None:
    dark_cfg = {
        "fileName": "profile-3d-dark.svg",
        "type": "normal",
        "backgroundColor": theme["card_bg"],
        "foregroundColor": theme["text"],
        "strongColor": "#f4f4f5" if is_mono else theme["primary"],
        "weakColor": theme["muted"],
        "radarColor": "#f4f4f5" if is_mono else theme["secondary"],
        "growingAnimation": False,
        "contribColors": theme["contrib_3d"],
    }
    light_cfg = {
        "fileName": "profile-3d-light.svg",
        "type": "normal",
        "backgroundColor": LIGHT_THEME["card_bg"],
        "foregroundColor": LIGHT_THEME["text"],
        "strongColor": LIGHT_THEME["primary"],
        "weakColor": LIGHT_THEME["muted"],
        "radarColor": LIGHT_THEME["secondary"],
        "growingAnimation": False,
        "contribColors": LIGHT_THEME["contrib_3d"],
    }
    (ASSETS_DIR / "3d-settings.json").write_text(
        json.dumps([dark_cfg, light_cfg], indent=2) + "\n", encoding="utf-8"
    )


def render_readme(theme_key: str, theme: dict, activity_md: str) -> str:
    tmpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    is_mono = theme_key == "monochrome"
    badge_color = "050507" if is_mono else theme["bg"].lstrip("#")
    replacements = {
        "{{THEME_KEY}}": theme_key,
        "{{THEME_LABEL}}": theme["label"],
        "{{BG_HEX}}": badge_color,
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
        "{{LIGHT_BG_HEX}}": LIGHT_THEME["bg"].lstrip("#"),
        "{{LIGHT_BORDER_HEX}}": LIGHT_THEME["border"].lstrip("#"),
        "{{LIGHT_DIVIDER_HEX}}": LIGHT_THEME["divider"].lstrip("#"),
        "{{LIGHT_TEXT_HEX}}": LIGHT_THEME["text"].lstrip("#"),
        "{{LIGHT_MUTED_HEX}}": LIGHT_THEME["muted"].lstrip("#"),
        "{{LIGHT_PRIMARY_HEX}}": LIGHT_THEME["primary"].lstrip("#"),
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
        candidate = "monochrome"
    return candidate


def write_decorative_assets(
    out_dir: Path,
    username: str,
    theme: dict,
    is_mono: bool,
    is_light: bool,
    repo_lookup: dict[str, dict] | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "banner.svg").write_text(
        render_banner_svg(username, theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "astronaut.svg").write_text(
        render_astronaut_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "tech-stack.svg").write_text(
        render_tech_stack_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "specs.svg").write_text(
        render_specs_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "divider.svg").write_text(
        render_divider_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "footer.svg").write_text(
        render_footer_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    lookup = repo_lookup or {}
    for repo_meta in FEATURED_REPOS:
        rname = repo_meta["name"]
        (out_dir / f"repo-{rname}.svg").write_text(
            render_repo_card_svg(
                repo_meta,
                lookup.get(rname),
                theme,
                is_mono,
                is_light=is_light,
            ),
            encoding="utf-8",
        )


def write_asset_set(out_dir: Path, username: str, user: dict, theme: dict, is_mono: bool, is_light: bool) -> None:
    repo_lookup = {
        n["name"]: n
        for n in (user.get("repositories", {}).get("nodes") or [])
        if n.get("name")
    }
    write_decorative_assets(out_dir, username, theme, is_mono, is_light, repo_lookup=repo_lookup)
    (out_dir / "stats-card.svg").write_text(
        render_stats_svg(username, user, theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "activity-graph.svg").write_text(
        render_activity_graph_svg(username, user, theme, is_mono, is_light=is_light), encoding="utf-8"
    )


def extract_existing_activity() -> str:
    if not README_PATH.exists():
        return "- Quiet on the public feed for now."
    content = README_PATH.read_text(encoding="utf-8")
    m = re.search(
        r"<!--START_SECTION:activity-->\s*(.*?)\s*<!--END_SECTION:activity-->",
        content,
        flags=re.DOTALL,
    )
    if m and m.group(1).strip():
        return m.group(1).strip()
    return "- Quiet on the public feed for now."


def postprocess_all_3d(theme: dict) -> None:
    contrib_dir = ROOT_DIR / "profile-3d-contrib"
    postprocess_3d_svg(contrib_dir / "profile-3d-dark.svg", theme)
    postprocess_3d_svg(contrib_dir / "profile-3d-light.svg", LIGHT_THEME)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--theme", default=os.environ.get("PROFILE_THEME", "keep-current"))
    parser.add_argument(
        "--postprocess-3d",
        action="store_true",
        help="Post-process profile-3d-contrib SVGs (rounded clip + theme pie colors) without fetching GitHub API.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Regenerate decorative SVGs, repo cards, 3d-settings, 3d post-processing, and README.md without GitHub API.",
    )
    args = parser.parse_args()

    username = os.environ.get("GITHUB_ACTOR", "JNP101")
    theme_key = resolve_theme_key(args.theme)
    theme = THEMES[theme_key]
    is_mono = theme_key == "monochrome"

    if args.postprocess_3d:
        postprocess_all_3d(theme)
        print(f"Post-processed 3D contribution SVGs with theme: {theme_key}")
        return

    if args.offline:
        write_decorative_assets(ASSETS_DIR, username, theme, is_mono=is_mono, is_light=False)
        write_decorative_assets(LIGHT_ASSETS_DIR, username, LIGHT_THEME, is_mono=True, is_light=True)
        write_3d_settings(theme, is_mono=is_mono)
        postprocess_all_3d(theme)
        THEME_FILE.write_text(theme_key + "\n", encoding="utf-8")
        activity_md = extract_existing_activity()
        README_PATH.write_text(render_readme(theme_key, theme, activity_md), encoding="utf-8")
        print(f"Generated offline profile assets and README.md with theme: {theme_key}")
        return

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN or GH_TOKEN environment variable is required.")

    def write_github_output() -> None:
        gh_output = os.environ.get("GITHUB_OUTPUT")
        if gh_output:
            with open(gh_output, "a", encoding="utf-8") as f:
                f.write(f"theme_key={theme_key}\n")
                f.write(f"snake_color={theme['snake_color']}\n")
                f.write(f"snake_dots={theme['snake_dots']}\n")
                f.write(f"light_snake_color={LIGHT_THEME['snake_color']}\n")
                f.write(f"light_snake_dots={LIGHT_THEME['snake_dots']}\n")

    try:
        user = fetch_github_stats(username, token)
    except Exception as exc:
        if args.theme == "keep-current" and (ASSETS_DIR / "stats-card.svg").exists():
            print(
                f"Warning: failed to fetch GitHub stats ({type(exc).__name__}); "
                "keeping existing profile assets.",
                file=sys.stderr,
            )
            write_github_output()
            return
        raise

    activity_md = fetch_recent_activity(username, token, limit=6)

    write_asset_set(ASSETS_DIR, username, user, theme, is_mono=is_mono, is_light=False)
    write_asset_set(LIGHT_ASSETS_DIR, username, user, LIGHT_THEME, is_mono=True, is_light=True)
    write_3d_settings(theme, is_mono=is_mono)

    THEME_FILE.write_text(theme_key + "\n", encoding="utf-8")
    README_PATH.write_text(render_readme(theme_key, theme, activity_md), encoding="utf-8")

    write_github_output()

    print(f"Generated profile assets and README.md with theme: {theme_key}")


if __name__ == "__main__":
    main()
