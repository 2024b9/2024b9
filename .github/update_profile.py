"""Refresh selected contributions and recent activity in the GitHub profile README."""

import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BEIJING = timezone(timedelta(hours=8))
AUTHOR = "2024b9"
PROJECTS = {
    "apache/hadoop": "Apache Hadoop",
    "apache/iceberg": "Apache Iceberg",
    "apache/paimon": "Apache Paimon",
    "intel/isa-l": "Intel ISA-L",
    "tony-framework/TonY": "TonY",
}
SOURCE = re.compile(
    r"\.(?:c|cc|cpp|cxx|h|hpp|cu|cs|go|java|js|jsx|kt|php|py|rb|rs|scala|sh|sql|swift|ts|tsx)$",
    re.I,
)
TEST = re.compile(r"(^|/)(tests?/|[Tt]est[_A-Z]|[^/]*(?:Tests?|ITCase|_test|\.test|\.spec)\.)")
MINOR = re.compile(r"\b(?:typos?|spelling|hyperlinks?|broken links?|link error)\b", re.I)


def github(path, **params):
    request = Request(f"https://api.github.com/{path}?{urlencode(params)}")
    if os.getenv("GH_TOKEN"):
        request.add_header("Authorization", "Bearer " + os.environ["GH_TOKEN"])
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def recent(kind, count=5):
    result = github(
        "search/issues", q=f"author:{AUTHOR} is:public is:{kind}",
        sort="created", order="desc", per_page=count,
    )
    if result["incomplete_results"]:
        raise RuntimeError(f"Incomplete {kind} search, keeping the previous README")
    return result["items"]


def reference(item):
    return re.fullmatch(
        r"https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)", item["html_url"]
    ).groups()


def status(item):
    if item.get("pull_request", {}).get("merged_at"):
        return "Merged"
    if item["state"] == "open" and item.get("draft"):
        return "Draft"
    return item["state"].capitalize()


def title(item):
    text = html.escape(" ".join(item["title"].split()), quote=False)
    return re.sub(r"([\\`*_\[\]~|])", r"\\\1", text)


def changed_files(repo, number):
    page = 1
    while True:
        files = github(f"repos/{repo}/pulls/{number}/files", per_page=100, page=page)
        yield from files
        if len(files) < 100:
            break
        page += 1


def code_changes(repo, number):
    tested = False
    sources = lines = 0
    for file in changed_files(repo, number):
        path = file["filename"]
        if not SOURCE.search(path) or re.search(r"(^|/)(docs?|documentation)/", path, re.I):
            continue
        if TEST.search(path):
            tested = True
        else:
            sources += 1
            lines += file["changes"]
    return tested, sources, lines


def selected(prs):
    candidates = {}
    for item in prs:
        repo, number = reference(item)
        if repo.split("/")[0].lower() == AUTHOR or status(item) == "Closed":
            continue
        if MINOR.search(item["title"]):
            continue
        tested, sources, lines = code_changes(repo, number)
        if lines:
            candidates[repo, number] = item, tested, sources, lines

    picks = []
    seen = set()

    def priority(key):
        item, tested, sources, lines = candidates[key]
        merged = item["pull_request"]["merged_at"]
        wip = item.get("draft") or re.match(r"^\[?WIP\b", item["title"], re.I)
        # A tested fix can be small. Also favor substantial standalone implementations.
        # In the last two slots, prefer other projects within the same tier.
        return (
            tested or lines >= 50,
            len(picks) >= 3 and key[0] not in seen,
            merged or "",
            not wip,
            tested,
            sources > 1,
            item["created_at"],
            key,
        )

    while candidates and len(picks) < 5:
        key = max(candidates, key=priority)
        seen.add(key[0])
        picks.append(candidates.pop(key)[0])
    return picks


def contribution(item):
    repo, number = reference(item)
    label = PROJECTS.get(repo, repo)
    return f"- **[{label} #{number}]({item['html_url']})** · {status(item)} — {title(item)}"


def row(item):
    repo, number = reference(item)
    created = datetime.strptime(item["created_at"], "%Y-%m-%dT%H:%M:%S%z").astimezone(BEIJING)
    date = created.strftime("%b %d, %Y").replace(" ", "&nbsp;")
    return f"| {date} | [{repo}#{number}]({item['html_url']}) · {title(item)} | {status(item)} |"


def table(items, label):
    return "\n".join([
        f"## Recent {label}s",
        "",
        f"| Created | {label} | Status |",
        "| --- | --- | --- |",
        *(row(item) for item in items),
    ])


def replace_section(text, name, content):
    start = f"<!-- {name}:start -->"
    end = f"<!-- {name}:end -->"
    before, section = text.split(start)
    _, after = section.split(end)
    return before + "\n\n".join([start, content, end]) + after


def main():
    readme = Path("README.md")
    text = readme.read_text(encoding="utf-8")
    prs = recent("pr", 100)
    issues = recent("issue")
    picks = selected(prs)
    if not picks:
        raise RuntimeError("No eligible contributions, keeping the previous README")
    highlights = "\n".join(contribution(item) for item in picks)
    text = replace_section(text, "selected-contributions", highlights)
    activity = "\n\n".join([table(prs[:5], "Pull Request"), table(issues, "Issue")])
    text = replace_section(text, "recent-activity", activity)
    readme.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
