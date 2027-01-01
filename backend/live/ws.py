"""Minimal RFC 6455 server transport for the loopback LIVE WebSocket.

Runs on the existing authenticated ThreadingHTTPServer after a one-time ticket
issued by /axx-api/live/session/start.  No external dependency is required and
raw audio frames never pass through the JSON chat HTTP endpoint.
"""
from __future__ import annotations

import base64
import hashlib
import json
import queue
import socket
import struct
import threading
import time
from typing import Any

from .service import MAX_TEXT

WS_GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
MAX_MESSAGE = 64000          # one 20 ms frame is < 1 KB; 64 KB leaves room for control
MAX_FRAGMENTED = 256000
MAX_PENDING_CONTROLS = 8
MAX_PENDING_FRAMES = 32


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


def _read_message(rfile, state: dict[str, Any] | None = None) -> tuple[int, bytes]:
    """Read one frame, returning control frames immediately (RFC 6455 5.4).

    A control frame may arrive between the fragments of a data message, so the
    caller passes ``state`` to keep fragments, the first opcode and the size
    accounting across calls. A fresh state bounds every new message again.
    """
    if state is None:
        state = {}
    fragments: list[bytes] = state.setdefault('fragments', [])
    first_opcode: int | None = state.setdefault('first_opcode', None)
    total: int = state.setdefault('total', 0)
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
        total += length
        state['total'] = total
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
            first_opcode = state['first_opcode'] = opcode
        elif opcode == 0x0:
            if first_opcode is None:
                raise ValueError('unexpected_continuation')
        else:
            raise ValueError('unsupported_websocket_opcode')
        fragments.append(bytes(payload))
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
    closed = threading.Event()
    close_written = threading.Event()
    controls: queue.Queue[tuple[dict[str, Any], int]] = queue.Queue(MAX_PENDING_CONTROLS)
    outbound: queue.Queue[tuple[int, bytes]] = queue.Queue(MAX_PENDING_FRAMES)

    def close_transport() -> None:
        if closed.is_set():
            return
        closed.set()
        try:
            handler.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            live.detach_socket(session_id, sender)
        except Exception:
            pass

    def send_frame(opcode: int, payload: bytes = b'') -> None:
        if closed.is_set():
            return
        try:
            outbound.put_nowait((opcode, payload))
        except queue.Full:
            # Never drop a receipt or block a service lock behind a slow peer.
            # Closing invalidates queued controls and fences the socket owner.
            close_transport()

    def write_frames() -> None:
        while not closed.is_set():
            try:
                opcode, payload = outbound.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                if closed.is_set():
                    continue
                wfile.write(_frame(opcode, payload))
                wfile.flush()
                if opcode == 0x8:
                    close_written.set()
            except (OSError, ValueError):
                close_transport()
            finally:
                outbound.task_done()

    def send_close(payload: bytes) -> None:
        send_frame(0x8, payload)
        # Permit a bounded graceful flush on normal shutdown. A stalled writer
        # is released by socket.shutdown in finally rather than a read timeout.
        close_written.wait(0.1)

    def sender(event: dict[str, Any]) -> None:
        if event.get('type') == 'socket.attached':
            event = {**event, 'turn_ack': True}
        try:
            encoded = json.dumps(event, ensure_ascii=False, allow_nan=False).encode('utf-8')
        except (ValueError, TypeError):
            encoded = json.dumps({'type': 'event.error', 'message': 'Evento no serializable'}).encode('utf-8')
        if len(encoded) > MAX_MESSAGE:
            encoded = json.dumps({'type': 'event.truncated', 'event_type': event.get('type'),
                                  'bytes': len(encoded)}).encode('utf-8')
        send_frame(0x1, encoded)

    def acknowledge_turn(turn_id: int | None, accepted: bool) -> None:
        # Transport admission only. Host effects still require action receipts.
        if turn_id is not None:
            sender({'type': 'turn.ack', 'live_session_id': session_id,
                    'client_turn_id': turn_id, 'accepted': accepted})

    def dispatch_controls() -> None:
        # Only controls that can wait for CommandService use this serial queue.
        # The reader remains available for audio, ping, pause, cancellation and
        # Stop. The session generation and close event are checked under the
        # service lock immediately before a queued turn can begin.
        while not closed.is_set():
            try:
                message, generation = controls.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                if not closed.is_set():
                    live.handle_control(session_id, message, _expected_generation=generation,
                                        _cancelled=closed)
            except ValueError as exc:
                sender({'type': 'error', 'code': 'CONTROL_ERROR', 'message': str(exc)[:240]})
            except Exception:
                sender({'type': 'error', 'code': 'CONTROL_FAILURE',
                        'message': 'No se pudo procesar el control.'})
            finally:
                controls.task_done()

    try:
        wfile.write(response)
        wfile.flush()
        handler.close_connection = True
        # Blocking exact reads keep frame boundaries intact. A timed-out
        # buffered reader corrupts the stream; peer close ends the loop via EOF.
        handler.connection.settimeout(None)
        writer = threading.Thread(target=write_frames, name='axx-live-writer', daemon=True)
        writer.start()
        try:
            live.attach_socket(session_id, sender)
        except ValueError:
            send_close(struct.pack('!H', 1008))
            return
        threading.Thread(target=dispatch_controls, name='axx-live-controls', daemon=True).start()
        framing: dict[str, Any] = {}
        while not closed.is_set():
            try:
                opcode, payload = _read_message(handler.rfile, framing)
            except WSClosed:
                break
            except (ValueError, OSError, struct.error) as exc:
                try:
                    send_close(struct.pack('!H', 1002) + str(exc)[:80].encode('utf-8'))
                except Exception:
                    pass
                break
            if opcode not in (0x8, 0x9, 0xA):
                # A completed data message starts a new bounded sequence.
                framing = {}
            if opcode == 0x8:  # close
                try:
                    send_close(payload[:2])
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
                    send_close(struct.pack('!H', 1009))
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
                    send_close(struct.pack('!H', 1009))
                    break
                try:
                    message = json.loads(payload.decode('utf-8'))
                    if not isinstance(message, dict):
                        raise ValueError('El mensaje debe ser un objeto JSON.')
                    if message.get('type') in ('turn.text', 'ask.answer', 'tool.fragment'):
                        turn_id = None
                        priority = None
                        if message['type'] == 'turn.text':
                            turn_id = message.get('client_turn_id')
                            if turn_id is not None and (type(turn_id) is not int or not 0 < turn_id < 2 ** 53):
                                raise ValueError('Identificador de turno no válido.')
                            text = message.get('text')
                            if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_TEXT:
                                acknowledge_turn(turn_id, False)
                                raise ValueError('Texto de turno inválido.')
                            priority = live.priority_text(text)
                        with live._lock:
                            session = live.session(session_id)
                            if session.sender is not sender:
                                break  # A newer socket owns the conversation.
                            generation = session.generation
                            if priority:
                                # Admit the fence before releasing the socket owner
                                # lock. Actual actions run on the guarded worker.
                                result = live.handle_control(session_id, message, _expected_generation=generation,
                                                             _cancelled=closed, _defer_orders=True)
                                acknowledge_turn(turn_id, result.get('ok') is True)
                                if session.generation != generation:
                                    # Only this reader enqueues controls, hence
                                    # every buffered item predates the fence.
                                    while True:
                                        try:
                                            controls.get_nowait()
                                        except queue.Empty:
                                            break
                                        controls.task_done()
                                continue
                        try:
                            controls.put_nowait((message, generation))
                            acknowledge_turn(turn_id, True)
                        except queue.Full:
                            acknowledge_turn(turn_id, False)
                            sender({'type': 'error', 'code': 'CONTROL_BUSY',
                                    'message': 'Hay demasiadas acciones pendientes. Espera o cancela la tarea.'})
                        continue
                    result = live.handle_control(session_id, message)
                    if message.get('type') == 'session.stop':
                        send_close(struct.pack('!H', 1000))
                        break
                    if isinstance(result, dict) and result.get('stopped') is True:
                        send_close(struct.pack('!H', 1000))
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
        close_transport()
        # Release pending payloads promptly. An already running command keeps its
        # own verified receipt and receives cancellation from detach_socket.
        while True:
            try:
                controls.get_nowait()
            except queue.Empty:
                break
            else:
                controls.task_done()
        while True:
            try:
                outbound.get_nowait()
            except queue.Empty:
                break
            else:
                outbound.task_done()
