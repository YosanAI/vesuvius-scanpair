"""Build the illustrated field guide from the checked results, charts and native plates.

This is an optional publication step. It requires no network or system fonts.
"""

import argparse
import csv
import io
import json
import os
from pathlib import Path

from fontTools.ttLib import TTFont as Font
from fontTools.varLib.instancer import instantiateVariableFont
from reportlab import rl_config
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parent
REPO = "https://github.com/YosanAI/vesuvius-scanpair"
TREE = REPO + "/tree/main"
BLOB = REPO + "/blob/main"
STUDY = TREE + "/research"
LIVE = "https://vesuvius-scanpair.netlify.app/"
W, H, M = 648, 864, 42
R = W - M
SPAN = R - M
INK = "#12272E"
DIM = "#445F69"
MUTED = "#4E646E"
TEAL = "#056C62"
RUST = "#AD401F"
LIGHT = "#E9F5F1"
PALE = "#F2F5F6"
LINE = "#CBD8D9"
WHITE = "#FFFFFF"
MINT = "#77E4D0"
PEACH = "#FFC29D"
BODY, BOLD, HEAVY, MONO = "InterRegular", "InterSemi", "InterBold", "PlexMono"
GLYPHS = {}


def fonts():
    for name, w in [(BODY, 425), (BOLD, 620), (HEAVY, 740), (MONO, None)]:
        path = ROOT.parent / "demo/public/fonts" / ("inter.woff2" if w else "mono.woff2")
        t = Font(path, recalcTimestamp=False)
        if w:
            instantiateVariableFont(t, {"wght": w}, inplace=True)
        GLYPHS[name] = set(t.getBestCmap())
        t.flavor = None
        # Separate the three static instances when ReportLab registers the fonts.
        for code in (1, 4, 6):
            t["name"].setName(name, code, 3, 1, 0x409)
        buf = io.BytesIO()
        t.save(buf)
        buf.seek(0)
        pdfmetrics.registerFont(TTFont(name, buf))


def table(name):
    with (ROOT / "results" / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def signed(x):
    return f"{x:+.2f}" if x else "0.00"


class Report:
    def __init__(self, target):
        rl_config.useA85 = False
        self.doc = Canvas(str(target), pagesize=(W, H), pageCompression=1, invariant=1)
        self.doc.setAuthor("YosanAI")
        self.doc.setTitle("ScanPair | Transferring papyrus traces between CT reconstructions")
        self.doc.setSubject(
            "Regional checks, real grids, native CT comparisons and a reproducible workflow"
        )
        self.doc.setCreator("ScanPair 2.0 | research/brief.py")
        self.doc.setViewerPreference("DisplayDocTitle", "true")
        self.page = 0
        self.totals = json.loads((ROOT / "results/comparisons.json").read_bytes())
        self.pairs = table("per-pair.csv")
        self.scrolls = table("per-scroll.csv")
        self.mesh = [s for s in self.scrolls if s["subset"] == "mesh"]
        self.vol = {s["scroll"]: s for s in self.scrolls if s["subset"] == "volume"}
        self.sites = {s["id"]: s for s in table("attempts.csv")}
        assert len(self.pairs) == 18 and len(self.mesh) == 5 and len(self.sites) == 4300
        for group, vals in [
            ("primary_volume", (2160, 2107, 1957, 1970, 1997, 1975, 2005)),
            ("all_mesh", (412, 401, 353, 384, 375, 395, 394)),
        ]:
            z = self.totals[group]
            assert (
                tuple(
                    z[k]
                    for k in (
                        "attempts",
                        "references",
                        "ordinary",
                        "extended",
                        "policy",
                        "prior",
                        "default",
                    )
                )
                == vals
            )
        assert sum(int(p["controls"]) for p in self.pairs) == 10645

    def ink(self, color):
        self.doc.setFillColor(HexColor(color))

    def box(self, x, y, w, h, color):
        self.ink(color)
        self.doc.rect(x, H - y - h, w, h, stroke=0, fill=1)

    def line(self, x1, y1, x2, y2, color=LINE, width=0.65):
        self.doc.setLineWidth(width)
        self.doc.setStrokeColor(HexColor(color))
        self.doc.line(x1, H - y1, x2, H - y2)

    def word(self, x, y, title, sz=11, font=BODY, color=INK, side="left", url=None, limit=None):
        s = str(title)
        unknown = set(map(ord, s)) - GLYPHS[font]
        if unknown:
            raise ValueError("Missing glyphs " + repr("".join(map(chr, unknown))))
        width = pdfmetrics.stringWidth(s, font, sz)
        if side == "right":
            x -= width
        if side == "center":
            x -= width / 2
        if x < 8 or x + width > W - 8 or (limit and width > limit):
            raise ValueError((self.page, int(y), x, width, limit, s))
        self.doc.setFont(font, sz)
        self.ink(color)
        self.doc.drawString(x, H - y, s)
        if url:
            self.line(x, y + 2, x + width, y + 2, color, 0.55)
            self.doc.linkURL(url, (x, H - y - 4, x + width, H - y + sz), relative=0, thickness=0)

    def para(self, x, y, w, body, sz=11.5, leading=16, font=BODY, color=INK, stop=810):
        for s in simpleSplit(body, font, sz, w):
            self.word(x, y, s, sz, font, color, limit=w + 0.3)
            y += leading
        if y - leading > stop:
            raise ValueError((self.page, "text exceeds section", y - leading, stop, body[:50]))
        return y

    def pic(self, source, x, y, w):
        # Passing an absolute filename makes ReportLab derive a different
        # resource ID in every checkout. Use the image contents instead.
        image = ImageReader(io.BytesIO((ROOT / source).read_bytes()))
        width, height = image.getSize()
        h = height * w / width
        self.doc.drawImage(image, x, H - y - h, width=w, height=h)
        return y + h

    def begin(self, label, title, summary, size=27):
        self.page += 1
        mark = "page" + str(self.page)
        self.doc.bookmarkPage(mark)
        self.doc.addOutlineEntry(f"{self.page:02}  {label}", mark, level=0, closed=False)
        self.word(M, 37, "ScanPair", 16, HEAVY)
        self.line(M + 88, 25, M + 88, 39, TEAL, 1.8)
        self.word(M + 100, 36, label.upper(), 9, MONO, TEAL)
        self.word(R, 36, "29 DEC 2026     /     2.0", 9, MONO, DIM, "right")
        self.line(M, 50, R, 50)
        self.word(M, 91, title, size, HEAVY, limit=SPAN)
        self.para(M, 118, SPAN, summary, 12.4, 17.3, color=DIM, stop=154)

    def finish(self, label, url):
        self.line(M, 818, R, 818)
        self.word(M, 839, label, 9.5, BOLD, TEAL, url=url, limit=350)
        self.word(R - 72, 839, "YosanAI     /     Vesuvius Challenge data", 8.7, BODY, DIM, "right")
        self.word(R, 839, f"{self.page:02} / 08", 9, MONO, INK, "right")
        self.doc.showPage()

    def note(self, x, y, w, title, body, stop=806):
        self.word(x, y, title, 13.5, HEAVY, limit=w)
        return self.para(x, y + 22, w, body, 10.8, 15.1, color=DIM, stop=stop)

    def main_result(self):
        self.begin(
            "Study summary",
            "Moving a trace between reconstructions",
            "Two reconstructions of the same X-rays can place a fiber at different voxel coordinates. ScanPair moves a saved surface in 3D, marks uncertain regions and keeps the original intact.",
            26,
        )
        self.box(M, 164, SPAN, 142, INK)
        self.word(M + 20, 192, "WHAT CHANGED WITH A GUARDED CORRECTION?", 10, MONO, MINT)
        for i, (group, label) in enumerate(
            [("primary_volume", "volume sites"), ("all_mesh", "trace sites")]
        ):
            x = M + 20 + 275 * i
            z = self.totals[group]
            n = z["policy"] - z["extended"]
            self.word(x, 243, f"{n:+d} hits", 32, HEAVY, MINT if n > 0 else PEACH)
            self.word(
                x,
                267,
                f"{z['policy']:,} vs {z['extended']:,} on {z['attempts']:,} {label}",
                11.4,
                BOLD,
                WHITE,
            )
            self.word(
                x,
                287,
                f"{z['references']:,} local CT references on {z['clusters']} scrolls",
                10.3,
                BODY,
                WHITE,
            )
        self.line(320, 209, 320, 287, "#46616A")
        self.para(
            M,
            340,
            SPAN,
            "We found no reliable gain over the strongest conventional fits. The rule helped on two primary scrolls, PHerc1218 and PHerc0268. On existing traces, its fallback lost more hits outside the calibrated region than the correction gained inside.",
            13.1,
            18.8,
            BOLD,
            stop=402,
        )
        self.word(M, 433, "Change in hits per 100 attempts", 15, HEAVY)
        self.word(
            M,
            454,
            "Points show the locked rule minus each comparison. Lines show 95% whole-scroll intervals.",
            10.7,
            BODY,
            DIM,
        )

        def X(pp):
            return 245 + (pp + 6) * 19.6

        for value in range(-6, 5, 2):
            x = X(value)
            self.line(x, 471, x, 574, INK if not value else LINE, 1.0 if not value else 0.55)
            self.word(x, 589, str(value) if value <= 0 else f"+{value}", 9, MONO, MUTED, "center")
        for i, (key, kind, label) in enumerate(
            [
                ("primary_volume", "ordinary", "Volumes vs tuned ordinary"),
                ("primary_volume", "extended", "Volumes vs best conventional"),
                ("all_mesh", "extended", "Traces vs best conventional"),
            ]
        ):
            p = self.totals[key]["paired"][kind]
            low, high = p["cluster_interval_pp"]
            delta = p["delta_pp"]
            y = 488 + 34 * i
            color = TEAL if delta > 0 else RUST
            self.word(M, y + 4, label, 11, BOLD)
            self.line(X(low), y, X(high), y, color, 2.2)
            for tick in (low, high):
                self.line(X(tick), y - 4, X(tick), y + 4, color, 1.5)
            self.ink(color)
            self.doc.circle(X(delta), H - y, 4.5, stroke=0, fill=1)
            self.word(
                R, y + 3, f"{signed(delta)}  [{low:.2f}, {high:.2f}]", 10.2, MONO, color, "right"
            )
        self.line(M, 608, R, 608)
        self.note(
            M,
            637,
            266,
            "What counts as a hit?",
            "A prediction must land within one target voxel of a reference from matched CT patches. Failed matches and withheld points count as misses. The 4,300 attempts cover familiar scrolls, including eight exploratory pairs.",
            stop=754,
        )
        self.note(
            337,
            637,
            R - 337,
            "What does “best” mean?",
            "One conventional fit per pair and type of check, chosen in hindsight. This includes Villa on the same controls. The earlier nonlinear PHerc1447 field is separate. Including it raises the comparison to 1,975 and 395 hits.",
            stop=754,
        )
        self.box(M, 765, SPAN, 35, LIGHT)
        self.word(
            M + 12,
            787,
            "Start with the released map, inspect the target CT and check the source for layer crossings.",
            10.7,
            BOLD,
            TEAL,
            limit=SPAN - 24,
        )
        self.finish("Try the viewer", LIVE)

    def method(self):
        self.begin(
            "Calibration and test",
            "When should the correction switch on?",
            "Fit the period and axis for each pair. Add a rotating term only if it improves height and angle checks. Fade back to the ordinary fit near the boundary and far from controls.",
        )
        self.note(
            M,
            181,
            266,
            "1   Reserve the sites",
            "We separated native CT read footprints in both volumes, with a tile gap. Each pair had 72 height, 72 angle and 72 upper-region checks. No upper-third native patches entered new fitting or model selection.",
            stop=293,
        )
        self.note(
            337,
            181,
            269,
            "2   Match the CT independently",
            "Native 48 × 48 × 48 voxel windows were matched in both directions with two filters, without a periodic search hint. Of 10,914 calibration attempts, 10,645 passed. A second raw download reproduced every record.",
            stop=293,
        )
        self.pic("figures/phase.png", M, 299, SPAN)
        self.word(M, 606, "3   Test the repeating displacement", 14, HEAVY)
        self.para(
            M,
            628,
            SPAN,
            "The gate requires at least 100 controls, 18 heights, six turns and coverage of six sectors. In both split layouts, median error must fall by at least 10% and by more than both 0.05 source voxel and the uncertainty proxy. The 95th percentile may rise by at most 0.10 voxel. A majority of folds must improve.",
            10.95,
            15.1,
            color=DIM,
            stop=686,
        )
        self.word(M, 714, "4   Lock the predictions before scoring", 14, HEAVY)
        self.para(
            M,
            736,
            SPAN,
            "We froze the rule before collecting final reference matches. Its gain over the tuned ordinary fit was 40 hits on 2,160 primary sites. The lower end of the 95% interval reached zero, missing the planned success threshold. Intervals use 10,000 paired resamples of whole scrolls.",
            10.95,
            15.1,
            color=DIM,
            stop=802,
        )
        self.finish("Read the plan and stop rules", BLOB + "/research/PLAN.md")

    def pairs_table(self):
        self.begin(
            "Map selection",
            "Which map opens for each pair?",
            "Each pair had 216 volume attempts. Best includes Villa. Locked is the rule frozen before matching. Shipped gives the hit count for the default map.",
        )
        xs = [M + 6, 164, 222, 286, 340, 404, 470, 490]

        def row(y, cells, head=False):
            if head:
                self.box(M, y - 13, SPAN, 19, INK)
            for j, (x, t) in enumerate(zip(xs, cells, strict=True)):
                ink = WHITE if head else INK
                if head:
                    face = BOLD
                else:
                    face = BOLD if j in [0, 7] else MONO
                    if j == 5 and cells[5] != cells[4]:
                        ink = TEAL if int(cells[5]) > int(cells[4]) else RUST
                    if j == 7 and t == "Guarded wave":
                        ink = TEAL
                self.word(
                    x, y, t, 9.7 if head else 10.6, face, ink, "left" if j in (0, 7) else "right"
                )

        labels = ["PHerc", "Controls", "Refs", "Ordinary", "Best", "Locked", "Shipped", "Default"]
        reset = {
            "legacy": "Prior field",
            "guarded": "Guarded wave",
            "ordinary": "Spline",
            "affine": "Affine",
        }
        for start, cohort, tag in [
            (169, "primary", "TEN PRIMARY PAIRS"),
            (460, "additional", "EIGHT EXPLORATORY PAIRS"),
        ]:
            self.word(M, start, tag, 10, MONO, TEAL)
            row(start + 24, labels, True)
            for i, p in enumerate(c for c in self.pairs if c["cohort"] == cohort):
                y = start + 47 + 22 * i
                v = self.vol[p["scroll"]]
                assert all(
                    p[a] == v[b]
                    for a, b in [
                        ("policy_hits", "policy"),
                        ("released_hits", "default"),
                        ("ordinary_hits", "ordinary"),
                        ("refs", "refs"),
                    ]
                )
                if i % 2 == 0:
                    self.box(M, y - 15, SPAN, 22, PALE)
                row(
                    y,
                    [
                        p["scroll"][5:],
                        p["controls"],
                        p["refs"],
                        v["ordinary"],
                        v["extended"],
                        v["policy"],
                        v["default"],
                        reset[p["applied_method"]],
                    ],
                )
        self.line(M, 673, R, 673)
        self.note(
            M,
            699,
            265,
            "Keep the stronger existing field",
            "PHerc1447 passed calibration. Its locked rule still missed eight more volume hits than the earlier field. Both 0490 parts had too few turns to establish a rotating correction.",
        )
        self.note(
            338,
            699,
            268,
            "Read the shipped score cautiously",
            "The two exploratory affine defaults reflect results seen after scoring. PHerc0306B also has an official map. Compare it at trace sites. Scores for shipped defaults are descriptive.",
        )
        self.finish("Find the exact source and target IDs", BLOB + "/MAPS.md")

    def coverage(self):
        self.begin(
            "Coverage",
            "The fallback changed the result",
            "On 412 proposed points from five traced scrolls, the rule gained seven hits within calibration support. Outside that region it lost sixteen to the strongest conventional fits.",
        )
        tol = {
            (r["support"], r["model"]): r
            for r in table("tolerances.csv")
            if r["cohort"] == "all_mesh"
        }
        for i, (region, title) in enumerate(
            [("supported", "Inside support"), ("outside", "Outside support")]
        ):
            left = M + i * 288
            base = tol[region, "extended"]
            locked = tol[region, "policy"]
            delta = int(locked["hits"]) - int(base["hits"])
            accent = TEAL if delta > 0 else RUST
            self.word(left, 180, title, 15, HEAVY)
            self.word(left + 265, 180, f"{delta:+d} hits", 13.5, HEAVY, accent, "right")
            self.word(
                left,
                201,
                f"{base['refs']} CT references for {base['attempts']} attempts",
                10.3,
                BODY,
                MUTED,
            )
            for j, (data, caption, color) in enumerate(
                [(base, "Best conventional", DIM), (locked, "Locked rule", accent)]
            ):
                y = 233 + 47 * j
                a, b = int(data["hits"]), int(data["attempts"])
                self.word(left, y, caption, 10.7, BOLD, INK)
                self.word(left + 265, y, f"{a} / {b}", 10.7, MONO, color, "right")
                self.box(left, y + 9, 265, 10, "#E1E9EA")
                self.box(left, y + 9, 265 * a / b, 10, color)
        self.para(
            M,
            331,
            SPAN,
            "Hard masking would leave 272 hits on the original 412 attempts. Falling back to the ordinary fit recovers 103 outside support. The resulting 375 hits trail the best conventional result of 384.",
            11.5,
            16.5,
            color=DIM,
            stop=377,
        )
        self.word(M, 403, "Trace checks by scroll", 15, HEAVY)
        xs = [M + 8, 179, 244, 318, 390, 459, 522, 596]
        keys = ("scroll", "attempts", "refs", "ordinary", "extended", "policy", "prior", "default")
        for i, src in enumerate([None, *self.mesh, self.totals["all_mesh"]]):
            y = 433 + 24 * i
            if not i:
                self.box(M, y - 16, SPAN, 23, INK)
            elif i == 6:
                self.box(M, y - 16, SPAN, 23, LIGHT)
            elif i % 2:
                self.box(M, y - 16, SPAN, 23, PALE)
            if i == 0:
                cells = [
                    "PHerc",
                    "Attempts",
                    "Refs",
                    "Ordinary",
                    "Best",
                    "Locked",
                    "+ Prior",
                    "Shipped",
                ]
            elif i == 6:
                cells = ["Total", *(str(src["references" if k == "refs" else k]) for k in keys[1:])]
            else:
                cells = [src[k] for k in keys]
                cells[0] = cells[0][5:]
            for j, (x, t) in enumerate(zip(xs, cells, strict=True)):
                self.word(
                    x,
                    y,
                    t,
                    10 if not i else 10.8,
                    BOLD if not i or i == 6 or not j else MONO,
                    WHITE if not i else INK,
                    "right" if j else "left",
                )
        self.para(
            M,
            608,
            SPAN,
            "Best includes Villa. The next comparison, + Prior, also considers the older PHerc1447 field. Shipped combines the actual download defaults, including post-test choices.",
            10.2,
            14.1,
            color=MUTED,
            stop=638,
        )
        self.line(M, 654, R, 654)
        self.note(
            M,
            681,
            267,
            "The clearest failure",
            "On PHerc1447 the locked rule passed 66 of 96 checks. The affine hit 74, and the previous full map hit 85. The previous map stays in use. The new rule is available for comparison.",
        )
        self.note(
            338,
            681,
            268,
            "The tolerance matters",
            "At a fixed 8 µm the comparison reverses, with 369 hits for the rule and 367 for the best conventional fits. At the planned one-voxel limit the rule loses. The pitches vary by pair.",
        )
        self.finish(
            "Check every tolerance and support region", BLOB + "/research/results/tolerances.csv"
        )

    def plate(self, which):
        gain = which == "0343-0892"
        s = self.sites[which]
        if gain:
            self.begin(
                "Native CT   /   PHerc0343",
                "A local gain on a real surface",
                "The numbered points connect the fiber views to three XY sections. Each row uses one fixed target image for all three maps. The center is the only scored location on this plate.",
            )
        else:
            self.begin(
                "Native CT   /   PHerc1447",
                "A close match can still cross layers",
                "Look at the original on the left of cut 2. The contour crosses several visible layers. Changing the map can preserve this problem. Inspect the source and adjacent slices before continuing.",
            )
        end = self.pic("figures/" + which + "-wide.png", M, 162, SPAN)
        assert end < 646
        pitch = float(s["pitch_um"])

        def distance(kind):
            return f"{float(s[kind + '_vox']) * pitch:.2f}"

        self.word(
            M,
            671,
            f"SEGMENT  {s['segment']}    /    UV  {s['u']}, {s['v']}    /    {pitch:.3f} µm PER VOXEL",
            9.6,
            MONO,
            DIM,
        )
        if gain:
            headline = f"Center error fell from {distance('ordinary')} to {distance('policy')} µm."
            details = "Across this exploratory scroll, the rule hit 59 of 59 trace sites and the best conventional fit hit 58. The outer cuts show why the center alone is insufficient. At cut 3 the original line approaches a dark gap. Inspect neighboring slices. Source trace by Erwin Nieuwlaar."
        else:
            headline = f"At the center, the older map was closest at {distance('legacy')} µm."
            details = f"The locked rule was {distance('policy')} µm away, the ordinary fit {distance('ordinary')} µm. These are distances to a local image reference. They cannot identify a sheet or locate a layer change. The selected comparison covers 131.9 mm² of source geometry. Credit the Vesuvius Challenge tracing teams."
        self.word(M, 707, headline, 16, HEAVY)
        self.para(M, 730, SPAN, details, 11.4, 16.5, color=DIM, stop=788)
        self.word(
            M,
            799,
            "Selected after scoring. Contrast-adjusted CT, with missing samples left blank.",
            9.5,
            BODY,
            MUTED,
        )
        self.finish(
            "Open this sample and toggle the contours", LIVE + "#sample=" + which + "&fibers=1"
        )

    def grids(self):
        self.begin(
            "Interoperability",
            "Can a tracer continue in VC3D?",
            "Three exported grids opened over native target CT windows. On two disposable copies, small surface edits survived a save, exit and restart of the Linux application.",
        )
        self.pic("vc3d/0343-reopened.png", M, 159, SPAN)
        self.para(
            M,
            525,
            SPAN,
            "PHerc0343 after reopening the edited copy. The guarded correction was active at UV 132, 63. The other edited surface was PHerc1447. Each edit changed 101 vertices and preserved its validity mask.",
            10.4,
            14.1,
            color=DIM,
            stop=563,
        )
        self.line(M, 575, R, 575)
        self.word(M, 603, "33 grids", 19, HEAVY)
        self.word(226, 603, "99.32% in frame", 19, HEAVY)
        self.word(430, 603, "185,224", 19, HEAVY, RUST)
        self.word(M, 622, "Python and browser agree", 9.8, BODY, DIM)
        self.word(226, 622, "1,944,170 of 1,957,502 valid", 9.8, BODY, DIM)
        self.word(430, 622, "kept beyond calibration", 9.8, BODY, DIM)
        self.note(
            M,
            666,
            266,
            "Shape and coverage",
            "No reversed triangles appeared on intact quads. Summed source area fell from 63,380 to 62,996 mm² after transfer and to 57,404 mm² with strict masking. Areas can overlap. Components totaled 284 before and after transfer, 265 with strict masking.",
        )
        self.note(
            338,
            666,
            268,
            "Limits of the check",
            "The three imports used narrow CT windows. A separate warning about a correction-point attachment left annotation persistence unverified. Check identity on adjacent slices. Time saved, whole-sheet accuracy and adoption remain unmeasured.",
        )
        self.finish("Inspect the real imports, saved edits and hashes", STUDY + "/vc3d")

    def use(self):
        self.begin(
            "Use and reproduction",
            "Inspect the result before retracing",
            "Use the same acquisition in both volumes. A is the original, C the alternate. The separate-scan workflow ends at a different physical scan, B, even when routed through C.",
        )
        self.word(M, 184, "1    Confirm the coordinate frame", 14, HEAVY)
        self.para(
            M,
            206,
            SPAN,
            "Open the complete tifxyz folder. Confirm the source and target IDs and absolute level-zero XYZ voxel centers. Importing a mesh selects a stored map by volume ID. It does no new calibration. The browser processes the grid locally.",
            11.4,
            16.5,
            color=DIM,
            stop=250,
        )
        self.word(M, 279, "2    Check a feature on fixed CT", 14, HEAVY)
        self.para(
            M,
            301,
            SPAN,
            "Mark C before revealing the prediction. Check the same fiber on nearby XY, XZ and YZ planes. Switch maps without changing the target image. Review extrapolation, compare the masked output and export to a fresh folder. Open that copy on C at scale 1.",
            11.4,
            16.5,
            color=DIM,
            stop=345,
        )
        self.word(M, 375, "3    Verify the study from a clean checkout", 14, HEAVY)
        self.box(M, 395, SPAN, 127, INK)
        for i, line in enumerate(
            [
                "python3.12 -S research/check.py",
                "python3.12 -m venv .venv",
                ". .venv/bin/activate",
                "python -m pip install -r requirements-viewer.txt .",
                "python research/reproduce.py --refit --workers 2 --out output/replay",
            ]
        ):
            self.word(
                M + 15, 419 + 20 * i, line, 10.9, MONO, MINT if i == 0 else WHITE, limit=SPAN - 30
            )
        self.para(
            M,
            547,
            SPAN,
            "The first command recomputes hits from saved predictions and CT matches. The full replay refits the models. Use a new output directory. Keep upper-third evaluation regions and all-height historical maps out of restricted training workflows unless separately cleared.",
            10.9,
            15.3,
            color=DIM,
            stop=596,
        )
        self.word(M, 629, "Sources and reuse", 14, HEAVY)
        self.para(
            M,
            651,
            SPAN,
            "Ryan Campbell published the discrepancy, matrices and matched blocks in Villa #3139. We invert his C-to-A matrices. Johannes Rudolph and contributors supplied the Villa registration code in #2505. We compared its fitting stages on the same controls, without repeating the full matching pipeline.",
            10.4,
            14.3,
            color=DIM,
            stop=696,
        )
        self.para(
            M,
            712,
            SPAN,
            "CT, grids and derived illustrations use Vesuvius Challenge data under CC BY-NC 4.0. The figures combine contrast-adjusted CT, interpolated surfaces and section intersections. Thanks to the credited tracers and VC3D team. ScanPair software is MIT licensed. AI-assisted work by YosanAI.",
            10.4,
            14.3,
            color=DIM,
            stop=761,
        )
        for x, label, url in [
            (M, "GitHub", REPO),
            (131, "Film and captions", LIVE + "watch/"),
            (282, "Transformations", BLOB + "/MAPS.md"),
            (428, "Data credits and licenses", BLOB + "/NOTICE.md"),
        ]:
            self.word(x, 789, label, 10.6, BOLD, TEAL, url=url)
        self.finish("Reproduce from public data", BLOB + "/research/REPRODUCE.md")

    def build(self):
        self.main_result()
        self.method()
        self.pairs_table()
        self.coverage()
        self.plate("0343-0892")
        self.plate("1447-1047")
        self.grids()
        self.use()
        self.doc.save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    path = parser.parse_args().out
    if path.exists():
        raise FileExistsError("Use a new output path")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Stable metadata from the first complete rendering of this report.
    os.environ["SOURCE_DATE_EPOCH"] = "1798513942"
    fonts()
    Report(path).build()
    print("Saved eight pages to", path)
