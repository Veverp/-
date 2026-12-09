import {WordStream} from '/static/word-stream.js';

const video = document.getElementById('video');
const button = document.getElementById('recognize');
const transcript = document.getElementById('transcript');
const error = document.getElementById('error');
const panel = document.querySelector('.stream');
let current = null;

async function prepareModel(signal) {
  const request = await fetch('/api/gestures/warmup', {method: 'POST', signal});
  if (!request.ok) throw Error('Не удалось запустить модель.');
  while (!signal.aborted) {
    const response = await fetch('/api/gestures/status', {signal});
    if (!response.ok) throw Error('Сервер недоступен.');
    const model = await response.json();
    if (!model.available || model.schema !== 3 || model.warmup === 'error') {
      throw Error('Модель недоступна. Перезапустите сервер.');
    }
    if (model.warmup === 'ready') return;
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}

function stop(session, message = '') {
  if (current !== session) return;
  current = null;
  session.controller.abort();
  cancelAnimationFrame(session.animation);
  session.stream?.getTracks().forEach(track => track.stop());
  session.detector?.close();
  video.srcObject = null;
  panel.classList.remove('live');
  button.classList.remove('active');
  button.textContent = 'Начать распознавание';
  error.textContent = message;
}

async function recognize(session) {
  const {frames, times, aspect, controller} = session;
  session.pending = true;
  try {
    const response = await fetch('/api/gestures/predict', {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({schema:3, aspect, frames, times, continuous:true}),
      signal: AbortSignal.any([controller.signal, AbortSignal.timeout(120000)])
    });
    if (!response.ok) throw Error();
    const prediction = await response.json();
    if (session !== current) return;
    if (session.words.push(prediction, performance.now())) {
      transcript.textContent = session.words.words.join(' ');
      transcript.scrollTop = transcript.scrollHeight;
    }
  } catch (e) {
    if (session !== current || controller.signal.aborted) return;
    stop(session, 'Связь с сервером прервалась. Попробуй ещё раз.');
  } finally {
    session.pending = false;
  }
}

function track(session) {
  if (current !== session) return;
  const now = performance.now();
  if (video.readyState >= 2 && video.currentTime !== session.lastFrame &&
      now - session.lastDetection >= 60) {
    session.lastDetection = now;
    session.lastFrame = video.currentTime;
    try {
      const result = session.detector.detect(video, now);
      session.aspect = result.aspect;
      const {frames, times} = session;
      frames.push(result.row);
      times.push(now / 1000);
      while (times.at(-1) - times[0] > 2.7) {
        times.shift();
        frames.shift();
      }
      if (!session.pending && now - session.lastRequest >= 350 &&
          frames.length >= 12 && times.at(-1) - times[0] >= .8) {
        session.lastRequest = now;
        recognize(session);
      }
    } catch {
      stop(session, 'Не удалось обработать видео. Попробуйте ещё раз.');
      return;
    }
  }
  session.animation = requestAnimationFrame(() => track(session));
}

async function start() {
  const session = current = {
    controller: new AbortController(), frames: [], times: [], words: new WordStream(),
    lastDetection: -Infinity, lastRequest: -Infinity, lastFrame: -1
  };
  error.textContent = transcript.textContent = '';
  button.classList.add('active');
  button.textContent = 'Отменить запуск';
  try {
    if (!navigator.mediaDevices?.getUserMedia) throw Error('Для камеры нужен localhost или HTTPS.');
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {width:{ideal:640}, height:{ideal:480}, frameRate:{ideal:24}, facingMode:'user'},
      audio: false
    });
    if (current !== session) {
      stream.getTracks().forEach(track => track.stop());
      return;
    }
    session.stream = stream;
    stream.getVideoTracks()[0].onended = () => stop(session, 'Камера отключена.');
    video.srcObject = stream;
    await video.play();
    if (session !== current) return;
    panel.classList.add('live');
    const loadDetector = async () => {
      const {createTracker} = await import('/static/body-tracker.js');
      if (session !== current) return;
      const detector = await createTracker();
      if (session !== current) detector.close();
      else session.detector = detector;
    };
    await Promise.all([loadDetector(), prepareModel(session.controller.signal)]);
    if (current !== session) return;
    button.textContent = 'Остановить';
    track(session);
  } catch (e) {
    const messages = {
      NotAllowedError:'Разрешите доступ к камере в браузере.',
      NotFoundError:'Камера не найдена.',
      NotReadableError:'Камера занята. Закройте другие приложения с видео.'
    };
    stop(session, messages[e.name] || (e.name === 'Error' && /^[А-Я]/.test(e.message)
      ? e.message : 'Не удалось запустить распознавание. Попробуйте ещё раз.'));
  }
}

button.addEventListener('click', () => current ? stop(current) : start());
window.addEventListener('pagehide', () => { if (current) stop(current); });
