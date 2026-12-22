"""The /factory3d models. One function per model key of static/js/hall_models.js, modelled after the shop's own machines
(photos in static/img/machines). Axes and helpers: hall_lib.py. SIZE = nominal width, depth, height; the page scales a
model to the size set on the plan."""
from hall_lib import (V, at, beacon, box, console, cyl, feet, finish, grille, group, handle, plate, prism, quad, rot,
                      seam, slab, text, tube)
import hall_lib as L

MODELS = {}


def model(prefix, w, d, h):
    def deco(fn):
        MODELS[f'{prefix}:{fn.__name__.rstrip("_")}'] = (fn, (w, d, h))
        return fn
    return deco


def window(w, h, x, y, z, frame='grey', glass='glass', t=.05):
    """Recessed window: dark glass inside a raised frame; x = centre, y = bottom, z = face it sits on."""
    box(w, h, .02, x, y, z - .005, glass, .004, 1)
    for s in (-1, 1):
        box(t, h + 2 * t, .045, x + s * (w + t) / 2, y - t, z + .012, frame, .008)
        box(w, t, .045, x, y - t if s < 0 else y + h, z + .012, frame, .008)


# ---------------------------------------------------------------- machines
@model('machine', 2.2, 2.2, 2.5)
def vmc(w, d, h):                           # Hurco BMC / Robodrill: white cabin, blue panel, two window doors, pult on an arm
    box(2.0, .2, 1.75, 0, 0, -.15, 'dark', .02)
    feet(2.1, 1.9)
    box(2.08, 1.72, 1.45, 0, .2, -.3, 'white', .03, 3)
    prism([(.42, .2), (.8, .32), (.8, 1.92), (.42, 1.92)], -1.04, -.56, 'blue', .02)
    prism([(.42, .2), (.8, .32), (.8, 1.92), (.42, 1.92)], .62, 1.04, 'white', .02)
    prism([(.42, .2), (.8, .32), (.8, .72), (.42, .72)], -.56, .62, 'white', .015)
    box(1.18, .1, .36, .03, 1.82, .6, 'white', .015)
    box(1.16, 1.12, .02, .03, .7, .5, 'black', 0)
    for x in (-.265, .325):                 # sliding doors
        box(.58, 1.1, .05, x, .72, .72, 'lightgrey', .015)
        box(.42, .86, .02, x, .86, .742, 'glass', .01)
    handle(-.01, 1.25, .745, .4)
    handle(.07, 1.25, .745, .4)
    box(1.6, .42, 1.2, 0, 1.92, -.28, 'white', .03, 3)      # head enclosure
    box(.5, .16, .5, -.35, 2.34, -.45, 'dark', .02)
    grille(.7, .22, 0, 2.02, .322, 6, 'grey')
    grille(.9, .5, 1.042, .7, -.35, 9, 'lightgrey', 'x')
    seam(1.6, 1.045, .25, .1, 'x')
    tube([(.82, 1.98, .3), (.95, 2.05, .75), (.95, 1.75, .92)], .035, 'grey')
    console(.44, .72, .86, 1.38, 1.0, 'dark', 10)
    box(.46, .04, .2, .86, .96, 1.0, 'dark', .01)
    beacon(.72, 1.92, .5, .34)
    box(.9, .5, .5, -.2, .1, -.95, 'grey', .02)             # chip conveyor out of the back
    prism([(-1.08, .55), (-.9, .55), (-.9, 1.15), (-1.08, 1.15)], -.45, .05, 'grey')
    tube([(-.9, 1.7, -1.0), (-1.0, 1.0, -1.06), (-.9, .3, -1.0)], .025, 'cable')


@model('machine', 3.04, 1.25, 2.2)
def lathe(w, d, h):                         # DMG CTX 510 ecoline: white body, two black door blocks, round chuck window, pult on an arm
    feet(2.8, 1.1, n=3)
    prism([(-.5, .1), (.4, .1), (.42, .55), (.3, .68), (-.5, .68)], -1.42, 1.42, 'white', .03, 3)
    prism([(-.55, .62), (.34, .62), (.2, 1.85), (-.55, 1.95)], -1.38, 1.3, 'white', .04, 3)
    prism([(.33, .66), (.4, .66), (.26, 1.88), (.18, 1.88)], -1.36, -.5, 'dark', .03, 3)
    prism([(.33, .66), (.4, .66), (.26, 1.88), (.18, 1.88)], .42, 1.26, 'dark', .03, 3)
    prism([(.33, .74), (.36, .74), (.23, 1.8), (.2, 1.8)], -.5, .42, 'glass', .005, 1)
    n = len(L.PARTS)                        # chuck seen through the window
    cyl(.24, .05, 0, 0, 0, 'steel', 'z')
    cyl(.07, .06, 0, 0, .01, 'black', 'z')
    for a in (90, 210, 330):
        import math
        box(.07, .13, .05, .15 * math.cos(math.radians(a)), .15 * math.sin(math.radians(a)) - .065, .02, 'rough_steel', .008, rz=a - 90)
    group(n, at(-.08, 1.25, .305, rx=-7))
    box(.025, 1.0, .04, .39, .75, .33, 'chrome', .008, rx=-7)
    text('CTX 510 ECOLINE', .085, .84, 1.7, .305, 'white', rx=-7)
    tube([(-.75, .3, .42), (-.75, .28, .56), (-.92, .5, .58), (-.92, .9, .54)], .05, 'white', 12)
    console(.42, .82, -.92, 1.28, .6, 'dark', 6)
    box(.44, .04, .16, -.92, .84, .58, 'dark')
    grille(.6, .5, 1.302, .9, -.2, 9, 'lightgrey', 'x')
    prism([(-.35, .3), (.1, .3), (.1, .75), (-.35, .75)], 1.42, 1.52, 'grey')
    box(.55, .1, .4, 1.25, 1.1, -.4, 'grey', rz=-25)
    box(.7, .22, .45, -.6, 1.94, -.3, 'dark', .03)
    beacon(1.1, 1.88, -.3, .34)
    for x in (-.35, .2):                    # foot pedals
        box(.18, .09, .14, x, 0, .55, 'red', .02)


@model('machine', 2.6, 1.6, 2.2)
def bar_lathe(w, d, h):                     # Benzinger / Star / Twin 42: cream slanted cabinet, dark plinth, small window, pult on top left
    prism([(-.7, .06), (.62, .06), (.72, .34), (.72, .42), (-.7, .42)], -1.27, 1.27, 'burgundy', .02)
    feet(2.4, 1.3)
    prism([(-.72, .42), (.66, .42), (.66, .95), (.3, 1.78), (-.72, 1.78)], -1.24, 1.24, 'cream', .035, 3)
    n = len(L.PARTS)                        # everything on the slanted door face (66.6 deg)
    box(.86, .78, .03, 0, -.39, 0, 'lightgrey', .02)
    box(.66, .52, .02, 0, -.27, .012, 'glass', .02)
    for s in (-1, 1):
        box(.035, .84, .03, s * .5, -.42, 0, 'grey', .006)
    handle(.37, .0, .012, .3)
    group(n, at(.22, 1.37, .49, rx=-23.5))
    n = len(L.PARTS)
    box(.52, .76, .025, 0, -.38, 0, 'white', .02)
    box(.36, .42, .015, 0, -.12, .01, 'dark', .02)
    group(n, at(.93, 1.37, .488, rx=-23.5))
    n = len(L.PARTS)
    box(.5, .5, .02, 0, -.25, 0, 'dark', .015)
    group(n, at(-.72, 1.37, .488, rx=-23.5))
    for x in (-.62, 0, .62):
        seam(.48, x, .45, .662)
    grille(.36, .24, .93, .56, .664, 7, 'lightgrey')
    box(.12, .05, .03, -.3, .75, .67, 'black')
    box(.12, .62, .12, -.85, 1.7, .25, 'grey', .02)
    console(.6, .56, -.82, 2.0 - .1, .42, 'dark', 6)
    box(1.0, .2, .7, .45, 1.78, -.25, 'lightgrey', .03)
    cyl(.13, .24, .75, 2.06, -.3, 'zinc')                   # mist extractor and hose
    tube([(.75, 2.16, -.3), (.8, 2.25, -.5), (.95, 2.1, -.74), (.95, 1.4, -.76)], .05, 'dark')
    beacon(.1, 1.98, -.35, .22)
    grille(.7, .6, 1.242, .75, -.2, 10, 'lightgrey', 'x')
    prism([(-.25, .2), (.25, .2), (.25, .62), (-.25, .62)], 1.24, 1.3, 'dark')
    tube([(-1.1, 1.6, .42), (-1.18, 1.1, .75), (-1.0, .6, .72)], .012, 'hose')


@model('machine', 5.2, 2.6, 2.2)
def laser(w, d, h):                         # open sheet laser: table with slats, gantry, cabinet at the end
    box(4.0, .55, 2.3, -.55, .1, 0, 'slate', .02)
    feet(4.0, 2.2, .1, n=4)
    box(3.75, .03, 2.0, -.55, .64, 0, 'black', 0)
    for i in range(36):                     # supporting slats
        box(.006, .16, 1.96, -2.36 + i * .104, .66, 0, 'rough_steel', 0)
    for s in (-1, 1):
        box(4.05, .2, .16, -.55, .65, s * 1.12, 'white', .02)
        box(3.9, .03, .05, -.55, .85, s * 1.12, 'steel', .004)
        box(.5, .42, .22, -.9, .88, s * 1.12, 'white', .03)
    box(.36, .3, 2.44, -.9, 1.2, 0, 'white', .03, 3)
    text('TRAFCOM', .16, -.9, 1.35, 1.225, 'blue')
    box(.24, .5, .22, -.68, 1.02, .2, 'dark', .03)
    cyl(.05, .2, -.68, .94, .2, 'steel')
    cyl(.045, .1, -.68, .82, .2, 'yellow', r2=.015)
    tube([(-.9, 1.5, -1.0), (0, 1.75, -1.15), (1.4, 1.5, -1.15)], .04, 'cable')
    box(1.0, 2.05, 1.7, 2.05, .05, -.3, 'white', .03, 3)
    seam(1.9, 2.05, .12, .552)
    handle(1.95, 1.1, .55)
    handle(2.15, 1.1, .55)
    grille(.7, .3, 2.05, 1.65, .556, 7, 'grey')
    console(.5, .8, 2.05, 1.2, .95, 'dark', 12)
    box(.12, .85, .12, 2.05, .05, .85, 'grey', .02)
    beacon(1.7, 2.1, -.3)


@model('machine', 2.6, 5.2, 2.4)
def laser_cabin(w, d, h):                   # Aore PG3015 / Eckert: black front with laser-safe glass, long white panelled cabin
    feet(2.3, 5.0, .12, n=2)
    box(2.3, .14, 4.9, 0, .1, -.1, 'dark', .01)
    box(2.36, 2.02, 4.5, 0, .22, -.3, 'white', .03, 3)
    for s in (-1, 1):                       # cover panels with seams and handles on both long sides
        for i in range(6):
            seam(1.96, s * 1.182, .25, -2.5 + i * .82, 'x', .01)
        box(.008, .01, 4.4, s * 1.182, .78, -.3, 'black', 0)
        for i in range(5):
            box(.014, .16, .035, s * 1.184, .5, -1.85 + i * .82, 'black', .004)
        for i in (1, 3):
            grille(.5, .22, s * 1.184, 1.8, -2.1 + i * .82, 6, 'lightgrey', 'x')
    for s in (-1, 1):                       # front frame
        box(.14, 2.26, .5, s * 1.19, .08, 2.2, 'lightgrey', .04, 3)
    box(2.5, .14, .46, 0, 2.18, 2.2, 'dark', .03)
    box(2.26, 2.0, .3, 0, .18, 2.2, 'dark', .02)
    box(.86, 1.86, .04, -.42, .24, 2.36, 'black', .015)     # door with green glass
    box(.5, 1.0, .02, -.42, .86, 2.378, 'laserglass', .02)
    box(.02, 1.5, .02, -.93, .4, 2.36, 'led', .004, 1)
    handle(-.08, 1.2, 2.38, .5)
    box(.62, 1.86, .03, .62, .24, 2.355, 'dark', .015)
    box(.1, .9, .08, .62, .9, 2.4, 'grey', .015)
    n = len(L.PARTS)
    box(.56, .36, .04, 0, -.18, 0, 'dark', .012)
    quad(.51, .31, 0, 0, .022, 'screen')
    group(n, at(.62, 1.68, 2.48, rx=-6))
    box(.56, .03, .2, .62, 1.18, 2.5, 'dark', .008)
    quad(.5, .17, .62, 1.213, 2.5, 'keys', rx=88)
    box(2.2, .1, .02, 0, .1, 2.44, 'hazard', 0)
    quad(2.2, .09, 0, .155, 2.452, 'hazard')
    beacon(.95, 2.32, 2.1, .4)
    for z in (-1.9, -.9):                   # extraction on the roof
        box(.8, .16, .6, -.4, 2.24, z, 'lightgrey', .02)
    cyl(.13, .3, .5, 2.36, -2.0, 'zinc')
    box(1.9, .5, .02, 0, .75, -2.556, 'black', 0)


@model('machine', 4.0, 1.7, 2.8)
def press(w, d, h):                         # Durma AD-ES / AD-R: C-frames, white upper beam, clamps, die, front supports, hanging pult
    hw = 1.6
    for s in (-1, 1):                       # C-shaped side frames
        x = s * hw
        prism([(-.8, 0), (.45, 0), (.45, .88), (.0, .88), (.0, 1.32), (.42, 1.32), (.42, 2.72), (-.8, 2.72)], x - .06, x + .06, 'slate', .012)
        box(.3, 2.62, .55, s * (hw + .19), .08, -.4, 'white', .03)
    box(3.08, .86, .16, 0, 0, .1, 'white', .015)            # lower beam
    box(3.08, .06, .3, 0, .86, .1, 'rough_steel', .006)
    box(3.0, .1, .06, 0, .92, .1, 'steel', .006)
    box(3.08, .75, .12, 0, 1.36, .1, 'lightgrey', .012)     # ram
    for i in range(12):                     # punch clamps
        box(.17, .12, .1, -1.38 + i * .25, 1.29, .15, 'white', .01)
        cyl(.018, .02, -1.38 + i * .25, 1.35, .206, 'black', 'z', 6, 0)
    prism([(.08, 1.3), (.14, 1.3), (.115, 1.08), (.105, 1.08)], -1.5, 1.5, 'steel', .002, 1)
    box(3.75, .72, .62, 0, 2.05, .18, 'white', .04, 3)      # upper housing
    box(3.75, .07, .02, 0, 2.08, .49, 'red', .004)
    text('DURMA', .24, 1.2, 2.48, .492, 'red')
    for s in (-1, 1):                       # hydraulic cylinders behind the housing
        cyl(.13, .5, s * 1.25, 2.4, -.25, 'steel')
    box(2.6, .34, .5, 0, 2.3, -.45, 'grey', .03)
    for x in (-.75, .25):                   # triangular warning signs
        plate([(x - .07, 1.62), (x + .07, 1.62), (x, 1.74)], .16, .166, 'yellow', 0)
    for x in (-.9, .9):                     # front sheet supports
        box(.09, .07, .62, x, .86, .5, 'dark', .008)
        box(.05, .02, .6, x, .93, .5, 'steel', .004)
        prism([(.2, .5), (.24, .5), (.72, .86), (.2, .86)], x - .02, x + .02, 'dark', .004)
    box(3.0, .03, .5, 0, .95, -.4, 'rough_steel', .004)     # back gauge
    for x in (-.8, .8):
        box(.14, .12, .12, x, .98, -.18, 'dark', .01)
    box(.45, 1.75, .6, 1.72, .1, -.5, 'grey', .02)          # cabinet
    tube([(1.7, 2.72, .1), (1.95, 2.76, .4), (1.85, 2.2, .68)], .035, 'grey')
    console(.4, .62, 1.84, 1.62, .78, 'lightgrey', 6, ry=-15)
    tube([(.35, .03, .75), (.5, .02, .5), (.9, .02, .3)], .01, 'cable')
    box(.32, .1, .2, .3, 0, .74, 'yellow', .03)             # foot pedal
    for s in (-1, 1):
        box(.35, .05, 1.5, s * hw, 0, -.1, 'dark', .008)


@model('machine', 1.78, .79, 1.6)
def compressor(w, d, h):                    # EM15H: canopy on top of a horizontal air receiver
    cyl(.27, 1.35, 0, .42, 0, 'navy', 'x', 40, .05)
    for s in (-1, 1):
        cyl(.27, .12, s * .73, .42, 0, 'navy', 'x', 40, r2=.15 if s > 0 else .27) if s > 0 else cyl(.15, .12, -.73, .42, 0, 'navy', 'x', 40, r2=.27)
        for z in (-.22, .22):
            box(.08, .3, .06, s * .5, 0, z, 'dark', .01)
        box(.14, .02, .6, s * .5, 0, 0, 'dark', .004)
    box(1.72, .06, .74, 0, .7, 0, 'dark', .01)
    box(1.7, .82, .72, 0, .76, 0, 'navy', .03, 3)
    for x in (-.28, .28):
        seam(.76, x, .79, .362)
    grille(.44, .5, -.56, .9, .364, 11, 'dark')
    grille(.5, .5, .852, .92, 0, 11, 'dark', 'x')
    console(.34, .3, .55, 1.32, .374, 'dark', 0, thick=.03)
    handle(-.02, 1.15, .36, .14, 'black')
    text('EM15H', .1, 0, 1.45, .364, 'white')
    grille(.7, .02, -.3, 1.58, 0, 1)
    cyl(.05, .18, -.72, .98, .3, 'chrome')
    cyl(.05, .015, .35, .62, .285, 'white', 'z')
    tube([(.78, .75, -.25), (.86, .6, -.3), (.7, .5, -.2)], .025, 'steel')


@model('machine', 2.0, 2.0, 2.8)
def dark_box(w, d, h):                      # shot-blasting / dust cabinet: dark panelled housing, hopper and bin
    box(1.96, 2.3, 1.35, 0, .3, -.28, 'dark', .03, 3)
    for s in (-1, 1):
        for z in (-.88, .32):
            box(.12, .32, .12, s * .88, 0, z, 'slate', .01)
    for x in (-.33, .33):
        seam(2.2, x, .35, .397)
    box(1.1, 1.3, .05, -.33, 1.05, .4, 'slate', .02)
    box(.7, .6, .02, -.33, 1.6, .428, 'glass', .02)
    handle(.12, 1.6, .425, .4)
    prism([(.38, .95), (.95, .75), (.95, .68), (.38, .5)], -.9, .3, 'zinc', .01)
    prism([(.45, .08), (.95, .08), (.98, .5), (.42, .5)], -.75, .15, 'blue', .015)
    console(.38, .6, .68, 1.55, .5, 'grey', 0)
    grille(.8, .5, .982, 1.6, -.3, 9, 'slate', 'x')
    cyl(.24, .16, -.4, 2.68, -.4, 'zinc')
    tube([(.4, 2.55, -.4), (.4, 2.78, -.4), (.4, 2.72, -.85), (.4, 2.0, -.98)], .09, 'zinc', 12)
    beacon(.8, 2.6, .1, .2)


def _robot(color):                          # six-axis arm on a pedestal, reaching to the front
    box(.5, .04, .5, 0, 0, 0, 'dark', .006)
    for x in (-.2, .2):
        for z in (-.2, .2):
            cyl(.018, .03, x, .05, z, 'steel', n=6, bev=0)
    cyl(.15, .3, 0, .19, 0, 'dark', n=36)
    cyl(.2, .06, 0, .36, 0, color, n=40, bev=.015)
    cyl(.18, .2, 0, .48, 0, color, n=40, bev=.03)
    box(.3, .24, .22, 0, .52, .02, color, .05, 4)
    cyl(.12, .36, 0, .7, .06, color, 'x', 36, .02)
    cyl(.08, .4, 0, .7, .06, 'dark', 'x', 28)
    n = len(L.PARTS)                        # lower arm
    box(.13, .68, .17, 0, 0, 0, color, .04, 4)
    cyl(.1, .3, 0, .68, 0, color, 'x', 36, .02)
    cyl(.065, .34, 0, .68, 0, 'dark', 'x', 28)
    group(n, at(0, .7, .06, rx=12))
    n = len(L.PARTS)                        # upper arm, wrist, gripper
    box(.2, .2, .26, 0, -.05, .02, color, .05, 4)
    cyl(.075, .55, 0, .04, .38, color, 'z', 32, .015, r2=.075)
    box(.13, .13, .16, 0, -.025, .68, color, .035, 4)
    cyl(.05, .16, 0, .04, .72, 'dark', 'x')
    cyl(.045, .1, 0, .04, .8, 'steel', 'z')
    box(.14, .04, .05, 0, .02, .87, 'dark', .008)
    for s in (-1, 1):
        box(.018, .035, .12, s * .055, .02, .95, 'steel', .004)
    tube([(.0, .16, 0), (.04, .24, .2), (.02, .13, .5), (0, .12, .7)], .022, 'cable')
    group(n, at(0, 1.365, .2, rx=24))
    tube([(.1, .4, -.15), (.18, .8, -.18), (.14, 1.2, .0), (.06, 1.5, .12)], .022, 'cable')


@model('machine', .5, .5, 1.6)
def robot(w, d, h):
    _robot('orange')


@model('machine', .5, .5, 1.6)
def robot_green(w, d, h):                   # LT1500-C-6
    _robot('green')


@model('machine', 5.8, 1.6, 3.2)
def sheet_lift(w, d, h):                    # Polymeta LS3015: dark column, orange-red jib, vacuum frame over a stack of sheets
    cx, fx = -2.55, .9
    box(.62, .04, .62, cx, 0, 0, 'navy', .006)
    for sx, sz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        prism([(0, .04), (.16, .04), (0, .4)], -.01, .01, 'navy', 0)
        L.PARTS[-1].matrix_world = at(cx + sx * .13, 0, sz * .13, ry={(1, 0): 90, (-1, 0): -90, (0, 1): 0, (0, -1): 180}[(sx, sz)])
        cyl(.02, .04, cx + (sx + sz) * .25, .055, (sz - sx) * .25, 'steel', n=6, bev=0)
    box(.28, 2.9, .28, cx, .04, 0, 'navy', .02, 3)
    cyl(.17, .14, cx, 2.98, 0, 'dark')
    for y, t in ((2.84, .03), (3.1, .03)):  # I-beam jib with bracing
        box(5.1, t, .2, .05, y, 0, 'orange', .004)
    box(5.1, .26, .025, .05, 2.85, 0, 'orange', 0)
    tube([(cx + .1, 2.4, 0), (cx + .75, 2.86, 0)], .05, 'orange', smooth=False)
    box(.3, .16, .26, fx, 2.72, 0, 'dark', .02)
    for s in (-1, 1):
        for x in (-.1, .1):
            cyl(.04, .03, fx + x, 2.9, s * .1, 'steel', 'z', 16)
    cyl(.075, 1.0, fx, 2.18, 0, 'steel')
    cyl(.035, .45, fx, 1.5, 0, 'chrome')
    box(.3, .14, .3, fx, 1.24, 0, 'vac_green', .02)
    box(3.2, .07, .09, fx, 1.16, 0, 'orange', .008)
    for f in (-1.35, -.45, .45, 1.35):
        box(.06, .05, 1.15, fx + f, 1.17, 0, 'orange', .006)
        for s in (-1, 1):
            cyl(.012, .14, fx + f, 1.12, s * .52, 'steel', n=10, bev=0)
            cyl(.05, .05, fx + f, 1.04, s * .52, 'rubber', r2=.03)
            cyl(.08, .025, fx + f, 1.0, s * .52, 'rubber', r2=.05)
    tube([(fx, 1.35, .15), (fx + .35, 1.2, .5), (fx + .5, 1.15, .75)], .018, 'dark')
    tube([(cx, 2.7, .16), (-1.6, 2.3, .16), (-1.0, 2.78, .14), (-.2, 2.35, .14), (.5, 2.75, .12), (fx, 2.1, .1)], .012, 'hose')
    for z in (-.6, 0, .6):                  # pallet and sheets
        box(3.0, .08, .1, fx, 0, z, 'wood', .004)
    for i in range(11):
        box(.18, .025, 1.5, fx - 1.4 + i * .28, .08, 0, 'wood', .003)
    for i in range(7):
        box(3.0, .012, 1.5, fx + (i % 3 - 1) * .006, .107 + i * .014, (i % 2) * .008, 'steel', 0)


@model('machine', 1, 1, 1)
def box_(w, d, h):                          # anything without a model of its own: closed steel cabinet
    L.box(.96, .92, .94, 0, .06, 0, 'grey', .02, 3)
    L.box(.9, .06, .86, 0, 0, 0, 'dark', .005)
    seam(.84, 0, .11, .472)
    handle(.06, .55, .47, .16)
    grille(.34, .16, -.24, .72, .474, 5, 'slate')


# ---------------------------------------------------------------- accessories, built along X (see buildAccessory)
@model('acc', 3.5, .7, .8)
def bar(w, d, h):                           # bar feeder
    prism([(-.32, .3), (.32, .3), (.35, .5), (.3, .74), (-.3, .74), (-.35, .5)], -1.72, 1.72, 'lightgrey', .02)
    box(3.36, .04, .56, 0, .74, 0, 'white', .015)
    for x in (-1.3, 1.3):
        prism([(-.22, .04), (.22, .04), (.14, .32), (-.14, .32)], x - .14, x + .14, 'dark', .012)
        box(.4, .04, .62, x, 0, 0, 'dark', .008)
    for x in (-.85, 0, .85):
        seam(.2, x, .52, .34)
        box(.16, .03, .03, x + .4, .62, .335, 'black', .006)
    cyl(.05, .2, 1.72, .56, 0, 'steel', 'x')
    box(.26, .2, .06, 1.3, .5, .36, 'dark', .015)
    quad(.2, .12, 1.3, .61, .394, 'screen')


@model('acc', 3.5, 1.9, .9)
def table(w, d, h):                         # laser exchange table with slats
    for s in (-1, 1):
        box(3.46, .14, .1, 0, .6, s * .88, 'dark', .012)
        box(3.4, .03, .05, 0, .74, s * .88, 'steel', .003)
        box(3.3, .1, .08, 0, .22, s * .8, 'slate', .01)
        for x in (-1.6, -.5, .5, 1.6):
            box(.1, .62, .1, x, .03, s * .82, 'slate', .008)
            cyl(.07, .03, x, .015, s * .82, 'rubber', n=16)
    for x in (-1.68, 1.68):
        box(.1, .14, 1.7, x, .6, 0, 'dark', .012)
    for i in range(32):
        box(.006, .13, 1.66, -1.6 + i * .1032, .7, 0, 'rough_steel', 0)
    box(1.9, .012, 1.3, -.4, .83, .05, 'steel', .002, 1)
    box(3.3, .04, .02, 0, .64, .935, 'yellow', .004)


# ---------------------------------------------------------------- equipment
@model('equip', .6, .3, .7)
def inverter(w, d, h):
    box(.56, .68, .2, 0, .01, .04, 'white', .035, 4)
    box(.5, .62, .1, 0, .04, -.1, 'zinc', .004)
    for i in range(15):                     # heat sink
        box(.008, .6, .1, -.23 + i * .033, .05, -.1, 'grey', 0)
    box(.3, .16, .012, 0, .43, .142, 'black', .012)
    quad(.2, .1, -.03, .51, .15, 'screen')
    cyl(.008, .004, .12, .51, .15, 'led', 'z', 12, 0)
    for x in (-.16, -.08, 0, .08, .16):
        cyl(.014, .05, x, .0, .05, 'dark', n=12)
    cyl(.022, .03, -.2, .1, .15, 'redlamp', 'z')


@model('equip', .6, .6, 1.8)
def battery(w, d, h):
    box(.56, .1, .54, 0, 0, 0, 'dark', .008)
    for i in range(9):
        y = .1 + i * .17
        box(.6, .162, .56, 0, y, 0, 'white', .014, 3)
        box(.44, .05, .006, 0, y + .055, .281, 'lightgrey', .004)
        cyl(.006, .006, .25, y + .08, .283, 'led', 'z', 10, 0)
    box(.6, .16, .56, 0, 1.635, 0, 'dark', .014, 3)
    quad(.18, .08, -.12, 1.715, .284, 'screen')
    box(.2, .012, .006, .14, 1.71, .282, 'led', 0)
    tube([(.31, 1.7, -.1), (.35, 1.0, -.12), (.31, .3, -.1)], .014, 'cable')


@model('equip', .8, .25, 1.2)
def panel(w, d, h):                         # distribution board
    box(.8, 1.2, .2, 0, 0, -.025, 'lightgrey', .01)
    box(.76, 1.16, .02, 0, .02, .085, 'lightgrey', .012)
    seam(1.14, -.375, .03, .094)
    for y in (.5, .72):
        cyl(.018, .02, .31, y, .1, 'black', 'z', 16)
    plate([(-.07, .82), (.07, .82), (0, .94)], .095, .098, 'yellow', 0)
    box(.42, .13, .01, 0, .98, .096, 'glass', .006)
    for x, c in ((-.12, 'redlamp'), (-.04, 'amber'), (.04, 'led')):
        cyl(.014, .02, x, .7, .1, c, 'z', 16)
    cyl(.03, .05, .15, .7, .11, 'redlamp', 'z', 20)
    for i in range(4):
        tube([(-.2 + i * .13, 1.19, -.03), (-.2 + i * .13, 1.2, -.03)], .02, 'dark')


@model('equip', 1.0, .12, .45)
def convector(w, d, h):                     # wall convector; its white parts are recoloured by the live state
    prism([(-.05, .04), (.045, .0), (.055, .06), (.055, .38), (.02, .45), (-.05, .45)], -.5, .5, 'white', .012, 3)
    box(.84, .008, .012, 0, .085, .053, 'black', 0)
    for i in range(6):
        box(.86, .006, .012, 0, .3 + i * .02, .054, 'dark', 0)
    quad(.08, .035, .4, .2, .0565, 'screen')


@model('equip', .08, .03, .08)
def sensor(w, d, h):
    box(.08, .08, .024, 0, 0, 0, 'white', .01, 3)
    box(.05, .026, .002, 0, .038, .012, 'black', 0)
    for i in range(4):
        box(.036, .002, .002, 0, .01 + i * .005, .012, 'dark', 0)
    cyl(.002, .002, .03, .07, .012, 'led', 'z', 8, 0)


@model('equip', .15, .15, .12)
def camera(w, d, h):                        # dome camera
    import bmesh
    from mathutils import Matrix
    cyl(.07, .035, 0, .1, 0, 'white', n=36)
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=14, radius=.055)
    L._add(bm, 'glass').matrix_world = Matrix.Translation(V(0, .08, 0))
    cyl(.02, .03, 0, .05, .045, 'black', 'z')


@model('equip', 1.0, .8, 1.4)
def heatpump(w, d, h):                      # Heliotherm: white cabinet with a dark front strip and display
    box(.94, .06, .74, 0, 0, 0, 'dark', .006)
    box(1.0, 1.3, .78, 0, .06, 0, 'white', .03, 3)
    box(1.0, .04, .78, 0, 1.36, 0, 'dark', .012)
    box(.34, 1.26, .014, -.3, .08, .387, 'dark', .008)
    quad(.2, .13, -.3, 1.08, .3955, 'screen')
    seam(1.24, .18, .08, .391)
    text('HELIOTHERM', .06, .25, 1.24, .392, 'grey')
    grille(.5, .4, .502, .2, 0, 8, 'lightgrey', 'x')
    for x, c in ((-.25, 'zinc'), (-.1, 'zinc'), (.1, 'dark'), (.25, 'dark')):
        cyl(.03, .12, x, 1.42, -.2, c)


@model('equip', .45, .25, .1)
def network(w, d, h):                       # 24-port switch
    box(.44, .09, .23, 0, .005, 0, 'slate', .004)
    box(.45, .092, .006, 0, .004, .117, 'dark', .003)
    for r in range(2):
        for i in range(12):
            x = -.17 + i * .0262
            box(.018, .02, .004, x, .018 + r * .036, .1205, 'black', 0)
            if (i * 5 + r) % 3:
                box(.004, .004, .003, x + .005, .041 + r * .036, .1215, 'led', 0)
    for i in range(2):
        box(.022, .018, .004, .17 + i * .028, .02, .1205, 'zinc', 0)


@model('equip', .45, .7, .09)
def server(w, d, h):                        # HP DL380p, 2U
    box(.44, .086, .68, 0, .002, -.01, 'zinc', .002, 1)
    for s in (-1, 1):
        box(.02, .088, .02, s * .215, .001, .34, 'dark', .003)
    for r in range(2):
        for i in range(8):
            x = -.17 + i * .042
            box(.039, .036, .012, x, .006 + r * .04, .335, 'dark', .003)
            box(.003, .024, .003, x + .013, .012 + r * .04, .342, 'led' if (i + r) % 4 == 0 else 'grey', 0)
    box(.045, .076, .012, .177, .006, .335, 'black', .003)
    cyl(.006, .004, .177, .06, .343, 'led', 'z', 14, 0)


# ---------------------------------------------------------------- props
@model('fixture', .65, .22, .62)
def extinguishers(w, d, h):
    for i in (-1, 0, 1):
        x = i * .21
        cyl(.075, .44, x, .25, 0, 'red', n=32, bev=.03)
        cyl(.022, .06, x, .5, 0, 'steel', n=16)
        box(.03, .025, .11, x, .53, .01, 'black', .006)
        tube([(x + .02, .51, 0), (x + .1, .48, .03), (x + .085, .25, .05)], .01, 'rubber')
        box(.09, .15, .002, x, .22, .076, 'white', 0)


@model('fixture', .6, .2, .6)
def hose_reel(w, d, h):
    for z in (-.06, .06):
        cyl(.28, .015, 0, .3, z, 'teal', 'z', 48)
    for r in (.24, .2, .16):
        cyl(r, .1, 0, .3, 0, 'rubber', 'z', 40)
    cyl(.06, .16, 0, .3, .01, 'dark', 'z')
    box(.12, .5, .03, 0, .05, -.085, 'grey', .006)
    tube([(.2, .2, .0), (.28, .05, .02), (.24, .0, .05)], .012, 'rubber')


@model('fixture', .7, .45, .95)
def tool_cart(w, d, h):
    box(.68, .72, .43, 0, .14, 0, 'red', .015)
    ys = [.17, .29, .41, .51, .61, .70]
    for i, y in enumerate(ys):
        dh = (ys[i + 1] if i + 1 < len(ys) else .82) - y - .012
        box(.62, dh, .02, 0, y, .22, 'red', .006)
        box(.56, .014, .016, 0, y + dh - .022, .234, 'steel', .003)
    box(.7, .03, .45, 0, .86, 0, 'rubber', .01)
    for s in (-1, 1):
        for z in (-.15, .15):
            cyl(.055, .03, s * .27, .055, z, 'rubber', 'x', 20)
            box(.05, .06, .06, s * .27, .09, z, 'steel', .004)
    cyl(.012, .4, .37, .8, 0, 'chrome', 'z', 12)


@model('fixture', .8, .8, .9)
def armchair(w, d, h):
    box(.76, .2, .74, 0, .1, 0, 'leather', .04, 4)
    box(.52, .16, .56, 0, .29, .06, 'leather', .06, 5)
    box(.56, .52, .2, 0, .36, -.27, 'leather', .08, 5, rx=-10)
    for s in (-1, 1):
        box(.15, .4, .72, s * .32, .2, .02, 'leather', .06, 5)
        for z in (-.3, .3):
            cyl(.025, .1, s * .3, .05, z, 'dark', n=14)


@model('fixture', 1.4, .06, .8)
def tv(w, d, h):
    box(1.4, .8, .035, 0, 0, -.008, 'black', .008)
    box(1.37, .765, .004, 0, .02, .01, 'glass', 0)
    box(.5, .4, .03, 0, .2, -.03, 'dark', .008)
    cyl(.004, .003, .65, .01, .011, 'redlamp', 'z', 8, 0)


@model('fixture', 1.8, .6, 1.9)
def locker(w, d, h):
    box(1.8, .08, .56, 0, 0, 0, 'dark', .004)
    box(1.8, 1.82, .57, 0, .08, -.01, 'zinc', .008)
    for i in range(4):
        x = -.675 + i * .45
        box(.435, 1.78, .02, x, .1, .28, 'lightgrey', .005)
        for k in range(4):
            box(.2, .008, .006, x, 1.6 + k * .03, .291, 'black', 0)
        box(.02, .1, .02, x + .17, .98, .295, 'dark', .004)


@model('fixture', .5, .6, 1.7)
def drill_press(w, d, h):
    box(.42, .06, .56, 0, 0, 0, 'slate', .015)
    cyl(.045, 1.4, 0, .75, -.18, 'steel')
    box(.24, .3, .5, 0, 1.36, -.02, 'teal', .04, 4)
    prism([(-.28, 1.62), (.2, 1.62), (.16, 1.7), (-.24, 1.7)], -.12, .12, 'dark')
    cyl(.09, .26, 0, 1.46, -.26, 'dark')
    cyl(.045, .14, 0, 1.3, .12, 'steel')
    cyl(.028, .08, 0, 1.2, .12, 'rough_steel', r2=.02)
    cyl(.007, .14, 0, 1.1, .12, 'steel', n=10, bev=0)
    box(.34, .04, .32, 0, .82, .1, 'rough_steel', .01)
    cyl(.07, .1, 0, .83, -.18, 'slate')
    for a in (0, 120, 240):
        n = len(L.PARTS)
        cyl(.008, .2, 0, .1, 0, 'steel', n=10, bev=0)
        cyl(.018, .04, 0, .2, 0, 'black', n=14)
        group(n, at(.15, 1.42, .1, rx=a))
    cyl(.022, .02, -.06, 1.5, .235, 'redlamp', 'z')


@model('fixture', 1.8, .6, 2.0)
def shelf(w, d, h):                         # rack with boxes and bars
    for sx in (-1, 1):
        for sz in (-1, 1):
            box(.05, 2.0, .05, sx * .87, 0, sz * .27, 'blue', .004)
        tube([(sx * .87, .2, -.27), (sx * .87, 1.0, .27), (sx * .87, 1.8, -.27)], .008, 'steel', smooth=False)
    cols = ['blue', 'grey', 'red', 'wood', 'yellow', 'dark', 'wood']
    for i, y in enumerate((.12, .72, 1.32, 1.9)):
        for sz in (-1, 1):
            box(1.7, .07, .03, 0, y, sz * .27, 'orange', .004)
        box(1.7, .02, .52, 0, y + .06, 0, 'zinc', .003)
        if i < 3:
            for k in range(4):
                hh = .2 + .06 * ((k * 3 + i) % 4)
                box(.34, hh, .4, -.62 + k * .41, y + .08, .02, cols[(k + i * 2) % 7], .012)


@model('fixture', 1.8, .8, .75)
def desk(w, d, h):
    box(1.8, .035, .8, 0, .715, 0, 'wood', .008)
    for sx in (-1, 1):
        for sz in (-1, 1):
            box(.05, .715, .05, sx * .84, 0, sz * .34, 'dark', .005)
        box(.04, .05, .66, sx * .84, .66, 0, 'dark', .004)
    for sz in (-1, 1):
        box(1.66, .05, .04, 0, .66, sz * .34, 'dark', .004)


@model('fixture', .5, .5, .45)
def stool(w, d, h):
    box(.42, .05, .42, 0, .4, 0, 'slate', .02, 3)
    for sx in (-1, 1):
        for sz in (-1, 1):
            tube([(sx * .17, .4, sz * .17), (sx * .21, 0, sz * .21)], .014, 'chrome', smooth=False)


@model('fixture', 2.4, .57, .9)
def counter(w, d, h):                       # kitchen counter
    box(2.4, .1, .48, 0, 0, -.03, 'dark', .003)
    box(2.4, .76, .53, 0, .1, -.02, 'white', .003)
    box(2.4, .04, .57, 0, .86, 0, 'worktop', .006)
    for i in range(4):
        box(.59, .74, .02, -.9 + i * .6, .11, .25, 'white', .005)
        cyl(.007, .2, -.9 + i * .6, .8, .285, 'steel', 'x', 10, 0)


@model('fixture', .45, .38, .15)
def sink(w, d, h):
    slab([(-.22, -.19), (.22, -.19), (.22, .08), (.12, .18), (-.12, .18), (-.22, .08)], 0, .14, 'ceramic', .03, 4)
    cyl(.13, .006, 0, .141, .02, 'lightgrey', n=32, bev=0)
    tube([(0, .13, -.15), (0, .3, -.14), (0, .28, -.03)], .012, 'chrome')


@model('fixture', .4, .56, .4)
def toilet(w, d, h):
    cyl(.11, .3, 0, .15, .0, 'ceramic', n=32, r2=.17)
    slab([(-.17, -.2), (.17, -.2), (.18, .1), (.1, .25), (-.1, .25), (-.18, .1)], .28, .4, 'ceramic', .04, 4)
    slab([(-.16, -.16), (.16, -.16), (.17, .1), (.09, .24), (-.09, .24), (-.17, .1)], .395, .42, 'white', .01)
    box(.36, .36, .14, 0, .36, -.21, 'ceramic', .03, 4)


def build(key):
    fn, dim = MODELS[key]
    L.PARTS.clear()
    fn(*dim)
    return finish(key, dim)
