#!/usr/bin/env python3
"""Draw a contribution-graph snake that grows one segment for every day it eats.

Reads the contribution calendar from the GitHub GraphQL API and writes a light
and a dark animated SVG. Uses only the Python standard library.

    GITHUB_TOKEN=... python3 growing_snake.py --user Deepaksriramk --out dist
    python3 growing_snake.py --data calendar.json --out dist   # offline test

How the path works: the snake sweeps the graph left to right, one week (column)
at a time. Inside a column it only moves one way, up or down, and it never goes
back to an earlier column, so it never crosses its own body however long it
gets. A small dynamic program picks the up/down sweeps that eat every active day
in the fewest steps.
"""
import argparse
import json
import os
import sys
import urllib.request

ROWS = 7
CELL, GAP = 12, 4
PITCH = CELL + GAP
MARGIN = 16
FOOTER = 30

START_LENGTH = 4      # segments before the first bite
MAX_LENGTH = 80       # cap, so a very busy year still looks like a snake
STEP = 0.075          # seconds per move
PAUSE = 2.0           # seconds the empty graph rests before the next loop

LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
          "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}

THEMES = {
    "dark": dict(bg="#0b0a10", border="#2A2539", text="#a6a1b8", strong="#f5f3fb",
                 cells=["#16141f", "#0e4429", "#006d32", "#26a641", "#39d353"],
                 head="#c4b8ff", tail="#5b4fa3"),
    "light": dict(bg="#ffffff", border="#d0d7de", text="#57606a", strong="#1f2328",
                  cells=["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
                  head="#6e5bd6", tail="#c4b8ff"),
}

QUERY = """query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount contributionLevel date weekday } }
      }
    }
  }
}"""


def fetch_calendar(user, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": user}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "growing-snake"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.load(r)
    if body.get("errors"):
        raise SystemExit(f"GraphQL error: {body['errors']}")
    return body


def parse(body):
    cal = body["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    grid = {}  # (col, row) -> level; missing keys are days that have not happened yet
    for c, week in enumerate(cal["weeks"]):
        for day in week["contributionDays"]:
            grid[(c, day["weekday"])] = LEVELS[day["contributionLevel"]]
    return grid, len(cal["weeks"]), cal["totalContributions"]


def plan_path(grid, cols):
    """Return the head's cells in order, from off-grid left to the last bite."""
    targets = [{r for r in range(ROWS) if grid.get((c, r), 0) > 0} for c in range(cols)]
    last = max((c for c in range(cols) if targets[c]), default=-1)
    INF = float("inf")
    # best[c][r]: fewest moves to finish, entering column c at row r
    best = [[INF] * ROWS for _ in range(cols + 1)]
    choice = [[None] * ROWS for _ in range(cols)]
    for r in range(ROWS):
        best[last + 1][r] = 0
    for c in range(last, -1, -1):
        for r in range(ROWS):
            for e in range(ROWS):
                lo, hi = min(r, e), max(r, e)
                if all(lo <= t <= hi for t in targets[c]):
                    cost = abs(e - r) + (1 if c < last else 0) + best[c + 1][e]
                    if cost < best[c][r]:
                        best[c][r], choice[c][r] = cost, e
    r = min(range(ROWS), key=lambda k: best[0][k]) if last >= 0 else ROWS // 2
    path = [(-k, r) for k in range(START_LENGTH + 1, 0, -1)]  # slither in from the left
    for c in range(last + 1):
        path.append((c, r))
        e = choice[c][r]
        step = 1 if e > r else -1
        for row in range(r + step, e + step, step) if e != r else ():
            path.append((c, row))
        r = e
    return path, r


def build(grid, cols, total, theme):
    t = THEMES[theme]
    path, end_row = plan_path(grid, cols)

    # who gets eaten when, and how long the snake is after each bite
    eaten, length, grow_at = {}, START_LENGTH, []
    for k, cell in enumerate(path):
        if grid.get(cell, 0) > 0 and cell not in eaten:
            eaten[cell] = k
            if length < MAX_LENGTH:
                grow_at.append(k)  # segment `length` appears at step k
                length += 1
    final_len = length
    # leave the graph to the right, far enough for the whole body to slide out
    c = path[-1][0]
    for k in range(1, final_len + 3):
        path.append((c + k, end_row))

    n = len(path)
    move_time = n * STEP
    period = move_time + PAUSE
    pct = lambda k: 100 * k * STEP / period

    def xy(cell):
        return MARGIN + cell[0] * PITCH, MARGIN + cell[1] * PITCH

    w = MARGIN * 2 + cols * PITCH - GAP
    h = MARGIN * 2 + ROWS * PITCH - GAP + FOOTER
    # backwards fill: while waiting out its delay, a segment sits at the off-screen start
    css = [".s{opacity:0;animation-timing-function:linear;animation-iteration-count:infinite;animation-fill-mode:backwards}"]
    # one shared route; each segment runs it later by its index
    frames = [f"{pct(k):.3f}%{{transform:translate({xy(cell)[0]}px,{xy(cell)[1]}px)}}" for k, cell in enumerate(path)]
    frames.append(f"100%{{transform:translate({xy(path[-1])[0]}px,{xy(path[-1])[1]}px)}}")
    css.append("@keyframes route{" + "".join(frames) + "}")

    # cells: full colour until bitten, empty until the loop restarts
    cell_svg = []
    for (cx, cy), lvl in sorted(grid.items()):
        x, y = xy((cx, cy))
        attrs = ""
        if (cx, cy) in eaten:
            p = pct(eaten[(cx, cy)] + 0.5)
            name = f"e{cx}_{cy}"
            css.append(f"@keyframes {name}{{0%,{p:.3f}%{{fill:{t['cells'][lvl]}}}{p + .01:.3f}%,99.99%{{fill:{t['cells'][0]}}}100%{{fill:{t['cells'][lvl]}}}}}")
            attrs = f' style="animation:{name} {period:.2f}s linear infinite"'
        cell_svg.append(f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="3" fill="{t["cells"][lvl]}"{attrs}/>')

    # segments, tail first so the head is drawn on top
    seg_svg = []

    def mix(a, b, f):
        a, b = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
        return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(a, b))

    appear = [0] * START_LENGTH + grow_at
    gone = pct(n)
    for i in range(final_len - 1, -1, -1):
        on = pct(appear[i]) if appear[i] else 0
        name = f"v{i}"
        if on:
            css.append(f"@keyframes {name}{{0%,{on:.3f}%{{opacity:0}}{on + .01:.3f}%,{gone:.3f}%{{opacity:1}}{gone + .01:.3f}%,100%{{opacity:0}}}}")
        else:
            css.append(f"@keyframes {name}{{0%,{gone:.3f}%{{opacity:1}}{gone + .01:.3f}%,100%{{opacity:0}}}}")
        size = CELL + 2 if i == 0 else CELL - (1 if i > 6 else 0)
        off = (CELL - size) / 2
        color = t["head"] if i == 0 else mix(t["head"], t["tail"], min(1, i / max(8, final_len - 1)))
        seg_svg.append(
            f'<rect class="s" x="{off:g}" y="{off:g}" width="{size}" height="{size}" rx="{4 if i == 0 else 3}" fill="{color}" '
            f'style="animation-name:route,{name};animation-duration:{period:.2f}s;animation-delay:{i * STEP:.3f}s,0s"/>')

    days = len(eaten)
    footer_y = h - MARGIN + 2
    legend_x = w - MARGIN - 34 - 5 * (CELL + 3) + 3
    legend = "".join(f'<rect x="{legend_x + k * (CELL + 3)}" y="{footer_y - 10}" width="{CELL}" height="{CELL}" rx="3" fill="{t["cells"][k]}"/>' for k in range(5))
    font = "'Inter','Segoe UI',system-ui,-apple-system,'Helvetica Neue',Arial,sans-serif"
    title = f"{total} contributions in the last year"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="t">
<title id="t">Contribution snake: {title}. The snake grows by one segment for each of the {days} active days it eats.</title>
<style>{''.join(css)}</style>
<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="14" fill="{t['bg']}" stroke="{t['border']}"/>
<svg x="0" y="0" width="{w}" height="{h}" overflow="hidden">
{''.join(cell_svg)}
<g>{''.join(seg_svg)}</g>
</svg>
<text x="{MARGIN}" y="{footer_y}" font-family="{font}" font-size="12" fill="{t['text']}"><tspan fill="{t['strong']}" font-weight="700">{total}</tspan> contributions in the last year · the snake grows with every active day</text>
<text x="{legend_x - 8}" y="{footer_y}" font-family="{font}" font-size="11" fill="{t['text']}" text-anchor="end">Less</text>
{legend}
<text x="{w - MARGIN}" y="{footer_y}" font-family="{font}" font-size="11" fill="{t['text']}" text-anchor="end">More</text>
</svg>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--user", help="GitHub login (needs GITHUB_TOKEN)")
    ap.add_argument("--data", help="read a saved GraphQL response instead of calling the API")
    ap.add_argument("--out", default="dist")
    a = ap.parse_args()
    if a.data:
        body = json.load(open(a.data, encoding="utf-8"))
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not (a.user and token):
            sys.exit("Give --user and set GITHUB_TOKEN, or pass --data.")
        body = fetch_calendar(a.user, token)
    grid, cols, total = parse(body)
    os.makedirs(a.out, exist_ok=True)
    for theme, name in (("light", "github-contribution-grid-snake.svg"), ("dark", "github-contribution-grid-snake-dark.svg")):
        svg = build(grid, cols, total, theme)
        with open(os.path.join(a.out, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        print(f"{name}: {len(svg.encode()):,} bytes")


if __name__ == "__main__":
    main()
