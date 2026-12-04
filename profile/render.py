"""Build the GitHub profile SVGs using vendored fonts and Simple Icons paths."""

import argparse
import base64
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from html import escape
from html.parser import HTMLParser
from io import BytesIO
import json
import math
import os
from pathlib import Path
import random
import re
import sys
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent
STATIC = os.getenv("STATIC") == "1"
BG, BORDER, INK, MUTED = "#0F1012", "#26292A", "#F3EEE6", "#A29C94"
ORANGE, BUTTER, SAGE, BLUSH = "#FF8A3D", "#FFD45C", "#8FD694", "#FF9EB1"
ACCENTS = (ORANGE, BLUSH, SAGE, BUTTER)
HEAT = ("#1C1E22", "#2E4429", "#4C7A38", SAGE, BUTTER, ORANGE)
FACES = {
    "regular": "bricolage-grotesque-{}-500-normal",
    "bold": "bricolage-grotesque-{}-700-normal",
    "display": "bricolage-grotesque-{}-800-normal",
    "mono": "fragment-mono-{}-400-normal",
}
ICONS = json.loads((ROOT / "icons.json").read_text())
TOOLS = (
    ("typescript", "javascript", "python", "go", "rust", "kotlin", "swift",
     "cplusplus", "html5", "css", "gnubash", "dotnet"),
    ("react", "nextdotjs", "vuedotjs", "svelte", "nodedotjs", "fastapi",
     "django", "tailwindcss", "vite", "express", "graphql", "prisma"),
    ("postgresql", "sqlite", "redis", "mongodb", "docker", "kubernetes",
     "git", "githubactions", "linux", "terraform", "vercel", "figma"),
)


def esc(value):
    return escape(str(value), quote=True)


def number(value):
    return f"{value:,}"


def compact(value):
    for factor, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "k")):
        if value >= factor:
            return f"{value / factor:.1f}".removesuffix(".0") + suffix
    return str(value)


def short_date(day):
    return f"{day:%b} {day.day}, {day.year}"


def date_span(days):
    if not days:
        return "No active days in this window"
    return f"{short_date(days[0])} – {short_date(days[-1])}"


def encode(data):
    return base64.b64encode(data).decode("ascii")


@lru_cache(maxsize=None)
def font_data(face, script):
    path = ROOT / "fonts" / (FACES[face].format(script) + ".woff")
    with TTFont(path) as font:
        return path, font.getBestCmap(), font["hmtx"].metrics, font["head"].unitsPerEm


def font_for(face, char):
    for script in ("latin", "latin-ext"):
        path, cmap, metrics, units = font_data(face, script)
        if ord(char) in cmap:
            return path, metrics[cmap[ord(char)]][0] / units
    raise ValueError(f"Character {char!r} (U+{ord(char):04X}) is outside the vendored font coverage")


def width(value, face, size):
    return sum(font_for(face, char)[1] for char in value) * size


def wrap(value, face, size, available):
    lines = []
    line = ""
    for word in value.split():
        candidate = f"{line} {word}".strip()
        if line and width(candidate, face, size) > available:
            lines.append(line)
            line = word
        else:
            line = candidate
        while width(line, face, size) > available:
            end = 1
            while end < len(line) and width(line[:end + 1], face, size) <= available:
                end += 1
            lines.append(line[:end])
            line = line[end:]
    return lines + ([line] if line else [])


@lru_cache(maxsize=180)
def woff(path, chars):
    options = subset.Options()
    options.layout_features = []
    options.recalc_timestamp = False
    with TTFont(path, recalcTimestamp=False) as font:
        sub = subset.Subsetter(options=options)
        sub.populate(unicodes=chars)
        sub.subset(font)
        font.flavor = "woff"
        stream = BytesIO()
        font.save(stream)
    return encode(stream.getvalue())


BASE_CSS = """
text{font-kerning:none;font-variant-ligatures:none}
.still{display:none}
@media (prefers-reduced-motion:reduce){
  *{animation:none!important}
  .moving{display:none!important}
  .still{display:inline!important}
}
"""


class Card:
    def __init__(self, name, title, description, w, h):
        self.name, self.title, self.description = name, title, description
        self.w, self.h = w, h
        self.body, self.defs, self.css = [], [], []
        self.chars = defaultdict(set)
        self.icons = set()

    def add(self, markup):
        self.body.append(markup)

    def text(self, x, y, value, size=18, face="regular", fill=INK, anchor="start", limit=None):
        value = str(value)
        if limit and value:
            size = min(size, limit / width(value, face, 1))
        self.chars[face].update(value)
        return (f'<text x="{x}" y="{y}" font-family="{face},sans-serif" font-size="{size:.2f}" '
                f'fill="{fill}" text-anchor="{anchor}" xml:space="preserve">{esc(value)}</text>')

    def icon(self, slug, x, y, size, color=None):
        icon = ICONS.get(slug)
        if not icon:
            return ""
        if slug not in self.icons:
            self.icons.add(slug)
            self.defs.append(f'<path id="icon-{slug}" d="{esc(icon["path"])}"/>')
        if color is None:
            rgb = [int(icon["hex"][index:index + 2], 16) for index in (0, 2, 4)]
            luminance = .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2]
            factor = min(1, 135 / max(luminance, 1))
            color = "#" + "".join(f"{int(channel * factor):02x}" for channel in rgb)
        return (f'<use href="#icon-{slug}" fill="{color}" '
                f'transform="translate({x:.2f} {y:.2f}) scale({size / 24:.4f})"/>')

    def section(self, title, note="", label=""):
        if label:
            self.add(self.text(40, 43, label, 13, "mono", ORANGE))
            top = 92
        else:
            top = 65
        self.add(self.text(40, top, title, 44, "display"))
        if note:
            self.add(self.text(42, top + 31, note, 17, "regular", MUTED, limit=self.w-84))

    def badge(self, label, y=29):
        measured = width(label, "mono", 11) + 22
        x = self.w - 36 - measured
        self.add(rect(x, y, measured, 23, "#202225", 11, BORDER))
        self.add(self.text(x + measured / 2, y+16, label, 11, "mono", MUTED, "middle"))

    def motion(self, moving, still):
        if STATIC:
            return still
        return f'<g class="moving">{moving}</g><g class="still">{still}</g>'

    def render(self):
        styles = []
        for face, chars in self.chars.items():
            by_font = defaultdict(set)
            for char in chars:
                path, _ = font_for(face, char)
                by_font[path].add(ord(char))
            for path, codes in sorted(by_font.items()):
                codes = tuple(sorted(codes))
                ranges = ",".join(f"U+{code:X}" for code in codes)
                styles.append(f'@font-face{{font-family:{face};src:url(data:font/woff;base64,'
                              f'{woff(path, codes)}) format("woff");unicode-range:{ranges}}}')
        css = "".join(styles) + BASE_CSS + ("" if STATIC else "\n".join(self.css))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" aria-labelledby="title desc">\n'
                f'<title id="title">{esc(self.title)}</title><desc id="desc">{esc(self.description)}</desc>\n'
                f'<style>{esc(css)}</style>\n<defs>{"".join(self.defs)}</defs>\n'
                f'{rect(.5, .5, self.w-1, self.h-1, BG, 18, BORDER)}\n'
                + "\n".join(self.body) + "\n</svg>\n")


def rect(x, y, w, h, fill, radius=0, stroke=None, extra=""):
    outline = f' stroke="{stroke}"' if stroke else ""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
            f'fill="{fill}"{outline}{extra}/>')


def circle(x, y, radius, fill, extra=""):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}"{extra}/>'


def line(x1, y1, x2, y2, stroke, size=1, extra=""):
    return (f'<path d="M{x1} {y1}L{x2} {y2}" fill="none" stroke="{stroke}" '
            f'stroke-width="{size}"{extra}/>')


def poly(points, fill, extra=""):
    coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
    return f'<polygon points="{coords}" fill="{fill}"{extra}/>'


def group(content, **attrs):
    attributes = " ".join(f'{key.replace("_", "-")}="{esc(value)}"' for key, value in attrs.items())
    return f"<g {attributes}>{content}</g>"


def point(x, y, rx, ry, theta):
    return x + rx * math.cos(theta), y + ry * math.sin(theta)


def svg_image(image, x, y, size):
    data = BytesIO()
    image.save(data, format="JPEG", quality=91, optimize=True)
    return (f'<image x="{x}" y="{y}" width="{size}" height="{size}" '
            f'href="data:image/jpeg;base64,{encode(data.getvalue())}"/>')


def gradient(id_, stops, *, radial=False, attrs=""):
    tag = "radialGradient" if radial else "linearGradient"
    return (f'<{tag} id="{id_}" {attrs}>'
            + "".join(f'<stop offset="{offset}" stop-color="{color}" stop-opacity="{opacity}"/>'
                      for offset, color, opacity in stops)
            + f'</{tag}>')


def solid_gradient(id_, colors, attrs='x2="1" y2="1"'):
    return gradient(id_, [(i / (len(colors) - 1), color, 1) for i, color in enumerate(colors)], attrs=attrs)


def svg_animate(attribute, values, seconds, times, transform=None):
    tag = "animateTransform" if transform else "animate"
    kind = f' type="{transform}"' if transform else ""
    return (f'<{tag} attributeName="{attribute}"{kind} values="{";".join(values)}" '
            f'keyTimes="{";".join(times)}" dur="{seconds}s" repeatCount="indefinite"/>')


def heat_level(count):
    return sum(count >= threshold for threshold in (1, 3, 6, 10, 16))


def request(url, *, token=None, payload=None):
    headers = {"User-Agent": "profile-cards-render/1.0", "Accept": "*/*"}
    if token:
        headers.update(Authorization=f"Bearer {token}", **{"Content-Type": "application/json"})
    body = json.dumps(payload).encode() if payload else None
    with urlopen(Request(url, data=body, headers=headers), timeout=20) as response:
        return response.read(8 * 1024 * 1024 + 1)


def github(token, query, **variables):
    response = json.loads(request("https://api.github.com/graphql", token=token,
                                  payload={"query": query, "variables": variables}))
    if response.get("errors"):
        raise ValueError("; ".join(error["message"] for error in response["errors"]))
    return response["data"]["user"]


PROFILE_QUERY = """
query Profile($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    databaseId createdAt
    followers { totalCount }
    repositoriesContributedTo(contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, PULL_REQUEST_REVIEW]) {
      totalCount
    }
    pullRequests { totalCount }
    issues { totalCount }
    repositories(ownerAffiliations: OWNER, first: 1) { totalCount }
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
    }
  }
}
"""
REPO_QUERY = """
query Repositories($login: String!, $after: String) {
  user(login: $login) {
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 25, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        languages(first: 100, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""
STARS_QUERY = """
query Stars($login: String!, $after: String) {
  user(login: $login) {
    repositories(ownerAffiliations: OWNER, isFork: true, privacy: PUBLIC, first: 100, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes { stargazerCount }
    }
  }
}
"""


def repo_pages(token, query, username):
    cursor = None
    while True:
        connection = github(token, query, login=username, after=cursor)["repositories"]
        yield from connection["nodes"]
        page = connection["pageInfo"]
        if not page["hasNextPage"]:
            return
        cursor = page["endCursor"]


def get_profile(username, token, end):
    start = end - timedelta(days=364)
    user = github(token, PROFILE_QUERY, login=username,
                  **{"from": f"{start}T00:00:00Z", "to": f"{end}T23:59:59Z"})
    contributions = user["contributionsCollection"]
    calendar = contributions["contributionCalendar"]
    days = {date.fromisoformat(day["date"]): day["contributionCount"]
            for week in calendar["weeks"] for day in week["contributionDays"]}
    languages, stars = Counter(), 0
    for repo in repo_pages(token, REPO_QUERY, username):
        stars += repo["stargazerCount"]
        for edge in repo["languages"]["edges"]:
            languages[edge["node"]["name"]] += edge["size"]
    stars += sum(repo["stargazerCount"] for repo in repo_pages(token, STARS_QUERY, username))
    created = date.fromisoformat(user["createdAt"][:10])
    years = end.year - created.year - ((end.month, end.day) < (created.month, created.day))
    return {
        "source": "GitHub data", "end": end, "days": days, "start": start,
        "total": calendar["totalContributions"], "commits": contributions["totalCommitContributions"],
        "prs": user["pullRequests"]["totalCount"], "issues": user["issues"]["totalCount"],
        "followers": user["followers"]["totalCount"], "stars": stars, "years": years,
        "repos": user["repositories"]["totalCount"], "contributed": user["repositoriesContributedTo"]["totalCount"],
        "languages": languages, "database_id": user["databaseId"],
    }


def sample_profile(end=date(2026, 12, 4)):
    start = end - timedelta(days=364)
    rng = random.Random(1703)
    days = {}
    for index in range(365):
        day = start + timedelta(days=index)
        active = .72 if day.weekday() < 5 else .40
        rhythm = .15 * math.sin(index / 13)
        days[day] = min(28, round(rng.gammavariate(1.8, 3.4))) if rng.random() < active + rhythm else 0
    days[end - timedelta(days=17)] = 31
    for index, count in enumerate((4, 7, 6, 3, 9)):
        days[end - timedelta(days=index)] = count
    return {
        "source": "Sample GitHub data", "end": end, "start": start, "days": days,
        "total": sum(days.values()), "commits": 926, "prs": 187, "issues": 64,
        "followers": 128, "stars": 486, "years": 5, "repos": 42, "contributed": 31,
        "languages": Counter({"TypeScript": 382, "Python": 242, "Go": 170,
                              "JavaScript": 104, "CSS": 68, "Shell": 34}),
    }


ACHIEVEMENT_NAMES = {
    "pull-shark": "Pull Shark", "pair-extraordinaire": "Pair Extraordinaire",
    "yolo": "YOLO", "quickdraw": "Quickdraw", "galaxy-brain": "Galaxy Brain",
    "starstruck": "Starstruck", "public-sponsor": "Public Sponsor",
    "arctic-code-vault-contributor": "Arctic Code Vault", "mars-2020-contributor": "Mars 2020",
    "heart-on-your-sleeve": "Heart on Your Sleeve", "open-sourcerer": "Open Sourcerer",
    "finishing-touch": "Finishing Touch",
}


class AchievementParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = {}
        self.current = None
        self.profile_page = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("property") == "og:type" and values.get("content") == "profile":
            self.profile_page = True
        if tag == "a" and "achievement=" in values.get("href", ""):
            self.current = re.search(r"achievement=([\w-]+)", values["href"])
            self.current = self.current[1] if self.current else None
        if tag == "img":
            match = re.search(r"/achievements/([\w-]+)/", values.get("src", ""))
            alt = values.get("alt", "")
            name = re.match(r"^(.*?)\s+Achievement", alt, re.I)
            if match and (match[1] in ACHIEVEMENT_NAMES or name):
                self.current = match[1]
                tier = re.search(r"(?:bronze|silver|gold)", values["src"], re.I)
                level = {"bronze": 2, "silver": 3, "gold": 4}.get(tier[0].lower(), 1) if tier else 1
                old_name, old_level = self.items.get(self.current, (None, 1))
                title = name[1] if name else old_name or ACHIEVEMENT_NAMES[self.current]
                self.items[self.current] = (title, max(level, old_level))

    def handle_data(self, data):
        tier = re.fullmatch(r"[x×]\s*(\d+)", data.strip(), re.I)
        if self.current and tier:
            name, existing = self.items.get(self.current, (ACHIEVEMENT_NAMES.get(self.current, self.current), 1))
            self.items[self.current] = (name, max(existing, int(tier[1])))

    def handle_endtag(self, tag):
        if tag == "a":
            self.current = None


SAMPLE_BADGES = [
    ("pull-shark", "Pull Shark", 3), ("starstruck", "Starstruck", 2), ("yolo", "YOLO", 1),
    ("quickdraw", "Quickdraw", 1), ("pair-extraordinaire", "Pair Extraordinaire", 2),
    ("galaxy-brain", "Galaxy Brain", 1),
]


def achievements(username, sample):
    if sample:
        return SAMPLE_BADGES, "Sample achievements"
    try:
        html = request(f"https://github.com/{quote(username)}?tab=achievements").decode()
        parser = AchievementParser()
        parser.feed(html)
        if not parser.items and not parser.profile_page:
            raise ValueError("achievement page unavailable")
        return [(slug, name, tier) for slug, (name, tier) in parser.items.items()], "GitHub achievements"
    except (OSError, ValueError) as error:
        print(f"Using sample achievements: {error}", file=sys.stderr)
        return SAMPLE_BADGES, "Sample achievements"


def avatar(data, username, sample):
    if not sample:
        database_id = data.get("database_id")
        try:
            if not database_id:
                public = json.loads(request(f"https://api.github.com/users/{quote(username)}"))
                database_id = public["id"]
            key = f"u/{database_id}"
            raw = request(f"https://avatars.githubusercontent.com/{key}?s=512")
            with Image.open(BytesIO(raw)) as image:
                return ImageOps.fit(image.convert("RGB"), (384, 384)), ""
        except (OSError, ValueError, KeyError) as error:
            print(f"Using sample avatar: {error}", file=sys.stderr)
    image = Image.new("RGB", (384, 384))
    pixels = image.load()
    for y in range(384):
        for x in range(384):
            glow = max(0, 1 - math.hypot(x - 250, y - 85) / 300)
            pixels[x, y] = (round(62 + 134 * glow), round(75 + 57 * glow), round(53 + 19 * glow))
    draw = ImageDraw.Draw(image)
    draw.ellipse((25, 239, 356, 505), fill="#F5B770")
    draw.ellipse((74, 194, 316, 431), fill="#181C1B")
    draw.rounded_rectangle((151, 185, 233, 281), 35, fill="#9B583B")
    draw.ellipse((112, 64, 272, 244), fill="#BB7850")
    draw.ellipse((98, 58, 280, 150), fill="#292827")
    draw.pieslice((96, 49, 282, 176), 180, 360, fill="#242323")
    draw.rounded_rectangle((125, 136, 187, 164), 9, outline="#271F1B", width=6)
    draw.rounded_rectangle((198, 136, 260, 164), 9, outline="#271F1B", width=6)
    draw.line((186, 145, 199, 145), fill="#271F1B", width=5)
    draw.arc((170, 170, 216, 209), 14, 161, fill="#713D2D", width=3)
    return image, "Sample avatar"


def typewriter(card, x, y, values, size, seconds, limit, color=ORANGE):
    face = "mono"
    size = min(size, (limit - 17) / max(width(value, face, 1) for value in values))
    step = width("M", face, size)
    full = card.text(x, y, values[0], size, face, color)
    full += rect(x + width(values[0], face, size) + 4, y - size * .8,
                 size * .43, size, color, 1)
    if STATIC:
        return full
    card.css.append("""
      @keyframes caret-blink{0%,47%,100%{opacity:1}48%,83%{opacity:0}}
      .caret{animation:caret-blink .92s infinite}
    """)
    patterns = []
    for index, value in enumerate(values):
        duration = 100 / len(values)
        start = index * duration
        end = start + duration
        max_width = len(value) * step
        patterns.append(
            f'@keyframes role-{index}{{0%,{end:.3f}%,100%{{opacity:0}}'
            f'{start + .1:.3f}%,{end - .1:.3f}%{{opacity:1}}}}'
            f'@keyframes typing-{index}{{0%,{start:.3f}%{{transform:translateX(0)}}'
            f'{start + .45 * duration:.3f}%,{start + .79 * duration:.3f}%'
            f'{{transform:translateX({max_width:.3f}px)}}'
            f'{end - .15:.3f}%,100%{{transform:translateX(0)}}}}'
            f'@keyframes reveal-{index}{{0%,{start:.3f}%{{width:0}}'
            f'{start + .45 * duration:.3f}%,{start + .79 * duration:.3f}%'
            f'{{width:{max_width + .25:.3f}px}}'
            f'{end - .15:.3f}%,100%{{width:0}}}}'
        )
        reveal = f' animation:reveal-{index} {seconds}s steps({len(value)},end) infinite'
        card.defs.append(f'<clipPath id="typing-{index}">'
                         + rect(x, y - size * 1.2, 0, size * 1.6, "white", extra=f' style="{reveal}"')
                         + '</clipPath>')
        timing = f'animation:typing-{index} {seconds}s steps({len(value)},end) infinite'
        cut = card.text(x, y, value, size, face, color)
        cursor = group(rect(x + 3, y - size * .8, size * .43, size, color, 1, extra=' class="caret"'),
                       style=timing)
        patterns.append(group(group(cut, clip_path=f"url(#typing-{index})") + cursor,
                              style=f"animation:role-{index} {seconds}s steps(1,end) infinite"))
    card.css.extend(part for part in patterns if part.startswith("@"))
    return card.motion("".join(part for part in patterns if not part.startswith("@")), full)


def header(config, data, photo, avatar_label):
    card = Card("header", "Developer profile", f'{config["name"]} · {data["source"]}', 1280, 458)
    cx, cy, radius = 276, 227, 104
    card.defs.extend([
        gradient("ambient", [(0, "#3E3820", .65), (1, BG, 0)], radial=True),
        solid_gradient("avatar-ring", [ORANGE, BUTTER, SAGE, ORANGE]),
        gradient("scan", [(0, INK, 0), (.48, INK, .55), (1, INK, 0)], attrs='x2="0" y2="1"'),
        f'<clipPath id="portrait">{circle(cx, cy, radius, "white")}</clipPath>',
    ])
    card.add(rect(1, 1, 550, 455, "url(#ambient)", 18))
    card.add(line(520, 48, 520, 408, BORDER))
    card.badge("SAMPLE PROFILE" if config["sample"] else data["source"].upper())
    card.add(circle(cx, cy, 192, "none", ' stroke="#3B3D36" stroke-dasharray="2 6"'))
    card.add(circle(cx, cy, 152, "none", ' stroke="#35362F"'))
    totals = [0] * 52
    for day, count in data["days"].items():
        index = (day - data["start"]).days // 7
        if 0 <= index <= 52:
            totals[min(index, 51)] += count
    for index, count in enumerate(totals):
        theta = -math.pi / 2 + math.tau * index / 52
        start = point(cx, cy, 135, 135, theta)
        end = point(cx, cy, 139 + min(count, 33) * .72, 139 + min(count, 33) * .72, theta)
        card.add(line(*start, *end, HEAT[heat_level(count // 3)], 4, ' stroke-linecap="round"'))
    card.css.append(f"""
      @keyframes orbit{{to{{transform:rotate(360deg)}}}}
      @keyframes unorbit{{to{{transform:rotate(-360deg)}}}}
      @keyframes tile{{0%,100%{{transform:translate(var(--dx),var(--dy)) rotate(var(--r));opacity:0}}
        24%,34%,79%{{transform:none;opacity:1}}44%,68%{{transform:none;opacity:0}}
        94%{{transform:translate(calc(var(--dx)*-.6),calc(var(--dy)*-.6)) rotate(var(--r));opacity:0}}}}
      @keyframes portrait{{0%,32%,79%,100%{{opacity:0}}43%,70%{{opacity:1}}}}
      @keyframes scan{{0%,44%{{transform:translateY(-130px);opacity:0}}47%{{opacity:.7}}
        65%,100%{{transform:translateY(235px);opacity:0}}}}
      .ring-spin,.logo-orbit{{transform-origin:{cx}px {cy}px}}
      .ring-spin{{animation:orbit 8s linear infinite}}
      .logo-orbit{{animation:orbit 40s linear infinite}}
      .portrait-photo{{animation:portrait 14s linear infinite}}
      .photo-scan{{animation:scan 14s linear infinite}}
      .tile{{transform-box:fill-box;transform-origin:center;animation:tile 14s both infinite}}
    """)
    card.add(circle(cx, cy, 115, BG, ' class="ring-spin" stroke="url(#avatar-ring)" stroke-width="5"'))
    clipped_photo = group(svg_image(photo, cx-radius, cy-radius, 2*radius), clip_path="url(#portrait)")
    if STATIC:
        card.add(clipped_photo)
    else:
        sampled = photo.resize((24, 24), Image.Resampling.BOX)
        rng = random.Random(12)
        cell = 2 * radius / 24
        tiles = []
        for row in range(24):
            for col in range(24):
                if math.hypot(col - 11.5, row - 11.5) > 11.92:
                    continue
                fill = "#%02x%02x%02x" % sampled.getpixel((col, row))
                x, y = cx - radius + col * cell, cy - radius + row * cell
                style = (f"--dx:{rng.randint(-110, 110)}px;--dy:{rng.randint(-107, 107)}px;"
                         f"--r:{rng.randint(-150, 150)}deg;animation-delay:-{rng.uniform(0,.8):.2f}s")
                tiles.append(rect(round(x, 2), round(y, 2), round(cell + .1, 2),
                                  round(cell + .1, 2), fill, .8,
                                  extra=f' class="tile" style="{style}"'))
        scan = group(rect(cx-radius, cy-radius-7, radius*2, 32, "url(#scan)", extra=' class="photo-scan"'),
                     clip_path="url(#portrait)")
        card.add(card.motion("".join(tiles) + group(clipped_photo, **{"class": "portrait-photo"}) + scan, clipped_photo))
    orbit = []
    for index, logo in enumerate(("typescript", "python", "react", "docker", "go", "git", "postgresql", "github")):
        x, y = (round(v, 2) for v in point(cx, cy, 192, 192, math.tau * index / 8 - math.pi / 2))
        badge = circle(x, y, 18, "#E8DDCC", ' stroke="#413D36" stroke-width="2"') + card.icon(logo, x-10, y-10, 20)
        orbit.append(group(badge, style=f"transform-origin:{x}px {y}px;animation:unorbit 40s linear infinite"))
    card.add(group("".join(orbit), **{"class": "logo-orbit"}))
    card.add(circle(357, 310, 14, SAGE, ' stroke="#17241D" stroke-width="4"'))
    card.add(circle(357, 310, 3.3, "#F3FFF0"))
    if avatar_label:
        card.add(card.text(cx, 396, avatar_label, 11, "mono", MUTED, "middle"))
    card.add(card.text(568, 76, "~/github $ whoami", 17, "mono", BUTTER))
    card.add(card.text(563, 155, config["name"], 70, "display", limit=650))
    card.add(typewriter(card, 568, 199, config["roles"], 22, 14, 640))
    details = (
        ('<path d="M10 1a6 6 0 0 1 6 6c0 4-6 11-6 11S4 11 4 7a6 6 0 0 1 6-6Z M10 5a2 2 0 1 0 0 4a2 2 0 0 0 0-4Z"/>', config["location"]),
        ('<path d="m1 6 9-4 9 4-9 4Zm3 2v6l6 3 6-3V8m3-2v8"/>', config["college"]),
        ('<path d="M10 1v17M1 10h18M4 4l12 12M16 4 4 16"/>', f'Learning {config["learning"]}'),
    )
    for index, (path, text) in enumerate(details):
        y = 244 + 30 * index
        card.add(group(path, transform=f"translate(568 {y-15})", fill="none",
                       stroke=SAGE if index == 2 else MUTED, stroke_width=1.45,
                       stroke_linecap="round", stroke_linejoin="round"))
        card.add(card.text(601, y, text, 18, limit=618))
    card.add(line(568, 331, 1230, 331, BORDER))
    for index, (key, label) in enumerate((("followers", "Followers"), ("stars", "Stars"),
                                          ("repos", "Repositories"), ("total", "Contributions · 1 yr"))):
        x = 568 + index * 169
        card.add(card.text(x, 382, number(data[key]), 33, "display", ACCENTS[index], limit=151))
        card.add(card.text(x, 407, label, 12, "mono", MUTED, limit=155))
    card.add(card.text(38, 426, config["status"], 12, "mono", SAGE, limit=135))
    return card


def about(config, photo, avatar_label):
    card = Card("about", "About me", "Four questions and answers in a chat window.", 1280, 640)
    card.add(rect(25, 25, 1230, 590, "#151618", 15, BORDER))
    card.add(rect(26, 26, 1228, 77, "#1A1C1F", 14))
    card.add(line(26, 104, 1254, 104, BORDER))
    card.defs.append(f'<clipPath id="mini-avatar">{circle(70, 64, 22, "white")}</clipPath>')
    card.add(group(svg_image(photo, 48, 42, 44), clip_path="url(#mini-avatar)"))
    card.add(circle(87, 80, 6.5, SAGE, ' stroke="#1A1C1F" stroke-width="2.5"'))
    card.add(card.text(108, 62, "About me", 24, "bold"))
    status = "online • usually replies in a commit"
    card.add(card.text(109, 84, status, 12, "mono", MUTED))
    if config["sample"] or avatar_label:
        card.badge("SAMPLE CHAT" if config["sample"] else "SAMPLE AVATAR")
    card.css.append("""
      @keyframes typing-bounce{0%,60%,100%{transform:translateY(0)}30%{transform:translateY(-4px)}}
      .chat-dot{animation:typing-bounce .75s ease-in-out infinite}
    """)
    for index, value in enumerate(item for pair in config["chat"] for item in pair):
        answer = index % 2
        y = 122 + index * 59
        lines = wrap(value, "regular", 20, 710)
        if len(lines) > 2:
            lines = [value]
        size = min(20, 710 / max(width(text, "regular", 1) for text in lines))
        bubble_w = math.ceil(max(width(text, "regular", size) for text in lines)) + 36
        x = 1224 - bubble_w if answer else 56
        h = 43 if len(lines) == 1 else 52
        bubble = rect(x, y, bubble_w, h, ORANGE if answer else "#24262A", 14)
        for row, text in enumerate(lines):
            bubble += card.text(x + 18, y + (28 if len(lines) == 1 else 21) + row*22,
                                text, size, fill=BG if answer else INK)
        if STATIC:
            card.add(bubble)
            continue
        start = 1 + index * 9.6
        show = start + 4
        card.css.append(f"""
          @keyframes bubble-{index}{{0%,{show:.2f}%{{opacity:0;transform:translateY(5px)}}
           {show+1.8:.2f}%,96%{{opacity:1;transform:none}}99%,100%{{opacity:0}}}}
          @keyframes dots-{index}{{0%,{start-.1:.2f}%,{show:.2f}%,100%{{opacity:0}}
           {start:.2f}%,{show-.1:.2f}%{{opacity:1}}}}
        """)
        dx = 1152 if answer else 56
        dots = rect(dx, y+3, 72, 35, "#5D3421" if answer else "#24262A", 13)
        for dot in range(3):
            dots += circle(dx+23+dot*13, y+21, 3.2, ORANGE if answer else MUTED,
                           f' class="chat-dot" style="animation-delay:{dot*.14:.2f}s"')
        typing = group(dots, style=f"animation:dots-{index} 22s linear infinite", **{"class": "moving"})
        card.add(group(bubble, style=f"animation:bubble-{index} 22s linear infinite") + typing)
    return card


def stack(config):
    card = Card("tech-stack", "Tech Stack", "Thirty-six tools on three rotating tilted rings.", 1280, 598)
    card.section("Tech Stack", "Languages, frameworks, and the tools that ship them.")
    if config["sample"]:
        card.badge("SAMPLE STACK")
    card.defs.extend([
        gradient("orb", [(0, "white", 1), (.56, "#EDE3D5", 1), (1, "#B7AD9E", 1)],
                 radial=True, attrs='cx=".34" cy=".24" r=".78"'),
        gradient("ring-glow", [(0, "#232426", .95), (1, "#191A1D", .05)], radial=True),
        '<filter id="orb-shadow" x="-50%" y="-50%" width="200%" height="210%">'
        '<feDropShadow dx="0" dy="6" stdDeviation="5" flood-color="#000000" flood-opacity=".65"/></filter>',
        f'<clipPath id="rear">{rect(-175, -15, 350, 219, "white")}</clipPath>',
        f'<clipPath id="front">{rect(-175, 204, 350, 245, "white")}</clipPath>',
    ])
    for ring, slugs in enumerate(config.get("tools", TOOLS)):
        cx, top = 228+412*ring, 160
        accent = (ORANGE, SAGE, BUTTER)[ring]
        label = ("LANGUAGES", "WEB & APPLICATIONS", "DATA & DEVOPS")[ring]
        card.add(rect(cx-187, 130, 374, 428, "#151719", 17, BORDER))
        card.add(card.text(cx, 166, label, 14, "mono", accent, "middle"))
        card.add(rect(cx-135, 190, 270, 354, "url(#ring-glow)", 16))
        orbit_center, rx, ry = 0, 129, 105
        axis = '<ellipse cx="0" cy="204" rx="129" ry="105" fill="none"'
        axis += f' stroke="{accent}" stroke-opacity=".43" stroke-width="1.7" stroke-dasharray="3 7"/>'
        core = circle(0, 204, 61, "#1F2123", f' stroke="{accent}" stroke-opacity=".22"')
        core += circle(0, 204, 48, "#121416", f' stroke="{accent}" stroke-opacity=".18"')
        core += card.icon(("gnubash", "react", "docker")[ring], -21, 183, 42, accent)
        moving, still = {"front": [], "rear": []}, {"front": [], "rear": []}
        times = [str(sample / 36) for sample in range(37)]
        for index, slug in enumerate(slugs):
            orb_radius = 26
            orb = circle(0, 0, orb_radius, "url(#orb)", ' stroke="#EAE0CF" stroke-opacity=".65" filter="url(#orb-shadow)"')
            orb += '<ellipse cx="-8" cy="-15" rx="13" ry="4" fill="white" opacity=".55" transform="rotate(-17 -8 -15)"/>'
            orb += card.icon(slug, -12.5, -12.5, 25)
            orb = f'<title>{esc(ICONS[slug]["title"])}</title>' + orb
            positions, scales, shades = [], [], []
            for sample in range(37):
                theta = math.tau*(index/len(slugs)+(sample/36)*(1 if ring != 1 else -1)) + .12
                x, y = point(orbit_center, 204, rx, ry, theta)
                depth = (math.sin(theta)+1)/2
                positions.append(f"{x:.2f} {y:.2f}")
                scales.append(f"{.73 + .40*depth:.3f}")
                shades.append(f"{.50 + .50*depth:.3f}")
            side = "front" if float(positions[0].split()[1]) >= 204 else "rear"
            still[side].append(group(group(orb, transform=f"scale({scales[0]})"),
                                     transform=f"translate({positions[0]})", opacity=shades[0]))
            if not STATIC:
                dur = 24 + ring * 4
                item = group(svg_animate("transform", positions, dur, times, "translate") +
                             svg_animate("opacity", shades, dur, times) +
                             group(svg_animate("transform", scales, dur, times, "scale") + orb))
                for half in moving:
                    moving[half].append(item)
        front_axis = f'<path d="M-129 204A129 105 0 0 0 129 204" fill="none" stroke="{accent}" stroke-opacity=".55"/>'
        content = axis + card.motion(group("".join(moving["rear"]), clip_path="url(#rear)"),
                                      group("".join(still["rear"])))
        content += core + front_axis + card.motion(group("".join(moving["front"]), clip_path="url(#front)"),
                                                   group("".join(still["front"])))
        card.add(group(content, transform=f"translate({cx} {top}) rotate({(-9, 8, -10)[ring]} 0 204)"))
        card.add(card.text(cx, 532, f"{len(slugs)} tools", 12, "mono", MUTED, "middle"))
    return card


def rank(data):
    score = sum(math.log1p(data[key] / baseline) for key, baseline in
                (("commits", 500), ("stars", 250), ("prs", 100), ("issues", 45),
                 ("repos", 30), ("followers", 75)))
    for cutoff, title in ((12, "S"), (8, "A+"), (5, "A"), (3, "A-"), (1.4, "B+")):
        if score >= cutoff:
            return title
    return "B"


def stats(data):
    card = Card("github-stats", "GitHub Stats", "Log-scaled bars for six GitHub metrics and a rank coin.", 630, 458)
    card.section("GitHub Stats", "Log scale · commits over the past year")
    card.badge(data["source"].upper())
    card.defs += [
        solid_gradient("coin", ["#7D4C23", "#FFE3A0", "#B47B37", "#FFD469", "#7B4B24"]),
        gradient("coin-face", [(0, "#FFE7AC", 1), (.64, "#E9AB4F", 1), (1, "#A66831", 1)],
                 radial=True, attrs='cx=".31" cy=".22" r=".86"'),
    ]
    metrics = (("commits", "Commits"), ("prs", "PRs"), ("issues", "Issues"), ("stars", "Stars"),
               ("repos", "Repos"), ("contributed", "Contrib."))
    maximum = max(1, *(data[key] for key, _ in metrics))
    for y in (186, 232, 278, 324):
        card.add(line(41, y, 403, y, "#25272A", 1, ' stroke-dasharray="3 5"'))
    card.add(poly([(40,354), (390,354), (415,334), (65,334)], "#202225"))
    card.css.append("""
      @keyframes bar-grow{0%,5%{transform:scaleY(0)}19%,94%,100%{transform:scaleY(1)}}
      @keyframes bar-value{0%,13%{opacity:0;transform:translateY(8px)}22%,100%{opacity:1;transform:none}}
      @keyframes rank-spin{0%,61%,91%,100%{transform:scaleX(1)}70%,81%{transform:scaleX(.10)}
        75%{transform:scaleX(.76);filter:brightness(.68)}}
    """)
    for index, (key, label) in enumerate(metrics):
        x, y = 47 + 57*index, 344
        height = 7 + 137 * math.log1p(data[key]) / math.log1p(maximum)
        top = round(y-height, 2)
        fill = ACCENTS[index % 4]
        item = rect(x, top, 30, height, fill)
        item += poly([(x+30,top), (x+42,top-10), (x+42,y-10), (x+30,y)], fill, ' opacity=".53"')
        item += poly([(x,top), (x+12,top-10), (x+42,top-10), (x+30,top)], fill)
        item += poly([(x,top), (x+12,top-10), (x+42,top-10), (x+30,top)], "#FFFFFF", ' opacity=".22"')
        card.add(group(item, style=f"transform-origin:{x}px {y}px;animation:bar-grow 9s {index*.12:.2f}s both infinite"))
        value = card.text(x+21, top-21, compact(data[key]), 15, "bold", fill, "middle", limit=54)
        card.add(group(value, style=f"animation:bar-value 9s {index*.12:.2f}s both infinite"))
        card.add(card.text(x+18, 381, label, 10, "mono", MUTED, "middle"))
    card.add(line(426, 143, 426, 393, BORDER))
    cx, cy = 526, 245
    card.add('<ellipse cx="526" cy="327" rx="64" ry="10" fill="#08090A"/>')
    coin = circle(cx+7, cy+1, 62, "url(#coin)", ' stroke="#5F432B" stroke-width="2"')
    coin += circle(cx, cy, 62, "url(#coin)", ' stroke="#E7AD53" stroke-width="1.5"')
    coin += circle(cx, cy, 52, "url(#coin-face)", ' stroke="#804E25" stroke-width="2"')
    coin += circle(cx, cy, 45, "none", ' stroke="#845729" stroke-dasharray="1.5 3.5"')
    coin += card.text(cx, cy+18, rank(data), 53, "display", "#48291B", "middle")
    card.add(group(coin, style=f"transform-origin:{cx}px {cy}px;animation:rank-spin 6s ease-in-out infinite"))
    card.add(card.text(cx, 355, "PROFILE RANK", 12, "mono", BUTTER, "middle"))
    card.add(card.text(42, 425, "Contrib. = repositories contributed to", 12, "mono", MUTED))
    return card


def arc_band(cx, cy, rx, ry, ratio, a, b):
    start, end = point(cx, cy, rx, ry, a), point(cx, cy, rx, ry, b)
    inner_end = point(cx, cy, rx*ratio, ry*ratio, b)
    inner_start = point(cx, cy, rx*ratio, ry*ratio, a)
    large = int(b - a > math.pi)
    return (f"M{start[0]:.2f} {start[1]:.2f} A{rx} {ry} 0 {large} 1{end[0]:.2f} {end[1]:.2f}"
            f" L{inner_end[0]:.2f} {inner_end[1]:.2f} A{rx*ratio:.2f} {ry*ratio:.2f} 0 {large} 0"
            f"{inner_start[0]:.2f} {inner_start[1]:.2f}Z")


def arc_wall(cx, cy, rx, ry, a, b, depth):
    x1, y1 = point(cx, cy, rx, ry, a)
    x2, y2 = point(cx, cy, rx, ry, b)
    return (f"M{x1:.2f} {y1:.2f} A{rx} {ry} 0 0 1{x2:.2f} {y2:.2f}"
            f"L{x2:.2f} {y2+depth:.2f} A{rx} {ry} 0 0 0{x1:.2f} {y1+depth:.2f}Z")


def languages(data):
    card = Card("languages", "Most Used Languages", "Language share by bytes in public non-fork repositories.", 630, 458)
    card.section("Most Used Languages", "By bytes · public, non-fork repositories")
    card.badge(data["source"].upper(), y=82)
    source = data["languages"].most_common()
    displayed = source[:5]
    if source[5:]:
        displayed.append(("Other" if len(source) > 6 else source[5][0], sum(v for _, v in source[5:])))
    total = sum(data["languages"].values())
    card.add('<ellipse cx="221" cy="354" rx="161" ry="27" fill="#090A0C"/>')
    card.add('<ellipse cx="221" cy="350" rx="172" ry="34" fill="none" stroke="#222426" stroke-dasharray="3 5"/>')
    if not total:
        card.add(card.text(315, 241, "No public language data", 19, "mono", MUTED, "middle"))
        return card
    card.css.append("""
      @keyframes slice-drop{0%,3%{transform:translateY(-28px);opacity:0}
        13%,100%{transform:none;opacity:1}10%{transform:translateY(3px);opacity:1}}
      @keyframes slice-lift{0%,30%,86%,100%{transform:none}48%,68%{transform:translateY(-17px)}}
    """)
    palette = (ORANGE, BUTTER, SAGE, BLUSH, "#D8C9AE", "#81786D")
    start = .12
    cx, cy, rx, ry, depth = 221, 254, 160, 86, 31
    for index, (label, count) in enumerate(displayed):
        angle = math.tau * count / total
        end = start + angle
        gap = min(.017, angle * .16)
        a, b = start+gap, end-gap
        color = palette[index]
        layers = ""
        for shift in (0, math.tau):
            low, high = max(a, shift), min(b, shift + math.pi)
            if high > low:
                wall = arc_wall(cx, cy, rx, ry, low, high, depth)
                layers += f'<path d="{wall}" fill="{color}"/><path d="{wall}" fill="#0F1012" opacity=".40"/>'
            low, high = max(a, shift + math.pi), min(b, shift + math.tau)
            if high > low:
                wall = arc_wall(cx, cy, rx*.52, ry*.52, low, high, depth)
                layers += f'<path d="{wall}" fill="{color}"/><path d="{wall}" fill="#0F1012" opacity=".57"/>'
        top = arc_band(cx, cy, rx, ry, .52, a, b)
        layers += f'<path d="{top}" fill="{color}" stroke="#0F1012" stroke-width="1"/>'
        if index == 0:
            layers = group(layers, style="animation:slice-lift 8s ease-in-out infinite")
        card.add(group(layers, style=f"animation:slice-drop 8s {index*.10:.2f}s both infinite"))
        y = 181 + index*36
        card.add(circle(414, y-5, 5, color))
        card.add(card.text(428, y, label, 15, "bold", limit=112))
        card.add(card.text(591, y, f"{count / total:.1%}", 13, "mono", color, "end"))
        start = end
    card.add(card.text(221, 432, f"{len(source)} languages detected", 12, "mono", MUTED, "middle"))
    return card


def streaks(data):
    spans, active = [], []
    end = data["end"]
    day = data["start"]
    while day <= end:
        if data["days"].get(day, 0):
            active.append(day)
        elif active:
            spans.append(active)
            active = []
        day += timedelta(days=1)
    if active:
        spans.append(active)
    longest = max(spans, key=len, default=[])
    current = spans[-1] if spans and (end-spans[-1][-1]).days <= 1 else []
    return current, longest


def streak_card(data):
    current, longest = streaks(data)
    card = Card("streak", "Contribution Streak", "Total contributions, current streak, and longest streak.", 1280, 334)
    card.section("Contribution Streak", "Activity within the past year")
    card.badge(data["source"].upper())
    card.add(line(434, 141, 434, 285, BORDER))
    card.add(line(847, 141, 847, 285, BORDER))
    for x, label, value, dates, hue in (
        (230, "TOTAL CONTRIBUTIONS", data["total"], date_span([data["start"], data["end"]]), BUTTER),
        (1050, "LONGEST STREAK", f"{len(longest)} days", date_span(longest), SAGE),
    ):
        card.add(card.text(x, 174, label, 13, "mono", hue, "middle"))
        card.add(card.text(x, 238, number(value) if isinstance(value, int) else value, 56, "display", INK, "middle"))
        card.add(card.text(x, 275, dates, 13, "mono", MUTED, "middle", limit=322))
    card.defs.append(solid_gradient("flame", [BUTTER, ORANGE, "#D75430"], 'x2="0" y2="1"'))
    card.css.append("""
      @keyframes flicker{0%,100%{transform:scale(1)}35%{transform:scale(.91,1.12) rotate(-5deg)}
        70%{transform:scale(1.08,.94) rotate(5deg)}}
      @keyframes ring-progress{0%{stroke-dashoffset:1}28%,100%{stroke-dashoffset:var(--offset)}}
      .flame{transform-origin:640px 196px;animation:flicker 1.7s ease-in-out infinite}
    """)
    progress = len(current)/max(1, len(longest))
    card.add(circle(640, 195, 53, "none", ' stroke="#2C2724" stroke-width="6"'))
    card.add(circle(640, 195, 53, "none",
                    f' stroke="{ORANGE}" stroke-width="6" stroke-linecap="round" pathLength="1"'
                    f' stroke-dasharray="1" stroke-dashoffset="{1-progress}" transform="rotate(-90 640 195)"'
                    f' style="--offset:{1-progress};animation:ring-progress 7s ease-out infinite"'))
    card.add('<g class="flame"><path d="M632 199c-11-10-5-23 7-31-1 11 8 12 11 19'
             ' 2-3 2-7 2-9 16 13 10 35-12 36-15 0-22-14-14-25 0 5 2 8 6 10Z" fill="url(#flame)"/>'
             '<path d="M642 194c0 6 9 9 3 15s-15-1-10-8Z" fill="#FFF0AD"/></g>')
    card.add(card.text(640, 280, f"{len(current)} days · CURRENT STREAK", 15, "mono", ORANGE, "middle"))
    card.add(card.text(640, 306, date_span(current), 13, "mono", MUTED, "middle"))
    return card


def tetris(data):
    card = Card("contribution-tetris", "Contribution Tetris", "A 53 by 7 contribution calendar and an animated crane.",
                1280, 420)
    card.section("Contribution Tetris", date_span([data["start"], data["end"]]))
    card.badge(data["source"].upper())
    left, top, pitch, tile = 111, 164, 21, 17
    first = data["start"] - timedelta(days=(data["start"].weekday()+1) % 7)
    end = data["end"]
    if (end-first).days >= 53*7:
        first += timedelta(days=7)
    busy = max((day for day in data["days"] if first <= day <= end),
               key=data["days"].get, default=None)
    mask = []
    card.defs.append(gradient("grid-shine", [(0, BUTTER, 0), (.53, INK, .34), (1, INK, 0)], attrs='x2="1" y2="0"'))
    card.css.append("""
      @keyframes today-pulse{0%,100%{opacity:.5}50%{opacity:1}}
      @keyframes grid-sweep{0%,56%{transform:translateX(0);opacity:0}59%{opacity:1}
        82%{transform:translateX(1210px);opacity:1}84%,100%{opacity:0}}
      .grid-sweep{animation:grid-sweep 16s linear infinite}
    """)
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        card.add(card.text(87, top+row*pitch+13, name, 12, "mono", MUTED, "end"))
    for col in range(53):
        x = left+col*pitch
        week = first + timedelta(weeks=col)
        days = [week+timedelta(days=row) for row in range(7)]
        month = next((day for day in days if day.day == 1 and day <= end), None)
        if month:
            card.add(card.text(x, 123, f"{month:%b}", 12, "mono", MUTED))
        phase = 3 + col*.9
        card.css.append(f"""
          @keyframes drop-{col}{{0%,{phase:.2f}%{{opacity:0;transform:translateY(var(--drop))}}
            {phase+.48:.2f}%{{opacity:1}}{phase+2.3:.2f}%{{opacity:1;transform:translateY(4px)}}
            {phase+3.35:.2f}%,88%{{opacity:1;transform:none}}
            94%{{opacity:0;transform:scale(1.6)}}100%{{opacity:0}}}}
        """)
        for row, day in enumerate(days):
            y = top+row*pitch
            card.add(rect(x, y, tile, tile, "#17181B", 3))
            if not data["start"] <= day <= end:
                continue
            count = data["days"].get(day, 0)
            fill = HEAT[heat_level(count)]
            detail = rect(x, y, tile, tile, fill, 3)
            if count:
                detail += line(x+3, y+2, x+tile-3, y+2, "#FFFFFF", 1,
                               ' stroke-opacity=".17" stroke-linecap="round"')
                mask.append(rect(x, y, tile, tile, "white", 3))
            if day == end:
                detail += rect(x-.5, y-.5, tile+1, tile+1, "none", 3, INK,
                               ' stroke-width="1.4" style="animation:today-pulse 1.8s infinite"')
            card.add(group(f'<title>{esc(short_date(day))} · {count} contributions</title>{detail}',
                           style=f"--drop:{159-y}px;transform-origin:{x+8}px {y+8}px;animation:drop-{col} 16s linear infinite"))
    card.defs.append(f'<mask id="grid-mask">{"".join(mask)}</mask>')
    card.add(group(rect(-155, top-5, 145, 7*pitch, "url(#grid-shine)", extra=' class="grid-sweep moving"'),
                   mask="url(#grid-mask)") if not STATIC else "")
    if busy and data["days"][busy]:
        offset = (busy-first).days
        x, y = left+(offset//7)*pitch + 8, top+(offset%7)*pitch + 8
        tag_x = max(152, min(1092, x))
        count = data["days"][busy]
        card.add(line(x, y+7, x, 315, BUTTER, 1, ' stroke-opacity=".42" stroke-dasharray="2 4"'))
        card.add(f'<path d="M{x} 315L{tag_x} 332" fill="none" stroke="{BUTTER}" stroke-opacity=".62"/>')
        card.add(rect(tag_x-101, 332, 202, 28, "#29251C", 7, "#4A3D23"))
        card.add(card.text(tag_x, 350, f"Peak · {short_date(busy)} · {count}", 11, "mono", BUTTER, "middle", limit=191))
    card.add(line(99, 137, 1221, 137, "#5D5241", 3))
    for x in (104, 1215):
        card.add(rect(x-4, 128, 8, 17, "#6F6250", 2))
    trolley = rect(-13, 105, 26, 17, BUTTER, 4, "#885619")
    trolley += circle(-6, 108, 2.4, BG) + circle(6, 108, 2.4, BG)
    trolley += line(0, 122, 0, 130, "#F1C75C", 1.5)
    for side in (-1, 1):
        jaw = f'<path d="M0 129l{side*7} 4 {-side*2} 8" fill="none" stroke="{BUTTER}" stroke-width="1.4"/>'
        trolley += group(jaw, style=f"--jaw:{side*-22}deg;transform-origin:0px 129px;animation:claw-release 16s linear infinite")
    trolley += rect(-4, 135, 8, 7, ORANGE, 1, extra=' style="animation:claw-block 16s linear infinite"')
    trolley = group(trolley, transform="translate(0 24)")
    if not STATIC:
        stops = ["0%{transform:translateX(119px)}"]
        jaws, blocks = ["0%{transform:none}"], ["0%{opacity:1}"]
        for col in range(53):
            t = 3+col*.9
            x = left+8+col*pitch
            stops.append(f"{t:.2f}%,{t+.39:.2f}%{{transform:translateX({x}px)}}")
            jaws.append(f"{t-.1:.2f}%,{t+.53:.2f}%{{transform:none}}"
                        f"{t+.13:.2f}%,{t+.31:.2f}%{{transform:rotate(var(--jaw))}}")
            blocks.append(f"{t-.1:.2f}%,{t+.68:.2f}%{{opacity:1}}"
                          f"{t+.07:.2f}%,{t+.55:.2f}%{{opacity:0}}")
        stops.append("83%,100%{transform:translateX(119px)}")
        card.css.append("@keyframes trolley{"+"".join(stops)+"}")
        card.css.append("@keyframes claw-release{"+"".join(jaws)+"100%{transform:none}}")
        card.css.append("@keyframes claw-block{"+"".join(blocks)+"100%{opacity:1}}")
        card.add(card.motion(group(trolley, style="animation:trolley 16s linear infinite"),
                             group(trolley, transform="translate(119 0)")))
    else:
        card.add(group(trolley, transform="translate(119 0)"))
    card.add(card.text(42, 385, f'{number(data["total"])} contributions', 14, "mono", INK))
    card.add(card.text(1002, 385, "Less", 12, "mono", MUTED, "end"))
    for i, color in enumerate(HEAT):
        card.add(rect(1014+i*25, 372, 17, 17, color, 3))
    card.add(card.text(1166, 385, "More", 12, "mono", MUTED))
    return card


def activity(data):
    card = Card("contribution-activity", "Contribution Activity", "Extruded ribbon of daily contributions over 60 days.",
                1280, 438)
    days = [data["end"]-timedelta(days=59-index) for index in range(60)]
    card.section("Contribution Activity", f"Last 60 days · {date_span(days)}")
    card.badge(data["source"].upper())
    counts = [data["days"].get(day, 0) for day in days]
    ceiling = max(1, *counts)
    start, stride, base = 113, 17.15, 348
    floor = lambda day: (start+stride*day, base - day*.30)
    ridge = [(x, y - 8 - 158 * value / ceiling) for (x, y), value in zip(map(floor, range(60)), counts)]
    dx, dy = 25, -16
    card.defs += [
        solid_gradient("ribbon-front", ["#9B442D", ORANGE, BUTTER], 'x2="0" y2="0" x1="0" y1="1"'),
        solid_gradient("ribbon-top", [BUTTER, ORANGE], 'x2="0" y2="0" x1="0" y1="1"'),
        '<clipPath id="plot-bounds"><rect x="74" y="133" width="1115" height="254"/></clipPath>',
    ]
    for depth in (-2, -1, 0, 1, 2, 3, 4):
        a, b = floor(0), floor(59)
        card.add(line(a[0]+depth*dx, a[1]+depth*dy, b[0]+depth*dx, b[1]+depth*dy, "#27292C"))
    for index in range(0, 60, 5):
        x, y = floor(index)
        card.add(line(x-2*dx, y-2*dy, x+4*dx, y+4*dy, "#27292C"))
    graph = []
    for index in range(59):
        a, b = ridge[index:index+2]
        bottom = (floor(index+1), floor(index))
        graph.append(poly((a, b, *bottom), "url(#ribbon-front)"))
        graph.append(poly((a, b, (b[0]+dx,b[1]+dy), (a[0]+dx,a[1]+dy)), "url(#ribbon-top)",
                          ' stroke="#8E5327" stroke-opacity=".32" stroke-width=".55"'))
    a = ridge[-1]
    b = floor(59)
    graph.append(poly((a, (a[0]+dx,a[1]+dy), (b[0]+dx,b[1]+dy), b), "#9A4A2F"))
    path = "M"+" L".join(f"{x:.2f} {y:.2f}" for x, y in ridge)
    graph.append(f'<path d="{path}" fill="none" stroke="#FFE296" stroke-width="1.25" stroke-opacity=".82"/>')
    peak = counts.index(max(counts))
    x, y = ridge[peak]
    label_x = min(1089, max(166, x))
    if counts[peak]:
        tag_y = round(max(138, y-51), 2)
        graph.append(line(x, y-2, label_x, tag_y+28, BUTTER, 1.25))
        graph.append(rect(label_x-77, tag_y, 154, 28, "#28231A", 8, "#604A2B"))
        graph.append(card.text(label_x, tag_y+18, f"Peak · {counts[peak]} · {days[peak]:%b} {days[peak].day}",
                               13, "mono", BUTTER, "middle"))
    still = circle(*ridge[-1], 4, INK, f' stroke="{ORANGE}" stroke-width="2"')
    motion = f'<circle r="5" fill="{INK}" stroke="{ORANGE}" stroke-width="2"><animateMotion path="{path}" dur="10s" repeatCount="indefinite"/></circle>'
    graph.append(card.motion(motion, still))
    card.css.append("""
      @keyframes ribbon-rise{0%,3%{transform:scaleY(.06);opacity:.2}16%,100%{transform:none;opacity:1}}
      .ribbon{transform-origin:113px 348px;animation:ribbon-rise 10s cubic-bezier(.21,.8,.27,1) infinite}
    """)
    card.add(group(group("".join(graph), **{"class": "ribbon"}), clip_path="url(#plot-bounds)"))
    for i in (0, 14, 29, 44, 59):
        x, _ = floor(i)
        card.add(card.text(round(x,2), 400, f"{days[i]:%b} {days[i].day}", 13, "mono", MUTED, "middle"))
    return card


def trophy_card(data):
    card = Card("trophies", "Trophy Cabinet", "Seven ranked awards for GitHub activity and account age.", 1280, 403)
    card.section("Trophy Cabinet", "Metal tiers earned from GitHub activity")
    card.badge(data["source"].upper())
    metrics = (
        ("commits", "Commits · 1 yr", 300, 1000), ("stars", "Stars", 100, 750),
        ("prs", "Pull requests", 50, 150), ("repos", "Repositories", 20, 60),
        ("followers", "Followers", 75, 250), ("issues", "Issues", 20, 100),
        ("years", "Account years", 3, 5),
    )
    metals = {
        "Gold": ("#75452B", "#FFE1A0", "#D9984B", "#69421E", BUTTER),
        "Silver": ("#565550", "#F1EAE1", "#AAA097", "#514D48", "#DCD4CA"),
        "Bronze": ("#633D31", "#F2B890", "#A86648", "#684033", "#D59570"),
    }
    for rank_name, colors in metals.items():
        card.defs.append(gradient(rank_name, [(0, colors[0], 1), (.24, colors[2], 1),
                                              (.48, colors[1], 1), (.68, colors[2], 1),
                                              (1, colors[3], 1)], attrs='x2="1" y2="0"'))
        card.defs.append(solid_gradient(f"{rank_name}-pedestal", ["#3B3630", colors[0], "#161719"]))
    card.defs.append(gradient("spotlight", [(0, BUTTER, .12), (1, BUTTER, 0)], attrs='x2="0" y2="1"'))
    card.css.append("""
      @keyframes trophy-hover{0%,100%{transform:none}50%{transform:translateY(-7px)}}
      @keyframes metal-slide{0%,100%{transform:translateX(0);opacity:.20}50%{transform:translateX(64px);opacity:.65}}
      .metal-stripe{animation:metal-slide 5s ease-in-out infinite}
    """)
    cup = "M-39 4H39L33 49Q26 67 11 72L8 89H22L26 98H-26L-22 89H-8L-11 72Q-29 67-33 49Z"
    card.defs.append(f'<clipPath id="cup-shine"><path d="{cup}"/></clipPath>')
    for index, (key, label, silver, gold) in enumerate(metrics):
        value = data[key]
        medal = "Gold" if value >= gold else "Silver" if value >= silver else "Bronze"
        color = metals[medal][-1]
        cx = 122 + index * 172.5
        base = rect(-77, 128, 154, 237, "#151719", 14, BORDER)
        base += poly([(-20,130), (20,130), (71,271), (-71,271)], "url(#spotlight)")
        base += '<ellipse cx="0" cy="277" rx="58" ry="10" fill="#090A0C"/>'
        base += poly([(-51,254), (42,254), (55,267), (-45,267)], "#56504A")
        base += poly([(-45,267), (55,267), (55,280), (-45,280)], f"url(#{medal}-pedestal)")
        base += poly([(-51,254), (-45,267), (-45,280), (-51,269)], "#24211E")
        cup_art = f'<path d="M-37 15h-14v10q0 25 23 27M37 15h14v10q0 25-23 27" fill="none" stroke="url(#{medal})" stroke-width="8"/>'
        cup_art += f'<path d="{cup}" fill="url(#{medal})" stroke="{metals[medal][0]}" stroke-width="1.2"/>'
        cup_art += group(rect(-55, 1, 8, 99, "#FFF6DA", extra=' class="metal-stripe" opacity=".29"'),
                         clip_path="url(#cup-shine)")
        cup_art += f'<ellipse cx="0" cy="4" rx="39" ry="7" fill="url(#{medal})" stroke="{color}"/>'
        cup_art += '<ellipse cx="0" cy="4" rx="30" ry="3.5" fill="#37271F" opacity=".54"/>'
        cup_art += card.text(0, 45, medal.upper(), 12, "mono", "#442E20", "middle")
        base += group(group(cup_art, style=f"animation:trophy-hover {4+index*.23:.2f}s ease-in-out infinite"),
                      transform="translate(0 145)")
        base += card.text(0, 311, number(value), 26, "display", color, "middle", limit=138)
        base += card.text(0, 332, label, 11, "mono", MUTED, "middle")
        base += rect(-51, 343, 102, 4, "#333035", 2)
        if value:
            base += rect(-51, 343, round(102*min(1, value/gold), 2), 4, color, 2)
        card.add(group(base, transform=f"translate({cx} 0)"))
    return card


GLYPHS = {
    "pull-shark": "M-29 11Q-17-10 3-12L14-30 20-10 32-3 18 11 7 13-7 23-13 11Z M13-3h2",
    "starstruck": "M0-30 9-10 31-8 15 7 19 28 0 17-19 28-15 7-31-8-9-10Z",
    "yolo": "M-16 24 12-2 M-5-7Q-3-25 14-23T23-5Q8 11-5 6ZM-21 14l7 7m20-35 4 4m7 6 4 4",
    "quickdraw": "M-19-22h37L1-3h17L-17 26-9 6h-13Z",
    "pair-extraordinaire": "M-5-12a9 9 0 1 0-18 0 9 9 0 0 0 18 0Zm28 0a9 9 0 1 0-18 0 9 9 0 0 0 18 0ZM-31 21q0-16 17-16T3 21Zm34 0q0-16 16-16 12 0 12 16Z",
    "galaxy-brain": "M-15 21Q-29 13-24-4t17-17Q0-26 8-19q15-3 18 15t-17 22h-9l-9 9Zm15-34v26m-10-19 10 6m12-6-12 7m-23 7-8 1m53-2 8 1",
    "public-sponsor": "M0 24-25 1Q-37-22-14-22-4-21 0-12 4-21 14-22 37-22 25 1Z",
    "arctic-code-vault-contributor": "M0-29V29m-25-44 50 30m0-30-50 30M-8-24l8 7 8-7m-8 41-8 7m8-7 8 7",
    "mars-2020-contributor": "M-19 16a24 24 0 1 0 38-30 24 24 0 0 0-38 30Zm-10 1c11 9 48-7 58-28m-46-1 7 4m21 6 6 3",
    "heart-on-your-sleeve": "M0 14-13 1Q-22-12-8-15-2-16 0-9 9-21 17-12 24-4 0 14ZM-29-1l7 22 12 5m39-27-7 22-12 5",
    "open-sourcerer": "M-23 21 18-20m-7 7 9 9M-19-18v10m-5-5h10m27 27v11m-5-6h10",
    "finishing-touch": "M-21 2-6 16 22-18M-29 21h17M17 4v17m-9-8h18",
}


def achievements_card(items, label):
    rows = max(1, math.ceil(len(items)/6))
    card = Card("achievements", "GitHub Achievements", "GitHub achievements and earned tiers.", 1280, 112+224*rows)
    card.section("GitHub Achievements", "Badges earned on GitHub")
    card.badge(label.upper())
    card.css.append("""
      @keyframes badge-flip{0%{transform:scaleX(.12) rotate(-7deg);opacity:.45}
        8%,65%,84%,100%{transform:none;opacity:1}72%,77%{transform:scaleX(.10);opacity:.64}}
    """)
    if not items:
        card.add(card.text(640, 233, "No public achievements found", 21, "mono", MUTED, "middle"))
    for index, (slug, name, tier) in enumerate(items):
        row, col = divmod(index, 6)
        row_count = min(6, len(items)-row*6)
        x, y = 640 + (col-(row_count-1)/2)*195, 202 + row*224
        color = ACCENTS[index%4]
        hexagon = [(65*math.cos(math.tau*i/6), 65*math.sin(math.tau*i/6)) for i in range(6)]
        card.defs.append(solid_gradient(f"badge-{index}", [color, "#242326", "#161719"]))
        artwork = poly([(a, b+8) for a,b in hexagon], "#272426")
        artwork += poly(hexagon, f"url(#badge-{index})", f' stroke="{color}" stroke-width="1.6"')
        artwork += poly([(a*.82, b*.82) for a,b in hexagon], "#18191B",
                        f' stroke="{color}" stroke-opacity=".61" stroke-dasharray="2 4"')
        glyph = GLYPHS.get(slug, "M-23-2-7-19 0-10 8-19 24-2 0 25ZM-10 0l10 11L10 0")
        artwork += f'<path d="{glyph}" fill="none" stroke="{color}" stroke-width="3.5" stroke-linejoin="round" stroke-linecap="round"/>'
        if tier > 1:
            artwork += rect(32, 32, 36, 24, color, 10, BG)
            artwork += card.text(50, 48, f"x{tier}", 12, "mono", BG, "middle", limit=28)
        card.add(group(group(artwork, style=f"animation:badge-flip {10+index*.61:.2f}s {index*.28:.2f}s both infinite"),
                       transform=f"translate({x} {y})"))
        card.add(card.text(x, y+91, name, 18, "bold", INK, "middle", limit=177))
    return card


def bright_panel(card, color, watermark):
    card.defs.append(f'<clipPath id="panel-clip">{rect(1,1,card.w-2,card.h-2,"white",17)}</clipPath>')
    card.defs.append(gradient("panel-shine", [(0, INK, 0), (.5, INK, .24), (1, INK, 0)], attrs='x2="1" y2="0"'))
    card.add(rect(1, 1, card.w-2, card.h-2, color, 17))
    card.add(group(card.icon(watermark, card.w-161, 24, 153, BG), opacity=".12", clip_path="url(#panel-clip)"))
    if not STATIC:
        card.css.append(f"""
          @keyframes panel-shine{{0%,65%{{transform:translateX(0)}}89%,100%{{transform:translateX({card.w+210}px)}}}}
          @keyframes gentle-float{{0%,100%{{transform:none}}50%{{transform:translateY(-3px)}}}}
          .panel-shine{{animation:panel-shine 8s ease-in-out infinite}}
          .panel-float{{animation:gentle-float 5s ease-in-out infinite}}
        """)
        card.add(group(rect(-160, 0, 108, card.h, "url(#panel-shine)", extra=' class="panel-shine"'),
                       clip_path="url(#panel-clip)"))


def platforms(config):
    for index, item in enumerate(config["platforms"]):
        card = Card(f'coding-{item["icon"]}', item["name"], f'{item["count"]} problems solved.', 630, 202)
        bright_panel(card, ACCENTS[index], item["icon"])
        card.add(card.text(29, 56, item["name"], 39, "display", BG, limit=420))
        if config["sample"]:
            card.add(card.text(604, 30, "SAMPLE", 11, "mono", BG, "end"))
        card.add(group(card.text(29, 123, number(item["count"]), 46, "display", BG, limit=188),
                       **{"class": "panel-float"}))
        card.add(card.text(30, 151, f'PROBLEMS SOLVED · GOAL {number(item["goal"])}', 13, "mono", BG, limit=450))
        card.add(rect(30, 170, 420, 8, "#0F101233", 4))
        if item["count"]:
            value = round(420*min(1, item["count"]/item["goal"]), 2)
            card.add(rect(30,170,value,8,BG,4))
        yield card


def projects(config):
    for index, item in enumerate(config["projects"]):
        name = item["name"]
        card = Card(f"project-{index+1}", name, item["description"], 630, 224)
        bright_panel(card, ACCENTS[index], "github")
        card.add(card.icon("github", 29, 26, 24, BG))
        card.add(card.text(65, 48, name, 34, "display", BG, limit=404))
        card.add(rect(506, 26, 96, 25, "none", 12, "#0F10126E"))
        card.add(card.text(554, 43, "Public", 12, "mono", BG, "middle"))
        if config["sample"]:
            card.add(card.text(602, 74, "SAMPLE", 11, "mono", BG, "end"))
        lines = wrap(item["description"], "regular", 23, 448)
        size = 23
        if len(lines) > 2:
            size = min(23, 850 / width(item["description"], "regular", 1))
            lines = wrap(item["description"], "regular", size, 448)
            while len(lines) > 2:
                size *= .95
                lines = wrap(item["description"], "regular", size, 448)
        for row, value in enumerate(lines):
            card.add(card.text(30, 103+28*row, value, size, "regular", BG))
        pill = min(200, width(item["language"], "mono", 13)+46)
        card.add(rect(30, 163, pill, 35, BG, 17))
        card.add(circle(47, 180.5, 3.8, ACCENTS[index]))
        card.add(card.text(60, 185, item["language"], 13, "mono", INK, limit=pill-39))
        chips = []
        for col, slug in enumerate(item["tech"][:7]):
            x = 45+pill+col*46
            chips.append(f'<g><title>{esc(ICONS[slug]["title"])}</title>' +
                         rect(x, 162, 39, 37, "#F3EEE6", 9, "#0F101256") +
                         card.icon(slug, x+9, 170, 21) + '</g>')
        card.add(group("".join(chips), **{"class": "panel-float"}))
        yield card


def links(config):
    return [
        ("Email", "gmail", f'mailto:{config["email"]}'),
        ("LinkedIn", "linkedin", config["linkedin"]),
        ("GitHub", "github", "https://github.com/" + (quote(config["username"]) if not config["sample"] else "")),
        *((item["name"], item["icon"], item["url"]) for item in config["platforms"]),
    ]


def buttons(config):
    for index, (label, icon, _) in enumerate(links(config)):
        card = Card(f"link-{icon}", label, f"Open {label}", 174, 111)
        color = ACCENTS[index % 4]
        card.add(card.icon(icon, 73, 17, 28, color))
        card.add(card.text(87, 73, label, 16, "bold", INK, "middle", limit=142))
        card.add(rect(38, 87, 98, 7, color, 3, extra=' opacity=".18"'))
        card.add(rect(43, 89, 88, 2, color, 1, extra=' class="link-glow"'))
        card.css.append("""
          @keyframes link-glow{0%,100%{opacity:.65;transform:scaleX(.77)}50%{opacity:1;transform:scaleX(1.1)}}
          .link-glow{transform-origin:87px 90px;animation:link-glow 3.5s ease-in-out infinite}
        """)
        yield card


def footer():
    value = "Thanks for stopping by - let's build something that scales."
    card = Card("footer", "Thanks for stopping by", value, 1280, 92)
    start = round((1280 - width(value, "mono", 20)) / 2)
    card.add(typewriter(card, start, 54, [value], 20, 9, 1160, SAGE))
    return card


def validate(config):
    if not re.fullmatch(r"[A-Za-z\d](?:[A-Za-z\d-]{0,37}[A-Za-z\d])?", config["username"]):
        raise ValueError("username must be a GitHub login")
    if len(config["roles"]) != 4 or not all(role.strip() for role in config["roles"]):
        raise ValueError("roles must contain four nonempty strings")
    if len(config["chat"]) != 4 or any(len(pair) != 2 or not all(line.strip() for line in pair) for pair in config["chat"]):
        raise ValueError("chat must contain four pairs of nonempty messages")
    if len(config["projects"]) != 4 or len(config["platforms"]) != 4:
        raise ValueError("projects and platforms must each contain four entries")
    if tuple(item["icon"] for item in config["platforms"]) != ("leetcode", "codechef", "geeksforgeeks", "hackerrank"):
        raise ValueError("platform icon slugs must be leetcode, codechef, geeksforgeeks, hackerrank in that order")
    if any(p["count"] < 0 or p["goal"] < 1 for p in config["platforms"]):
        raise ValueError("platform counts must be nonnegative and goals positive")
    tool_groups = config.get("tools", TOOLS)
    if len(tool_groups) != 3 or any(len(group_) != 12 for group_ in tool_groups):
        raise ValueError("tools must contain three groups of twelve Simple Icons slugs")
    selected = {icon for group_ in tool_groups for icon in group_}
    selected.update(icon for item in config["projects"] for icon in item["tech"])
    if missing := selected.difference(ICONS):
        raise ValueError(f"Add paths to icons.json for these Simple Icons slugs: {', '.join(sorted(missing))}")
    for url in [config["linkedin"], *(item["url"] for item in config["projects"] + config["platforms"])]:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError(f"Link must use HTTPS: {url}")
    if not re.fullmatch(r"[^\s<>?@]+@[^\s<>?@]+", config["email"]):
        raise ValueError("email must be a single address")
    if any(not item["description"].strip() for item in config["projects"]):
        raise ValueError("project descriptions must be nonempty")


def readme(config, cards):
    by_name = {card.name: card for card in cards}

    def image(name, width_, url=None):
        card = by_name[name]
        markup = f'<img src="profile/cards/{name}.svg" width="{width_}%" alt="{esc(card.title)}" />'
        return f'<a href="{esc(url)}">{markup}</a>' if url else markup

    def row(*items):
        return '<p align="center">\n  ' + "\n  ".join(items) + "\n</p>"

    badge = (
        '<img src="https://komarev.com/ghpvc/?username=' + quote(config["username"]) +
        '&amp;color=FF8A3D&amp;style=flat-square&amp;label=PROFILE+VIEWS" alt="Profile views" />'
    )
    sections = ["<!-- Update profile/config.json and run python profile/render.py --readme. -->"]
    if config["sample"]:
        sections.append("> **Sample profile.** The personal details, GitHub activity, and project cards below are examples.")
    sections.extend([
        row(image("header", 100)),
        row(badge),
        row(image("about", 100)),
        row(image("tech-stack", 100)),
        row(image("github-stats", 49), image("languages", 49)),
        *(row(image(name, 100)) for name in ("streak", "contribution-tetris", "contribution-activity", "trophies", "achievements")),
        "## Competitive Programming",
    ])
    for index in range(0, 4, 2):
        sections.append(row(*(image(f'coding-{item["icon"]}', 49, item["url"])
                              for item in config["platforms"][index:index+2])))
    sections.append("## Pinned Projects")
    for index in range(0, 4, 2):
        sections.append(row(*(image(f"project-{i+1}", 49, config["projects"][i]["url"])
                              for i in range(index,index+2))))
    sections.extend([
        row(*(image(f"link-{icon}", 13.4, url) for _,icon,url in links(config))),
        row(image("footer", 100)),
        "<details>",
        "<summary>Profile card setup</summary>",
        "Edit `profile/config.json` with your own information and set `sample` to `false`. "
        "Replace each project and coding platform URL with your own link. "
        "Run the following commands from the repository root.",
        "```sh\npython -m pip install fonttools pillow\npython profile/render.py --readme\n```",
        "Set `GITHUB_TOKEN` in your local environment for live GitHub statistics. "
        "For scheduled updates, add a `PROFILE_TOKEN` Actions secret if the built-in workflow token "
        "cannot read the GitHub GraphQL user fields. When GitHub statistics, achievements, or "
        "the avatar are unavailable, the affected cards label the example data.",
        "Use `STATIC=1 python profile/render.py` for still SVGs. "
        "GitHub users with reduced motion enabled see the finished composition. "
        "The public profile views badge tracks visits once you publish the README with your username.",
        "</details>",
    ])
    return "\n\n".join(sections) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--readme", action="store_true", help="also regenerate the root README")
    parser.add_argument("--output", type=Path, default=ROOT / "cards", help="SVG output directory")
    args = parser.parse_args()
    config = json.loads((ROOT / "config.json").read_text())
    validate(config)
    username, sample = config["username"], config["sample"]
    data = sample_profile()
    if not sample:
        token = os.getenv("GITHUB_TOKEN")
        if token:
            try:
                data = get_profile(username, token, datetime.now(timezone.utc).date())
            except (OSError, ValueError, KeyError, TypeError) as error:
                print(f"Using sample statistics: {error}", file=sys.stderr)
        else:
            print("Using sample statistics because GITHUB_TOKEN is unset.", file=sys.stderr)
    avatar_image, avatar_label = avatar(data, username, sample)
    earned, achievement_source = achievements(username, sample)
    cards = [
        header(config, data, avatar_image, avatar_label), about(config, avatar_image, avatar_label),
        stack(config), stats(data), languages(data), streak_card(data), tetris(data), activity(data),
        trophy_card(data), achievements_card(earned, achievement_source), *platforms(config),
        *projects(config), *buttons(config), footer(),
    ]
    rendered = [(card.name, card.render()) for card in cards]
    args.output.mkdir(parents=True, exist_ok=True)
    for name, markup in rendered:
        (args.output / f"{name}.svg").write_text(markup, encoding="utf-8")
    if args.readme:
        (ROOT.parent / "README.md").write_text(readme(config, cards), encoding="utf-8")
    print(f"Rendered {len(cards)} cards · {data['source']}")


if __name__ == "__main__":
    main()
