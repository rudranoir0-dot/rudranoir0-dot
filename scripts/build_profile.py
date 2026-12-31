#!/usr/bin/env python3
"""Generate RudraNoir's self-hosted animated GitHub profile SVGs.

Combines a live pixel-art Tiny Room (Vadodara weather, scrolling real commits,
language bookshelf, sleeping cat), terminal About & Activity heatmap cards,
and portfolio Bento cards with per-project animations — all styled in RudraNoir's
Wuthering Waves (gold/cyan/purple) palette using Python stdlib only.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import math
import os
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

LOGIN = "rudranoir0-dot"
DISPLAY_NAME = "RudraNoir"
CITY_LABEL = "Vadodara, India"
LATITUDE = 22.3072
LONGITUDE = 73.1812
TIMEZONE_NAME = "Asia/Kolkata"
IST = timezone(timedelta(hours=5, minutes=30))

# WuWa Resonance Palette
VOID_BG = "#080C17"
CARD_BG = "#0B101D"
CARD_INNER = "#0F1629"
BORDER = "#1E2942"
GOLD = "#E6C27A"
GOLD_BRIGHT = "#FFF0C2"
CYAN = "#4DE8F4"
PURPLE = "#9D7BFF"
EMERALD = "#5CE6B0"
TEXT_PRIMARY = "#F4F7FF"
TEXT_MUTED = "#9FB3CC"
TEXT_DIM = "#6B7E9B"

WMO_CONDITIONS: dict[int, tuple[str, str]] = {
    0: ("Clear Sky", "clear"),
    1: ("Mainly Clear", "clear"),
    2: ("Partly Cloudy", "partly_cloudy"),
    3: ("Overcast", "cloudy"),
    45: ("Foggy", "cloudy"),
    48: ("Rime Fog", "cloudy"),
    51: ("Light Drizzle", "rain"),
    53: ("Drizzle", "rain"),
    55: ("Dense Drizzle", "rain"),
    61: ("Light Rain", "rain"),
    63: ("Moderate Rain", "rain"),
    65: ("Heavy Rain", "rain"),
    71: ("Light Snow", "snow"),
    73: ("Snow", "snow"),
    75: ("Heavy Snow", "snow"),
    80: ("Rain Showers", "rain"),
    81: ("Rain Showers", "rain"),
    82: ("Heavy Showers", "rain"),
    95: ("Thunderstorm", "storm"),
    96: ("Thunderstorm", "storm"),
    99: ("Severe Storm", "storm"),
}

# Crisp 5x7 pixel bitmap font for the Tiny Room wall sign
PIXEL_FONT: dict[str, list[str]] = {
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
}

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    login
    bio
    avatarUrl
    followers { totalCount }
    repositories(first: 50, ownerAffiliations: OWNER, privacy: PUBLIC, orderBy: {field: PUSHED_AT, direction: DESC}) {
      totalCount
      nodes {
        name
        description
        url
        homepageUrl
        stargazerCount
        forkCount
        pushedAt
        primaryLanguage { name color }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 6) {
                nodes {
                  messageHeadline
                  committedDate
                  oid
                }
              }
            }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalRepositoryContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            color
          }
        }
      }
    }
  }
}
"""


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def truncate(text: str, max_len: int) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def fmt_date(iso_str: str | None) -> str:
    if not iso_str:
        return "Active"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except ValueError:
        return iso_str[:10]


def http_get_bytes(url: str, headers: dict[str, str] | None = None, timeout: int = 12) -> bytes:
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "rudranoir-profile-builder/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_weather() -> dict[str, Any]:
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={LATITUDE}&longitude={LONGITUDE}"
        f"&current=temperature_2m,weather_code,is_day&timezone={TIMEZONE_NAME.replace('/', '%2F')}"
    )
    try:
        payload = json.loads(http_get_bytes(url).decode("utf-8"))
        cur = payload.get("current", {})
        code = int(cur.get("weather_code", 0))
        temp_c = round(float(cur.get("temperature_2m", 25.0)))
        is_day = bool(int(cur.get("is_day", 1)))
        label, kind = WMO_CONDITIONS.get(code, ("Clear Sky", "clear"))
        return {
            "city": CITY_LABEL,
            "temp_c": temp_c,
            "code": code,
            "is_day": is_day,
            "condition": label,
            "kind": kind,
        }
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
        now_ist = datetime.now(IST)
        return {
            "city": CITY_LABEL,
            "temp_c": 26,
            "code": 0,
            "is_day": 6 <= now_ist.hour < 19,
            "condition": "Clear Sky",
            "kind": "clear",
        }


def fetch_github_graphql(token: str) -> dict[str, Any]:
    body = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": LOGIN}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "rudranoir-profile-builder/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    return data


def fetch_avatar_data_uri(avatar_url: str | None) -> str | None:
    if not avatar_url:
        return None
    sep = "&" if "?" in avatar_url else "?"
    try:
        raw = http_get_bytes(f"{avatar_url}{sep}s=128", timeout=10)
        if len(raw) > 80_000:
            return None
        if raw.startswith(b"\x89PNG"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            return None
        return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
    except (urllib.error.URLError, TimeoutError):
        return None


def compute_streaks(weeks: list[dict[str, Any]]) -> tuple[int, int]:
    days = [d for w in weeks for d in w.get("contributionDays", [])]
    if not days:
        return 0, 0
    best = 0
    running = 0
    for d in days:
        if d.get("contributionCount", 0) > 0:
            running += 1
            if running > best:
                best = running
        else:
            running = 0

    # Current streak: if today still has 0 commits, measure through yesterday
    idx = len(days) - 1
    if idx >= 0 and days[idx].get("contributionCount", 0) == 0:
        idx -= 1
    current = 0
    while idx >= 0 and days[idx].get("contributionCount", 0) > 0:
        current += 1
        idx -= 1
    return current, best


def aggregate_languages(repos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in repos:
        edges = (repo.get("languages") or {}).get("edges") or []
        for edge in edges:
            node = edge.get("node") or {}
            name = node.get("name")
            size = int(edge.get("size") or 0)
            if name and size > 0:
                totals[name] = totals.get(name, 0) + size
                if node.get("color"):
                    colors[name] = node["color"]
    grand = sum(totals.values()) or 1
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    return [
        {
            "name": name,
            "bytes": size,
            "pct": round(size * 100.0 / grand, 1),
            "color": colors.get(name, CYAN),
        }
        for name, size in ranked
    ]


def collect_recent_commits(repos: list[dict[str, Any]], limit: int = 8, max_per_repo: int = 2) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    short_names = {
        "DIABLO-Windows-AI-Operator": "diablo",
        "CYBERSECURITY-PORTFOLIO": "soc-suite",
        "echosec-resonance-protocol": "echosec",
        "password-recovery-tool": "pass-recov",
        "cyber-crime-portal": "cyber-portal",
        "cybershield-password-toolkit": "cybershield",
        "rudranoir0-dot": "profile",
    }
    for repo in repos:
        repo_name = repo.get("name", "repo")
        short = short_names.get(repo_name, repo_name.lower()[:12])
        nodes = (((repo.get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}).get("nodes") or []
        taken = 0
        for c in nodes:
            msg = (c.get("messageHeadline") or "").strip()
            if not msg or msg.lower().startswith("chore: regenerate") or msg.lower().startswith("chore: refresh"):
                continue
            items.append(
                {
                    "repo": short,
                    "message": msg,
                    "date": c.get("committedDate", ""),
                    "sha": (c.get("oid") or "")[:7],
                }
            )
            taken += 1
            if taken >= max_per_repo:
                break
    items.sort(key=lambda x: x["date"], reverse=True)
    return items[:limit]


def wuwa_corners(w: int, h: int, inset: int = 12, arm: int = 16, color: str = GOLD, opacity: float = 0.72) -> str:
    x0, y0, x1, y1 = inset, inset, w - inset, h - inset
    return (
        f'<g stroke="{color}" stroke-width="1.6" fill="none" stroke-opacity="{opacity}">'
        f'<path d="M {x0} {y0 + arm} L {x0} {y0} L {x0 + arm} {y0}"/>'
        f'<path d="M {x1 - arm} {y0} L {x1} {y0} L {x1} {y0 + arm}"/>'
        f'<path d="M {x0} {y1 - arm} L {x0} {y1} L {x0 + arm} {y1}"/>'
        f'<path d="M {x1 - arm} {y1} L {x1} {y1} L {x1} {y1 - arm}"/>'
        f"</g>"
    )


def render_pixel_text(text: str, x: int, y: int, px: int = 4, gap: int = 6, color: str = "#0B101D") -> str:
    rects: list[str] = []
    cursor_x = x
    for ch in text.upper():
        grid = PIXEL_FONT.get(ch)
        if not grid:
            cursor_x += px * 3 + gap
            continue
        for r_idx, row in enumerate(grid):
            for c_idx, cell in enumerate(row):
                if cell == "1":
                    rects.append(
                        f'<rect x="{cursor_x + c_idx * px}" y="{y + r_idx * px}" '
                        f'width="{px}" height="{px}" fill="{color}"/>'
                    )
        cursor_x += len(grid[0]) * px + gap
    return "".join(rects)


def render_window_scene(weather: dict[str, Any], wx: int, wy: int, ww: int, wh: int) -> str:
    kind = weather["kind"]
    is_day = weather["is_day"]
    parts: list[str] = []

    if not is_day:
        sky_top, sky_bot = "#0A1026", "#18244A"
    elif kind == "clear":
        sky_top, sky_bot = "#3D9BF2", "#8BD5FF"
    elif kind == "partly_cloudy":
        sky_top, sky_bot = "#4D9DE0", "#95C9EE"
    elif kind == "cloudy":
        sky_top, sky_bot = "#5C7294", "#8EA3BE"
    elif kind == "storm":
        sky_top, sky_bot = "#161E38", "#2B3960"
    else:
        sky_top, sky_bot = "#25395C", "#425B82"

    parts.append(f'<rect x="{wx}" y="{wy}" width="{ww}" height="{wh}" fill="{sky_top}"/>')
    parts.append(f'<rect x="{wx}" y="{wy + wh // 2}" width="{ww}" height="{wh // 2}" fill="{sky_bot}" opacity="0.65"/>')

    if not is_day:
        # Starry Vadodara night sky + crescent moon + faint WuWa aurora
        parts.append(
            f'<rect x="{wx}" y="{wy + 76}" width="{ww}" height="28" fill="{PURPLE}" opacity="0.16"/>'
            f'<rect x="{wx}" y="{wy + 92}" width="{ww}" height="20" fill="{CYAN}" opacity="0.12"/>'
        )
        stars = [(22, 18, 0.0), (54, 34, 0.7), (92, 16, 1.4), (130, 44, 0.4), (38, 66, 1.1), (108, 72, 1.8)]
        for sx, sy, delay in stars:
            parts.append(
                f'<rect class="twinkle" style="animation-delay:{delay}s" '
                f'x="{wx + sx}" y="{wy + sy}" width="4" height="4" fill="{GOLD_BRIGHT}"/>'
            )
        # Pixel crescent moon
        mx, my = wx + 126, wy + 20
        parts.append(
            f'<rect x="{mx}" y="{my}" width="24" height="24" fill="{GOLD_BRIGHT}"/>'
            f'<rect x="{mx + 8}" y="{my - 4}" width="20" height="20" fill="{sky_top}"/>'
        )
    elif kind in ("clear", "partly_cloudy"):
        # Glowing pixel sun
        sx, sy = wx + 122, wy + 20
        parts.append(
            f'<g class="sunPulse">'
            f'<rect x="{sx - 4}" y="{sy - 4}" width="32" height="32" fill="{GOLD}" opacity="0.35"/>'
            f'<rect x="{sx}" y="{sy}" width="24" height="24" fill="#FFD966"/>'
            f'<rect x="{sx + 4}" y="{sy + 4}" width="16" height="16" fill="{GOLD_BRIGHT}"/>'
            f"</g>"
        )

    # Drifting pixel clouds
    if kind in ("clear", "partly_cloudy", "cloudy", "rain", "storm", "snow"):
        c_fill = "#FFFFFF" if (is_day and kind in ("clear", "partly_cloudy")) else ("#CBD5E1" if is_day else "#364569")
        if kind in ("rain", "storm"):
            c_fill = "#475569"
        parts.append(
            f'<g class="cloudA">'
            f'<rect x="{wx + 18}" y="{wy + 28}" width="38" height="10" fill="{c_fill}" opacity="0.92"/>'
            f'<rect x="{wx + 26}" y="{wy + 20}" width="22" height="8" fill="{c_fill}" opacity="0.92"/>'
            f"</g>"
        )
        if kind != "clear":
            parts.append(
                f'<g class="cloudB">'
                f'<rect x="{wx + 86}" y="{wy + 46}" width="48" height="12" fill="{c_fill}" opacity="0.86"/>'
                f'<rect x="{wx + 96}" y="{wy + 38}" width="26" height="8" fill="{c_fill}" opacity="0.86"/>'
                f"</g>"
            )

    if kind in ("rain", "storm"):
        drops = [(20, 44, 0.0), (44, 30, 0.3), (70, 50, 0.6), (98, 36, 0.2), (124, 48, 0.5), (148, 32, 0.8)]
        for dx, dy, delay in drops:
            parts.append(
                f'<rect class="rainDrop" style="animation-delay:{delay}s" '
                f'x="{wx + dx}" y="{wy + dy}" width="3" height="14" fill="{CYAN}" opacity="0.85"/>'
            )
    if kind == "storm":
        parts.append(
            f'<rect class="flash" x="{wx}" y="{wy}" width="{ww}" height="{wh}" fill="{GOLD_BRIGHT}" opacity="0"/>'
        )
    if kind == "snow":
        flakes = [(26, 22, 0.0), (66, 40, 0.8), (112, 26, 1.5), (146, 52, 0.4)]
        for fx, fy, delay in flakes:
            parts.append(
                f'<rect class="rainDrop" style="animation-delay:{delay}s" '
                f'x="{wx + fx}" y="{wy + fy}" width="4" height="4" fill="#F8FAFC"/>'
            )

    # Distant Vadodara skyline silhouette at bottom of window
    sy_base = wy + wh
    skyline = [(0, 22, 24), (24, 14, 18), (42, 28, 22), (64, 18, 26), (90, 32, 20), (110, 16, 24), (134, 24, 22), (156, 18, 24)]
    sil_color = "#10182E" if not is_day else "#273C63"
    for bx, bh, bw in skyline:
        parts.append(f'<rect x="{wx + bx}" y="{sy_base - bh}" width="{bw}" height="{bh}" fill="{sil_color}" opacity="0.72"/>')
        if not is_day and bh >= 22:
            parts.append(f'<rect x="{wx + bx + 6}" y="{sy_base - bh + 6}" width="4" height="4" fill="{GOLD}" opacity="0.8"/>')

    return "".join(parts)


def render_tiny_room(weather: dict[str, Any], commits: list[dict[str, str]], languages: list[dict[str, Any]]) -> str:
    w, h = 960, 404
    # Build pixel sign centered inside plaque (x=312, w=336 -> 9 letters: 9*20 + 8*6 = 228px)
    sign_x = 312 + (336 - 228) // 2
    sign_pixels = render_pixel_text("RUDRANOIR", sign_x, 38, px=4, gap=6, color="#0B101D")

    # Build scrolling git log lines (8 commits duplicated for seamless vertical scroll)
    commit_rows = commits[:8] if commits else [
        {"repo": "diablo", "message": "Apply DIABLO Desktop Design Constitution"},
        {"repo": "soc-suite", "message": "Add 05-Resonance-Honeypot multi-protocol deception"},
        {"repo": "soc-suite", "message": "Add 03-Packet-Analyzer & 04-VT-Triage"},
        {"repo": "pass-recov", "message": "Hybrid dictionary + mutation engine GUI"},
        {"repo": "cyber-portal", "message": "Minimalist cybercrime reporting + n8n flow"},
        {"repo": "echosec", "message": "Release EchoSec v0.3 playable prototype"},
    ]
    log_entries: list[tuple[str, str, str]] = [("$", "git log --oneline --all", EMERALD)]
    for i, c in enumerate(commit_rows):
        tag_color = CYAN if i % 2 == 0 else GOLD
        log_entries.append((f"{c['repo']}:", truncate(c["message"], 31), tag_color))

    line_h = 16
    block_h = len(log_entries) * line_h
    log_svg: list[str] = []
    for rep in range(2):
        y_off = rep * block_h
        for idx, (prefix, body, pcol) in enumerate(log_entries):
            ly = 136 + y_off + idx * line_h
            if prefix == "$":
                log_svg.append(
                    f'<text x="326" y="{ly}" font-family="ui-monospace,Consolas,Menlo,monospace" font-size="10.5" fill="{EMERALD}">'
                    f'$ <tspan fill="{GOLD_BRIGHT}">{esc(body)}</tspan></text>'
                )
            else:
                log_svg.append(
                    f'<text x="326" y="{ly}" font-family="ui-monospace,Consolas,Menlo,monospace" font-size="10" fill="{pcol}">'
                    f'{esc(prefix)} <tspan fill="#D9E4F5">{esc(body)}</tspan></text>'
                )

    # Bookshelf: one colored book per language across RudraNoir's real repos
    langs = languages[:10] if languages else [
        {"name": "Python", "color": "#3572A5"},
        {"name": "TypeScript", "color": "#3178c6"},
        {"name": "JavaScript", "color": "#f1e05a"},
        {"name": "CSS", "color": "#663399"},
        {"name": "HTML", "color": "#e34c26"},
    ]
    row1 = langs[:6]
    row2 = langs[6:10]
    books_svg: list[str] = []
    heights_r1 = [44, 38, 46, 36, 42, 40]
    bx = 724
    for i, lang in enumerate(row1):
        bh = heights_r1[i % len(heights_r1)]
        bw = 18
        by = 122 - bh
        col = lang["color"]
        if i == len(row1) - 1 and len(row1) >= 4:
            # Playfully tilted final book
            books_svg.append(
                f'<g transform="translate({bx + 8}, {by + bh}) rotate(-14)">'
                f'<rect x="0" y="{-bh}" width="{bw}" height="{bh}" fill="{col}"/>'
                f'<rect x="0" y="{-bh}" width="4" height="{bh}" fill="#FFFFFF" opacity="0.22"/>'
                f'<rect x="3" y="{-bh + 9}" width="{bw - 6}" height="4" fill="{GOLD_BRIGHT}" opacity="0.75"/>'
                f"</g>"
            )
        else:
            books_svg.append(
                f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="{col}"/>'
                f'<rect x="{bx}" y="{by}" width="4" height="{bh}" fill="#FFFFFF" opacity="0.22"/>'
                f'<rect x="{bx + bw - 3}" y="{by}" width="3" height="{bh}" fill="#000000" opacity="0.28"/>'
                f'<rect x="{bx + 3}" y="{by + 8}" width="{bw - 6}" height="4" fill="#FFFFFF" opacity="0.55"/>'
                f'<rect x="{bx + 3}" y="{by + bh - 10}" width="{bw - 6}" height="3" fill="{GOLD_BRIGHT}" opacity="0.65"/>'
            )
        bx += bw + 4

    bx2 = 724
    heights_r2 = [40, 34, 42, 36]
    for i, lang in enumerate(row2):
        bh = heights_r2[i % len(heights_r2)]
        bw = 18
        by = 190 - bh
        col = lang["color"]
        books_svg.append(
            f'<rect x="{bx2}" y="{by}" width="{bw}" height="{bh}" fill="{col}"/>'
            f'<rect x="{bx2}" y="{by}" width="4" height="{bh}" fill="#FFFFFF" opacity="0.22"/>'
            f'<rect x="{bx2 + bw - 3}" y="{by}" width="3" height="{bh}" fill="#000000" opacity="0.28"/>'
            f'<rect x="{bx2 + 3}" y="{by + 8}" width="{bw - 6}" height="4" fill="#FFFFFF" opacity="0.55"/>'
        )
        bx2 += bw + 4

    # WuWa glowing Resonance Crystal relic on second shelf right side
    books_svg.append(
        f'<g class="crystalFloat">'
        f'<polygon points="866,144 878,162 866,180 854,162" fill="{CYAN}" opacity="0.88"/>'
        f'<polygon points="866,144 878,162 866,162" fill="{GOLD_BRIGHT}" opacity="0.65"/>'
        f'<rect x="854" y="182" width="24" height="8" fill="#2A3554"/>'
        f'<rect x="858" y="184" width="16" height="4" fill="{GOLD}" opacity="0.85"/>'
        f"</g>"
    )

    # Compact language color dots strip below shelf
    lang_abbr = {
        "Python": "Py",
        "TypeScript": "TS",
        "JavaScript": "JS",
        "HTML": "HTML",
        "CSS": "CSS",
        "Swift": "Swift",
        "PLpgSQL": "SQL",
        "Dockerfile": "Docker",
        "Shell": "Sh",
        "Batchfile": "Bat",
    }
    shelf_legend: list[str] = []
    lx = 716
    for lang in langs[:5]:
        short_l = lang_abbr.get(lang["name"], lang["name"][:4])
        shelf_legend.append(
            f'<rect x="{lx}" y="208" width="6" height="6" fill="{lang["color"]}"/>'
            f'<text x="{lx + 9}" y="214" font-family="ui-monospace,Consolas,monospace" font-size="8.5" fill="{TEXT_MUTED}">{esc(short_l)}</text>'
        )
        lx += 16 + len(short_l) * 5.6
    if len(langs) > 5:
        shelf_legend.append(
            f'<text x="{int(lx)}" y="214" font-family="ui-monospace,Consolas,monospace" font-size="8.5" fill="{GOLD}">+{len(langs) - 5}</text>'
        )

    window_inner = render_window_scene(weather, 64, 56, 176, 136)
    weather_badge = f"{weather['city'].upper()} · {weather['temp_c']}°C · {weather['condition'].upper()}"
    top_pill_w = max(210, len(weather_badge) * 6.5 + 26)
    top_pill_x = w - 26 - int(top_pill_w)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="RudraNoir Tiny Resonance Studio — live Vadodara weather, commits, languages, and sleeping cat">
  <defs>
    <linearGradient id="roomWall" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#0E1426"/>
      <stop offset="100%" stop-color="#141C33"/>
    </linearGradient>
    <radialGradient id="monitorAura" cx="50%" cy="46%" r="38%">
      <stop offset="0%" stop-color="{CYAN}" stop-opacity="0.22"/>
      <stop offset="55%" stop-color="{PURPLE}" stop-opacity="0.10"/>
      <stop offset="100%" stop-color="{VOID_BG}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="goldAura" cx="50%" cy="14%" r="32%">
      <stop offset="0%" stop-color="{GOLD}" stop-opacity="0.14"/>
      <stop offset="100%" stop-color="{VOID_BG}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="windowClip">
      <rect x="64" y="56" width="176" height="136"/>
    </clipPath>
    <clipPath id="screenClip">
      <rect x="318" y="122" width="324" height="106"/>
    </clipPath>
  </defs>

  <style>
    @keyframes scrollLog {{
      0% {{ transform: translateY(0px); }}
      100% {{ transform: translateY(-{block_h}px); }}
    }}
    @keyframes blink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0.15; }}
    }}
    @keyframes steamRise {{
      0% {{ transform: translateY(0px); opacity: 0; }}
      30% {{ opacity: 0.72; }}
      100% {{ transform: translateY(-16px); opacity: 0; }}
    }}
    @keyframes floatZ {{
      0% {{ transform: translate(0px, 0px); opacity: 0; }}
      25% {{ opacity: 0.9; }}
      100% {{ transform: translate(12px, -28px); opacity: 0; }}
    }}
    @keyframes cloudDrift {{
      0%, 100% {{ transform: translateX(0px); }}
      50% {{ transform: translateX(18px); }}
    }}
    @keyframes rainFall {{
      0% {{ transform: translate(0px, -18px); opacity: 0; }}
      25% {{ opacity: 0.9; }}
      100% {{ transform: translate(-10px, 95px); opacity: 0; }}
    }}
    @keyframes twinkle {{
      0%, 100% {{ opacity: 0.3; }}
      50% {{ opacity: 1; }}
    }}
    @keyframes flash {{
      0%, 92%, 100% {{ opacity: 0; }}
      94% {{ opacity: 0.55; }}
      96% {{ opacity: 0.1; }}
      98% {{ opacity: 0.45; }}
    }}
    @keyframes catTail {{
      0%, 100% {{ transform: rotate(0deg); }}
      50% {{ transform: rotate(-10deg); }}
    }}
    @keyframes plantSway {{
      0%, 100% {{ transform: rotate(0deg); }}
      50% {{ transform: rotate(2.5deg); }}
    }}
    @keyframes crystalFloat {{
      0%, 100% {{ transform: translateY(0px); }}
      50% {{ transform: translateY(-4px); }}
    }}
    @keyframes sunPulse {{
      0%, 100% {{ opacity: 0.88; }}
      50% {{ opacity: 1; }}
    }}
    .logTrack {{ animation: scrollLog 22s linear infinite; }}
    .blink {{ animation: blink 1.2s steps(1) infinite; }}
    .steam1 {{ animation: steamRise 2.8s ease-out infinite; }}
    .steam2 {{ animation: steamRise 2.8s ease-out 1.4s infinite; }}
    .zzz1 {{ animation: floatZ 3.4s ease-out infinite; }}
    .zzz2 {{ animation: floatZ 3.4s ease-out 1.1s infinite; }}
    .zzz3 {{ animation: floatZ 3.4s ease-out 2.2s infinite; }}
    .cloudA {{ animation: cloudDrift 10s ease-in-out infinite; }}
    .cloudB {{ animation: cloudDrift 13s ease-in-out reverse infinite; }}
    .rainDrop {{ animation: rainFall 1.1s linear infinite; }}
    .twinkle {{ animation: twinkle 2.4s ease-in-out infinite; }}
    .flash {{ animation: flash 6s linear infinite; }}
    .catTail {{ transform-box: fill-box; transform-origin: right bottom; animation: catTail 3.2s ease-in-out infinite; }}
    .plantSway {{ transform-box: fill-box; transform-origin: center bottom; animation: plantSway 4.8s ease-in-out infinite; }}
    .crystalFloat {{ animation: crystalFloat 3.6s ease-in-out infinite; }}
    .sunPulse {{ animation: sunPulse 3.5s ease-in-out infinite; }}
  </style>

  <!-- Outer Frame & Room Backdrop -->
  <rect width="{w}" height="{h}" rx="14" fill="{VOID_BG}"/>
  <rect x="8" y="8" width="{w - 16}" height="{h - 16}" rx="10" fill="url(#roomWall)" stroke="{BORDER}" stroke-width="1.2"/>
  <rect x="8" y="8" width="{w - 16}" height="292" fill="url(#monitorAura)"/>
  <rect x="8" y="8" width="{w - 16}" height="292" fill="url(#goldAura)"/>

  <!-- Subtle Wall Wainscoting & Floor Planks -->
  <g shape-rendering="crispEdges">
    <rect x="9" y="236" width="{w - 18}" height="64" fill="#17203B"/>
    <rect x="9" y="234" width="{w - 18}" height="4" fill="#273459"/>
    <rect x="9" y="298" width="{w - 18}" height="6" fill="#2E3B61"/>
    <!-- Pixel Wood Floor -->
    <rect x="9" y="304" width="{w - 18}" height="60" fill="#261D33"/>
    <rect x="9" y="324" width="{w - 18}" height="2" fill="#1B1326"/>
    <rect x="9" y="344" width="{w - 18}" height="2" fill="#1B1326"/>
    <rect x="190" y="304" width="2" height="20" fill="#1B1326"/>
    <rect x="440" y="304" width="2" height="20" fill="#1B1326"/>
    <rect x="700" y="304" width="2" height="20" fill="#1B1326"/>
    <rect x="110" y="326" width="2" height="18" fill="#1B1326"/>
    <rect x="350" y="326" width="2" height="18" fill="#1B1326"/>
    <rect x="610" y="326" width="2" height="18" fill="#1B1326"/>
    <rect x="840" y="326" width="2" height="18" fill="#1B1326"/>
  </g>

  <!-- Live Weather Window (Vadodara) -->
  <g shape-rendering="crispEdges">
    <rect x="54" y="46" width="196" height="156" fill="#3B2929"/>
    <rect x="58" y="50" width="188" height="148" fill="#593E38"/>
    <g clip-path="url(#windowClip)">
      {window_inner}
    </g>
    <!-- Window Mullions -->
    <rect x="148" y="54" width="8" height="140" fill="#4A332F"/>
    <rect x="62" y="120" width="180" height="8" fill="#4A332F"/>
    <!-- Window Sill & Brass Studs -->
    <rect x="46" y="198" width="212" height="12" fill="#6E4D42"/>
    <rect x="46" y="198" width="212" height="3" fill="#8C6555"/>
    <rect x="58" y="50" width="4" height="4" fill="{GOLD}"/>
    <rect x="242" y="50" width="4" height="4" fill="{GOLD}"/>
  </g>

  <!-- Potted Pixel Plant (Left Floor) -->
  <g shape-rendering="crispEdges">
    <g class="plantSway">
      <rect x="132" y="246" width="8" height="28" fill="#2DB88B"/>
      <rect x="116" y="256" width="18" height="10" fill="{EMERALD}"/>
      <rect x="110" y="250" width="12" height="8" fill="#2DB88B"/>
      <rect x="138" y="252" width="18" height="10" fill="{EMERALD}"/>
      <rect x="148" y="244" width="12" height="8" fill="#2DB88B"/>
      <rect x="126" y="236" width="16" height="10" fill="{EMERALD}"/>
      <rect x="130" y="230" width="8" height="6" fill="#9AF2D4"/>
    </g>
    <!-- Pot -->
    <rect x="114" y="274" width="44" height="8" fill="#C97D4E"/>
    <rect x="118" y="282" width="36" height="28" fill="#A65E38"/>
    <rect x="118" y="288" width="36" height="4" fill="{GOLD}" opacity="0.8"/>
    <rect x="114" y="310" width="44" height="4" fill="#171021" opacity="0.65"/>
  </g>

  <!-- Wall Name Plaque: RUDRANOIR -->
  <g shape-rendering="crispEdges">
    <rect x="308" y="24" width="344" height="54" fill="#222C4A"/>
    <rect x="312" y="28" width="336" height="46" fill="#F2E9D8"/>
    <rect x="316" y="32" width="328" height="38" fill="none" stroke="{GOLD}" stroke-width="2"/>
    {sign_pixels}
    <!-- WuWa Diamond Accents on Plaque -->
    <rect x="328" y="49" width="6" height="6" fill="{CYAN}"/>
    <rect x="626" y="49" width="6" height="6" fill="{PURPLE}"/>
  </g>

  <!-- Center Desk & Live Commit Monitor -->
  <g shape-rendering="crispEdges">
    <!-- Desk Legs & Drawer -->
    <rect x="286" y="262" width="14" height="80" fill="#4A3228"/>
    <rect x="660" y="262" width="14" height="80" fill="#4A3228"/>
    <rect x="300" y="266" width="76" height="64" fill="#3B2620"/>
    <rect x="306" y="272" width="64" height="24" fill="#4E332B"/>
    <rect x="306" y="300" width="64" height="24" fill="#4E332B"/>
    <rect x="330" y="282" width="16" height="4" fill="{GOLD}"/>
    <rect x="330" y="310" width="16" height="4" fill="{GOLD}"/>

    <!-- Chair Silhouette (Under Desk Center) -->
    <rect x="448" y="272" width="64" height="44" fill="#1C2540"/>
    <rect x="454" y="278" width="52" height="32" fill="#263357"/>
    <rect x="476" y="316" width="8" height="24" fill="#334155"/>
    <rect x="452" y="338" width="56" height="6" fill="#334155"/>

    <!-- Desk Surface -->
    <rect x="274" y="250" width="412" height="14" fill="#704B38"/>
    <rect x="274" y="250" width="412" height="4" fill="#8E634C"/>
    <rect x="274" y="264" width="412" height="3" fill="#2A1B17"/>

    <!-- Monitor Stand -->
    <rect x="468" y="232" width="24" height="16" fill="#2B3654"/>
    <rect x="442" y="244" width="76" height="6" fill="#3A486E"/>

    <!-- Monitor Bezel -->
    <rect x="306" y="92" width="348" height="146" fill="#1F2842"/>
    <rect x="310" y="96" width="340" height="138" fill="#11182B"/>
    <rect x="306" y="92" width="348" height="3" fill="{GOLD}" opacity="0.45"/>
    <!-- Terminal Header Strip -->
    <rect x="314" y="100" width="332" height="18" fill="#162038"/>
    <rect x="322" y="106" width="6" height="6" fill="#F87171"/>
    <rect x="332" y="106" width="6" height="6" fill="{GOLD}"/>
    <rect x="342" y="106" width="6" height="6" fill="{EMERALD}"/>
    <!-- Power LED -->
    <rect class="blink" x="636" y="231" width="8" height="3" fill="{CYAN}"/>
  </g>

  <text x="358" y="113" font-family="ui-monospace,Consolas,Menlo,monospace" font-size="9.5" fill="{TEXT_MUTED}">rudranoir@black-shores — live git feed</text>

  <!-- Scrolling Real Git Commits Inside Monitor -->
  <g clip-path="url(#screenClip)">
    <g class="logTrack">
      {''.join(log_svg)}
    </g>
    <!-- Soft top/bottom fade masks inside terminal -->
    <rect x="318" y="122" width="324" height="8" fill="#11182B" opacity="0.55"/>
    <rect x="318" y="218" width="324" height="10" fill="#11182B" opacity="0.72"/>
  </g>

  <!-- Keyboard, Mouse & Steaming Mug on Desk -->
  <g shape-rendering="crispEdges">
    <rect x="394" y="244" width="124" height="6" fill="#1E293B"/>
    <rect x="398" y="245" width="116" height="2" fill="{CYAN}" opacity="0.7"/>
    <rect x="530" y="245" width="18" height="5" fill="#334155"/>
    <rect x="536" y="245" width="4" height="2" fill="{PURPLE}"/>
    <!-- Coffee Mug -->
    <rect x="598" y="226" width="22" height="24" fill="#F2E9D8"/>
    <rect x="602" y="230" width="14" height="6" fill="{GOLD}" opacity="0.85"/>
    <rect x="620" y="230" width="6" height="14" fill="none" stroke="#F2E9D8" stroke-width="3"/>
    <!-- Animated Steam -->
    <g class="steam1">
      <rect x="604" y="214" width="4" height="8" fill="#E2E8F0"/>
      <rect x="608" y="208" width="4" height="6" fill="#E2E8F0"/>
    </g>
    <g class="steam2">
      <rect x="612" y="216" width="4" height="8" fill="{CYAN}" opacity="0.75"/>
      <rect x="608" y="206" width="4" height="6" fill="#E2E8F0"/>
    </g>
  </g>

  <!-- Right Wall: Language Bookshelf (1 Book = 1 Language) -->
  <g shape-rendering="crispEdges">
    <!-- Top Shelf Board -->
    <rect x="712" y="122" width="196" height="10" fill="#6E4D42"/>
    <rect x="712" y="122" width="196" height="3" fill="#8C6555"/>
    <rect x="726" y="132" width="8" height="10" fill="#3B2620"/>
    <rect x="886" y="132" width="8" height="10" fill="#3B2620"/>
    <!-- Bottom Shelf Board -->
    <rect x="712" y="190" width="196" height="10" fill="#6E4D42"/>
    <rect x="712" y="190" width="196" height="3" fill="#8C6555"/>
    <rect x="726" y="200" width="8" height="10" fill="#3B2620"/>
    <rect x="886" y="200" width="8" height="10" fill="#3B2620"/>
    {''.join(books_svg)}
    {''.join(shelf_legend)}
  </g>

  <!-- Sleeping Pixel Cat on WuWa Rug (Right Floor) -->
  <g shape-rendering="crispEdges">
    <!-- Rug -->
    <rect x="728" y="326" width="144" height="14" fill="#1C1938"/>
    <rect x="734" y="329" width="132" height="8" fill="#2A2454"/>
    <rect x="728" y="326" width="144" height="2" fill="{GOLD}" opacity="0.65"/>
    <!-- Cat Tail -->
    <g class="catTail">
      <rect x="742" y="314" width="22" height="8" fill="#C97D42"/>
      <rect x="734" y="308" width="12" height="8" fill="#E6A259"/>
    </g>
    <!-- Cat Body -->
    <rect x="760" y="304" width="66" height="26" fill="#E6A259"/>
    <rect x="766" y="304" width="54" height="6" fill="#F4C482"/>
    <!-- Stripes -->
    <rect x="774" y="304" width="6" height="12" fill="#B56A31"/>
    <rect x="788" y="304" width="6" height="14" fill="#B56A31"/>
    <rect x="802" y="304" width="6" height="10" fill="#B56A31"/>
    <!-- Cat Head & Ears -->
    <rect x="814" y="294" width="32" height="32" fill="#E6A259"/>
    <rect x="816" y="286" width="8" height="8" fill="#E6A259"/>
    <rect x="836" y="286" width="8" height="8" fill="#E6A259"/>
    <rect x="818" y="288" width="4" height="4" fill="#F5B5B5"/>
    <rect x="838" y="288" width="4" height="4" fill="#F5B5B5"/>
    <!-- Closed Sleeping Eyes & Cute Nose -->
    <rect x="822" y="306" width="6" height="3" fill="#1E1B2E"/>
    <rect x="834" y="306" width="6" height="3" fill="#1E1B2E"/>
    <rect x="830" y="312" width="4" height="3" fill="#F48FB1"/>
    <!-- Paws -->
    <rect x="820" y="324" width="10" height="6" fill="#F4C482"/>
    <rect x="834" y="324" width="10" height="6" fill="#F4C482"/>
  </g>
  <!-- Floating Sleeping Zzz -->
  <text class="zzz1" x="854" y="284" font-family="ui-monospace,Consolas,monospace" font-weight="700" font-size="14" fill="{GOLD}">Z</text>
  <text class="zzz2" x="866" y="270" font-family="ui-monospace,Consolas,monospace" font-weight="700" font-size="12" fill="{CYAN}">z</text>
  <text class="zzz3" x="876" y="256" font-family="ui-monospace,Consolas,monospace" font-weight="700" font-size="10" fill="{PURPLE}">z</text>

  <!-- Live Weather Pill (Top Right) -->
  <g>
    <rect x="{top_pill_x}" y="20" width="{int(top_pill_w)}" height="24" rx="12" fill="#0B101D" stroke="{GOLD}" stroke-opacity="0.45"/>
    <circle cx="{top_pill_x + 13}" cy="32" r="3.5" fill="{EMERALD}"/>
    <text x="{top_pill_x + 24}" y="35.5" font-family="ui-monospace,Consolas,monospace" font-size="9.5" letter-spacing="0.8" fill="{GOLD_BRIGHT}">{esc(weather_badge)}</text>
  </g>

  <!-- Bottom Telemetry Strip -->
  <rect x="9" y="364" width="{w - 18}" height="31" rx="0" fill="#0A0F1C"/>
  <line x1="9" y1="364" x2="{w - 9}" y2="364" stroke="{BORDER}"/>
  <text x="24" y="383" font-family="ui-monospace,Consolas,monospace" font-size="10.5" fill="{TEXT_MUTED}">
    <tspan fill="{GOLD}">◈</tspan> Window: live <tspan fill="{TEXT_PRIMARY}">{esc(weather['city'])}</tspan> weather  ·  Monitor: real <tspan fill="{CYAN}">git log</tspan>  ·  Shelf: <tspan fill="{PURPLE}">{len(languages)}</tspan> languages
  </text>
  <text x="{w - 24}" y="383" text-anchor="end" font-family="ui-monospace,Consolas,monospace" font-size="10" fill="{EMERALD}">● AUTO-SYNCED</text>

  {wuwa_corners(w, h, inset=12, arm=14, color=GOLD, opacity=0.65)}
</svg>
"""


def render_about_stats(
    user: dict[str, Any],
    total_contribs: int,
    public_repos: int,
    lang_count: int,
    best_streak: int,
    avatar_uri: str | None,
) -> str:
    w, h = 960, 218
    followers = (user.get("followers") or {}).get("totalCount", 0)
    kpis = [
        (str(total_contribs), "CONTRIBUTIONS (1Y)", GOLD),
        (str(public_repos), "PUBLIC REPOS", CYAN),
        (str(lang_count), "LANGUAGES", PURPLE),
        (f"{best_streak}d", "BEST STREAK", EMERALD),
    ]
    kpi_svg: list[str] = []
    col_w = (w - 64) / 4
    for i, (val, label, color) in enumerate(kpis):
        x = int(32 + i * col_w)
        if i > 0:
            kpi_svg.append(f'<line x1="{x - 16}" y1="146" x2="{x - 16}" y2="196" stroke="{BORDER}" stroke-width="1"/>')
        kpi_svg.append(
            f'<text x="{x}" y="176" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="30" font-weight="800" fill="{color}">{esc(val)}</text>'
            f'<text x="{x}" y="196" font-family="ui-monospace,Consolas,monospace" font-size="10" letter-spacing="1.4" fill="{TEXT_DIM}">{esc(label)}</text>'
        )

    if avatar_uri:
        avatar_block = (
            f'<clipPath id="avClip"><rect x="844" y="34" width="84" height="84" rx="14"/></clipPath>'
            f'<rect x="841" y="31" width="90" height="90" rx="16" fill="none" stroke="{GOLD}" stroke-width="1.6" stroke-opacity="0.8"/>'
            f'<image href="{avatar_uri}" x="844" y="34" width="84" height="84" clip-path="url(#avClip)" preserveAspectRatio="xMidYMid slice"/>'
        )
    else:
        avatar_block = (
            f'<rect x="844" y="34" width="84" height="84" rx="14" fill="{CARD_INNER}" stroke="{GOLD}" stroke-width="1.5"/>'
            f'<path d="M 886 52 L 892 70 L 910 76 L 892 82 L 886 100 L 880 82 L 862 76 L 880 70 Z" fill="{GOLD}"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="About RudraNoir and live GitHub metrics">
  <defs>
    <linearGradient id="abGlow" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{PURPLE}" stop-opacity="0.10"/>
      <stop offset="50%" stop-color="{CARD_BG}" stop-opacity="0"/>
      <stop offset="100%" stop-color="{CYAN}" stop-opacity="0.09"/>
    </linearGradient>
  </defs>
  <rect width="{w}" height="{h}" rx="14" fill="{CARD_BG}" stroke="{BORDER}" stroke-width="1.2"/>
  <rect width="{w}" height="{h}" rx="14" fill="url(#abGlow)"/>

  <!-- Header Bar -->
  <text x="32" y="34" font-family="ui-monospace,Consolas,monospace" font-size="11.5" font-weight="700" letter-spacing="1.8" fill="{GOLD}">&gt; ABOUT</text>
  <text x="822" y="34" text-anchor="end" font-family="ui-monospace,Consolas,monospace" font-size="10" letter-spacing="1.5" fill="{CYAN}">◈ RESONATOR DOSSIER // HAVOC BLUE TEAM</text>

  <!-- Identity -->
  <text x="32" y="68" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="25" font-weight="800" fill="{TEXT_PRIMARY}">{esc(DISPLAY_NAME)}</text>
  <rect x="184" y="49" width="218" height="22" rx="11" fill="#131D35" stroke="{GOLD}" stroke-opacity="0.45"/>
  <text x="293" y="63.5" text-anchor="middle" font-family="ui-monospace,Consolas,monospace" font-size="9.5" letter-spacing="1" fill="{GOLD_BRIGHT}">DEFENSIVE SEC · AI SYSTEMS</text>

  <text x="32" y="94" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="13.5" fill="{TEXT_MUTED}">
    Turning raw telemetry, hostile traffic, and security theory into evidence-first defensive tools.
  </text>
  <text x="32" y="116" font-family="ui-monospace,Consolas,monospace" font-size="11" fill="{TEXT_DIM}">
    {esc(CITY_LABEL)}  ·  SOC Triage &amp; Detection Eng  ·  Honeypots &amp; Desktop AI  ·  {followers} follower{"s" if followers != 1 else ""}
  </text>

  {avatar_block}

  <line x1="32" y1="134" x2="{w - 32}" y2="134" stroke="{BORDER}"/>
  {''.join(kpi_svg)}
  {wuwa_corners(w, h, inset=10, arm=12, color=GOLD, opacity=0.45)}
</svg>
"""


def render_featured_portfolio(repo: dict[str, Any] | None) -> str:
    w, h = 960, 296
    pushed = fmt_date((repo or {}).get("pushedAt"))
    stack = [
        ("Python", "#3572A5"),
        ("FastAPI", EMERALD),
        ("Streamlit", "#FF4B4B"),
        ("Docker", CYAN),
        ("JavaScript", "#F1E05A"),
        ("Pytest", PURPLE),
    ]
    pills: list[str] = []
    for idx, (name, col) in enumerate(stack):
        col_i = idx % 2
        row_i = idx // 2
        px = 648 + col_i * 136
        py = 92 + row_i * 34
        pills.append(
            f'<rect x="{px}" y="{py}" width="126" height="26" rx="7" fill="#11192E" stroke="{BORDER}" stroke-width="1"/>'
            f'<circle cx="{px + 14}" cy="{py + 13}" r="3.5" fill="{col}"/>'
            f'<text x="{px + 25}" y="{py + 16.5}" font-family="Segoe UI,Inter,sans-serif" font-size="11.5" font-weight="600" fill="{TEXT_PRIMARY}">{esc(name)}</text>'
        )

    modules = [
        "01 Brute-Force",
        "02 PhishTriage",
        "03 PacketScope",
        "04 VT-Triage",
        "05 Honeypot",
    ]
    mod_chips: list[str] = []
    mx = 48
    for i, label in enumerate(modules):
        delay = i * 1.4
        cw = 104 if i != 0 else 108
        mod_chips.append(
            f'<g class="modPulse" style="animation-delay:{delay:.1f}s">'
            f'<rect x="{mx}" y="226" width="{cw}" height="24" rx="6" fill="#121B31" stroke="{GOLD}" stroke-opacity="0.4"/>'
            f'<text x="{mx + cw // 2}" y="241.5" text-anchor="middle" font-family="ui-monospace,Consolas,monospace" font-size="9.5" fill="{GOLD_BRIGHT}">{esc(label)}</text>'
            f"</g>"
        )
        mx += cw + 8

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Featured Project: CYBERSECURITY-PORTFOLIO 5-Project SOC Suite">
  <defs>
    <linearGradient id="heroFrame" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#E6C27A"/>
      <stop offset="48%" stop-color="#B8873D"/>
      <stop offset="100%" stop-color="#6B4FD8"/>
    </linearGradient>
    <linearGradient id="ctaGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{GOLD}"/>
      <stop offset="100%" stop-color="#F6DA99"/>
    </linearGradient>
    <clipPath id="termType"><rect class="typeClip" x="62" y="176" width="510" height="26"/></clipPath>
  </defs>

  <style>
    @keyframes typeLoop {{
      0% {{ width: 0px; }}
      38%, 85% {{ width: 510px; }}
      95%, 100% {{ width: 0px; }}
    }}
    @keyframes cursorBlink {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    @keyframes modGlow {{
      0%, 75%, 100% {{ opacity: 0.62; }}
      15%, 30% {{ opacity: 1; }}
    }}
    .typeClip {{ animation: typeLoop 7s steps(48) -3.2s infinite; }}
    .cursor {{ animation: cursorBlink 0.9s steps(1) infinite; }}
    .modPulse {{ animation: modGlow 7s ease-in-out infinite; }}
  </style>

  <!-- Vibrant WuWa Gold-to-Havoc Outer Frame -->
  <rect width="{w}" height="{h}" rx="16" fill="url(#heroFrame)"/>
  <!-- Inner Dark Glass Showcase Panel -->
  <rect x="16" y="16" width="{w - 32}" height="{h - 32}" rx="12" fill="#0B101D"/>
  <rect x="16" y="16" width="{w - 32}" height="{h - 32}" rx="12" fill="none" stroke="{GOLD_BRIGHT}" stroke-opacity="0.22"/>

  <!-- Top Pill Tag -->
  <rect x="48" y="38" width="332" height="24" rx="12" fill="#151D33" stroke="{GOLD}" stroke-opacity="0.45"/>
  <circle cx="62" cy="50" r="3.5" fill="{GOLD}"/>
  <text x="73" y="53.5" font-family="ui-monospace,Consolas,monospace" font-size="10" letter-spacing="1.1" fill="{GOLD_BRIGHT}">FLAGSHIP SUITE · 5 END-TO-END SOC PROJECTS</text>

  <!-- Crisp Hero Headline & Subline -->
  <text x="48" y="106" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="27" font-weight="800" fill="{TEXT_PRIMARY}">Defensive SOC Engineering Suite</text>
  <text x="48" y="136" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="19.5" font-weight="700" fill="{CYAN}">mapped to MITRE ATT&amp;CK &amp; RFC-5737 labs.</text>
  <text x="48" y="160" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="13" fill="{TEXT_MUTED}">Identity logs, phishing forensics, pure-Python PCAP, VirusTotal v3 &amp; 7-protocol deception.</text>

  <!-- Animated Live Terminal Strip -->
  <rect x="48" y="176" width="548" height="32" rx="8" fill="#0F172A" stroke="{BORDER}"/>
  <g clip-path="url(#termType)">
    <text x="62" y="196" font-family="ui-monospace,Consolas,monospace" font-size="11" fill="{EMERALD}">$ pytest -q  <tspan fill="{TEXT_PRIMARY}">// 5 SOC modules verified · PDF &amp; MD incident reports</tspan></text>
  </g>
  <rect class="cursor" x="576" y="185" width="7" height="14" rx="1" fill="{GOLD}"/>

  <!-- Module Pills Strip -->
  {''.join(mod_chips)}

  <!-- Vertical Divider -->
  <line x1="624" y1="40" x2="624" y2="256" stroke="{BORDER}" stroke-width="1.2"/>

  <!-- Right Stack & CTA Column -->
  <text x="648" y="76" font-family="ui-monospace,Consolas,monospace" font-size="11" letter-spacing="1.2" fill="{TEXT_MUTED}">BUILT WITH</text>
  {''.join(pills)}

  <!-- CTA Button -->
  <rect x="648" y="204" width="262" height="38" rx="9" fill="url(#ctaGrad)"/>
  <text x="779" y="227.5" text-anchor="middle" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="13.5" font-weight="800" fill="#0B101D">Explore Portfolio  ↗</text>

  <text x="648" y="261" font-family="ui-monospace,Consolas,monospace" font-size="10" fill="{TEXT_DIM}">✦ CYBERSECURITY-PORTFOLIO · Updated {esc(pushed)}</text>
</svg>
"""


def render_card_echosec(repo: dict[str, Any] | None) -> str:
    w, h = 470, 246
    bars: list[str] = []
    num_bars = 34
    base_x = 28
    bar_w = 8
    gap = 4.4
    for i in range(num_bars):
        bx = round(base_x + i * (bar_w + gap), 1)
        amp = 16 + int(34 * abs(math.sin(i * 0.42 + 0.6)))
        col = GOLD if i in (8, 17, 25) else (CYAN if i % 4 == 0 else "#C4B5FD")
        dur = round(1.1 + (i % 5) * 0.24, 2)
        delay = round((i * 0.08) % 1.4, 2)
        bars.append(
            f'<rect class="waveBar" style="animation-duration:{dur}s;animation-delay:-{delay}s" '
            f'x="{bx}" y="{182 - amp // 2}" width="{bar_w}" height="{amp}" rx="4" fill="{col}" opacity="0.92"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="EchoSec: Resonance Protocol animated card">
  <defs>
    <linearGradient id="echoBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#4A2ED4"/>
      <stop offset="55%" stop-color="#281872"/>
      <stop offset="100%" stop-color="#130D36"/>
    </linearGradient>
    <radialGradient id="echoHalo" cx="82%" cy="18%" r="48%">
      <stop offset="0%" stop-color="{CYAN}" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="#130D36" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <style>
    @keyframes pulseBar {{
      0%, 100% {{ transform: scaleY(0.42); }}
      50% {{ transform: scaleY(1.18); }}
    }}
    .waveBar {{ transform-box: fill-box; transform-origin: center; animation: pulseBar 1.4s ease-in-out infinite; }}
  </style>

  <rect width="{w}" height="{h}" rx="14" fill="url(#echoBg)" stroke="{PURPLE}" stroke-opacity="0.55" stroke-width="1.2"/>
  <rect width="{w}" height="{h}" rx="14" fill="url(#echoHalo)"/>

  <rect x="24" y="20" width="174" height="22" rx="11" fill="#0B101D" fill-opacity="0.55" stroke="{GOLD}" stroke-opacity="0.45"/>
  <text x="111" y="34.5" text-anchor="middle" font-family="ui-monospace,Consolas,monospace" font-size="9.5" letter-spacing="1" fill="{GOLD_BRIGHT}">INTERACTIVE IR SIM</text>

  <text x="24" y="72" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="22" font-weight="800" fill="{TEXT_PRIMARY}">Investigate incidents</text>
  <text x="24" y="98" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="22" font-weight="800" fill="{TEXT_PRIMARY}">before attackers pivot.</text>
  <text x="24" y="122" font-family="Segoe UI,Inter,sans-serif" font-size="12.5" fill="#DDD6FE">
    Live browser cyber-terminal, forensics &amp; containment missions.
  </text>

  <!-- Animated Resonance Waveform -->
  <line x1="24" y1="182" x2="{w - 24}" y2="182" stroke="{CYAN}" stroke-opacity="0.25" stroke-width="1"/>
  {''.join(bars)}

  <text x="24" y="229" font-family="ui-monospace,Consolas,monospace" font-size="10" fill="#E9D5FF">JavaScript · HTML · CSS</text>
  <text x="{w - 24}" y="229" text-anchor="end" font-family="ui-monospace,Consolas,monospace" font-size="10" font-weight="700" fill="{CYAN}">PLAY LIVE DEMO ↗</text>
</svg>
"""


def render_card_diablo(repo: dict[str, Any] | None) -> str:
    w, h = 470, 246
    pushed = fmt_date((repo or {}).get("pushedAt"))
    lang_edges = ((repo or {}).get("languages") or {}).get("edges") or []
    lang_count = max(1, len(lang_edges))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="DIABLO: Windows AI Operator animated telemetry card">
  <defs>
    <linearGradient id="diabloBg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#E6C27A"/>
      <stop offset="65%" stop-color="#D19F47"/>
      <stop offset="100%" stop-color="#A87426"/>
    </linearGradient>
  </defs>
  <style>
    @keyframes scanBar {{
      0%, 100% {{ width: 58px; }}
      50% {{ width: 108px; }}
    }}
    @keyframes dotBeat {{
      0%, 100% {{ opacity: 0.45; }}
      50% {{ opacity: 1; }}
    }}
    .scanBar {{ animation: scanBar 3.6s ease-in-out infinite; }}
    .dotBeat {{ animation: dotBeat 1.8s ease-in-out infinite; }}
  </style>

  <rect width="{w}" height="{h}" rx="14" fill="url(#diabloBg)" stroke="{GOLD_BRIGHT}" stroke-opacity="0.55" stroke-width="1.2"/>

  <!-- Tile 1: Core Engine -->
  <rect x="20" y="20" width="430" height="62" rx="10" fill="#0B101D" stroke="#232E4A"/>
  <circle class="dotBeat" cx="40" cy="43" r="5" fill="{EMERALD}"/>
  <text x="56" y="47" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="16" font-weight="800" fill="{TEXT_PRIMARY}">AI Desktop Operator · Win 11</text>
  <text x="56" y="67" font-family="ui-monospace,Consolas,monospace" font-size="10.5" fill="{GOLD}">Gemini &amp; Groq · CSP/CSRF Guard · Audit Log</text>

  <!-- Tile 2: Multi-Language Telemetry -->
  <rect x="20" y="92" width="430" height="62" rx="10" fill="#0B101D" stroke="#232E4A"/>
  <circle cx="40" cy="115" r="5" fill="{CYAN}"/>
  <text x="56" y="119" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="15.5" font-weight="800" fill="{TEXT_PRIMARY}">{lang_count} Languages · 9-View UI</text>
  <text x="56" y="139" font-family="ui-monospace,Consolas,monospace" font-size="10.5" fill="{TEXT_MUTED}">Python · JS · HTML · CSS · Swift telemetry</text>
  <!-- Live Activity Bar -->
  <rect x="318" y="111" width="114" height="8" rx="4" fill="#17213B"/>
  <rect class="scanBar" x="318" y="111" width="84" height="8" rx="4" fill="{CYAN}"/>

  <!-- Tile 3: Synced Push Date -->
  <rect x="20" y="164" width="430" height="62" rx="10" fill="#0B101D" stroke="#232E4A"/>
  <circle cx="40" cy="187" r="5" fill="{PURPLE}"/>
  <text x="56" y="191" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="15.5" font-weight="800" fill="{TEXT_PRIMARY}">Last Push · {esc(pushed)}</text>
  <text x="56" y="211" font-family="ui-monospace,Consolas,monospace" font-size="10.5" fill="{TEXT_MUTED}">Controlled file audits, search &amp; multi-step ops</text>
</svg>
"""


def render_card_password(repo: dict[str, Any] | None) -> str:
    w, h = 470, 246
    dots: list[str] = []
    # Subtle animated dot-matrix background inspired by Video 2's monochrome terminal card
    for row in range(6):
        for col in range(18):
            if (row + col) % 3 == 0:
                dx = 26 + col * 24
                dy = 26 + row * 24
                fill = CYAN if (row + col) % 9 == 0 else (GOLD if (row * col) % 7 == 0 else "#475569")
                delay = round(((row * 7 + col * 3) % 15) * 0.2, 2)
                dots.append(
                    f'<circle class="mDot" style="animation-delay:{delay}s" cx="{dx}" cy="{dy}" r="2.2" fill="{fill}"/>'
                )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Password Recovery Tool animated matrix terminal card">
  <style>
    @keyframes dotTwinkle {{
      0%, 100% {{ opacity: 0.16; }}
      50% {{ opacity: 0.85; }}
    }}
    @keyframes sweep {{
      0% {{ transform: translateX(-160px); }}
      100% {{ transform: translateX(480px); }}
    }}
    @keyframes blinkCur {{
      0%, 49% {{ opacity: 1; }}
      50%, 100% {{ opacity: 0; }}
    }}
    .mDot {{ animation: dotTwinkle 3.2s ease-in-out infinite; }}
    .sweep {{ animation: sweep 4.2s linear infinite; }}
    .blinkCur {{ animation: blinkCur 1s steps(1) infinite; }}
  </style>

  <defs>
    <clipPath id="passClip"><rect width="{w}" height="{h}" rx="14"/></clipPath>
    <linearGradient id="sweepGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{CYAN}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{CYAN}" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="{CYAN}" stop-opacity="0"/>
    </linearGradient>
  </defs>

  <g clip-path="url(#passClip)">
    <rect width="{w}" height="{h}" rx="14" fill="#070A12"/>
    {''.join(dots)}
    <rect class="sweep" x="0" y="0" width="150" height="{h}" fill="url(#sweepGrad)"/>
  </g>
  <rect width="{w}" height="{h}" rx="14" fill="none" stroke="{BORDER}" stroke-width="1.3"/>

  <!-- Centered Matrix Headline -->
  <text x="235" y="76" text-anchor="middle" font-family="ui-monospace,Consolas,Menlo,monospace" font-size="22" font-weight="800" letter-spacing="2.6" fill="{TEXT_PRIMARY}">- PASS RECOVERY -</text>
  <text x="235" y="106" text-anchor="middle" font-family="ui-monospace,Consolas,Menlo,monospace" font-size="14" font-weight="700" letter-spacing="2" fill="{GOLD}">ZIP (AES-256) · PDF</text>
  <text x="235" y="132" text-anchor="middle" font-family="ui-monospace,Consolas,monospace" font-size="11" fill="{TEXT_MUTED}">Dictionary · Brute-Force · Hybrid + Leet Mutations</text>

  <!-- Live Command Bar -->
  <rect x="24" y="164" width="422" height="44" rx="9" fill="#0E1424" stroke="#273554"/>
  <text x="38" y="190" font-family="ui-monospace,Consolas,monospace" font-size="11" fill="{EMERALD}">$ <tspan fill="{TEXT_PRIMARY}">python recovery_tool.py --hybrid</tspan></text>
  <rect class="blinkCur" x="304" y="179" width="7" height="14" fill="{CYAN}"/>
  <rect x="366" y="173" width="70" height="26" rx="6" fill="#F4F7FF"/>
  <text x="401" y="190" text-anchor="middle" font-family="Segoe UI,Inter,sans-serif" font-size="11" font-weight="800" fill="#070A12">Tkinter</text>

  <text x="24" y="230" font-family="ui-monospace,Consolas,monospace" font-size="10" fill="{TEXT_DIM}">pikepdf · pyzipper · non-blocking live stats</text>
</svg>
"""


def render_card_cyberportal(repo: dict[str, Any] | None) -> str:
    w, h = 470, 246
    cx, cy = 235, 134
    nodes = [
        (88, 72, "React + TS", CYAN),
        (382, 72, "Supabase", EMERALD),
        (68, 144, "OTP Auth", GOLD),
        (402, 144, "n8n Hooks", PURPLE),
        (124, 198, "PDF Case", GOLD),
        (348, 198, "Live Track", CYAN),
    ]
    edges_svg: list[str] = []
    nodes_svg: list[str] = []
    for i, (nx, ny, label, col) in enumerate(nodes):
        edges_svg.append(
            f'<line x1="{cx}" y1="{cy}" x2="{nx}" y2="{ny}" stroke="{col}" stroke-opacity="0.32" stroke-width="1.4"/>'
            f'<line class="flowEdge" style="animation-delay:-{i * 0.45:.2f}s" x1="{cx}" y1="{cy}" x2="{nx}" y2="{ny}" '
            f'stroke="{col}" stroke-width="2" stroke-dasharray="6 22"/>'
        )
        nodes_svg.append(
            f'<circle class="nodePulse" style="animation-delay:-{i * 0.35:.2f}s" cx="{nx}" cy="{ny}" r="9" fill="{col}" fill-opacity="0.22"/>'
            f'<circle cx="{nx}" cy="{ny}" r="4.5" fill="{col}"/>'
            f'<text x="{nx}" y="{ny + 20}" text-anchor="middle" font-family="ui-monospace,Consolas,monospace" font-size="9.5" font-weight="600" fill="{TEXT_PRIMARY}">{esc(label)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Cyber Crime Portal animated workflow graph card">
  <defs>
    <radialGradient id="cpBg" cx="50%" cy="54%" r="65%">
      <stop offset="0%" stop-color="#0E4A42"/>
      <stop offset="58%" stop-color="#082428"/>
      <stop offset="100%" stop-color="#06121A"/>
    </radialGradient>
  </defs>
  <style>
    @keyframes edgeFlow {{
      0% {{ stroke-dashoffset: 28; }}
      100% {{ stroke-dashoffset: 0; }}
    }}
    @keyframes nodeBeat {{
      0%, 100% {{ opacity: 0.25; }}
      50% {{ opacity: 0.85; }}
    }}
    .flowEdge {{ animation: edgeFlow 1.8s linear infinite; }}
    .nodePulse {{ animation: nodeBeat 2.6s ease-in-out infinite; }}
  </style>

  <rect width="{w}" height="{h}" rx="14" fill="url(#cpBg)" stroke="{EMERALD}" stroke-opacity="0.45" stroke-width="1.2"/>

  <!-- Top Left Language Badge -->
  <rect x="20" y="18" width="96" height="22" rx="11" fill="#0B101D" fill-opacity="0.72" stroke="{CYAN}" stroke-opacity="0.45"/>
  <circle cx="33" cy="29" r="3.5" fill="#3178C6"/>
  <text x="43" y="32.5" font-family="ui-monospace,Consolas,monospace" font-size="9.5" fill="{TEXT_PRIMARY}">TypeScript</text>
  <text x="{w - 20}" y="32.5" text-anchor="end" font-family="ui-monospace,Consolas,monospace" font-size="9.5" fill="{EMERALD}">FULL-STACK PORTAL</text>

  <!-- Animated Hub-and-Spoke Graph -->
  {''.join(edges_svg)}
  {''.join(nodes_svg)}

  <!-- Center Hub Pill -->
  <rect x="{cx - 72}" y="{cy - 18}" width="144" height="36" rx="10" fill="#F4F7FF" stroke="{EMERALD}" stroke-width="2"/>
  <text x="{cx}" y="{cy + 4.5}" text-anchor="middle" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="13.5" font-weight="800" fill="#07181C">Cyber Report</text>
</svg>
"""


def render_activity(calendar: dict[str, Any], current_streak: int, best_streak: int) -> str:
    w, h = 960, 214
    weeks = calendar.get("weeks") or []
    total = int(calendar.get("totalContributions") or 0)
    # Keep latest 52 weeks cleanly
    weeks = weeks[-52:]

    # WuWa heatmap palette: deep slate -> indigo -> purple -> cyan -> gold peak
    def cell_color(count: int) -> str:
        if count <= 0:
            return "#141B2E"
        if count <= 2:
            return "#313E73"
        if count <= 5:
            return "#6B5CE7"
        if count <= 10:
            return CYAN
        return GOLD

    cells: list[str] = []
    month_labels: list[str] = []
    last_month = ""
    start_x = 32
    start_y = 70
    size = 10
    step = 12.6

    for w_idx, week in enumerate(weeks):
        wx = round(start_x + w_idx * step, 1)
        days = week.get("contributionDays") or []
        if days:
            d0 = days[0].get("date", "")
            try:
                m_lbl = date.fromisoformat(d0).strftime("%b")
            except ValueError:
                m_lbl = ""
            if m_lbl and m_lbl != last_month and w_idx < 50:
                month_labels.append(
                    f'<text x="{wx}" y="58" font-family="ui-monospace,Consolas,monospace" font-size="9.5" fill="{TEXT_DIM}">{m_lbl}</text>'
                )
                last_month = m_lbl
        for d_idx, day in enumerate(days[:7]):
            wy = round(start_y + d_idx * 13.2, 1)
            cnt = int(day.get("contributionCount") or 0)
            col = cell_color(cnt)
            cells.append(f'<rect x="{wx}" y="{wy}" width="{size}" height="{size}" rx="2.2" fill="{col}"/>')

    # Legend swatches
    legend_colors = ["#141B2E", "#313E73", "#6B5CE7", CYAN, GOLD]
    legend_svg = [
        f'<text x="530" y="188" font-family="ui-monospace,Consolas,monospace" font-size="9.5" fill="{TEXT_DIM}">Less</text>'
    ]
    for i, col in enumerate(legend_colors):
        legend_svg.append(f'<rect x="{562 + i * 14}" y="179" width="10" height="10" rx="2.2" fill="{col}"/>')
    legend_svg.append(
        f'<text x="636" y="188" font-family="ui-monospace,Consolas,monospace" font-size="9.5" fill="{TEXT_DIM}">More</text>'
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="GitHub contribution heatmap and streak stats">
  <rect width="{w}" height="{h}" rx="14" fill="{CARD_BG}" stroke="{BORDER}" stroke-width="1.2"/>

  <text x="32" y="34" font-family="ui-monospace,Consolas,monospace" font-size="11.5" font-weight="700" letter-spacing="1.8" fill="{GOLD}">&gt; ACTIVITY</text>
  <text x="684" y="34" text-anchor="end" font-family="ui-monospace,Consolas,monospace" font-size="10" fill="{TEXT_DIM}">52-WEEK RESONANCE HEATMAP</text>

  {''.join(month_labels)}
  {''.join(cells)}
  {''.join(legend_svg)}

  <line x1="712" y1="28" x2="712" y2="{h - 24}" stroke="{BORDER}"/>

  <!-- Right Streak Summary -->
  <text x="738" y="54" font-family="ui-monospace,Consolas,monospace" font-size="9.5" letter-spacing="1.4" fill="{TEXT_DIM}">CURRENT STREAK</text>
  <text x="738" y="79" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="22" font-weight="800" fill="{CYAN}">{current_streak} day{"s" if current_streak != 1 else ""}</text>

  <text x="738" y="111" font-family="ui-monospace,Consolas,monospace" font-size="9.5" letter-spacing="1.4" fill="{TEXT_DIM}">BEST STREAK</text>
  <text x="738" y="136" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="22" font-weight="800" fill="{GOLD}">{best_streak} day{"s" if best_streak != 1 else ""}</text>

  <text x="738" y="168" font-family="ui-monospace,Consolas,monospace" font-size="9.5" letter-spacing="1.4" fill="{TEXT_DIM}">LAST 12 MONTHS</text>
  <text x="738" y="190" font-family="Segoe UI,Inter,system-ui,sans-serif" font-size="18.5" font-weight="800" fill="{EMERALD}">{total} contributions</text>

  {wuwa_corners(w, h, inset=10, arm=12, color=GOLD, opacity=0.45)}
</svg>
"""


def load_data(snapshot_path: Path | None) -> dict[str, Any]:
    if snapshot_path and snapshot_path.exists():
        return json.loads(snapshot_path.read_text(encoding="utf-8-sig"))
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return fetch_github_graphql(token)
    raise RuntimeError("No GITHUB_TOKEN/GH_TOKEN set and no --snapshot JSON provided.")


def build_all(snapshot_path: Path | None = None, skip_network: bool = False) -> list[Path]:
    raw = load_data(snapshot_path)
    user = (raw.get("data") or {}).get("user") or {}
    repos = ((user.get("repositories") or {}).get("nodes")) or []
    repo_map = {r["name"]: r for r in repos if r.get("name")}

    contrib = user.get("contributionsCollection") or {}
    calendar = contrib.get("contributionCalendar") or {}
    weeks = calendar.get("weeks") or []
    total_contribs = int(calendar.get("totalContributions") or 0)
    current_streak, best_streak = compute_streaks(weeks)
    languages = aggregate_languages(repos)
    commits = collect_recent_commits(repos, limit=8)
    public_repos = int((user.get("repositories") or {}).get("totalCount") or len(repos))

    if skip_network:
        weather = {
            "city": CITY_LABEL,
            "temp_c": 24,
            "code": 0,
            "is_day": True,
            "condition": "Clear Sky",
            "kind": "clear",
        }
        avatar_uri = None
    else:
        weather = fetch_weather()
        avatar_uri = fetch_avatar_data_uri(user.get("avatarUrl"))

    ASSETS.mkdir(parents=True, exist_ok=True)
    outputs = {
        ASSETS / "tiny-room.svg": render_tiny_room(weather, commits, languages),
        ASSETS / "about-stats.svg": render_about_stats(
            user, total_contribs, public_repos, len(languages), best_streak, avatar_uri
        ),
        ASSETS / "featured-portfolio.svg": render_featured_portfolio(repo_map.get("CYBERSECURITY-PORTFOLIO")),
        ASSETS / "card-echosec.svg": render_card_echosec(repo_map.get("echosec-resonance-protocol")),
        ASSETS / "card-diablo.svg": render_card_diablo(repo_map.get("DIABLO-Windows-AI-Operator")),
        ASSETS / "card-password.svg": render_card_password(repo_map.get("password-recovery-tool")),
        ASSETS / "card-cyberportal.svg": render_card_cyberportal(repo_map.get("cyber-crime-portal")),
        ASSETS / "activity.svg": render_activity(calendar, current_streak, best_streak),
    }

    written: list[Path] = []
    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(path)
    return written


def run_self_test() -> None:
    import xml.etree.ElementTree as ET

    sample_weeks = [
        {
            "contributionDays": [
                {"date": "2026-12-27", "contributionCount": 2},
                {"date": "2026-12-28", "contributionCount": 5},
                {"date": "2026-12-29", "contributionCount": 1},
                {"date": "2026-12-30", "contributionCount": 0},
                {"date": "2026-12-31", "contributionCount": 0},
            ]
        }
    ]
    cur, best = compute_streaks(sample_weeks)
    assert (cur, best) == (0, 3), f"Expected (0, 3), got {(cur, best)}"

    sample_weeks_active = [
        {
            "contributionDays": [
                {"date": "2026-12-29", "contributionCount": 1},
                {"date": "2026-12-30", "contributionCount": 4},
                {"date": "2026-12-31", "contributionCount": 0},
            ]
        }
    ]
    cur2, best2 = compute_streaks(sample_weeks_active)
    assert (cur2, best2) == (2, 2), f"Expected (2, 2), got {(cur2, best2)}"

    # Verify every rendered SVG parses as strict valid XML and contains no <script>
    weather = {"city": "Vadodara, India", "temp_c": 24, "code": 0, "is_day": True, "condition": "Clear Sky", "kind": "clear"}
    svgs = [
        render_tiny_room(weather, [{"repo": "diablo", "message": "Test <escaping> & quotes"}], [{"name": "Python", "color": "#3572A5"}]),
        render_about_stats({"followers": {"totalCount": 1}}, 104, 13, 10, 3, None),
        render_featured_portfolio({"pushedAt": "2026-12-28T03:27:34Z"}),
        render_card_echosec(None),
        render_card_diablo({"pushedAt": "2026-12-30T10:41:27Z", "languages": {"edges": [1, 2, 3]}}),
        render_card_password(None),
        render_card_cyberportal(None),
        render_activity({"totalContributions": 104, "weeks": sample_weeks_active}, 2, 3),
    ]
    for idx, svg in enumerate(svgs):
        assert "<script" not in svg.lower(), f"SVG #{idx} must not contain script tags"
        ET.fromstring(svg)
    print(f"Self-test passed: streak logic and all {len(svgs)} SVGs validated as strict XML.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build RudraNoir GitHub profile SVGs.")
    parser.add_argument("--snapshot", type=Path, help="Optional local GitHub GraphQL JSON snapshot.")
    parser.add_argument("--skip-network", action="store_true", help="Skip live weather/avatar fetches.")
    parser.add_argument("--self-test", action="store_true", help="Run built-in validation tests and exit.")
    args = parser.parse_args()

    if args.self_test:
        run_self_test()
        return

    written = build_all(snapshot_path=args.snapshot, skip_network=args.skip_network)
    print(f"Generated {len(written)} SVGs in {ASSETS}")


if __name__ == "__main__":
    main()
