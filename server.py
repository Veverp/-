"""Простой сервер для звонка и страниц проекта."""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

app = FastAPI(title='Мост — видеосвязь')

ROOT = Path(__file__).parent
LOCAL_HOSTS = ('127.0.0.1', '::1', 'testclient')
SERVER_HOSTS = ('127.0.0.1', '::1')
ROOM_TTL = 86400
MAX_ROOMS = 1000
MAX_IMPORT_BYTES = 262144
MAX_SAMPLE_BYTES = 1400000
MAX_MESSAGE_BYTES = 100000
SEND_TIMEOUT = 5
RECEIVE_TIMEOUT = 45
UID = re.compile(r'[a-f0-9-]{36}')
STUN_SERVERS = [
    {'urls': ['stun:stun.l.google.com:19302', 'stun:stun.cloudflare.com:3478']}
]
MOTION_MODEL = os.getenv('BRIDGE_GESTURE_MODEL', 'motion') == 'motion'

rooms = {}
lock = asyncio.Lock()


def check_local(request, message):
    if request.client.host not in LOCAL_HOSTS:
        raise HTTPException(403, message)
    origin = request.headers.get('origin')
    if origin and origin.split('://', 1)[-1] != request.headers.get('host'):
        raise HTTPException(403, 'Недопустимый источник запроса')


def check_prepare(request):
    if os.getenv('GESTURE_PREPARE') != '1' or request.client.host not in SERVER_HOSTS:
        raise HTTPException(404)


async def read_limited(request, limit, message):
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(413, message)
    return data


def load_json(path, default=None):
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding='utf-8'))


def motion_status():
    folder = ROOT / 'gestures/motion_trial'
    report = load_json(folder / 'evaluation.json', {})
    return {
        'available': (folder / 'refit293.npz').is_file(),
        'schema': 3,
        'warmup': getattr(app.state, 'warmup_status', 'idle'),
        'warmup_error': getattr(app.state, 'warmup_error', None),
        'words': report.get('labels', [])[1:],
        'evaluation': report.get('refit293', {}).get('summary'),
        'source': 'motion',
    }


def legacy_status():
    folder = ROOT / 'gestures/model'
    metadata = load_json(folder / 'metadata.json', {})
    report = load_json(folder / 'report.json', {})
    available = (folder / 'classifier.keras').is_file() and bool(metadata)
    words = metadata.get('words', {})
    labels = metadata.get('labels', [])
    keys = ['accuracy', 'macro_f1', 'accepted_accuracy', 'accepted_fraction', 'counts']
    return {
        'available': available,
        'schema': metadata.get('schema'),
        'warmup': getattr(app.state, 'warmup_status', 'idle'),
        'warmup_error': getattr(app.state, 'warmup_error', None),
        'words': [words.get(label, label) for label in labels if label != '__none__'],
        'evaluation': {key: report.get(key) for key in keys},
        'source': metadata.get('source', 'собственные записи'),
    }


def predictor():
    if MOTION_MODEL:
        from gestures.motion_runtime import predict
    else:
        from gestures.runtime import predict
    return predict


def warmup_model():
    if MOTION_MODEL:
        from gestures.motion_runtime import warmup
    else:
        from gestures.runtime import warmup
    return warmup


def ice_servers():
    servers = [dict(server) for server in STUN_SERVERS]
    turn = os.getenv('TURN_URLS', '')
    secret = os.getenv('TURN_SECRET', '')
    if not turn or not secret:
        return servers, False
    username = f'{int(time.time()) + 3600}:bridge'
    signature = hmac.new(secret.encode(), username.encode(), hashlib.sha1).digest()
    credential = base64.b64encode(signature).decode()
    servers.append({
        'urls': turn.split(','),
        'username': username,
        'credential': credential,
    })
    return servers, True


@app.get('/api/dev/body-manifest')
async def body_manifest(request: Request):
    check_prepare(request)
    return FileResponse(ROOT / 'gestures/slovo_cache/body_manifest.json')


@app.get('/api/dev/body-video/{uid}')
async def body_video(uid: str, request: Request):
    check_prepare(request)
    if not UID.fullmatch(uid):
        raise HTTPException(404)
    return FileResponse(ROOT / 'gestures/slovo_cache/body_videos' / f'{uid}.mp4')


@app.get('/api/dev/body-frame/{uid}/{index}')
async def body_frame(uid: str, index: int, request: Request):
    check_prepare(request)
    if not UID.fullmatch(uid) or not 0 <= index < 16:
        raise HTTPException(404)
    return FileResponse(ROOT / 'gestures/slovo_cache/body_frames' / uid / f'{index:02}.jpg')


@app.get('/lab')
async def lab():
    return FileResponse(ROOT / 'static/lab.html')


@app.get('/api/gestures/vocabulary')
async def vocabulary():
    from gestures.vocabulary_store import load_vocabulary
    return load_vocabulary()


@app.post('/api/gestures/vocabulary')
async def import_words(request: Request):
    check_local(request, 'Импорт слов доступен только на компьютере сервера')
    data = await read_limited(request, MAX_IMPORT_BYTES, 'Список слишком большой: максимум 256 КБ')
    try:
        from gestures.vocabulary_store import append_words
        return await run_in_threadpool(append_words, json.loads(data))
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc))


@app.get('/api/gestures/status')
async def gesture_status():
    if MOTION_MODEL:
        return motion_status()
    return legacy_status()


@app.post('/api/gestures/warmup')
async def gesture_warmup(request: Request):
    check_local(request, 'Прогрев модели доступен только локально')
    task = getattr(app.state, 'warmup_task', None)
    status = getattr(app.state, 'warmup_status', 'idle')
    if task is None or (task.done() and status != 'ready'):
        app.state.warmup_status = 'loading'

        async def run():
            try:
                await run_in_threadpool(warmup_model())
                app.state.warmup_status = 'ready'
                app.state.warmup_error = None
            except Exception as exc:
                app.state.warmup_status = 'error'
                app.state.warmup_error = str(exc)

        app.state.warmup_task = asyncio.create_task(run())
    return {'status': getattr(app.state, 'warmup_status', 'idle')}


@app.post('/api/gestures/predict')
async def gesture_predict(request: Request):
    check_local(request, 'Лаборатория распознавания доступна только локально')
    data = await read_limited(request, MAX_SAMPLE_BYTES, 'Запись слишком большая')
    try:
        sample = json.loads(data)
        if not isinstance(sample, dict):
            raise ValueError('Нужен объект записи')
        return await run_in_threadpool(predictor(), sample)
    except (FileNotFoundError, ImportError) as exc:
        raise HTTPException(503, str(exc))
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc))


@app.get('/')
async def index():
    return FileResponse(ROOT / 'static/index.html')


@app.get('/health')
async def health():
    return {'ok': True}


@app.post('/api/rooms')
async def create_room():
    async with lock:
        now = time.time()
        for key in list(rooms):
            if not rooms[key]['peers'] and now - rooms[key]['created'] > ROOM_TTL:
                del rooms[key]
        if len(rooms) >= MAX_ROOMS:
            raise HTTPException(503, 'Слишком много комнат. Попробуйте позже.')
        key = secrets.token_urlsafe(18)
        rooms[key] = {'created': now, 'peers': {}, 'ready': set()}
    return {'room': key}


@app.get('/api/config/{room}')
async def config(room: str):
    if room not in rooms:
        raise HTTPException(404, 'Комната не найдена. Создайте новое приглашение.')
    servers, turn_configured = ice_servers()
    return {'iceServers': servers, 'turnConfigured': turn_configured}


async def send(ws, data):
    try:
        await asyncio.wait_for(ws.send_json(data), SEND_TIMEOUT)
    except (RuntimeError, OSError, asyncio.TimeoutError):
        pass


@app.websocket('/ws/{room}/{client}')
async def signaling(ws: WebSocket, room: str, client: str):
    await ws.accept()
    origin = ws.headers.get('origin')
    if origin and origin.split('://', 1)[-1] != ws.headers.get('host'):
        await ws.close(1008, 'Несовпадение источника')
        return

    async with lock:
        entry = rooms.get(room)
        if not entry or len(client) > 80:
            await ws.close(4404, 'Комната не найдена')
            return
        peers = entry['peers']
        if client not in peers and len(peers) >= 2:
            await ws.close(4409, 'Комната заполнена')
            return
        previous = peers.get(client)
        entry['ready'].discard(client)
        peers[client] = ws

    if previous:
        await previous.close(4000, 'Замена подключения')
    await send(ws, {'type': 'welcome'})

    try:
        while True:
            raw = await asyncio.wait_for(ws.receive_text(), RECEIVE_TIMEOUT)
            if len(raw) > MAX_MESSAGE_BYTES:
                await ws.close(1009)
                break
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue

            kind = data.get('type')
            others = [peer for name, peer in peers.items() if name != client]
            if kind == 'ping':
                await send(ws, {'type': 'pong'})
            elif kind == 'ready':
                if client not in entry['ready']:
                    entry['ready'].add(client)
                    for name, peer in list(peers.items()):
                        if name != client and name in entry['ready']:
                            await send(peer, {'type': 'peer-ready', 'initiator': True})
            elif kind == 'restart':
                if len(entry['ready']) == 2:
                    first = sorted(entry['ready'])[0]
                    await send(peers[first], {'type': 'peer-ready', 'initiator': True})
            elif kind in ('offer', 'answer', 'candidate', 'chat', 'profile'):
                if kind == 'chat':
                    data = {'type': 'chat', 'text': str(data.get('text', ''))[:2000]}
                for peer in others:
                    await send(peer, data)
    except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError):
        pass
    finally:
        async with lock:
            if peers.get(client) is ws:
                del peers[client]
                entry['ready'].discard(client)
                for peer in peers.values():
                    await send(peer, {'type': 'peer-left'})


app.mount('/static', StaticFiles(directory=ROOT / 'static'), name='static')
