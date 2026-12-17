#!/usr/bin/env python3
"""Regenerate the profile contributions card.

Queries the GitHub Search API for merged PRs authored by USER, groups
them by repository, renders assets/contributions.svg (light card with a
big merged count and a per-repo list), and rewrites the caption between
the CONTRIBUTIONS markers in README.md. Runs in GitHub Actions daily;
the workflow's built-in GITHUB_TOKEN is enough for public search.
"""
import base64
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

USER = os.environ.get("PROFILE_USER", "insuffer")
ROOT = os.path.join(os.path.dirname(__file__), "..")
README = os.path.join(ROOT, "README.md")
SVG_PATH = os.path.join(ROOT, "assets", "contributions.svg")
START = "<!-- CONTRIBUTIONS:START -->"
END = "<!-- CONTRIBUTIONS:END -->"

INK = "#1a1a18"
MUTED = "#8a8a84"
FAINT = "#b5b5ae"
LINE = "#e7e7e1"
ACCENT = "#6c5ce7"
BG = "#fbfbfa"
SANS = "'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif"
MONO = "'Cascadia Code',Consolas,'SF Mono',monospace"


def api(path, params=None):
    url = "https://api.github.com" + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def search_prs(query):
    items, page = [], 1
    while True:
        data = api("/search/issues", {"q": query, "per_page": 100, "page": page})
        items.extend(data["items"])
        if len(items) >= data["total_count"] or not data["items"]:
            return data["total_count"], items
        page += 1


def fmt_stars(n):
    if n >= 1000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(n)


def avatar_data_uri(owner):
    """Fetch the org/user avatar and inline it; None on any failure."""
    try:
        req = urllib.request.Request(f"https://github.com/{owner}.png?size=72")
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            ctype = resp.headers.get_content_type()
        if not raw or not ctype.startswith("image/"):
            return None
        return f"data:{ctype};base64," + base64.b64encode(raw).decode()
    except Exception:
        return None


def collect(merged_items):
    by_repo = defaultdict(list)
    for pr in merged_items:
        by_repo[pr["repository_url"].split("/repos/", 1)[1]].append(pr)
    projects = []
    for owner_repo, prs in by_repo.items():
        try:
            stars = api(f"/repos/{owner_repo}").get("stargazers_count", 0)
        except Exception:
            stars = 0
        owner = owner_repo.split("/", 1)[0]
        projects.append({
            "repo": owner_repo,
            "stars": stars,
            "count": len(prs),
            "avatar": avatar_data_uri(owner),
        })
    projects.sort(key=lambda p: p["stars"], reverse=True)
    return projects


def recent_count(merged_items, days=30):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    n = 0
    for pr in merged_items:
        merged_at = (pr.get("pull_request") or {}).get("merged_at")
        if merged_at:
            dt = datetime.fromisoformat(merged_at.replace("Z", "+00:00"))
            if dt >= cutoff:
                n += 1
    return n


def esc(s):
    return html.escape(str(s), quote=True)


def render_svg(projects, merged_total, recent, now):
    W, PAD = 920, 56
    row_h = 46
    header_h = 196
    title_h = 168
    rows_h = row_h * len(projects)
    footer_h = 52
    H = header_h + title_h + rows_h + footer_h
    right = W - PAD
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f'<rect width="{W}" height="{H}" fill="{BG}"/>',
        # header
        f'<rect x="{PAD}" y="52" width="7" height="7" fill="{ACCENT}"/>',
        f'<text x="{PAD + 16}" y="59" font-family="{SANS}" font-size="13" letter-spacing="3" fill="{ACCENT}">AGENT DEVELOPER · TOOL CALLING / MCP</text>',
        f'<text x="{PAD}" y="118" font-family="{SANS}" font-size="44" font-weight="600" fill="{INK}">Lyo</text>',
        f'<text x="{PAD}" y="152" font-family="{SANS}" font-size="16" fill="#4a4a45">构建 Agent 运行时与工具层，也持续向 AutoGPT、agno、Composio 等开源仓库贡献代码。</text>',
        f'<text x="{PAD}" y="178" font-family="{SANS}" font-size="13" fill="{MUTED}">Agent 应用工程师 · 专注 Agent Harness / MCP / 评测与 Trace</text>',
        f'<line x1="{PAD}" y1="{header_h}" x2="{right}" y2="{header_h}" stroke="{LINE}"/>',
    ]
    y = header_h + 44
    out += [
        f'<rect x="{PAD}" y="{y - 8}" width="7" height="7" fill="{ACCENT}"/>',
        f'<text x="{PAD + 16}" y="{y}" font-family="{SANS}" font-size="13" letter-spacing="3" fill="{ACCENT}">MERGED PULL REQUESTS</text>',
        f'<text x="{right}" y="{y}" text-anchor="end" font-family="{MONO}" font-size="12" fill="{FAINT}">github.com/{USER}</text>',
        f'<text x="{PAD}" y="{y + 76}" font-family="{SANS}" font-size="72" font-weight="700" fill="{INK}">{merged_total}</text>',
        f'<text x="{PAD + 118}" y="{y + 76}" font-family="{SANS}" font-size="17" fill="{INK}">个 PR 已合并</text>',
    ]
    sub = f"分布在 {len(projects)} 个上游仓库"
    if recent:
        sub += f" · 近 30 天 +{recent}"
    out.append(
        f'<text x="{PAD}" y="{y + 108}" font-family="{SANS}" font-size="14" fill="{MUTED}">{esc(sub)}</text>'
    )
    ry = header_h + title_h
    for i, p in enumerate(projects):
        cy = ry + row_h // 2
        out.append(f'<line x1="{PAD}" y1="{ry}" x2="{right}" y2="{ry}" stroke="{LINE}"/>')
        if p.get("avatar"):
            out += [
                f'<clipPath id="av{i}"><rect x="{PAD}" y="{cy - 13}" width="26" height="26" rx="6"/></clipPath>',
                f'<image href="{p["avatar"]}" x="{PAD}" y="{cy - 13}" width="26" height="26" clip-path="url(#av{i})"/>',
            ]
        else:
            letter = esc(p["repo"].split("/", 1)[1][:1].upper())
            out += [
                f'<rect x="{PAD}" y="{cy - 13}" width="26" height="26" rx="6" fill="#efedfb"/>',
                f'<text x="{PAD + 13}" y="{cy + 5}" text-anchor="middle" font-family="{SANS}" font-size="14" font-weight="600" fill="{ACCENT}">{letter}</text>',
            ]
        out += [
            f'<text x="{PAD + 42}" y="{cy + 5}" font-family="{MONO}" font-size="15" fill="{INK}">{esc(p["repo"])}</text>',
            f'<text x="{right - 130}" y="{cy + 5}" text-anchor="end" font-family="{SANS}" font-size="14" fill="#4a4a45">{p["count"]} 个 PR</text>',
            f'<text x="{right}" y="{cy + 5}" text-anchor="end" font-family="{SANS}" font-size="14" fill="{MUTED}">☆ {fmt_stars(p["stars"])}</text>',
        ]
        ry += row_h
    out += [
        f'<line x1="{PAD}" y1="{ry}" x2="{right}" y2="{ry}" stroke="{LINE}"/>',
        f'<text x="{PAD}" y="{ry + 32}" font-family="{SANS}" font-size="12" fill="{FAINT}">数据来源 GitHub REST API · 每日自动刷新</text>',
        f'<text x="{right}" y="{ry + 32}" text-anchor="end" font-family="{SANS}" font-size="12" fill="{FAINT}">更新于 {now:%Y-%m-%d %H:%M} (UTC+8)</text>',
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def render_caption(projects, merged_total):
    return (
        f"**{merged_total} 个 PR 已被合并**，分布在 {len(projects)} 个上游仓库 · 数据由 "
        "[`update_contributions.py`](scripts/update_contributions.py) 每日直连 GitHub API 刷新"
    )


def main():
    _, merged_items = search_prs(f"author:{USER} type:pr is:merged")
    projects = collect(merged_items)
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    svg = render_svg(projects, len(merged_items), recent_count(merged_items), now)

    os.makedirs(os.path.dirname(SVG_PATH), exist_ok=True)
    changed = False
    if not os.path.exists(SVG_PATH) or open(SVG_PATH, encoding="utf-8").read() != svg:
        with open(SVG_PATH, "w", encoding="utf-8") as f:
            f.write(svg)
        changed = True

    caption = render_caption(projects, len(merged_items))
    with open(README, encoding="utf-8") as f:
        text = f.read()
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        sys.exit("CONTRIBUTIONS markers not found in README.md")
    new = pattern.sub(f"{START}\n{caption}\n{END}", text)
    if new != text:
        with open(README, "w", encoding="utf-8") as f:
            f.write(new)
        changed = True
    print("Updated" if changed else "No change")


if __name__ == "__main__":
    main()
