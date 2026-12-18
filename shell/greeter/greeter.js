// Pantalla de inicio de sesión de Oscar OS. Habla con oscar_greeter.py (anfitrión GTK) por
// window.webkit.messageHandlers.greeter; el anfitrión habla con greetd. Sin anfitrión (por ejemplo,
// en un navegador para probarla) funciona en modo simulación, claramente marcado.
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const handler = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.greeter;
  let state = { users: [], sessions: [], user: null, busy: false, simulated: !handler };

  function send(msg) {
    if (handler) handler.postMessage(JSON.stringify(msg));
    else simulate(msg);
  }

  // --- simulación para probar la pantalla sin greetd -----------------------------------
  function simulate(msg) {
    setTimeout(() => {
      if (msg.type === 'hello') {
        receive({ type: 'init', simulated: true, hostname: 'oscar-portatil',
          users: [{ name: 'ana', display: 'Ana Pérez' }, { name: 'oscar', display: 'Oscar' }],
          sessions: [{ id: 'oscar-hyprland.desktop', name: 'Oscar OS (Hyprland)' }, { id: 'oscar.desktop', name: 'Oscar OS' }],
          last: { user: 'oscar', session: 'oscar-hyprland.desktop' } });
      } else if (msg.type === 'login') {
        receive(msg.password === 'oscar1234' ? { type: 'result', state: 'started' }
          : { type: 'result', state: 'failed', message: 'Contraseña incorrecta. Vuelve a intentarlo.' });
      } else if (msg.type === 'power') {
        receive({ type: 'result', state: 'failed', message: `Simulación: aquí se ${msg.action === 'reboot' ? 'reiniciaría' : 'apagaría'} el equipo.` });
      }
    }, msg.type === 'login' ? 700 : 50);
  }

  // --- interfaz --------------------------------------------------------------------------
  function setBusy(busy) {
    state.busy = busy;
    $('go').disabled = busy;
    $('password').disabled = busy;
    $('go').textContent = busy ? '…' : '→';
  }

  function show(message, info) {
    $('msg').textContent = message || '';
    $('msg').className = info ? 'msg info' : 'msg';
  }

  function pickUser(name) {
    state.user = name;
    const u = state.users.find((x) => x.name === name);
    $('who').textContent = u ? `Hola, ${u.display}` : 'Hola';
    document.querySelectorAll('.user').forEach((b) => b.classList.toggle('on', b.dataset.name === name));
    $('password').value = '';
    $('password').focus();
    show('');
  }

  function receive(msg) {
    if (!msg || typeof msg !== 'object') return;
    if (msg.type === 'init') {
      state.users = msg.users || [];
      state.sessions = msg.sessions || [];
      $('sim').classList.toggle('hidden', !msg.simulated);
      const users = $('users');
      users.textContent = '';
      if (state.users.length > 1) {
        for (const u of state.users) {
          const b = document.createElement('button');
          b.type = 'button'; b.className = 'user'; b.dataset.name = u.name; b.textContent = u.display;
          b.setAttribute('role', 'radio');
          b.addEventListener('click', () => pickUser(u.name));
          users.appendChild(b);
        }
      }
      const sel = $('session');
      sel.textContent = '';
      for (const s of state.sessions) {
        const o = document.createElement('option');
        o.value = s.id; o.textContent = s.name;
        sel.appendChild(o);
      }
      const last = msg.last || {};
      if (last.session && state.sessions.some((s) => s.id === last.session)) sel.value = last.session;
      const first = state.users.find((u) => u.name === last.user) || state.users[0];
      if (first) pickUser(first.name);
      else show('No hay ninguna cuenta de usuario en este equipo.');
    } else if (msg.type === 'result') {
      setBusy(false);
      if (msg.state === 'started') { show('Entrando…', true); return; }
      if (msg.state === 'prompt') {
        $('pw-field').classList.add('hidden');
        $('extra-field').classList.remove('hidden');
        $('extra').type = msg.secret ? 'password' : 'text';
        $('extra').placeholder = msg.text || 'Código';
        $('extra').value = '';
        $('extra').focus();
        show((msg.notes || []).join(' · '), true);
        return;
      }
      $('extra-field').classList.add('hidden');
      $('pw-field').classList.remove('hidden');
      $('password').value = '';
      $('password').focus();
      show(msg.message);
      $('card').classList.remove('shake');
      void $('card').offsetWidth;
      $('card').classList.add('shake');
    }
  }
  window.oscarGreeter = { receive };

  $('form').addEventListener('submit', (e) => {
    e.preventDefault();
    if (state.busy || !state.user) return;
    setBusy(true);
    show('');
    send({ type: 'login', user: state.user, password: $('password').value, session: $('session').value });
  });
  $('extra-go').addEventListener('click', () => { setBusy(true); send({ type: 'answer', value: $('extra').value }); });
  $('extra').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); $('extra-go').click(); } });
  $('reboot').addEventListener('click', () => send({ type: 'power', action: 'reboot' }));
  $('poweroff').addEventListener('click', () => send({ type: 'power', action: 'poweroff' }));

  function tick() {
    const now = new Date();
    $('time').textContent = now.toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' });
    const date = now.toLocaleDateString('es-ES', { weekday: 'long', day: 'numeric', month: 'long' });
    $('date').textContent = date.charAt(0).toUpperCase() + date.slice(1);   // «Jueves, 17 de diciembre»
  }
  tick();
  setInterval(tick, 1000);
  send({ type: 'hello' });
}());
