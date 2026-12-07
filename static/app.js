'use strict';
const $ = id => document.getElementById(id);
let room = new URLSearchParams(location.search).get('room'), stream, ws, pc, config;
let active = false, retryCount = 0, reconnectTimer, heartbeat, watchdog, statsTimer;
let negotiation = '', candidates = [], peerPresent = false, restartTimer, messageChain = Promise.resolve();
const client = crypto.randomUUID(); // Вторая вкладка должна иметь другой идентификатор.
const status = text => $('status').textContent = text;
const error = text => $('error').textContent = text;
const send = data => { if (ws?.readyState === WebSocket.OPEN) { ws.send(JSON.stringify(data)); return true; } return false; };
if (room) $('join').textContent = 'Присоединиться к звонку';
function closePeer() {
  clearTimeout(restartTimer);
  if (pc) { pc.onicecandidate = pc.onconnectionstatechange = pc.ontrack = null; pc.close(); pc = null; }
  candidates = []; $('remote').srcObject = null; $('waiting').hidden = false;
}
function makePeer(id) {
  closePeer(); negotiation = id;
  const connection = pc = new RTCPeerConnection({iceServers: config.iceServers});
  for (const track of stream.getTracks()) connection.addTrack(track, stream);
  connection.onicecandidate = e => { if (e.candidate) send({type:'candidate', candidate:e.candidate.toJSON(), negotiation:id}); };
  connection.ontrack = e => {
    if ($('remote').srcObject !== e.streams[0]) {
      $('remote').srcObject = e.streams[0];
      $('remote').onloadedmetadata = () => $('remote').play().then(() => $('play').hidden = true).catch(() => $('play').hidden = false);
    }
    $('waiting').hidden = true;
  };
  connection.onconnectionstatechange = () => {
    if (connection !== pc) return;
    const state = connection.connectionState;
    if (state === 'connected') { status('Вы на связи'); clearTimeout(restartTimer); }
    if (state === 'connecting') status('Подключение…');
    if (state === 'disconnected' || state === 'failed') {
      status('Связь прервалась. Восстанавливаем…');
      clearTimeout(restartTimer);
      restartTimer = setTimeout(() => send({type:'restart'}), state === 'failed' ? 1000 : 5000);
    }
  };
  return connection;
}
async function offer() {
  const connection = makePeer(crypto.randomUUID());
  await connection.setLocalDescription(await connection.createOffer());
  if (connection === pc) send({type:'offer', description:connection.localDescription.toJSON(), negotiation});
}
async function receive(data) {
  switch(data.type) {
    case 'welcome':
      retryCount = 0; status('Ожидаем собеседника'); send({type:'ready'}); break;
    case 'peer-ready':
      peerPresent = true; send({type:'profile', language:$('language').value}); await offer(); break;
    case 'offer': {
      peerPresent = true;
      const connection = makePeer(data.negotiation);
      await connection.setRemoteDescription(data.description);
      await connection.setLocalDescription(await connection.createAnswer());
      send({type:'answer', description:connection.localDescription.toJSON(), negotiation});
      send({type:'profile', language:$('language').value}); break;
    }
    case 'answer':
      if (pc && data.negotiation === negotiation && pc.signalingState === 'have-local-offer') {
        await pc.setRemoteDescription(data.description);
        for (const candidate of candidates) await pc.addIceCandidate(candidate);
        candidates = [];
      } break;
    case 'candidate':
      if (pc && data.negotiation === negotiation) {
        if (pc.remoteDescription) await pc.addIceCandidate(data.candidate);
        else candidates.push(data.candidate);
      } break;
    case 'restart': await offer(); break;
    case 'peer-left': peerPresent = false; closePeer(); status('Собеседник вышел'); break;
    case 'profile': $('peerLabel').textContent = data.language === 'rsl' ? 'Собеседник · РЖЯ' : 'Собеседник · русский'; break;
    case 'chat': addMessage('Собеседник', data.text); break;
    case 'pong': clearTimeout(watchdog); break;
  }
}
function connect() {
  if (!active) return;
  const socket = ws = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/${encodeURIComponent(room)}/${client}`);
  socket.onmessage = e => {
    if (socket !== ws) return;
    messageChain = messageChain.then(() => receive(JSON.parse(e.data))).catch(e => { console.error(e); error('Не удалось согласовать соединение. Нажмите «Восстановить связь».'); });
  };
  socket.onopen = () => {
    clearInterval(heartbeat);
    heartbeat = setInterval(() => {
      if (send({type:'ping'})) watchdog = setTimeout(() => socket.close(), 10000);
    }, 15000);
  };
  socket.onclose = e => {
    if (socket !== ws) return;
    clearInterval(heartbeat); clearTimeout(watchdog);
    closePeer(); peerPresent = false;
    if (!active) return;
    if ([4404,4409,1008,4000].includes(e.code)) {
      end(); error(e.code === 4409 ? 'В комнате уже два участника.' : 'Комната недоступна. Создайте новый звонок.'); return;
    }
    status('Сервер недоступен. Переподключаемся…');
    reconnectTimer = setTimeout(connect, Math.min(1000 * 2 ** retryCount++, 10000));
  };
}
function addMessage(who, text) {
  const item = document.createElement('div'); item.className = 'message';
  const label = document.createElement('b'); label.textContent = who;
  item.append(label, document.createTextNode(String(text))); $('messages').append(item);
  if ($('messages').children.length > 100) $('messages').firstChild.remove();
  item.scrollIntoView({block:'nearest'});
}
$('join').onclick = async () => {
  $('join').disabled = true; error('');
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('Для камеры нужен HTTPS или адрес localhost.');
    if (!room) {
      const result = await fetch('/api/rooms', {method:'POST'});
      if (!result.ok) throw new Error('Не удалось создать комнату');
      room = (await result.json()).room;
      history.replaceState(null, '', '?room=' + encodeURIComponent(room));
    }
    const response = await fetch('/api/config/' + encodeURIComponent(room));
    if (!response.ok) throw new Error('Комната не найдена. Откройте главную страницу и создайте звонок.');
    config = await response.json();
    try { stream = await navigator.mediaDevices.getUserMedia({video:!$('audioOnly').checked ? {width:{ideal:1280},height:{ideal:720},frameRate:{ideal:24,max:30}} : false,audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}}); }
    catch(e) { throw new Error(e.name === 'NotAllowedError' ? 'Разрешите доступ к микрофону и камере в настройках браузера.' : 'Устройство недоступно или занято. Попробуйте режим «Только звук».'); }
    $('local').srcObject = stream;
    for (const track of stream.getTracks()) track.onended = () => {
      error((track.kind === 'video' ? 'Камера' : 'Микрофон') + ' отключён устройством. Комната будет закрыта, чтобы не оставлять звонок в сломанном состоянии.');
      end();
    };
    $('camera').disabled = stream.getVideoTracks().length === 0;
    $('network').textContent = config.turnConfigured ? 'TURN доступен' : 'Только прямое соединение';
    active = true; $('lobby').hidden = true; $('call').hidden = false; connect();
    statsTimer = setInterval(async () => {
      if (!pc || pc.connectionState !== 'connected') return;
      try { const report = await pc.getStats(); for (const s of report.values()) if (s.type === 'candidate-pair' && s.state === 'succeeded' && s.nominated) {
        const c = report.get(s.localCandidateId);
        $('stats').textContent = `Маршрут: ${c?.candidateType === 'relay' ? 'TURN' : 'прямой'} · RTT: ${Math.round((s.currentRoundTripTime || 0)*1000)} мс`;
      }} catch {}
    }, 3000);
  } catch(e) { error(e.message); stream?.getTracks().forEach(t => t.stop()); }
  finally { $('join').disabled = false; }
};
function toggle(kind, id, noun) {
  const track = stream?.getTracks().find(t => t.kind === kind); if (!track) return;
  track.enabled = !track.enabled; $(id).textContent = `${track.enabled ? 'Выключить' : 'Включить'} ${noun}`; $(id).setAttribute('aria-pressed',String(!track.enabled));
}
$('mic').onclick = () => toggle('audio','mic','микрофон');
$('camera').onclick = () => toggle('video','camera','камеру');
$('retry').onclick = () => { error(''); if (ws?.readyState === WebSocket.OPEN) { send({type:'restart'}); status('Повторное соединение…'); } else { clearTimeout(reconnectTimer); ws?.close(); connect(); } };
$('copy').onclick = async () => { try { await navigator.clipboard.writeText(location.href); $('copy').textContent = 'Ссылка скопирована'; setTimeout(() => $('copy').textContent = 'Скопировать ссылку',2000); } catch { error('Скопируйте адрес комнаты из строки браузера.'); } };
$('chat').onsubmit = e => { e.preventDefault(); const text = $('text').value.trim(); if (!text) return; if (!peerPresent || !send({type:'chat',text})) { error('Сообщение не отправлено: собеседник ещё не подключён.'); return; } addMessage('Вы',text); $('text').value = ''; };
$('play').onclick = () => $('remote').play().then(() => $('play').hidden = true).catch(() => error('Браузер заблокировал звук. Проверьте разрешения вкладки.'));
function end() {
  active = false; clearTimeout(reconnectTimer); clearInterval(heartbeat); clearInterval(statsTimer); clearTimeout(watchdog);
  ws?.close(); closePeer(); stream?.getTracks().forEach(t => t.stop()); $('local').srcObject = null;
  $('call').hidden = true; $('lobby').hidden = false; $('join').textContent = 'Вернуться в звонок';
  $('mic').textContent = 'Выключить микрофон'; $('camera').textContent = 'Выключить камеру';
}
$('leave').onclick = end;
window.addEventListener('beforeunload',end);
window.addEventListener('online', () => { if (active && ws?.readyState !== WebSocket.OPEN) { clearTimeout(reconnectTimer); connect(); } });
