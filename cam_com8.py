"""MechDog ESP32-S3 비전 카메라 USB 수신 모듈

카메라 펌웨어(firmware/PPECam)의 USB 시리얼 명령:
  'H' → "BAUD 2000000" 응답 후 2Mbps 로 전환
  'S' → "FRAME w h len\n" + RGB565(big-endian) len 바이트 + "\nEND\n"
  'D' → "RESULT ..." (고속 모드 여부 확인용)
  'W' reg mask val → 센서 레지스터 쓰기 ("REG ..."),  'G' reg → 읽기 ("REGV r v")
  GC2145 는 0xFE 로 페이지 선택:  P1 0x13 = 자동노출 목표 밝기(기본 64),  P2 0xD1/0xD2 = 채도(기본 48)
"""
import threading
import time

import numpy as np
import serial

FAST = 2_000_000
SLOW = 115_200


class Com8Camera:
    def __init__(self, port="COM8"):
        self.port = port
        self.ser = None
        self._lock = threading.Lock()
        self._frame = None      # 최신 RGB (H, W, 3) uint8
        self._count = 0
        self.fps = 0.0
        self.error = ""
        self._stop = False
        self.regs = {}          # {(page, reg): val}  연결될 때마다 다시 적용
        self._pending = False
        self._th = threading.Thread(target=self._loop, daemon=True)
        self._th.start()

    # ---------- 연결 ----------
    def _open(self):
        s = serial.Serial()
        s.port, s.timeout = self.port, 0.3
        s.dtr = s.rts = False            # 열 때 ESP32 리셋 방지
        # 이미 2Mbps 모드인지 먼저 확인
        s.baudrate = FAST
        s.open()
        time.sleep(0.2)
        s.reset_input_buffer()
        s.write(b"D")
        if b"RESULT" in s.read(400):
            s.reset_input_buffer()
            return s
        # 아니면 115200 에서 H 로 전환
        s.baudrate = SLOW
        time.sleep(0.3)
        s.reset_input_buffer()
        s.write(b"H")
        buf, t = b"", time.time() + 2
        while b"BAUD" not in buf and time.time() < t:
            buf += s.read(64)
        if b"BAUD" not in buf:
            s.close()
            raise RuntimeError("카메라가 'H' 명령에 응답 없음")
        time.sleep(0.05)
        s.baudrate = FAST
        s.reset_input_buffer()
        return s

    # ---------- 센서 레지스터 ----------
    def set_reg(self, page, reg, val):
        """다음 화면 받기 전에 적용 (스레드 안전)"""
        with self._lock:
            self.regs[(page, reg)] = int(val) & 0xFF
            self._pending = True

    def _write_regs(self, s):
        with self._lock:
            regs, self._pending = dict(self.regs), False
        for (page, reg), val in regs.items():
            for cmd in (bytes([0x57, 0xFE, 0xFF, page]), bytes([0x57, reg, 0xFF, val])):
                s.reset_input_buffer()
                s.write(cmd)
                buf, t = b"", time.time() + 0.5
                while b"\n" not in buf and time.time() < t:
                    buf += s.read(32)
        s.write(bytes([0x57, 0xFE, 0xFF, 0]))
        time.sleep(0.05)
        s.reset_input_buffer()

    # ---------- 한 장 받기 ----------
    def _grab(self, s):
        s.write(b"S")
        buf, deadline = b"", time.time() + 1.5
        while time.time() < deadline:
            buf += s.read(64)
            i = buf.find(b"FRAME")
            if i >= 0 and b"\n" in buf[i:]:
                break
        else:
            return None
        j = buf.index(b"\n", i)
        try:
            _, w, h, n = buf[i:j].split()
            w, h, n = int(w), int(h), int(n)
        except ValueError:
            s.reset_input_buffer()
            return None
        data = bytearray(buf[j + 1:])
        deadline = time.time() + 1.0
        while len(data) < n and time.time() < deadline:
            data += s.read(n - len(data))
        if len(data) < n:
            s.reset_input_buffer()
            return None
        s.read(5)  # "\nEND\n"
        v = np.frombuffer(bytes(data[:n]), dtype=">u2").reshape(h, w)
        r = ((v >> 11) & 0x1F).astype(np.uint16) * 255 // 31
        g = ((v >> 5) & 0x3F).astype(np.uint16) * 255 // 63
        b = (v & 0x1F).astype(np.uint16) * 255 // 31
        return np.dstack([r, g, b]).astype(np.uint8)

    # ---------- 배경 스레드 ----------
    def _loop(self):
        t0, k = time.time(), 0
        while not self._stop:
            try:
                if self.ser is None:
                    self.ser = self._open()
                    self.error = ""
                    self._pending = bool(self.regs)
                if self._pending:
                    self._write_regs(self.ser)
                img = self._grab(self.ser)
                if img is None:
                    continue
                with self._lock:
                    self._frame, self._count = img, self._count + 1
                k += 1
                if time.time() - t0 >= 1.0:
                    self.fps, t0, k = k / (time.time() - t0), time.time(), 0
            except Exception as e:  # 케이블 빠짐 등 → 재연결
                self.error = str(e)
                try:
                    self.ser and self.ser.close()
                except Exception:
                    pass
                self.ser = None
                time.sleep(1.0)

    def read(self):
        """(RGB 이미지 또는 None, 프레임 번호)"""
        with self._lock:
            return (None if self._frame is None else self._frame.copy()), self._count

    def close(self):
        self._stop = True
        self._th.join(timeout=2)
        if self.ser:
            self.ser.close()
