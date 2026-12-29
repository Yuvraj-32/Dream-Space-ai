"""The ways drawing offices draw a window. A drawing keeps to one, as an office does.

lines      3 or 4 lines from jamb to jamb
framed     a thin pane with a frame block at each end
glass      one glass line between small blocks, and one in the middle
sliding    two or three sashes, one behind the other, between frame blocks
glazed     framed, with a mullion about every metre
casement   framed, with the sashes drawn open and their swings

u runs along the wall from the window's middle, v across it; metres.
"""
SYMBOLS = {"lines": 3, "framed": 4, "glass": 3, "sliding": 4, "glazed": 2, "casement": 1}


def habits(rnd):
    """How this office draws them."""
    return {"symbol": rnd.choices(list(SYMBOLS), list(SYMBOLS.values()))[0],
            "faces": rnd.choices(["both", "outer", "none"], [8, 1, 1])[0],       # the wall's edges drawn across the opening
            "faces_on": rnd.choices(["window", "wall", "furn"], [6, 3, 1])[0],   # the layer they are on
            "pane": rnd.uniform(.025, .07), "frame": rnd.uniform(.03, .07), "set": rnd.choice([0, 0, 0, .25, -.25]),
            "louvres": rnd.random() < .3}


def draw(pen, P, w, t, o):
    line = lambda u0, v0, u1, v1, kind="window": pen.line(P(u0, v0), P(u1, v1), kind, "window")                              # noqa: E731
    rect = lambda u0, v0, u1, v1: pen.poly([P(u0, v0), P(u1, v0), P(u1, v1), P(u0, v1)], "window", "window")                 # noqa: E731
    h, s = w / 2, o["symbol"]
    f, g, c = min(o["frame"], w / 8), min(o["pane"], t / 3), o["set"] * t
    if s == "lines":
        for v in ((-t / 2, 0, t / 2) if pen.s["window"] == 3 else (-t / 2, -.02, .02, t / 2)):
            line(-h, v, h, v)
        return
    if o["faces"] != "none":
        line(-h, -t / 2, h, -t / 2, o["faces_on"])
        if o["faces"] == "both":
            line(-h, t / 2, h, t / 2, o["faces_on"])
    if w <= .75 and o["louvres"]:                                          # a toilet's ventilator
        rect(-h, c - g / 2, h, c + g / 2)
        n = max(3, round(w / .12))
        for k in range(1, n):
            u = -h + w * k / n
            line(u - .02, c - g / 2, u + .02, c + g / 2)
        return
    if s == "glass":
        line(-h, c, h, c)
        for u in (-h + f / 2, h - f / 2) + ((0,) if w > .8 else ()):
            rect(u - f / 2, c - f / 2, u + f / 2, c + f / 2)
        return
    if s == "sliding":
        n = 3 if w > 2 else 2
        deep = g * n / 2 + .01
        for u in (-h, h - f):
            rect(u, c - deep, u + f, c + deep)
        each = (w - 2 * f + (n - 1) * f) / n
        for k in range(n):
            u, v = -h + f + k * (each - f), c + (k - (n - 1) / 2) * g
            rect(u, v - g / 2, u + each, v + g / 2)
        return
    for u in (-h, h - f):
        rect(u, c - max(g, f) / 2, u + f, c + max(g, f) / 2)
    if s == "casement":
        for sign in ((-1, 1) if w > .8 else (-1,)):
            r = (h - f) if w > .8 else w - 2 * f
            hinge, out = P(sign * (h - f), -t / 2), P(sign * (h - f), -t / 2 - r)
            pen.line(hinge, out, "window", "window")
            pen.arc(hinge, out, P(sign * (h - f - r), -t / 2), "window", "window")
        line(-h + f, c, h - f, c)
        return
    parts = max(1, round(w / 1.05)) if s == "glazed" else 1
    for k in range(parts):
        a, b = (-h + f + (w - 2 * f) * (k + e) / parts for e in (0, 1))
        rect(a, c - g / 2, b, c + g / 2)
        if 0 < k:
            rect(a - f / 2, c - max(g, f) / 2, a + f / 2, c + max(g, f) / 2)


