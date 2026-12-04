import os
import time
import uuid


def uuid7() -> uuid.UUID:
    """UUID v7 (RFC 9562): timestamp en ms + aleatorio. Ordenable, sirve de cursor."""
    ms = time.time_ns() // 1_000_000
    rnd = int.from_bytes(os.urandom(10), "big")
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76
    value |= ((rnd >> 68) & 0xFFF) << 64
    value |= 0b10 << 62
    value |= rnd & ((1 << 62) - 1)
    return uuid.UUID(int=value)
