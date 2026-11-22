import asyncio
import json

from fastapi import WebSocketDisconnect

from rooms import add_participant, get_peer, remove_participant, rooms


async def send_message(participant, message):
    # Два обработчика могут отправлять сообщения одному клиенту
    async with participant["send_lock"]:
        try:
            await participant["socket"].send_json(message)
            return True
        except (WebSocketDisconnect, OSError, RuntimeError):
            return False


async def handle_connection(websocket, room_id, role):
    participant = {"socket": websocket, "send_lock": asyncio.Lock(), "media": {"video": False, "audio": False}}
    error = add_participant(room_id, role, participant)
    if error:
        # Отказ до accept превращается в отказ WebSocket handshake (HTTP 403)
        await websocket.close(code=1008, reason=error)
        return

    joined = False
    explicit_leave = False
    try:
        # Блокировка удерживает сообщения собеседника до завершения входа
        async with participant["send_lock"]:
            await websocket.accept()
            await websocket.send_json({
                "type": "joined", "room_id": room_id, "role": role,
                "participants": len(rooms[room_id]),
                "peer_media": (get_peer(room_id, role) or {}).get("media", {}),
            })
        joined = True
        peer = get_peer(room_id, role)
        if peer is not None:
            await send_message(peer, {"type": "peer_joined", "role": role, "media": participant["media"]})

        while True:
            try:
                event = await asyncio.wait_for(websocket.receive(), timeout=25)
            except TimeoutError:
                await websocket.close(code=1001, reason="Нет связи со страницей")
                break
            if event["type"] == "websocket.disconnect":
                break

            raw_message = event.get("text")
            if raw_message is None:
                await send_message(participant, {
                    "type": "error", "message": "Отправьте JSON текстовым сообщением",
                })
                continue

            try:
                message = json.loads(raw_message)
            except ValueError:
                await send_message(participant, {
                    "type": "error", "message": "Некорректный JSON",
                })
                continue

            if not isinstance(message, dict):
                await send_message(participant, {
                    "type": "error", "message": "Сообщение должно быть объектом JSON",
                })
                continue

            message_type = message.get("type")
            if message_type == "leave":
                explicit_leave = True
                break
            if message_type == "media_ready" and isinstance(message.get("data"), dict):
                participant["media"] = {
                    "video": message["data"].get("video") is True,
                    "audio": message["data"].get("audio") is True,
                }
                peer = get_peer(room_id, role)
                if peer is not None:
                    await send_message(peer, {"type": "media_ready", "data": participant["media"]})
                continue
            if message_type == "ping":
                await send_message(participant, {
                    "type": "pong",
                    "participants": len(rooms.get(room_id, {})),
                })
                continue
            if message_type == "text_received" and isinstance(message.get("id"), str):
                peer = get_peer(room_id, role)
                if peer is not None:
                    await send_message(peer, {"type": "text_received", "id": message["id"]})
                continue
            if message_type == "text" and isinstance(message.get("text"), str):
                outgoing = {"type": "text", "text": message["text"]}
                if isinstance(message.get("id"), str):
                    outgoing["id"] = message["id"]
            elif message_type in ("offer", "answer", "ice_candidate", "media_ready") and isinstance(message.get("data"), dict):
                # Содержимое WebRTC data передаём как есть.
                outgoing = {"type": message_type, "data": message["data"]}
            else:
                await send_message(participant, {
                    "type": "error", "message": "Неизвестный type или неверные поля сообщения",
                })
                continue

            peer = get_peer(room_id, role)
            if peer is None or not await send_message(peer, outgoing):
                await send_message(participant, {
                    "type": "error", "message": "Собеседник недоступен",
                })
            elif message_type == "text" and message.get("confirm") is True:
                await send_message(participant, {
                    "type": "text_sent", "text": message["text"],
                })
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        # Освобождаем роль даже при ошибке или отмене обработчика.
        remove_participant(room_id, role, participant)
        peer = get_peer(room_id, role)
        if joined and peer is not None:
            await send_message(peer, {"type": "peer_left", "role": role})

    if explicit_leave:
        try:
            await websocket.close(code=1000, reason="Выход из комнаты")
        except (WebSocketDisconnect, OSError, RuntimeError):
            pass
