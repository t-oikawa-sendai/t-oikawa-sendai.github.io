#!/usr/bin/env python3
# Program Name: update_index.py
# Language: Python 3
# Function: Rewrite the AUTO regions of index.md from materials.yml and the GitHub API.
# Created: 2026-12-17
# Last Updated: 2026-12-17
# Author: oikawa@sendai
# AI: Cursor
# Memo: 取得に失敗した場合は index.md を書き換えない。非公開教材の読み取りは MATERIALS_READ_TOKEN だけを使う。

import html
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml


JST = ZoneInfo("Asia/Tokyo")
ROOT = Path(__file__).resolve().parent.parent
REPO_NAME = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
REGION = re.compile(r"<!-- AUTO:START -->\n(.*?)<!-- AUTO:END -->", re.DOTALL)
POLICIES = {"受講生限定", "一般公開"}
PREPARING = "配布用リポジトリを準備中です"
API_ROOT = "https://api.github.com"


class UpdateError(Exception):
    pass


def require_text(item, key, index):
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise UpdateError(f"materials.yml: item {index} needs a non-empty {key}")
    return value.strip()


def optional_text(item, key, index):
    value = item.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise UpdateError(f"materials.yml: item {index} {key} must be a string")
    return value.strip()


def load_materials(path):
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise UpdateError(f"materials.yml: {error}") from error
    if not isinstance(data, dict) or not isinstance(data.get("materials"), list):
        raise UpdateError("materials.yml: top level must contain a materials list")
    materials = []
    seen_names = set()
    seen_repos = set()
    for index, item in enumerate(data["materials"], start=1):
        if not isinstance(item, dict):
            raise UpdateError(f"materials.yml: item {index} must be a mapping")
        name = require_text(item, "name", index)
        policy = require_text(item, "visibility_policy", index)
        if policy not in POLICIES:
            raise UpdateError(f"materials.yml: item {index} has an unknown visibility_policy")
        repository = optional_text(item, "repository", index)
        if repository and not REPO_NAME.fullmatch(repository):
            raise UpdateError(f"materials.yml: item {index} repository must be owner/name")
        if name in seen_names:
            raise UpdateError(f"materials.yml: duplicate name {name}")
        if repository and repository in seen_repos:
            raise UpdateError(f"materials.yml: duplicate repository {repository}")
        seen_names.add(name)
        if repository:
            seen_repos.add(repository)
        materials.append(
            {
                "name": name,
                "repository": repository,
                "visibility_policy": policy,
                "description": optional_text(item, "description", index),
                "status": optional_text(item, "status", index),
            }
        )
    if not materials:
        raise UpdateError("materials.yml: no materials")
    return materials


def parse_github_time(value, label):
    if not isinstance(value, str) or not value:
        raise UpdateError(f"{label}: missing timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise UpdateError(f"{label}: invalid timestamp") from error
    return parsed.astimezone(JST)


def github_json(path, token):
    request = urllib.request.Request(
        API_ROOT + path,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "t-oikawa-sendai-materials-index",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        message = ""
        try:
            payload = json.loads(error.read().decode("utf-8", errors="replace"))
            if isinstance(payload, dict) and isinstance(payload.get("message"), str):
                message = payload["message"][:200]
        except (json.JSONDecodeError, UnicodeError):
            message = ""
        detail = f"HTTP {error.code}"
        if message:
            detail = f"{detail} {message}"
        raise UpdateError(f"{path}: {detail}") from error
    except urllib.error.URLError as error:
        raise UpdateError(f"{path}: {error.reason}") from error


def repo_path(repository):
    owner, name = repository.split("/", 1)
    return "/" + urllib.parse.quote(owner) + "/" + urllib.parse.quote(name)


def fetch_material(material, token, checked_on):
    record = dict(material)
    record["commit_at"] = None
    record["summary"] = ""
    record["pushed_on"] = ""
    if not material["repository"]:
        record["availability"] = PREPARING
        return record
    base = "/repos" + repo_path(material["repository"])
    repo = github_json(base, token)
    commits = github_json(base + "/commits?per_page=1", token)
    if not isinstance(repo, dict) or not isinstance(repo.get("private"), bool):
        raise UpdateError(f"{material['repository']}: repository payload has no private flag")
    if not isinstance(commits, list) or not commits:
        raise UpdateError(f"{material['repository']}: no commits")
    commit = commits[0]
    try:
        message = commit["commit"]["message"]
        committed = commit["commit"]["committer"]["date"]
    except (KeyError, TypeError) as error:
        raise UpdateError(f"{material['repository']}: commit payload is incomplete") from error
    if not isinstance(message, str) or not message.splitlines() or not message.splitlines()[0].strip():
        raise UpdateError(f"{material['repository']}: latest commit subject is empty")
    state = "Private" if repo["private"] else "Public"
    if repo["private"]:
        access = "閲覧には権限が必要です。"
    else:
        access = "誰でも閲覧できます。"
    record["availability"] = f"{state}（{checked_on}確認）。{access}"
    record["pushed_on"] = parse_github_time(repo.get("pushed_at"), material["repository"]).date().isoformat()
    record["summary"] = message.splitlines()[0].strip()
    record["commit_at"] = parse_github_time(committed, material["repository"])
    return record


def fact(label, value):
    return (
        '<div class="fact">'
        f'<span class="fact-label">{html.escape(label)}</span>'
        f'<span class="fact-value">{html.escape(value)}</span>'
        "</div>"
    )


def render_cards(records):
    cards = []
    for record in records:
        name = html.escape(record["name"])
        if record["repository"]:
            href = html.escape(f"https://github.com/{record['repository']}", quote=True)
            title = f'<h3 class="material-title"><a href="{href}">{name}</a></h3>'
        else:
            title = f'<h3 class="material-title">{name}</h3>'
        lines = ["<article class=\"material-card\">", title]
        if record["description"]:
            lines.append(
                f'<p class="material-description">{html.escape(record["description"])}</p>'
            )
        badge = "badge-limited" if record["visibility_policy"] == "受講生限定" else "badge-public"
        lines.append(
            '<div class="fact fact-policy">'
            '<span class="fact-label">公開方針</span>'
            f'<span class="badge {badge}">{html.escape(record["visibility_policy"])}</span>'
            "</div>"
        )
        lines.append(fact("閲覧状態", record["availability"]))
        if record["summary"]:
            lines.append(fact("更新", f'{record["pushed_on"]}。{record["summary"]}'))
        if record["status"]:
            lines.append(fact("制作状況", record["status"]))
        lines.append("</article>")
        cards.append("\n".join(lines))
    return '<div class="material-grid">\n' + "\n".join(cards) + "\n</div>"


def render_recent(records):
    dated = [record for record in records if record["commit_at"] is not None]
    dated.sort(key=lambda record: record["commit_at"], reverse=True)
    items = []
    for record in dated[:5]:
        items.append(
            '<li class="recent-item">'
            f'<span class="recent-date">{html.escape(record["commit_at"].date().isoformat())}</span>'
            f'<span class="recent-name">{html.escape(record["name"])}</span>'
            f'<span class="recent-summary">{html.escape(record["summary"])}</span>'
            "</li>"
        )
    if not items:
        raise UpdateError("recent updates are empty")
    return '<ul class="recent-list">\n' + "\n".join(items) + "\n</ul>"


def replace_regions(source, sections):
    matches = list(REGION.finditer(source))
    if len(matches) != 2:
        raise UpdateError(f"index.md: expected 2 AUTO regions, found {len(matches)}")
    for match in matches:
        if "<!-- AUTO:START -->" in match.group(1):
            raise UpdateError("index.md: an AUTO region is not closed")
    portfolio = source.find("## ポートフォリオ参考資料")
    recent = source.find("## 最近の更新（直近5件）")
    contact = source.find("講師_及川までご連絡ください。")
    if portfolio < 0 or recent < 0 or contact < 0:
        raise UpdateError("index.md: static section is missing")
    if not (matches[0].end() < portfolio < recent < matches[1].start() < contact):
        raise UpdateError("index.md: AUTO regions are in the wrong order")
    for section in sections:
        if "<!-- AUTO:" in section:
            raise UpdateError("generated section contains an AUTO marker")
    updated = source
    for match, section in zip(reversed(matches), reversed(sections)):
        block = "<!-- AUTO:START -->\n" + section.strip("\n") + "\n<!-- AUTO:END -->"
        updated = updated[: match.start()] + block + updated[match.end() :]
    if updated.count("<!-- AUTO:START -->") != 2 or updated.count("<!-- AUTO:END -->") != 2:
        raise UpdateError("index.md: AUTO markers were not preserved")
    return updated


def write_atomic(path, content):
    temporary = None
    try:
        descriptor, name = tempfile.mkstemp(prefix=".index.md.", suffix=".tmp", dir=path.parent)
        temporary = Path(name)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def main():
    materials_path = ROOT / "materials.yml"
    index_path = ROOT / "index.md"
    if not materials_path.is_file() or not index_path.is_file():
        raise UpdateError("materials.yml or index.md is missing")
    materials = load_materials(materials_path)
    source = index_path.read_text(encoding="utf-8")
    replace_regions(source, ["<p></p>", "<p></p>"])
    token = os.environ.get("MATERIALS_READ_TOKEN", "").strip()
    if any(material["repository"] for material in materials) and not token:
        raise UpdateError("MATERIALS_READ_TOKEN is not set")
    checked_on = datetime.now(JST).date().isoformat()
    records = [fetch_material(material, token, checked_on) for material in materials]
    updated = replace_regions(source, [render_cards(records), render_recent(records)])
    if updated != source:
        write_atomic(index_path, updated)
        print(f"index.md updated checked={checked_on} materials={len(records)}")
    else:
        print(f"index.md unchanged checked={checked_on} materials={len(records)}")
    for record in records:
        if record["repository"]:
            print(f"{record['name']}\t{record['pushed_on']}\t{record['summary']}")
        else:
            print(f"{record['name']}\t{PREPARING}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except UpdateError as error:
        print(f"update_index.py: {error}", file=sys.stderr)
        sys.exit(1)
