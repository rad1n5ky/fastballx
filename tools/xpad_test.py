"""A temporary virtual Xbox 360 pad that plays a list of inputs, to test the port's controller support.

It talks to the ViGEm bus driver (Nefarius; remote desktops such as Parsec install it) directly. The pad is
gone when the script ends, however it ends. Rumble the game sends to it is printed.

Usage: py -3 -I tools/xpad_test.py [--wait-log FILE TEXT] STEP ...
  STEP      seconds:input[+input...][:hold seconds], times counted from the start (or from TEXT in FILE)
            inputs: up down left right start back ls rs lb rb guide a b x y, lt=0..255 rt=0..255,
                    lx= ly= rx= ry= -32768..32767
  Example:  2:a 4:down 6:lx=32767:0.5 8:back
"""

import ctypes
import sys
import threading
import time
from ctypes import wintypes

BUTTONS = {"up": 0x1, "down": 0x2, "left": 0x4, "right": 0x8, "start": 0x10, "back": 0x20, "ls": 0x40, "rs": 0x80,
           "lb": 0x100, "rb": 0x200, "guide": 0x400, "a": 0x1000, "b": 0x2000, "x": 0x4000, "y": 0x8000}
AXES = {"lt": 0, "rt": 1, "lx": 2, "ly": 3, "rx": 4, "ry": 5}
SERIAL = 57

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
cfgmgr32 = ctypes.WinDLL("cfgmgr32")
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]


class Guid(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


class Overlapped(ctypes.Structure):
    _fields_ = [("internal", ctypes.c_void_p), ("internal_high", ctypes.c_void_p), ("offset", ctypes.c_uint64),
                ("event", wintypes.HANDLE)]


class PlugIn(ctypes.Structure):
    _fields_ = [("size", wintypes.ULONG), ("serial", wintypes.ULONG), ("kind", wintypes.ULONG),
                ("vendor", wintypes.USHORT), ("product", wintypes.USHORT)]


class Unplug(ctypes.Structure):
    _fields_ = [("size", wintypes.ULONG), ("serial", wintypes.ULONG)]


class Version(ctypes.Structure):
    _fields_ = [("size", wintypes.ULONG), ("version", wintypes.ULONG)]


class Report(ctypes.Structure):
    _fields_ = [("size", wintypes.ULONG), ("serial", wintypes.ULONG), ("buttons", wintypes.WORD),
                ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte), ("lx", ctypes.c_short), ("ly", ctypes.c_short),
                ("rx", ctypes.c_short), ("ry", ctypes.c_short)]


class Notification(ctypes.Structure):
    _fields_ = [("size", wintypes.ULONG), ("serial", wintypes.ULONG), ("large", ctypes.c_ubyte),
                ("small", ctypes.c_ubyte), ("led", ctypes.c_ubyte)]


def code(function, access):
    return (0x2A << 16) | (access << 14) | ((0x801 + function) << 2)


PLUG_IN, UNPLUG, CHECK_VERSION = code(0, 2), code(1, 2), code(2, 2)
NOTIFICATION, SUBMIT = code(0x200, 3), code(0x201, 2)


def control(device, request, data):
    """DeviceIoControl on an overlapped handle, waiting for its end; data is both input and output."""
    overlapped = Overlapped(event=kernel32.CreateEventW(None, True, False, None))
    done = wintypes.DWORD()
    ok = kernel32.DeviceIoControl(wintypes.HANDLE(device), request, ctypes.byref(data), ctypes.sizeof(data),
                                  ctypes.byref(data), ctypes.sizeof(data), ctypes.byref(done), ctypes.byref(overlapped))
    if not ok and ctypes.get_last_error() == 997:  # ERROR_IO_PENDING
        ok = kernel32.GetOverlappedResult(wintypes.HANDLE(device), ctypes.byref(overlapped), ctypes.byref(done), True)
    error = 0 if ok else ctypes.get_last_error()
    kernel32.CloseHandle(wintypes.HANDLE(overlapped.event))
    return error


def open_bus():
    guid = Guid(0x96E42B22, 0xF5E9, 0x42F8, (ctypes.c_ubyte * 8)(0xB0, 0x43, 0xED, 0x0F, 0x93, 0x2F, 0x01, 0x4F))
    length = wintypes.ULONG()
    cfgmgr32.CM_Get_Device_Interface_List_SizeW(ctypes.byref(length), ctypes.byref(guid), None, 0)
    if length.value <= 1:
        sys.exit("no ViGEm bus driver on this PC")
    names = ctypes.create_unicode_buffer(length.value)
    cfgmgr32.CM_Get_Device_Interface_ListW(ctypes.byref(guid), None, names, length, 0)
    device = kernel32.CreateFileW(names.value, 0xC0000000, 3, None, 3, 0x40000000, None)
    if device in (None, wintypes.HANDLE(-1).value):
        sys.exit(f"cannot open the ViGEm bus: error {ctypes.get_last_error()}")
    error = control(device, CHECK_VERSION, Version(8, 1))
    if error:
        sys.exit(f"the ViGEm bus speaks another version: error {error}")
    return device


def parse(step):
    parts = step.split(":")
    if len(parts) not in (2, 3):
        sys.exit(f"bad step {step!r}")
    values = {"buttons": 0}
    for name in parts[1].split("+"):
        key, _, value = name.partition("=")
        if key in BUTTONS and not value:
            values["buttons"] |= BUTTONS[key]
        elif key in AXES and value:
            values[key] = int(value)
        else:
            sys.exit(f"bad input {name!r} in {step!r}")
    return float(parts[0]), values, float(parts[2]) if len(parts) == 3 else 0.12, parts[1]


def wait_for(path, text):
    print(f"waiting for {text!r} in {path}", flush=True)
    while True:
        try:
            with open(path, "rb") as log:
                if text.encode() in log.read():
                    return
        except OSError:
            pass
        time.sleep(0.5)


def main():
    arguments = sys.argv[1:]
    log = None
    if arguments[:1] == ["--wait-log"]:
        log, arguments = arguments[1:3], arguments[3:]
    steps = sorted(map(parse, arguments), key=lambda step: step[0])
    if not steps:
        sys.exit(__doc__)
    device = open_bus()
    error = control(device, PLUG_IN, PlugIn(16, SERIAL, 0, 0x045E, 0x028E))
    if error:
        sys.exit(f"the pad was not plugged in: error {error}")
    print("virtual Xbox 360 pad plugged in", flush=True)
    start = [time.monotonic()]

    def rumble():
        while True:
            note = Notification(ctypes.sizeof(Notification), SERIAL)
            if control(device, NOTIFICATION, note):
                return
            print(f"{time.monotonic() - start[0]:7.2f} s  rumble large {note.large} small {note.small}", flush=True)

    threading.Thread(target=rumble, daemon=True).start()
    try:
        time.sleep(2)
        control(device, SUBMIT, Report(20, SERIAL))
        if log:
            wait_for(*log)
        start[0] = time.monotonic()
        for at, values, hold, name in steps:
            time.sleep(max(0.0, start[0] + at - time.monotonic()))
            error = control(device, SUBMIT, Report(20, SERIAL, **values))
            print(f"{time.monotonic() - start[0]:7.2f} s  {name}" + (f" FAILED: error {error}" if error else ""),
                  flush=True)
            time.sleep(hold)
            control(device, SUBMIT, Report(20, SERIAL))
        time.sleep(2)
    finally:
        control(device, UNPLUG, Unplug(8, SERIAL))
        kernel32.CloseHandle(wintypes.HANDLE(device))
        print("pad unplugged", flush=True)


if __name__ == "__main__":
    main()
