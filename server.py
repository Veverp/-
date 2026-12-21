"""Single-worker signaling service. Media travels over WebRTC, never this process."""
import asyncio
import json
import os
import secrets
import time
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

app = FastAPI(title='Мост — видеосвязь')
ROOT = Path(__file__).parent
rooms = {}
lock = asyncio.Lock()
TTL = 86400
MOTION_MODEL = os.getenv('BRIDGE_GESTURE_MODEL') == 'motion'
PAGE_HEADERS = {'Cache-Control': 'no-cache'}


class InterfaceFiles(StaticFiles):
    """Revalidate the interface without changing caching for model and video files."""
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if Path(path).suffix in {'.html', '.css', '.js'}:
            response.headers['Cache-Control'] = 'no-cache'
        return response



@app.get('/api/dev/body-manifest')
async def body_manifest(request: Request):
    if os.getenv('GESTURE_PREPARE')!='1' or request.client.host not in ('127.0.0.1','::1'):
        raise HTTPException(404)
    return FileResponse(ROOT/'gestures/slovo_cache/body_manifest.json')

@app.get('/api/dev/body-video/{uid}')
async def body_video(uid: str,request: Request):
    import re
    if os.getenv('GESTURE_PREPARE')!='1' or request.client.host not in ('127.0.0.1','::1') or not re.fullmatch(r'[a-f0-9-]{36}',uid):
        raise HTTPException(404)
    return FileResponse(ROOT/'gestures/slovo_cache/body_videos'/f'{uid}.mp4')

@app.get('/api/dev/body-frame/{uid}/{index}')
async def body_frame(uid: str,index: int,request: Request):
    import re
    if os.getenv('GESTURE_PREPARE')!='1' or request.client.host not in ('127.0.0.1','::1') or not re.fullmatch(r'[a-f0-9-]{36}',uid) or not 0<=index<16:
        raise HTTPException(404)
    return FileResponse(ROOT/'gestures/slovo_cache/body_frames'/uid/f'{index:02}.jpg')

@app.get('/lab')
async def lab():
    return FileResponse(ROOT / 'static/lab.html', headers=PAGE_HEADERS)

@app.get('/api/gestures/vocabulary')
async def vocabulary():
    from gestures.vocabulary_store import load_vocabulary
    return load_vocabulary()

@app.post('/api/gestures/vocabulary')
async def import_words(request: Request):
    if request.client.host not in ('127.0.0.1','::1','testclient'):
        raise HTTPException(403,'Импорт слов доступен только на компьютере сервера')
    if request.headers.get('origin') and request.headers['origin'].split('://',1)[-1] != request.headers.get('host'):
        raise HTTPException(403,'Недопустимый источник запроса')
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>262144: raise HTTPException(413,'Список слишком большой: максимум 256 КБ')
    try:
        from gestures.vocabulary_store import append_words
        return await run_in_threadpool(append_words,json.loads(data))
    except (ValueError,TypeError) as exc:
        raise HTTPException(422,str(exc))

@app.get('/api/gestures/status')
async def gesture_status():
    # No TensorFlow import or model allocation on the call server's normal paths.
    if MOTION_MODEL:
        folder = ROOT / 'gestures/motion_trial'
        report = json.loads((folder/'evaluation.json').read_text(encoding='utf-8'))
        return {'available':(folder/'refit293.npz').is_file(), 'schema':3,
                'warmup':getattr(app.state,'warmup_status','idle'),
                'warmup_error':getattr(app.state,'warmup_error',None),
                'words':report['labels'][1:], 'evaluation':report['refit293']['summary'],
                'source':'motion'}
    folder = ROOT / 'gestures/model'
    available=(folder/'classifier.keras').is_file() and (folder/'metadata.json').is_file()
    metadata=json.loads((folder/'metadata.json').read_text(encoding='utf-8')) if available else {}
    report=json.loads((folder/'report.json').read_text(encoding='utf-8')) if (folder/'report.json').exists() else {}
    return {'available':available,'schema':metadata.get('schema'),'warmup':getattr(app.state,'warmup_status','idle'),'warmup_error':getattr(app.state,'warmup_error',None),'words':[metadata.get('words',{}).get(label,label) for label in metadata.get('labels',[]) if label!='__none__'],
            'evaluation':{key:report.get(key) for key in ['accuracy','macro_f1','accepted_accuracy','accepted_fraction','counts']},
            'source':metadata.get('source','собственные записи')}

@app.post('/api/gestures/warmup')
async def gesture_warmup(request: Request):
    if request.client.host not in ('127.0.0.1','::1','testclient'):
        raise HTTPException(403,'Прогрев модели доступен только локально')
    if request.headers.get('origin') and request.headers['origin'].split('://',1)[-1]!=request.headers.get('host'):
        raise HTTPException(403,'Недопустимый источник запроса')
    task=getattr(app.state,'warmup_task',None)
    if task is None or (task.done() and getattr(app.state,'warmup_status','idle')!='ready'):
        app.state.warmup_status='loading'
        async def run():
            try:
                if MOTION_MODEL:
                    from gestures.motion_runtime import warmup
                else:
                    from gestures.runtime import warmup
                await run_in_threadpool(warmup)
                app.state.warmup_status='ready';app.state.warmup_error=None
            except Exception as exc:
                app.state.warmup_status='error';app.state.warmup_error=str(exc)
        app.state.warmup_task=asyncio.create_task(run())
    return {'status':getattr(app.state,'warmup_status','idle')}

@app.post('/api/gestures/predict')
async def gesture_predict(request: Request):
    if request.client.host not in ('127.0.0.1','::1','testclient'):
        raise HTTPException(403,'Лаборатория распознавания доступна только локально')
    if request.headers.get('origin') and request.headers['origin'].split('://',1)[-1] != request.headers.get('host'):
        raise HTTPException(403,'Недопустимый источник запроса')
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>1400000: raise HTTPException(413,'Запись слишком большая')
    try:
        sample=json.loads(data)
        if not isinstance(sample,dict): raise ValueError('Нужен объект записи')
        if MOTION_MODEL:
            from gestures.motion_runtime import predict
        else:
            from gestures.runtime import predict
        return await run_in_threadpool(predict,sample)
    except (FileNotFoundError,ImportError) as exc:
        raise HTTPException(503,str(exc))
    except (ValueError,TypeError) as exc:
        raise HTTPException(422,str(exc))

@app.get('/')
async def index():
    return FileResponse(ROOT / 'static/index.html', headers=PAGE_HEADERS)

@app.get('/health')
async def health():
    return {'ok': True}

@app.post('/api/rooms')
async def create_room():
    async with lock:
        now = time.time()
        for key in list(rooms):
            if not rooms[key]['peers'] and now - rooms[key]['created'] > TTL:
                del rooms[key]
        if len(rooms) >= 1000:
            raise HTTPException(503, 'Слишком много комнат. Попробуйте позже.')
        key = secrets.token_urlsafe(18)
        rooms[key] = {'created': now, 'peers': {}, 'ready': set()}
    return {'room': key}

@app.get('/api/config/{room}')
async def config(room: str):
    if room not in rooms:
        raise HTTPException(404, 'Комната не найдена. Создайте новое приглашение.')
    servers = [{'urls': ['stun:stun.l.google.com:19302', 'stun:stun.cloudflare.com:3478']}]
    # Coturn REST shared-secret credentials are short lived, not permanent public passwords.
    turn = os.getenv('TURN_URLS', '')
    secret = os.getenv('TURN_SECRET', '')
    if turn and secret:
        import hmac, hashlib, base64
        username = f'{int(time.time()) + 3600}:bridge'
        credential = base64.b64encode(hmac.new(secret.encode(), username.encode(), hashlib.sha1).digest()).decode()
        servers.append({'urls': turn.split(','), 'username': username, 'credential': credential})
    return {'iceServers': servers, 'turnConfigured': bool(turn and secret)}

async def send(ws, data):
    try:
        await asyncio.wait_for(ws.send_json(data), 5)
    except (RuntimeError, OSError, asyncio.TimeoutError):
        pass

@app.websocket('/ws/{room}/{client}')
async def signaling(ws: WebSocket, room: str, client: str):
    await ws.accept()
    origin = ws.headers.get('origin')
    if origin and origin.split('://', 1)[-1] != ws.headers.get('host'):
        await ws.close(1008, 'Origin mismatch')
        return
    async with lock:
        entry = rooms.get(room)
        if not entry or len(client) > 80:
            await ws.close(4404, 'Room not found')
            return
        peers = entry['peers']
        if client not in peers and len(peers) >= 2:
            await ws.close(4409, 'Room full')
            return
        previous = peers.get(client)
        entry['ready'].discard(client)
        peers[client] = ws
    if previous:
        await previous.close(4000, 'Replaced')
    await send(ws, {'type': 'welcome'})
    # Client sends ready only after loading ICE configuration and acquiring media.
    try:
        while True:
            raw = await asyncio.wait_for(ws.receive_text(), 45)
            if len(raw) > 100000:
                await ws.close(1009)
                break
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            kind = data.get('type')
            others = [p for k,p in peers.items() if k != client]
            if kind == 'ping':
                await send(ws, {'type': 'pong'})
            elif kind == 'ready':
                if client not in entry['ready']:
                    entry['ready'].add(client)
                    for k, p in list(peers.items()):
                        if k != client and k in entry['ready']:
                            await send(p, {'type': 'peer-ready', 'initiator': True})
            elif kind == 'restart':
                if len(entry['ready']) == 2:
                    await send(peers[sorted(entry['ready'])[0]], {'type':'peer-ready', 'initiator': True})
            elif kind in ('offer', 'answer', 'candidate', 'chat', 'profile'):
                if kind == 'chat':
                    data = {'type':'chat', 'text':str(data.get('text',''))[:2000]}
                for p in others:
                    await send(p, data)
    except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError):
        pass
    finally:
        async with lock:
            if peers.get(client) is ws:
                del peers[client]
                entry['ready'].discard(client)
                for p in peers.values():
                    await send(p, {'type':'peer-left'})

app.mount('/static', InterfaceFiles(directory=ROOT / 'static'), name='static')
