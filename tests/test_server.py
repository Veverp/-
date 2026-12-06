import unittest
from fastapi.testclient import TestClient
import server


class ServerTests(unittest.TestCase):
    def setUp(self):
        server.rooms.clear()
        self.client = TestClient(server.app)

    def test_room_requires_real_room(self):
        response = self.client.get('/api/config/missing')
        self.assertEqual(response.status_code, 404)

    def test_room_accepts_only_two_peers(self):
        room = self.client.post('/api/rooms').json()['room']
        with self.client.websocket_connect(f'/ws/{room}/one') as first:
            self.assertEqual(first.receive_json()['type'], 'welcome')
            with self.client.websocket_connect(f'/ws/{room}/two') as second:
                self.assertEqual(second.receive_json()['type'], 'welcome')
                from starlette.websockets import WebSocketDisconnect
                with self.assertRaises(WebSocketDisconnect) as ctx:
                    with self.client.websocket_connect(f'/ws/{room}/three') as third:
                        third.receive_json()
                self.assertEqual(ctx.exception.code, 4409)

    def test_signal_is_forwarded_to_other_peer(self):
        room = self.client.post('/api/rooms').json()['room']
        with self.client.websocket_connect(f'/ws/{room}/one') as first, self.client.websocket_connect(f'/ws/{room}/two') as second:
            first.receive_json(); second.receive_json()
            first.send_json({'type': 'chat', 'text': 'привет'})
            self.assertEqual(second.receive_json(), {'type': 'chat', 'text': 'привет'})

    def test_remote_candidate_uses_other_client_candidate(self):
        room = self.client.post('/api/rooms').json()['room']
        with self.client.websocket_connect(f'/ws/{room}/one') as first, self.client.websocket_connect(f'/ws/{room}/two') as second:
            first.receive_json(); second.receive_json()
            candidate = {'candidate': 'candidate:1 1 udp 1 203.0.113.10 54400 typ srflx', 'sdpMid': '0'}
            second.send_json({'type': 'candidate', 'candidate': candidate, 'negotiation': 'n1'})
            self.assertEqual(first.receive_json(), {'type': 'candidate', 'candidate': candidate, 'negotiation': 'n1'})

    def test_room_limit(self):
        import time
        server.rooms.update({f'room{i}': {'created': time.time(), 'peers': {}, 'ready': set()} for i in range(1000)})
        response = self.client.post('/api/rooms')
        self.assertEqual(response.status_code, 503)
        server.rooms.clear()

    def test_gesture_status_endpoint(self):
        r = self.client.get('/api/gestures/status')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        for k in ['available','schema','warmup','words','evaluation','source']:
            self.assertIn(k, data)

    def test_predict_rejects_bad_payload(self):
        r = self.client.post('/api/gestures/predict', json={'schema':3,'frames':[],'times':[],'aspect':1.0})
        # 422 при ошибке проверки или 503, если модели нет
        self.assertIn(r.status_code, (422,503))

    def test_predict_rejects_oversized_body(self):
        big = 'x' * (1400001)
        r = self.client.post('/api/gestures/predict', content=big, headers={'content-type':'application/json'})
        self.assertEqual(r.status_code, 413)

    def test_lab_page_available(self):
        r = self.client.get('/lab')
        self.assertEqual(r.status_code, 200)

    def test_health(self):
        r = self.client.get('/health')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['ok'], True)


if __name__ == '__main__':
    unittest.main()
