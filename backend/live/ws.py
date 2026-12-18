"""Minimal RFC 6455 server transport for the loopback LIVE WebSocket.

Runs on the existing authenticated ThreadingHTTPServer after a one-time ticket
issued by /axx-api/live/session/start.  No external dependency is required and
raw audio frames never pass through the JSON chat HTTP endpoint.
"""
from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import threading
import time
from typing import Any

WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
MAX_MESSAGE = 64000          # one 20 ms frame is < 1 KB; 64 KB leaves room for control
MAX_FRAGMENTED = 256000


class WSClosed(Exception):
    pass


def _accept_value(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key.strip() + WS_GUID).encode('ascii')).digest()).decode('ascii')


def _frame(opcode: int, payload: bytes = b'') -> bytes:
    length = len(payload)
    header = bytearray([0x80 | (opcode & 0x0F)])
    if length < 126:
        header.append(length)
    elif length <= 0xFFFF:
        header.append(126)
        header.extend(struct.pack('!H', length))
    else:
        header.append(127)
        header.extend(struct.pack('!Q', length))
    return bytes(header) + payload


def _read_exact(rfile, count: int) -> bytes:
    data = bytearray()
    while len(data) < count:
        chunk = rfile.read(count - len(data))
        if not chunk:
            raise WSClosed('socket_eof')
        data.extend(chunk)
    return bytes(data)


def _read_message(rfile) -> tuple[int, bytes]:
    fragments: list[bytes] = []
    first_opcode: int | None = None
    total = 0
    while True:
        head = _read_exact(rfile, 2)
        b0, b1 = head[0], head[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            length = struct.unpack('!H', _read_exact(rfile, 2))[0]
        elif length == 127:
            length = struct.unpack('!Q', _read_exact(rfile, 8))[0]
        if length > MAX_FRAGMENTED or total + length > MAX_FRAGMENTED:
            raise ValueError('websocket_message_too_large')
        if not masked:
            raise ValueError('client_frames_must_be_masked')
        mask = _read_exact(rfile, 4)
        payload = bytearray(_read_exact(rfile, length))
        for i in range(length):
            payload[i] ^= mask[i % 4]
        if opcode in (0x8, 0x9, 0xA):
            return opcode, bytes(payload)
        if opcode in (0x1, 0x2):
            if first_opcode is not None:
                raise ValueError('unexpected_data_frame')
            first_opcode = opcode
        elif opcode == 0x0:
            if first_opcode is None:
                raise ValueError('unexpected_continuation')
        else:
            raise ValueError('unsupported_websocket_opcode')
        fragments.append(bytes(payload))
        total += length
        if fin:
            return first_opcode, b''.join(fragments)


def serve_websocket(handler: Any, live: Any, session_id: str) -> None:
    """Perform the handshake and run the bounded read/dispatch loop.

    ``handler`` is the AxxBridgeHandler instance; it has already validated the
    one-time ticket and resolved the live session id.
    """
    headers = {key.lower(): value for key, value in handler.headers.items()}
    if headers.get('upgrade', '').lower() != 'websocket' or not headers.get('sec-websocket-key'):
        handler._send_json(400, {'error': {'code': 'WS_HANDSHAKE', 'message': 'Se requiere upgrade WebSocket.'}})
        return
    origin = headers.get('origin')
    if origin and origin.strip().lower() not in ('http://tauri.localhost', 'https://tauri.localhost', 'tauri://localhost'):
        handler._send_json(403, {'error': {'code': 'FORBIDDEN', 'message': 'WebSocket local sin Origin.'}})
        return
    accept = _accept_value(headers['sec-websocket-key'])
    response = ('HTTP/1.1 101 Switching Protocols\r\n'
                'Upgrade: websocket\r\n'
                'Connection: Upgrade\r\n'
                f'Sec-WebSocket-Accept: {accept}\r\n'
                'Cache-Control: no-store\r\n\r\n').encode('ascii')
    wfile = handler.wfile
    send_lock = threading.Lock()
    closed = threading.Event()

    def send_frame(opcode: int, payload: bytes = b'') -> None:
        if closed.is_set():
            return
        with send_lock:
            try:
                wfile.write(_frame(opcode, payload))
                wfile.flush()
            except (OSError, ValueError):
                closed.set()

    def sender(event: dict[str, Any]) -> None:
        try:
            encoded = json.dumps(event, ensure_ascii=False, allow_nan=False).encode('utf-8')
        except (ValueError, TypeError):
            encoded = json.dumps({'type': 'event.error', 'message': 'Evento no serializable'}).encode('utf-8')
        if len(encoded) > MAX_MESSAGE:
            encoded = json.dumps({'type': 'event.truncated', 'event_type': event.get('type'),
                                  'bytes': len(encoded)}).encode('utf-8')
        send_frame(0x1, encoded)

    try:
        wfile.write(response)
        wfile.flush()
        handler.close_connection = True
        # Blocking exact reads keep frame boundaries intact. A timed-out
        # buffered reader corrupts the stream; peer close ends the loop via EOF.
        handler.connection.settimeout(None)
        try:
            live.attach_socket(session_id, sender)
        except ValueError:
            send_frame(0x8, struct.pack('!H', 1008))
            return
        while not closed.is_set():
            try:
                opcode, payload = _read_message(handler.rfile)
            except WSClosed:
                break
            except (ValueError, OSError, struct.error) as exc:
                try:
                    send_frame(0x8, struct.pack('!H', 1002) + str(exc)[:80].encode('utf-8'))
                except Exception:
                    pass
                break
            if opcode == 0x8:  # close
                try:
                    send_frame(0x8, payload[:2])
                except Exception:
                    pass
                break
            if opcode == 0x9:  # ping
                send_frame(0xA, payload[:125])
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x2:
                if len(payload) > MAX_MESSAGE:
                    send_frame(0x8, struct.pack('!H', 1009))
                    break
                try:
                    live.handle_audio(session_id, payload)
                except ValueError as exc:
                    sender({'type': 'error', 'code': 'AUDIO_ERROR', 'message': str(exc)[:240]})
                except Exception:
                    sender({'type': 'error', 'code': 'AUDIO_FAILURE', 'message': 'No se pudo procesar el audio.'})
                continue
            if opcode == 0x1:
                if len(payload) > MAX_MESSAGE:
                    send_frame(0x8, struct.pack('!H', 1009))
                    break
                try:
                    message = json.loads(payload.decode('utf-8'))
                    if not isinstance(message, dict):
                        raise ValueError('El mensaje debe ser un objeto JSON.')
                    result = live.handle_control(session_id, message)
                    if message.get('type') == 'session.stop':
                        break
                    if isinstance(result, dict) and result.get('stopped') is True:
                        break
                except ValueError as exc:
                    sender({'type': 'error', 'code': 'CONTROL_ERROR', 'message': str(exc)[:240]})
                except Exception:
                    sender({'type': 'error', 'code': 'CONTROL_FAILURE', 'message': 'No se pudo procesar el control.'})
        try:
            session = live.session(session_id)
            live._persist_session(session)
        except Exception:
            pass
    except (OSError, ValueError, WSClosed):
        pass
    finally:
        closed.set()
        try:
            live.detach_socket(session_id, sender)
        except Exception:
            pass
