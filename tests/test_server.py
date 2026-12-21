import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from server import app, rooms

class SignalingTests(unittest.TestCase):
    def setUp(self):
        rooms.clear()
        # One event loop per test, matching the single-worker production server.
        self.api = TestClient(app).__enter__()
        self.room = self.api.post('/api/rooms').json()['room']

    def tearDown(self):
        self.api.__exit__(None,None,None)

    def test_stream_page_and_navigation(self):
        page = self.api.get('/lab')
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.text.count('<button'), 1)
        self.assertIn('id="recognize"', page.text)
        self.assertIn('href="/"', page.text)
        self.assertIn('href="/lab"', self.api.get('/').text)

    def test_revalidate_interface(self):
        for url in ('/', '/lab', '/static/lab.js', '/static/style.css', '/static/stream.css',
                    '/static/app.js', '/static/word-stream.js'):
            with self.subTest(url=url):
                response = self.api.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers['cache-control'], 'no-cache')
        for tag, expected in [(response.headers['etag'], 304), ('"old"', 200)]:
            check = self.api.get('/static/word-stream.js', headers={'If-None-Match': tag})
            self.assertEqual(check.status_code, expected)
            self.assertEqual(check.headers['cache-control'], 'no-cache')

    def test_api(self):
        self.assertEqual(self.api.get('/').status_code,200)
        self.assertEqual(self.api.get('/api/config/missing').status_code,404)
        self.assertTrue(self.api.get('/api/config/'+self.room).json()['iceServers'])

    def test_call_contract_and_capacity(self):
        url='/ws/'+self.room+'/'
        with self.api.websocket_connect(url+'a') as a:
            self.assertEqual(a.receive_json()['type'],'welcome')
            a.send_json({'type':'ready'})
            with self.api.websocket_connect(url+'b') as b:
                b.receive_json(); b.send_json({'type':'ready'})
                self.assertEqual(a.receive_json()['type'],'peer-ready')
                a.send_json({'type':'offer','description':{'sdp':'test'}})
                self.assertEqual(b.receive_json()['type'],'offer')
                b.send_json({'type':'candidate','candidate':{'candidate':'test'}})
                self.assertEqual(a.receive_json()['type'],'candidate')
                b.send_json({'type':'chat','text':'привет'})
                self.assertEqual(a.receive_json()['text'],'привет')
                from starlette.websockets import WebSocketDisconnect
                with self.assertRaises(WebSocketDisconnect) as exc:
                    with self.api.websocket_connect(url+'c') as c: c.receive_json()
                self.assertEqual(exc.exception.code,4409)
                a.send_json({'type':'ping'}); self.assertEqual(a.receive_json()['type'],'pong')
            self.assertEqual(a.receive_json()['type'],'peer-left')
        self.assertEqual(rooms[self.room]['peers'],{})
        self.assertEqual(rooms[self.room]['ready'],set())

    def test_bad_messages_and_origin(self):
        from starlette.websockets import WebSocketDisconnect
        with self.assertRaises(WebSocketDisconnect):
            with self.api.websocket_connect('/ws/'+self.room+'/a',headers={'origin':'https://evil.example'}) as a: a.receive_json()
        with self.api.websocket_connect('/ws/'+self.room+'/a') as a:
            a.receive_json(); a.send_text('not json'); a.send_json([])
            a.send_json({'type':'ping'}); self.assertEqual(a.receive_json()['type'],'pong')

if __name__ == '__main__': unittest.main()
