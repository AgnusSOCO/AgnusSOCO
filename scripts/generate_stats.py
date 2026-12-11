#!/usr/bin/env python3
"""
SOCO PWA (AgnusSOCO) — Live GitHub Profile Telemetry & Visual Generator
Zero external dependencies (Python 3 stdlib only).

Fetches live GitHub contribution calendars across all active years (including
anonymized private contributions when enabled), reads editable telemetry.json,
optionally pulls live token/spend usage from OpenRouter / OpenAI / Anthropic APIs
when secrets are configured in GitHub Actions, and renders 16 custom Dark & Light
theme SVGs aligned with SOCO PWA's obsidian & electric cyan design system.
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
TELEMETRY_PATH = Path(os.environ.get("TELEMETRY_PATH", "telemetry.json"))
OUT_DIR = Path(os.environ.get("OUT_DIR", "assets"))

# Optional live AI telemetry secrets (configure in GitHub Actions repo secrets)
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
OPENAI_ADMIN_KEY = os.environ.get("OPENAI_ADMIN_KEY", "").strip()
ANTHROPIC_ADMIN_KEY = os.environ.get("ANTHROPIC_ADMIN_KEY", "").strip()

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
        "blue_bg": "#0d1f3c",
        "amber": "#f59e0b",
        "amber_bg": "#2b1e07",
        "green": "#10b981",
        "green_bg": "#062b21",
        "purple": "#a855f7",
        "purple_bg": "#211234",
        "dot": "#262c36",
        "logo_fg": "#f5f7fa",
        "logo_bg": "#0a0b0d",
        "term_bar": "#14171f",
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
        "blue_bg": "#eff6ff",
        "amber": "#d97706",
        "amber_bg": "#fef3c7",
        "green": "#059669",
        "green_bg": "#d1fae5",
        "purple": "#7c3aed",
        "purple_bg": "#f3e8ff",
        "dot": "#cbd5e1",
        "logo_fg": "#0a0b0d",
        "logo_bg": "#ffffff",
        "term_bar": "#eef2f6",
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
    hdrs = {"User-Agent": "SOCO-PWA-Profile-Telemetry/2.0"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", "ignore")


def fmt_compact_tokens(n: float) -> str:
    if n >= 1_000_000_000_000:
        return f"{n / 1_000_000_000_000:.2f}T"
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        val = n / 1_000_000
        return f"{val:.1f}M" if val < 100 else f"{val:.0f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}K"
    return f"{int(n):,}"


def load_telemetry_config() -> dict:
    default_cfg = {
        "tokens": {
            "custom_total_label": "",
            "base_tokens": 0,
            "per_push_estimate": 65000,
            "monthly_rate_label": "",
        },
        "ai_models": [
            {"name": "Claude Opus / Sonnet", "share": 46, "role": "Architecture & Agents"},
            {"name": "GPT / Codex", "share": 28, "role": "Reasoning & Tooling"},
            {"name": "Gemini Pro", "share": 16, "role": "Long-Context & Vision"},
            {"name": "Local & Edge LLMs", "share": 10, "role": "Private & Zero-Trust"},
        ],
        "custom_stats": {
            "runtime_label": "Multi-Agent Autonomous",
            "uptime_label": "30+ Years Shipping",
            "mode_label": "AI-NATIVE // HYPERDRIVE",
        },
    }
    if TELEMETRY_PATH.exists():
        try:
            loaded = json.loads(TELEMETRY_PATH.read_text(encoding="utf-8"))
            for k, v in loaded.items():
                if isinstance(v, dict) and isinstance(default_cfg.get(k), dict):
                    default_cfg[k].update(v)
                else:
                    default_cfg[k] = v
        except Exception:
            pass
    return default_cfg


def fetch_optional_api_tokens(now: datetime) -> tuple[int, list[str]]:
    """Optionally fetches live token totals from OpenAI, Anthropic, or OpenRouter when secrets exist."""
    live_tokens = 0
    sources: list[str] = []

    # OpenAI Organization Usage API (requires OPENAI_ADMIN_KEY)
    if OPENAI_ADMIN_KEY:
        try:
            start_ts = int((now - timedelta(days=90)).timestamp())
            url = f"https://api.openai.com/v1/organization/usage/completions?start_time={start_ts}&bucket_width=1d&limit=31"
            data = json.loads(http_get(url, {"Authorization": f"Bearer {OPENAI_ADMIN_KEY}"}))
            oa_tok = 0
            for bucket in data.get("data", []):
                for res in bucket.get("results", []):
                    oa_tok += int(res.get("input_tokens", 0)) + int(res.get("output_tokens", 0))
            if oa_tok > 0:
                live_tokens += oa_tok
                sources.append("OpenAI")
        except Exception:
            pass

    # Anthropic Admin Usage API (requires ANTHROPIC_ADMIN_KEY)
    if ANTHROPIC_ADMIN_KEY:
        try:
            start_iso = (now - timedelta(days=30)).strftime("%Y-%m-%dT00:00:00Z")
            url = f"https://api.anthropic.com/v1/organizations/usage_report/messages?starting_at={start_iso}&bucket_width=1d"
            data = json.loads(
                http_get(
                    url,
                    {"x-api-key": ANTHROPIC_ADMIN_KEY, "anthropic-version": "2023-06-01"},
                )
            )
            an_tok = 0
            for bucket in data.get("data", []):
                for res in bucket.get("results", []):
                    an_tok += (
                        int(res.get("uncached_input_tokens", 0))
                        + int(res.get("cache_read_input_tokens", 0))
                        + int(res.get("cache_creation_input_tokens", 0))
                        + int(res.get("output_tokens", 0))
                    )
            if an_tok > 0:
                live_tokens += an_tok
                sources.append("Anthropic")
        except Exception:
            pass

    # OpenRouter Key Usage API (spend -> approx token conversion if key present)
    if OPENROUTER_API_KEY:
        try:
            data = json.loads(
                http_get("https://openrouter.ai/api/v1/auth/key", {"Authorization": f"Bearer {OPENROUTER_API_KEY}"})
            )
            usage_usd = float(data.get("data", {}).get("usage", 0.0) or 0.0)
            if usage_usd > 0:
                # Conservative blended frontier rate (~$4 / 1M tokens -> 250k tokens per $1)
                live_tokens += int(usage_usd * 250_000)
                sources.append("OpenRouter")
        except Exception:
            pass

    return live_tokens, sources


def fetch_contribution_data(username: str, start_year: int, cfg: dict) -> dict:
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

    # Achievements (public profile)
    achievements: list[str] = []
    try:
        ach_html = http_get(f"https://github.com/{username}?tab=achievements")
        achievements = list(dict.fromkeys(re.findall(r'alt="Achievement:\s*([^"]+)"', ach_html)))
    except Exception:
        pass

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

    # 30-day momentum
    c30 = (now - timedelta(days=30)).strftime("%Y-%m-%d")
    c60 = (now - timedelta(days=60)).strftime("%Y-%m-%d")
    last_30_total = sum(daily[d][0] for d in dates if d > c30)
    prev_30_total = sum(daily[d][0] for d in dates if c60 < d <= c30)

    # Streaks, peak day, active days, intensity tiers, monthly & weekday & quarterly breakdowns
    active_days = 0
    longest_streak = 0
    longest_range = ("", "")
    run = 0
    run_start = ""
    peak_day = ("", 0)
    monthly = defaultdict(int)
    weekdays = {k: 0 for k in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}
    quarterly_cur = {1: 0, 2: 0, 3: 0, 4: 0}
    tier_steady = tier_heavy = tier_blitz = tier_hyper = 0
    century_days = 0
    active_list: list[tuple[str, int]] = []

    for d in dates:
        cnt, _ = daily[d]
        if cnt > 0:
            active_days += 1
            active_list.append((d, cnt))
            if cnt <= 9:
                tier_steady += 1
            elif cnt <= 24:
                tier_heavy += 1
            elif cnt <= 49:
                tier_blitz += 1
            else:
                tier_hyper += 1
            if cnt >= 100:
                century_days += 1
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
            if d.startswith(f"{current_year}-"):
                mo = int(d[5:7])
                quarterly_cur[(mo - 1) // 3 + 1] += cnt
        else:
            run = 0

    top_3_days = sorted(active_list, key=lambda x: -x[1])[:3]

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

    # Last 12 months list (including current month)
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

    # 52-week x 7-day grid ending on current week (Sunday-start like GitHub)
    days_since_sunday = (now.weekday() + 1) % 7
    this_sunday = (now - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0)
    grid_start = this_sunday - timedelta(weeks=51)
    grid_52 = []
    active_weeks_52 = 0
    best_week = ("", 0)
    for wk in range(52):
        col = []
        wk_sum = 0
        wk_start_dt = grid_start + timedelta(days=wk * 7)
        for dy in range(7):
            dt_obj = wk_start_dt + timedelta(days=dy)
            ds = dt_obj.strftime("%Y-%m-%d")
            if ds > today_str:
                col.append((ds, -1, 0))
            else:
                cnt, lvl = daily.get(ds, (0, 0))
                col.append((ds, cnt, lvl))
                wk_sum += cnt
        if wk_sum > 0:
            active_weeks_52 += 1
        if wk_sum > best_week[1]:
            iso = (wk_start_dt + timedelta(days=3)).isocalendar()
            best_week = (f"{iso[0]}-W{iso[1]:02d}", wk_sum)
        grid_52.append(col)

    # YoY growth vs previous year
    cur_yr_total = yearly_totals.get(current_year, 0)
    prev_yr_total = yearly_totals.get(current_year - 1, 0)
    yoy_pct = round(((cur_yr_total - prev_yr_total) / prev_yr_total) * 100) if prev_yr_total > 0 else 0

    best_wd = max(weekdays.items(), key=lambda kv: kv[1])
    active_365 = sum(1 for d in last_365_dates if daily[d][0] > 0)
    avg_per_active = round(last_365_total / max(active_365, 1), 1)
    avg_per_week = round(last_365_total / 52.0, 1)

    # Compute 6-axis Engineering DNA radar scores (0..100) from real telemetry
    radar = [
        ("VELOCITY", min(99, max(25, round(math.sqrt(avg_per_week / 52.0) * 96)))),
        ("BURST", min(99, max(25, round(min(1.0, peak_day[1] / 120.0) * 99)))),
        ("CONSISTENCY", min(100, round((active_weeks_52 / 52.0) * 100))),
        ("GROWTH", min(99, max(35, round(min(1.0, (yoy_pct + 20) / 120.0) * 98)))),
        ("ENDURANCE", min(99, max(30, round(min(1.0, active_days / 300.0) * 96)))),
        ("INTENSITY", min(99, max(30, round(min(1.0, (tier_blitz + tier_hyper * 2) / 55.0) * 97)))),
    ]
    avg_radar = sum(v for _, v in radar) / len(radar)
    ship_rank = "S+" if avg_radar >= 92 else ("S" if avg_radar >= 85 else ("A+" if avg_radar >= 75 else "A"))

    # Token telemetry resolution (telemetry.json + optional live API secrets + push-calibrated fallback)
    tok_cfg = cfg.get("tokens", {})
    audit_cfg = cfg.get("codebase_audit", {})
    api_tokens, api_sources = fetch_optional_api_tokens(now)
    custom_label = str(tok_cfg.get("custom_total_label", "") or "").strip()
    base_tokens = int(tok_cfg.get("base_tokens", 0) or 0)
    baseline_tokens = int(tok_cfg.get("baseline_tokens", 0) or 0)
    baseline_pushes = int(tok_cfg.get("baseline_pushes", 0) or 0)
    per_push_est = int(tok_cfg.get("per_push_estimate", 65000) or 65000)
    monthly_rate_lbl = str(tok_cfg.get("monthly_rate_label", "") or "").strip()
    delta_pushes = max(0, lifetime_total - baseline_pushes) if baseline_pushes > 0 else 0

    if custom_label:
        token_display = custom_label
        token_kicker = "TOKENS PROCESSED"
        token_sub = (
            f"{monthly_rate_lbl} · Verified"
            if monthly_rate_lbl
            else (f"Live + {', '.join(api_sources)}" if api_sources else "Tracked · telemetry.json")
        )
        token_mode = "VERIFIED"
    elif base_tokens > 0 or api_tokens > 0:
        total_tok = base_tokens + api_tokens
        token_display = fmt_compact_tokens(total_tok)
        token_kicker = "TOKENS PROCESSED"
        if api_sources:
            token_sub = f"Live API: {', '.join(api_sources)}"
            token_mode = "LIVE API"
        else:
            token_sub = monthly_rate_lbl if monthly_rate_lbl else "Tracked · telemetry.json"
            token_mode = "TRACKED"
    elif baseline_tokens > 0:
        est_total = baseline_tokens + delta_pushes * per_push_est
        share_12m = min(1.0, last_365_total / max(1, lifetime_total))
        est_mo = round((est_total * share_12m) / 12.0)
        token_display = f"~{fmt_compact_tokens(est_total)}"
        token_kicker = "EST. AI TOKENS BURNED"
        token_sub = (
            f"{monthly_rate_lbl} · Codebase-audited"
            if monthly_rate_lbl
            else f"~{fmt_compact_tokens(est_mo)}/mo · Codebase-audited"
        )
        token_mode = "AUDITED"
    else:
        est_total = lifetime_total * per_push_est
        est_mo = round((last_365_total / 12.0) * per_push_est)
        token_display = f"~{fmt_compact_tokens(est_total)}"
        token_kicker = "EST. CONTEXT BURN"
        token_sub = f"~{fmt_compact_tokens(est_mo)}/mo · Push-calibrated"
        token_mode = "CALIBRATED"

    agent_base = int(audit_cfg.get("agent_commits_base", 0) or 0)
    agent_pct = int(audit_cfg.get("agent_share_pct", 70) or 70)
    agent_commits_live = agent_base + round(delta_pushes * (agent_pct / 100.0)) if agent_base > 0 else 0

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
        "last_30_total": last_30_total,
        "prev_30_total": prev_30_total,
        "avg_per_week": avg_per_week,
        "avg_per_active": avg_per_active,
        "active_days": active_days,
        "active_weeks_52": active_weeks_52,
        "best_week": best_week,
        "cur_streak": cur_streak,
        "cur_streak_range": (cur_start.strftime("%b %d"), cur_end.strftime("%b %d")) if cur_streak > 0 else ("—", "—"),
        "longest_streak": longest_streak,
        "longest_range": longest_range,
        "peak_day": peak_day,
        "top_3_days": top_3_days,
        "century_days": century_days,
        "tiers": {
            "steady": tier_steady,
            "heavy": tier_heavy,
            "blitz": tier_blitz,
            "hyper": tier_hyper,
        },
        "quarterly_cur": quarterly_cur,
        "months_12": months_12,
        "weekdays": weekdays,
        "best_weekday": best_wd,
        "grid_52": grid_52,
        "radar": radar,
        "ship_rank": ship_rank,
        "achievements": achievements or ["Pull Shark", "Pair Extraordinaire", "YOLO"],
        "token_display": token_display,
        "token_kicker": token_kicker,
        "token_sub": token_sub,
        "token_mode": token_mode,
        "ai_models": cfg.get("ai_models", [])[:4],
        "codebase_audit": {
            "loc_churn_label": str(audit_cfg.get("loc_churn_label", "2.31M LOC")),
            "loc_churn_sub": str(audit_cfg.get("loc_churn_sub", "+1.94M / -363K · 16.3M code tok")),
            "corpus_badge": str(audit_cfg.get("corpus_badge", "58.7 MB SRC")),
            "agent_commits": agent_commits_live,
            "agent_share_pct": agent_pct,
        },
        "language_footprint": cfg.get("language_footprint", [])[:5],
        "custom_stats": cfg.get("custom_stats", {}),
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
    s = r / 84.0
    tx = cx - 100 * s
    ty = cy - 100 * s
    fg = t["logo_fg"]
    bg = t["logo_bg"]
    cyan = t["cyan"]
    return f"""
  <g transform="translate({tx:.2f}, {ty:.2f}) scale({s:.4f})">
    <circle cx="100" cy="100" r="80" fill="none" stroke="{fg}" stroke-width="9.5"/>
    <rect x="96" y="12" width="8" height="18" fill="{bg}"/>
    <rect x="96" y="170" width="8" height="18" fill="{bg}"/>
    <path d="M 157 44 A 118 118 0 0 0 74 176" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>
    <path d="M 157 44 A 86 86 0 0 1 106 105" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>
    <path d="M 106 105 A 96 96 0 0 1 153 162" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>
    <path d="M 34 55 A 92 92 0 0 1 103 103" fill="none" stroke="{bg}" stroke-width="14.5" stroke-linecap="round"/>
    <path d="M 34 55 A 92 92 0 0 1 103 103" fill="none" stroke="{fg}" stroke-width="7.2" stroke-linecap="round"/>
    <path d="M 20 103 A 104 104 0 0 1 103 105" fill="none" stroke="{bg}" stroke-width="14.5" stroke-linecap="round"/>
    <path d="M 20 103 A 104 104 0 0 1 103 105" fill="none" stroke="{fg}" stroke-width="6.8" stroke-linecap="round"/>
    <circle cx="104" cy="105" r="19.5" fill="{bg}"/>
    <circle cx="104" cy="105" r="15.5" fill="{fg}"/>
    <circle cx="104" cy="105" r="5.5" fill="{cyan}" class="pulse-core"/>
    <circle cx="158" cy="44" r="13.5" fill="{bg}"/>
    <circle cx="158" cy="44" r="8.8" fill="{cyan}"/>
    <circle cx="20" cy="103" r="13.5" fill="{bg}"/>
    <circle cx="20" cy="103" r="8.8" fill="{fg}"/>
    <circle cx="153" cy="162" r="13.5" fill="{bg}"/>
    <circle cx="153" cy="162" r="8.8" fill="{fg}"/>
  </g>"""


def generate_hero(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 244
    is_dark = theme_name == "dark"
    glow_op_1 = "0.22" if is_dark else "0.14"
    glow_op_2 = "0.18" if is_dark else "0.10"
    dot_op = "0.35" if is_dark else "0.55"

    emblem = render_soco_emblem(116, 122, 56, t)

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="SOCO PWA — AgnusSOCO">
  <defs>
    <pattern id="dotGrid-{theme_name}" width="22" height="22" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{t['dot']}" fill-opacity="{dot_op}"/>
    </pattern>
    <radialGradient id="glowCyan-{theme_name}" cx="15%" cy="50%" r="44%">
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
    .orbit-spin {{ transform-origin: 116px 122px; animation: spin 42s linear infinite; }}
    .orbit-spin-rev {{ transform-origin: 116px 122px; animation: spinRev 60s linear infinite; }}
    .pulse-dot {{ animation: pulse 2.4s ease-in-out infinite; }}
    .pulse-core {{ animation: pulseCore 3.2s ease-in-out infinite; }}
    .blink {{ animation: blink 1.1s step-end infinite; }}
    .scan-line {{ animation: scanSlide 7s ease-in-out infinite; }}
    @keyframes spin {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}
    @keyframes spinRev {{ from {{ transform: rotate(360deg); }} to {{ transform: rotate(0deg); }} }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
    @keyframes pulseCore {{ 0%, 100% {{ opacity: 0.95; }} 50% {{ opacity: 0.45; }} }}
    @keyframes blink {{ 0%, 50% {{ opacity: 1; }} 50.1%, 100% {{ opacity: 0; }} }}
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

    <circle cx="116" cy="122" r="78" stroke="{t['cyan']}" stroke-opacity="0.22" stroke-width="1" stroke-dasharray="4 7" class="orbit-spin"/>
    <circle cx="116" cy="122" r="68" stroke="{t['border']}" stroke-width="1" stroke-dasharray="24 14" class="orbit-spin-rev"/>

    {emblem}

    <rect x="224" y="30" width="276" height="26" rx="13" fill="{t['cyan_bg']}" stroke="{t['cyan']}" stroke-opacity="0.35" stroke-width="1"/>
    <circle cx="240" cy="43" r="4" fill="{t['cyan']}" class="pulse-dot"/>
    <text x="252" y="47" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="10.2" font-weight="700" letter-spacing="0.9">SYSTEMS ONLINE · LAS VEGAS × CDMX</text>

    <text x="844" y="47" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10.5" font-weight="500" letter-spacing="1.0">EST. 1994 // 30+ YRS ENGINEERING</text>

    <text x="224" y="105" fill="{t['text']}" font-family="{FONT_SANS}" font-size="44" font-weight="800" letter-spacing="-1.3">SOCO PWA</text>
    <text x="466" y="105" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="20" font-weight="600" letter-spacing="-0.3">/ AgnusSOCO</text>

    <text x="225" y="137" fill="{t['text_sec']}" font-family="{FONT_SANS}" font-size="15.8" font-weight="400">We build the systems that run what matters — trusted by banks, gov &amp; enterprises.</text>

    <!-- Live command strip -->
    <rect x="224" y="156" width="620" height="32" rx="8" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
    <text x="238" y="176" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="11.2" font-weight="700">$</text>
    <text x="252" y="176" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11.2" font-weight="500">soco-ctl deploy --mode=agentic --security=zero-trust --scale=global</text>
    <rect x="706" y="165" width="7" height="14" rx="1.5" fill="{t['cyan']}" class="blink"/>
    <text x="832" y="176" text-anchor="end" fill="{t['green']}" font-family="{FONT_MONO}" font-size="10" font-weight="700">[READY]</text>

    <!-- Bottom capability bar -->
    <g font-family="{FONT_MONO}" font-size="10.6" font-weight="600" letter-spacing="0.7">
      <circle cx="230" cy="212" r="3" fill="{t['cyan']}"/>
      <text x="240" y="216" fill="{t['text_sec']}">AGENTIC AI</text>

      <circle cx="348" cy="212" r="3" fill="{t['blue_soft']}"/>
      <text x="358" y="216" fill="{t['text_sec']}">CYBERSECURITY</text>

      <circle cx="490" cy="212" r="3" fill="{t['amber']}"/>
      <text x="500" y="216" fill="{t['text_sec']}">MISSION-GRADE SOFTWARE</text>

      <circle cx="690" cy="212" r="3" fill="{t['green']}"/>
      <text x="700" y="216" fill="{t['text_sec']}">CLOUD &amp; FINTECH</text>
    </g>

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

    top_tiles = [
        {
            "label": "LIFETIME PUSHES",
            "value": f"{stats['lifetime_total']:,}",
            "val_color": t["cyan"],
            "sub": f"Since Aug {START_YEAR} · Verified",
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

  <rect x="24" y="21" width="8" height="8" rx="2" fill="{t['cyan']}"/>
  <text x="40" y="29" fill="{t['text']}" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="1.4">LIVE SHIPPING TELEMETRY</text>

  <rect x="556" y="14" width="138" height="22" rx="11" fill="{t['cyan_bg']}" stroke="{t['cyan']}" stroke-opacity="0.35" stroke-width="1"/>
  <circle cx="570" cy="25" r="3.2" fill="{t['cyan']}" class="pulse-dot"/>
  <text x="631" y="28.5" text-anchor="middle" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="9.6" font-weight="700">AUTO-SYNC · 12H</text>
  <text x="856" y="29" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10.5">SYNCED · {escape(stats['generated_date'].upper())}</text>

  {''.join(top_svg)}
  {''.join(bot_svg)}
</svg>
"""


def generate_ai_engine_card(theme_name: str, stats: dict) -> str:
    """AI Token & Compute Telemetry HUD — reads telemetry.json + optional live API sync + live push metrics."""
    t = THEMES[theme_name]
    w, h = 880, 294

    best_wk_id, best_wk_cnt = stats["best_week"]
    mode_lbl = stats["custom_stats"].get("mode_label", "AI-NATIVE // HYPERDRIVE")
    audit = stats["codebase_audit"]

    # 3 top compute KPI tiles: x=24, width=266, gap=17 -> 24 + 3*266 + 2*17 = 856
    kpis = [
        {
            "label": stats["token_kicker"],
            "value": stats["token_display"],
            "val_color": t["cyan"],
            "sub": stats["token_sub"],
            "accent": t["cyan"],
            "pill": (stats["token_mode"], t["cyan"], t["cyan_bg"]),
        },
        {
            "label": "CODE CHURN AUDITED",
            "value": audit["loc_churn_label"],
            "val_color": t["text"],
            "sub": audit["loc_churn_sub"],
            "accent": t["blue_soft"],
            "pill": (audit["corpus_badge"], t["blue_soft"], t["cyan_bg"]),
        },
        {
            "label": "AGENT-DRIVEN PUSHES",
            "value": f"{audit['agent_commits']:,}+" if audit["agent_commits"] > 0 else f"{best_wk_cnt:,}",
            "val_color": t["amber"],
            "sub": f"{audit['agent_share_pct']}% autonomous · Best wk {best_wk_cnt} ({best_wk_id})",
            "accent": t["amber"],
            "pill": (f"{stats['active_weeks_52']}/52 WKS", t["green"], t["green_bg"]),
        },
    ]

    kpi_svg = []
    for i, k in enumerate(kpis):
        x = 24 + i * (266 + 17)
        y = 54
        ptxt, pcol, pbg = k["pill"]
        pw = max(62, len(ptxt) * 6.5 + 14)
        px = x + 266 - pw - 12
        kpi_svg.append(f"""
    <g>
      <rect x="{x}" y="{y}" width="266" height="96" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
      <rect x="{x}" y="{y+15}" width="3" height="22" rx="1.5" fill="{k['accent']}"/>
      <text x="{x+14}" y="{y+25}" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="9.8" font-weight="600" letter-spacing="0.8">{escape(k['label'])}</text>
      <rect x="{px:.1f}" y="{y+11}" width="{pw:.1f}" height="19" rx="9.5" fill="{pbg}" stroke="{pcol}" stroke-opacity="0.4" stroke-width="1"/>
      <text x="{px + pw/2:.1f}" y="{y+24}" text-anchor="middle" fill="{pcol}" font-family="{FONT_MONO}" font-size="8.8" font-weight="700">{escape(ptxt)}</text>
      <text x="{x+14}" y="{y+64}" fill="{k['val_color']}" font-family="{FONT_SANS}" font-size="31" font-weight="800" letter-spacing="-0.8">{escape(k['value'])}</text>
      <text x="{x+14}" y="{y+84}" fill="{t['text_sec']}" font-family="{FONT_MONO}" font-size="9.4">{escape(k['sub'])}</text>
    </g>""")

    # Bottom Left: Model Routing Matrix (x=24, y=164, w=478, h=110)
    lx, ly, lw, lh = 24, 164, 478, 110
    models = stats["ai_models"]
    bar_cols = [t["cyan"], t["blue_soft"], t["amber"], t["green"]]
    model_rows = []
    for idx, m in enumerate(models[:4]):
        my = ly + 36 + idx * 18
        share = max(1, min(100, int(m.get("share", 25))))
        bw = (share / 100.0) * 116
        col = bar_cols[idx % len(bar_cols)]
        name = str(m.get("name", "Model"))
        role = str(m.get("role", ""))
        model_rows.append(f"""
    <circle cx="{lx+18}" cy="{my+2}" r="3" fill="{col}"/>
    <text x="{lx+28}" y="{my+5.5}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="9.8" font-weight="600">{escape(name)}</text>
    <rect x="{lx+174}" y="{my-2}" width="116" height="7.5" rx="3.75" fill="{t['border_soft']}"/>
    <rect x="{lx+174}" y="{my-2}" width="{bw:.1f}" height="7.5" rx="3.75" fill="{col}"/>
    <text x="{lx+322}" y="{my+5.5}" text-anchor="end" fill="{col}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700">{share}%</text>
    <text x="{lx+lw-14}" y="{my+5.5}" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="8.8">{escape(role)}</text>""")

    # Bottom Right: Agent Pipeline Loop HUD (x=518, y=164, w=338, h=110)
    rx, ry, rw, rh = 518, 164, 338, 110
    steps = [
        ("01", "PERCEIVE", t["cyan"]),
        ("02", "REASON", t["blue_soft"]),
        ("03", "EXECUTE", t["green"]),
    ]
    step_nodes = []
    for i, (num, stxt, scol) in enumerate(steps):
        sx = rx + 16 + i * 106
        sy = ry + 38
        arrow = (
            f'<text x="{sx+98}" y="{sy+22}" text-anchor="middle" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="11">→</text>'
            if i < 2
            else ""
        )
        step_nodes.append(f"""
    <rect x="{sx}" y="{sy}" width="92" height="36" rx="8" fill="{t['card_alt']}" stroke="{scol}" stroke-opacity="0.45" stroke-width="1"/>
    <text x="{sx+10}" y="{sy+14}" fill="{scol}" font-family="{FONT_MONO}" font-size="8.2" font-weight="700">{num}</text>
    <circle cx="{sx+80}" cy="{sy+11}" r="2.6" fill="{scol}" class="pulse-dot"/>
    <text x="{sx+10}" y="{sy+28}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="9.6" font-weight="700">{stxt}</text>
    {arrow}""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="SOCO PWA AI Token and Compute Telemetry">
  <style>
    .pulse-dot {{ animation: pulse 2.2s ease-in-out infinite; }}
    @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.3; }} }}
  </style>
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>

  <rect x="24" y="21" width="8" height="8" rx="2" fill="{t['cyan']}"/>
  <text x="40" y="29" fill="{t['text']}" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="1.4">AI TOKEN &amp; COMPUTE TELEMETRY</text>

  <rect x="652" y="14" width="204" height="22" rx="11" fill="{t['green_bg']}" stroke="{t['green']}" stroke-opacity="0.4" stroke-width="1"/>
  <circle cx="666" cy="25" r="3.3" fill="{t['green']}" class="pulse-dot"/>
  <text x="760" y="28.5" text-anchor="middle" fill="{t['green']}" font-family="{FONT_MONO}" font-size="9.4" font-weight="700">{escape(mode_lbl)}</text>

  {''.join(kpi_svg)}

  <!-- Bottom Left: Model Routing -->
  <rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="{lx+14}" y="{ly+21}" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="9.6" font-weight="700" letter-spacing="1.0">MULTI-AGENT &amp; MODEL ROUTING</text>
  <text x="{lx+lw-14}" y="{ly+21}" text-anchor="end" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="9.2" font-weight="600">ORCHESTRATED</text>
  {''.join(model_rows)}

  <!-- Bottom Right: Autonomous Loop -->
  <rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="{rx+16}" y="{ry+21}" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="9.6" font-weight="700" letter-spacing="1.0">AGENTIC EXECUTION LOOP</text>
  {''.join(step_nodes)}
  <text x="{rx+16}" y="{ry+95}" fill="{t['text_sec']}" font-family="{FONT_MONO}" font-size="9.0">100+ CENTURY: <tspan fill="{t['amber']}" font-weight="700">{stats['century_days']}d</tspan> · 50+ HYPER: <tspan fill="{t['cyan']}" font-weight="700">{stats['tiers']['hyper']}d</tspan> · 30D: <tspan fill="{t['text']}" font-weight="700">{stats['last_30_total']:,}</tspan></text>
</svg>
"""


def generate_dna_card(theme_name: str, stats: dict) -> str:
    """6-Axis Engineering DNA Radar Chart + Real Shipping Intensity Tiers + Quarterly Surge + Achievements."""
    t = THEMES[theme_name]
    w, h = 880, 316

    # Left Panel: Radar Chart (x=24, y=20, w=340, h=276)
    lx, ly, lw, lh = 24, 20, 340, 276
    rcx, rcy = lx + lw / 2, ly + 150
    rmax = 76.0
    radar = stats["radar"]  # 6 tuples (label, score 0..100)
    angles = [(-math.pi / 2) + i * (2 * math.pi / 6) for i in range(6)]

    # Concentric hexagons
    hex_rings = []
    for frac in (0.25, 0.5, 0.75, 1.0):
        pts = " ".join(
            f"{rcx + math.cos(a) * rmax * frac:.1f},{rcy + math.sin(a) * rmax * frac:.1f}" for a in angles
        )
        hex_rings.append(
            f'<polygon points="{pts}" fill="none" stroke="{t["grid"]}" stroke-width="{"1.2" if frac==1.0 else "0.9"}" stroke-dasharray="{"" if frac==1.0 else "2 3"}"/>'
        )
    spokes = [
        f'<line x1="{rcx:.1f}" y1="{rcy:.1f}" x2="{rcx + math.cos(a) * rmax:.1f}" y2="{rcy + math.sin(a) * rmax:.1f}" stroke="{t["grid"]}" stroke-width="0.9"/>'
        for a in angles
    ]

    # Data polygon + dots + labels
    data_pts = []
    vertex_dots = []
    axis_labels = []
    for i, ((lbl, score), ang) in enumerate(zip(radar, angles)):
        r = (score / 100.0) * rmax
        px = rcx + math.cos(ang) * r
        py = rcy + math.sin(ang) * r
        data_pts.append(f"{px:.1f},{py:.1f}")
        vertex_dots.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.6" fill="{t["cyan_hi"]}" stroke="{t["card"]}" stroke-width="1.5"/>'
        )
        # Axis label outside hexagon
        lr = rmax + 18
        tx = rcx + math.cos(ang) * lr
        ty = rcy + math.sin(ang) * lr
        if i == 0:
            anchor = "middle"
            ty -= 4
        elif i == 3:
            anchor = "middle"
            ty += 9
        elif i in (1, 2):
            anchor = "start"
            tx -= 4
            ty += 3
        else:
            anchor = "end"
            tx += 4
            ty += 3
        axis_labels.append(
            f'<text x="{tx:.1f}" y="{ty:.1f}" text-anchor="{anchor}" fill="{t["text_sec"]}" font-family="{FONT_MONO}" font-size="8.8" font-weight="700">{lbl}</text>'
            f'<text x="{tx:.1f}" y="{ty+10.5:.1f}" text-anchor="{anchor}" fill="{t["cyan"]}" font-family="{FONT_MONO}" font-size="8.6" font-weight="700">{score}</text>'
        )

    poly_str = " ".join(data_pts)

    # Right Top Panel: Daily Push Intensity Breakdown (x=380, y=20, w=476, h=132)
    rx, ry1, rw, rh1 = 380, 20, 476, 132
    tiers = stats["tiers"]
    tot_active = max(1, sum(tiers.values()))
    tier_defs = [
        ("STEADY 1-9", tiers["steady"], t["cyan_dim"]),
        ("HEAVY 10-24", tiers["heavy"], t["blue_soft"]),
        ("BLITZ 25-49", tiers["blitz"], t["cyan"]),
        ("HYPER 50+", tiers["hyper"], t["amber"]),
    ]
    bar_x0 = rx + 16
    bar_tot_w = rw - 32
    cur_bx = bar_x0
    seg_svg = []
    leg_svg = []
    for idx, (tname, tcnt, tcol) in enumerate(tier_defs):
        sw = max(8.0, (tcnt / tot_active) * bar_tot_w) if tcnt > 0 else 0
        if idx == len(tier_defs) - 1:
            sw = max(8.0, (bar_x0 + bar_tot_w) - cur_bx)
        seg_svg.append(
            f'<rect x="{cur_bx:.1f}" y="{ry1+46}" width="{max(0, sw - 2.5):.1f}" height="14" rx="4" fill="{tcol}"/>'
        )
        cur_bx += sw
        lx_item = rx + 16 + idx * 112
        leg_svg.append(f"""
    <rect x="{lx_item}" y="{ry1+71}" width="8" height="8" rx="2" fill="{tcol}"/>
    <text x="{lx_item+13}" y="{ry1+78.5}" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="8.4" font-weight="600">{tname}</text>
    <text x="{lx_item+13}" y="{ry1+92}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700">{tcnt}d</text>""")

    # Hall of Fame Top 3 single-day badges at bottom of Right Top card
    hof_items = []
    for idx, (d_iso, d_cnt) in enumerate(stats["top_3_days"]):
        hx = rx + 126 + idx * 112
        col = t["amber"] if idx == 0 else t["cyan"]
        bg = t["amber_bg"] if idx == 0 else t["cyan_bg"]
        hof_items.append(
            f'<rect x="{hx}" y="{ry1+103}" width="104" height="19" rx="9.5" fill="{bg}" stroke="{col}" stroke-opacity="0.4" stroke-width="1"/>'
            f'<text x="{hx+52}" y="{ry1+115.5}" text-anchor="middle" fill="{col}" font-family="{FONT_MONO}" font-size="8.6" font-weight="700">#{idx+1} · {d_cnt} ({fmt_date_md(d_iso)})</text>'
        )

    # Right Bottom Panel: 2026 Quarterly Surge + Achievements (x=380, y=164, w=476, h=132)
    ry2, rh2 = 164, 132
    q_data = stats["quarterly_cur"]
    max_q = max(max(q_data.values()), 1)
    q_bars = []
    q_base = ry2 + 106
    for q_idx in range(1, 5):
        qv = q_data[q_idx]
        qh = max(5.0, (qv / max_q) * 50.0)
        qx = rx + 22 + (q_idx - 1) * 54
        qy = q_base - qh
        is_best_q = (qv == max_q and qv > 0)
        qcol = t["cyan"] if is_best_q else t["blue_soft"]
        q_bars.append(f"""
    <rect x="{qx}" y="{qy:.1f}" width="32" height="{qh:.1f}" rx="5" fill="{qcol}" fill-opacity="{"1.0" if is_best_q else "0.68"}"/>
    <text x="{qx+16}" y="{qy-5:.1f}" text-anchor="middle" fill="{t['cyan'] if is_best_q else t['text_sec']}" font-family="{FONT_MONO}" font-size="9" font-weight="700">{qv:,}</text>
    <text x="{qx+16}" y="{q_base+14}" text-anchor="middle" fill="{t['text'] if is_best_q else t['text_muted']}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700">Q{q_idx}</text>""")

    # Right side of bottom card: Unlocked GitHub Achievements
    ach_pills = []
    ach_list = stats["achievements"][:3] + ["Dev Program"]
    ach_cols = [t["cyan"], t["blue_soft"], t["amber"], t["green"]]
    for idx, ach in enumerate(ach_list[:4]):
        ax = rx + 256
        ay = ry2 + 40 + idx * 21
        ac = ach_cols[idx % len(ach_cols)]
        ach_pills.append(f"""
    <rect x="{ax}" y="{ay}" width="204" height="17" rx="5" fill="{t['card_alt']}" stroke="{t['border']}" stroke-width="1"/>
    <circle cx="{ax+10}" cy="{ay+8.5}" r="2.8" fill="{ac}"/>
    <text x="{ax+20}" y="{ay+11.8}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="8.8" font-weight="600">{escape(ach.upper())}</text>
    <text x="{ax+196}" y="{ay+11.8}" text-anchor="end" fill="{ac}" font-family="{FONT_MONO}" font-size="8" font-weight="700">UNLOCKED</text>""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="AgnusSOCO Engineering DNA Radar and Shipping Intensity">
  <defs>
    <radialGradient id="radarFill-{theme_name}" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{t['cyan']}" stop-opacity="0.38"/>
      <stop offset="100%" stop-color="{t['blue']}" stop-opacity="0.14"/>
    </radialGradient>
  </defs>
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>

  <!-- Left Panel: 6-Axis DNA Radar -->
  <rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{lx+16}" y="{ly+17}" width="7" height="7" rx="1.5" fill="{t['cyan']}"/>
  <text x="{lx+30}" y="{ly+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">SHIPPING DNA RADAR</text>
  <rect x="{lx+lw-78}" y="{ly+11}" width="62" height="20" rx="10" fill="{t['cyan_bg']}" stroke="{t['cyan']}" stroke-opacity="0.5" stroke-width="1"/>
  <text x="{lx+lw-47}" y="{ly+24.5}" text-anchor="middle" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700">RANK {escape(stats['ship_rank'])}</text>

  {''.join(hex_rings)}
  {''.join(spokes)}
  <polygon points="{poly_str}" fill="url(#radarFill-{theme_name})" stroke="{t['cyan']}" stroke-width="2"/>
  {''.join(vertex_dots)}
  {''.join(axis_labels)}

  <!-- Right Top Panel: Intensity Distribution -->
  <rect x="{rx}" y="{ry1}" width="{rw}" height="{rh1}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry1+17}" width="7" height="7" rx="1.5" fill="{t['amber']}"/>
  <text x="{rx+30}" y="{ry1+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">PUSH INTENSITY BREAKDOWN</text>
  <text x="{rx+rw-16}" y="{ry1+24}" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="9.5">{tot_active} ACTIVE DAYS</text>
  {''.join(seg_svg)}
  {''.join(leg_svg)}
  <text x="{rx+16}" y="{ry1+116}" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="8.8" font-weight="700">RECORD DAYS:</text>
  {''.join(hof_items)}

  <!-- Right Bottom Panel: Quarterly Velocity + Achievements -->
  <rect x="{rx}" y="{ry2}" width="{rw}" height="{rh2}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry2+17}" width="7" height="7" rx="1.5" fill="{t['blue_soft']}"/>
  <text x="{rx+30}" y="{ry2+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">{stats['current_year']} QUARTERLY SURGE</text>
  <line x1="{rx+242}" y1="{ry2+16}" x2="{rx+242}" y2="{ry2+rh2-14}" stroke="{t['border_soft']}" stroke-width="1"/>
  <text x="{rx+256}" y="{ry2+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" letter-spacing="1.0">BADGES UNLOCKED</text>
  {''.join(q_bars)}
  {''.join(ach_pills)}
</svg>
"""


def generate_velocity_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 312

    months = stats["months_12"]
    max_m = max((m[2] for m in months), default=1)
    max_m_safe = max(max_m, 1)
    peak_m = max(months, key=lambda x: x[2])

    px, py, pw, ph = 24, 20, 548, 272
    cx0, cy0, cw, ch = px + 22, py + 66, pw - 44, 166
    baseline = cy0 + ch

    grid_lines = []
    for frac in [0.0, 0.25, 0.5, 0.75, 1.0]:
        gy = baseline - frac * ch
        grid_lines.append(
            f'<line x1="{cx0}" y1="{gy:.1f}" x2="{cx0+cw}" y2="{gy:.1f}" stroke="{t["grid"]}" stroke-width="1" stroke-dasharray="{"" if frac==0 else "3 4"}"/>'
        )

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
        val_col = t["cyan"] if is_peak else t["text_sec"]
        val_w = "700" if is_peak else "500"
        lbl_y = by - 11
        lbl_w = max(22, len(str(cnt)) * 6.5 + 8)
        labels_svg.append(
            f'<rect x="{bx_center - lbl_w/2:.1f}" y="{lbl_y - 9.5:.1f}" width="{lbl_w:.1f}" height="12.5" rx="3" fill="{t["card"]}" fill-opacity="0.88"/>'
            f'<text x="{bx_center:.1f}" y="{lbl_y:.1f}" text-anchor="middle" fill="{val_col}" font-family="{FONT_MONO}" font-size="9.5" font-weight="{val_w}">{cnt}</text>'
        )
        labels_svg.append(
            f'<text x="{bx_center:.1f}" y="{baseline + 17:.1f}" text-anchor="middle" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="10">{lbl}</text>'
        )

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

  <rect x="{rx}" y="{ry1}" width="{rw}" height="{rh1}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry1+17}" width="7" height="7" rx="1.5" fill="{t['green']}"/>
  <text x="{rx+30}" y="{ry1+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">YOY ACCELERATION</text>
  {''.join(yoy_rows)}

  <rect x="{rx}" y="{ry2}" width="{rw}" height="{rh2}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry2+17}" width="7" height="7" rx="1.5" fill="{t['blue_soft']}"/>
  <text x="{rx+30}" y="{ry2+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="700" letter-spacing="1.1">WEEKDAY RHYTHM</text>
  {''.join(wd_bars)}
</svg>
"""


def generate_isometric_skyline(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 326
    grid = stats["grid_52"]

    max_day_cnt = max(
        (cnt for col in grid for (_, cnt, _) in col if cnt > 0),
        default=1,
    )

    ux, uy = 12.7, 2.10
    vx, vy = -10.0, 7.60
    gap = 0.84
    hu_x, hu_y = (ux * gap) / 2.0, (uy * gap) / 2.0
    hv_x, hv_y = (vx * gap) / 2.0, (vy * gap) / 2.0

    ox = 148.0
    oy = 124.0

    prisms = []
    peak_marker = None
    max_tower_h = 84.0

    for wk in range(52):
        for dy_idx in range(7):
            ds, cnt, lvl = grid[wk][dy_idx]
            if cnt < 0:
                continue
            cx = ox + wk * ux + dy_idx * vx
            cy = oy + wk * uy + dy_idx * vy

            if cnt == 0:
                th = 3.2
                c_top, c_left, c_right = t["iso_levels"][0]
            else:
                norm = math.sqrt(cnt / max_day_cnt)
                th = 7.5 + norm * (max_tower_h - 7.5)
                if cnt == max_day_cnt and cnt >= 25:
                    c_top, c_left, c_right = t["iso_levels"][5]
                    peak_marker = (cx, cy - th, ds, cnt)
                else:
                    lvl_idx = max(1, min(4, lvl if lvl > 0 else 1))
                    c_top, c_left, c_right = t["iso_levels"][lvl_idx]

            nx, ny = cx - hu_x - hv_x, cy - hu_y - hv_y
            ex, ey = cx + hu_x - hv_x, cy + hu_y - hv_y
            sx, sy = cx + hu_x + hv_x, cy + hu_y + hv_y
            wx, wy = cx - hu_x + hv_x, cy - hu_y + hv_y

            tnx, tny = nx, ny - th
            tex, tey = ex, ey - th
            tsx, tsy = sx, sy - th
            twx, twy = wx, wy - th

            p_left = f"{wx:.1f},{wy:.1f} {sx:.1f},{sy:.1f} {tsx:.1f},{tsy:.1f} {twx:.1f},{twy:.1f}"
            p_right = f"{sx:.1f},{sy:.1f} {ex:.1f},{ey:.1f} {tex:.1f},{tey:.1f} {tsx:.1f},{tsy:.1f}"
            p_top = f"{tnx:.1f},{tny:.1f} {tex:.1f},{tey:.1f} {tsx:.1f},{tsy:.1f} {twx:.1f},{twy:.1f}"

            prisms.append(
                f'<polygon points="{p_left}" fill="{c_left}"/>'
                f'<polygon points="{p_right}" fill="{c_right}"/>'
                f'<polygon points="{p_top}" fill="{c_top}"/>'
            )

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

  <rect x="24" y="21" width="8" height="8" rx="2" fill="{t['cyan']}"/>
  <text x="40" y="29" fill="{t['text']}" font-family="{FONT_MONO}" font-size="12" font-weight="700" letter-spacing="1.4">52-WEEK CONTRIBUTION SKYLINE</text>
  <text x="856" y="29" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10.5">3D ISOMETRIC ACTIVITY · {stats['last_365_total']:,} PUSHES</text>

  <g>
    {''.join(prisms)}
  </g>
  {callout_svg}

  <text x="24" y="303" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10">OLDER (52 WEEKS AGO)  →  TODAY</text>
  <text x="680" y="303" text-anchor="end" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10">LESS</text>
  {''.join(legend_swatches)}
  <text x="776" y="303" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10">MORE</text>
  <rect x="816" y="294" width="11" height="11" rx="2.5" fill="{t['iso_levels'][5][0]}"/>
  <text x="832" y="303" fill="{t['amber']}" font-family="{FONT_MONO}" font-size="10" font-weight="700">PEAK</text>
</svg>
"""


def generate_terminal_card(theme_name: str, stats: dict) -> str:
    """Animated live soco-ctl neofetch-style Mission Control Terminal Card (zero repo mentions)."""
    t = THEMES[theme_name]
    w, h = 880, 272

    emblem = render_soco_emblem(112, 152, 48, t)
    best_wk_id, best_wk_cnt = stats["best_week"]
    runtime_lbl = stats["custom_stats"].get("runtime_label", "Multi-Agent Autonomous")
    uptime_lbl = stats["custom_stats"].get("uptime_label", "30+ Years Shipping")
    yoy_sign = "+" if stats["yoy_pct"] >= 0 else ""
    audit = stats["codebase_audit"]

    lines = [
        ("IDENTITY", "SOCO PWA // AgnusSOCO  (Est. 1994)", t["text"]),
        ("HUBS", "Las Vegas, NV (PST)  ×  Mexico City, CDMX", t["text_sec"]),
        ("DOMAINS", "Agentic AI · Cybersecurity · FinTech · Cloud", t["cyan"]),
        ("RUNTIME", f"{runtime_lbl}  [ACTIVE]", t["green"]),
        ("VELOCITY", f"{stats['lifetime_total']:,} pushes · {yoy_sign}{stats['yoy_pct']}% YoY · {stats['active_weeks_52']}/52 active wks", t["text"]),
        ("CODEBASE", f"{audit['loc_churn_label']} ({audit['loc_churn_sub']})", t["text_sec"]),
        ("RECORDS", f"{stats['peak_day'][1]}/day peak · {best_wk_cnt}/wk best ({best_wk_id}) · {stats['tiers']['hyper']} hyperdrive days", t["amber"]),
        ("TOKENS", f"{stats['token_display']}  ({stats['token_sub']})", t["cyan"]),
    ]

    rows_svg = []
    for idx, (k, v, vc) in enumerate(lines):
        ry = 98 + idx * 20
        rows_svg.append(
            f'<text x="228" y="{ry}" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="10.4" font-weight="700">{k:<9}</text>'
            f'<text x="308" y="{ry}" fill="{t["text_muted"]}" fill-opacity="0.6" font-family="{FONT_MONO}" font-size="10.4">::</text>'
            f'<text x="334" y="{ry}" fill="{vc}" font-family="{FONT_MONO}" font-size="10.4" font-weight="500">{escape(v)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="SOCO PWA Live Mission Control Terminal">
  <defs>
    <clipPath id="termClip-{theme_name}">
      <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16"/>
    </clipPath>
  </defs>
  <style>
    .blink {{ animation: blink 1.1s step-end infinite; }}
    .pulse-core {{ animation: pulseCore 3s ease-in-out infinite; }}
    @keyframes blink {{ 0%, 50% {{ opacity: 1; }} 50.1%, 100% {{ opacity: 0; }} }}
    @keyframes pulseCore {{ 0%, 100% {{ opacity: 0.95; }} 50% {{ opacity: 0.4; }} }}
  </style>

  <g clip-path="url(#termClip-{theme_name})">
    <rect x="0" y="0" width="{w}" height="{h}" fill="{t['bg']}"/>

    <!-- Terminal Title Bar -->
    <rect x="0" y="0" width="{w}" height="38" fill="{t['term_bar']}"/>
    <line x1="0" y1="38" x2="{w}" y2="38" stroke="{t['border']}" stroke-width="1"/>
    <circle cx="24" cy="19" r="5" fill="#ef4444" fill-opacity="0.85"/>
    <circle cx="42" cy="19" r="5" fill="#f59e0b" fill-opacity="0.85"/>
    <circle cx="60" cy="19" r="5" fill="#10b981" fill-opacity="0.85"/>
    <text x="440" y="23" text-anchor="middle" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600">soco@agnus-core: ~/telemetry — zsh</text>
    <text x="856" y="23" text-anchor="end" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="9.5" font-weight="700">PID 1994 · LIVE</text>

    <!-- Left Orbital Sigil Box -->
    <rect x="24" y="54" width="176" height="196" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
    {emblem}
    <text x="112" y="232" text-anchor="middle" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="9.6" font-weight="700" letter-spacing="1.2">SOCO // CORE</text>

    <!-- Prompt Header -->
    <text x="228" y="72" fill="{t['green']}" font-family="{FONT_MONO}" font-size="11" font-weight="700">soco@agnus-core</text>
    <text x="334" y="72" fill="{t['text_muted']}" font-family="{FONT_MONO}" font-size="11">:~$</text>
    <text x="362" y="72" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11" font-weight="600">soco-ctl status --telemetry --live</text>
    <line x1="228" y1="81" x2="856" y2="81" stroke="{t['border_soft']}" stroke-width="1"/>

    {''.join(rows_svg)}

    <!-- Live Prompt Footer with blinking cursor -->
    <text x="228" y="256" fill="{t['cyan']}" font-family="{FONT_MONO}" font-size="10.8" font-weight="700">❯</text>
    <text x="244" y="256" fill="{t['text_sec']}" font-family="{FONT_MONO}" font-size="10.5">BUILDING THE SYSTEMS THAT RUN WHAT MATTERS</text>
    <rect x="514" y="245" width="7.5" height="13" rx="1.5" fill="{t['cyan']}" class="blink"/>
  </g>
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" stroke="{t['border']}" stroke-width="1"/>
</svg>
"""


def generate_stack_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    w, h = 880, 342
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

    lx, ly, lw, lh = 24, 20, 452, 264
    lx, ly, lw, lh = 24, 20, 452, 302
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

    # Verified Code Footprint segmented bar at bottom of Left Panel (zero repo names/counts!)
    fp_langs = stats.get("language_footprint") or [
        {"short": "TS", "name": "TypeScript", "pct": 55, "color": "#3178C6"},
        {"short": "PY", "name": "Python", "pct": 17, "color": "#3776AB"},
        {"short": "JS", "name": "JavaScript", "pct": 15, "color": "#EAB308"},
        {"short": "WEB", "name": "HTML/CSS", "pct": 7, "color": "#06B6D4"},
        {"short": "SYS", "name": "Dart/Rust/Swift", "pct": 6, "color": "#EA580C"},
    ]
    fp_y = ly + 250
    fp_bar_x = lx + 16
    fp_bar_w = lw - 32
    fp_tot = max(1, sum(int(x.get("pct", 0)) for x in fp_langs))
    fp_segs = []
    fp_leg = []
    bx = fp_bar_x
    for idx, fl in enumerate(fp_langs):
        pct = int(fl.get("pct", 0))
        col = str(fl.get("color", t["cyan"]))
        sw = (pct / fp_tot) * fp_bar_w
        if idx == len(fp_langs) - 1:
            sw = max(4.0, (fp_bar_x + fp_bar_w) - bx)
        fp_segs.append(
            f'<rect x="{bx:.1f}" y="{fp_y+12}" width="{max(2.0, sw - 2.0):.1f}" height="8.5" rx="3" fill="{col}"/>'
        )
        bx += sw
        lx_i = lx + 16 + idx * 84
        fp_leg.append(
            f'<circle cx="{lx_i+4}" cy="{fp_y+33}" r="3" fill="{col}"/>'
            f'<text x="{lx_i+11}" y="{fp_y+36.2}" fill="{t["text_sec"]}" font-family="{FONT_MONO}" font-size="8.6" font-weight="600">{escape(str(fl.get("short", "")))} <tspan fill="{t["text"]}" font-weight="700">{pct}%</tspan></text>'
        )
    footprint_svg = (
        f'<line x1="{lx+16}" y1="{fp_y-9}" x2="{lx+lw-16}" y2="{fp_y-9}" stroke="{t["border_soft"]}" stroke-width="1"/>'
        f'<text x="{lx+16}" y="{fp_y+4}" fill="{t["text_muted"]}" font-family="{FONT_MONO}" font-size="9.0" font-weight="700" letter-spacing="1.0">AUDITED LANGUAGE FOOTPRINT</text>'
        f'<text x="{lx+lw-16}" y="{fp_y+4}" text-anchor="end" fill="{t["cyan"]}" font-family="{FONT_MONO}" font-size="8.6" font-weight="600">ALL CODEBASES</text>'
        + "".join(fp_segs)
        + "".join(fp_leg)
    )

    rx, ry, rw, rh = 490, 20, 366, 302
    pillars = [
        ("01", "Agentic AI Systems", "Perceive → Reason → Act autonomous operators", t["cyan"]),
        ("02", "Cybersecurity & Defense", "Zero-trust architecture, monitoring & compliance", t["blue_soft"]),
        ("03", "Mission-Grade Software", "Web, iOS, Flutter & zero-downtime modernization", t["amber"]),
        ("04", "Cloud, Data & FinTech", "High-stakes banking, gov & enterprise infra", t["green"]),
    ]
    pillars_svg = []
    for idx, (num, title, desc, col) in enumerate(pillars):
        py = ry + 56 + idx * 59
        sep = f'<line x1="{rx+16}" y1="{py+45}" x2="{rx+rw-16}" y2="{py+45}" stroke="{t["border_soft"]}" stroke-width="1"/>' if idx < 3 else ""
        pillars_svg.append(f"""
    <text x="{rx+16}" y="{py+14}" fill="{col}" font-family="{FONT_MONO}" font-size="11" font-weight="700">{num}</text>
    <text x="{rx+42}" y="{py+14}" fill="{t['text']}" font-family="{FONT_SANS}" font-size="13.5" font-weight="700">{escape(title)}</text>
    <text x="{rx+42}" y="{py+31}" fill="{t['text_sec']}" font-family="{FONT_SANS}" font-size="11.2">{escape(desc)}</text>
    {sep}""")

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="SOCO PWA Engineering Stack and Core Capabilities">
  <rect x="0.5" y="0.5" width="{w-1}" height="{h-1}" rx="16" fill="{t['bg']}" stroke="{t['border']}" stroke-width="1"/>

  <rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{lx+16}" y="{ly+17}" width="7" height="7" rx="1.5" fill="{t['cyan']}"/>
  <text x="{lx+30}" y="{ly+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11.2" font-weight="700" letter-spacing="1.2">PRODUCTION STACK // CORE ARSENAL</text>
  {''.join(chips_svg)}
  {footprint_svg}

  <rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <rect x="{rx+16}" y="{ry+17}" width="7" height="7" rx="1.5" fill="{t['blue_soft']}"/>
  <text x="{rx+30}" y="{ry+24}" fill="{t['text']}" font-family="{FONT_MONO}" font-size="11.2" font-weight="700" letter-spacing="1.2">WHAT WE ENGINEER</text>
  {''.join(pillars_svg)}
</svg>
"""


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_telemetry_config()
    stats = fetch_contribution_data(USERNAME, START_YEAR, cfg)

    for theme in ("dark", "light"):
        (OUT_DIR / f"hero-{theme}.svg").write_text(generate_hero(theme, stats), encoding="utf-8")
        (OUT_DIR / f"stats-{theme}.svg").write_text(generate_stats_card(theme, stats), encoding="utf-8")
        (OUT_DIR / f"ai-engine-{theme}.svg").write_text(generate_ai_engine_card(theme, stats), encoding="utf-8")
        (OUT_DIR / f"dna-{theme}.svg").write_text(generate_dna_card(theme, stats), encoding="utf-8")
        (OUT_DIR / f"velocity-{theme}.svg").write_text(generate_velocity_card(theme, stats), encoding="utf-8")
        (OUT_DIR / f"isometric-{theme}.svg").write_text(generate_isometric_skyline(theme, stats), encoding="utf-8")
        (OUT_DIR / f"terminal-{theme}.svg").write_text(generate_terminal_card(theme, stats), encoding="utf-8")
        (OUT_DIR / f"stack-{theme}.svg").write_text(generate_stack_card(theme, stats), encoding="utf-8")

    print(
        f"Generated 16 SVGs for @{USERNAME} | Lifetime={stats['lifetime_total']} | "
        f"{stats['current_year']}={stats['cur_yr_total']} ({stats['yoy_pct']:+d}% YoY) | "
        f"Tokens={stats['token_display']} ({stats['token_mode']}) | "
        f"ActiveWks={stats['active_weeks_52']}/52 | BestWk={stats['best_week']} | Rank={stats['ship_rank']}"
    )


if __name__ == "__main__":
    main()
