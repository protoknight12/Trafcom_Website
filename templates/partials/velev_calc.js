// ---- the plan: solar_plan.py on the server chooses the modules and does the sums; this draws them and, for admins, sends the controls ----
const HOUSE = SITE.roofs.slice(), ROOFS = Object.fromEntries(HOUSE.map(r => [r.id, r]));
const roofY = (r, x, z) => { const [a, b, c] = r.corners[0], n = r.normal; return b - (n[0] * (x - a) + n[2] * (z - c)) / n[1]; };
let CHOSEN = null, LEGS = null;
const TREES = VEILS.filter(o => o.userData.shade === 'tree'), STUMPS = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.4, 0.5, 0.6, 12), [0x5b4632, 0xd9b98a, 0x5b4632].map(color => new THREE.MeshStandardMaterial({ color, roughness: 1 })), TREES.length);
TREES.forEach((o, i) => STUMPS.setMatrixAt(i, new THREE.Matrix4().makeTranslation(o.position.x, ground(o.position.x, o.position.z) + 0.3, o.position.z)));
STUMPS.castShadow = STUMPS.receiveShadow = true; STUMPS.visible = false; scene.add(STUMPS);
function draw(d) {
    CHOSEN = d.fields; MODULES.forEach(o => { scene.remove(o); }); MODULES.length = BLOCKERS.length = 0; SITE.roofs.length = 0; SITE.roofs.push(...HOUSE); M.watt = d.watt;
    d.fields.forEach(f => {                // drawn with the angle of the date on the slider; the shade follows it
        const flush = f.mount === 'flush', r = ROOFS[f.roof], slope = SITE.roofs.push({ ...r, tilt: f.tilt[0], down: f.down, kind: flush ? 'house' : 'rack', field: f }) - 1, g = new THREE.BoxGeometry(f.size[0], 0.04, f.size[1]);
        f.at.forEach(c => { const o = new THREE.Mesh(g, cellMat); o.position.set(...c); o.castShadow = o.receiveShadow = true; o.userData = { slope, shade: [], l: f.size[0], w: f.size[1] }; scene.add(o); MODULES.push(o);
            if (!flush) { const b = new THREE.Mesh(g, cellMat); b.position.copy(o.position); b.userData.shade = 'panels'; BLOCKERS.push(b); o.userData.twin = b; } });
    });
    FELLED = STUMPS.visible = d.cut; CROWNS.forEach(o => { o.visible = !d.cut; });
    turn(true); $('vc-out').textContent = d.title; $('vc-result').innerHTML = d.html; applySun();
}
let SEASON = null;
function turn(force) {                     // puts the modules at the angle of the chosen date and draws the legs of the frames
    const m = Number((sunDate || new Date().toISOString()).slice(5, 7)), summer = m >= 4 && m <= 8;
    if (!force && summer === SEASON) return;
    SEASON = summer; const legs = [], V = new THREE.Vector3();
    MODULES.forEach(o => {
        const s = SITE.roofs[o.userData.slope], f = s.field; s.tilt = f.tilt[f.tilt.length > 1 && !summer ? 1 : 0];
        const t = s.tilt * Math.PI / 180, a = (s.down - SITE.az) * Math.PI / 180, n = new THREE.Vector3(Math.cos(a) * Math.sin(t), Math.cos(t), Math.sin(a) * Math.sin(t)), z = new THREE.Vector3(-Math.sin(a), 0, Math.cos(a));
        o.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3().crossVectors(n, z), n, z)); o.updateMatrixWorld(true);
        if (o.userData.twin) { o.userData.twin.quaternion.copy(o.quaternion);
            [[-1, -1], [-1, 1], [1, -1], [1, 1]].forEach(([i, j]) => { o.localToWorld(V.set(i * f.size[0] * 0.45, 0, j * f.size[1] * 0.4)); legs.push(V.x, V.y, V.z, V.x, roofY(ROOFS[f.roof], V.x, V.z), V.z); }); }
    });
    if (LEGS) { scene.remove(LEGS); LEGS.geometry.dispose(); }
    LEGS = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(legs, 3)), new THREE.LineBasicMaterial({ color: 0xb8bfc6 })); scene.add(LEGS);
}
const failed = e => { console.error(e); $('vc-out').textContent = 'Сметката не се зареди. Презаредете страницата.'; };
const answer = async r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); };
{% if not is_admin %}
fetch("{{ url_for('velev_plan') }}").then(answer).then(draw).catch(failed);
{% else %}
const EDIT = { rows: {{ plan.rows|tojson }}, extra: {{ plan.extra|tojson }} }, form = $('vc-form');
let turnNo = 0;
async function send(save) {
    const no = ++turnNo, all = new FormData(form), inputs = { ...EDIT }; all.forEach((v, k) => { if (k !== 'show') inputs[k] = v; });
    $('vc-state').textContent = 'Смятам...';
    const d = await fetch("{{ url_for('admin_velev_plan') }}", { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': '{{ csrf_token() }}' },
        body: JSON.stringify({ inputs, save, show: all.getAll('show'), viewers: [...$('vc-viewers').selectedOptions].map(o => Number(o.value)) }) }).then(answer);
    if (no === turnNo) { draw(d); $('vc-state').textContent = save ? 'Записано.' : 'Промените не са записани.'; }
}
const go = (save, then) => send(save).then(() => then && then()).catch(e => { console.error(e); $('vc-state').textContent = 'Неуспешно. Опитайте пак.'; });
form.onchange = e => {
    const row = { panel: 'panel', inverter: 'inverter', battery_model: 'battery' }[e.target.name];
    if (row && EDIT.rows[row]) EDIT.rows[row] = {};      // another model: its own price and count
    if (e.target.name === 'show' || e.target.id === 'vc-viewers') $('vc-state').textContent = 'Промените не са записани.'; else go(false); };
$('vc-result').onchange = e => {
    if (e.target.id === 'vc-list') { const o = e.target.selectedOptions[0]; if (o.value) { EDIT.extra.push({ name: o.dataset.name, unit: 'бр', q: 1, cost: o.value }); go(false); } return; }
              // quantity or cost of a row; an empty field = the calculated value
    const { key, field, extra } = e.target.dataset; if (!field) return;
    if (extra !== undefined) EDIT.extra[extra][field] = e.target.value;
    else { const r = EDIT.rows[key] = { ...EDIT.rows[key] }; if (e.target.value === '') delete r[field]; else r[field] = e.target.value; }
    go(false);
};
$('vc-result').onclick = e => {
    if (e.target.dataset.del !== undefined) { EDIT.extra.splice(Number(e.target.dataset.del), 1); go(false); }
    if (e.target.id === 'vc-add') { const v = n => $('vc-new-' + n).value.trim(); if (v('name')) { EDIT.extra.push({ name: v('name'), unit: v('unit') || 'бр', q: v('q') || 1, cost: v('cost') || 0 }); go(false); } }
};
$('vc-save').onclick = () => go(true);
$('vc-print').onclick = () => go(true, () => { location.href = "{{ url_for('velev_print') }}"; });
$('vc-offer').onclick = () => go(true, () => $('vc-offer-form').submit());
go(false, () => { $('vc-state').textContent = ''; });
$('vc-csv').onclick = () => {              // every module: metres from the north-west end of its building and from the ridge
    if (!CHOSEN) return;
    const rows = CHOSEN.flatMap(f => f.at.map(([x, y, z], i) => { const r = ROOFS[f.roof], ridge = Math.max(...r.corners.map(c => c[1])), rz = r.corners.find(c => c[1] === ridge)[2];
        return [r.name, x - r.corners[0][0], Math.abs(z - rz), y - roofY(r, x, z), f.tilt.join(' / '), Math.round(f.down), f.kwh[i]].map(q => typeof q === 'number' ? q.toFixed(2).replace('.', ',') : q).join(';'); })).sort();
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(['\ufeffСкат;Център: m от северозападния край;Център: m от билото;Център: m над покрива;Ъгъл;Посока;kWh на година\r\n' + rows.join('\r\n')], { type: 'text/csv' })); a.download = 'velev_paneli.csv'; a.click(); URL.revokeObjectURL(a.href);
};
{% endif %}
