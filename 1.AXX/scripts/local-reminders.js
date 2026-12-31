/* Scoped local reminders. Reuses CommandService, the routine scheduler, EventHub
   and the existing Companion notification orchestrator; never opens a microphone. */
(function (Axx) {
  'use strict';
  const view = document.getElementById('view-timer');
  if (!Axx?.isNative?.() || !view || Axx.localReminders) return;
  const host = document.createElement('section'); host.className = 'local-reminders';
  host.innerHTML = '<h3>Recordatorios</h3><p>Solo en este equipo y en el contexto del chat actual. Revisa fecha y zona antes de autorizar.</p>' +
    '<form><label class="setting">Recordatorio<input data-reminder="title" maxlength="240" required></label>' +
    '<label class="setting">Fecha y hora<input data-reminder="due" type="datetime-local" step="1" required></label>' +
    '<label class="setting">Zona horaria<input data-reminder="zone" readonly></label>' +
    '<button type="submit">Revisar y crear recordatorio</button></form><p data-reminder="status" role="status" aria-live="polite"></p><ul data-reminder="list"></ul>';
  view.append(host);
  const get = name => host.querySelector(`[data-reminder="${name}"]`);
  get('zone').value = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  let polling = false, creating = false, pending = null, owner = null;
  const cancellations = new Map();
  const labels = {scheduled:'Programado',due:'Pendiente de aviso',notifying:'Aviso sin confirmar: no se repite automáticamente',notified:'Aviso mostrado en AXX',cancelled:'Cancelado'};
  function token() { return Axx.chatWorkspace.captureMemoryToken(); }
  function current(t) { return Axx.chatWorkspace.isMemoryTokenCurrent(t); }
  async function api(action, t, data = {}) {
    if (!current(t)) throw Error('El contexto cambió. Revisa el chat actual.');
    return Axx.backendRequest('POST', '/axx-api/agents/v1/nexus/reminders/' + action,
      {...data, conversation_id:t.memory_scope.task_id, memory_scope:t.memory_scope, memory_context_id:t.memory_context_id});
  }
  async function refresh() {
    if (polling || !Axx.chatWorkspace?.ready) return;
    polling = true;
    try {
      const t = token(), key = JSON.stringify([t.memory_scope,t.memory_context_id]);
      if (owner !== key) { pending = null; cancellations.clear(); owner = key; }
      const result = await api('list', t); if (!current(t)) return;
      get('list').replaceChildren();
      for (const row of result.reminders) {
        const item = document.createElement('li'), text = document.createElement('span');
        text.textContent = `${row.title} · ${new Date(row.due_utc).toLocaleString()} · ${row.timezone} · ${labels[row.state] || row.state}`;
        item.append(text);
        if (['scheduled','due','notifying'].includes(row.state)) {
          const cancel = document.createElement('button'); cancel.type = 'button'; cancel.textContent = 'Cancelar';
          cancel.onclick = async () => {
            cancel.disabled = true;
            try {
              const op = cancellations.get(row.reminder_id) || crypto.randomUUID(); cancellations.set(row.reminder_id, op);
              const answer = await api('cancel', t, {reminder_id:row.reminder_id,operation_id:op,approved:true});
              if (!current(t)) return;
              get('status').textContent = answer.state === 'succeeded' ? 'Recordatorio cancelado.' : 'Cancelación sin confirmar; consulta su estado antes de repetir.';
              await refresh();
            } catch { get('status').textContent = 'No se confirmó la cancelación. Reintentar consulta la misma operación.'; }
            finally { cancel.disabled = false; }
          }; item.append(cancel);
        }
        get('list').append(item);
        if (row.state === 'due' && row.notification_ready && current(t)) {
          const claim = await api('claim', t, row);
          if (!claim.claimed || !current(t)) continue;
          const id = row.delivery_outbox_id;
          const accepted = Axx.companion.orchestrator.emit({id,type:'notification',origin:'real',at:Date.now(),detail:row.title});
          if (accepted && current(t)) {
            await api('ack', t, row);
            text.textContent = `${row.title} · Aviso mostrado en AXX`;
          }
        }
      }
      if (result.has_more) get('status').textContent = 'Hay más recordatorios; se muestran primero los avisos pendientes.';
    } catch { if (!creating) get('status').textContent = 'Abre un chat vigente para consultar sus recordatorios.'; }
    finally { polling = false; }
  }
  host.querySelector('form').onsubmit = async event => {
    event.preventDefault(); if (creating) return;
    const button = host.querySelector('button[type=submit]'); creating = true; button.disabled = true;
    try {
      const t = token(), value = get('due').value, date = new Date(value);
      if (!Number.isFinite(date.getTime())) throw Error('Revisa la fecha.');
      const offset = -date.getTimezoneOffset(), sign = offset < 0 ? '-' : '+';
      const zoneOffset = sign + String(Math.floor(Math.abs(offset)/60)).padStart(2,'0') + ':' + String(Math.abs(offset)%60).padStart(2,'0');
      const data = {title:get('title').value.trim(),due_iso:value + (value.length===16?':00':'') + zoneOffset,timezone:get('zone').value};
      if (pending && JSON.stringify(pending.data)!==JSON.stringify(data)) throw Error('Hay una creación sin confirmar. Conserva los parámetros para consultar la misma operación.');
      if (!pending) {
        if (!confirm(`Crear recordatorio local: ${data.title}\n${data.due_iso} · ${data.timezone}`)) return;
        pending = {data,reminder_id:crypto.randomUUID(),operation_id:crypto.randomUUID()};
      }
      const answer = await api('create', t, {...pending.data,reminder_id:pending.reminder_id,operation_id:pending.operation_id,approved:true});
      if (!current(t)) return;
      get('status').textContent = answer.state === 'succeeded' ? 'Recordatorio programado y comprobado en este equipo.' : 'Resultado sin confirmar; no se creará otra operación automáticamente.';
      if (answer.state === 'succeeded') pending = null;
    } catch (error) { get('status').textContent = error.message || 'No se confirmó la creación; conserva los parámetros para consultarla.'; }
    finally { creating = false; button.disabled = false; await refresh(); }
  };
  // «recuérdame a las siete sacar la basura»: his own words are the approval; what was saved is said back to him.
  async function create(title, at) {
    const date = new Date(at);
    if (!Number.isFinite(date.getTime()) || date.getTime() <= Date.now()) throw Error('Esa hora ya pasó. Dime otra.');
    const t = token(), offset = -date.getTimezoneOffset(), two = n => String(n).padStart(2, '0');
    const due_iso = at + ':00' + (offset < 0 ? '-' : '+') + two(Math.floor(Math.abs(offset) / 60)) + ':' + two(Math.abs(offset) % 60);
    const answer = await api('create', t, {title, due_iso, timezone: get('zone').value, reminder_id: crypto.randomUUID(), operation_id: crypto.randomUUID(), approved: true});
    if (answer.state !== 'succeeded') throw Error('No pude confirmar que el recordatorio quedara guardado. Míralo en Temporizador antes de pedirlo otra vez.');
    void refresh();
    return date;
  }
  const interval = Axx.performance?.registerInterval('local-reminders',refresh,5000,{runWhenHidden:true});
  Axx.localReminders = {refresh,create,dispose(){if(interval)Axx.performance.clearManagedInterval(interval);host.remove();delete Axx.localReminders;}};
})(window.Axx);
