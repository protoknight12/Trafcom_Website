// "Очаквано производство" of the roof - the one block shared by /admin/solar-roof and the 3D map (/factory3d), admins only.
//   var sf = SolarForecast(element, {url: '/admin/solar-roof/forecast', compact: bool, onData: function (data) {}});
//   office: true = the second place (/admin/office-roof): one inverter, so no split by slope, and its own "Как се смята"
//   sf.setDate('YYYY-MM-DD')  - show that day (the page's sun date changed); null = back to today
//   sf.refresh()              - load again and redraw (also after the block was hidden)
// Day (curve + the days of the forecast), month (bars per day) and year (bars per month), any date from the server's `first` to `last`.
// Server: _solar_forecast() / _solar_days() in app.py. Needs chart_zoom.js (navbar) and poll.js.
var SolarForecast = (function () {
    var css = '.sf{--sf-exp:#c98500;--sf-act:#3987e5;font-size:.85rem;color:var(--text-muted)}.sf b{color:var(--text-main);font-variant-numeric:tabular-nums}' +
        '.sf-bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:10px}.sf-bar button,.sf-bar input,.sf-bar select{font:inherit;color:var(--text-main);background:var(--bg-surface);' +
        'border:1px solid var(--border-color);border-radius:4px;padding:4px 10px;width:auto;margin:0;cursor:pointer;min-height:30px;box-sizing:border-box;color-scheme:dark}' +
        '.sf-bar button[aria-pressed="true"]{border-color:var(--accent-primary);box-shadow:inset 0 0 0 1px var(--accent-primary)}.sf-bar button:disabled{opacity:.4;cursor:default}' +
        '.sf-days{display:flex;gap:8px;overflow-x:auto;padding-bottom:8px}.sf-day{flex:1 0 104px;text-align:left;padding:8px 10px;cursor:pointer;color:var(--text-muted);font:inherit;font-size:.78rem;' +
        'line-height:1.45;background:var(--bg-surface);border:1px solid var(--border-color);border-radius:4px}.sf-day b{display:block;font-size:1.05rem}' +
        '.sf-day[aria-pressed="true"]{border-color:var(--accent-primary);box-shadow:inset 0 0 0 1px var(--accent-primary)}' +
        '.sf-head{display:flex;flex-wrap:wrap;gap:4px 24px;margin:10px 0 8px}.sf-note{margin:6px 0;font-size:.95em}.sf-note.warn{color:var(--text-main);border-left:3px solid var(--accent-primary);padding-left:10px}' +
        '.sf-legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:.93em}.sf-legend i{display:inline-block!important;width:18px!important;height:0!important;border-top:2px solid;vertical-align:middle;margin-right:6px!important}' +
        '.sf-plot{position:relative}.sf-plot canvas{width:100%;height:240px;display:block}.sf.compact canvas{height:150px}.sf.compact .sf-day{flex:0 0 92px;padding:6px 8px}' +
        '.sf-tip{position:absolute;top:6px;left:0;display:none;pointer-events:none;z-index:5;padding:6px 9px;font-size:.78rem;white-space:nowrap;background:var(--bg-surface);border:1px solid var(--border-color);border-radius:4px}' +
        '.sf details{margin-top:8px}.sf summary{cursor:pointer}.sf.compact table{font-size:.72rem}.sf.compact .sf-bar{gap:4px;margin-top:6px}.sf.compact .sf-bar button,.sf.compact .sf-bar input,.sf.compact .sf-bar select{padding:3px 7px;font-size:.78rem}';
    var WEEK = ['нд', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
    var MONTHS = ['януари', 'февруари', 'март', 'април', 'май', 'юни', 'юли', 'август', 'септември', 'октомври', 'ноември', 'декември'];
    var HTML = '<div class="sf-bar"><button type="button" data-mode="day">Ден</button><button type="button" data-mode="month">Месец</button><button type="button" data-mode="year">Година</button>' +
        '<button type="button" data-go="-1" aria-label="Назад">‹</button><input type="date" aria-label="Дата"><select class="sf-m" aria-label="Месец"></select><select class="sf-y" aria-label="Година"></select>' +
        '<button type="button" data-go="1" aria-label="Напред">›</button><button type="button" data-today>Днес</button></div>' +
        '<div class="sf-note sf-msg">Зареждане…</div><div class="sf-body" hidden><div class="sf-days" role="group" aria-label="Ден"></div><div class="sf-note warn sf-snow" hidden></div><div class="sf-head"></div>' +
        '<div class="sf-legend"><span><i style="border-color:var(--sf-exp)"></i>Очаквано</span><span><i style="border-color:var(--sf-act)"></i>Реално</span>' +
        '<span><i style="border-color:var(--text-muted);border-top-style:dashed"></i>При ясно небе, без сняг</span></div>' +
        '<div class="sf-plot"><canvas role="img" aria-label="Очаквано и реално производство"></canvas><div class="sf-tip"></div></div>' +
        '<div class="sf-note sf-extra" hidden></div><details class="sf-table"><summary>Таблица</summary><div class="table-responsive"><table class="users-table" data-table-tools="off"></table></div></details>' +
        '<details><summary>Как се смята</summary><div class="sf-note sf-how">Влизат мощността и мястото на всеки модул, сенките от планините, шапката и комина, облаците и температурата. ' +
        'Облаците за днес и напред са от прогнозата. За минали дни са от последната прогноза преди часа, а за дните преди 22.12.2026 от сателитни данни. Където няма данни, е показан обичаен ден за месеца по годините 2006-2026. ' +
        'При проверка с реалното производство през септември, с действителните облаци, един ден се разминава средно с около 23&nbsp;%. През октомври и ноември реалното е с 13-21&nbsp;% под сметнатото. ' +
        'Данни за времето: MET Norway (CC BY 4.0), NASA POWER.</div></details></div>';

    function sum(a) { return a ? a.reduce(function (x, y) { return x + y; }, 0) : null; }
    function kwh(v) { return v == null ? '—' : v >= 10000 ? (v / 1000).toFixed(1) + ' MWh' : (v < 10 ? v.toFixed(1) : Math.round(v)) + ' kWh'; }
    function pad(n) { return String(n).padStart(2, '0'); }
    function iso(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
    function parse(s) { var p = s.split('-'); return new Date(+p[0], p[1] - 1, +(p[2] || 1), 12); }
    function dayName(s) { return WEEK[parse(s).getDay()] + ' ' + s.slice(8) + '.' + s.slice(5, 7); }
    function clock(t) { return new Date(t * 1000).toLocaleTimeString('bg-BG', {hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Sofia'}).replace(/[^\d:]/g, ''); }

    return function (root, opt) {
        if (!document.getElementById('sf-css')) { var st = document.createElement('style'); st.id = 'sf-css'; st.textContent = css; document.head.appendChild(st); }
        root.classList.add('sf'); if (opt.compact) root.classList.add('compact');
        root.innerHTML = HTML;
        var SLOPES = opt.office ? [] : ['Заден скат', 'Преден скат'];
        if (opt.office) root.querySelector('.sf-how').innerHTML = 'Влизат мощността, мястото и наклонът на всеки модул, сенките от планините, покривите и комините, облаците и температурата. ' +
            'Облаците за днес и напред са от прогнозата, за минали дни от сателитни данни. Където няма данни, е показан обичаен ден за месеца по годините 2006-2026. ' +
            'Сметката е намалена с 15&nbsp;%, за да излезе колкото реалното от март до ноември 2026: така всеки от тези месеци се разминава с до 5&nbsp;%. Снегът не влиза в миналите дни, затова през зимата реалното може да е много по-малко. ' +
            'Реалното за завършен ден е от FusionSolar. Данни за времето: MET Norway (CC BY 4.0), NASA POWER.';
        var q = function (s) { return root.querySelector(s); }, cv = q('canvas'), tip = q('.sf-tip'), dateIn = q('input'), mSel = q('.sf-m'), ySel = q('.sf-y');
        var base = null, mode = 'day', at = null, follow = true, view = null, zoom = null, map = null, hover = null, serial = 0, given = null;   // follow = stay on today when the day changes
        mSel.innerHTML = MONTHS.map(function (m, i) { return '<option value="' + pad(i + 1) + '">' + m + '</option>'; }).join('');

        function get(query) { return fetch(opt.url + query).then(function (r) { if (!r.ok) throw r.status; return r.json(); }); }
        function refresh() {
            return get('').then(function (d) {
                base = d;
                if (opt.onData) opt.onData(d);
                if (!d.days.length) { q('.sf-msg').textContent = 'Няма разположени панели.'; return; }
                if (!ySel.options.length) for (var y = +d.first.slice(0, 4); y <= +d.last.slice(0, 4); y++) ySel.add(new Option(y, y));
                dateIn.min = d.first; dateIn.max = d.last;
                if (follow || !at) at = d.today;
                return load();
            }).catch(function () { if (!view) q('.sf-msg').textContent = 'Прогнозата не се зареди.'; });
        }
        function load() {
            var mine = ++serial, known = mode === 'day' && base.days.filter(function (d) { return d.date === at; })[0];
            sync();
            if (known) { view = {day: known}; render(); return; }
            return get(mode === 'day' ? '?date=' + at : mode === 'month' ? '?month=' + at.slice(0, 7) : '?year=' + at.slice(0, 4)).then(function (d) {
                if (mine === serial) { view = d; render(); }
            }).catch(function () { if (mine === serial) { q('.sf-msg').hidden = false; q('.sf-msg').textContent = 'Данните не се заредиха.'; } });
        }
        function sync() {
            root.querySelectorAll('[data-mode]').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.mode === mode); });
            dateIn.hidden = mode !== 'day'; mSel.hidden = mode !== 'month'; ySel.hidden = mode === 'day';
            [dateIn, mSel, ySel].forEach(function (e) { e.style.display = e.hidden ? 'none' : ''; });
            dateIn.value = at; mSel.value = at.slice(5, 7); ySel.value = at.slice(0, 4);
            root.querySelectorAll('[data-go]').forEach(function (b) { b.disabled = step(+b.dataset.go) === at; });
        }
        function step(k) {
            var d = parse(at);
            if (mode === 'day') d.setDate(d.getDate() + k);
            else { d.setDate(1); d.setMonth(d.getMonth() + k * (mode === 'year' ? 12 : 1)); }
            var s = iso(d), n = mode === 'day' ? 10 : mode === 'month' ? 7 : 4;
            return s.slice(0, n) < base.first.slice(0, n) || s.slice(0, n) > base.last.slice(0, n) ? at : s;
        }
        function go(date, m) { at = date; mode = m || mode; follow = date === base.today; zoom = null; hover = null; handle.set(false); load(); }

        function items() {                       // the bars of a month / year
            if (mode === 'month') return view.days.map(function (d) { return {key: d.date, tick: String(+d.date.slice(8)), name: dayName(d.date), d: d}; });
            return view.months.map(function (m) { return {key: m.month + '-01', tick: MONTHS[+m.month.slice(5) - 1].slice(0, 3), name: MONTHS[+m.month.slice(5) - 1] + ' ' + m.month.slice(0, 4), d: m}; });
        }
        function render() {
            var day = mode === 'day', now = base.today;
            q('.sf-msg').hidden = true; q('.sf-body').hidden = false;
            var box = q('.sf-days'), left = box.scrollLeft, first = !box.children.length;
            box.style.display = day ? '' : 'none';
            box.innerHTML = base.days.map(function (d) {
                return '<button type="button" class="sf-day" data-date="' + d.date + '" aria-pressed="' + (d.date === at) + '">' + (d.date === now ? 'днес' : dayName(d.date)) + '<b>' + kwh(sum(d.kwh)) + '</b>' +
                    (d.date < now && d.actual_kwh ? 'реално ' + kwh(sum(d.actual_kwh)) : 'облаци ' + d.cloud + ' %') + (d.snow ? '<br>очаква се сняг' : '') + '</button>';
            }).join('');
            box.scrollLeft = left;
            var on = box.querySelector('[aria-pressed="true"]');
            if (first && on) box.scrollLeft = on.offsetLeft - box.children[0].offsetLeft - 8;
            var snowy = base.snow.map(function (v, i) { return v < 1 ? (SLOPES[i] ? SLOPES[i].toLowerCase() + ' ' : '') + Math.round(v * 100) + ' %' : ''; }).filter(Boolean);
            q('.sf-snow').hidden = !snowy.length || !(day && at >= now);
            q('.sf-snow').textContent = 'По производството от последното денонощие изглежда, че има сняг върху панелите. Прогнозата е намалена до: ' + snowy.join(', ') + ' от нормалното. Когато снегът падне, сама се връща.';
            var t = day ? view.day : view.total, extra = [];
            if (!t) { q('.sf-head').textContent = 'Няма данни.'; map = null; cv.width = cv.width; return; }
            var name = day ? (at === now ? 'Днес' : dayName(at) + '.' + at.slice(0, 4)) : mode === 'month' ? MONTHS[+at.slice(5, 7) - 1] + ' ' + at.slice(0, 4) : at.slice(0, 4) + ' г.';
            q('.sf-head').innerHTML = '<span>' + name + ': очаквано <b>' + kwh(sum(t.kwh)) + '</b></span>' + SLOPES.map(function (n, i) { return '<span>' + n + ' <b>' + kwh(t.kwh[i]) + '</b></span>'; }).join('') +
                (t.actual_kwh ? '<span>' + (day && at < now ? 'Реално' : 'Реално досега') + ' <b>' + kwh(sum(t.actual_kwh)) + '</b> (очаквано за същите часове <b>' + kwh(sum(t.logged_kwh)) + '</b>)</span>' : '') +
                '<span>При ясно небе <b>' + kwh(sum(t.clear_kwh)) + '</b></span>';
            if (day && t.typical) extra.push('За този ден няма данни за времето: показан е обичаен ден за месеца.');
            if (!day && t.typical_days) extra.push(t.typical_days + (t.typical_days === 1 ? ' ден е' : ' дни са') + ' по обичайното време за месеца (по-бледите стълбчета).');
            if (!day && t.actual_kwh && t.logged_days < t.days) extra.push('Реалното е от ' + t.logged_days + (t.logged_days === 1 ? ' ден' : ' дни') + (opt.office ? ', за които има данни от FusionSolar.' : ', за които има запис от инверторите (от 5.09.2026 нататък).'));
            if (t.limited) extra.push('Около ' + Math.round(t.limited / 60) + ' ч реалното е под очакваното при пълна батерия: инверторите ограничават панелите, защото към мрежата не се отдава.' +
                (day ? t.cold ? ' В студен ден причината може да е и сняг върху панелите.' : '' : ' В студени дни причината може да е и сняг.'));
            if (view.missing) extra.push('Още ' + view.missing + ' минали дни се пресмятат и липсват тук. Отворете пак след малко.');
            q('.sf-extra').hidden = !extra.length; q('.sf-extra').textContent = extra.join(' ');
            var rows = day ? base.days.map(function (d) { return {name: dayName(d.date), d: d}; }) : items();
            q('.sf-table').style.display = day && !on ? 'none' : '';
            q('table').innerHTML = '<thead><tr><th></th>' + SLOPES.map(function (n) { return '<th>' + n + '</th>'; }).join('') + '<th>Очаквано</th><th>Реално</th><th>При ясно небе</th></tr></thead><tbody>' + rows.map(function (r) {
                return '<tr><td>' + r.name + '</td>' + SLOPES.map(function (n, i) { return '<td>' + kwh(r.d.kwh[i]) + '</td>'; }).join('') + '<td>' + kwh(sum(r.d.kwh)) + '</td><td>' + kwh(sum(r.d.actual_kwh)) + '</td><td>' + kwh(sum(r.d.clear_kwh)) + '</td></tr>';
            }).join('') + '</tbody>';
            draw();
        }

        function draw() {
            var w = cv.clientWidth, h = cv.clientHeight, k = window.devicePixelRatio || 1;
            map = null; tip.style.display = 'none';
            if (!view || !w) return;
            cv.width = w * k; cv.height = h * k;
            var c = cv.getContext('2d'), style = getComputedStyle(root), col = function (n) { return style.getPropertyValue(n).trim(); };
            c.scale(k, k); c.font = '11px sans-serif';
            var x0 = 46, x1 = w - 8, y0 = h - 22, y1 = 12, day = mode === 'day', max;
            function axis(top) {                 // top in kW / kWh / MWh -> y(v)
                var unit = day ? ' kW' : mode === 'month' ? ' kWh' : ' MWh', p = Math.pow(10, Math.floor(Math.log10(top || 1)));
                var s = [0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5].map(function (f) { return f * p; }).filter(function (f) { return top / f <= (h < 200 ? 4 : 5); })[0];
                max = Math.ceil(top / s - 1e-9) * s;
                c.fillStyle = col('--text-muted'); c.strokeStyle = col('--border-color'); c.lineWidth = 1; c.textBaseline = 'middle'; c.textAlign = 'right';
                for (var i = 0; i * s <= max + 1e-9; i++) {
                    var y = y0 - i * s / max * (y0 - y1), last = (i + 1) * s > max + 1e-9;
                    c.beginPath(); c.moveTo(x0, y); c.lineTo(x1, y); c.stroke();
                    if (last) { c.textAlign = 'left'; c.fillText(+(i * s).toFixed(2) + unit, 2, y - 6); c.textAlign = 'right'; } else c.fillText(+(i * s).toFixed(2), x0 - 6, y);
                }
                c.textAlign = 'center'; c.textBaseline = 'top';
                return function (v) { return y0 - v / max * (y0 - y1); };
            }
            y1 = 18;
            if (day) curve(); else bars();

            function showTip(px, html) {
                tip.innerHTML = html; tip.style.left = '0px'; tip.style.display = 'block';
                var tw = tip.offsetWidth;
                tip.style.left = Math.max(0, Math.min(w - tw, px + 14 + tw > w ? px - 14 - tw : px + 14)) + 'px';
            }
            function curve() {
                var all = view.day ? view.day.curve : [], pts = ChartZoom.clip(all, zoom);
                if (pts.length < 2) return;
                var t0 = zoom ? zoom[0] : pts[0][0], t1 = zoom ? zoom[1] : pts[pts.length - 1][0];
                var Y = axis(Math.max.apply(null, all.map(function (p) { return Math.max(p[1], p[2], p[3] || 0); })) / 1000), X = function (t) { return x0 + (t - t0) / (t1 - t0) * (x1 - x0); };
                map = {t0: t0, t1: t1, x0: x0, x1: x1};
                var hours = Math.max(1, Math.ceil((t1 - t0) / 3600 / ((x1 - x0) / 60)));
                for (var t = Math.ceil(t0 / 3600) * 3600; t <= t1; t += 3600) if (parseInt(clock(t), 10) % hours === 0) c.fillText(clock(t), Math.min(x1 - 14, Math.max(x0 + 14, X(t))), y0 + 6);
                [[2, '--text-muted', [5, 4], 1], [1, '--sf-exp', [], 2], [3, '--sf-act', [], 2]].forEach(function (s) {
                    var pen = false;
                    c.beginPath(); c.setLineDash(s[2]); c.strokeStyle = col(s[1]); c.lineWidth = s[3]; c.lineJoin = 'round';
                    pts.forEach(function (p) { if (p[s[0]] == null) { pen = false; return; } c[pen ? 'lineTo' : 'moveTo'](X(p[0]), Y(p[s[0]] / 1000)); pen = true; });
                    c.stroke();
                });
                c.setLineDash([]);
                if (hover == null) return;
                var want = t0 + (hover - x0) / (x1 - x0) * (t1 - t0), p = pts.reduce(function (a, b) { return Math.abs(b[0] - want) < Math.abs(a[0] - want) ? b : a; }), px = X(p[0]);
                var kw = function (v) { return ' <b>' + (v / 1000).toFixed(1) + ' kW</b>'; };
                c.lineWidth = 1; c.strokeStyle = col('--text-muted'); c.beginPath(); c.moveTo(px, y1); c.lineTo(px, y0); c.stroke();
                [[1, '--sf-exp'], [3, '--sf-act']].forEach(function (s) {
                    if (p[s[0]] == null) return;
                    c.beginPath(); c.arc(px, Y(p[s[0]] / 1000), 4, 0, 7); c.fillStyle = col(s[1]); c.fill(); c.strokeStyle = col('--bg-input'); c.lineWidth = 2; c.stroke();
                });
                showTip(px, clock(p[0]) + '<br>Очаквано' + kw(p[1]) + (p[3] == null ? '' : '<br>Реално' + kw(p[3])) + '<br>При ясно небе' + kw(p[2]));
            }
            function bars() {
                var list = items(), n = list.length, f = mode === 'year' ? 1000 : 1, cell = (x1 - x0) / n, bw = Math.max(2, Math.min(24, (cell - 4) / 2));
                if (!n) return;
                var Y = axis(Math.max.apply(null, list.map(function (r) { return Math.max(sum(r.d.kwh), sum(r.d.clear_kwh), sum(r.d.actual_kwh) || 0); })) / f), every = Math.ceil(24 / cell), i;
                function bar(x, v, name) {
                    var y = Y(v / f), r = Math.min(4, bw / 2, y0 - y);
                    c.fillStyle = col(name); c.beginPath(); c.moveTo(x, y0); c.lineTo(x, y + r); c.arcTo(x, y, x + r, y, r); c.lineTo(x + bw - r, y); c.arcTo(x + bw, y, x + bw, y + r, r); c.lineTo(x + bw, y0); c.fill();
                }
                list.forEach(function (r, i) {
                    var mid = x0 + (i + 0.5) * cell, share = mode === 'year' ? r.d.typical_days / r.d.days : +r.d.typical, y = Y(sum(r.d.clear_kwh) / f);
                    c.globalAlpha = 1 - 0.55 * share; bar(mid - bw - 1, sum(r.d.kwh), '--sf-exp'); c.globalAlpha = 1;
                    if (r.d.actual_kwh) bar(mid + 1, sum(r.d.actual_kwh), '--sf-act');
                    c.strokeStyle = col('--text-muted'); c.lineWidth = 1; c.setLineDash([3, 2]); c.beginPath(); c.moveTo(mid - bw - 1, y); c.lineTo(mid + bw + 1, y); c.stroke(); c.setLineDash([]);
                    if (i % every === 0) { c.fillStyle = col('--text-muted'); c.fillText(r.tick, mid, y0 + 6); }
                });
                if (hover == null || hover < x0 || hover > x1) return;
                i = Math.min(n - 1, Math.floor((hover - x0) / cell));
                var r = list[i], px = x0 + (i + 0.5) * cell;
                c.globalAlpha = 0.12; c.fillStyle = col('--text-main'); c.fillRect(x0 + i * cell, y1, cell, y0 - y1); c.globalAlpha = 1;
                showTip(px, r.name + '<br>Очаквано <b>' + kwh(sum(r.d.kwh)) + '</b>' + (r.d.actual_kwh ? '<br>Реално <b>' + kwh(sum(r.d.actual_kwh)) + '</b>' : '') + '<br>При ясно небе <b>' + kwh(sum(r.d.clear_kwh)) + '</b>');
            }
        }

        var handle = ChartZoom.attach(cv, {map: function () { return map; }, onZoom: function (r) { zoom = r; draw(); }});
        function px(e) { return e.clientX - cv.getBoundingClientRect().left; }
        cv.addEventListener('pointermove', function (e) { hover = px(e); draw(); cv.style.cursor = mode === 'day' ? '' : 'pointer'; });
        cv.addEventListener('pointerleave', function () { hover = null; draw(); });
        cv.addEventListener('click', function (e) {          // a month's bar opens its day, a year's bar its month
            if (mode === 'day' || !view) return;
            var list = items(), i = Math.floor((px(e) - 46) / (cv.clientWidth - 54) * list.length);
            if (list[i]) go(list[i].key, mode === 'year' ? 'month' : 'day');
        });
        root.addEventListener('click', function (e) {
            var b = e.target.closest('button');
            if (!b || !base || !root.contains(b)) return;
            if (b.dataset.mode) go(at, b.dataset.mode);
            else if (b.dataset.go) go(step(+b.dataset.go));
            else if ('today' in b.dataset) go(base.today);
            else if (b.dataset.date) { go(b.dataset.date, 'day'); var n = root.querySelector('.sf-day[data-date="' + at + '"]'); if (n) n.focus(); }
        });
        dateIn.addEventListener('change', function () { if (dateIn.value && dateIn.value >= base.first && dateIn.value <= base.last) go(dateIn.value); });
        [mSel, ySel].forEach(function (s) { s.addEventListener('change', function () { go(ySel.value + '-' + (mode === 'month' ? mSel.value : at.slice(5, 7)) + '-01'); }); });
        new ResizeObserver(draw).observe(cv);
        startPoll(function () { if (!ChartZoom.busy() && root.offsetParent) return refresh(); }, 300000);
        return {
            refresh: refresh,
            setDate: function (d) {
                if (d === given) return;         // the page repeats its date every minute - a day picked here stays
                given = d;
                if (!base || !base.days.length) { if (d) { at = d; follow = false; } return; }
                d = d || base.today;
                if (d !== at && d >= base.first && d <= base.last) go(d, 'day');
            }
        };
    };
})();
