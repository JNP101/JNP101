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


def render_banner_svg(username: str, theme: dict, is_mono: bool) -> str:
    if is_mono:
        sky_top = "#6f7074"
        sky_mid = "#b8b9bd"
        sky_bot = "#e2e3e6"
        title_color = "#1f2024"
        sub_color = "#3a3c42"
        far_hill = "#333438"
        mid_hill = "#17171a"
        near_hill = "#070709"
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
      <stop offset="0%" stop-color="{glow_color}" stop-opacity="{0.42 if is_mono else 0.18}"/>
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
    <!-- Sky -->
    <rect width="900" height="260" fill="url(#sky)"/>
    <ellipse cx="450" cy="156" rx="360" ry="72" fill="url(#mist)"/>

    <!-- Centered Greeting -->
    <text x="450" y="88" text-anchor="middle" fill="{title_color}" font-family="ui-monospace, 'JetBrains Mono', SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="25" font-weight="500" letter-spacing="0.03em">Welcome to Laxzo&apos;s GitHub</text>
    <text x="450" y="120" text-anchor="middle" fill="{sub_color}" font-family="ui-monospace, 'JetBrains Mono', SFMono-Regular, Menlo, Monaco, Consolas, monospace" font-size="21" font-weight="500" letter-spacing="0.12em">&lt;/&gt;</text>

    <!-- Distant mountain silhouette -->
    <path d="M0 172 C100 144, 195 140, 290 158 C360 172, 405 162, 450 158 C510 154, 575 168, 650 150 C735 130, 825 144, 900 162 L900 260 L0 260 Z" fill="{far_hill}" opacity="0.65"/>

    <!-- Midground sweeping dunes -->
    <path d="M0 186 C110 152, 225 148, 350 172 C395 180, 428 176, 462 170 C540 156, 615 164, 710 152 C790 142, 855 156, 900 168 L900 260 L0 260 Z" fill="{mid_hill}"/>

    <!-- Soft mist ridge highlight -->
    <path d="M0 186 C110 152, 225 148, 350 172 C395 180, 428 176, 462 170 C540 156, 615 164, 710 152 C790 142, 855 156, 900 168" fill="none" stroke="{glow_color}" stroke-opacity="0.22" stroke-width="2" filter="url(#soft)"/>

    <!-- Foreground valley slopes -->
    <path d="M0 198 C95 170, 210 176, 330 202 C382 212, 412 222, 428 260 L0 260 Z" fill="{near_hill}"/>
    <path d="M900 192 C780 168, 660 178, 558 206 C512 218, 492 232, 478 260 L900 260 Z" fill="{near_hill}"/>

    <!-- Winding silver river cutting through center -->
    <path d="M446 164 C462 169, 448 175, 424 182 C386 193, 396 202, 456 211 C526 222, 540 236, 486 260 L402 260 C464 238, 474 226, 422 215 C364 203, 360 191, 410 179 C436 173, 448 168, 440 164 Z" fill="url(#river)"/>
    <path d="M446 164 C462 169, 448 175, 424 182 C386 193, 396 202, 456 211 C526 222, 540 236, 486 260" fill="none" stroke="url(#river-rim)" stroke-width="1.2" opacity="0.6"/>

    <!-- Subtle foreground dune fade -->
    <path d="M0 220 C120 206, 260 224, 385 260 L0 260 Z" fill="#050507" opacity="0.88"/>
    <path d="M900 218 C770 206, 635 224, 515 260 L900 260 Z" fill="#050507" opacity="0.88"/>
    <rect width="900" height="260" fill="none" stroke="{theme['border']}" stroke-width="1.5" rx="10"/>
  </g>
</svg>
"""


def render_astronaut_svg(theme: dict, is_mono: bool) -> str:
    # 20x20 pixel-art floating astronaut
    # Legend: . empty, w bright white, s light silver, g mid gray, d dark gray, v visor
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
    palette = {
        "w": "#f4f4f5" if is_mono else theme["text"],
        "s": "#b4b4bc" if is_mono else theme["secondary"],
        "g": "#6e6e78" if is_mono else theme["muted"],
        "d": "#3c3c44" if is_mono else theme["dim"],
        "v": "#18181c" if is_mono else theme["term_bg"],
    }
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
    star_elems = [
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{palette["w"]}" opacity="{op}">'
        f'<animate attributeName="opacity" values="{op};0.2;{op}" dur="3.4s" begin="{delay}" repeatCount="indefinite"/>'
        f"</circle>"
        for cx, cy, r, op, delay in stars
    ]

    bg = "#030305" if is_mono else theme["term_bg"]
    border = theme["border"]

    return f"""<svg width="220" height="220" viewBox="0 0 220 220" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Floating Pixel Astronaut">
  <rect x="0.75" y="0.75" width="218.5" height="218.5" rx="10" fill="{bg}" stroke="{border}" stroke-width="1.5"/>
  {''.join(star_elems)}
  <g transform="rotate(-14 110 110)">
    <g>
      <animateTransform attributeName="transform" type="translate" values="0,-5; 0,5; 0,-5" dur="4.2s" repeatCount="indefinite"/>
      {''.join(rects)}
    </g>
  </g>
</svg>
"""


def render_stats_svg(username: str, user: dict, theme: dict, is_mono: bool) -> str:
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

    ring_color = "#f4f4f5" if is_mono else theme["primary"]
    ring_track = "#26262b" if is_mono else theme["surface"]
    accent = "#f4f4f5" if is_mono else theme["secondary"]
    card_bg = theme["card_bg"]
    border = theme["border"]
    title_color = theme["text"]
    label_color = theme["text_body"]
    muted = theme["muted"]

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
            f'<text x="40" y="{y}" fill="{label_color}" font-size="13" font-weight="500">{html.escape(label)}</text>'
            f'<text x="278" y="{y}" text-anchor="end" fill="{title_color}" font-size="13" font-weight="700">{html.escape(value)}</text>'
        )

    return f"""<svg width="450" height="195" viewBox="0 0 450 195" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Laxzo GitHub Stats">
  <rect x="0.75" y="0.75" width="448.5" height="193.5" rx="6" fill="{card_bg}" stroke="{border}" stroke-width="1.5"/>

  <g font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif">
    <text x="24" y="36" fill="{title_color}" font-size="16" font-weight="700">Laxzo&apos;s GitHub Stats</text>
    {''.join(row_svg)}
  </g>

  <!-- Activity Rank Ring -->
  <g transform="translate(366, 102)">
    <circle cx="0" cy="0" r="{radius}" stroke="{ring_track}" stroke-width="6" fill="none"/>
    <circle cx="0" cy="0" r="{radius}" stroke="{ring_color}" stroke-width="6" fill="none"
            stroke-linecap="round"
            stroke-dasharray="{circ:.2f}"
            stroke-dashoffset="{dash_offset:.2f}"
            transform="rotate(-90)"/>
    <text x="0" y="9" text-anchor="middle" fill="{title_color}" font-size="24" font-weight="700" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, sans-serif">{html.escape(rank_letter)}</text>
  </g>

  <text x="366" y="164" text-anchor="middle" fill="{muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">@{html.escape(username)}</text>
</svg>
"""


def build_smooth_path(points: list[tuple[float, float]]) -> str:
    if len(points) < 2:
        return ""
    d = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    for i in range(1, len(points)):
        p0 = points[i - 2] if i >= 2 else points[i - 1]
        p1 = points[i - 1]
        p2 = points[i]
        p3 = points[i + 1] if i + 1 < len(points) else p2
        cp1x = p1[0] + (p2[0] - p0[0]) / 6.0
        cp1y = p1[1] + (p2[1] - p0[1]) / 6.0
        cp2x = p2[0] - (p3[0] - p1[0]) / 6.0
        cp2y = p2[1] - (p3[1] - p1[1]) / 6.0
        # Clamp control point y to prevent overshooting below baseline
        d.append(f"C {cp1x:.2f} {cp1y:.2f}, {cp2x:.2f} {cp2y:.2f}, {p2[0]:.2f} {p2[1]:.2f}")
    return " ".join(d)


def render_activity_graph_svg(username: str, user: dict, theme: dict, is_mono: bool) -> str:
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
    # Nice rounded ceiling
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

    # Build monotone-clamped cubic path so curve never dips below 0 baseline
    line_parts = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
    y_base = pad_t + plot_h
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        xm = (x0 + x1) / 2.0
        line_parts.append(f"C {xm:.2f} {y0:.2f}, {xm:.2f} {y1:.2f}, {x1:.2f} {y1:.2f}")
    line_d = " ".join(line_parts)
    area_d = f"{line_d} L {pts[-1][0]:.2f} {y_base:.2f} L {pts[0][0]:.2f} {y_base:.2f} Z"

    line_color = "#f4f4f5" if is_mono else theme["primary"]
    area_color = "#e4e4e7" if is_mono else theme["primary"]
    point_fill = theme["card_bg"]
    grid_color = theme["divider"]
    text_color = theme["text"]
    muted = theme["muted"]

    # Horizontal grid lines (5 ticks)
    grid_svg = []
    for tick_i in range(5):
        val = (y_max * tick_i) / 4.0
        y = pad_t + plot_h - (tick_i / 4.0) * plot_h
        grid_svg.append(
            f'<line x1="{pad_l}" y1="{y:.2f}" x2="{width - pad_r}" y2="{y:.2f}" stroke="{grid_color}" stroke-width="1"/>'
            f'<text x="{pad_l - 10}" y="{y + 4:.2f}" text-anchor="end" fill="{muted}" font-size="10.5">{int(round(val))}</text>'
        )

    # Vertical grid lines + X day labels (every day label if small, cleanly spaced)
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
      <stop offset="0%" stop-color="{area_color}" stop-opacity="{0.22 if is_mono else 0.28}"/>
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


def render_readme(theme_key: str, theme: dict, activity_md: str) -> str:
    tmpl = TEMPLATE_PATH.read_text(encoding="utf-8")
    is_mono = theme_key == "monochrome"
    pill_bg = "050507" if is_mono else theme["bg"].lstrip("#")
    pill_logo = "f4f4f5" if is_mono else theme["primary"].lstrip("#")
    badge_color = "050507" if is_mono else theme["bg"].lstrip("#")
    replacements = {
        "{{THEME_KEY}}": theme_key,
        "{{THEME_LABEL}}": theme["label"],
        "{{BG_HEX}}": badge_color,
        "{{PILL_BG_HEX}}": pill_bg,
        "{{PILL_LOGO_HEX}}": pill_logo,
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

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "banner.svg").write_text(
        render_banner_svg(username, theme, is_mono), encoding="utf-8"
    )
    (ASSETS_DIR / "astronaut.svg").write_text(
        render_astronaut_svg(theme, is_mono), encoding="utf-8"
    )
    (ASSETS_DIR / "stats-card.svg").write_text(
        render_stats_svg(username, user, theme, is_mono), encoding="utf-8"
    )
    (ASSETS_DIR / "activity-graph.svg").write_text(
        render_activity_graph_svg(username, user, theme, is_mono), encoding="utf-8"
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
