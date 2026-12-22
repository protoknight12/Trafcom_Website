"""The shop's own machines, one model per machine type, drawn after the shop photos (static/img/machines) and pictures of
the same types on the web. The page picks them by the machine's name (machineLook() in static/js/hall_models.js); the
generic models of hall_models.py stay for every other machine. Sizes = the machine on the plan, front = +Z."""
import math

from hall_lib import (PARTS, at, beacon, box, console, cyl, feet, grille, group, handle, plate, prism, quad, seam, slab,
                      text, tube)
from hall_models import model


def clamps(x0, x1, y, z, n, m='white'):     # row of punch clamps of a press brake
    step = (x1 - x0) / n
    for i in range(n):
        x = x0 + (i + .5) * step
        box(step * .72, .13, .1, x, y, z, m, .01)
        box(step * .4, .05, .03, x, y - .045, z + .05, 'black', .004)
        cyl(.014, .02, x, y + .075, z + .056, 'black', 'z', 6, 0)


def turret(x, y, z, r, n=12, depth=.16):    # tool turret seen from the front
    cyl(r, depth, x, y, z, 'rough_steel', 'z', n, .01)
    cyl(r * .45, depth + .03, x, y, z, 'dark', 'z', 24)
    for i in range(n):
        a = 2 * math.pi * i / n
        box(.05, .05, .1, x + r * .85 * math.cos(a), y + r * .85 * math.sin(a) - .025, z + depth / 2 + .03, 'steel', .004)


def warn(x, y, z, s=.13):                   # triangular warning sign
    plate([(x - s / 2, y), (x + s / 2, y), (x, y + s * .87)], z, z + .004, 'yellow', 0)
    box(s * .1, s * .35, .003, x, y + s * .2, z + .005, 'black', 0)


# ---------------------------------------------------------------- milling
@model('machine', 3.6, 3.6, 3.5)
def dmu(w, d, h):                           # DMU 75 monoBLOCK: bulging cabin, black glass front in a cream frame, dark cabinet left
    cx, hw = .35, 1.25

    def outline(r, z0=-1.3, z1=1.45):
        pts = [(cx - r, z0), (cx + r, z0)]
        for i in range(25):
            a = math.pi * i / 24
            pts.append((cx + r * math.cos(a), z1 - .85 + .85 * math.sin(a) * r / hw))
        return pts

    def on(a, r=hw):                        # point of the bulging front at angle a (90 = middle)
        a = math.radians(a)
        return cx + r * math.cos(a), .6 + .85 * math.sin(a) * r / hw
    slab(outline(hw * .9), 0, .5, 'dark', .02)
    slab(outline(hw * .97), .5, .68, 'grey', .01)
    slab(outline(hw), .68, .9, 'cream', .04, 3)
    slab(outline(hw * .985), .9, 1.25, 'black', .005)
    slab(outline(hw * .98), 1.25, 2.4, 'glass', .005)
    slab(outline(hw * .985), 2.4, 2.86, 'black', .005)
    slab(outline(hw), 2.86, 3.06, 'cream', .06, 3)
    box(2.5, 2.2, 1.75, cx, .8, -.45, 'cream', .04, 3)
    for a in (12, 24, 156, 168):            # cream door frame, the led strip and the handle beside it
        x, z = on(a)
        box(.13, 2.1, .1, x, .82, z, 'cream', .03, 3, ry=90 - a)
    x, z = on(148, hw * 1.01)
    box(.03, 1.8, .02, x, 1.0, z, 'led', .004, 1, ry=90 - 148)
    x, z = on(138, hw * 1.03)
    tube([(x, 1.3, z - .06), (x, 1.36, z + .02), (x, 1.75, z + .03), (x, 2.12, z + .02), (x, 2.18, z - .06)], .022, 'cream', 10)
    text('DMU 75 monoBLOCK', .15, cx, 2.62, 1.445, 'white')
    text('DMG MORI', .07, cx, 2.96, 1.462, 'dark')
    box(.42, .85, .02, cx, 1.42, 1.435, 'grey', .02)        # spindle head seen through the glass
    cyl(.09, .2, cx, 1.36, 1.42, 'steel')
    tube([(1.0, .28, 1.0), (1.4, .26, 1.35), (1.62, .4, 1.45), (1.62, 1.15, 1.45)], .06, 'cream', 12)
    console(.62, .42, 1.6, 1.72, 1.52, 'dark', 8)           # screen and keyboard on the swing arm
    box(.66, .05, .36, 1.6, 1.24, 1.62, 'dark', .015, rx=14)
    quad(.6, .3, 1.6, 1.296, 1.62, 'keys', rx=76)
    box(.85, 3.05, 2.2, -1.36, .1, -.25, 'dark', .02)       # electrical cabinet / tool magazine on the left
    box(.62, 1.35, .02, -1.36, 1.25, .86, 'glass', .02)
    text('DMG MORI', .07, -1.36, 2.85, .856, 'white')
    seam(2.9, -1.0, .15, .853)
    grille(.9, .7, -1.787, 1.9, -.3, 10, 'grey', 'x')
    for z in (-.9, 0):
        seam(2.8, -1.787, .2, z, 'x')
    box(.75, .35, 1.0, .9, .05, -1.45, 'grey', .02)         # chip conveyor and bin at the back
    box(1.3, .4, .8, cx, 3.0, -.8, 'lightgrey', .03)
    cyl(.16, .4, cx + .7, 3.2, -.7, 'zinc')
    tube([(cx + .7, 3.35, -.7), (cx + .95, 3.45, -1.0), (cx + 1.05, 3.0, -1.4)], .06, 'dark')
    beacon(cx - .9, 3.04, -.2, .42)


@model('machine', 2.0, 2.0, 2.6)
def robodrill(w, d, h):                     # Fanuc Robodrill alpha-T21iFLa: off-white box, yellow door frame, drum magazine, dark control right
    box(1.3, .3, 1.5, 0, 0, -.15, 'dark', .02)
    slab([(-.98, -.9), (.98, -.9), (.98, .75), (-.98, .75)], .42, 2.14, 'shell', .02)
    plate([(-.98, .5), (-.72, .26), (.72, .26), (.98, .5), (.98, .6), (-.98, .6)], -.6, .9, 'shell', .02)
    box(1.7, .4, 1.3, 0, 2.12, -.2, 'shell', .02)           # head cover
    box(1.96, .05, 1.6, 0, 2.1, -.08, 'lightgrey', .01)
    box(.82, 1.36, .02, .2, .68, .745, 'black', 0)          # working space
    cyl(.27, .05, .18, 1.66, .755, 'magazine', 'z', 42)
    cyl(.1, .06, .18, 1.66, .76, 'shell', 'z', 24)
    for i in range(21):
        a = 2 * math.pi * i / 21
        box(.035, .035, .012, .18 + .22 * math.cos(a), 1.66 + .22 * math.sin(a) - .017, .782, 'dark', 0)
    cyl(.055, .22, .18, 1.28, .76, 'steel')
    cyl(.012, .1, .18, 1.12, .76, 'steel')
    box(.72, .1, .03, .2, .86, .76, 'rough_steel', .006)
    box(.3, .16, .03, .3, .96, .762, 'grey', .01)
    for x in (-.24, .64):                   # yellow sliding-door frame
        box(.075, 1.42, .05, x, .65, .77, 'yellow', .008)
    for y in (.65, 2.0):
        box(.86, .07, .05, .2, y, .77, 'yellow', .008)
    box(.8, 1.3, .008, .2, .7, .775, 'clear', 0, 1)
    handle(-.24, 1.25, .79, .26, 'black')
    text('FANUC', .12, -.62, 1.92, .756, 'fanuc_red')
    text('ROBODRILL', .07, -.62, 1.82, .756, 'dark')
    text('α-T21iFLa', .11, -.62, 1.7, .756, 'dark')
    for i, c in enumerate(('yellow', 'lightgrey', 'yellow')):
        box(.07, .12, .006, -.33, 1.05 + i * .17, .756, c, 0)
    box(.28, .92, .1, .83, 1.0, .76, 'dark', .012)          # control
    quad(.22, .19, .83, 1.76, .812, 'screen')
    quad(.23, .42, .83, 1.4, .812, 'keys')
    cyl(.028, .03, .76, 1.09, .82, 'red', 'z', 18)
    cyl(.028, .03, .9, 1.09, .82, 'grey', 'z', 18)
    beacon(.8, 2.14, .45, .42)
    grille(.7, .5, .983, 1.4, -.35, 9, 'lightgrey', 'x')
    box(1.1, 1.5, .28, 0, .4, -.85, 'lightgrey', .02)
    tube([(.9, 1.0, .82), (1.0, .8, .9), (.95, .5, .85)], .012, 'hose')


@model('machine', 2.0, 2.0, 2.0)
def hurco(w, d, h):                         # Hurco BMC 4020: white cabin, blue panel, two window doors, HURCO head cover, Ultimax pult
    box(1.9, .14, 1.6, 0, 0, -.15, 'black', .01)
    box(1.96, 1.42, 1.4, 0, .14, -.28, 'white', .02, 3)
    slab([(-.98, .4), (-.98, .62), (-.92, .7), (.7, .7), (.98, .45), (.98, .4)], .14, 1.56, 'white', .012)
    box(.34, 1.3, .012, -.72, .17, .703, 'blue', .004)
    text('BMC', .1, -.72, 1.37, .712, 'white')
    text('4020', .1, -.72, 1.26, .712, 'white')
    box(1.1, .92, .012, .08, .5, .702, 'black', 0)          # working space behind the doors
    box(.5, .06, .02, .08, .66, .71, 'rough_steel', .004)
    cyl(.06, .25, .08, 1.1, .71, 'steel')
    for s in (-1, 1):
        x = .08 + s * .285
        for q in (-.245, .245):
            box(.08, .98, .035, x + q, .47, .72, 'white', .008)
        for y in (.47, 1.37):
            box(.56, .08, .035, x, y, .72, 'white', .008)
        box(.42, .84, .006, x, .54, .724, 'clear', 0, 1)
        tube([(.08 + s * .06, .8, .73), (.08 + s * .06, .82, .79), (.08 + s * .06, 1.12, .79), (.08 + s * .06, 1.14, .73)], .013, 'chrome', 8, False)
    box(1.66, .3, 1.1, .02, 1.56, -.2, 'white', .02, 3)     # head cover with the name
    text('HURCO', .19, .02, 1.71, .352, 'dark')
    box(.35, .1, .35, -.2, 1.86, -.3, 'dark', .02)
    beacon(.78, 1.56, .25, .3)
    tube([(.9, .2, .55), (1.0, .16, .85), (1.0, .55, .92), (.98, .8, .9)], .035, 'dark', 10)
    box(.52, .3, .12, .92, 1.05, .9, 'dark', .04, 3)        # Ultimax: two screens over a sloping keyboard
    for x in (.8, 1.03):
        quad(.2, .15, x, 1.22, .963, 'screen')
    box(.54, .06, .34, .92, .9, 1.02, 'dark', .02, rx=16)
    quad(.46, .26, .92, .965, 1.02, 'keys', rx=74)
    grille(.7, .4, .982, .8, -.4, 8, 'lightgrey', 'x')
    box(.6, .4, .5, -.4, .1, -.9, 'grey', .02)


# ---------------------------------------------------------------- turning
@model('machine', 3.0, 2.0, 2.4)
def twin42(w, d, h):                        # Gildemeister Twin 42: white slabs leaning back, ribbed grey door edge, console on an arm
    lean = [(-.85, .32), (.95, .32), (.72, 2.12), (-.85, 2.2)]
    prism([(-.85, .05), (.82, .05), (.95, .32), (-.85, .32)], -1.45, 1.35, 'grey', .015)
    prism([(-.85, .32), (.8, .32), (.6, 2.06), (-.85, 2.14)], -1.4, 1.3, 'lightgrey', .02)
    prism(lean, -1.42, -.22, 'white', .035, 3)              # big left panel
    prism(lean, .62, 1.33, 'white', .035, 3)                # right panel
    prism([(-.8, .34), (.86, .34), (.66, 2.05), (-.8, 2.1)], -1.5, -1.42, 'silver', .01)
    prism([(.5, .4), (.83, .4), (.64, 2.0), (.5, 2.0)], -.06, .62, 'black', 0, 1)
    k = len(PARTS)                          # things lying on the leaning front (7.3 deg)
    box(.16, 1.72, .05, 0, -.86, 0, 'silver', .01)
    for i in range(7):
        box(.008, 1.66, .012, -.06 + i * .02, -.83, .028, 'grey', 0)
    tube([(.03, -.5, .03), (.03, -.42, .09), (.03, .42, .09), (.03, .5, .03)], .016, 'grey', 8)
    box(.62, .05, .02, .44, -.86, -.01, 'silver', .004)
    box(.62, 1.5, .006, .44, -.74, -.02, 'clear', 0, 1)
    group(k, at(-.14, 1.22, .84, rx=-7.3))
    k = len(PARTS)
    turret(.0, .28, 0, .2)
    turret(.1, -.35, 0, .17)
    cyl(.1, .14, -.16, 0, .02, 'chrome', 'z')
    group(k, at(.28, 1.25, .7, rx=-7.3))
    k = len(PARTS)
    text('TWIN', .15, -.2, .08, 0, 'dark')
    box(.62, .12, .003, .33, .02, 0, 'dark', 0)
    text('42', .11, .13, .082, .003, 'white')
    text('GILDEMEISTER', .08, .28, -.06, 0, 'dark')
    group(k, at(-.92, 1.85, .757, rx=-7.3))
    tube([(.95, .75, .85), (1.1, .8, 1.0), (1.18, .95, 1.02)], .05, 'grey', 10)
    box(.52, .1, .34, 1.12, .96, 1.0, 'silver', .02, rx=22)
    quad(.46, .3, 1.12, 1.075, 1.0, 'keys', rx=68)
    k = len(PARTS)
    box(.5, .42, .07, 0, 0, 0, 'silver', .02)
    quad(.36, .28, 0, .22, .037, 'screen')
    group(k, at(1.12, 1.1, .86, rx=-10))
    box(1.1, .3, .9, -.6, 2.1, -.3, 'lightgrey', .03)
    beacon(1.15, 2.12, .2, .28)
    grille(.8, .6, 1.332, 1.1, -.4, 10, 'lightgrey', 'x')
    prism([(-.5, .3), (.1, .3), (.1, .62), (-.5, .62)], 1.33, 1.48, 'grey')
    for x in (-.2, .15):
        box(.17, .09, .14, x, 0, .92, 'red', .02)


@model('machine', 2.4, 1.25, 2.2)
def benzinger(w, d, h):                     # Benzinger TNI-B8: white slanted cabin on a burgundy pan, burgundy door frame, pult top left
    prism([(-.55, .04), (.44, .04), (.6, .42), (.6, .5), (-.55, .5)], -1.16, 1.16, 'burgundy', .012)
    feet(2.2, 1.0)
    body = [(-.56, .5), (.5, .5), (.5, .74), (.1, 1.74), (-.56, 1.74)]
    prism(body, -1.12, 1.12, 'white', .03, 3)
    k = len(PARTS)                          # on the slanted front (68 deg)
    box(.8, .96, .012, -.32, -.48, .004, 'black', 0)        # open working space
    for x, wd in ((-.74, .05), (.1, .09)):
        box(wd, 1.0, .05, x, -.5, .01, 'burgundy', .01)
    for y in (-.5, .45):
        box(.85, .06, .05, -.32, y, .01, 'burgundy', .01)
    tube([(.1, -.3, .03), (.1, -.26, .09), (.1, -.06, .09), (.1, -.02, .03)], .016, 'white', 8)
    turret(-.45, .1, .0, .17, depth=.06)
    turret(-.15, -.2, .0, .14, depth=.06)
    box(.78, .5, .02, .66, -.16, .012, 'dark', .02)         # pegboard with tools on the right cover
    for i in range(5):
        cyl(.009, .2 - .02 * i, .4 + i * .12, .12, .035, 'steel', 'y', 8, 0)
    box(.62, .025, .03, .66, .4, .02, 'dark', .004)
    group(k, at(0, 1.24, .305, rx=-21.8))
    box(.62, .5, .3, -.93, 1.78, .1, 'burgundy', .02)       # control box, screen, sloping keyboard
    quad(.36, .3, -.86, 2.03, .252, 'screen')
    box(.62, .05, .34, -.93, 1.5, .48, 'burgundy', .015, rx=20)
    quad(.54, .28, -.93, 1.555, .49, 'keys', rx=70)
    tube([(.55, 1.72, -.25), (.55, 2.1, -.25), (.7, 2.16, -.25), (.95, 2.1, -.3)], .055, 'grey', 12)
    tube([(.95, 1.4, -.45), (.95, 2.15, -.45)], .09, 'dark', 12, False)
    beacon(-.1, 1.74, -.2, .3)
    box(.8, .14, .5, .2, 1.74, -.25, 'lightgrey', .03)
    grille(.5, .4, 1.122, .8, -.2, 8, 'lightgrey', 'x')
    box(.9, .05, .22, .55, .5, .6, 'white', .01, rx=8)
    tube([(-1.0, 1.5, .5), (-1.12, .9, .62), (-.9, .5, .62)], .012, 'hose')


@model('machine', 2.4, 1.5, 1.9)
def star_kjr(w, d, h):                      # Star KJR-16: low cream body, chamfered top with two lids, Fanuc pult on top, swarf conveyor right
    prism([(-.6, .0), (.58, .0), (.62, .16), (-.6, .16)], -1.12, 1.05, 'dark', .012)
    prism([(-.62, .16), (.6, .16), (.68, .34), (.68, .92), (.22, 1.36), (-.62, 1.36)], -1.08, 1.02, 'kjr', .02, 3)
    k = len(PARTS)                          # lids on the 44-degree slope; local z = away from the slope
    box(.52, .48, .012, -.62, -.24, .0, 'black', 0)
    box(.4, .12, .03, -.62, -.1, .012, 'rough_steel', .01)
    cyl(.05, .14, -.72, .04, .02, 'chrome', 'x')
    box(1.02, .56, .05, .42, -.28, .015, 'white', .02)
    box(.84, .4, .012, .42, -.2, .042, 'glass', .02)
    handle(.42, -.24, .04, .3, 'chrome', False)
    group(k, at(-.03, 1.145, .455, rx=-46))
    for x in (-.55, .45):
        seam(.56, x, .32, .682)
    box(1.9, .008, .005, 0, .56, .682, 'black', 0)
    box(.26, .24, .02, -.25, .22, .672, 'black', .004)
    text('STAR', .09, -.8, .8, .684, 'grey')
    text('KJR-16', .12, .74, .7, .684, 'grey')
    box(.96, .32, .3, -.55, 1.36, .05, 'kjr', .012)         # Fanuc pult on the roof
    box(.92, .27, .012, -.55, 1.385, .2, 'dark', .004)
    quad(.24, .19, -.82, 1.52, .212, 'screen')
    quad(.52, .22, -.4, 1.52, .212, 'keys')
    beacon(-.15, 1.68, .05, .22)
    box(.5, .5, .5, .72, 1.36, -.3, 'kjr', .02)             # mist extractor
    cyl(.09, .2, .72, 1.84, -.3, 'dark')
    prism([(-.2, .42), (.3, .42), (.3, .62), (-.2, .62)], 1.02, 1.2, 'grey')
    cyl(.09, .26, 1.14, .52, .05, 'dark', 'z')
    box(.18, .14, .06, -1.0, .98, .66, 'dark', .012)        # bar loader's small panel
    quad(.13, .09, -1.0, 1.05, .692, 'screen')
    grille(.5, .4, 1.024, .75, -.25, 8, 'lightgrey', 'x')


# ---------------------------------------------------------------- lasers (front = the operator's short side)
def laser_side(hw, z0, z1, y0, y1, n, m='white'):           # flat cover panels with joints on both long sides
    step = (z1 - z0) / n
    for s in (-1, 1):
        for i in range(n + 1):
            seam(y1 - y0, s * hw, y0, z0 + i * step, 'x', .01)
        for i in range(n):
            box(.012, .14, .03, s * hw, y0 + .25, z0 + (i + .85) * step, 'black', .004)


@model('machine', 3.0, 6.5, 2.8)
def eckert(w, d, h):                        # Eckert fibre laser: blue front with a double door, long white cabin, blue rear gate
    for z in (-2.9, -1.7, -.5, .7, 1.9):
        for s in (-1, 1):
            cyl(.06, .16, s * 1.25, .08, z, 'dark', n=14)
            box(.5, .03, .07, s * 1.25, .12, z, 'dark', .004)
    box(2.7, .12, 5.0, 0, .16, -.6, 'dark', .01)
    box(2.86, 2.2, 5.2, 0, .26, -.45, 'white', .02, 3)
    laser_side(1.432, -2.9, 1.9, .3, 2.44, 5)
    slab([(-1.46, 2.1), (1.46, 2.1), (1.46, 2.5), (.72, 3.05), (-.72, 3.05), (-1.46, 2.5)], .2, 2.3, 'shell', .015)
    slab([(-1.48, 2.08), (1.48, 2.08), (1.48, 2.51), (.73, 3.08), (-.73, 3.08), (-1.48, 2.51)], 2.3, 2.66, 'eckert', .015)
    text('ECKERT', .17, 0, 2.48, 3.085, 'white')
    box(1.36, 2.04, .03, 0, .22, 3.05, 'eckert', .006)
    seam(2.0, 0, .24, 3.068)
    for s in (-1, 1):
        box(.44, .85, .012, s * .36, 1.15, 3.07, 'laserglass', .004)
        box(.07, .7, .04, s * .08, 1.0, 3.08, 'chrome', .01)
    k = len(PARTS)                          # operator station on the right chamfer
    box(.42, .3, .05, 0, .95, .06, 'dark', .012)
    quad(.38, .26, 0, 1.1, .087, 'screen')
    box(.5, .38, .05, 0, .42, .1, 'lightgrey', .012, rx=-15)
    quad(.42, .3, 0, .61, .135, 'screen', rx=15)
    box(.5, .04, .24, 0, .32, .2, 'lightgrey', .01)
    quad(.44, .2, 0, .363, .2, 'keys', rx=88)
    group(k, at(1.1, .75, 2.79, ry=53))
    tube([(-1.2, 2.66, 2.4), (-1.2, 3.05, 2.4)], .02, 'led', 8, False)
    for s in (-1, 1):                       # blue gate at the exchange-table end
        box(.24, 2.5, .3, s * 1.36, .1, -3.05, 'eckert', .015)
        box(.06, .5, .06, s * 1.36, 1.1, -3.23, 'yellow', .01)
    box(2.9, .3, .3, 0, 2.3, -3.05, 'eckert', .015)
    box(2.5, 1.5, .02, 0, .8, -3.06, 'black', 0)
    box(2.4, .2, .8, 0, .62, -2.8, 'dark', .01)
    text('ECKERT', .16, 1.435, .85, -2.45, 'eckert', ry=90)
    for z in (-1.8, -.4):
        box(.9, .14, .7, -.3, 2.46, z, 'lightgrey', .02)
    cyl(.16, .3, .7, 2.6, -1.9, 'zinc')


@model('machine', 2.28, 4.77, 2.15)
def aore(w, d, h):                          # Aore PG3015: dark front between light posts, green window and led, white cabin with a dark sweep line
    box(2.05, .16, 4.4, 0, .06, -.05, 'dark', .01)
    feet(2.0, 4.4, .08)
    box(2.16, 1.86, 4.2, 0, .2, -.22, 'white', .03, 3)
    laser_side(1.082, -2.2, 1.6, .24, 2.02, 5)
    for s in (-1, 1):
        prism([(1.7, .12), (2.25, .12), (2.25, 2.12), (1.95, 2.12)], s * 1.1 - .05, s * 1.1 + .05, 'lightgrey', .02, 3)
        tube([(s * 1.09, 2.0, 1.25), (s * 1.09, 1.2, 1.42), (s * 1.09, .9, 1.75)], .022, 'dark', 6, False)
        box(.01, .16, .2, s * 1.084, 1.35, -.2, 'laserglass', .01)
    box(2.08, 1.95, .22, 0, .14, 2.12, 'dark', .02)
    box(.78, 1.72, .03, -.32, .2, 2.235, 'black', .01)
    box(.36, .95, .012, -.2, .75, 2.254, 'laserglass', .01)
    box(.022, 1.15, .012, -.62, .55, 2.254, 'led', .003, 1)
    box(.13, .12, .02, -.84, 1.86, 2.236, 'led', .02)
    handle(.0, 1.15, 2.25, .5, 'black')
    seam(1.75, .12, .2, 2.236)
    box(.05, 1.25, .06, .55, .75, 2.27, 'black', .008)
    k = len(PARTS)
    box(.5, .32, .035, 0, -.16, 0, 'black', .01)
    quad(.46, .28, 0, 0, .02, 'screen')
    group(k, at(.55, 1.72, 2.36, rx=6))
    k = len(PARTS)
    box(.5, .32, .035, 0, -.16, 0, 'black', .01)
    quad(.46, .28, 0, 0, .02, 'screen')
    group(k, at(.55, 1.3, 2.36, rx=-6))
    box(.58, .03, .22, .55, 1.04, 2.4, 'lightgrey', .008)
    quad(.5, .18, .55, 1.073, 2.4, 'keys', rx=88)
    beacon(.85, 2.06, 1.95, .34)
    box(1.75, .45, .02, 0, .7, -2.325, 'black', 0)
    for z in (-1.6, -.5):
        box(.7, .12, .6, -.3, 2.05, z, 'lightgrey', .02)


@model('machine', 2.8, 4.0, 2.2)
def csf_laser(w, d, h):                     # CSF 3015 / 700 W: low light cabin with a blue corner post, open end, orange control cabinet
    box(2.2, .2, 3.7, -.2, .1, -.05, 'dark', .01)
    feet(2.2, 3.7, .1)
    box(2.3, .75, 3.7, -.2, .28, -.05, 'white', .02)
    box(2.3, 1.0, 2.5, -.2, 1.02, -.6, 'csf', .04, 3)
    prism([(.6, 1.02), (1.3, 1.02), (1.0, 2.0), (.6, 2.0)], -1.35, .95, 'csf', .02)
    box(1.7, .62, .012, -.2, 1.15, 1.22, 'glass', .02, 2, rx=-17)
    for s in (-1, 1):
        box(.16, 1.85, .34, -.2 + s * 1.12, .2, 1.0, 'eckert', .015)
        box(.01, .75, 2.3, -.2 + s * 1.156, 1.12, -.65, 'lightgrey', .01)
        for z in (-1.3, -.6, .1):
            seam(.95, -.2 + s * 1.16, 1.04, z, 'x')
        box(.1, .2, 1.0, -.2 + s * 1.0, .62, 1.45, 'white', .01)
    box(1.9, .03, .75, -.2, .72, 1.45, 'black', 0)
    for i in range(18):
        box(.005, .1, .74, -1.08 + i * .104, .74, 1.45, 'rough_steel', 0)
    box(2.0, .05, .02, -.2, 1.0, -1.915, 'hazard', 0)
    box(2.0, .42, .02, -.2, .62, -1.912, 'black', 0)
    box(.24, .5, .3, -.5, 1.1, 1.3, 'orange', .02)          # cutting head behind the opening
    prism([(1.3, .1), (1.9, .1), (1.9, 1.05), (1.65, 1.5), (1.3, 1.5)], .98, 1.4, 'white', .015)    # control cabinet
    prism([(1.35, 1.0), (1.915, 1.0), (1.66, 1.515), (1.35, 1.515)], .99, 1.39, 'orange', .01)
    quad(.3, .22, 1.19, 1.32, 1.775, 'screen', rx=29)
    quad(.32, .14, 1.19, 1.1, 1.89, 'keys', rx=29)
    grille(.26, .3, 1.19, .3, 1.905, 7, 'grey')
    beacon(.85, 2.0, .3, .3)


# ---------------------------------------------------------------- press brakes
@model('machine', 5.25, 1.7, 2.85)
def press_adr(w, d, h):                     # Durma AD-R 40175: blue-grey ram under a white stepped hood with a red stripe, console on an arm
    c = -.3                                 # middle of the machine; the console hangs on the right
    for s in (-1, 1):                       # C-frames and white side cabinets
        x = c + s * 1.88
        prism([(-.8, 0), (.12, 0), (.12, .85), (-.32, .85), (-.32, 1.3), (.12, 1.3), (.12, 2.6), (-.8, 2.6)], x - .05, x + .05, 'durma', .01)
        box(.34, 1.95, .75, c + s * 2.12, .08, -.42, 'white', .03, 3)
        grille(.4, 1.1, c + s * 2.293, .5, -.4, 16, 'lightgrey', 'x')
    box(4.2, .82, .12, c, .02, .12, 'durma', .012)          # table
    for y in (.3, .66):
        box(4.2, .035, .02, c, y, .19, 'rough_steel', .003)
    box(4.2, .08, .3, c, .84, .12, 'rough_steel', .006)
    box(4.1, .09, .06, c, .92, .12, 'steel', .005)
    box(4.2, 1.1, .1, c, 1.3, .1, 'durma', .01)             # ram
    clamps(c - 2.05, c + 2.05, 1.2, .14, 20)
    prism([(.09, 1.2), (.14, 1.2), (.12, 1.05), (.11, 1.05)], c - 2.0, c + 2.0, 'steel', .002, 1)
    for x in (-1.1, 0, 1.1):
        warn(c + x, 1.48, .152)
    hood = [(-2.3, 1.62), (-2.08, 1.62), (-1.82, 1.86), (-1.82, 2.2), (1.82, 2.2), (1.82, 1.86), (2.08, 1.62), (2.3, 1.62), (2.3, 2.8), (-2.3, 2.8)]
    plate([(c + x, y) for x, y in hood], -.15, .34, 'white', .02)
    box(3.66, .1, .012, c, 2.21, .342, 'red', .002)
    text('DURMA', .17, c + 1.45, 2.46, .345, 'red')
    text('AD-R 40175', .11, c - 1.4, 2.44, .345, 'dark')
    for s in (-1, 1):
        cyl(.14, .5, c + s * 1.4, 2.5, -.35, 'steel')
    box(2.4, .4, .6, c, 2.3, -.5, 'grey', .03)
    box(4.0, .04, .4, c, .95, -.4, 'rough_steel', .004)     # back gauge
    for x in (-.8, .9):                     # front supports on the rail
        prism([(.2, .3), (.3, .3), (.36, .7), (.75, .86), (.75, .93), (.2, .93)], c + x - .045, c + x + .045, 'black', .008)
        box(.06, .02, .62, c + x, .93, .5, 'steel', .003)
    tube([(c + 2.1, 2.5, -.2), (2.3, 2.52, -.1), (2.42, 2.5, .1), (2.42, 2.05, .3)], .06, 'white', 12)
    k = len(PARTS)
    box(.46, .56, .12, 0, -.28, 0, 'lightgrey', .02)
    quad(.36, .28, 0, .06, .062, 'screen')
    quad(.36, .13, 0, -.18, .062, 'keys')
    group(k, at(2.38, 1.72, .38, rx=-6, ry=-20))
    box(.3, .05, .26, c + 1.4, 0, .75, 'grey', .01)         # foot switch on a post
    tube([(c + 1.4, .05, .75), (c + 1.44, .7, .68)], .028, 'lightgrey', 8, False)
    box(.14, .07, .12, c + 1.44, .7, .68, 'yellow', .015)
    cyl(.022, .03, c + 1.44, .785, .68, 'red')


@model('machine', 2.87, 1.625, 2.8)
def press_ades(w, d, h):                    # Durma AD-ES 2040 (electric): all white, deep hood on two posts, DURMA in red
    c = -.17
    box(2.42, .92, 1.0, c, 1.86, -.2, 'white', .02, 3)      # hood
    seam(.9, c + .95, 1.87, .302)
    text('AD-ES 2040', .1, c - .8, 1.98, .305, 'dark')
    text('DURMA', .24, c + .62, 2.08, .305, 'red')
    for s in (-1, 1):                       # front posts and the frame behind
        box(.15, 1.88, .24, c + s * 1.13, .0, .18, 'lightgrey', .015)
        box(.03, 1.8, .7, c + s * 1.19, .04, -.35, 'lightgrey', .01)
        box(.05, .4, .12, c + s * 1.02, .95, .05, 'dark', .01)
        prism([(-.75, 0), (.0, 0), (.0, .85), (-.3, .85), (-.3, 1.3), (.0, 1.3), (.0, 1.9), (-.75, 1.9)], c + s * 1.05 - .04, c + s * 1.05 + .04, 'slate', .01)
    box(2.05, .5, .1, c, 1.4, .08, 'white', .012)           # ram
    for x in (-.65, .55):
        warn(c + x, 1.6, .131)
    clamps(c - .98, c + .98, 1.27, .13, 10)
    prism([(.08, 1.28), (.13, 1.28), (.11, 1.12), (.1, 1.12)], c - .97, c + .97, 'steel', .002, 1)
    box(2.02, .78, .12, c, .06, .08, 'white', .015)         # table
    box(2.05, .05, .02, c, .72, .15, 'rough_steel', .003)
    box(2.05, .12, .28, c, .84, .08, 'rough_steel', .006)
    box(1.98, .08, .06, c, .96, .08, 'steel', .005)
    box(1.95, .1, .3, c, .95, -.35, 'dark', .008)
    for x in (.45, .68):                    # aluminium front supports
        box(.09, .09, .6, c + x, .84, .48, 'steel', .008)
        box(.1, .12, .1, c + x, .74, .74, 'black', .01)
        box(.03, .01, .58, c + x, .93, .48, 'dark', 0)
    box(1.6, .3, .6, c, 2.4, -.5, 'grey', .02)
    tube([(c + 1.1, 2.6, -.1), (1.2, 2.66, .1), (1.3, 2.6, .3), (1.3, 2.05, .45)], .05, 'white', 12)
    k = len(PARTS)
    box(.42, .52, .08, 0, -.26, 0, 'lightgrey', .02)
    quad(.36, .3, 0, .05, .042, 'screen')
    quad(.36, .12, 0, -.18, .042, 'keys')
    group(k, at(1.2, 1.75, .56, rx=-5, ry=-15))
    box(.22, .05, .24, c + .2, 0, .68, 'dark', .01)
    box(.12, .07, .12, c + .2, .05, .68, 'yellow', .02)


# ---------------------------------------------------------------- robot on its welded stand
@model('machine', .5, .5, 2.25)
def robot_stand(w, d, h):                   # LT1500-C-6: green arm on a dark tube table, controller below, gripper plate reaching out
    import hall_models as H
    H._robot('green')
    group(0, at(0, .72, 0))
    for x in (-.32, .32):
        for z in (-.34, .3, 1.0):
            box(.06, .72 if z < .5 else .1, .06, x, 0, z, 'slate', .004)
        box(.06, .06, 1.4, x, .08, .33, 'slate', .004)
        box(.06, .06, .7, x, .66, -.02, 'slate', .004)
    for z in (-.34, .3, 1.0):
        box(.64, .06, .06, 0, .08, z, 'slate', .004)
    box(.72, .025, .74, 0, .7, -.02, 'slate', .004)
    box(.5, .34, .46, 0, .16, -.02, 'white', .015)          # controller
    box(.46, .06, .012, 0, .42, .215, 'green', .002)
    cyl(.02, .02, .15, .25, .218, 'red', 'z')
    tube([(-.2, .3, -.25), (-.5, .2, -.3), (-.45, .6, -.4), (-.15, .95, -.2)], .018, 'cable')
