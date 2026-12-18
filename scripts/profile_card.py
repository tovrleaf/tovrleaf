#!/usr/bin/env python3
"""Render the profile card SVGs (dark + light) from the GitHub GraphQL API.

Usage: GITHUB_TOKEN=... python3 scripts/profile_card.py [login]
Writes assets/card-dark.svg and assets/card-light.svg. Stdlib only.
"""
import base64
import json
import os
import sys
import urllib.request
from xml.sax.saxutils import escape

LOGIN = sys.argv[1] if len(sys.argv) > 1 else "tovrleaf"
TAGLINE = "Developer Experience · building paved roads for engineers and their agents"
KICKER_RIGHT = "DEVEX · SOK · HELSINKI"

QUERY = """
query($login: String!) {
  user(login: $login) {
    id name login createdAt avatarUrl(size: 240)
    followers { totalCount }
    repositories(ownerAffiliations: OWNER, privacy: PUBLIC, first: 100) {
      totalCount
      nodes {
        stargazerCount isFork
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    pinnedItems(first: 6, types: REPOSITORY) { nodes { ... on Repository { ...Row } } }
    recent: repositories(first: 30, ownerAffiliations: OWNER, privacy: PUBLIC,
                         orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes { ...Row }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date weekday contributionCount contributionLevel } }
      }
    }
  }
}

fragment Row on Repository {
  name url description stargazerCount pushedAt isArchived
  primaryLanguage { name color }
  latestRelease { tagName }
}
"""

THEMES = {
    "dark": dict(bg="#0d1117", border="#30363d", fg="#f0f6fc", muted="#8b949e",
                 rule="#21262d", accent="#3fb950", star="#e3b341", bar_empty="#161b22",
                 ramp=["#0e4429", "#006d32", "#26a641", "#39d353"]),
    "light": dict(bg="#ffffff", border="#d0d7de", fg="#1f2328", muted="#656d76",
                  rule="#eaeef2", accent="#1a7f37", star="#d4a017", bar_empty="#ebedf0",
                  ramp=["#9be9a8", "#40c463", "#30a14e", "#216e39"]),
}

SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,monospace"

# Font presets. "faces" are woff2 files embedded into the SVG as base64, because
# an SVG shown as a README image cannot load fonts from anywhere else.
FONT_DIR = os.environ.get("FONT_DIR", "assets/fonts")
JB = f"'JetBrains Mono',{MONO}"
SM = f"'Space Mono',{MONO}"
FONTS = {
    "system": dict(display=SANS, weight=800, spacing=-3.5, body=SANS, mono=MONO,
                   stats=SANS, stats_weight=800, stats_label=MONO, faces=[]),
    # JetBrains Mono for the header, Space Mono for the stats row
    "jetbrains-space": dict(display=JB, weight=800, spacing=0, body=JB, body_size=15, mono=JB,
                            stats=SM, stats_weight=700, stats_label=SM, faces=[
                                ("JetBrains Mono", 800, "jetbrains-mono-800.woff2"),
                                ("JetBrains Mono", 400, "jetbrains-mono-400.woff2"),
                                ("Space Mono", 700, "space-mono-700.woff2"),
                                ("Space Mono", 400, "space-mono-400.woff2"),
                            ]),
}
FONT = os.environ.get("CARD_FONT", "jetbrains-space")


STACK_ICON = os.environ.get("STACK_ICON", "assets/stack-icon.svg")


def icon_paths(path):
    """Path data from an icon SVG drawn on a 90x90 grid (inner <g> coordinates)."""
    import re
    with open(path, encoding="utf-8") as fh:
        return re.findall(r'<path[^>]*\sd="([^"]+)"', fh.read())


_FACE_SETS = {}


def font_css(font):
    """Placeholder for the @font-face block; finalize() fills it once the SVG's text is known."""
    if not font["faces"]:
        return ""
    key = f"<!--fonts:{len(_FACE_SETS)}-->"
    for k, faces in _FACE_SETS.items():
        if faces == font["faces"]:
            return k
    _FACE_SETS[key] = font["faces"]
    return key


def _font_data(filename, chars):
    """woff2 bytes for a font, subset to `chars` when fontTools is available (cuts ~90%)."""
    path = os.path.join(FONT_DIR, filename)
    try:
        import io
        from fontTools import subset
        from fontTools.ttLib import TTFont
    except ImportError:
        with open(path, "rb") as fh:
            return fh.read()
    opts = subset.Options()
    opts.flavor = "woff2"
    font = TTFont(path)
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(chars)) + " ")
    sub.subset(font)
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def finalize(svg):
    """Embed only the glyphs each SVG actually uses."""
    import html
    import re
    for key, faces in _FACE_SETS.items():
        if key not in svg:
            continue
        chars = set(html.unescape(re.sub(r"<[^>]*>", "", svg))) - {"\n"}
        rules = []
        for family, weight, filename in faces:
            data = base64.b64encode(_font_data(filename, chars)).decode()
            rules.append(f"@font-face{{font-family:'{family}';font-weight:{weight};"
                         f"src:url(data:font/woff2;base64,{data}) format('woff2');}}")
        svg = svg.replace(key, f"<style>{''.join(rules)}</style>")
    return svg


def fetch_json(token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": LOGIN}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-card"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        payload = json.load(r)
    if "errors" in payload:
        sys.exit(f"GraphQL error: {payload['errors']}")
    return payload["data"]["user"]


def fetch_avatar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "profile-card"}),
                                timeout=30) as r:
        mime = r.headers.get_content_type() or "image/png"
        return f"data:{mime};base64,{base64.b64encode(r.read()).decode()}"


def compact(n):
    if n >= 1000:
        s = f"{n / 1000:.1f}".rstrip("0").rstrip(".")
        return f"{s}K"
    return str(n)


def top_languages(u, n=4):
    sizes, colors = {}, {}
    for repo in u["repositories"]["nodes"]:
        if repo["isFork"]:
            continue
        for e in repo["languages"]["edges"]:
            name = e["node"]["name"]
            sizes[name] = sizes.get(name, 0) + e["size"]
            colors[name] = e["node"]["color"] or "#8b949e"
    total = sum(sizes.values()) or 1
    ranked = sorted(sizes.items(), key=lambda kv: kv[1], reverse=True)[:n]
    return [(name, colors[name], round(100 * size / total)) for name, size in ranked]


def star_path(cx, cy, r, color):
    """Crisp five-point star as a polygon (sharper than a font glyph)."""
    import math
    pts = []
    for k in range(10):
        rad = r if k % 2 == 0 else r * 0.42
        ang = -math.pi / 2 + k * math.pi / 5
        pts.append(f"{cx + rad * math.cos(ang):.2f},{cy + rad * math.sin(ang):.2f}")
    return f'<polygon points="{" ".join(pts)}" fill="{color}" stroke-linejoin="miter"/>'


def render(u, avatar, t, font=None):
    W, H, P = 1000, 520, 48
    font = font or FONTS[FONT]
    DISPLAY, BODY, MONO = font["display"], font["body"], font["mono"]
    STATS, STATS_LABEL, SW = font["stats"], font["stats_label"], font["stats_weight"]
    cc = u["contributionsCollection"]
    stars = sum(n["stargazerCount"] for n in u["repositories"]["nodes"])
    since = int(u["createdAt"][:4])
    full = u["name"] or u["login"]
    name = escape(full)
    first, _, rest = full.partition(" ")

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'role="img" aria-label="{name} — GitHub profile card">',
           f'<title>{name} — GitHub profile card</title>',
           font_css(font),
           f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="18" fill="{t["bg"]}" stroke="{t["border"]}"/>']

    # Kicker row
    out.append(f'<text x="{P}" y="52" font-family="{MONO}" font-size="13" letter-spacing="1.5" '
               f'fill="{t["muted"]}">~/{escape(u["login"])} <tspan class="pulse" fill="{t["accent"]}">●</tspan> '
               f'on GitHub since {since}</text>')
    out.append(f'<text x="{W-P}" y="52" text-anchor="end" font-family="{MONO}" font-size="13" '
               f'letter-spacing="1.5" fill="{t["muted"]}">{KICKER_RIGHT}</text>')
    out.append(f'<line x1="{P}" y1="72" x2="{W-P}" y2="72" stroke="{t["rule"]}"/>')

    # Name on two lines + tagline (left)
    out.append(f'<text font-family="{DISPLAY}" font-size="{font.get('name_size', 84)}" font-weight="{font['weight']}" letter-spacing="{font['spacing']}" '
               f'fill="{t["fg"]}"><tspan x="{P-4}" y="158">{escape(first)}</tspan>'
               f'<tspan x="{P-4}" y="242">{escape(rest)}</tspan>'
               f'<tspan class="blink" fill="{t["accent"]}">_</tspan></text>')
    out.append(f"<style>{CARD_MOTION}</style>")
    out.append(f'<text x="{P}" y="282" font-family="{BODY}" font-size="{font.get('body_size', 18)}" fill="{t["muted"]}">'
               f'{escape(TAGLINE)}</text>')

    # Stack line: toolbox icon + top languages, dynamic from the API
    stack = " · ".join(f"{lang} {pct}%" for lang, _, pct in top_languages(u))
    size = 22
    icon = "".join(f'<path d="{d}"/>' for d in icon_paths(STACK_ICON))
    out.append(f'<g transform="translate({P} {312 - size + 3}) scale({size / 90:.4f})" fill="{t["muted"]}" '
               f'stroke="{t["muted"]}" stroke-width="1.6" stroke-linejoin="round">{icon}</g>')
    out.append(f'<text x="{P + size + 12}" y="312" font-family="{BODY}" font-size="{font.get('body_size', 18)}" '
               f'fill="{t["muted"]}">{escape(stack)}</text>')

    # Avatar (right)
    acx, acy, ar = W - P - 92, 196, 86
    out.append(f'<defs><clipPath id="av"><circle cx="{acx}" cy="{acy}" r="{ar}"/></clipPath></defs>')
    out.append(f'<image href="{avatar}" x="{acx-ar}" y="{acy-ar}" width="{2*ar}" height="{2*ar}" '
               f'clip-path="url(#av)" preserveAspectRatio="xMidYMid slice"/>')

    # Stats row, grouped in [ brackets ]: last 12 months | all time
    rule_y = 356
    out.append(f'<line x1="{P}" y1="{rule_y}" x2="{W-P}" y2="{rule_y}" stroke="{t["rule"]}"/>')
    groups = [
        ("last 12 months", [
            (f'{cc["contributionCalendar"]["totalContributions"]:,}', "contributions", t["accent"]),
            (compact(cc["totalCommitContributions"]), "commits", None),
            (compact(cc["totalPullRequestContributions"]), "pull requests", None),
        ]),
        ("all time", [
            (compact(u["repositories"]["totalCount"]), "public repos", None),
            ("STAR", "", None),
        ]),
    ]
    col = (W - 2 * P) / sum(len(g) for _, g in groups)
    y_top, y_bot, arm, pad = rule_y + 24, rule_y + 124, 9, 22
    i = 0
    for title, items in groups:
        x0 = P + i * col
        x1 = x0 + len(items) * col - (28 if i == 0 else 0)
        stroke = f'fill="none" stroke="{t["muted"]}" stroke-width="1.5" stroke-linecap="square"'
        out.append(f'<path d="M{x0+arm:.0f} {y_top} H{x0:.0f} V{y_bot} H{x0+arm:.0f}" {stroke}/>')
        out.append(f'<path d="M{x1-arm:.0f} {y_top} H{x1:.0f} V{y_bot} H{x1-arm:.0f}" {stroke}/>')
        out.append(f'<text x="{x0+pad:.0f}" y="{y_top+18}" font-family="{STATS_LABEL}" font-size="11" '
                   f'letter-spacing="1.5" fill="{t["muted"]}">{title}</text>')
        # Centre each value + label pair within its slot inside the brackets
        slot = (x1 - x0 - 2 * pad) / len(items)
        for j, (val, lab, color) in enumerate(items):
            cx = x0 + pad + slot * (j + 0.5)
            if val == "STAR":
                num = compact(stars)
                width = 30 + len(num) * 0.6 * 38   # star + gap + monospace digits
                sx = cx - width / 2
                out.append(star_path(sx + 11, rule_y + 81, 11, t["star"]))
                out.append(f'<text x="{sx+30:.0f}" y="{rule_y+92}" font-family="{STATS}" font-size="38" '
                           f'font-weight="{SW}" letter-spacing="-1" fill="{t["fg"]}">{num}</text>')
            else:
                out.append(f'<text x="{cx:.0f}" y="{rule_y+92}" text-anchor="middle" font-family="{STATS}" '
                           f'font-size="38" font-weight="{SW}" letter-spacing="-1" '
                           f'fill="{color or t["fg"]}">{val}</text>')
                out.append(f'<text x="{cx:.0f}" y="{rule_y+113}" text-anchor="middle" '
                           f'font-family="{STATS_LABEL}" font-size="12" fill="{t["muted"]}">{escape(lab)}</text>')
            i += 1

    out.append('</svg>')
    return "\n".join(out)


# Motion is CSS inside the SVG (GitHub keeps it working in README images) and is
# switched off for visitors who ask their system for reduced motion.
NO_MOTION = "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"
CARD_MOTION = ("@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}@keyframes blink{50%{opacity:0}}"
               ".pulse{animation:pulse 2.4s ease-in-out infinite}.blink{animation:blink 1.1s step-end infinite}"
               + NO_MOTION)
GRID_MOTION = ("@keyframes in{from{opacity:0}to{opacity:1}}.c{animation:in .5s ease-out both}" + NO_MOTION)


# ---------------------------------------------------------------- repo list
REPO_ROWS = 5            # pinned repos first, then the most recently pushed
README = "README.md"
START, END = "<!-- REPOS:START -->", "<!-- REPOS:END -->"
ROW_FONT = dict(faces=[("JetBrains Mono", 800, "jetbrains-mono-800.woff2"),
                       ("JetBrains Mono", 400, "jetbrains-mono-400.woff2")])


def pick_repos(u):
    pinned = [r for r in u["pinnedItems"]["nodes"] if r]
    rows, seen = [], set()
    for repo, is_pinned in [(r, True) for r in pinned] + [(r, False) for r in u["recent"]["nodes"]]:
        if repo["name"] in seen or repo["name"] == u["login"] or repo["isArchived"]:
            continue
        seen.add(repo["name"])
        rows.append((repo, is_pinned))
    return rows[:REPO_ROWS], bool(pinned)


def clip(text, limit):
    return text if len(text) <= limit else text[: limit - 1].rstrip(" ,.;:—-") + "…"


def render_header(title, t):
    W, H = 1000, 56
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-label="{escape(title)}">',
        font_css(ROW_FONT),
        f'<text x="8" y="34" font-family="{JB}" font-size="14" letter-spacing="1.5" fill="{t["muted"]}">'
        f'{escape(title)}</text>',
        f'<line x1="{8 + len(title) * 9.9 + 18:.0f}" y1="29" x2="{W-8}" y2="29" stroke="{t["rule"]}"/>',
        '</svg>'])


def render_row(i, repo, is_pinned, t):
    W, H, X = 1000, 100, 60
    name = repo["name"]
    desc = clip(repo["description"] or "No description yet.", 72)
    lang = repo["primaryLanguage"]
    meta_x = W - 190
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'role="img" aria-label="{escape(name)} — {escape(desc)}">',
           font_css(ROW_FONT),
           f'<text x="8" y="43" font-family="{JB}" font-size="14" '
           f'fill="{t["accent"] if is_pinned else t["muted"]}">{i:02d}</text>',
           f'<text x="{X}" y="44" font-family="{JB}" font-size="26" font-weight="800" '
           f'fill="{t["fg"]}">{escape(name)}</text>']
    tx = X + len(name) * 26 * 0.6 + 14          # JetBrains Mono: 0.6em per glyph
    if is_pinned:
        out.append(f'<text x="{tx:.0f}" y="42" font-family="{JB}" font-size="12" letter-spacing="1" '
                   f'fill="{t["accent"]}">[pinned]</text>')
        tx += 8 * 12 * 0.6 + 8 + 12
    release = repo.get("latestRelease")
    if release:
        tag = clip(release["tagName"], 14)
        tw = len(tag) * 12 * 0.6 + 16
        out.append(f'<rect x="{tx:.0f}" y="27" width="{tw:.0f}" height="20" rx="10" fill="none" '
                   f'stroke="{t["border"]}"/>')
        out.append(f'<text x="{tx + 8:.0f}" y="41" font-family="{JB}" font-size="12" '
                   f'fill="{t["muted"]}">{escape(tag)}</text>')
    out.append(f'<text x="{X}" y="74" font-family="{JB}" font-size="15" fill="{t["muted"]}">'
               f'{escape(desc)}</text>')
    if lang:
        out.append(f'<circle cx="{meta_x + 6}" cy="38" r="6" fill="{lang["color"] or t["muted"]}"/>')
        out.append(f'<text x="{meta_x + 20}" y="43" font-family="{JB}" font-size="14" '
                   f'fill="{t["fg"]}">{escape(lang["name"])}</text>')
    out.append(star_path(meta_x + 6, 69, 6.5, t["star"]))
    out.append(f'<text x="{meta_x + 20}" y="74" font-family="{JB}" font-size="14" fill="{t["muted"]}">'
               f'{repo["stargazerCount"]}  ·  {repo["pushedAt"][:10]}</text>')
    out.append(f'<line x1="{X}" y1="{H-1}" x2="{W-8}" y2="{H-1}" stroke="{t["rule"]}"/>')
    out.append('</svg>')
    return "\n".join(out)


def picture(base, alt):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="{base}-dark.svg">'
            f'<img src="{base}-light.svg" alt="{escape(alt)}" width="100%"></picture>')


def write_repos(u):
    rows, has_pins = pick_repos(u)
    title = "pinned & recently pushed" if has_pins else "recently pushed"
    os.makedirs("assets/repos", exist_ok=True)
    for old in os.listdir("assets/repos"):
        os.remove(os.path.join("assets/repos", old))
    for theme, t in THEMES.items():
        with open(f"assets/repos/header-{theme}.svg", "w", encoding="utf-8") as fh:
            fh.write(finalize(render_header(title, t)))
        for i, (repo, pinned) in enumerate(rows, 1):
            with open(f"assets/repos/row-{i}-{theme}.svg", "w", encoding="utf-8") as fh:
                fh.write(finalize(render_row(i, repo, pinned, t)))

    lines = [START, "<p>", picture("assets/repos/header", title)]
    for i, (repo, _) in enumerate(rows, 1):
        alt = f'{repo["name"]} — {repo["description"] or "No description yet."}'
        lines.append(f'<a href="{repo["url"]}">{picture(f"assets/repos/row-{i}", alt)}</a>')
    lines += ["</p>", END]
    with open(README, encoding="utf-8") as fh:
        readme = fh.read()
    if START not in readme:
        sys.exit(f"{README} has no {START} ... {END} section")
    head, rest = readme.split(START, 1)
    tail = rest.split(END, 1)[1]
    with open(README, "w", encoding="utf-8") as fh:
        fh.write(head + "\n".join(lines) + tail)
    print(f"Wrote {len(rows)} repo rows and updated {README}")


# ---------------------------------------------------------------- activity grid
ACT_FONT = dict(faces=[("Space Mono", 700, "space-mono-700.woff2"),
                       ("JetBrains Mono", 400, "jetbrains-mono-400.woff2")])
LEVELS = {"FIRST_QUARTILE": 0, "SECOND_QUARTILE": 1, "THIRD_QUARTILE": 2, "FOURTH_QUARTILE": 3}


def activity_stats(days):
    active = sum(1 for d in days if d["contributionCount"])
    longest = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] else 0
        longest = max(longest, run)
    current = 0
    tail = days[:-1] if days and not days[-1]["contributionCount"] else days   # today may be still empty
    for d in reversed(tail):
        if not d["contributionCount"]:
            break
        current += 1
    busiest = max(days, key=lambda d: d["contributionCount"])
    return active, longest, current, busiest


def render_activity(u, t):
    import datetime as dt
    W, H, X = 1000, 330, 8
    weeks = u["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    active, longest, current, busiest = activity_stats(days)
    bday = dt.date.fromisoformat(busiest["date"])
    plural = lambda n, w: f"{n} {w}" + ("" if n == 1 else "s")
    stats = [(str(active), "active days", True),
             (plural(longest, "day"), "longest streak", False),
             (plural(current, "day"), "current streak", False),
             (f'{bday:%b} {bday.day} · {busiest["contributionCount"]}', "busiest day", False)]

    title = "activity · last 12 months"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'role="img" aria-label="Contribution activity, last 12 months">',
           font_css(ACT_FONT),
           f'<text x="{X}" y="34" font-family="{JB}" font-size="14" letter-spacing="1.5" fill="{t["muted"]}">'
           f'{escape(title)}</text>',
           f'<line x1="{X + len(title) * 9.9 + 18:.0f}" y1="29" x2="{W-8}" y2="29" stroke="{t["rule"]}"/>']

    col = (W - 2 * X) / len(stats)
    for i, (val, lab, hi) in enumerate(stats):
        x = X + i * col
        out.append(f'<text x="{x:.0f}" y="98" font-family="{SM}" font-size="32" font-weight="700" '
                   f'letter-spacing="-1" fill="{t["accent"] if hi else t["fg"]}">{escape(val)}</text>')
        out.append(f'<text x="{x:.0f}" y="122" font-family="{JB}" font-size="12" letter-spacing="1" '
                   f'fill="{t["muted"]}">{lab}</text>')

    top, gap = 152, 3.5
    step = (W - 2 * X + gap) / len(weeks)
    cell = step - gap
    for wi, w in enumerate(weeks):
        for d in w["contributionDays"]:
            lvl = LEVELS.get(d["contributionLevel"])
            color = t["bar_empty"] if lvl is None else t["ramp"][lvl]
            out.append(f'<rect class="c" style="animation-delay:{wi * 28}ms" '
                       f'x="{X + wi * step:.1f}" y="{top + d["weekday"] * step:.1f}" width="{cell:.1f}" '
                       f'height="{cell:.1f}" rx="3" fill="{color}"/>')
    ly = top + 7 * step + 22
    out.append(f'<text x="{X}" y="{ly:.0f}" font-family="{JB}" font-size="12" fill="{t["muted"]}">12 months ago</text>')
    out.append(f'<text x="{W-8}" y="{ly:.0f}" text-anchor="end" font-family="{JB}" font-size="12" '
               f'fill="{t["muted"]}">today</text>')
    out.append(f"<style>{GRID_MOTION}</style>")
    out.append('</svg>')
    return "\n".join(out)


# ---------------------------------------------------------------- coding habits
HABITS_TZ = "Europe/Helsinki"
HISTORY = """
query($owner: String!, $name: String!, $id: ID!, $since: GitTimestamp!, $after: String) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef { target { ... on Commit {
      history(first: 100, after: $after, since: $since, author: {id: $id}) {
        pageInfo { hasNextPage endCursor } nodes { authoredDate }
      } } } }
  }
}
"""


def gql(token, query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-card"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        payload = json.load(r)
    if "errors" in payload:
        sys.exit(f"GraphQL error: {payload['errors']}")
    return payload["data"]


def commit_times(token, u):
    """Authored times of your commits on default branches of your public repos, last 12 months."""
    import datetime as dt
    from zoneinfo import ZoneInfo
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).isoformat()
    tz, times = ZoneInfo(HABITS_TZ), []
    for repo in u["recent"]["nodes"]:
        if repo["pushedAt"] < since:
            break
        after = None
        while True:
            data = gql(token, HISTORY, {"owner": u["login"], "name": repo["name"], "id": u["id"],
                                        "since": since, "after": after})
            ref = data["repository"]["defaultBranchRef"]
            if not ref:
                break
            history = ref["target"]["history"]
            times += [dt.datetime.fromisoformat(n["authoredDate"].replace("Z", "+00:00")).astimezone(tz)
                      for n in history["nodes"]]
            if not history["pageInfo"]["hasNextPage"]:
                break
            after = history["pageInfo"]["endCursor"]
    return times


def render_habits(times, t):
    from collections import Counter
    W, H, X = 1000, 300, 8
    hours = Counter(x.hour for x in times)
    days = Counter(x.weekday() for x in times)
    n = len(times) or 1
    peak_h = max(range(24), key=lambda h: hours[h])
    peak_d = max(range(7), key=lambda w: days[w])
    late = sum(hours[h] for h in (20, 21, 22, 23, 0, 1, 2, 3, 4)) / n
    weekend = (days[5] + days[6]) / n
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    stats = [(f"{names[peak_d]}s", "busiest weekday", True),
             (f"{peak_h:02d}–{(peak_h + 1) % 24:02d}", "peak hour", False),
             (f"{late:.0%}", "after 20:00", False),
             (f"{weekend:.0%}", "on weekends", False)]
    title = f"habits · {len(times):,} public commits · Helsinki time"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'role="img" aria-label="Coding habits by hour of day">',
           font_css(ACT_FONT),
           f'<text x="{X}" y="34" font-family="{JB}" font-size="14" letter-spacing="1.5" fill="{t["muted"]}">'
           f'{escape(title)}</text>',
           f'<line x1="{X + len(title) * 9.9 + 18:.0f}" y1="29" x2="{W-8}" y2="29" stroke="{t["rule"]}"/>']
    col = (W - 2 * X) / len(stats)
    for i, (val, lab, hi) in enumerate(stats):
        x = X + i * col
        out.append(f'<text x="{x:.0f}" y="98" font-family="{SM}" font-size="32" font-weight="700" '
                   f'letter-spacing="-1" fill="{t["accent"] if hi else t["fg"]}">{escape(val)}</text>')
        out.append(f'<text x="{x:.0f}" y="122" font-family="{JB}" font-size="12" letter-spacing="1" '
                   f'fill="{t["muted"]}">{lab}</text>')
    top, bottom, gap = 160, 250, 6
    step = (W - 2 * X + gap) / 24
    peak = max(hours.values(), default=0) or 1
    for h in range(24):
        ratio = hours[h] / peak
        height = max(3, ratio * (bottom - top))
        color = t["bar_empty"] if not hours[h] else t["ramp"][min(3, int(ratio * 4))]
        out.append(f'<rect x="{X + h * step:.1f}" y="{bottom - height:.1f}" width="{step - gap:.1f}" '
                   f'height="{height:.1f}" rx="3" fill="{color}"/>')
    for h in (0, 6, 12, 18):
        out.append(f'<text x="{X + h * step:.0f}" y="{bottom + 22}" font-family="{JB}" font-size="12" '
                   f'fill="{t["muted"]}">{h:02d}</text>')
    out.append(f'<text x="{W-8}" y="{bottom + 22}" text-anchor="end" font-family="{JB}" font-size="12" '
               f'fill="{t["muted"]}">23</text>')
    out.append('</svg>')
    return "\n".join(out)


def main():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Set GITHUB_TOKEN")
    u = fetch_json(token)
    avatar = fetch_avatar(u["avatarUrl"])
    os.makedirs("assets", exist_ok=True)
    for theme, t in THEMES.items():
        with open(f"assets/card-{theme}.svg", "w", encoding="utf-8") as f:
            f.write(finalize(render(u, avatar, t)))
    print("Wrote assets/card-dark.svg, assets/card-light.svg")
    for theme, t in THEMES.items():
        with open(f"assets/activity-{theme}.svg", "w", encoding="utf-8") as fh:
            fh.write(finalize(render_activity(u, t)))
    print("Wrote assets/activity-dark.svg, assets/activity-light.svg")
    times = commit_times(token, u)
    for theme, t in THEMES.items():
        with open(f"assets/habits-{theme}.svg", "w", encoding="utf-8") as fh:
            fh.write(finalize(render_habits(times, t)))
    print(f"Wrote assets/habits-dark.svg, assets/habits-light.svg ({len(times)} commits)")
    write_repos(u)


if __name__ == "__main__":
    main()
