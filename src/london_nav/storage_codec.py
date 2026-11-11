"""Versioned, lossless encoding for large Firestore JSON payloads."""
import base64
import json
import zlib

FORMAT = 'london-access:zlib-json:v1'
MAX_PAYLOAD_BYTES = 1024 * 1024


def encode_payload(value, *, compress=True):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
    if len(raw) > MAX_PAYLOAD_BYTES:
        raise ValueError('Document payload exceeds size limit')
    if compress and len(raw) >= 2048:
        encoded = json.dumps({'format': FORMAT,
            'data': base64.b64encode(zlib.compress(raw, level=5)).decode('ascii')}, separators=(',', ':'))
        if len(encoded) < len(raw) * 0.9:
            return encoded
    return raw.decode()


def decode_payload(payload):
    if len(payload.encode()) > MAX_PAYLOAD_BYTES:
        raise ValueError('Document payload exceeds size limit')
    value = json.loads(payload)
    if not isinstance(value, dict) or not str(value.get('format', '')).startswith('london-access:zlib-json:'):
        return value
    if value.get('format') != FORMAT or not isinstance(value.get('data'), str):
        raise ValueError('Unsupported document payload encoding')
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(base64.b64decode(value['data'], validate=True), MAX_PAYLOAD_BYTES + 1)
        if len(raw) > MAX_PAYLOAD_BYTES or not decoder.eof or decoder.unused_data:
            raise ValueError('Invalid compressed document payload')
        return json.loads(raw)
    except (ValueError, zlib.error) as exc:
        raise ValueError('Invalid compressed document payload') from exc
