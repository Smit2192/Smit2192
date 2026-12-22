"""Generate theme-aware, daily public GitHub profile statistics.

No personal access token, private repository data, or secret values appear in
the output. Use the repository-scoped GitHub Actions token to read the GitHub
contribution calendar and owned public repository metadata.
"""
from collections import Counter
from datetime import date, timedelta, timezone, datetime
from html import escape
from pathlib import Path
import json
import os
import re
from urllib.request import Request, urlopen

LOGIN = "Smit2192"
QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    repositories(first: 100, after: $after, privacy: PUBLIC,
                 ownerAffiliations: [OWNER],
                 orderBy: {field: NAME, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      totalCount
      nodes {
        name
        isFork
        stargazerCount
        languages(first: 100, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

def query_api(after=None):
    data = json.dumps({"query": QUERY, "variables": {"login": LOGIN, "after": after}}).encode()
    req = Request(
        "https://api.github.com/graphql",
        data=data,
        headers={
            "Authorization": "Bearer " + os.environ["GH_TOKEN"],
            "Content-Type": "application/json",
            "User-Agent": "Smit2192-profile-stats",
        },
    )
    with urlopen(req, timeout=45) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise RuntimeError("GitHub returned GraphQL errors: " +
                           "; ".join(x.get("message", "unknown") for x in payload["errors"]))
    return payload["data"]["user"]

def get_public_data():
    user = query_api()
    connection = user["repositories"]
    repos = list(connection["nodes"])
    calendar = user["contributionsCollection"]["contributionCalendar"]
    while connection["pageInfo"]["hasNextPage"]:
        connection = query_api(connection["pageInfo"]["endCursor"])["repositories"]
        repos.extend(connection["nodes"])
    return repos, calendar

def metrics(repos, calendar, today):
    # Work with distinct calendar days no later than today. A current streak
    # may end yesterday, since the current day is not finished yet.
    by_day = {
        date.fromisoformat(day["date"]): day["contributionCount"]
        for week in calendar["weeks"] for day in week["contributionDays"]
        if date.fromisoformat(day["date"]) <= today
    }
    active = {d for d, count in by_day.items() if count > 0}
    longest = run = 0
    previous = None
    for d in sorted(active):
        run = run + 1 if previous and d == previous + timedelta(days=1) else 1
        longest = max(longest, run)
        previous = d
    end = today if today in active else today - timedelta(days=1)
    current = 0
    while end in active:
        current += 1
        end -= timedelta(days=1)

    lang_bytes = Counter()
    colors = {}
    for repo in repos:
        if repo["isFork"] or repo["name"].lower() == LOGIN.lower():
            continue
        for edge in repo["languages"]["edges"]:
            lang = edge["node"]["name"]
            lang_bytes[lang] += edge["size"]
            raw = edge["node"]["color"] or ""
            colors[lang] = raw if re.fullmatch(r"#[0-9A-Fa-f]{6}", raw) else "#6a9db5"
    return {
        "repos": len(repos),
        "stars": sum(r["stargazerCount"] for r in repos),
        "contributions": calendar["totalContributions"],
        "active_days": len(active),
        "current": current,
        "longest": longest,
        "languages": lang_bytes,
        "colors": colors,
    }

def render(stats, today, dark):
    if dark:
        bg, panel, border, track = "#0d1725", "#111f2f", "#30465b", "#223246"
        txt, secondary, accent, color = "#eef5ff", "#9fb7cd", "#58d5cf", "#68a9fa"
    else:
        bg, panel, border, track = "#f7fafc", "#ffffff", "#d4e0e8", "#e6eef4"
        txt, secondary, accent, color = "#132d42", "#50687d", "#087d80", "#2678c5"
    elements = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 880 324" width="880" height="324" role="img" aria-labelledby="title desc">',
        '<title id="title">GitHub profile statistics</title>',
        f'<desc id="desc">{stats["repos"]} public repositories, {stats["stars"]} stars, {stats["contributions"]} calendar contributions; {stats["active_days"]} active days, current streak {stats["current"]} days, longest streak {stats["longest"]} days.</desc>',
        f'<rect x="1" y="1" width="878" height="322" rx="16" fill="{bg}" stroke="{border}" stroke-width="2"/>',
        '<g font-family="Segoe UI, Helvetica, Arial, sans-serif">',
        f'<text x="24" y="31" font-size="20" font-weight="700" fill="{txt}">GitHub at a glance</text>',
        f'<text x="24" y="50" font-size="12" fill="{secondary}">Owned public repositories · rolling-year calendar</text>',
        f'<path d="M465 18V292" stroke="{border}"/>',
        f'<text x="489" y="31" font-size="20" font-weight="700" fill="{txt}">Language mix</text>',
        f'<text x="489" y="50" font-size="12" fill="{secondary}">Public non-fork project source by bytes</text>',
    ]
    cards = [
        ("Public repos", stats["repos"]), ("Stars earned", stats["stars"]),
        ("Contributions", stats["contributions"]), ("Active days", stats["active_days"]),
        ("Current streak", f'{stats["current"]}d'), ("Longest streak", f'{stats["longest"]}d'),
    ]
    for i, (label, val) in enumerate(cards):
        x, y = 24 + (i % 2) * 219, 68 + (i // 2) * 73
        elements.append(f'<rect x="{x}" y="{y}" width="204" height="65" rx="9" fill="{panel}" stroke="{border}"/>')
        elements.append(f'<text x="{x+12}" y="{y+20}" fill="{secondary}" font-size="12">{label}</text>')
        elements.append(f'<text x="{x+12}" y="{y+49}" fill="{accent if i in (0,2,4) else color}" font-size="25" font-weight="700">{val}</text>')

    languages = stats["languages"]
    total = sum(languages.values())
    ranked = languages.most_common(5)
    if len(languages) > 5:
        ranked.append(("Other", total - sum(v for _, v in ranked)))
    if total:
        cursor = 489
        for name, val in ranked:
            w = 365 * val / total
            bar_color = stats["colors"].get(name, secondary)
            elements.append(f'<rect x="{cursor:.2f}" y="69" width="{w:.2f}" height="12" rx="2" fill="{bar_color}"/>')
            cursor += w
        for j, (name, val) in enumerate(ranked):
            y = 102 + j * 27
            bar_color = stats["colors"].get(name, secondary)
            pct = val / total * 100
            name_display = name if len(name) <= 31 else name[:28] + "..."
            elements.extend([
                f'<circle cx="495" cy="{y-4}" r="4" fill="{bar_color}"/>',
                f'<text x="507" y="{y}" fill="{txt}" font-size="13" font-weight="600">{escape(name_display)}</text>',
                f'<text x="854" y="{y}" text-anchor="end" fill="{secondary}" font-size="13">{pct:.1f}%</text>',
            ])
    else:
        elements.append(f'<text x="489" y="97" fill="{secondary}" font-size="13">No language data available.</text>')
    elements.append(f'<text x="24" y="309" fill="{secondary}" font-size="11">Updated {today.isoformat()} UTC · GitHub API</text>')
    elements.append(f'<text x="854" y="309" fill="{secondary}" font-size="11" text-anchor="end">Language shares exclude the profile README repository.</text>')
    elements += ["</g>", "</svg>"]
    return "\n".join(elements) + "\n"

def main():
    today = datetime.now(timezone.utc).date()
    repos, calendar = get_public_data()
    stats = metrics(repos, calendar, today)
    dest = Path("dist")
    dest.mkdir(exist_ok=True)
    for dark in (False, True):
        name = "stats-dark.svg" if dark else "stats-light.svg"
        (dest / name).write_text(render(stats, today, dark), encoding="utf-8")

if __name__ == "__main__":
    main()
