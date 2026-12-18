"""Independent regression: a control frame interleaved inside a fragmented message."""
import io
import struct
import unittest

from backend.live import ws


def masked_frame(opcode, payload=b'', *, fin=True):
    mask = b'\x01\x02\x03\x04'
    body = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
    length = len(payload)
    head = bytes([(0x80 if fin else 0) | opcode])
    if length < 126:
        head += bytes([0x80 | length])
    elif length < 65536:
        head += bytes([0x80 | 126]) + struct.pack('!H', length)
    else:
        head += bytes([0x80 | 127]) + struct.pack('!Q', length)
    return head + mask + body


class FramingTests(unittest.TestCase):
    def test_ping_inside_fragmented_text_keeps_fragments(self):
        stream = io.BytesIO(masked_frame(0x1, b'{"type":"turn.', fin=False)
                            + masked_frame(0x9, b'keepalive')
                            + masked_frame(0x0, b'text"}', fin=True))
        state = {}
        self.assertEqual(ws._read_message(stream, state), (0x9, b'keepalive'))
        opcode, payload = ws._read_message(stream, state)
        self.assertEqual((opcode, payload), (0x1, b'{"type":"turn.text"}'))
        self.assertEqual(stream.read(), b'')

    def test_fragments_stay_bounded_across_control_frames(self):
        limit = ws.MAX_FRAGMENTED
        stream = io.BytesIO(masked_frame(0x2, b'a' * 100, fin=False)
                            + masked_frame(0xA)
                            + masked_frame(0x0, b'b' * (limit - 50)))
        state = {}
        self.assertEqual(ws._read_message(stream, state)[0], 0xA)
        with self.assertRaises(ValueError):
            ws._read_message(stream, state)

    def test_unfragmented_and_legacy_callers_are_unchanged(self):
        stream = io.BytesIO(masked_frame(0x2, b'\x00\x01'))
        self.assertEqual(ws._read_message(stream), (0x2, b'\x00\x01'))
        stream = io.BytesIO(masked_frame(0x0, b'x'))
        with self.assertRaises(ValueError):
            ws._read_message(stream, {})


if __name__ == '__main__':
    unittest.main()
