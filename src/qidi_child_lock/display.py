"""Narrow Linux DRM/KMS backend for a previously qualified overlay plane."""

import array
import fcntl
import mmap
import os
import struct
from pathlib import Path

W, H = 480, 272
XR24 = int.from_bytes(b"XR24", "little")


def card():
    cards = [p for p in Path("/dev/dri").glob("card[0-9]*")]
    if len(cards) != 1:
        raise ValueError("Expected one KMS card")
    return cards[0]


def drm(fd, cmd, fmt, *values):
    # Linux arm64 UAPI, include trailing padding explicitly.
    layout = struct.Struct("<" + fmt)
    buf = bytearray(layout.pack(*values))
    fcntl.ioctl(fd, 0xC0006400 | (len(buf) << 16) | cmd, buf, True)
    return layout.unpack(buf)


def accessible_objects(fd):
    # MODE_GET_LEASE checks DRM_MASTER on this very file, like SETPLANE.
    # This query never requests master, leases objects or changes scanout.
    ids = array.array("I", [0] * 4096)
    count, _, _ = drm(fd, 0xC8, "IIQ", len(ids), 0, ids.buffer_info()[0])
    if not 0 < count <= len(ids):
        raise PermissionError("Cannot verify DRM object access")
    return set(ids[:count])


def resources(fd):
    # Legacy clients see only overlays. Never request universal planes.
    ids = array.array("I", [0] * 64)
    addr = ids.buffer_info()[0]
    res = drm(fd, 0xA0, "4Q8I", 0, addr, 0, 0, 0, 64, 0, 0, 0, 0, 0, 0)
    if not 1 <= res[5] <= 32:
        raise ValueError("Unexpected CRTC count")
    active = []
    for index, crtc in enumerate(ids[: res[5]]):
        info = drm(fd, 0xA1, "Q7I68s", 0, 0, crtc, 0, 0, 0, 0, 0, b"")
        if info[3] and info[7]:
            active.append((index, crtc, struct.unpack_from("<H8xH", info[8], 4)))
    if len(active) != 1 or active[0][2] != (W, H):
        raise ValueError("Expected one active 480x272 CRTC")
    index, crtc, _ = active[0]
    allowed = accessible_objects(fd)
    if crtc not in allowed:
        raise PermissionError("No DRM access to active CRTC")
    _, count = drm(fd, 0xB5, "QI4x", addr, 64)
    if count > 64:
        raise ValueError("Unexpected plane count")
    free = []
    for plane in ids[:count]:
        if plane not in allowed:
            continue
        data, formats = plane_info(fd, plane)
        if not data[1] and not data[2] and data[3] & (1 << index) and XR24 in formats:
            free.append(plane)
    return crtc, free


def plane_info(fd, plane):
    formats = array.array("I", [0] * 256)
    data = drm(fd, 0xB6, "6IQ", plane, 0, 0, 0, 0, len(formats), formats.buffer_info()[0])
    if data[5] > len(formats):
        raise ValueError("Unexpected format count")
    return data, formats[: data[5]]


class Overlay:
    def __init__(self, plane):
        self.plane = plane
        self.fd = self.buffer = self.fb = None

    def prepare(self):
        self.fd = os.open(card(), os.O_RDWR | os.O_CLOEXEC)
        self.crtc, free = resources(self.fd)
        if self.plane not in free:
            raise ValueError("Overlay unavailable")
        _, _, _, _, handle, pitch, size = drm(self.fd, 0xB2, "6IQ", H, W, 32, 0, 0, 0, 0)
        if not W * 4 <= pitch <= 8192 or not pitch * H <= size <= 4 * 1024 * 1024:
            raise ValueError("Invalid buffer")
        self.pitch = pitch
        offset = drm(self.fd, 0xB3, "IIQ", handle, 0, 0)[2]
        self.buffer = mmap.mmap(self.fd, size, offset=offset)
        self.fb = drm(
            self.fd,
            0xB8,
            "17I4x4Q",
            0,
            W,
            H,
            XR24,
            0,
            handle,
            0,
            0,
            0,
            pitch,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
        )[0]

    def paint(self, pixels):
        if len(pixels) != W * H * 4:
            raise ValueError("Invalid frame")
        for y in range(H):
            start = y * self.pitch
            self.buffer[start : start + W * 4] = pixels[y * W * 4 : (y + 1) * W * 4]

    def show(self, pixels):
        self.paint(pixels)
        crtc, free = resources(self.fd)
        if crtc != self.crtc or self.plane not in free:
            raise ValueError("Display changed")
        # src_h precedes src_w in drm_mode_set_plane.
        drm(
            self.fd,
            0xB7,
            "12I",
            self.plane,
            self.crtc,
            self.fb,
            0,
            0,
            0,
            W,
            H,
            0,
            0,
            H << 16,
            W << 16,
        )
        self.check()

    def check(self):
        if plane_info(self.fd, self.plane)[0][1:3] != (self.crtc, self.fb):
            raise OSError("Overlay lost")

    def close(self):
        if self.fd is None:
            return
        fd, self.fd = self.fd, None
        try:
            if self.fb:
                drm(fd, 0xAF, "I", self.fb)
        finally:
            try:
                if self.buffer is not None:
                    self.buffer.close()
            finally:
                self.fb = self.buffer = None
                os.close(fd)
