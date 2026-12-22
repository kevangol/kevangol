"""Builds the animated, retro-game style SVG cards in assets/ from live GitHub data.
In GitHub Actions the username is detected automatically.
Preview with sample data:  python generate.py --demo
Cards without any stats:   python generate.py --placeholder
Without GITHUB_TOKEN it reads public data (REST API + contribution calendar).
"""
import base64, datetime as dt, io, json, math, os, random, re, sys, urllib.request
from html import escape
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

ROOT = Path(__file__).parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
A, B = CFG.get("accent") or "#ff3cac", CFG.get("accent2") or "#2de2e6"
BG = CFG.get("background") or "#0b0518"


def mix(c1, c2, t):
    """Blend two hex colours: t=0 gives c1, t=1 gives c2."""
    a, b = (tuple(int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) for c in (c1, c2))
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


GOLD, RED, INK, MUTED = "#ffd23f", "#ff5a4d", "#f4ecff", mix("#ffffff", B, .35)
MUTED = mix(MUTED, BG, .3)
PALETTE = [A, B, GOLD, "#a77bff", "#7dff8a", "#ff9f43"]
LANG_COLORS = {"javascript": "#f1e05a", "typescript": "#3178c6", "html": "#e34c26", "html5": "#e34c26", "css": "#663399",
               "css3": "#663399", "sass": "#a53b70", "scss": "#c6538c", "python": "#3572a5", "shell": "#89e051",
               "java": "#b07219", "go": "#00add8", "rust": "#dea584", "ruby": "#701516", "php": "#4f5d95", "c": "#555555",
               "c++": "#f34b7d", "c#": "#178600", "jupyter notebook": "#da5b0b", "dockerfile": "#384d54", "vue": "#41b883",
               "svelte": "#ff3e00", "kotlin": "#a97bff", "swift": "#f05138", "dart": "#00b4ab", "ejs": "#a91e50", "pug": "#a86454"}
UA = {"User-Agent": "profile-cards"}
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
W = 840

QUERY = """query($u:String!,$c:String){user(login:$u){
 login name bio avatarUrl(size:400) followers{totalCount}
 contributionsCollection{contributionCalendar{totalContributions weeks{contributionDays{contributionCount}}}}
 repositories(first:100,after:$c,ownerAffiliations:OWNER,isFork:false,privacy:PUBLIC,orderBy:{field:STARGAZERS,direction:DESC}){
  totalCount pageInfo{hasNextPage endCursor}
  nodes{name description stargazerCount pushedAt
   languages(first:4,orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}}}"""


def fetch():
    user = CFG.get("username") or os.environ.get("GITHUB_REPOSITORY_OWNER")
    token = os.environ.get("GITHUB_TOKEN")
    if not user:
        sys.exit('Set "username" in config.json (or use --demo).')
    if not token:
        return fetch_public(user)
    u, repos, cur = None, [], None
    while True:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            json.dumps({"query": QUERY, "variables": {"u": user, "c": cur}}).encode(),
            {"Authorization": f"Bearer {token}", "User-Agent": "profile-cards"})
        r = json.load(urllib.request.urlopen(req, timeout=30))
        if r.get("errors") or not r["data"]["user"]:
            sys.exit(f"GitHub API error: {r.get('errors')}")
        page = r["data"]["user"]
        u = u or page
        repos += page["repositories"]["nodes"]
        if not page["repositories"]["pageInfo"]["hasNextPage"]:
            break
        cur = page["repositories"]["pageInfo"]["endCursor"]
    u["repos"] = repos
    img = Image.open(io.BytesIO(urllib.request.urlopen(u["avatarUrl"], timeout=30).read()))
    return u, img.convert("RGBA")


def get(url, raw=False):
    body = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
    return body.decode() if raw else json.loads(body)


def fetch_public(user):
    """Same data without a token: public REST API plus the public contribution calendar.
    Works for local runs (60 API calls an hour is plenty for a personal profile)."""
    api = f"https://api.github.com/users/{user}"
    me = get(api)
    repos = []
    for r in get(api + "/repos?per_page=100&type=owner&sort=pushed"):
        if r["fork"] or r["private"]: continue
        langs = sorted(get(r["languages_url"]).items(), key=lambda kv: -kv[1])[:4]
        repos.append(dict(name=r["name"], description=r["description"], stargazerCount=r["stargazers_count"], pushedAt=r["pushed_at"],
                          languages={"edges": [{"size": s, "node": {"name": l, "color": LANG_COLORS.get(l.lower())}} for l, s in langs]}))
    repos.sort(key=lambda r: r["pushedAt"], reverse=True)  # most stars first, then most recently pushed
    repos.sort(key=lambda r: -r["stargazerCount"])
    html = get(f"https://github.com/users/{user}/contributions", raw=True)
    counts = {k: 0 if v == "No" else int(v.replace(",", "")) for k, v in
              re.findall(r'for="(contribution-day-component-\d+-\d+)"[^>]*>\s*(No|[\d,]+) contribution', html)}
    cols = {}
    for date, cid in re.findall(r'data-date="([\d-]+)" id="(contribution-day-component-(?:\d+)-(?:\d+))"', html):
        row, col = map(int, cid.rsplit("-", 2)[1:])
        cols.setdefault(col, []).append((row, counts.get(cid, 0)))
    weeks = [{"contributionDays": [{"contributionCount": c} for _, c in sorted(cols[k])]} for k in sorted(cols)]
    if not weeks:
        sys.exit("Could not read the contribution calendar from github.com.")
    total = sum(d["contributionCount"] for w in weeks for d in w["contributionDays"])
    u = dict(login=me["login"], name=me["name"], bio=me["bio"], followers={"totalCount": me["followers"]},
             contributionsCollection={"contributionCalendar": {"totalContributions": total, "weeks": weeks}},
             repositories={"totalCount": me["public_repos"]}, repos=repos)
    img = Image.open(io.BytesIO(urllib.request.urlopen(urllib.request.Request(me["avatar_url"], headers=UA), timeout=30).read()))
    return u, img.convert("RGBA")


def demo():
    rnd = random.Random(4)
    now = dt.datetime.now(dt.timezone.utc)
    L = lambda *x: {"edges": [{"size": s, "node": {"name": n, "color": c}} for n, c, s in x]}
    ts, js, py, css = ("TypeScript", "#3178c6"), ("JavaScript", "#f1e05a"), ("Python", "#3572A5"), ("CSS", "#663399")
    def repo(n, d, s, h, l):
        return dict(name=n, description=d, stargazerCount=s, languages=l,
                    pushedAt=(now - dt.timedelta(hours=h)).isoformat())
    repos = [repo("project-one", "One sentence on the problem this project solves for people.", 128, 2, L((*ts, 82), (*css, 18))),
             repo("project-two", "A small command line tool that saves you time.", 74, 30, L((*py, 95), (*js, 5))),
             repo("project-three", "A web app with a clear and useful purpose.", 41, 90, L((*js, 60), (*ts, 25), (*css, 15))),
             repo("project-four", "Something fun you built to learn a new skill.", 19, 400, L((*py, 55), (*ts, 45)))]
    weeks = [{"contributionDays": [{"contributionCount": max(0, int(rnd.gauss(3 + 3 * math.sin(w / 5), 3)))} for _ in range(7)]} for w in range(53)]
    total = sum(d["contributionCount"] for w in weeks for d in w["contributionDays"])
    im = Image.new("RGBA", (400, 400), "#e8c58a"); d = ImageDraw.Draw(im)
    d.ellipse((40, 290, 360, 560), fill="#1b2a3a"); d.ellipse((130, 90, 270, 280), fill="#d9a27c")
    return dict(login="your-username", name="Your Name", bio="I build useful things for the web.", followers={"totalCount": 85},
                contributionsCollection={"contributionCalendar": {"totalContributions": total, "weeks": weeks}},
                repositories={"totalCount": 24}, repos=repos), im


def placeholder():
    """Neutral cards for the first push: no invented numbers or projects."""
    im = Image.new("RGB", (60, 60), "#000")
    ImageDraw.Draw(im).text((30, 30), (CFG.get("name") or "?")[0], fill="#fff", anchor="mm", font=ImageFont.load_default(58))
    return dict(login=os.environ.get("GITHUB_REPOSITORY_OWNER") or CFG.get("username") or "github", name=CFG.get("name"), bio="", followers={"totalCount": 0},
                contributionsCollection={"contributionCalendar": {"totalContributions": 0, "weeks": [{"contributionDays": [{"contributionCount": 0}] * 7}] * 53}},
                repositories={"totalCount": 0}, repos=[]), im.convert("RGBA")


# ---------- small helpers ----------
def e(s): return escape(str(s), quote=True)
def n(v): return f"{round(v, 1):g}"
def cut(s, k): s = " ".join((s or "").split()); return s if len(s) <= k else s[:k - 1].rstrip() + "…"
def short(v):
    if v >= 999_500: return f"{v/1e6:.1f}".rstrip("0").rstrip(".") + "M"
    if v >= 10_000: return f"{round(v/1000)}K"
    return f"{v:,}"
def ago(s):
    h = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(s.replace("Z", "+00:00"))).total_seconds() / 3600
    if h < 24: return "today"
    if h < 720: return f"{int(h//24)}d ago"
    return f"{int(h//720)}mo ago" if h < 8760 else f"{int(h//8760)}y ago"
def wrap(s, k, lines):
    out = [""]
    for w in cut(s, k * lines).split():
        if len(out[-1]) + len(w) + 1 <= k or not out[-1]: out[-1] = (out[-1] + " " + w).strip()
        else: out.append(w)
    if len(out) > lines: out = out[:lines]; out[-1] = cut(out[-1] + " …", k)
    return out
def dark(hex_):
    r, g, b = (int(hex_.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    return .2126 * r + .7152 * g + .0722 * b < 140


# ---------- pixel art ----------
FONT = {
    "A": ".###. #...# #...# ##### #...# #...# #...#", "B": "####. #...# #...# ####. #...# #...# ####.",
    "C": ".###. #...# #.... #.... #.... #...# .###.", "D": "####. #...# #...# #...# #...# #...# ####.",
    "E": "##### #.... #.... ####. #.... #.... #####", "F": "##### #.... #.... ####. #.... #.... #....",
    "G": ".###. #...# #.... #.### #...# #...# .####", "H": "#...# #...# #...# ##### #...# #...# #...#",
    "I": ".###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.", "J": "..### ...#. ...#. ...#. ...#. #..#. .##..",
    "K": "#...# #..#. #.#.. ##... #.#.. #..#. #...#", "L": "#.... #.... #.... #.... #.... #.... #####",
    "M": "#...# ##.## #.#.# #.#.# #...# #...# #...#", "N": "#...# #...# ##..# #.#.# #..## #...# #...#",
    "O": ".###. #...# #...# #...# #...# #...# .###.", "P": "####. #...# #...# ####. #.... #.... #....",
    "Q": ".###. #...# #...# #...# #.#.# #..#. .##.#", "R": "####. #...# #...# ####. #.#.. #..#. #...#",
    "S": ".#### #.... #.... .###. ....# ....# ####.", "T": "##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "U": "#...# #...# #...# #...# #...# #...# .###.", "V": "#...# #...# #...# #...# #...# .#.#. ..#..",
    "W": "#...# #...# #...# #.#.# #.#.# #.#.# .#.#.", "X": "#...# #...# .#.#. ..#.. .#.#. #...# #...#",
    "Y": "#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..", "Z": "##### ....# ...#. ..#.. .#... #.... #####",
    "0": ".###. #...# #..## #.#.# ##..# #...# .###.", "1": "..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.",
    "2": ".###. #...# ....# ...#. ..#.. .#... #####", "3": "##### ...#. ..#.. ...#. ....# #...# .###.",
    "4": "...#. ..##. .#.#. #..#. ##### ...#. ...#.", "5": "##### #.... ####. ....# ....# #...# .###.",
    "6": "..##. .#... #.... ####. #...# #...# .###.", "7": "##### ....# ...#. ..#.. .#... .#... .#...",
    "8": ".###. #...# #...# .###. #...# #...# .###.", "9": ".###. #...# #...# .#### ....# ...#. .##..",
    "-": "..... ..... ..... ##### ..... ..... .....", ".": "..... ..... ..... ..... ..... .##.. .##..",
    ":": "..... .##.. .##.. ..... .##.. .##.. .....", "!": "..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..",
    "?": ".###. #...# ....# ...#. ..#.. ..... ..#..", "/": "....# ....# ...#. ..#.. .#... #.... #....",
    "+": "..... ..#.. ..#.. ##### ..#.. ..#.. .....", "&": ".##.. #..#. #.#.. .#... #.#.# #..#. .##.#",
    "{": "..##. .#... .#... #.... .#... .#... ..##.", "}": ".##.. ...#. ...#. ....# ...#. ...#. .##..",
    ",": "..... ..... ..... ..... .##.. ..#.. .#...", " ": ". . . . . . .",
}
HEART = ".#.#. ##### ##### .###. ..#..".split()
STAR = "..#.. ..#.. ##### .###. .#.#.".split()
GEM = "..#.. .###. ##### .###. ..#..".split()
COIN = "..###.. .#####. ####### ####### ####### .#####. ..###..".split()
SLOT = "....... ....... ...#... ...#... ...#... ....... .......".split()


def coin(x, y, px):
    return sprite(COIN, x, y, px, GOLD) + sprite(SLOT, x, y, px, "#b8860b") + sprite(["..#"], x, y + px, px, "#fff6c2")
TROPHY = "##### ##### .###. ..#.. .###.".split()
CASTLE = ["....##.....", "....#......", "#.#.#...#.#", "###.#...###", "###########", "###########",
          "##.#####.##", "###########", "####...####", "####...####"]


def runs(rows, x, y, px):
    """Pixel rows ('#' = on) to path data, merging horizontal runs."""
    d = []
    for r, row in enumerate(rows):
        c = 0
        while c < len(row):
            if row[c] != "#": c += 1; continue
            s = c
            while c < len(row) and row[c] == "#": c += 1
            d.append(f"M{n(x+s*px)} {n(y+r*px)}h{n((c-s)*px)}v{n(px)}h{n(-(c-s)*px)}z")
    return "".join(d)


def sprite(rows, x, y, px, fill, attrs=""):
    return f'<path d="{runs(rows, x, y, px)}" fill="{fill}"{attrs}/>'


def pw(s, px): return (len(s) * 6 - 1) * px


def ptext(s, x, y, px, fill, anchor="start", attrs=""):
    """Text drawn in a built-in 5x7 pixel font. y is the top edge."""
    s = s.upper()
    x -= {"start": 0, "middle": pw(s, px) / 2, "end": pw(s, px)}[anchor]
    d = "".join(runs(FONT.get(ch, FONT[" "]).split(), x + i * 6 * px, y, px) for i, ch in enumerate(s))
    return f'<path d="{d}" fill="{fill}"{attrs}/>'


def notch(x, y, w, h, c=6):
    """Rectangle with stepped pixel corners."""
    return f"M{n(x+c)} {n(y)}H{n(x+w-c)}V{n(y+c)}H{n(x+w)}V{n(y+h-c)}H{n(x+w-c)}V{n(y+h)}H{n(x+c)}V{n(y+h-c)}H{n(x)}V{n(y+c)}H{n(x+c)}Z"


def pixelate(img, cells, size):
    """Photo to a crisp pixel-art sprite (PNG data URI)."""
    bg = Image.new("RGBA", img.size, "#000"); bg.alpha_composite(img)
    im = ImageOps.fit(bg.convert("RGB"), (cells, cells), Image.LANCZOS)
    im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.25)).enhance(1.15)
    im = im.quantize(28, method=Image.Quantize.MEDIANCUT).convert("RGB").resize((size, size), Image.NEAREST)
    buf = io.BytesIO(); im.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ---------- shared card frame ----------
def card(h, body, css="", title=None, tag=""):
    """Arcade cabinet frame: pixel corners, scanlines, drifting glow, a light running round the border."""
    per = 2 * (W - 4) + 2 * (h - 4)
    head = ""
    if title:
        head = (f'{ptext(title, 31, 25, 3, "#000", attrs=' opacity=".5"')}{ptext(title, 28, 22, 3, A, attrs=" class=\"type\"")}'
                f'<text x="812" y="40" text-anchor="end" font-size="11" letter-spacing="1.5" class="m">{e(tag)}</text>'
                f'<path d="M28 56H812" stroke="{A}" stroke-opacity=".35" stroke-width="2" stroke-dasharray="4 4"/>')
    corners = "".join(f'<rect x="{x}" y="{y}" width="4" height="4" fill="{GOLD}"/>' for x, y in ((10, 10), (W - 14, 10), (10, h - 14), (W - 14, h - 14)))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img">
<defs>
<radialGradient id="g1"><stop stop-color="{A}" stop-opacity=".34"/><stop offset="1" stop-color="{A}" stop-opacity="0"/></radialGradient>
<radialGradient id="g2"><stop stop-color="{B}" stop-opacity=".3"/><stop offset="1" stop-color="{B}" stop-opacity="0"/></radialGradient>
<pattern id="sl" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="#fff" fill-opacity=".035"/></pattern>
<clipPath id="frame"><path d="{notch(2, 2, W - 4, h - 4, 10)}"/></clipPath>
</defs>
<style>
text{{font-family:{MONO}}}
.a{{fill:{A}}} .t{{fill:{INK}}} .m{{fill:{MUTED}}} .g{{fill:{GOLD}}}
.d1{{animation:d1 9s ease-in-out infinite alternate}} .d2{{animation:d2 11s ease-in-out infinite alternate}}
.run{{animation:run 7s linear infinite}}
.in{{animation:in .6s steps(4) both}} .type{{animation:type 1.2s steps(16) both}}
.blink{{animation:blink 1.1s steps(1) infinite}} .pulse{{animation:pulse 1.6s steps(3) infinite}}
.tw{{animation:pulse 2.4s steps(2) infinite}}
@keyframes d1{{to{{transform:translate(220px,40px)}}}} @keyframes d2{{to{{transform:translate(-240px,-50px)}}}}
@keyframes run{{to{{stroke-dashoffset:-{per}}}}}
@keyframes in{{from{{opacity:0;transform:translateY(8px)}}}}
@keyframes type{{from{{clip-path:inset(-8px 100% -8px 0)}}to{{clip-path:inset(-8px 0 -8px 0)}}}}
@keyframes blink{{50%{{opacity:0}}}} @keyframes pulse{{50%{{opacity:.25}}}}
{css}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
</style>
<g clip-path="url(#frame)"><rect width="{W}" height="{h}" fill="{BG}"/>
<ellipse class="d1" cx="150" cy="30" rx="260" ry="170" fill="url(#g1)"/>
<ellipse class="d2" cx="{W-120}" cy="{h-20}" rx="290" ry="190" fill="url(#g2)"/>
<rect width="{W}" height="{h}" fill="url(#sl)"/></g>
<path d="{notch(2, 2, W - 4, h - 4, 10)}" fill="none" stroke="{A}" stroke-opacity=".4" stroke-width="2"/>
<path class="run" d="{notch(2, 2, W - 4, h - 4, 10)}" fill="none" stroke="{A}" stroke-width="3" stroke-dasharray="120 {per-120}"/>
{corners}{head}
{body}
</svg>'''


def bar(x, y, w, h, frac, color, blocks, delay=0):
    """Segmented health-bar style meter that fills block by block."""
    gap, bw = 3, (w - 6 - (blocks - 1) * 3) / blocks
    on = round(frac * blocks)
    segs = "".join(f'<rect class="in" style="animation-delay:{delay+i*.05:.2f}s" x="{n(x+3+i*(bw+gap))}" y="{y+3}" width="{n(bw)}" height="{h-6}" fill="{color}"/>' for i in range(on))
    return f'<path d="{notch(x, y, w, h, 3)}" fill="#000" fill-opacity=".55" stroke="{color}" stroke-opacity=".55" stroke-width="2"/>{segs}'


# ---------- cards ----------
def header(p, img):
    pic = pixelate(img, 40, 160)
    x0 = 236
    px = max(3, min(6, int(390 / pw(p["name"], 1))))
    lvl = "??" if p["sync"] else f'{p["level"]:02d}'
    xp = "SYNCING" if p["sync"] else f'{p["contrib"]:,}/{p["next"]:,}'
    chips, x = "", x0
    for i, l in enumerate((CFG.get("chips") or p["langs"])[:4]):
        w = len(l) * 7.2 + 32
        if x + w > 630: break
        c = PALETTE[i % len(PALETTE)]
        chips += (f'<g class="in" style="animation-delay:{1.4+i*.15:.2f}s"><path d="{notch(x, 208, w, 26, 4)}" fill="{c}" fill-opacity=".12" stroke="{c}" stroke-opacity=".7" stroke-width="2"/>'
                  f'{sprite(GEM, x + 9, 216, 2, c)}<text x="{n(x+24)}" y="225" font-size="12" class="t">{e(l)}</text></g>')
        x += w + 6
    stats = ""
    for i, (k, v) in enumerate((("REPOS", p["nrepos"]), ("FOLLOWERS", p["followers"]), ("BEST STREAK", f'{p["best"]}D'))):
        y = 118 + i * 26
        v = "--" if p["sync"] else short(v) if isinstance(v, int) else v
        stats += f'<g class="in" style="animation-delay:{.8+i*.15:.2f}s"><text x="656" y="{y+10}" font-size="11" class="m">{k}</text>{ptext(str(v), 796, y, 2, INK, "end")}</g>'
    coins = "--" if p["sync"] else short(p["stars"])
    return card(250, f'''<path d="{notch(28, 32, 176, 176, 8)}" fill="#000" stroke="{GOLD}" stroke-width="3"/>
<image x="36" y="40" width="160" height="160" href="{pic}" style="image-rendering:pixelated"/>
<rect class="scanbar" x="36" y="40" width="160" height="6" fill="{A}" fill-opacity=".35"/>
<path d="{notch(20, 22, 40, 22, 4)}" fill="{GOLD}"/>{ptext("P1", 40, 26, 2, BG, "middle")}
<path d="{notch(46, 196, 140, 34, 5)}" fill="{BG}" stroke="{A}" stroke-width="2"/>{ptext("LV " + lvl, 116, 203, 3, A, "middle", ' class="pulse"' if p["sync"] else "")}
<circle class="pulse" cx="{x0+4}" cy="40" r="4" fill="{A}"/><text x="{x0+14}" y="44" font-size="13" class="m in">@{e(p["login"])} · PLAYER 1 · ONLINE</text>
{ptext(p["name"], x0 + px * .6, 60 + px * .6, px, mix(A, BG, .7))}{ptext(p["name"], x0, 60, px, A, attrs=' class="type"')}
<text x="{x0}" y="{78+7*px}" font-size="12" class="t in" style="animation-delay:.6s"><tspan class="g" font-weight="700">CLASS </tspan>{e(cut(p["tagline"], 50))}</text>
{sprite(HEART, x0, 150, 3, RED)}<text x="{x0+22}" y="163" font-size="12" font-weight="700" fill="{RED}">HP</text>{bar(x0 + 48, 146, 200, 20, 1, RED, 10, .9)}
<text x="{x0+258}" y="161" font-size="11" class="m">{e(cut(p["status"], 21))}</text>
{sprite(STAR, x0, 180, 3, GOLD)}<text x="{x0+22}" y="193" font-size="12" font-weight="700" class="g">XP</text>{bar(x0 + 48, 176, 200, 20, p["xpfrac"], GOLD, 10, 1.2)}
<text x="{x0+258}" y="191" font-size="11" class="m">{xp}</text>
{chips}
<path d="{notch(640, 26, 174, 202, 8)}" fill="#000" fill-opacity=".5" stroke="{A}" stroke-opacity=".45" stroke-width="2"/>
<text x="656" y="50" font-size="11" letter-spacing="1.5" class="m">COINS · STARS</text>
<g class="coin">{coin(654, 64, 4)}</g>{ptext(coins, 796, 66, 4, GOLD, "end", ' class="in"')}
<path d="M656 104H798" stroke="{A}" stroke-opacity=".3" stroke-width="2" stroke-dasharray="4 4"/>{stats}
{ptext("PRESS START", 727, 204, 2, A, "middle", ' class="blink"')}''',
        '.coin{transform-box:fill-box;transform-origin:center;animation:coin 1.6s steps(8) infinite}@keyframes coin{50%{transform:scaleX(.15)}}'
        '.scanbar{animation:sb 3s linear infinite}@keyframes sb{from{transform:translateY(0)}to{transform:translateY(154px)}}')


def world(p, img):
    tok = pixelate(img, 16, 32)
    rnd = random.Random(7)
    langs = p["levels"][:6]
    k = len(langs)
    xs = [96 + i * (584 / max(1, k - 1)) for i in range(k)] if k > 1 else [96]
    ys = [236, 152, 222, 140, 210, 150][:k]
    pts = list(zip(xs, ys)) + [(772, 182)]
    d = f"M{n(pts[0][0])} {n(pts[0][1])}"
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        d += f"H{n((x1+x2)/2)}V{n(y2)}H{n(x2)}"
    stars = "".join(f'<rect class="tw" style="animation-delay:{rnd.random()*2.4:.2f}s" x="{rnd.randrange(30, 810)}" y="{rnd.randrange(70, 250)}" width="2" height="2" fill="{INK}" fill-opacity="{rnd.choice((.4, .6, .9))}"/>' for _ in range(70))
    planet = ""
    for gy in range(-6, 7):
        for gx in range(-6, 7):
            if gx * gx + gy * gy <= 38:
                c = B if gx + gy < -2 else mix(B, BG, .45) if gx + gy < 4 else mix(B, BG, .7)
                planet += f'<rect x="{760+gx*4}" y="{98+gy*4}" width="4" height="4" fill="{c}"/>'
    ring = sprite(["#" * 24], 712, 102, 4, GOLD, ' fill-opacity=".55"') + sprite(["#" * 16], 728, 106, 4, GOLD, ' fill-opacity=".25"')
    def hills(base, amp, step, fill, seed):
        r = random.Random(seed); y = base; s = f"M24 330V{base}"
        for x in range(24, 818, step):
            y = max(base - amp, min(base, y + r.choice((-step, 0, step)) // 2)); s += f"H{x}V{y}"
        return f'<path d="{s}H816V330Z" fill="{fill}"/>'
    nodes = ""
    for i, ((x, y), (name, pct, col)) in enumerate(zip(pts, langs)):
        ink = INK if dark(col) else BG
        nodes += (f'<g class="node" style="animation-delay:{i*.3:.1f}s"><path d="{notch(x-18, y-18, 36, 36, 6)}" fill="{col}" stroke="{BG}" stroke-width="3"/>'
                  f'<path d="{notch(x-22, y-22, 44, 44, 7)}" fill="none" stroke="{col}" stroke-opacity=".5" stroke-width="2"/>{ptext(str(i+1), x, y - 10, 3, ink, "middle")}</g>'
                  f'<text x="{n(x)}" y="{y+40}" text-anchor="middle" font-size="12" font-weight="700" class="t">{e(cut(name, 14))}</text>'
                  f'<text x="{n(x)}" y="{y+54}" text-anchor="middle" font-size="11" class="a">{"LV " + str(i+1) if pct is None else f"{pct}%"}</text>')
    cx, cy = pts[-1]
    coins = "".join(f'<g class="pulse" style="animation-delay:{i*.4:.1f}s">{coin((x1+x2)/2 - 7, min(y1, y2) - 34, 2)}</g>' for i, ((x1, y1), (x2, y2)) in enumerate(zip(pts, pts[1:])))
    dur = 2 * len(pts)
    return card(364, f'''<clipPath id="scene"><path d="{notch(24, 66, 792, 264, 8)}"/></clipPath>
<g clip-path="url(#scene)"><rect x="24" y="66" width="792" height="264" fill="{mix(BG, "#000000", .45)}"/>{stars}<g class="float">{planet}{ring}</g>
{hills(292, 40, 16, mix(B, BG, .85), 3)}{hills(314, 24, 12, mix(A, BG, .82), 5)}</g>
<path d="{notch(24, 66, 792, 264, 8)}" fill="none" stroke="{A}" stroke-opacity=".35" stroke-width="2"/>
<path d="{d}" fill="none" stroke="#000" stroke-opacity=".6" stroke-width="8"/>
<path class="march" d="{d}" fill="none" stroke="{INK}" stroke-opacity=".55" stroke-width="4" stroke-dasharray="8 8"/>
{coins}{nodes}
<text x="{n(pts[0][0])}" y="{pts[0][1]-30}" text-anchor="middle" font-size="10" letter-spacing="1.5" class="m">START</text>
<g class="node">{sprite(CASTLE, cx - 22, cy - 30, 4, GOLD)}</g>
<text x="{cx}" y="{cy+28}" text-anchor="middle" font-size="12" font-weight="700" class="g">NEXT BUILD</text>
<text x="{cx}" y="{cy+42}" text-anchor="middle" font-size="11" class="m">??? </text>
<g><animateMotion dur="{dur}s" repeatCount="indefinite" path="{d}"/>
<g class="bob"><path d="{notch(-19, -60, 38, 38, 5)}" fill="{BG}" stroke="{GOLD}" stroke-width="3"/>
<image x="-16" y="-57" width="32" height="32" href="{tok}" style="image-rendering:pixelated"/>
<path d="M-5 -22h10l-5 6z" fill="{GOLD}"/></g></g>
<text x="28" y="350" font-size="12" class="m">I'm the player · my languages are the levels · the castle is whatever I ship next</text>
{ptext("WORLD 1-1", 812, 341, 2, A, "end", ' class="blink"')}''',
        '.march{animation:march 1s linear infinite}@keyframes march{to{stroke-dashoffset:-16}}'
        '.node{animation:hop 1.8s steps(2) infinite}@keyframes hop{50%{transform:translateY(-3px)}}'
        '.bob{animation:hop .5s steps(2) infinite}.float{animation:fl 6s steps(6) infinite alternate}@keyframes fl{to{transform:translateY(8px)}}',
        "WORLD MAP", "LANGUAGES = LEVELS · BY CODE SIZE")


def activity(p):
    weeks = p["weeks"][-53:]; top = max([v for w in weeks for v in w] + [1]); cells = ""
    for i, w in enumerate(weeks):
        cells += f'<g class="in" style="animation-delay:{i*.02:.2f}s">'
        for j, v in enumerate(w):
            x, y = 28 + i * 10.6, 74 + j * 10.6
            if not v:
                cells += f'<rect x="{n(x)}" y="{n(y)}" width="8.6" height="8.6" fill="{A}" fill-opacity=".07"/>'; continue
            q = v / top
            col, op = (GOLD, 1) if q >= .75 else (A, .3 + .7 * math.sqrt(q / .75))
            hot = f' class="wave" style="animation-delay:{i*.08:.2f}s"' if q >= .4 else ""
            cells += f'<rect{hot} x="{n(x)}" y="{n(y)}" width="8.6" height="8.6" fill="{col}" fill-opacity="{op:.2f}"/>'
        cells += "</g>"
    legend = "".join(f'<rect x="{n(76+i*13)}" y="160" width="9" height="9" fill="{c}" fill-opacity="{o}"/>' for i, (c, o) in enumerate(((A, .07), (A, .35), (A, .65), (A, 1), (GOLD, 1))))
    box = ""
    vals = (("TOTAL XP", p["contrib"]), ("ACTIVE DAYS", p["active"]), ("BEST STREAK", p["best"]), ("CURRENT", p["cur"]))
    for i, (k, v) in enumerate(vals):
        x, y = 610 + (i % 2) * 104, 70 + (i // 2) * 76
        val = "--" if p["sync"] else short(v)
        box += (f'<g class="in" style="animation-delay:{.4+i*.15:.2f}s"><path d="{notch(x, y, 98, 68, 5)}" fill="#000" fill-opacity=".5" stroke="{A if i % 3 else GOLD}" stroke-opacity=".6" stroke-width="2"/>'
                f'<text x="{x+10}" y="{y+20}" font-size="10" letter-spacing="1" class="m">{k}</text>{ptext(val, x + 10, y + 32, 3 if pw(val, 3) <= 80 else 2, GOLD if i == 0 else INK)}</g>')
    ach = "SYNCING QUEST DATA..." if p["sync"] else f'ACHIEVEMENT · {p["active"]} days in the arena this year'
    return card(236, f'''{cells}<text x="28" y="168" font-size="10" class="m">LESS</text>{legend}<text x="144" y="168" font-size="10" class="m">MORE</text>
<g class="in" style="animation-delay:1s">{sprite(TROPHY, 28, 194, 3, GOLD)}<text x="50" y="207" font-size="12.5" class="t">{e(ach)}</text></g>{box}''',
        '.wave{animation:wave 4.2s steps(3) infinite}@keyframes wave{0%,30%,100%{fill-opacity:1}12%{fill:' + INK + '}}',
        "QUEST LOG", "CONTRIBUTIONS · LAST 53 WEEKS")


def projects(p):
    items, body = p["projects"], ""
    for i, r in enumerate(items):
        x, y = 24 + (i % 2) * 402, 70 + (i // 2) * 164
        ed = r["languages"]["edges"]; tot = sum(q["size"] for q in ed) or 1
        blocks, segs, bx = 24, "", 0
        for q in ed:
            m = round(blocks * q["size"] / tot)
            for _ in range(m):
                if bx < blocks: segs += f'<rect x="{x+18+bx*14.8:.1f}" y="{y+128}" width="12" height="8" fill="{e(q["node"]["color"] or A)}"/>'; bx += 1
        desc = "".join(f'<text x="{x+18}" y="{y+70+j*18}" font-size="12.5" class="t">{e(l)}</text>' for j, l in enumerate(wrap(r["description"] or "No description yet", 46, 2)))
        lang = ed[0]["node"]["name"] if ed else ""
        body += f'''<g class="in" style="animation-delay:{.2+i*.18:.2f}s"><path d="{notch(x, y, 390, 150, 8)}" fill="#000" fill-opacity=".55" stroke="{A}" stroke-opacity=".45" stroke-width="2"/>
<path class="glow" style="animation-delay:{i*1.2:.1f}s" d="{notch(x, y, 390, 150, 8)}" fill="none" stroke="{GOLD}" stroke-width="2"/>
{ptext(f"QUEST {i+1:02d}", x + 18, y + 16, 2, GOLD)}{coin(x + 300, y + 15, 2)}<text x="{x+372}" y="{y+28}" text-anchor="end" font-size="12" font-weight="700" class="g">{short(r["stargazerCount"])}</text>
<text x="{x+18}" y="{y+50}" font-size="17" font-weight="700" class="a">{e(cut(r["name"], 30))}<tspan class="blink">_</tspan></text>{desc}
<text x="{x+18}" y="{y+118}" font-size="11" class="m">LAST PLAYED {ago(r["pushedAt"]).upper()}</text>
<text x="{x+372}" y="{y+118}" text-anchor="end" font-size="11" class="m">{e(lang)}</text>{segs}</g>'''
    h = 70 + max(1, math.ceil(len(items) / 2)) * 164 + 6
    if not items:
        body = ptext("SYNCING QUESTS..." if p["sync"] else "NO QUESTS YET", 420, 104, 3, A, "middle", ' class="blink"') + '<text x="420" y="150" text-anchor="middle" font-size="12" class="m">INSERT COIN TO CONTINUE</text>'
    return card(h, body, '.glow{animation:glow 4.8s steps(4) infinite}@keyframes glow{0%,50%,100%{stroke-opacity:0}25%{stroke-opacity:.9}}',
                "SIDE QUESTS", "" if p["sync"] else f"{len(items)} ACTIVE · REWARDS = STARS")


def skills():
    rows, y, k, total = "", 70, 0, sum(len(v) for v in CFG["skills"].values())
    for ci, (cat, names) in enumerate(CFG["skills"].items()):
        col = PALETTE[ci % len(PALETTE)]
        rows += f'<g class="in" style="animation-delay:{ci*.08:.2f}s">{sprite(GEM, 28, y + 9, 2, col)}{ptext(cat, 44, y + 8, 2, col)}</g>'
        x = 220
        for s in names:
            w = len(s) * 7.6 + 36
            if x + w > 812: x = 220; y += 38
            rows += (f'<g class="in" style="animation-delay:{.2+k*.05:.2f}s"><path d="{notch(x, y, w, 30, 5)}" fill="{col}" fill-opacity=".1" stroke="{col}" stroke-opacity=".6" stroke-width="2"/>'
                     f'<path class="glint" style="animation-delay:{k*.22:.2f}s" d="{notch(x, y, w, 30, 5)}" fill="{col}" fill-opacity=".28" stroke="{INK}" stroke-width="2"/>'
                     f'{sprite(["##", "##"], x + 10, y + 12, 3, col)}<text x="{n(x+24)}" y="{y+20}" font-size="12.5" class="t">{e(s)}</text></g>')
            x += w + 8; k += 1
        y += 44
    return card(y + 8, rows, '.glint{animation:glint 5.3s steps(2) infinite both}@keyframes glint{0%,24%,100%{opacity:0}10%{opacity:1}}',
                "INVENTORY", f"{total} ITEMS EQUIPPED")


def lines_of(s, k):
    """Word-wrap s into lines of at most k characters (no truncation)."""
    out = [""]
    for w in " ".join((s or "").split()).split():
        if len(out[-1]) + len(w) + 1 <= k or not out[-1]: out[-1] = (out[-1] + " " + w).strip()
        else: out.append(w)
    return out


ARROW = "##### .###. ..#..".split()


def bio(p, img):
    """RPG dialogue box: the character introduces themselves."""
    cfg = CFG["bio"]
    pic = pixelate(img, 28, 112)
    intro = lines_of(cfg.get("intro"), 78)
    y, body = 104, ""
    for i, l in enumerate(intro):
        body += f'<text x="180" y="{y}" font-size="13" class="t type" style="animation-delay:{.3+i*.5:.1f}s">{e(l)}</text>'; y += 20
    y += 14
    body += f'<text x="180" y="{y}" font-size="10" letter-spacing="2" class="g in" style="animation-delay:{.4+len(intro)*.5:.1f}s">PERKS UNLOCKED</text>'
    for i, perk in enumerate(cfg.get("perks", [])):
        y += 22; c = PALETTE[i % len(PALETTE)]
        body += (f'<g class="in" style="animation-delay:{.6+len(intro)*.5+i*.2:.1f}s">{sprite(GEM, 180, y - 9, 2, c)}'
                 f'<text x="196" y="{y}" font-size="12.5" class="t">{e(cut(perk, 84))}</text></g>')
    box = y + 22 - 74
    h = max(74 + box, 250) + 18
    return card(h, f'''<path d="{notch(28, 74, 124, 124, 6)}" fill="#000" stroke="{GOLD}" stroke-width="3"/>
<image x="34" y="80" width="112" height="112" href="{pic}" style="image-rendering:pixelated"/>
<path d="{notch(28, 206, 124, 28, 4)}" fill="{A}"/>{ptext(p["name"].split()[0], 90, 213, 2, BG, "middle")}
<path d="{notch(164, 74, 648, box, 8)}" fill="#000" fill-opacity=".55" stroke="{INK}" stroke-opacity=".7" stroke-width="3"/>
<path d="M152 120h12v12h-12z" fill="{INK}" fill-opacity=".7"/>{body}
<g class="blink">{sprite(ARROW, 790, 74 + box - 18, 3, GOLD)}</g>''', "", "CHARACTER BIO", "TALKING TO NPC · " + p["name"].upper())


def missions(p):
    items = CFG.get("missions", [])
    body = ""
    for i, m in enumerate(items):
        y = 72 + i * 44
        loader = "".join(f'<rect class="ld" style="animation-delay:{j*.15+i*.1:.2f}s" x="{716+j*12}" y="{y+13}" width="8" height="8" fill="{GOLD}"/>' for j in range(6))
        body += (f'<g class="in" style="animation-delay:{.2+i*.15:.2f}s"><path d="{notch(28, y, 784, 34, 5)}" fill="#000" fill-opacity=".5" stroke="{A}" stroke-opacity=".5" stroke-width="2"/>'
                 f'<g class="blink" style="animation-delay:{i*.3:.1f}s">{ptext("!", 46, y + 10, 2, GOLD)}</g>{ptext(f"M{i+1}", 62, y + 10, 2, A)}'
                 f'<text x="96" y="{y+22}" font-size="13" class="t">{e(cut(m, 66))}</text>'
                 f'<text x="706" y="{y+22}" text-anchor="end" font-size="10" letter-spacing="1.5" class="m">IN PROGRESS</text>{loader}</g>')
    return card(72 + len(items) * 44 + 12, body, '.ld{animation:ld 1.2s steps(1) infinite}@keyframes ld{0%,50%{opacity:1}51%,100%{opacity:.15}}',
                "CURRENT MISSIONS", f"MAIN QUEST LINE · {len(items)} ACTIVE")


def coop(p):
    cfg = CFG.get("coop", {})
    text = "".join(f'<text x="28" y="{132+i*19}" font-size="13" class="t type" style="animation-delay:{.4+i*.4:.1f}s">{e(l)}</text>' for i, l in enumerate(lines_of(cfg.get("text"), 66)[:5]))
    contact = (cfg.get("contact") or p["contact"]).upper()
    bw = pw(contact, 2) + 52
    digits = "".join(ptext(str(9 - i), 0, i * 70 + 4, 8, GOLD) for i in range(10))
    quote = cfg.get("quote")
    rule = f'<path d="M28 278H812" stroke="{A}" stroke-opacity=".35" stroke-width="2" stroke-dasharray="4 4"/>' if quote else ""
    q = f'<text x="420" y="302" text-anchor="middle" font-size="12" font-style="italic" class="m">“{e(cut(quote, 90))}” — {e(cfg.get("author", ""))}</text>' if quote else ""
    return card(322 if quote else 280, f'''{ptext("JOIN AS PLAYER 2", 28, 80, 4, B, attrs=' class="type"')}
{text}
<g class="in" style="animation-delay:1.6s"><path d="{notch(28, 224, bw, 36, 6)}" fill="{GOLD}"/>{sprite(["#..", "##.", "###", "##.", "#.."], 42, 234, 3, BG)}{ptext(contact, 64, 235, 2, BG)}</g>
<path d="{notch(588, 72, 224, 188, 8)}" fill="#000" fill-opacity=".55" stroke="{A}" stroke-opacity=".6" stroke-width="2"/>
{ptext("CONTINUE?", 700, 90, 3, A, "middle")}
<svg x="680" y="122" width="40" height="64" overflow="hidden"><g class="cd">{digits}</g></svg>
{ptext("INSERT COIN", 700, 206, 2, INK, "middle", ' class="blink"')}{coin(641, 232, 2)}<text x="662" y="244" font-size="11" class="m">FREE PLAY · CREDITS ∞</text>
{rule}{q}''',
        '.cd{animation:cd 10s steps(10) infinite}@keyframes cd{to{transform:translateY(-700px)}}',
        "CO-OP MODE", "MULTIPLAYER · OPEN LOBBY")


BUG1 = ["#......#", ".#....#.", "..####..", ".##..##.", "########", "########", "#.#..#.#"]
BUG2 = ["#......#", ".#....#.", "..####..", ".##..##.", "########", "########", ".#.##.#."]
BUG_EYES = ["........", "........", "........", "..#..#..", "........", "........", "........"]
CLOUD = ["...####.....", ".########.##", "############", ".##########."]


def game(p, img):
    """Auto-playing side-scroller demo. Everything is timed from one clock so jumps line up with obstacles."""
    T, F = 16.0, .84                       # loop length (s), share of it spent scrolling
    SX, Y0, Y1, GY = 24, 66, 300, 268      # scene left, top, bottom, ground line
    VW, HX, HH, JH, DJ = 792, 170, 48, 64, .72   # view width, hero x in view, hero height, jump height, jump time
    G = 2500                               # goal portal (world x)
    D = G - 30 - HX                        # scroll distance
    v = D / (T * F)                        # px per second
    WW = D + VW
    pc = lambda t: f"{max(0, min(100, t / T * 100)):.3f}"
    when = lambda wx: (wx - HX - 14) / v  # time the hero's centre reaches world x
    pits = [(1080, 1160), (2080, 2160)]
    bugs = [560, 1700, 1880, 2300]
    blocks = [(820, True), (1380, False), (1412, True), (1444, False)]
    jumps = [(b - 50, "stomp", b) for b in bugs] + [(820 + 14, "bump", 820), (1412 + 14, "bump", 1412)] + [((a + b) / 2, "pit", a) for a, b in pits]
    jumps.sort()

    css, world_ = [], []
    # hero vertical motion: a parabola sampled at five points per jump
    pts = [(0, 0)]
    for xc, kind, ox in jumps:
        ts = when(xc) - DJ / 2
        pts += [(ts, 0), (ts + DJ * .25, -JH * .75), (ts + DJ * .5, -JH), (ts + DJ * .75, -JH * .75), (ts + DJ, 0)]
    pts.append((T, 0))
    css.append("@keyframes hy{" + "".join(f"{pc(t)}%{{transform:translateY({y:.1f}px)}}" for t, y in pts) + "}")
    end = T * F
    css.append(f"@keyframes hx{{0%,{pc(end)}%{{transform:translateX(0);opacity:1}}{pc(end+.9)}%{{transform:translateX(52px);opacity:1}}{pc(end+1.2)}%,100%{{transform:translateX(52px);opacity:0}}}}")
    css.append(f"@keyframes ws{{0%{{transform:translateX(0)}}{pc(end)}%,100%{{transform:translateX(-{D}px)}}}}")
    for k, f in (("ws1", .25), ("ws2", .5)):
        css.append(f"@keyframes {k}{{0%{{transform:translateX(0)}}{pc(end)}%,100%{{transform:translateX(-{D*f:.0f}px)}}}}")
    css.append("@keyframes fo{0%{opacity:1}2%,96%{opacity:0}100%{opacity:1}}")
    css.append(f"@keyframes sc{{0%,{pc(end+1.1)}%{{opacity:0}}{pc(end+1.3)}%,95%{{opacity:1}}100%{{opacity:0}}}}")

    # ground with pits
    segs, x = [], 0
    for a, b in pits: segs.append((x, a)); x = b
    segs.append((x, WW + 40))
    for a, b in segs:
        world_.append(f'<rect x="{SX+a}" y="{GY}" width="{b-a}" height="{Y1-GY+4}" fill="url(#brick)"/><rect x="{SX+a}" y="{GY}" width="{b-a}" height="4" fill="{A}"/>')
    # start sign and some scenery
    world_.append(f'<rect x="{SX+96}" y="{GY-40}" width="4" height="40" fill="{MUTED}"/><path d="{notch(SX+70, GY-62, 56, 24, 4)}" fill="{B}"/>{ptext("START", SX+98, GY-56, 1.6, BG, "middle")}')
    for i, (a, b) in enumerate(pits):
        world_.append(f'<g class="blink" style="animation-delay:{i*.5}s">{ptext("!", SX+a-40, GY-30, 2, GOLD)}</g>')
    # blocks and their coins
    for i, (bx, has) in enumerate(blocks):
        by = GY - HH - JH - 28
        world_.append(f'<g class="bk{i}"><path d="{notch(SX+bx, by, 28, 28, 3)}" fill="{GOLD}" stroke="#b8860b" stroke-width="2"/>{ptext("{}", SX+bx+14, by+7, 2, "#7a4a00", "middle")}</g>')
        if has:
            tp = when(bx + 14)
            css.append(f"@keyframes bk{i}{{0%,{pc(tp-.01)}%,{pc(tp+.18)}%,100%{{transform:translateY(0)}}{pc(tp+.08)}%{{transform:translateY(-6px)}}}}.bk{i}{{animation:bk{i} {T}s linear infinite}}")
            css.append(f"@keyframes cn{i}{{0%,{pc(tp)}%{{opacity:0;transform:translateY(0)}}{pc(tp+.05)}%{{opacity:1}}{pc(tp+.45)}%{{opacity:1;transform:translateY(-38px)}}{pc(tp+.7)}%,100%{{opacity:0;transform:translateY(-46px)}}}}.cn{i}{{animation:cn{i} {T}s linear infinite}}")
            world_.append(f'<g class="cn{i}" opacity="0">{coin(SX+bx+7, by-18, 2)}</g>')
    # bugs that get stomped
    for i, bx in enumerate(bugs):
        ts = when(bx)
        css.append(f"@keyframes bg{i}{{0%,{pc(ts)}%{{transform:scaleY(1);opacity:1}}{pc(ts+.08)}%{{transform:scaleY(.25);opacity:1}}{pc(ts+.5)}%,100%{{transform:scaleY(.25);opacity:0}}}}"
                   f".bg{i}{{transform-box:fill-box;transform-origin:center bottom;animation:bg{i} {T}s linear infinite}}"
                   f"@keyframes pt{i}{{0%,{pc(ts)}%{{opacity:0;transform:translateY(0)}}{pc(ts+.05)}%{{opacity:1}}{pc(ts+.8)}%,100%{{opacity:0;transform:translateY(-30px)}}}}.pt{i}{{animation:pt{i} {T}s linear infinite}}")
        x0, y0 = SX + bx - 12, GY - 21
        world_.append(f'<g class="bg{i}"><g class="f1">{sprite(BUG1, x0, y0, 3, "#a77bff")}</g><g class="f2">{sprite(BUG2, x0, y0, 3, "#a77bff")}</g>{sprite(BUG_EYES, x0, y0, 3, INK)}</g>'
                      f'<g class="pt{i}" opacity="0">{ptext("+100", SX+bx, GY-56, 1.6, INK, "middle")}</g>')
    # goal portal
    world_.append(f'<path d="{notch(SX+G, GY-96, 44, 96, 6)}" fill="{mix(B, BG, .6)}" stroke="{B}" stroke-width="3"/>'
                  + "".join(f'<rect class="pl" style="animation-delay:{k*.15:.2f}s" x="{SX+G+8}" y="{GY-86+k*14}" width="28" height="6" fill="{B}"/>' for k in range(6))
                  + f'{ptext("SHIP IT", SX+G+22, GY-118, 2, GOLD, "middle")}')

    rnd = random.Random(11)
    clouds = "".join(sprite(CLOUD, SX + x, rnd.randrange(Y0 + 30, Y0 + 90), 4, INK, ' fill-opacity=".12"') for x in range(40, int(WW * .25) + VW, 230))
    hills = ""
    for x in range(0, int(WW * .5) + VW, 180):
        w, h = rnd.choice(((120, 40), (160, 60), (100, 30)))
        hills += f'<path d="M{SX+x} {GY}V{GY-h*.5}H{SX+x+w*.15}V{GY-h*.8}H{SX+x+w*.3}V{GY-h}H{SX+x+w*.7}V{GY-h*.8}H{SX+x+w*.85}V{GY-h*.5}H{SX+x+w}V{GY}Z" fill="{mix(B, BG, .82)}"/>'
    stars = "".join(f'<rect class="tw" style="animation-delay:{rnd.random()*2:.2f}s" x="{rnd.randrange(30, 810)}" y="{rnd.randrange(Y0+24, Y0+110)}" width="2" height="2" fill="{INK}" fill-opacity=".6"/>' for _ in range(40))
    tok = pixelate(img, 14, 28)
    hero = (f'<g transform="translate({SX+HX} {GY-HH})"><g class="hx"><g class="hy">'
            f'<path d="{notch(-2, -2, 32, 32, 4)}" fill="{BG}" stroke="{GOLD}" stroke-width="2"/><image x="0" y="0" width="28" height="28" href="{tok}" style="image-rendering:pixelated"/>'
            f'<rect x="5" y="30" width="18" height="11" fill="{A}"/><rect x="1" y="31" width="4" height="7" fill="{A}"/><rect x="23" y="31" width="4" height="7" fill="{A}"/>'
            f'<g class="f1"><rect x="6" y="41" width="6" height="7" fill="{B}"/><rect x="16" y="41" width="6" height="7" fill="{B}"/></g>'
            f'<g class="f2"><rect x="9" y="41" width="6" height="7" fill="{B}"/><rect x="13" y="41" width="6" height="5" fill="{B}"/></g></g></g></g>')
    hud = (f'{ptext("KEVAN", 40, Y0+12, 2, A)}{coin(120, Y0+11, 2)}{ptext("X " + ("--" if p["sync"] else short(p["stars"])), 138, Y0+12, 2, INK)}'
           f'{ptext("COMMITS " + ("--" if p["sync"] else short(p["contrib"])), 420, Y0+12, 2, INK, "middle")}'
           f'{ptext("STAGE 1-1", 800, Y0+12, 2, GOLD, "end")}')
    clear = (f'<g class="sc" opacity="0"><path d="{notch(250, 120, 340, 92, 8)}" fill="{BG}" fill-opacity=".85" stroke="{GOLD}" stroke-width="3"/>'
             f'{ptext("STAGE CLEAR!", 420, 136, 4, GOLD, "middle")}{ptext("LOADING STAGE 1-2...", 420, 180, 2, INK, "middle")}</g>')
    return card(316, f'''<defs><pattern id="brick" width="32" height="16" patternUnits="userSpaceOnUse"><rect width="32" height="16" fill="{mix(A, BG, .72)}"/>
<path d="M0 .5H32M0 8.5H32M.5 0V8M16.5 8V16" stroke="{mix(A, BG, .45)}" stroke-width="1"/></pattern>
<linearGradient id="sky" x2="0" y2="1"><stop stop-color="{mix(BG, "#000000", .4)}"/><stop offset="1" stop-color="{mix(A, BG, .78)}"/></linearGradient>
<clipPath id="stage"><path d="{notch(SX, Y0, VW, Y1 - Y0, 8)}"/></clipPath></defs>
<g clip-path="url(#stage)"><rect x="{SX}" y="{Y0}" width="{VW}" height="{Y1-Y0}" fill="url(#sky)"/>{stars}
<g class="ws1">{clouds}</g><g class="ws2">{hills}</g>
<g class="ws">{"".join(world_)}</g>{hero}{clear}
<rect class="fo" x="{SX}" y="{Y0}" width="{VW}" height="{Y1-Y0}" fill="#000" opacity="0"/></g>
<path d="{notch(SX, Y0, VW, Y1 - Y0, 8)}" fill="none" stroke="{A}" stroke-opacity=".45" stroke-width="2"/>{hud}''',
        "".join(css) + f".hy{{animation:hy {T}s linear infinite}}.hx{{animation:hx {T}s linear infinite}}.ws{{animation:ws {T}s linear infinite}}"
        f".ws1{{animation:ws1 {T}s linear infinite}}.ws2{{animation:ws2 {T}s linear infinite}}.fo{{animation:fo {T}s linear infinite}}.sc{{animation:sc {T}s linear infinite}}"
        ".f1{animation:fa .3s steps(1) infinite}.f2{animation:fb .3s steps(1) infinite}@keyframes fa{50%{opacity:0}}@keyframes fb{0%{opacity:0}50%{opacity:1}}"
        ".pl{animation:pulse 1s steps(2) infinite}",
        "BONUS STAGE", "AUTO-PLAY DEMO · SIT BACK AND WATCH")


def streaks(weeks):
    days = [v for w in weeks for v in w]
    best = run = 0
    for v in days:
        run = run + 1 if v else 0; best = max(best, run)
    cur, tail = 0, days[:-1] if days and not days[-1] else days  # today may not be over yet
    for v in reversed(tail):
        if not v: break
        cur += 1
    return best, cur


def main():
    sync = "--placeholder" in sys.argv
    u, img = placeholder() if sync else demo() if "--demo" in sys.argv else fetch()
    if CFG.get("avatar"):  # a local picture replaces the GitHub avatar
        img = Image.open(ROOT / CFG["avatar"]).convert("RGBA")
    if CFG.get("avatar_crop"):  # [left, top, right, bottom] in pixels, e.g. around the face
        img = img.crop(tuple(CFG["avatar_crop"]))
    size, color = {}, {}
    for r in u["repos"]:
        for q in r["languages"]["edges"]:
            size[q["node"]["name"]] = size.get(q["node"]["name"], 0) + q["size"]; color[q["node"]["name"]] = q["node"]["color"]
    langs = sorted(size, key=size.get, reverse=True)
    tot = sum(size.values()) or 1
    if langs:
        levels = [(l, max(1, round(size[l] * 100 / tot)), color.get(l) or LANG_COLORS.get(l.lower(), PALETTE[i % 6])) for i, l in enumerate(langs)]
    else:  # no repo data yet: use the languages from config, without percentages
        levels = [(l, None, LANG_COLORS.get(l.lower(), PALETTE[i % 6])) for i, l in enumerate(CFG.get("skills", {}).get("Languages", []))] or [("Code", None, A)]
    cal = u["contributionsCollection"]["contributionCalendar"]
    weeks = [[d["contributionCount"] for d in w["contributionDays"]] for w in cal["weeks"]]
    contrib = cal["totalContributions"]
    level = int(math.sqrt(contrib / 4)) + 1  # XP curve: level L needs 4*L^2 contributions this year
    lo, hi = 4 * (level - 1) ** 2, 4 * level ** 2
    best, cur = streaks(weeks)
    want = [x.lower() for x in CFG.get("projects", [])]
    by = {r["name"].lower(): r for r in u["repos"]}
    chosen = [by[x] for x in want if x in by] or [r for r in u["repos"] if r["name"].lower() != u["login"].lower()]
    p = dict(sync=sync, login=u["login"], name=CFG.get("name") or u["name"] or u["login"], tagline=CFG.get("tagline") or u["bio"] or "Welcome to my profile",
             status=CFG.get("status") or "Online", contact=CFG.get("contact") or f'github.com/{u["login"]}', langs=langs, levels=levels,
             stars=sum(r["stargazerCount"] for r in u["repos"]), nrepos=u["repositories"]["totalCount"], followers=u["followers"]["totalCount"],
             contrib=contrib, level=level, next=hi, xpfrac=0 if sync else (contrib - lo) / (hi - lo), best=best, cur=cur,
             active=min(365, sum(d > 0 for w in weeks for d in w)), weeks=weeks, projects=chosen[:4])
    out = ROOT / "assets"; out.mkdir(exist_ok=True)
    cards = dict(header=header(p, img), world=world(p, img), activity=activity(p), projects=projects(p))
    if CFG.get("skills"): cards["skills"] = skills()
    if CFG.get("bio"): cards["bio"] = bio(p, img)
    if CFG.get("missions"): cards["missions"] = missions(p)
    if CFG.get("coop"): cards["coop"] = coop(p)
    cards["game"] = game(p, img)
    for name, svg in cards.items():
        (out / f"{name}.svg").write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
