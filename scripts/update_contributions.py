#!/usr/bin/env python3
"""Regenerate the contributions section of the profile README.

Queries the GitHub Search API for PRs authored by USER, groups merged
PRs by repository, sorts projects by star count, and rewrites the block
between the CONTRIBUTIONS markers in README.md. Runs in GitHub Actions
on a daily schedule; GITHUB_TOKEN (the workflow's built-in token) is
enough for public search.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

USER = os.environ.get("PROFILE_USER", "insuffer")
README = os.path.join(os.path.dirname(__file__), "..", "README.md")
START = "<!-- CONTRIBUTIONS:START -->"
END = "<!-- CONTRIBUTIONS:END -->"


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


def render(total, merged_items):
    by_repo = defaultdict(list)
    for pr in merged_items:
        owner_repo = pr["repository_url"].split("/repos/", 1)[1]
        by_repo[owner_repo].append(pr)

    projects = []
    for owner_repo, prs in by_repo.items():
        try:
            stars = api(f"/repos/{owner_repo}").get("stargazers_count", 0)
        except Exception:
            stars = 0
        prs.sort(key=lambda p: p["number"], reverse=True)
        projects.append((owner_repo, stars, prs))
    projects.sort(key=lambda x: x[1], reverse=True)

    cells = []
    for owner_repo, stars, prs in projects:
        name = owner_repo.split("/", 1)[1]
        links = " · ".join(f"[#{p['number']}]({p['html_url']})" for p in prs)
        cells.append((f"**{name}** ⭐{fmt_stars(stars)}", links))

    rows = []
    for i in range(0, len(cells), 2):
        left = cells[i]
        right = cells[i + 1] if i + 1 < len(cells) else ("", "")
        rows.append(f"| {left[0]} | {left[1]} | {right[0]} | {right[1]} |")

    merged = len(merged_items)
    return "\n".join([
        '<p align="center">',
        f'  <a href="https://github.com/search?q=author%3A{USER}+type%3Apr+is%3Amerged&type=pullrequests">',
        f'    <img src="https://img.shields.io/badge/已合并_PR-{merged}-e8b34b?style=flat-square&labelColor=0d1117" alt="已合并 PR {merged}"/>',
        "  </a>",
        f'  <a href="https://github.com/search?q=author%3A{USER}+type%3Apr&type=pullrequests">',
        f'    <img src="https://img.shields.io/badge/全部_PR-{total}-0d1117?style=flat-square&labelColor=30363d" alt="全部 PR {total}"/>',
        "  </a>",
        f'  <img src="https://img.shields.io/badge/覆盖项目-{len(projects)}-0d1117?style=flat-square&labelColor=30363d" alt="覆盖项目 {len(projects)}"/>',
        "</p>",
        "",
        f"<sub>截至 {datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()}，由 GitHub Actions 每日自动更新；徽章可点击查看实时清单。</sub>",
        "",
        "| 项目 | 已合并 PR | 项目 | 已合并 PR |",
        "| :--- | :--- | :--- | :--- |",
        *rows,
    ])


def main():
    total, _ = search_prs(f"author:{USER} type:pr")
    _, merged_items = search_prs(f"author:{USER} type:pr is:merged")
    block = render(total, merged_items)

    with open(README, encoding="utf-8") as f:
        text = f.read()
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        sys.exit("CONTRIBUTIONS markers not found in README.md")
    new = pattern.sub(f"{START}\n{block}\n{END}", text)
    if new != text:
        with open(README, "w", encoding="utf-8") as f:
            f.write(new)
        print("README updated")
    else:
        print("No change")


if __name__ == "__main__":
    main()
