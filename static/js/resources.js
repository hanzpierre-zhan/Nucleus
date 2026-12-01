(() => {
    'use strict';
    const panel = document.getElementById('render-runtime');
    const monitor = document.getElementById('resources-monitor');
    const number = new Intl.NumberFormat('es-PE', {maximumFractionDigits: 1});
    const mib = value => `${number.format(value / 1024 ** 2)} MiB`;
    let loading = false;
    let inventoryLoading = false;
    let inventoryAt = 0;
    let appLoading = false;
    const interval = 5 * 60 * 1000;
    const setLive = (key, value, state) => {
        const element = monitor.querySelector('[data-live="' + key + '"]');
        element.textContent = value;
        if (state) element.dataset.state = state;
    };
    const lectura = new Intl.DateTimeFormat('es-PE', {
        timeZone: 'America/Lima', dateStyle: 'short', timeStyle: 'short',
    });
    const ms = value => value == null ? '—' : number.format(value) + ' ms';
    const samples = [];
    const chart = key => monitor.querySelector('[data-chart-' + key + ']');
    const status = (key, state, label) => setLive(key + '-status', label, state);

    function recordLatency(value) {
        samples.push(value);
        if (samples.length > 20) samples.shift();
        const readings = samples.filter(point => point !== null);
        chart('summary').textContent = readings.length
            ? readings.length + ' lecturas válidas · Máx. ' + ms(Math.max(...readings))
            : '';
        const ceiling = Math.max(10, Math.ceil(Math.max(...readings, 0) / 10) * 10);
        chart('empty').hidden = readings.length > 0;
        chart('max').textContent = readings.length ? ms(ceiling) : '';
        chart('mid').textContent = readings.length ? ms(ceiling / 2) : '';
        let line = '', area = '', first = null, last = null, lastY = null;
        samples.forEach((reading, index) => {
            if (reading === null) {
                if (first !== null) area += ' L' + last + ',96 L' + first + ',96 Z ';
                first = null;
                return;
            }
            const x = index * 300 / Math.max(samples.length - 1, 1);
            const y = 95 - reading / ceiling * 94;
            const command = (first === null ? ' M' : ' L') + x + ',' + y;
            if (first === null) first = x;
            last = x;
            lastY = y;
            line += command;
            area += command;
        });
        if (first !== null) area += ' L' + last + ',96 L' + first + ',96 Z';
        chart('line').setAttribute('d', line);
        chart('area').setAttribute('d', area);
        const dot = chart('dot');
        dot.setAttribute('visibility', readings.length ? 'visible' : 'hidden');
        if (readings.length) {
            dot.setAttribute('cx', last);
            dot.setAttribute('cy', lastY);
        }
    }

    async function refreshApp() {
        if (document.hidden || appLoading) return;
        appLoading = true;
        const start = performance.now();
        try {
            const response = await fetch(monitor.dataset.healthUrl, {
                cache: 'no-store', signal: AbortSignal.timeout(10000),
            });
            const available = response.ok && (await response.text()).trim() === 'OK';
            const elapsed = performance.now() - start;
            status('app', available ? 'ok' : 'error', available ? 'Responde' : 'Respuesta inesperada');
            setLive('app-note', 'HTTP ' + response.status + ' · Desde este navegador.');
            setLive('app-latency', ms(elapsed));
            recordLatency(available ? elapsed : null);
        } catch {
            status('app', 'error', 'Sin respuesta');
            recordLatency(null);
            setLive('app-note', 'La comprobación falló desde este navegador.');
            setLive('app-latency', '—');
        } finally {
            setLive('app-time', lectura.format(new Date()));
            appLoading = false;
        }
    }

    async function refreshInventory() {
        if (document.hidden || inventoryLoading || Date.now() - inventoryAt < interval) return;
        inventoryLoading = true;
        try {
            const response = await fetch(monitor.dataset.url, {
                headers: {Accept: 'application/json'}, signal: AbortSignal.timeout(90000),
            });
            if (!response.ok) throw new Error('No disponible');
            const {neon, b2, render, commit, timestamp} = await response.json();
            const at = lectura.format(new Date(timestamp));
            setLive('app-commit', !commit || commit === 'No disponible' ? 'No disponible' : commit.slice(0, 8));
            status('render', render.status, {ok: 'Consultado', warn: 'Suspendido', error: 'Error de consulta', unconfigured: 'Sin configurar'}[render.status] || 'No disponible');
            status('neon', neon.status, {ok: 'Conectado', error: 'Error de consulta'}[neon.status] || 'Sin conexión PostgreSQL');
            status('b2', b2.status === 'partial' ? 'warn' : b2.status,
                {ok: 'Consultado', partial: 'Inventario parcial', error: 'Error de consulta', unconfigured: 'Sin configurar'}[b2.status] || 'No disponible');
            setLive('render-plan', [render.plan, render.region].filter(Boolean).join(' · ') || '—');
            setLive('render-note', [render.error || render.note, at].filter(Boolean).join(' · '));
            setLive('neon-size', neon.status === 'ok' ? mib(neon.size_bytes) : '—');
            setLive('neon-connections', neon.status === 'ok' ? number.format(neon.connections) : '—');
            setLive('neon-latency', ms(neon.latency_ms));
            setLive('neon-note', neon.status === 'ok' ? 'Lectura de la base conectada · ' + at : neon.note || neon.error);
            const prefix = b2.status === 'partial' ? '≥ ' : '';
            setLive('b2-size', b2.size_bytes == null ? '—' : prefix + mib(b2.size_bytes));
            setLive('b2-files', b2.files == null ? '—' : prefix + number.format(b2.files));
            setLive('b2-note', b2.size_bytes == null ? b2.note || b2.error : b2.note + ' · ' + at);
        } catch {
            for (const key of ['render-plan', 'neon-size', 'neon-connections', 'neon-latency', 'b2-size', 'b2-files']) setLive(key, '—');
            for (const key of ['render', 'neon', 'b2']) status(key, 'error', 'Sin lectura');
            setLive('render-note', 'No se pudo actualizar la lectura.');
            setLive('neon-note', 'No se pudo actualizar la lectura.');
            setLive('b2-note', 'No se pudo actualizar el inventario.');
        } finally {
            inventoryAt = Date.now();
            inventoryLoading = false;
        }
    }

    function display(key, percent, detail) {
        const card = panel.querySelector(`[data-runtime="${key}"]`);
        const arc = card.querySelector('[data-gauge-fill]');
        card.dataset.level = percent == null ? 'unavailable' : percent > 80 ? 'critical' : percent > 50 ? 'warning' : 'normal';
        card.querySelector('[data-percent]').textContent = percent == null ? '—' : `${number.format(percent)}%`;
        arc.setAttribute('stroke-dasharray', `${Math.min(100, Math.max(0, percent ?? 0))} 100`);
        card.querySelector('[data-detail]').textContent = detail;
    }

    async function refresh() {
        if (loading || document.hidden) return;
        loading = true;
        try {
            const response = await fetch(panel.dataset.url, {
                headers: {Accept: 'application/json'}, signal: AbortSignal.timeout(30000),
            });
            if (!response.ok) throw new Error('No disponible');
            const {memory, cpu, note} = await response.json();
            let ram = 'No disponible';
            if (memory.size_bytes != null) {
                ram = mib(memory.size_bytes);
                if (memory.limit_bytes != null) ram += ` / ${mib(memory.limit_bytes)}`;
                if (memory.scope?.startsWith('Solo este proceso')) ram += ' · proceso';
            }
            display('memory', memory.pct_used, ram);
            display('cpu', cpu.pct_used, cpu.used_cores == null ? 'No disponible' :
                `${number.format(cpu.used_cores)}${cpu.limit_cores == null ? '' : ' / ' + number.format(cpu.limit_cores)} vCPU`);
            panel.querySelector('[data-runtime-note]').textContent = note || '';
        } catch {
            display('memory', null, 'No disponible');
            display('cpu', null, 'No disponible');
            panel.querySelector('[data-runtime-note]').textContent = 'No se pudo actualizar la lectura.';
        } finally {
            loading = false;
        }
    }

    document.addEventListener('visibilitychange', refresh);
    document.addEventListener('visibilitychange', refreshInventory);
    document.addEventListener('visibilitychange', refreshApp);
    refresh();
    refreshInventory();
    refreshApp();
    setInterval(refresh, 15000);
    setInterval(refreshApp, 30000);
    setInterval(refreshInventory, interval);
})();
