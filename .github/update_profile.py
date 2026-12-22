"""Refresh the public activity tables in the GitHub profile README."""

import html
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BEIJING = timezone(timedelta(hours=8))
START = "<!-- recent-activity:start -->"
END = "<!-- recent-activity:end -->"


def recent(kind):
    query = urlencode({
        "q": f"author:2024b9 is:public is:{kind}",
        "sort": "created",
        "order": "desc",
        "per_page": 5,
    })
    request = Request(f"https://api.github.com/search/issues?{query}")
    if os.getenv("GH_TOKEN"):
        request.add_header("Authorization", "Bearer " + os.environ["GH_TOKEN"])
    with urlopen(request, timeout=30) as response:
        result = json.load(response)
    if result["incomplete_results"]:
        raise RuntimeError(f"Incomplete {kind} search, keeping the previous README")
    return result["items"]


def row(item):
    url = item["html_url"]
    repo, number = re.fullmatch(
        r"https://github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/(\d+)", url
    ).groups()
    created = datetime.strptime(item["created_at"], "%Y-%m-%dT%H:%M:%S%z").astimezone(BEIJING)
    date = created.strftime("%b %d, %Y").replace(" ", "&nbsp;")
    merged = item.get("pull_request", {}).get("merged_at")
    state = "Merged" if merged else item["state"].capitalize()
    title = html.escape(" ".join(item["title"].split()), quote=False)
    title = re.sub(r"([\\`*_\[\]~|])", r"\\\1", title)
    return f"| {date} | [{repo}#{number}]({url}) · {title} | {state} |"


def table(kind, label):
    return "\n".join([
        f"## Recent {label}s",
        "",
        f"| Created | {label} | Status |",
        "| --- | --- | --- |",
        *(row(item) for item in recent(kind)),
    ])


def main():
    readme = Path("README.md")
    before, section = readme.read_text(encoding="utf-8").split(START)
    _, after = section.split(END)
    activity = "\n\n".join([START, table("pr", "Pull Request"), table("issue", "Issue"), END])
    readme.write_text(before + activity + after, encoding="utf-8")


if __name__ == "__main__":
    main()
