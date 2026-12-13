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


def resources(fd, *, cursor=False):
    # Prefer legacy overlays. The optional atomic client also sees the
    # primary plane, so positively identify both plane types on that path.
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
    primary_z = []
    cursor_z = {}
    for plane in ids[:count]:
        if plane not in allowed:
            raise PermissionError("Incomplete DRM plane access")
        data, formats = plane_info(fd, plane)
        if cursor:
            props = properties(fd, plane)
            kind = props["type"][1]
            if kind == 1 and data[1] == crtc and data[2]:
                primary_z.append(props["zpos"][1])
            if kind != 2 or props["alpha"][1] != 65535:
                continue
            cursor_z[plane] = props["zpos"][1]
        if not data[1] and not data[2] and data[3] & (1 << index) and XR24 in formats:
            free.append(plane)
    if cursor:
        if len(primary_z) != 1:
            raise ValueError("No unique active primary plane")
        free = [plane for plane in free if cursor_z[plane] > primary_z[0]]
    return crtc, free


def plane_info(fd, plane):
    formats = array.array("I", [0] * 256)
    data = drm(fd, 0xB6, "6IQ", plane, 0, 0, 0, 0, len(formats), formats.buffer_info()[0])
    if data[5] > len(formats):
        raise ValueError("Unexpected format count")
    return data, formats[: data[5]]


def atomic_client(fd):
    # DRM_CLIENT_CAP_ATOMIC exposes universal planes on this descriptor only.
    fcntl.ioctl(fd, 0x4010640D, struct.pack("<QQ", 3, 1))


def properties(fd, plane):
    ids = array.array("I", [0] * 128)
    values = array.array("Q", [0] * len(ids))
    count = drm(
        fd,
        0xB9,
        "QQIII4x",
        ids.buffer_info()[0],
        values.buffer_info()[0],
        len(ids),
        plane,
        0xEEEEEEEE,
    )[2]
    if not 0 < count <= len(ids):
        raise ValueError("Invalid plane properties")
    result = {}
    for prop, value in zip(ids[:count], values):
        info = drm(fd, 0xAA, "QQII32sII", 0, 0, prop, 0, b"", 0, 0)
        name = info[4].split(b"\0", 1)[0].decode("ascii")
        if name in result:
            raise ValueError("Duplicate plane property")
        result[name] = (prop, value)
    return result


def atomic_plane(fd, plane, crtc, fb, *, test_only):
    props = properties(fd, plane)
    if (
        props["type"][1] != 2
        or props["FB_ID"][1]
        or props["CRTC_ID"][1]
        or props["alpha"][1] != 65535
    ):
        raise ValueError("Cursor unavailable")
    target = dict(
        FB_ID=fb,
        CRTC_ID=crtc,
        CRTC_X=0,
        CRTC_Y=0,
        CRTC_W=W,
        CRTC_H=H,
        SRC_X=0,
        SRC_Y=0,
        SRC_W=W << 16,
        SRC_H=H << 16,
    )
    arrays = (
        array.array("I", [plane]),
        array.array("I", [len(target)]),
        array.array("I", [props[key][0] for key in target]),
        array.array("Q", target.values()),
    )
    # Never allow a modeset. TEST_ONLY validates the actual private buffer.
    drm(fd, 0xBC, "II6Q", 0x100 if test_only else 0, 1, *(a.buffer_info()[0] for a in arrays), 0, 0)


def probe():
    with open(card(), "rb", buffering=0) as device:
        fd = device.fileno()
        crtc, planes = resources(fd)
        if planes:
            return crtc, planes, "overlay"
        atomic_client(fd)
        crtc, candidates = resources(fd, cursor=True)
    if len(candidates) != 1:
        raise ValueError("No unique compatible cursor")
    # Close the discovery descriptor before opening the private test buffer.
    layer = Overlay(candidates[0])
    try:
        layer.prepare()
        if not layer.cursor or layer.crtc != crtc:
            raise ValueError("Display changed during probe")
        return crtc, candidates, "cursor TEST_ONLY"
    finally:
        layer.close()


class Overlay:
    def __init__(self, plane):
        self.plane = plane
        self.cursor = False
        self.fd = self.buffer = self.fb = None

    def prepare(self):
        self.fd = os.open(card(), os.O_RDWR | os.O_CLOEXEC)
        self.crtc, free = resources(self.fd)
        self.cursor = not free
        if self.cursor:
            atomic_client(self.fd)
            self.crtc, free = resources(self.fd, cursor=True)
            if len(free) != 1:
                raise ValueError("No unique compatible cursor")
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
        if self.cursor:
            atomic_plane(self.fd, self.plane, self.crtc, self.fb, test_only=True)

    def paint(self, pixels):
        if len(pixels) != W * H * 4:
            raise ValueError("Invalid frame")
        for y in range(H):
            start = y * self.pitch
            self.buffer[start : start + W * 4] = pixels[y * W * 4 : (y + 1) * W * 4]

    def show(self, pixels):
        self.paint(pixels)
        crtc, free = resources(self.fd, cursor=self.cursor)
        if crtc != self.crtc or self.plane not in free:
            raise ValueError("Display changed")
        if self.cursor:
            if len(free) != 1:
                raise ValueError("Ambiguous cursor topology")
            atomic_plane(self.fd, self.plane, self.crtc, self.fb, test_only=False)
            self.check()
            return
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
