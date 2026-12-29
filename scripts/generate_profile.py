#!/usr/bin/env python3
"""Generate themed dark + light SVG assets and README.md for JNP101 GitHub profile."""

from __future__ import annotations

import argparse
import html
import json
import os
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
          color
        }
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
FEATURED_REPOS = [
    "pipa-pmos-config",
    "pipa-apk-repo",
    "velocity-desktop",
    "ios-pipa",
]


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


def compute_longest_streak(days: list[dict]) -> int:
    best = 0
    cur = 0
    for d in days:
        if d["contributionCount"] > 0:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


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


def render_stats_svg(username: str, user: dict, theme: dict, is_mono: bool, is_light: bool = False) -> str:
    contrib = user["contributionsCollection"]
    total_contributions = contrib["contributionCalendar"]["totalContributions"]
    total_commits = contrib["totalCommitContributions"]
    total_prs = contrib["totalPullRequestContributions"]
    total_issues = contrib["totalIssueContributions"]
    public_repos = user["repositories"]["totalCount"]
    weeks = contrib["contributionCalendar"]["weeks"]
    all_days = [d for w in weeks for d in w["contributionDays"]]
    recent_31 = all_days[-31:] if len(all_days) >= 31 else all_days
    active_days_31 = sum(1 for d in recent_31 if d["contributionCount"] > 0)

    rank_letter, rank_ratio = compute_rank(total_contributions)
    radius = 38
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
        y = 74 + idx * 25
        row_svg.append(
            f'<circle cx="28" cy="{y - 4}" r="2.6" fill="{accent}"/>'
            f'<text x="40" y="{y}" fill="{theme["text_body"]}" font-size="13" font-weight="500">{html.escape(label)}</text>'
            f'<text x="278" y="{y}" text-anchor="end" fill="{theme["text"]}" font-size="13" font-weight="700">{html.escape(value)}</text>'
        )

    return f"""<svg width="450" height="195" viewBox="0 0 450 195" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Laxzo GitHub Stats">
  <rect x="0.75" y="0.75" width="448.5" height="193.5" rx="6" fill="{theme['card_bg']}" stroke="{theme['border']}" stroke-width="1.5"/>

  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif">
    <text x="24" y="36" fill="{theme['text']}" font-size="16" font-weight="700">Laxzo&apos;s GitHub Stats</text>
    {''.join(row_svg)}
  </g>

  <g transform="translate(366, 102)">
    <circle cx="0" cy="0" r="{radius}" stroke="{ring_track}" stroke-width="6" fill="none"/>
    <circle cx="0" cy="0" r="{radius}" stroke="{ring_color}" stroke-width="6" fill="none"
            stroke-linecap="round"
            stroke-dasharray="{circ:.2f}"
            stroke-dashoffset="{dash_offset:.2f}"
            transform="rotate(-90)"/>
    <text x="0" y="9" text-anchor="middle" fill="{theme['text']}" font-size="24" font-weight="700" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif">{html.escape(rank_letter)}</text>
  </g>

  <text x="366" y="164" text-anchor="middle" fill="{theme['muted']}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">@{html.escape(username)}</text>
</svg>
"""


def render_specs_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Render Neofetch / Fastfetch terminal system specifications card."""
    width, height = 900, 246
    term_bg = theme["term_bg"]
    border = theme["border"]
    divider = theme["divider"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    secondary = theme["secondary"] if (is_light or not is_mono) else "#d4d4d8"
    accent = theme["accent"] if (is_light or not is_mono) else "#a1a1aa"
    text_color = theme["text"]
    text_body = theme["text_body"]
    muted = theme["muted"]

    # Arch / Linux ASCII Art stylized
    ascii_lines = [
        "       /\\       ",
        "      /  \\      ",
        "     /\\   \\     ",
        "    /      \\    ",
        "   /   ,,   \\   ",
        "  /   |  |  -\\  ",
        " /_-''    ''-_\\ ",
    ]
    ascii_svg = []
    for idx, line in enumerate(ascii_lines):
        y = 80 + idx * 20
        ascii_svg.append(
            f'<text x="50" y="{y}" fill="{primary}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="14" font-weight="700">{html.escape(line)}</text>'
        )

    # Color palette blocks (classic terminal)
    color_blocks = [
        theme["red"],
        theme["yellow"],
        theme["green"],
        theme["secondary"],
        theme["primary"],
        theme["accent"],
        "#ffffff" if not is_light else "#18181b",
    ]
    palette_rects = []
    for idx, c in enumerate(color_blocks):
        bx = 220 + idx * 36
        palette_rects.append(
            f'<rect x="{bx}" y="212" width="30" height="12" rx="3" fill="{c}"/>'
        )

    specs = [
        ("OS", "CachyOS x86_64 / postmarketOS aarch64"),
        ("Host", "MSI Vector 16 HX AI / Xiaomi Pad 6 (SM8250-AC)"),
        ("Kernel", "Linux 7.3.x-cachyos / XNU bring-up experiments"),
        ("WM / Compositor", "Hyprland 0.57 (Wayland) / Velocity OS Desktop"),
        ("Shell & Term", "bash, zsh / kitty, alacritty, foot"),
        ("Hardware", "Intel Ultra 7 255HX + RTX 5070 Ti / SD870 + Adreno 650"),
        ("Focus Areas", "Kernel/driver tuning, Wayland compositors, ARM64 packaging"),
    ]

    spec_svg = []
    for idx, (label, val) in enumerate(specs):
        y = 72 + idx * 19
        spec_svg.append(
            f'<text x="220" y="{y}" fill="{primary}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12" font-weight="700">{html.escape(label)}:</text>'
            f'<text x="360" y="{y}" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Inter, sans-serif" font-size="12">{html.escape(val)}</text>'
        )

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="System Specifications Neofetch Card">
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="8" fill="{term_bg}" stroke="{border}" stroke-width="1.5"/>

  <!-- Terminal header bar -->
  <line x1="0" y1="36" x2="{width}" y2="36" stroke="{divider}" stroke-width="1"/>
  <circle cx="20" cy="18" r="4.5" fill="{theme['red']}" opacity="0.85"/>
  <circle cx="36" cy="18" r="4.5" fill="{theme['yellow']}" opacity="0.85"/>
  <circle cx="52" cy="18" r="4.5" fill="{theme['green']}" opacity="0.85"/>
  <text x="{width / 2:.0f}" y="22" text-anchor="middle" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11.5">fastfetch --structure OS:Host:Kernel:DE:WM:CPU:GPU</text>

  <!-- Title prompt -->
  <text x="220" y="52" fill="{primary}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13" font-weight="700">laxzo@LaxzoCachy</text>
  <text x="354" y="52" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13">-----------------</text>

  <!-- ASCII Art -->
  {''.join(ascii_svg)}

  <!-- Specs details -->
  {''.join(spec_svg)}

  <!-- Terminal palette strip -->
  {''.join(palette_rects)}
</svg>
"""


def render_spotify_card_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Render modern Spotify / Currently Playing aesthetic card."""
    width, height = 440, 160
    card_bg = theme["card_bg"]
    border = theme["border"]
    divider = theme["divider"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    text_color = theme["text"]
    text_body = theme["text_body"]
    muted = theme["muted"]
    spotify_green = "#1db954" if not (is_mono or is_light) else primary

    # Equalizer animation bars
    eq_heights = [12, 22, 16, 26, 18, 10, 24, 14, 20, 8]
    eq_bars = []
    for idx, h in enumerate(eq_heights):
        bx = 20 + idx * 6
        dur = 1.1 + (idx % 4) * 0.25
        eq_bars.append(
            f'<rect x="{bx}" y="{134 - h}" width="3.5" height="{h}" rx="1.5" fill="{spotify_green}">'
            f'<animate attributeName="height" values="{h};{h // 2 + 3};{h}" dur="{dur:.2f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="y" values="{134 - h};{134 - (h // 2 + 3)};{134 - h}" dur="{dur:.2f}s" repeatCount="indefinite"/>'
            f'</rect>'
        )

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Spotify Now Playing Card">
  <defs>
    <linearGradient id="spot-cover-grad" x1="20" y1="20" x2="105" y2="105" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{theme['surface']}"/>
      <stop offset="100%" stop-color="{theme['term_bg']}"/>
    </linearGradient>
  </defs>

  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="8" fill="{card_bg}" stroke="{border}" stroke-width="1.5"/>

  <!-- Album cover square with vinyl record motif -->
  <rect x="20" y="20" width="85" height="85" rx="6" fill="url(#spot-cover-grad)" stroke="{border}" stroke-width="1"/>
  <circle cx="62.5" cy="62.5" r="28" fill="{theme['term_bg']}" stroke="{divider}" stroke-width="1.5"/>
  <circle cx="62.5" cy="62.5" r="14" fill="{theme['surface']}" stroke="{border}" stroke-width="1"/>
  <circle cx="62.5" cy="62.5" r="4" fill="{primary}"/>

  <!-- Spotify Header -->
  <g transform="translate(122, 22)">
    <path d="M10 0C4.477 0 0 4.477 0 10c0 5.523 4.477 10 10 10s10-4.477 10-10c0-5.523-4.477-10-10-10zm4.586 14.424a.625.625 0 0 1-.86.208c-2.355-1.44-5.32-1.766-8.813-.967a.625.625 0 1 1-.278-1.22c3.818-.873 7.098-.507 9.743 1.118a.625.625 0 0 1 .208.861zm1.226-2.723a.782.782 0 0 1-1.077.257c-2.695-1.656-6.804-2.136-9.992-1.168a.781.781 0 1 1-.453-1.497c3.642-1.106 8.188-.574 11.265 1.331a.782.782 0 0 1 .257 1.077zm.105-2.835C12.69 6.91 7.375 6.732 4.292 7.669a.938.938 0 1 1-.543-1.794c3.54-1.074 9.42-.865 13.256 1.411a.938.938 0 1 1-.99 1.58z" fill="{spotify_green}"/>
    <text x="30" y="14" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" font-weight="600" letter-spacing="0.08em">SPOTIFY · RECENTLY PLAYED</text>
  </g>

  <!-- Track Title & Artist -->
  <text x="122" y="60" fill="{text_color}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif" font-size="14.5" font-weight="700">Lo-Fi Coding Beats &amp; Ambient</text>
  <text x="122" y="78" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif" font-size="12">Laxzo &apos;s Daily Soundtrack</text>

  <!-- Progress bar -->
  <rect x="122" y="94" width="298" height="4" rx="2" fill="{theme['surface']}"/>
  <rect x="122" y="94" width="186" height="4" rx="2" fill="{spotify_green}"/>
  <text x="122" y="112" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10">2:18</text>
  <text x="420" y="112" text-anchor="end" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10">3:42</text>

  <!-- Live Equalizer waves -->
  {''.join(eq_bars)}
  <text x="90" y="132" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">Playing on repeat</text>
</svg>
"""


def render_discord_card_svg(theme: dict, is_mono: bool, is_light: bool = False) -> str:
    """Render Discord status & presence card."""
    width, height = 440, 160
    card_bg = theme["card_bg"]
    border = theme["border"]
    divider = theme["divider"]
    primary = theme["primary"] if (is_light or not is_mono) else "#f4f4f5"
    text_color = theme["text"]
    text_body = theme["text_body"]
    muted = theme["muted"]
    discord_blurple = "#5865f2" if not (is_mono or is_light) else primary
    online_green = "#23a55a" if not (is_mono or is_light) else primary

    return f"""<svg width="{width}" height="{height}" viewBox="0 0 440 160" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Discord Status Card">
  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="8" fill="{card_bg}" stroke="{border}" stroke-width="1.5"/>

  <!-- Avatar with online dot -->
  <g transform="translate(20, 20)">
    <rect width="64" height="64" rx="32" fill="{theme['surface']}" stroke="{border}" stroke-width="1.5"/>
    <!-- Stylized pixel avatar silhouette -->
    <circle cx="32" cy="27" r="13" fill="{primary}"/>
    <!-- Visor/shades -->
    <rect x="23" y="24" width="18" height="6" rx="2" fill="{theme['term_bg']}"/>
    <circle cx="32" cy="48" r="17" fill="{primary}"/>
    <!-- Status badge ring -->
    <circle cx="52" cy="52" r="8" fill="{card_bg}"/>
    <circle cx="52" cy="52" r="6" fill="{online_green}"/>
  </g>

  <!-- Discord Brand Header -->
  <g transform="translate(100, 22)">
    <svg x="0" y="0" width="18" height="18" viewBox="0 0 24 24" fill="{discord_blurple}">
      <path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994.021-.041.001-.09-.041-.106a13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.929 1.793 8.18 1.793 12.061 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.894.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/>
    </svg>
    <text x="26" y="14" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" font-weight="600" letter-spacing="0.08em">DISCORD · ACTIVE</text>
  </g>

  <!-- Username & Tag -->
  <text x="100" y="60" fill="{text_color}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif" font-size="15" font-weight="700">Laxzo</text>
  <text x="156" y="60" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12">@jnp101</text>

  <!-- Status pill -->
  <rect x="100" y="74" width="320" height="26" rx="5" fill="{theme['surface']}" stroke="{border}" stroke-width="1"/>
  <text x="110" y="91" fill="{text_body}" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif" font-size="11.5">⚡ Tinkering with Linux kernels &amp; Wayland compositors</text>

  <!-- Rich presence footer -->
  <circle cx="28" cy="128" r="3" fill="{online_green}"/>
  <text x="38" y="132" fill="{online_green}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" font-weight="600">Online</text>
  <text x="86" y="132" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">·</text>
  <text x="98" y="132" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">VS Code / Terminal Session</text>
</svg>
"""


def render_activity_graph_svg(username: str, user: dict, theme: dict, is_mono: bool, is_light: bool = False) -> str:
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    recent = days[-31:] if len(days) >= 31 else days
    if not recent:
        recent = [{"date": "2026-01-01", "contributionCount": 0}]

    width, height = 900, 270
    pad_l, pad_r, pad_t, pad_b = 58, 30, 56, 46
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    counts = [d["contributionCount"] for d in recent]
    max_val = max(counts) if max(counts) > 0 else 4
    if max_val <= 5:
        y_max = 5
    elif max_val <= 10:
        y_max = 10
    else:
        step = 5 if max_val <= 30 else 10
        y_max = ((max_val + step - 1) // step) * step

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
        val = (y_max * tick_i) / 4.0
        y = pad_t + plot_h - (tick_i / 4.0) * plot_h
        grid_svg.append(
            f'<line x1="{pad_l}" y1="{y:.2f}" x2="{width - pad_r}" y2="{y:.2f}" stroke="{grid_color}" stroke-width="1"/>'
            f'<text x="{pad_l - 10}" y="{y + 4:.2f}" text-anchor="end" fill="{muted}" font-size="10.5">{int(round(val))}</text>'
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

  <rect x="0.75" y="0.75" width="{width - 1.5}" height="{height - 1.5}" rx="6" fill="{theme['card_bg']}" stroke="{theme['border']}" stroke-width="1.5"/>

  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif">
    <text x="{width / 2:.0f}" y="30" text-anchor="middle" fill="{text_color}" font-size="14.5" font-weight="600">Laxzo&apos;s Contribution Graph</text>
    <text x="{width - pad_r}" y="30" text-anchor="end" fill="{theme['dim']}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">last 31 days · {html.escape(updated_at)}</text>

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


def write_3d_settings(theme: dict, is_mono: bool) -> None:
    dark_cfg = {
        "fileName": "profile-3d-dark.svg",
        "type": "normal",
        "backgroundColor": theme["card_bg"],
        "foregroundColor": theme["text"],
        "strongColor": "#f4f4f5" if is_mono else theme["primary"],
        "weakColor": theme["muted"],
        "radarColor": "#f4f4f5" if is_mono else theme["secondary"],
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
        "{{LIGHT_BG_HEX}}": LIGHT_THEME["bg"].lstrip("#"),
        "{{LIGHT_BORDER_HEX}}": LIGHT_THEME["border"].lstrip("#"),
        "{{LIGHT_DIVIDER_HEX}}": LIGHT_THEME["divider"].lstrip("#"),
        "{{LIGHT_TEXT_HEX}}": LIGHT_THEME["text"].lstrip("#"),
        "{{LIGHT_MUTED_HEX}}": LIGHT_THEME["muted"].lstrip("#"),
        "{{LIGHT_PRIMARY_HEX}}": LIGHT_THEME["primary"].lstrip("#"),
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
        candidate = "monochrome"
    return candidate


def write_asset_set(out_dir: Path, username: str, user: dict, theme: dict, is_mono: bool, is_light: bool) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "banner.svg").write_text(
        render_banner_svg(username, theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "astronaut.svg").write_text(
        render_astronaut_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "stats-card.svg").write_text(
        render_stats_svg(username, user, theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "activity-graph.svg").write_text(
        render_activity_graph_svg(username, user, theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "specs.svg").write_text(
        render_specs_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "spotify.svg").write_text(
        render_spotify_card_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )
    (out_dir / "discord.svg").write_text(
        render_discord_card_svg(theme, is_mono, is_light=is_light), encoding="utf-8"
    )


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
    is_mono = theme_key == "monochrome"

    user = fetch_github_stats(username, token)
    activity_md = fetch_recent_activity(username, token, limit=5)

    write_asset_set(ASSETS_DIR, username, user, theme, is_mono=is_mono, is_light=False)
    write_asset_set(LIGHT_ASSETS_DIR, username, user, LIGHT_THEME, is_mono=True, is_light=True)
    write_3d_settings(theme, is_mono=is_mono)

    THEME_FILE.write_text(theme_key + "\n", encoding="utf-8")
    README_PATH.write_text(render_readme(theme_key, theme, activity_md), encoding="utf-8")

    gh_output = os.environ.get("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as f:
            f.write(f"theme_key={theme_key}\n")
            f.write(f"snake_color={theme['snake_color']}\n")
            f.write(f"snake_dots={theme['snake_dots']}\n")
            f.write(f"light_snake_color={LIGHT_THEME['snake_color']}\n")
            f.write(f"light_snake_dots={LIGHT_THEME['snake_dots']}\n")

    print(f"Generated dark + light profile assets (including specs, spotify, discord) and README.md with theme: {theme_key}")


if __name__ == "__main__":
    main()
