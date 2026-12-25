"""Paint the last 26 weeks of GitHub activity as brush dabs.

Writes activity-light.svg and activity-dark.svg. Standard library only.

    GH_TOKEN=... python3 scripts/activity.py STomoya dist
"""

import json
import math
import os
import random
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

WEEKS = 26
TOP_LANGUAGES = 5
IGNORED_LANGUAGES = {"Jupyter Notebook"}
FONT = (
    "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
)

THEMES = {
    'light': {
        'text': '#1f2328', 'muted': '#59636e', 'empty': '#d8dce6', 'bar': '#d9803f',
        'levels': ['#a9b7dc', '#7388c4', '#43589c', '#212c52'],
    },
    'dark': {
        'text': '#f0f6fc', 'muted': '#9198a1', 'empty': '#2b3240', 'bar': '#e08c4c',
        'levels': ['#33447a', '#5068b0', '#8399d8', '#d3ddfb'],
    },
}  # fmt: skip
LEVELS = [
    "NONE",
    "FIRST_QUARTILE",
    "SECOND_QUARTILE",
    "THIRD_QUARTILE",
    "FOURTH_QUARTILE",
]

QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { date weekday contributionCount contributionLevel } }
      }
    }
    repositories(first: 100, after: $after, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      nodes { languages(first: 20) { edges { size node { name } } } }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""


def request(token: str, variables: dict) -> dict:
    url = os.environ.get("GITHUB_GRAPHQL_URL", "https://api.github.com/graphql")
    req = urllib.request.Request(
        url,
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "profile-readme",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]["user"]


def fetch(login: str, token: str) -> tuple[list, Counter]:
    """Return the most recent weeks, and bytes per language over public non-fork repositories."""
    languages: Counter = Counter()
    weeks, after = [], None
    while True:
        user = request(token, {"login": login, "after": after})
        weeks = (
            weeks
            or user["contributionsCollection"]["contributionCalendar"]["weeks"][-WEEKS:]
        )
        for repo in user["repositories"]["nodes"]:
            for edge in repo["languages"]["edges"]:
                if edge["node"]["name"] not in IGNORED_LANGUAGES:
                    languages[edge["node"]["name"]] += edge["size"]
        page = user["repositories"]["pageInfo"]
        if not page["hasNextPage"]:
            return weeks, languages
        after = page["endCursor"]


def stroke(
    seed: str,
    x: float,
    y: float,
    length: float,
    width: float,
    color: str,
    slope: float = 0.0,
) -> str:
    """Draw one horizontal brush stroke centred on y as a bundle of bristles with ragged ends."""
    rng = random.Random(seed)
    n = max(4, round(width / 2))
    ragged = min(length * 0.22, 5)
    d = []
    for i in range(n):
        dy = ((i + 0.5) / n - 0.5) * width
        edge = abs(dy) / width  # outer bristles lift off the paper sooner
        x0 = x + rng.uniform(0, ragged) * (0.4 + edge)
        x1 = x + length - rng.uniform(0, ragged) * (0.4 + 2 * edge)
        bow = rng.uniform(-0.6, 0.6)
        y0, y1 = y + dy + slope * length / 2, y + dy - slope * length / 2
        d.append(
            f"M{x0:.1f} {y0:.1f}Q{(x0 + x1) / 2:.1f} {(y0 + y1) / 2 + bow:.1f} {max(x1, x0 + 0.8):.1f} {y1:.1f}"
        )
    return f'<path stroke="{color}" stroke-width="{width / n * 1.25:.1f}" d="{"".join(d)}"/>'


def text(x: float, y: float, value: str, size: int, color: str, extra: str = "") -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" {extra}>{escape(value)}</text>'


def render(weeks: list, languages: Counter, theme: dict) -> str:
    cell, top, gutter = 21, 62, 612
    days = [day for week in weeks for day in week["contributionDays"]]
    total = sum(day["contributionCount"] for day in days)
    out = [
        text(0, 20, f"{total:,} contributions", 20, theme["text"], 'font-weight="600"'),
        text(0, 42, f"in the last {len(weeks)} weeks", 15, theme["muted"]),
        text(gutter, 20, "Languages", 20, theme["text"], 'font-weight="600"'),
        text(gutter, 42, "by size, public repositories", 15, theme["muted"]),
    ]

    for w, week in enumerate(weeks):
        for day in week["contributionDays"]:
            x, y = w * cell, top + day["weekday"] * cell + cell / 2
            level = LEVELS.index(day["contributionLevel"])
            label = f"<title>{day['date']}: {day['contributionCount']}</title>"
            if level == 0:
                mark = f'<circle cx="{x + cell / 2}" cy="{y}" r="1.8" fill="{theme["empty"]}"/>'
            else:
                length, width = (10, 13, 16.5, 20)[level - 1], (6, 9, 12, 15)[level - 1]
                slope = random.Random(day["date"]).uniform(-0.05, 0.22)
                mark = stroke(
                    day["date"],
                    x + (cell - length) / 2,
                    y,
                    length,
                    width,
                    theme["levels"][level - 1],
                    slope,
                )
            out.append(f"<g>{label}{mark}</g>")

    # Label a month at its first week, unless the next month starts too close to fit.
    months = [date.fromisoformat(week["contributionDays"][0]["date"]) for week in weeks]
    starts = [
        w for w, d in enumerate(months) if w == 0 or d.month != months[w - 1].month
    ]
    for w, following in zip(starts, [*starts[1:], len(weeks)]):
        if following - w >= 2:
            out.append(
                text(
                    w * cell + 3,
                    top + 7 * cell + 20,
                    months[w].strftime("%b"),
                    14,
                    theme["muted"],
                )
            )

    size = sum(languages.values()) or 1
    top_languages = languages.most_common(TOP_LANGUAGES)
    longest = max((n for _, n in top_languages), default=1)
    for i, (name, n) in enumerate(top_languages):
        y = top + 13 + i * 33
        share = 100 * n / size
        percent = "<1%" if share < 1 else f"{share:.0f}%"
        out.append(text(gutter, y + 5, name, 15, theme["text"]))
        out.append(
            stroke(name, gutter + 86, y, max(3, 96 * n / longest), 13, theme["bar"])
        )
        out.append(text(840, y + 5, percent, 15, theme["muted"], 'text-anchor="end"'))

    summary = ", ".join(f"{name} {100 * n / size:.0f}%" for name, n in top_languages)
    height = math.ceil(top + 7 * cell + 28)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 {height}" width="840" height="{height}" role="img" '
        f'aria-label="{total} contributions in the last {len(weeks)} weeks. Languages: {escape(summary)}." '
        f'font-family="{FONT}" fill="none">{"".join(out)}</svg>\n'
    )


def main() -> None:
    login, out = sys.argv[1], Path(sys.argv[2])
    tokens = [
        t for t in (os.environ.get("METRICS_TOKEN"), os.environ.get("GH_TOKEN")) if t
    ]
    if not tokens:
        sys.exit("Set GH_TOKEN (or METRICS_TOKEN).")
    for i, token in enumerate(tokens):
        try:
            weeks, languages = fetch(login, token)
            break
        except urllib.error.HTTPError as error:
            # An expired personal token should not break the page: fall back to the workflow token.
            if error.code != 401 or i == len(tokens) - 1:
                raise
            print(
                "::warning::METRICS_TOKEN was rejected. Falling back to the workflow token."
            )
    out.mkdir(parents=True, exist_ok=True)
    for name, theme in THEMES.items():
        (out / f"activity-{name}.svg").write_text(
            render(weeks, languages, theme), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
