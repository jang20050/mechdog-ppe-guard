"""MechDog(COM7) 눈 LED 제어 — 보드 파일은 건드리지 않음

연결 시 보드에서 돌던 main.py 를 Ctrl-C 로 멈추고 raw REPL 로 setRGB 명령을 보냄.
close() 하면 보드를 소프트 리셋 → 원래 main.py 다시 실행.
"""
import threading
import time

import serial

GREEN = (0, 255, 0)
RED = (255, 0, 0)
ORANGE = (255, 120, 0)   # 판정 불가(사람 안 보임 등)
OFF = (0, 0, 0)


class MechDogLED:
    def __init__(self, port="COM7"):
        self.port = port
        self.s = None
        self.cur = None
        self.lock = threading.Lock()

    def connect(self):
        s = serial.Serial()
        s.port, s.baudrate, s.timeout = self.port, 115200, 0.2
        s.dtr = s.rts = False
        s.open()
        for _ in range(30):          # main.py 루프 중단
            s.write(b"\x03")
            time.sleep(0.05)
        time.sleep(0.2)
        s.read(100000)
        s.write(b"\x01")             # raw REPL
        time.sleep(0.3)
        if b"raw REPL" not in s.read(2000):
            s.close()
            raise RuntimeError("MechDog raw REPL 진입 실패")
        self.s = s
        self._exec("import Hiwonder_IIC\n_so=Hiwonder_IIC.I2CSonar(Hiwonder_IIC.IIC(1))\nprint('ok')")

    def _exec(self, code, wait=0.15):
        self.s.write(code.encode() + b"\x04")
        out, t = b"", time.time() + 2
        while time.time() < t:
            out += self.s.read(256)
            if out.count(b"\x04") >= 2:          # 출력 끝 + 에러 끝
                break
        return out

    def set(self, rgb):
        if rgb == self.cur:
            return
        with self.lock:
            if self.s is None:
                self.connect()
            out = self._exec("_so.setRGB(0,%d,%d,%d)" % rgb)
            if b"Error" in out or b"Traceback" in out:
                raise RuntimeError(out.decode(errors="replace"))
            self.cur = rgb

    def close(self, restore=True):
        if not self.s:
            return
        try:
            self.s.write(b"\x02")    # raw REPL 종료
            if restore:
                time.sleep(0.1)
                self.s.write(b"\x04")  # 소프트 리셋 → main.py 재실행
        finally:
            self.s.close()
            self.s = None


if __name__ == "__main__":
    d = MechDogLED()
    for name, c in (("GREEN", GREEN), ("RED", RED), ("ORANGE", ORANGE), ("GREEN", GREEN)):
        d.set(c)
        print(name)
        time.sleep(1.5)
    d.close(restore=False)
