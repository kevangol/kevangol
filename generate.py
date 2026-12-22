"""Builds the animated SVG cards in assets/ from live GitHub data.
In GitHub Actions the username is detected automatically.
Preview with sample data:  python generate.py --demo
Cards without any stats:   python generate.py --placeholder
"""
import base64, datetime as dt, io, json, math, os, random, sys, urllib.request
from html import escape
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
A, B = CFG.get("accent") or "#22e36b", CFG.get("accent2") or "#14b8a6"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"
SANS = "-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"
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
    if not user or not token:
        sys.exit("Need GITHUB_TOKEN and a username (or use --demo).")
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


def demo():
    rnd = random.Random(4)
    now = dt.datetime.now(dt.timezone.utc)
    L = lambda *x: {"edges": [{"size": s, "node": {"name": n, "color": c}} for n, c, s in x]}
    ts, js, py, css = ("TypeScript", "#3178c6"), ("JavaScript", "#f1e05a"), ("Python", "#3572A5"), ("CSS", "#8b5cf6")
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
    d.ellipse((40, 290, 360, 560), fill="#1b2a3a"); d.rectangle((168, 240, 232, 320), fill="#b57f5c")
    d.ellipse((105, 45, 295, 250), fill="#1a1412"); d.ellipse((130, 90, 270, 280), fill="#d9a27c")
    d.pieslice((118, 60, 282, 190), 180, 360, fill="#1a1412")
    for x in (145, 208):
        d.ellipse((x, 160, x + 48, 206), outline="#1a1412", width=7); d.ellipse((x + 18, 176, x + 30, 188), fill="#1a1412")
    d.arc((170, 200, 230, 250), 20, 160, fill="#7a3b2e", width=7)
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


def e(s): return escape(str(s), quote=True)
def cut(s, n): s = " ".join((s or "").split()); return s if len(s) <= n else s[:n - 1].rstrip() + "…"
def short(n):
    if n >= 999_500: return f"{n/1e6:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 10_000: return f"{round(n/1000)}K"
    return f"{n:,}"
def ago(s):
    h = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(s.replace("Z", "+00:00"))).total_seconds() / 3600
    if h < 24: return "updated today"
    if h < 720: return f"updated {int(h//24)}d ago"
    return f"updated {int(h//720)}mo ago" if h < 8760 else f"updated {int(h//8760)}y ago"
def wrap(s, n, lines):
    out, words = [""], cut(s, n * lines).split()
    for w in words:
        if len(out[-1]) + len(w) + 1 <= n or not out[-1]: out[-1] = (out[-1] + " " + w).strip()
        else: out.append(w)
    if len(out) > lines: out = out[:lines]; out[-1] = cut(out[-1] + " …", n)
    return out


def card(h, body, css=""):
    """Shared frame: drifting glow, light travelling round the border, fade in."""
    per = 2 * (W - 4 + h - 4)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img">
<defs>
<radialGradient id="g1"><stop stop-color="{A}" stop-opacity=".42"/><stop offset="1" stop-color="{A}" stop-opacity="0"/></radialGradient>
<radialGradient id="g2"><stop stop-color="{B}" stop-opacity=".38"/><stop offset="1" stop-color="{B}" stop-opacity="0"/></radialGradient>
<linearGradient id="scan" x2="0" y2="1"><stop stop-color="{A}" stop-opacity="0"/><stop offset=".85" stop-color="{A}" stop-opacity=".38"/><stop offset="1" stop-color="#eafff2" stop-opacity=".9"/></linearGradient>
<clipPath id="frame"><rect x="2" y="2" width="{W-4}" height="{h-4}" rx="16"/></clipPath>
</defs>
<style>
text{{font-family:{MONO}}} .s{{font-family:{SANS}}}
.a{{fill:{A}}} .t{{fill:#e6fff0}} .m{{fill:#8fbfa3}}
.d1{{animation:d1 9s ease-in-out infinite alternate}} .d2{{animation:d2 11s ease-in-out infinite alternate}}
.run{{animation:run 7s linear infinite}}
.in{{animation:in .7s ease-out both}} .type{{animation:type 1.6s steps(32) both}}
.blink{{animation:blink 1.1s steps(1) infinite}} .pulse{{animation:pulse 1.8s ease-in-out infinite}}
.grow{{transform-box:fill-box;transform-origin:left;animation:grow 1.2s cubic-bezier(.2,.8,.2,1) both}}
@keyframes d1{{to{{transform:translate(220px,40px)}}}} @keyframes d2{{to{{transform:translate(-240px,-50px)}}}}
@keyframes run{{to{{stroke-dashoffset:-{per}}}}}
@keyframes in{{from{{opacity:0;transform:translateY(10px)}}}}
@keyframes type{{from{{clip-path:inset(-5px 100% -5px 0)}}to{{clip-path:inset(-5px 0 -5px 0)}}}}
@keyframes blink{{50%{{opacity:0}}}} @keyframes pulse{{50%{{opacity:.25}}}} @keyframes grow{{from{{transform:scaleX(0)}}}}
{css}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}.sc{{display:none}}}}
</style>
<g clip-path="url(#frame)"><rect width="{W}" height="{h}" fill="#050b08"/>
<ellipse class="d1" cx="150" cy="30" rx="260" ry="170" fill="url(#g1)"/>
<ellipse class="d2" cx="{W-120}" cy="{h-20}" rx="290" ry="190" fill="url(#g2)"/></g>
<rect x="2" y="2" width="{W-4}" height="{h-4}" rx="16" fill="none" stroke="{A}" stroke-opacity=".35"/>
<rect class="run" x="2" y="2" width="{W-4}" height="{h-4}" rx="16" fill="none" stroke="{A}" stroke-width="2.5" stroke-linecap="round" stroke-dasharray="150 {per-150}"/>
{body}
</svg>'''


def odometer(text, right, y, size):
    """Digits roll up to their final value."""
    cw, lh, out = size * .62, size * 1.2, ""
    x = right - sum(cw if c not in ",." else cw * .5 for c in text)
    for i, c in enumerate(text):
        w = cw if c not in ",." else cw * .5
        if c.isdigit():
            strip = "".join(f'<text x="{w/2:.1f}" y="{size*.95+k*lh:.1f}" text-anchor="middle" font-size="{size}" font-weight="700" class="a">{k}</text>' for k in range(10))
            out += f'<svg x="{x:.1f}" y="{y-size*.95:.1f}" width="{w:.1f}" height="{lh:.1f}" overflow="hidden"><g class="roll" style="transform:translateY({-int(c)*lh:.1f}px);animation-delay:{.3+i*.15:.2f}s">{strip}</g></svg>'
        else:
            out += f'<text x="{x+w/2:.1f}" y="{y}" text-anchor="middle" font-size="{size}" font-weight="700" class="a">{c}</text>'
        x += w
    return out


def header(p, img):
    buf = io.BytesIO(); ImageOps.fit(img, (180, 180)).convert("RGB").save(buf, "JPEG", quality=85)
    pic = base64.b64encode(buf.getvalue()).decode()
    chips, x = "", 190
    for i, l in enumerate((CFG.get("chips") or p["langs"])[:4]):
        w = len(l) * 7.4 + 38
        if x + w > 640: break
        chips += f'<g class="in" style="animation-delay:{1.2+i*.15:.2f}s"><rect x="{x}" y="148" width="{w:.0f}" height="28" rx="14" fill="{A}" fill-opacity=".1" stroke="{A}" stroke-opacity=".5"/><circle class="pulse" style="animation-delay:{i*.3:.1f}s" cx="{x+16}" cy="162" r="3.5" fill="{A}"/><text x="{x+27}" y="166" font-size="12" class="t">{e(l)}</text></g>'
        x += w + 10
    size = min(42, 420 / max(1, len(p["name"]) * .56))
    tag = cut(p["tagline"], 56)
    stars = "" if p["sync"] else odometer(short(p["stars"]), 790, 108, 40) + '<text x="790" y="132" text-anchor="end" font-size="11" letter-spacing="2" class="m">TOTAL STARS</text>'
    return card(212, f'''<defs><clipPath id="av"><circle cx="102" cy="106" r="56"/></clipPath></defs>
<circle cx="102" cy="106" r="56" fill="#0d2417"/><text x="102" y="120" text-anchor="middle" font-size="40" class="a">{e(p["name"][:1])}</text>
<image x="46" y="50" width="112" height="112" clip-path="url(#av)" href="data:image/jpeg;base64,{pic}"/>
<circle class="spin" cx="102" cy="106" r="63" fill="none" stroke="{A}" stroke-width="3" stroke-linecap="round" stroke-dasharray="90 42"/>
<text x="190" y="54" font-size="14" class="m in">@{e(p["login"])}</text>
<text x="188" y="98" font-size="{size:.1f}" font-weight="800" class="s a type">{e(p["name"])}</text>
<text x="190" y="128" font-size="15" class="s t type" style="animation-delay:.8s">{e(tag)}</text>{chips}
{stars}''',
        f'.spin{{transform-origin:102px 106px;animation:spin 8s linear infinite}}@keyframes spin{{to{{transform:rotate(360deg)}}}}.roll{{animation:roll 1.8s cubic-bezier(.2,.8,.2,1) both}}@keyframes roll{{from{{transform:translateY(0)}}}}')


def scan(p, img):
    cols, rows, ramp = 58, 36, " .:-=+*#%@"
    bg = Image.new("RGBA", img.size, "#000"); bg.alpha_composite(img)
    g = ImageOps.autocontrast(ImageOps.fit(bg.convert("L"), (cols, rows * 2)), cutoff=1)
    # Soft oval vignette fades the background so the face stands out.
    m = Image.new("L", (cols * 4, rows * 8)); mw, mh = m.size
    ImageDraw.Draw(m).ellipse((mw * .12, 0, mw * .88, mh * 1.25), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(mw * .08)).resize(g.size)
    g = ImageOps.autocontrast(Image.composite(g, Image.new("L", g.size), m).resize((cols, rows)), cutoff=2)
    px = g.load(); art = ""
    for r in range(rows):
        line = "".join(ramp[px[c, r] * (len(ramp) - 1) // 255] for c in range(cols)).replace(" ", "\u00a0")
        art += f'<text class="a row" style="animation-delay:{r*.05:.2f}s" x="38" y="{88+r*8.6:.1f}" font-size="8.6" textLength="318" lengthAdjust="spacingAndGlyphs">{line}</text>'
    info = [("Name", p["name"]), ("Handle", "@" + p["login"]), ("Status", p["status"]), ("Languages", ", ".join(p["langs"][:4]) or "-"),
            ("Repositories", f'{p["nrepos"]:,}'), ("Contributions", f'{p["contrib"]:,} this year'), ("Stars", f'{p["stars"]:,}'),
            ("Followers", f'{p["followers"]:,}'), ("Active days", f'{p["active"]} of last 365'), ("Contact", p["contact"])]
    if p["sync"]:
        info = [(k, v if k in ("Name", "Handle", "Status", "Contact") else "syncing...") for k, v in info]
    lines = ""
    for i, (k, v) in enumerate(info):
        y, dl = 104 + i * 28.5, .4 + i * .22
        lines += f'<g class="in" style="animation-delay:{dl:.2f}s"><text x="400" y="{y:.1f}" font-size="13" font-weight="700" class="a">{k}</text><line x1="506" x2="528" y1="{y-4:.1f}" y2="{y-4:.1f}" stroke="{A}" stroke-opacity=".4" stroke-dasharray="1 5"/></g><text x="538" y="{y:.1f}" font-size="13" class="t type" style="animation-delay:{dl+.1:.2f}s">{e(cut(v, 33))}</text>'
    return card(428, f'''<path d="M2 40H{W-2}" stroke="{A}" stroke-opacity=".35"/>
<circle cx="24" cy="21" r="5" fill="#ff5f57"/><circle cx="42" cy="21" r="5" fill="#febc2e"/><circle cx="60" cy="21" r="5" fill="#28c840"/>
<text x="84" y="26" font-size="13" class="m type">{e(p["login"])}@github:~$ whoami --scan</text>
<circle class="pulse" cx="770" cy="21" r="4.5" fill="{A}"/><text x="782" y="26" font-size="12" class="a">LIVE</text>
<clipPath id="pan"><rect x="24" y="58" width="346" height="350" rx="10"/></clipPath>
<rect x="24" y="58" width="346" height="350" rx="10" fill="#020604" fill-opacity=".7" stroke="{A}" stroke-opacity=".35"/>
{art}<g clip-path="url(#pan)"><rect class="sc" x="24" y="58" width="346" height="80" fill="url(#scan)"/></g>
<rect x="384" y="58" width="432" height="350" rx="10" fill="#020604" fill-opacity=".7" stroke="{A}" stroke-opacity=".35"/>
<text x="400" y="80" font-size="10" letter-spacing="1.5" class="m">SYSTEM INFO</text>{lines}
<text x="400" y="392" font-size="13" class="a">&gt; <tspan class="blink">█</tspan></text>''',
        '.row{animation:row .5s both}@keyframes row{from{opacity:0}}.sc{animation:sc 4.5s linear infinite}@keyframes sc{from{transform:translateY(-80px)}to{transform:translateY(350px)}}')


def activity(p):
    weeks = p["weeks"][-53:]; top = max([d for w in weeks for d in w] + [1]); cells = ""
    for i, w in enumerate(weeks):
        # Only busy days glow, as a wave from left to right; keeps the file light.
        cells += f'<g class="in" style="animation-delay:{i*.025:.2f}s">'
        for j, n in enumerate(w):
            op = .07 if not n else .25 + .75 * math.sqrt(n / top)
            hot = f' class="wave" style="animation-delay:{i*.08:.2f}s"' if n >= top * .3 else ""
            cells += f'<rect{hot} x="{29+i*14.8:.1f}" y="{62+j*14.8:.1f}" width="11.6" height="11.6" rx="2.5" fill="{A}" fill-opacity="{op:.2f}"/>'
        cells += "</g>"
    return card(196, f'''<text x="29" y="38" font-size="14" class="a type">$ git log --graph --last-year</text>
<text x="811" y="38" text-anchor="end" font-size="13" class="t">{"syncing..." if p["sync"] else format(p["contrib"], ",") + " contributions"}</text>{cells}''',
        '.wave{animation:wave 4.2s ease-in-out infinite}@keyframes wave{0%,30%,100%{fill:' + A + '}12%{fill:#eafff2}}')


def projects(p):
    items, body = p["projects"], ""
    for i, r in enumerate(items):
        x, y = 24 + (i % 2) * 402, 62 + (i // 2) * 164
        ed = r["languages"]["edges"]; tot = sum(q["size"] for q in ed) or 1
        bar, bx = "", x + 18
        for q in ed:
            w = 354 * q["size"] / tot
            bar += f'<rect x="{bx:.1f}" y="{y+128}" width="{max(w-2,1):.1f}" height="6" rx="3" fill="{e(q["node"]["color"] or A)}"/>'; bx += w
        desc = "".join(f'<text x="{x+18}" y="{y+60+k*18}" font-size="12.5" class="t">{e(l)}</text>' for k, l in enumerate(wrap(r["description"] or "No description yet", 45, 2)))
        lang = f'{ed[0]["node"]["name"]} {round(ed[0]["size"]*100/tot)}%' if ed else ""
        body += f'''<g class="in" style="animation-delay:{.2+i*.18:.2f}s"><rect x="{x}" y="{y}" width="390" height="150" rx="12" fill="#020604" fill-opacity=".65" stroke="{A}" stroke-opacity=".4"/>
<rect class="glow" style="animation-delay:{i*1.2:.1f}s" x="{x}" y="{y}" width="390" height="150" rx="12" fill="none" stroke="{A}" stroke-width="2"/>
<text x="{x+18}" y="{y+34}" font-size="17" font-weight="700" class="a">{e(cut(r["name"], 26))}<tspan class="blink">_</tspan></text>
<circle class="pulse" style="animation-delay:{i*.4:.1f}s" cx="{x+368}" cy="{y+24}" r="4.5" fill="{A}"/>{desc}
<text x="{x+18}" y="{y+112}" font-size="12" class="a">★ {short(r["stargazerCount"])}<tspan dx="12" class="m">{ago(r["pushedAt"])}</tspan></text>
<text x="{x+372}" y="{y+112}" text-anchor="end" font-size="12" class="m">{e(lang)}</text></g><g class="grow" style="animation-delay:{.7+i*.18:.2f}s">{bar}</g>'''
    h = 62 + max(1, math.ceil(len(items) / 2)) * 164 + 10
    if not items: body = '<text x="29" y="120" font-size="14" class="m">' + ("Syncing projects from GitHub..." if p["sync"] else "First project coming soon") + '</text>'
    return card(h, f'<text x="26" y="40" font-size="14" class="a type">$ ls ~/projects --best</text><text x="811" y="40" text-anchor="end" font-size="13" class="m">{"" if p["sync"] else f"{len(items)} projects"}</text>{body}',
        '.glow{animation:glow 4.8s ease-in-out infinite}@keyframes glow{0%,50%,100%{stroke-opacity:0}25%{stroke-opacity:.9}}')


def skills():
    rows, y, n = "", 66, 0
    for cat, names in CFG["skills"].items():
        rows += f'<text x="29" y="{y+19}" font-size="14" font-weight="700" class="a in" style="animation-delay:{n*.05:.2f}s">{e(cat)}</text>'
        x = 190
        for s in names:
            w = len(s) * 7.9 + 24
            if x + w > 812: x = 190; y += 38
            rows += (f'<g class="in" style="animation-delay:{.2+n*.05:.2f}s"><rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="29" rx="8" fill="{A}" fill-opacity=".09" stroke="{A}" stroke-opacity=".4"/>'
                     f'<rect class="glow" style="animation-delay:{n*.22:.2f}s" x="{x:.1f}" y="{y}" width="{w:.1f}" height="29" rx="8" fill="{A}" fill-opacity=".22" stroke="{A}" stroke-width="2"/>'
                     f'<text x="{x+w/2:.1f}" y="{y+19}" text-anchor="middle" font-size="13" class="t">{e(s)}</text></g>')
            x += w + 9; n += 1
        y += 43
    return card(y + 8, f'<text x="29" y="40" font-size="14" class="a type">$ cat skills.json</text>{rows}',
        '.glow{animation:glow 5.3s ease-in-out infinite both}@keyframes glow{0%,24%,100%{opacity:0}10%{opacity:1}}')


def main():
    sync = "--placeholder" in sys.argv
    u, img = placeholder() if sync else demo() if "--demo" in sys.argv else fetch()
    if CFG.get("avatar"):  # a local picture replaces the GitHub avatar
        img = Image.open(ROOT / CFG["avatar"]).convert("RGBA")
    if CFG.get("avatar_crop"):  # [left, top, right, bottom] in pixels, e.g. around the face
        img = img.crop(tuple(CFG["avatar_crop"]))
    size = {}
    for r in u["repos"]:
        for q in r["languages"]["edges"]: size[q["node"]["name"]] = size.get(q["node"]["name"], 0) + q["size"]
    cal = u["contributionsCollection"]["contributionCalendar"]
    weeks = [[d["contributionCount"] for d in w["contributionDays"]] for w in cal["weeks"]]
    want = [n.lower() for n in CFG.get("projects", [])]
    by = {r["name"].lower(): r for r in u["repos"]}
    chosen = [by[n] for n in want if n in by] or [r for r in u["repos"] if r["name"].lower() != u["login"].lower()]
    p = dict(sync=sync, login=u["login"], name=CFG.get("name") or u["name"] or u["login"], tagline=CFG.get("tagline") or u["bio"] or "Welcome to my profile",
             status=CFG.get("status") or "Online", contact=CFG.get("contact") or f'github.com/{u["login"]}', langs=sorted(size, key=size.get, reverse=True),
             stars=sum(r["stargazerCount"] for r in u["repos"]), nrepos=u["repositories"]["totalCount"], followers=u["followers"]["totalCount"],
             contrib=cal["totalContributions"], active=min(365, sum(d > 0 for w in weeks for d in w)), weeks=weeks, projects=chosen[:4])
    out = ROOT / "assets"; out.mkdir(exist_ok=True)
    cards = dict(header=header(p, img), scan=scan(p, img), activity=activity(p), projects=projects(p))
    if CFG.get("skills"): cards["skills"] = skills()
    for name, svg in cards.items():
        (out / f"{name}.svg").write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
