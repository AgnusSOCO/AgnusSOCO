#!/usr/bin/env python3
"""
SOCO PWA (AgnusSOCO) — Live GitHub Profile Telemetry & Visual Generator
Zero external dependencies (Python 3 stdlib only).
Fetches live GitHub contribution calendars across all active years (including
anonymized private contributions when enabled on the profile) and renders
matching Dark & Light theme SVGs aligned with SOCO PWA's design system.
"""

from __future__ import annotations

import json
import math
import os
import re
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "AgnusSOCO")
START_YEAR = int(os.environ.get("START_YEAR", "2024"))
MIN_REPO_DISPLAY = int(os.environ.get("MIN_REPO_DISPLAY", "150"))
PROFILE_TOKEN = os.environ.get("PROFILE_TOKEN", "").strip()
OUT_DIR = Path(os.environ.get("OUT_DIR", "assets"))

FONT_SANS = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

THEMES = {
    "dark": {
        "bg": "#0a0b0d",
        "bg_deep": "#050608",
        "card": "#111318",
        "card_alt": "#151820",
        "border": "#222731",
        "border_soft": "#1b1f27",
        "grid": "#1d222c",
        "text": "#f5f7fa",
        "text_sec": "#9aa3ad",
        "text_muted": "#6e7784",
        "cyan": "#22d3ee",
        "cyan_hi": "#67e8f9",
        "cyan_dim": "#0e7490",
        "cyan_bg": "#082f3a",
        "blue": "#2563eb",
        "blue_soft": "#3b82f6",
        "amber": "#f59e0b",
        "amber_bg": "#2b1e07",
        "green": "#10b981",
        "green_bg": "#062b21",
        "dot": "#262c36",
        "logo_fg": "#f5f7fa",
        "logo_bg": "#0a0b0d",
        "iso_levels": [
            ("#171b22", "#12151b", "#0e1116"),  # 0
            ("#0e4a5e", "#0a3848", "#072834"),  # 1
            ("#0891b2", "#077490", "#055970"),  # 2
            ("#22d3ee", "#06b6d4", "#0891b2"),  # 3
            ("#67e8f9", "#22d3ee", "#06b6d4"),  # 4
            ("#fbbf24", "#f59e0b", "#b45309"),  # peak highlight
        ],
    },
    "light": {
        "bg": "#ffffff",
        "bg_deep": "#f8fafc",
        "card": "#f6f8fa",
        "card_alt": "#eef2f6",
        "border": "#d8dee4",
        "border_soft": "#e5e9ef",
        "grid": "#e2e8f0",
        "text": "#0a0b0d",
        "text_sec": "#475569",
        "text_muted": "#64748b",
        "cyan": "#0891b2",
        "cyan_hi": "#06b6d4",
        "cyan_dim": "#0e7490",
        "cyan_bg": "#ecfeff",
        "blue": "#2563eb",
        "blue_soft": "#3b82f6",
        "amber": "#d97706",
        "amber_bg": "#fef3c7",
        "green": "#059669",
        "green_bg": "#d1fae5",
        "dot": "#cbd5e1",
        "logo_fg": "#0a0b0d",
        "logo_bg": "#ffffff",
        "iso_levels": [
            ("#e9eef4", "#dce3ec", "#cdd6e2"),  # 0
            ("#a5f3fc", "#67e8f9", "#22d3ee"),  # 1
            ("#22d3ee", "#06b6d4", "#0891b2"),  # 2
            ("#0891b2", "#0e7490", "#155e75"),  # 3
            ("#2563eb", "#1d4ed8", "#1e40af"),  # 4
            ("#f59e0b", "#d97706", "#b45309"),  # peak highlight
        ],
    },
}


def http_get(url: str, headers: dict[str, str] | None = None) -> str:
    hdrs = {"User-Agent": "SOCO-PWA-Profile-Telemetry/1.0"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", "ignore")


def fetch_contribution_data(username: str, start_year: int) -> dict:
    now = datetime.now(timezone.utc)
    current_year = now.year
    today_str = now.strftime("%Y-%m-%d")

    daily: dict[str, tuple[int, int]] = {}
    yearly_totals: dict[int, int] = {}

    for yr in range(start_year, current_year + 1):
        url = f"https://github.com/users/{username}/contributions?from={yr}-01-01&to={yr}-12-31"
        html = http_get(url)
        m = re.search(r"([\d,]+)\s+contributions?\s+in\s+" + str(yr), html)
        yearly_totals[yr] = int(m.group(1).replace(",", "")) if m else 0

        id_to_date: dict[str, tuple[str, int]] = {}
        for tag in re.findall(r'<td[^>]+data-date="\d{4}-\d{2}-\d{2}"[^>]*>', html):
            idm = re.search(r'id="([^"]+)"', tag)
            dm = re.search(r'data-date="(\d{4}-\d{2}-\d{2})"', tag)
            lm = re.search(r'data-level="(\d)"', tag)
            if idm and dm:
                id_to_date[idm.group(1)] = (dm.group(1), int(lm.group(1)) if lm else 0)

        for m_tip in re.finditer(r'<tool-tip[^>]*for="([^"]+)"[^>]*>(.*?)</tool-tip>', html, re.S):
            tid, txt = m_tip.group(1), m_tip.group(2).strip()
            if tid in id_to_date:
                dt, lvl = id_to_date[tid]
                cm = re.match(r"(\d+)\s+contribution", txt)
                cnt = int(cm.group(1)) if cm else 0
                daily[dt] = (cnt, lvl)

    # Filter out future dates beyond today
    dates = sorted(d for d in daily.keys() if d <= today_str)
    lifetime_total = sum(yearly_totals.values())
    parsed_total = sum(daily[d][0] for d in dates)
    if parsed_total > lifetime_total:
        lifetime_total = parsed_total

    # Rolling 365 days
    cutoff_365 = (now - timedelta(days=365)).strftime("%Y-%m-%d")
    last_365_dates = [d for d in dates if d >= cutoff_365]
    last_365_total = sum(daily[d][0] for d in last_365_dates)

    # Streaks, peak day, active days, monthly & weekday breakdowns
    active_days = 0
    longest_streak = 0
    longest_range = ("", "")
    run = 0
    run_start = ""
    peak_day = ("", 0)
    monthly = defaultdict(int)
    weekdays = {k: 0 for k in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}

    for d in dates:
        cnt, _ = daily[d]
        if cnt > 0:
            active_days += 1
            if run == 0:
                run_start = d
            run += 1
            if run > longest_streak:
                longest_streak = run
                longest_range = (run_start, d)
            if cnt > peak_day[1]:
                peak_day = (d, cnt)
            monthly[d[:7]] += cnt
            wd = datetime.strptime(d, "%Y-%m-%d").strftime("%a")
            weekdays[wd] += cnt
        else:
            run = 0

    # Current streak (ending today or yesterday if no push yet today)
    cur_streak = 0
    cur_end = now
    if daily.get(cur_end.strftime("%Y-%m-%d"), (0, 0))[0] == 0:
        cur_end = now - timedelta(days=1)
    cur_start = cur_end
    check_d = cur_end
    while daily.get(check_d.strftime("%Y-%m-%d"), (0, 0))[0] > 0:
        cur_streak += 1
        cur_start = check_d
        check_d -= timedelta(days=1)

    # Build exact last 12 months list (including current month)
    months_12 = []
    y, m = now.year, now.month
    for _ in range(12):
        key = f"{y:04d}-{m:02d}"
        lbl = datetime(y, m, 1).strftime("%b")
        months_12.append((key, lbl, monthly.get(key, 0)))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months_12.reverse()

    # Build exact 52-week x 7-day grid ending on current week (Sunday-start like GitHub)
    # Find the Sunday of the week 51 weeks before this week's Sunday
    days_since_sunday = (now.weekday() + 1) % 7
    this_sunday = (now - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0)
    grid_start = this_sunday - timedelta(weeks=51)
    grid_52 = []  # 52 weeks x 7 days
    for wk in range(52):
        col = []
        for dy in range(7):
            dt_obj = grid_start + timedelta(days=wk * 7 + dy)
            ds = dt_obj.strftime("%Y-%m-%d")
            if ds > today_str:
                col.append((ds, -1, 0))
            else:
                cnt, lvl = daily.get(ds, (0, 0))
                col.append((ds, cnt, lvl))
        grid_52.append(col)

    # Repo count (optional authenticated enrichment via PROFILE_TOKEN)
    repo_label = f"{MIN_REPO_DISPLAY}+"
    if PROFILE_TOKEN:
        try:
            ujson = json.loads(
                http_get(
                    "https://api.github.com/user",
                    headers={"Authorization": f"Bearer {PROFILE_TOKEN}", "Accept": "application/vnd.github+json"},
                )
            )
            tot_repos = int(ujson.get("public_repos", 0)) + int(ujson.get("total_private_repos", 0))
            if tot_repos > 0:
                repo_label = str(tot_repos)
        except Exception:
            pass

    # YoY growth vs previous year
    cur_yr_total = yearly_totals.get(current_year, 0)
    prev_yr_total = yearly_totals.get(current_year - 1, 0)
    if prev_yr_total > 0:
        yoy_pct = round(((cur_yr_total - prev_yr_total) / prev_yr_total) * 100)
    else:
        yoy_pct = 0

    best_wd = max(weekdays.items(), key=lambda kv: kv[1])
    active_365 = sum(1 for d in last_365_dates if daily[d][0] > 0)
    avg_per_active = round(last_365_total / max(active_365, 1), 1)
    avg_per_week = round(last_365_total / 52.0, 1)

    return {
        "username": username,
        "generated_date": now.strftime("%b %d, %Y"),
        "generated_iso": now.strftime("%Y-%m-%d"),
        "current_year": current_year,
        "prev_year": current_year - 1,
        "yearly_totals": yearly_totals,
        "lifetime_total": lifetime_total,
        "cur_yr_total": cur_yr_total,
        "prev_yr_total": prev_yr_total,
        "yoy_pct": yoy_pct,
        "last_365_total": last_365_total,
        "avg_per_week": avg_per_week,
        "avg_per_active": avg_per_active,
        "active_days": active_days,
        "cur_streak": cur_streak,
        "cur_streak_range": (cur_start.strftime("%b %d"), cur_end.strftime("%b %d")) if cur_streak > 0 else ("—", "—"),
        "longest_streak": longest_streak,
        "longest_range": longest_range,
        "peak_day": peak_day,
        "months_12": months_12,
        "weekdays": weekdays,
        "best_weekday": best_wd,
        "grid_52": grid_52,
        "repo_label": repo_label,
    }


def fmt_date_short(iso_d: str) -> str:
    if not iso_d:
        return "—"
    return datetime.strptime(iso_d, "%Y-%m-%d").strftime("%b %d, %Y")


def fmt_date_md(iso_d: str) -> str:
    if not iso_d:
        return "—"
    return datetime.strptime(iso_d, "%Y-%m-%d").strftime("%b %d")


def render_soco_emblem(cx: float, cy: float, r: float, t: dict) -> str:
    """Crisp pure-vector geometric recreation of the SOCO PWA orbital node emblem."""
    # Scale coordinate system cleanly from a 200x200 canonical logo space
    s = r / 84.0
    tx = cx - 100 * s
    ty = cy - 100 * s
    fg = t["logo_fg"]
    bg = t["logo_bg"]
    cyan = t["cyan"]
    return f"""
  <g transform="translate({tx:.2f}, {ty:.2f}) scale({s:.4f})">
    <!-- Outer segmented ring (split at top & bottom + around 3 perimeter nodes) -->
    <circle cx="100" cy="100" r="80" fill="none" stroke="{fg}" stroke-width="9.5"/>
    <!-- Clean architectural top & bottom splits -->
    <rect x="96" y="12" width="8" height="18" fill="{bg}"/>
    <rect x="96" y="170" width="8" height="18" fill="{bg}"/>

    <!-- Primary geodesic arc: top-right node to lower-left perimeter -->
    <path d="M 157 44 A 118 118 0 0 0 74 176" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>

    <!-- Curved arc: top-right node into central hub -->
    <path d="M 157 44 A 86 86 0 0 1 106 105" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>

    <!-- Curved arc: central hub to bottom-right node -->
    <path d="M 106 105 A 96 96 0 0 1 153 162" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>

    <!-- Crossing arc 1 (upper-left to center) with crisp gap halo -->
    <path d="M 34 55 A 92 92 0 0 1 103 103" fill="none" stroke="{bg}" stroke-width="14.5" stroke-linecap="round"/>
    <path d="M 34 55 A 92 92 0 0 1 103 103" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>

    <!-- Crossing arc 2 (left node to center) with crisp gap halo -->
    <path d="M 20 103 A 104 104 0 0 1 103 105" fill="none" stroke="{bg}" stroke-width="14.5" stroke-linecap="round"/>
    <path d="M 20 103 A 104 104 0 0 1 103 105" fill="none" stroke="{fg}" stroke-width="6.8" stroke-linecap="round"/>

    <!-- Central hub node -->
    <circle cx="104" cy="105" r="19.5" fill="{bg}"/>
    <circle cx="104" cy="105" r="15.5" fill="{fg}"/>
    <circle cx="104" cy="105" r="5.5" fill="{cyan}" class="pulse-core"/>

    <!-- Perimeter Node 1: Top-Right -->
    <circle cx="158" cy="44" r="13.5" fill="{bg}"/>
    <circle cx="158" cy="44" r="8.8" fill="{cyan}"/>

    <!-- Perimeter Node 2: Left -->
    <circle cx="20" cy="103" r="13.5" fill="{bg}"/>
    <circle cx="20" cy="103" r="8.8" fill="{fg}"/>

    <!-- Perimeter Node 3: Bottom-Right -->
    <circle cx="153" cy="162" r="13.5" fill="{bg}"/>
    <circle cx="153" cy="162" r="8.8" fill="{fg}"/>
  </g>"""


def generate_hero(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 236
    is_dark = theme_name == "dark"
    glow_op_1 = "0.22" if is_dark else "0.14"
    glow_op_2 = "0.18" if is_dark else "0.10"
    dot_op = "0.35" if is_dark else "0.55"

    emblem = render_soco_emblem(116, 118, 56, t)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="SOCO PWA — AgnusSOCO">
  <defs>
    <pattern id="dotGrid-{theme_name}" width="22" height="22" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{t['dot']}" fill-opacity="{dot_op}"/>
    </pattern>
    <radialGradient id="glowCyan-{theme_name}" cx="15%" cy="48%" r="44%">
      <stop offset="0%" stop-color="{t['cyan']}" stop-opacity="{glow_op_1}"/>
      <stop offset="100%" stop-color="{t['cyan']}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glowBlue-{theme_name}" cx="92%" cy="88%" r="46%">
      <stop offset="0%" stop-color="{t['blue']}" stop-opacity="{glow_op_2}"/>
      <stop offset="100%" stop-color="{t['blue']}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="accentBar-{theme_name}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="{t['cyan']}" stop-opacity="0"/>
      <stop offset="28%" stop-color="{t['cyan']}" stop-opacity="1"/>
      <stop offset="72%" stop-color="{t['blue']}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{t['blue']}" stop-opacity="0"/>
    </linearGradient>
    <clipPath id="heroClip-{theme_name}">
      <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16"/>
    </clipPath>
  </defs>
  <style>
    .orbit-spin {{
      transform-origin: 116px 118px;
      animation: spin 42s linear infinite;
    }}
    .orbit-spin-rev {{
      transform-origin: 116px 118px;
      animation: spinRev 60s linear infinite;
    }}
    .pulse-dot {{
      animation: pulse 2.4s ease-in-out infinite;
    }}
    .pulse-core {{
      animation: pulseCore 3.2s ease-in-out infinite;
    }}
    .scan-line {{
      animation: scanSlide 7s ease-in-out infinite;
    }}
    @keyframes spin {{
      from {{ transform: rotate(0deg); }}
      to {{ transform: rotate(360deg); }}
    }}
    @keyframes spinRev {{
      from {{ transform: rotate(360deg); }}
      to {{ transform: rotate(0deg); }}
    }}
    @keyframes pulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.35; }}
    }}
    @keyframes pulseCore {{
      0%, 100% {{ opacity: 0.95; }}
      50% {{ opacity: 0.45; }}
    }}
    @keyframes scanSlide {{
      0% {{ transform: translateX(-220px); opacity: 0; }}
      20% {{ opacity: 0.95; }}
      80% {{ opacity: 0.95; }}
      100% {{ transform: translateX(220px); opacity: 0; }}
    }}
  </style>

  <g clip-path="url(#heroClip-{theme_name})">
    <rect x="0" y="0" width="{w}" height="{h}" fill="{t['bg']}"/>
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#dotGrid-{theme_name})"/>
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#glowCyan-{theme_name})"/>
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#glowBlue-{theme_name})"/>

    <!-- Subtle orbital telemetry rings around logo -->
    <circle cx="116" cy="118" r="78" stroke="{t['cyan']}" stroke-opacity="0.22" stroke-width="1" stroke-dasharray="4 7" class="orbit-spin"/>
    <circle cx="116" cy="118" r="68" stroke="{t['border']}" stroke-width="1" stroke-dasharray="24 14" class="orbit-spin-rev"/>

    <!-- SOCO PWA official geometric orbital emblem -->
    {emblem}

    <!-- Top status pill -->
    <rect x="224" y="34" width="268" height="26" rx="13" fill="{t['cyan_bg']}" stroke="{t['cyan']}" stroke-opacity="0.35" stroke-width="1"/>
    <circle cx="240" cy="47" r="4" fill="{t['cyan']}" class="pulse-dot"/>
    <text x="252" y="51" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" letter-spacing="0.9">SHIPPING DAILY · LAS VEGAS × CDMX</text>

    <!-- Right-side heritage tag -->
    <text x="844" y="51" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10.5" font-weight="500" letter-spacing="1.0">EST. 1994 // 30+ YRS ENGINEERING</text>

    <!-- Brand Title + Handle -->
    <text x="224" y="109" fill="{t['text']}" font-family="{FONT_SANS}" font-size="44" font-weight="800" letter-spacing="-1.3">SOCO PWA</text>
    <text x="466" y="109" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="20" font-weight="600" letter-spacing="-0.3">/ AgnusSOCO</text>

    <!-- Tagline -->
    <text x="225" y="141" fill="{t['text_sec']}" font-family="{FONT_SANS}" font-size="16" font-weight="400">We build the systems that run what matters — trusted by banks, gov &amp; enterprises.</text>

    <!-- Divider -->
    <line x1="224" y1="166" x2="844" y2="166" stroke="{t['border']}" stroke-width="1"/>

    <!-- Bottom capability bar -->
    <g font-family="{FONT_MONO}" font-size="11" font-weight="600" letter-spacing="0.7">
      <circle cx="230" cy="193" r="3" fill="{t['cyan']}"/>
      <text x="240" y="197" fill="{t['text_sec']}">AGENTIC AI</text>

      <circle cx="348" cy="193" r="3" fill="{t['blue_soft']}"/>
      <text x="358" y="197" fill="{t['text_sec']}">CYBERSECURITY</text>

      <circle cx="490" cy="193" r="3" fill="{t['amber']}"/>
      <text x="500" y="197" fill="{t['text_sec']}">MISSION-GRADE SOFTWARE</text>

      <circle cx="690" cy="193" r="3" fill="{t['green']}"/>
      <text x="700" y="197" fill="{t['text_sec']}">CLOUD &amp; FINTECH</text>
    </g>

    <!-- Animated bottom scanline -->
    <rect x="0" y="{h-3}" width="{w}" height="3" fill="{t['border_soft']}"/>
    <rect x="200" y="{h-3}" width="480" height="3" fill="url(#accentBar-{theme_name})" class="scan-line"/>
  </g>
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def generate_stats_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 276

    yoy = stats["yoy_pct"]
    yoy_sign = "+" if yoy >= 0 else ""
    yoy_text = f"{yoy_sign}{yoy}% YoY"
    yoy_col = t["green"] if yoy >= 0 else t["amber"]
    yoy_bg = t["green_bg"] if yoy >= 0 else t["amber_bg"]

    peak_date, peak_cnt = stats["peak_day"]
    lr_start, lr_end = stats["longest_range"]
    best_wd_name, best_wd_cnt = stats["best_weekday"]
    cs_start, cs_end = stats["cur_streak_range"]
    cur_streak_sub = f"{cs_start} – {cs_end}" if stats["cur_streak"] > 0 else "Ready for next push"
    longest_sub = f"{fmt_date_md(lr_start)} – {fmt_date_short(lr_end)}" if lr_start else "—"

    # 4 top bento tiles: x=24, width=196, gap=16 -> 24 + 4*196 + 3*16 = 856 (24px right margin)
    top_tiles = [
        {
            "label": "LIFETIME PUSHES",
            "value": f"{stats['lifetime_total']:,}",
            "val_color": t["cyan"],
            "sub": f"Since Aug {START_YEAR} · All repos",
            "accent": t["cyan"],
            "pill": None,
        },
        {
            "label": f"{stats['current_year']} VELOCITY",
            "value": f"{stats['cur_yr_total']:,}",
            "val_color": t["text"],
            "sub": f"vs {stats['prev_yr_total']:,} in {stats['prev_year']}",
            "accent": t["green"],
            "pill": (yoy_text, yoy_col, yoy_bg),
        },
        {
            "label": "LAST 365 DAYS",
            "value": f"{stats['last_365_total']:,}",
            "val_color": t["text"],
            "sub": f"~{stats['avg_per_week']}/wk · {stats['avg_per_active']}/day",
            "accent": t["blue_soft"],
            "pill": None,
        },
        {
            "label": "PEAK SINGLE DAY",
            "value": f"{peak_cnt:,}",
            "val_color": t["amber"],
            "sub": f"{fmt_date_short(peak_date)} · Record",
            "accent": t["amber"],
            "pill": None,
        },
    ]

    # 3 bottom bento tiles: x=24, width=266, gap=17 -> 24 + 3*266 + 2*17 = 856
    bot_tiles = [
        {
            "label": "CURRENT STREAK",
            "value": f"{stats['cur_streak']} days",
            "val_color": t["cyan"] if stats["cur_streak"] > 0 else t["text"],
            "sub": cur_streak_sub,
            "pulse": stats["cur_streak"] > 0,
        },
        {
            "label": "LONGEST STREAK",
            "value": f"{stats['longest_streak']} days",
            "val_color": t["text"],
            "sub": longest_sub,
            "pulse": False,
        },
        {
            "label": "ACTIVE SHIP DAYS",
            "value": f"{stats['active_days']} days",
            "val_color": t["text"],
            "sub": f"Peak: {best_wd_name} ({best_wd_cnt:,})",
            "pulse": False,
        },
    ]

    top_svg = []
    for i, tile in enumerate(top_tiles):
        x = 24 + i * (196 + 16)
        y = 54
        pill_svg = ""
        if tile["pill"]:
            ptxt, pcol, pbg = tile["pill"]
            pw = max(62, len(ptxt) * 6.8 + 14)
            px = x + 196 - pw - 12
            pill_svg = (
                f'<rect x="{px:.1f}" y="{y+12}" width="{pw:.1f}" height="20" rx="10" fill="{pbg}" stroke="{pcol}" stroke-opacity="0.4" stroke-width="1"/>'
                f'<text x="{px + pw/2:.1f}" y="{y+25.5}" text-anchor="middle" fill="{pcol}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700">{escape(ptxt)}</text>'
            )
        top_svg.append(f"""
    <g>
      <rect x="{x}" y="{y}" width="196" height="106" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="{x}" y="{y+16}" width="3" height="22" rx="1.5" fill="{tile['accent']}"/>
      <text x="{x+14}" y="{y+26}" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="0.8">{escape(tile['label'])}</text>
      {pill_svg}
      <text x="{x+14}" y="{y+68}" fill="{tile['val_color']}" font-family="{FONT_SANS}" font-size="34" font-weight="800" letter-spacing="-1.0">{escape(tile['value'])}</text>
      <text x="{x+14}" y="{y+91}" fill="{t['text_sec']}" font-family="{FONT_MONO}" font-size="9.6">{escape(tile['sub'])}</text>
    </g>""")

    bot_svg = []
    for i, tile in enumerate(bot_tiles):
        x = 24 + i * (266 + 17)
        y = 174
        dot = (
            f'<circle cx="{x+248}" cy="{y+22}" r="4" fill="{t["cyan"]}" class="pulse-dot"/>'
            if tile["pulse"]
            else ""
        )
        bot_svg.append(f"""
    <g>
      <rect x="{x}" y="{y}" width="266" height="78" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
      <text x="{x+16}" y="{y+25}" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10" font-weight="600" letter-spacing="0.8">{escape(tile['label'])}</text>
      {dot}
      <text x="{x+16}" y="{y+58}" fill="{tile['val_color']}" font-family="{FONT_SANS}" font-size="24" font-weight="800" letter-spacing="-0.6">{escape(tile['value'])}</text>
      <text x="{x+250}" y="{y+56}" text-anchor="end" fill="{t['text_sec']}" font-family="{FONT_MONO}" font-size="9.8">{escape(tile['sub'])}</text>
    </g>""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="AgnusSOCO Live Shipping Telemetry">
  <style>
    .pulse-dot {{ animation: pulse 2.2s ease-in-out infinite; }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.3; }} }}
  </style>
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>

  <!-- Section header -->
  <rect x="24" y="21" width="8" height="8" rx="2" fill="{t['cyan']}"/>
  <text x="40" y="29" fill="{t['text']}" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="1.4">LIVE SHIPPING TELEMETRY</text>

  <rect x="576" y="14" width="118" height="22" rx="11" fill="{t['cyan_bg']}" stroke="{t['cyan']}" stroke-opacity="0.35" stroke-width="1"/>
  <text x="635" y="28.5" text-anchor="middle" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="10" font-weight="700">{escape(stats['repo_label'])} REPOS</text>
  <text x="856" y="29" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10.5">SYNCED · {escape(stats['generated_date'].upper())}</text>

  {''.join(top_svg)}
  {''.join(bot_svg)}
</svg>
"""


def generate_velocity_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 312

    months = stats["months_12"]  # list of (YYYY-MM, Mon, count)
    max_m = max((m[2] for m in months), default=1)
    max_m_safe = max(max_m, 1)
    peak_m = max(months, key=lambda x: x[2])

    # Left chart panel: x=24, y=20, w=548, h=272
    px, py, pw, ph = 24, 20, 548, 272
    cx0, cy0, cw, ch = px + 22, py + 66, pw - 44, 166
    baseline = cy0 + ch

    # Horizontal subtle gridlines
    grid_lines = []
    for frac in [0.0, 0.25, 0.5, 0.75, 1.0]:
        gy = baseline - frac * ch
        grid_lines.append(
            f'<line x1="{cx0}" y1="{gy:.1f}" x2="{cx0+cw}" y2="{gy:.1f}" stroke="{t["grid"]}" stroke-width="1" stroke-dasharray="{"" if frac==0 else "3 4"}"/>'
        )

    # Bars + spline points
    n = len(months)
    slot = cw / n
    bar_w = min(24, slot * 0.56)
    pts = []
    bars_svg = []
    labels_svg = []

    for idx, (ym, lbl, cnt) in enumerate(months):
        bx_center = cx0 + (idx + 0.5) * slot
        bh = (cnt / max_m_safe) * (ch - 20) if cnt > 0 else 2
        by = baseline - bh
        is_peak = (ym == peak_m[0] and cnt > 0)
        pts.append((bx_center, by))

        fill_id = f"url(#barPeak-{theme_name})" if is_peak else f"url(#barGrad-{theme_name})"
        bars_svg.append(
            f'<rect x="{bx_center - bar_w/2:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="4" fill="{fill_id}" fill-opacity="{"0.95" if is_peak else "0.72"}"/>'
        )
        # Value label above bar
        val_col = t["cyan"] if is_peak else t["text_sec"]
        val_w = "700" if is_peak else "500"
        lbl_y = by - 11
        lbl_w = max(22, len(str(cnt)) * 6.5 + 8)
        labels_svg.append(
            f'<rect x="{bx_center - lbl_w/2:.1f}" y="{lbl_y - 9.5:.1f}" width="{lbl_w:.1f}" height="12.5" rx="3" fill="{t["card"]}" fill-opacity="0.88"/>'
            f'<text x="{bx_center:.1f}" y="{lbl_y:.1f}" text-anchor="middle" fill="{val_col}" font-family="{FONT_MONO}" font-size="9.5" font-weight="{val_w}">{cnt}</text>'
        )
        # Month label below baseline
        labels_svg.append(
            f'<text x="{bx_center:.1f}" y="{baseline + 17:.1f}" text-anchor="middle" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="10">{lbl}</text>'
        )

    # Smooth Catmull-Rom-like cubic bezier path through bar tops
    def smooth_path(points: list[tuple[float, float]]) -> str:
        if len(points) < 2:
            return ""
        d = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
        for i in range(len(points) - 1):
            p0 = points[max(i - 1, 0)]
            p1 = points[i]
            p2 = points[i + 1]
            p3 = points[min(i + 2, len(points) - 1)]
            c1x = p1[0] + (p2[0] - p0[0]) / 6.0
            c1y = min(baseline, max(cy0, p1[1] + (p2[1] - p0[1]) / 6.0))
            c2x = p2[0] - (p3[0] - p1[0]) / 6.0
            c2y = min(baseline, max(cy0, p2[1] - (p3[1] - p1[1]) / 6.0))
            d.append(f"C {c1x:.1f} {c1y:.1f}, {c2x:.1f} {c2y:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
        return " ".join(d)

    line_d = smooth_path(pts)
    area_d = f"{line_d} L {pts[-1][0]:.1f} {baseline:.1f} L {pts[0][0]:.1f} {baseline:.1f} Z" if pts else ""
    dots_svg = [
        f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{"4" if i==months.index(peak_m) else "2.5"}" fill="{t["cyan_hi"] if i==months.index(peak_m) else t["cyan"]}" stroke="{t["card"]}" stroke-width="1.5"/>'
        for i, (x, y) in enumerate(pts)
    ]

    # Right Top Sub-Card: YoY Acceleration (x=588, y=20, w=268, h=124)
    rx, ry1, rw, rh1 = 588, 20, 268, 124
    years_sorted = sorted(stats["yearly_totals"].items())[-3:]
    max_yr = max((v for _, v in years_sorted), default=1)
    max_yr_safe = max(max_yr, 1)
    yoy_rows = []
    bar_colors = [t["text_muted"], t["blue_soft"], t["cyan"]]
    for idx, (yr, val) in enumerate(years_sorted):
        row_y = ry1 + 46 + idx * 25
        bw = max(6, (val / max_yr_safe) * 144)
        col = bar_colors[min(idx, len(bar_colors) - 1)]
        if len(years_sorted) == 2 and idx == 1:
            col = t["cyan"]
        yoy_rows.append(f"""
    <text x="{rx+16}" y="{row_y+10}" fill="{t['text_sec']}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600">{yr}</text>
    <rect x="{rx+56}" y="{row_y+1}" width="144" height="10" rx="5" fill="{t['border_soft']}"/>
    <rect x="{rx+56}" y="{row_y+1}" width="{bw:.1f}" height="10" rx="5" fill="{col}"/>
    <text x="{rx+rw-14}" y="{row_y+10}" text-anchor="end" fill="{t['text'] if idx==len(years_sorted)-1 else t['text_sec']}" font-family="{FONT_MONO}" font-size="10.5" font-weight="700">{val:,}</text>""")

    # Right Bottom Sub-Card: Weekday Rhythm (x=588, y=156, w=268, h=136)
    ry2, rh2 = 156, 136
    wd_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    wd_vals = [stats["weekdays"].get(d, 0) for d in wd_order]
    max_wd = max(wd_vals, default=1)
    max_wd_safe = max(max_wd, 1)
    wd_bars = []
    wd_base = ry2 + 108
    wd_max_h = 56
    for idx, (dname, val) in enumerate(zip(wd_order, wd_vals)):
        wx = rx + 22 + idx * 34
        wh = max(4, (val / max_wd_safe) * wd_max_h)
        wy = wd_base - wh
        is_top = (val == max_wd and val > 0)
        col = t["cyan"] if is_top else (t["blue_soft"] if val >= max_wd * 0.7 else t["cyan_dim"])
        wd_bars.append(f"""
    <rect x="{wx}" y="{wy:.1f}" width="18" height="{wh:.1f}" rx="4" fill="{col}" fill-opacity="{"1.0" if is_top else "0.75"}"/>
    <text x="{wx+9}" y="{wy-5:.1f}" text-anchor="middle" fill="{t['cyan'] if is_top else t['text_muted']}" font-family="{FONT_MONO}" font-size="8.5" font-weight="{"700" if is_top else "500"}">{val}</text>
    <text x="{wx+9}" y="{wd_base+15}" text-anchor="middle" fill="{t['text'] if is_top else t['text_muted']}" font-family="{FONT_MONO}" font-size="9.5" font-weight="{"700" if is_top else "500"}">{dname[0]}</text>""")

    peak_month_lbl = f"{peak_m[1].upper()} {peak_m[0][:4]}: {peak_m[2]:,}"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="AgnusSOCO 12-Month Push Velocity and Shipping Rhythm">
  <defs>
    <linearGradient id="barGrad-{theme_name}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{t['cyan']}" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="{t['blue']}" stop-opacity="0.28"/>
    </linearGradient>
    <linearGradient id="barPeak-{theme_name}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{t['cyan_hi']}" stop-opacity="1"/>
      <stop offset="100%" stop-color="{t['cyan']}" stop-opacity="0.45"/>
    </linearGradient>
    <linearGradient id="areaGrad-{theme_name}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{t['cyan']}" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="{t['cyan']}" stop-opacity="0.0"/>
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>

  <!-- Left Panel: 12-Month Push Velocity -->
  <rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{px+16}" y="{py+17}" width="7" height="7" rx="1.5" fill="{t['cyan']}"/>
  <text x="{px+30}" y="{py+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11.2" font-weight="700" letter-spacing="1.2">12-MONTH CODE PUSH VELOCITY</text>
  <rect x="{px+pw-152}" y="{py+11}" width="136" height="20" rx="10" fill="{t['cyan_bg']}" stroke="{t['cyan']}" stroke-opacity="0.35" stroke-width="1"/>
  <text x="{px+pw-84}" y="{py+24.5}" text-anchor="middle" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700">PEAK · {escape(peak_month_lbl)}</text>

  {''.join(grid_lines)}
  <path d="{area_d}" fill="url(#areaGrad-{theme_name})"/>
  {''.join(bars_svg)}
  <path d="{line_d}" fill="none" stroke="{t['cyan']}" stroke-width="2" stroke-linecap="round"/>
  {''.join(dots_svg)}
  {''.join(labels_svg)}

  <!-- Right Top Sub-Card: YoY Growth -->
  <rect x="{rx}" y="{ry1}" width="{rw}" height="{rh1}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry1+17}" width="7" height="7" rx="1.5" fill="{t['green']}"/>
  <text x="{rx+30}" y="{ry1+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">YOY ACCELERATION</text>
  {''.join(yoy_rows)}

  <!-- Right Bottom Sub-Card: Weekly Rhythm -->
  <rect x="{rx}" y="{ry2}" width="{rw}" height="{rh2}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry2+17}" width="7" height="7" rx="1.5" fill="{t['blue_soft']}"/>
  <text x="{rx+30}" y="{ry2+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">WEEKDAY RHYTHM</text>
  {''.join(wd_bars)}
</svg>
"""


def generate_isometric_skyline(theme_name: str, stats: dict) -> str:
    """52-week x 7-day 3D isometric contribution tower map in SOCO PWA cyan/obsidian palette."""
    t = THEMES[theme_name]
    w, h = 880, 326
    grid = stats["grid_52"]  # 52 x 7

    max_day_cnt = max(
        (cnt for col in grid for (_, cnt, _) in col if cnt > 0),
        default=1,
    )

    # Isometric projection parameters tuned to fill 880x326 with balanced margins
    dx = 7.4   # horizontal step per cell along x and y axes
    dy = 3.95  # vertical step per cell along x and y axes
    ox = 86.0  # origin x (week=0, day=0)
    oy = 216.0 # origin y (week=0, day=0)
    # Check bounds:
    # (0,0) -> (86, 216)
    # (51,0) -> (86 + 51*7.4, 216 - 51*3.95) = (463.4, 14.55) -- wait! That goes up too high!
    # Let's tilt the grid in classic GitHub 3D isometric orientation:
    # As week increases (0 -> 51): move right (+wx) and slightly down (+wy)
    # As day increases (0 -> 6): move left-down (-ux, +uy)
    # Let's verify coordinates!
    # (wk, dy):
    # sx = ox + wk * 12.6 - day * 11.4
    # sy = oy + wk * 2.15 + day * 6.8
    # Wait: classic crisp isometric (30 deg):
    # u_x = 12.2, u_y = 3.1 (along 52 weeks: dx = 622, dy = 158)
    # v_x = -11.0, v_y = 6.2 (along 7 days: dx = -66, dy = 37)
    # Let's check corners!
    # (0, 0)   -> (140, 108)
    # (51, 0)  -> (140 + 622.2, 108 + 158.1) = (762.2, 266.1) -- wait, towers go UP (-z), so (0,0) at y=108 has 70px headroom!
    # Even better, slight upward tilt left-to-right OR downward tilt left-to-right:
    # Look at classic isometric:
    # (0, 0) at left-top-ish (146, 128) -> (51, 0) at right-mid (794, 232) -> (0, 6) at left-mid (84, 174) -> (51, 6) at bottom-right (732, 278)!
    # Let's check exact isometric diamond tile vectors:
    ux, uy = 12.7, 2.10   # week step (right & gently down)
    vx, vy = -10.0, 7.60  # day step (left & down)
    # Tile half-sizes (with tiny crisp gap between prisms)
    gap = 0.84
    hu_x, hu_y = (ux * gap) / 2.0, (uy * gap) / 2.0
    hv_x, hv_y = (vx * gap) / 2.0, (vy * gap) / 2.0

    ox = 148.0
    oy = 124.0
    # Verify all 4 corners:
    # (0,0)  -> (148, 124) — headroom above is 124 - 46 = 78px!
    # (51,0) -> (148 + 51*12.7, 124 + 51*2.10) = (795.7, 231.1) — right margin 84px, bottom margin 95px!
    # (0,6)  -> (148 - 60, 124 + 45.6) = (88, 169.6) — left margin 88px!
    # (51,6) -> (795.7 - 60, 231.1 + 45.6) = (735.7, 276.7) — bottom margin 49px!
    # And painter's order: draw wk=0..51, inside each draw day=0..6 (since both uy>0 and vy>0, increasing wk and increasing day both move closer to the viewer!).

    prisms = []
    peak_marker = None
    max_tower_h = 84.0

    for wk in range(52):
        for dy_idx in range(7):
            ds, cnt, lvl = grid[wk][dy_idx]
            if cnt < 0:
                continue  # future day in current week
            cx = ox + wk * ux + dy_idx * vx
            cy = oy + wk * uy + dy_idx * vy

            if cnt == 0:
                th = 3.2
                c_top, c_left, c_right = t["iso_levels"][0]
            else:
                # Smooth hybrid height curve so everyday pushes look rich and peak day towers dramatically
                norm = math.sqrt(cnt / max_day_cnt)
                th = 7.5 + norm * (max_tower_h - 7.5)
                if cnt == max_day_cnt and cnt >= 25:
                    c_top, c_left, c_right = t["iso_levels"][5]
                    peak_marker = (cx, cy - th, ds, cnt)
                else:
                    lvl_idx = max(1, min(4, lvl if lvl > 0 else 1))
                    c_top, c_left, c_right = t["iso_levels"][lvl_idx]

            # 4 base corners of parallelogram cell centered at (cx, cy)
            # N (back), E (right), S (front), W (left)
            # N = -hu - hv, E = +hu - hv, S = +hu + hv, W = -hu + hv
            nx, ny = cx - hu_x - hv_x, cy - hu_y - hv_y
            ex, ey = cx + hu_x - hv_x, cy + hu_y - hv_y
            sx, sy = cx + hu_x + hv_x, cy + hu_y + hv_y
            wx, wy = cx - hu_x + hv_x, cy - hu_y + hv_y

            # Top shifted up by th
            tnx, tny = nx, ny - th
            tex, tey = ex, ey - th
            tsx, tsy = sx, sy - th
            twx, twy = wx, wy - th

            # Left visible face: W -> S -> topS -> topW
            p_left = f"{wx:.1f},{wy:.1f} {sx:.1f},{sy:.1f} {tsx:.1f},{tsy:.1f} {twx:.1f},{twy:.1f}"
            # Right visible face: S -> E -> topE -> topS
            p_right = f"{sx:.1f},{sy:.1f} {ex:.1f},{ey:.1f} {tex:.1f},{tey:.1f} {tsx:.1f},{tsy:.1f}"
            # Top face: topN -> topE -> topS -> topW
            p_top = f"{tnx:.1f},{tny:.1f} {tex:.1f},{tey:.1f} {tsx:.1f},{tsy:.1f} {twx:.1f},{twy:.1f}"

            prisms.append(
                f'<polygon points="{p_left}" fill="{c_left}"/>'
                f'<polygon points="{p_right}" fill="{c_right}"/>'
                f'<polygon points="{p_top}" fill="{c_top}"/>'
            )

    # Subtle callout pin on the highest tower
    callout_svg = ""
    if peak_marker:
        px, py, pds, pcnt = peak_marker
        lbl_x = min(730, max(160, px - 56))
        lbl_y = max(56, py - 24)
        callout_svg = f"""
    <line x1="{px:.1f}" y1="{py-2:.1f}" x2="{px:.1f}" y2="{lbl_y+12:.1f}" stroke="{t['amber']}" stroke-width="1.2" stroke-dasharray="2 2"/>
    <circle cx="{px:.1f}" cy="{py-2:.1f}" r="3" fill="{t['amber']}"/>
    <rect x="{lbl_x:.1f}" y="{lbl_y-6:.1f}" width="132" height="20" rx="10" fill="{t['amber_bg']}" stroke="{t['amber']}" stroke-opacity="0.55" stroke-width="1"/>
    <text x="{lbl_x+66:.1f}" y="{lbl_y+7.5:.1f}" text-anchor="middle" fill="{t['amber']}" font-family="{FONT_MONO}" font-size="9.2" font-weight="700">PEAK · {pcnt} ({fmt_date_md(pds).upper()})</text>"""

    # Legend swatches
    legend_swatches = []
    for i in range(5):
        c_top = t["iso_levels"][i][0]
        lx = 690 + i * 16
        legend_swatches.append(f'<rect x="{lx}" y="294" width="11" height="11" rx="2.5" fill="{c_top}"/>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="AgnusSOCO 52-Week 3D Isometric Contribution Skyline">
  <defs>
    <radialGradient id="isoGlow-{theme_name}" cx="54%" cy="56%" r="52%">
      <stop offset="0%" stop-color="{t['cyan']}" stop-opacity="{"0.10" if theme_name=="dark" else "0.06"}"/>
      <stop offset="100%" stop-color="{t['cyan']}" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="1" y="1" width="{w-2}" height="{h-2}" rx="15" fill="url(#isoGlow-{theme_name})"/>

  <!-- Header -->
  <rect x="24" y="21" width="8" height="8" rx="2" fill="{t['cyan']}"/>
  <text x="40" y="29" fill="{t['text']}" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="1.4">52-WEEK CONTRIBUTION SKYLINE</text>
  <text x="856" y="29" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10.5">3D ISOMETRIC ACTIVITY · {stats['last_365_total']:,} PUSHES</text>

  <!-- 3D Isometric Prisms -->
  <g>
    {''.join(prisms)}
  </g>
  {callout_svg}

  <!-- Bottom Legend -->
  <text x="24" y="303" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10">OLDER (52 WEEKS AGO)  →  TODAY</text>
  <text x="680" y="303" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10">LESS</text>
  {''.join(legend_swatches)}
  <text x="776" y="303" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10">MORE</text>
  <rect x="816" y="294" width="11" height="11" rx="2.5" fill="{t['iso_levels'][5][0]}"/>
  <text x="832" y="303" fill="{t['amber']}" font-family="{FONT_MONO}" font-size="10" font-weight="700">PEAK</text>
</svg>
"""


def generate_stack_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 304
    is_dark = theme_name == "dark"

    groups = [
        (
            "LANGUAGES",
            [
                ("TypeScript", "#3178C6"),
                ("JavaScript", "#EAB308"),
                ("Python", "#3776AB"),
                ("Rust", "#EA580C"),
                ("Go", "#00ADD8"),
                ("Swift", "#F05138"),
                ("Dart", "#0175C2"),
                ("PHP", "#8B5CF6"),
            ],
        ),
        (
            "FRAMEWORKS & UI",
            [
                ("Next.js", "#f5f7fa" if is_dark else "#0a0b0d"),
                ("React", "#38BDF8"),
                ("Astro", "#FF5D01"),
                ("Flutter", "#0284C7"),
                ("Node.js", "#22C55E"),
                ("Tailwind", "#06B6D4"),
            ],
        ),
        (
            "AI, CLOUD & SECURITY",
            [
                ("Agentic AI", t["cyan"]),
                ("Cloudflare", "#F38020"),
                ("Docker", "#2496ED"),
                ("SQL & ORMs", "#60A5FA"),
                ("Zero-Trust", "#10B981"),
            ],
        ),
    ]

    # Left panel: x=24, y=20, w=452, h=226
    # Left panel: x=24, y=20, w=452, h=264
    lx, ly, lw, lh = 24, 20, 452, 264
    chips_svg = []
    cur_y = ly + 50
    for gname, items in groups:
        chips_svg.append(
            f'<text x="{lx+16}" y="{cur_y}" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700" letter-spacing="1.0">{escape(gname)}</text>'
        )
        cx = lx + 16
        cy = cur_y + 9
        for label, dot_col in items:
            cw = max(54, len(label) * 6.3 + 22)
            if cx + cw > lx + lw - 14:
                cx = lx + 16
                cy += 27
            chips_svg.append(
                f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{cw:.1f}" height="22" rx="6" fill="{t["card_alt"]}" stroke="{t["border"]}" stroke-width="1"/>'
                f'<circle cx="{cx+10:.1f}" cy="{cy+11:.1f}" r="3.2" fill="{dot_col}"/>'
                f'<text x="{cx+19:.1f}" y="{cy+14.8:.1f}" fill="{t["text"]}" font-family="{FONT_MONO}" font-size="10" font-weight="500">{escape(label)}</text>'
            )
            cx += cw + 6
        cur_y = cy + 39

    # Right panel: x=490, y=20, w=366, h=264
    rx, ry, rw, rh = 490, 20, 366, 264
    pillars = [
        ("01", "Agentic AI Systems", "Perceive → Reason → Act autonomous operators", t["cyan"]),
        ("02", "Cybersecurity & Defense", "Zero-trust architecture, monitoring & compliance", t["blue_soft"]),
        ("03", "Mission-Grade Software", "Web, iOS, Flutter & zero-downtime modernization", t["amber"]),
        ("04", "Cloud, Data & FinTech", "High-stakes banking, gov & enterprise infra", t["green"]),
    ]
    pillars_svg = []
    for idx, (num, title, desc, col) in enumerate(pillars):
        py = ry + 54 + idx * 51
        sep = f'<line x1="{rx+16}" y1="{py+40}" x2="{rx+rw-16}" y2="{py+40}" stroke="{t["border_soft"]}" stroke-width="1"/>' if idx < 3 else ""
        pillars_svg.append(f"""
    <text x="{rx+16}" y="{py+14}" fill="{col}" font-family="{FONT_MONO}" font-size="11" font-weight="700">{num}</text>
    <text x="{rx+42}" y="{py+14}" fill="{t['text']}" font-family="{FONT_SANS}" font-size="13.5" font-weight="700">{escape(title)}</text>
    <text x="{rx+42}" y="{py+31}" fill="{t['text_sec']}" font-family="{FONT_SANS}" font-size="11.2">{escape(desc)}</text>
    {sep}""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="SOCO PWA Engineering Stack and Core Capabilities">
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>

  <!-- Left Panel: Tech Stack -->
  <rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{lx+16}" y="{ly+17}" width="7" height="7" rx="1.5" fill="{t['cyan']}"/>
  <text x="{lx+30}" y="{ly+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11.2" font-weight="700" letter-spacing="1.2">PRODUCTION STACK · {escape(stats['repo_label'])} REPOS</text>
  {''.join(chips_svg)}

  <!-- Right Panel: Capabilities -->
  <rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry+17}" width="7" height="7" rx="1.5" fill="{t['blue_soft']}"/>
  <text x="{rx+30}" y="{ry+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11.2" font-weight="700" letter-spacing="1.2">WHAT WE ENGINEER</text>
  {''.join(pillars_svg)}
</svg>
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = fetch_contribution_data(USERNAME, START_YEAR)

    for theme in ("dark", "light"):
        (OUT_DIR / f"hero-{theme}.svg").write_text(generate_hero(theme, stats), encoding="utf-8")
        (OUT_DIR / f"stats-{theme}.svg").write_text(generate_stats_card(theme, stats), encoding="utf-8")
        (OUT_DIR / f"velocity-{theme}.svg").write_text(generate_velocity_card(theme, stats), encoding="utf-8")
        (OUT_DIR / f"isometric-{theme}.svg").write_text(generate_isometric_skyline(theme, stats), encoding="utf-8")
        (OUT_DIR / f"stack-{theme}.svg").write_text(generate_stack_card(theme, stats), encoding="utf-8")

    print(
        f"Generated 10 SVGs for @{USERNAME} | Lifetime={stats['lifetime_total']} | "
        f"{stats['current_year']}={stats['cur_yr_total']} ({stats['yoy_pct']:+d}% YoY) | "
        f"365d={stats['last_365_total']} | Streak={stats['cur_streak']}d (best {stats['longest_streak']}d) | "
        f"Peak={stats['peak_day']}"
    )


if __name__ == "__main__":
    main()
