// What shades the solar panels and when - shared by the 3D map (/factory3d) and the roof page (/admin/solar-roof), so that both always say
// the same. Everything is in the hall's metres (X along the ridge, Y up, Z towards the front); slope 0 = back (south-west), 1 = front.
import * as THREE from 'three';

export const RISE = 1.6, HALL_AZ = 307;                        // ridge above the eave (fitted to the inverters' log, see solar.py); compass direction of the hall's +X (satellite picture, 2026-12-22)

export function sunVector(az, alt, x = HALL_AZ) {              // unit vector towards the sun; x = compass direction of +X (default: the hall's)
    const a = (az - x) * Math.PI / 180, h = alt * Math.PI / 180;
    return new THREE.Vector3(Math.cos(a) * Math.cos(h), Math.sin(h), Math.sin(a) * Math.cos(h));
}

// Where column `col` of a row starts along X (m), measured on the straightened satellite picture (2026-12-22, +-0.2 m): 86 modules a slope in separate fields.
// Back slope: 11 columns, 3 columns, one single module at the eave, 3 columns near the far gable. Front: 11, 6, one single module at the eave.
export function solarX(back, row, col, l) {
    if (col <= 11) return (back ? 2.6 : 1.0) + (col - 1) * l;
    const eave = row === 5 ? 1 : 0;                            // the eave row holds the single module
    if (back && col > 14 + eave) return 48.1 + (col - 15 - eave) * l;
    return (back ? 28.1 : 28.3) + (col - 12) * l;
}

// Modules the owner plans to add (2026-12-22, 10 back + 24 front): [row, start along X in m, future string] per slope. Only drawn on the two maps for
// admins - not SolarPanel rows, so no count, shade or expected production sees them. Once mounted: SolarPanel rows + their columns in solarX() / solar.py.
// REWIRED = mounted modules that change their string then: [row, col, future string].
export function plannedPanels(l) {
    const rows = [1, 2, 3, 4, 5], end = 28.3 + 6 * l;          // end of the front slope's last full column
    return [
        [...rows.map(r => [r, 2.6 - l, 6 - r]), ...[1, 2, 3, 4].map(r => [r, 28.1 + 3 * l, 6 - r]), [1, 48.1 - l, 6]],
        [0, 1, 2, 3, 4].flatMap(k => rows.filter(r => k || r < 5).map(r => [r, end + k * l, k < 2 ? 8 : 6])),
    ];
}
export const REWIRED = [[[5, 15, 1]], [[5, 18, 8]]];

export function slopeGroup(i, { W, D, H }) {                   // empty group lying on slope i; modulePos() is in its coordinates
    const g = new THREE.Group(), s = i === 0 ? -1 : 1;
    g.position.set(W / 2, H + RISE / 2 + 0.05, D / 2 + s * D / 4);
    g.rotation.x = s * Math.atan2(RISE, D / 2);
    return g;
}
export function modulePos(i, row, col, { W, D, l, w }, x0 = solarX(i === 0, row, col, l)) {
    const run = Math.hypot(D / 2, RISE), d = 0.3 + (row - 0.5) * w;      // d = distance from the ridge along the slope
    return new THREE.Vector3(x0 + l / 2 - W / 2, 0.16, i === 0 ? run / 2 - d : d - run / 2);
}

// the raised cap on the back slope: nearly flat, level with the ridge, ~1 m above the slope at the eave and 0.7 m past the wall (by its shadow); and the chimney
export function roofCasters({ D, H }, capMat, trimMat) {
    const half = D / 2, side = new THREE.Shape([[0.1, H], [-half + 0.1, H + RISE], [-half + 0.1, H + RISE + 0.2], [0.1, H + RISE]].map(([x, y]) => new THREE.Vector2(x, y)));
    const body = new THREE.Mesh(new THREE.ExtrudeGeometry(side, { depth: 4.5, bevelEnabled: false }), capMat);
    body.rotation.y = Math.PI / 2; body.position.x = 39.75;
    const lid = new THREE.Mesh(new THREE.BoxGeometry(4.8, 0.14, half + 0.75), trimMat);
    lid.position.set(42.0, H + RISE + 0.15, (half - 0.75) / 2); lid.rotation.x = -Math.atan2(0.2, half);
    const chimney = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.22, 0.9, 20), trimMat);
    chimney.position.set(39.55, H + RISE + 0.3, half - 0.35);
    body.userData.shade = lid.userData.shade = 'cap'; chimney.userData.shade = 'chimney';
    return [body, lid, chimney];
}

// 5 points of every module are checked against the mountains (blocked(p, v), see hall_terrain.js; null = only `behind` is known) and the casters.
// modules: objects with userData.slope; each gets userData.shade = [causes] (userData.l / w = its own size when they differ). Result per slope: {total, shaded, light: sunlit part of the points, by: {cause: modules}}
const ray = new THREE.Raycaster(), P = new THREE.Vector3();
export function panelShade(modules, casters, v, { l, w, blocked = null, behind = false, slopes = 2 }) {
    const res = Array.from({ length: slopes }, () => ({ total: 0, shaded: 0, light: 0, by: {} })), at = (a, b) => [[0, 0], [-a, -b], [a, -b], [-a, b], [a, b]];
    let sunny = !blocked && !behind;
    casters.forEach(c => c.updateWorldMatrix(true, false));
    modules.forEach(m => {
        const why = new Set(), s = res[m.userData.slope]; let free = 0;
        m.updateWorldMatrix(true, false);
        at((m.userData.l || l) * 0.45, (m.userData.w || w) * 0.45).forEach(([a, b]) => {
            m.localToWorld(P.set(a, 0.05, b)); let c = null;
            if (behind || (blocked && blocked(P, v))) c = 'mountain';
            else { sunny = true; ray.set(P, v); const hit = ray.intersectObjects(casters, false)[0]; if (hit) c = hit.object.userData.shade || 'block'; }
            if (c) why.add(c); else free++;
        });
        m.userData.shade = [...why]; s.total++; s.light += free / 5;
        if (why.size) { s.shaded++; why.forEach(c => { s.by[c] = (s.by[c] || 0) + 1; }); }
    });
    res.forEach(s => { s.light = s.total ? s.light / s.total : 0; });
    res.sunny = sunny;                                         // false = every panel is behind the mountain
    return res;
}

export const hm = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(Math.round(m % 60)).padStart(2, '0');

// the whole year (weeks from /api/hall/sun/year): a column per week, 5 to 21 h downwards; yellow = direct sun, grey = the sun is up but behind the mountain
const YR = { l: 26, b: 14, h0: 300, h1: 1260 }, dayNo = s => (Date.parse(s) - Date.parse(s.slice(0, 4) + '-01-01')) / 864e5;
export function drawSunYear(c, weeks, date, minute) {
    const w = c.clientWidth, h = c.clientHeight, r = devicePixelRatio;
    if (!w) return;
    c.width = w * r; c.height = h * r;
    const g = c.getContext('2d'), X = d => YR.l + d / 366 * (w - YR.l), Y = m => (Math.max(YR.h0, Math.min(YR.h1, m)) - YR.h0) / (YR.h1 - YR.h0) * (h - YR.b);
    g.scale(r, r);
    weeks.forEach(k => [[k.day, '#64748b'], [k.lit, '#fbbf24']].forEach(([ps, col]) => { g.fillStyle = col; ps.forEach(([a, b]) => g.fillRect(X(dayNo(k.date)), Y(a), X(7) - X(0) + 0.5, Y(b) - Y(a))); }));
    g.font = '10px sans-serif'; g.fillStyle = getComputedStyle(c).color; g.textBaseline = 'middle';
    for (let m = 360; m < YR.h1; m += 180) { g.globalAlpha = 1; g.fillText(hm(m), 0, Y(m)); g.globalAlpha = 0.2; g.fillRect(YR.l, Y(m), w, 1); }
    g.globalAlpha = 1; g.textAlign = 'center';
    for (let i = 0; i < 12; i++) g.fillText(i + 1, X(30.5 * i + 15), h - 5);
    if (!date) return;
    const x = X(dayNo(date)); g.strokeStyle = '#ef4444'; g.lineWidth = 1.5;
    g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h - YR.b); g.stroke(); g.beginPath(); g.arc(x, Y(minute), 4, 0, 7); g.stroke();
}
export function pickSunYear(c, e, year) {                      // a click on the chart -> {date, minute}
    const d = Math.max(0, Math.min(364, Math.round((e.offsetX - YR.l) / (c.clientWidth - YR.l) * 366)));
    return { date: new Date(Date.parse(year + '-01-01') + d * 864e5).toISOString().slice(0, 10),
             minute: Math.round((YR.h0 + Math.min(1, Math.max(0, e.offsetY) / (c.clientHeight - YR.b)) * (YR.h1 - YR.h0)) / 5) * 5 };
}
