"""Dźwięk odtwarzany w systemie, z WASAPI w trybie loopback."""
import ctypes
import time
from array import array
from ctypes import HRESULT, POINTER, byref, c_void_p, wintypes

from glowdeck.effects import Beat
from glowdeck.platforms.windows.win32 import GUID

ENUMERATOR_CLASS = "bcde0395-e52f-467c-8e3d-c4579291692e"
ENUMERATOR = "a95664d2-9614-4f35-a746-de8db63617e6"
CLIENT = "1cb9ad4c-dbfa-4c32-b178-c2f568a703b2"
CAPTURE = "c8adbd64-e71e-48a0-a4de-185c395cd317"
LOOPBACK, SILENT = 0x20000, 0x2
PCM, FLOAT, EXTENSIBLE = 1, 3, 0xFFFE

ole32 = ctypes.WinDLL("ole32")
ole32.CoCreateInstance.restype = HRESULT
ole32.CoCreateInstance.argtypes = (c_void_p, c_void_p, wintypes.DWORD, c_void_p, c_void_p)
ole32.CoTaskMemFree.argtypes = (c_void_p,)


class WaveFormat(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", wintypes.WORD), ("channels", wintypes.WORD), ("rate", wintypes.DWORD),
                ("bytes_per_second", wintypes.DWORD), ("block", wintypes.WORD), ("bits", wintypes.WORD),
                ("extra", wintypes.WORD), ("valid_bits", wintypes.WORD), ("mask", wintypes.DWORD),
                ("subformat", wintypes.DWORD)]


def call(interface, index, *arguments):
    """Call a COM method by its place in the interface. Errors become OSError."""
    table = ctypes.cast(interface, POINTER(POINTER(c_void_p)))[0]
    types = [type(argument) if isinstance(argument, ctypes._SimpleCData) else c_void_p
             for argument in arguments]
    return ctypes.WINFUNCTYPE(HRESULT, c_void_p, *types)(table[index])(interface, *arguments)


def release(interface):
    if interface:
        table = ctypes.cast(interface, POINTER(POINTER(c_void_p)))[0]
        ctypes.WINFUNCTYPE(wintypes.ULONG, c_void_p)(table[2])(interface)


class Resampler:
    """Any PCM or float format to mono, signed 16-bit, at the rate used by Beat."""
    def __init__(self, tag, channels, rate, bits):
        kinds = {(FLOAT, 32): ("f", 32767), (PCM, 16): ("h", 1), (PCM, 32): ("i", 1 / 65536)}
        if (tag, bits) not in kinds or not channels or rate < Beat.RATE:
            raise OSError("Nieobsługiwany format dźwięku karty.")
        self.code, self.gain = kinds[tag, bits]
        self.channels = channels
        self.step = rate / Beat.RATE  # input frames for each output sample
        self.rest = array(self.code)

    def convert(self, data):
        samples = self.rest + array(self.code, data)
        count = int(len(samples) // self.channels / self.step)
        edges = [int(i * self.step) * self.channels for i in range(count + 1)]
        self.rest = samples[edges[-1]:]
        # Averaging whole groups mixes the channels and removes most of the treble.
        return array("h", (max(-32768, min(32767, int(sum(samples[a:b]) / (b - a) * self.gain)))
                           for a, b in zip(edges, edges[1:], strict=False))).tobytes()


class SystemAudio:
    CHECK = 2  # seconds between checks for a new default output

    def __init__(self):
        # Called and used on the animation thread only.
        ole32.CoInitializeEx(None, 0)
        self.enumerator = self.client = self.capture = None
        try:
            self.enumerator = c_void_p()
            identifier, interface = GUID(ENUMERATOR_CLASS), GUID(ENUMERATOR)
            ole32.CoCreateInstance(byref(identifier), None, 23, byref(interface), byref(self.enumerator))
            self.open()
        except Exception:
            self.close()
            raise

    def output(self):
        """The default output and its identifier."""
        device, name = c_void_p(), c_void_p()
        call(self.enumerator, 4, ctypes.c_int(0), ctypes.c_int(1), byref(device))  # GetDefaultAudioEndpoint
        try:
            call(device, 5, byref(name))  # GetId
            identifier = ctypes.wstring_at(name.value)
            ole32.CoTaskMemFree(name)
        except Exception:
            release(device)
            raise
        return device, identifier

    def open(self):
        device, self.identifier = self.output()
        self.next_check = time.monotonic() + self.CHECK
        wave = POINTER(WaveFormat)()
        try:
            self.client = c_void_p()
            interface = GUID(CLIENT)
            call(device, 3, byref(interface), wintypes.DWORD(23), None, byref(self.client))  # Activate
            call(self.client, 8, byref(wave))  # GetMixFormat
            sound = wave.contents
            tag = sound.subformat if sound.tag == EXTENSIBLE else sound.tag
            self.block = sound.block
            self.resampler = Resampler(tag, sound.channels, sound.rate, sound.bits)
            # Shared mode with a buffer of 200 ms, in units of 100 ns.
            call(self.client, 3, ctypes.c_int(0), wintypes.DWORD(LOOPBACK), ctypes.c_longlong(2_000_000),
                 ctypes.c_longlong(0), wave, None)
            self.capture = c_void_p()
            interface = GUID(CAPTURE)
            call(self.client, 14, byref(interface), byref(self.capture))  # GetService
            call(self.client, 10)  # Start
        finally:
            ole32.CoTaskMemFree(wave)
            release(device)

    def close_stream(self):
        if self.capture and self.client:
            try:
                call(self.client, 11)  # Stop
            except OSError:
                pass  # the device is gone
        for interface in (self.capture, self.client):
            release(interface)
        self.capture = self.client = None

    def follow_output(self):
        device, identifier = self.output()
        release(device)
        if identifier != self.identifier:
            self.close_stream()
            self.open()

    def read(self):
        if time.monotonic() >= self.next_check:
            self.next_check = time.monotonic() + self.CHECK
            self.follow_output()
        sound = b""
        frames = wintypes.UINT()
        while True:
            call(self.capture, 5, byref(frames))  # GetNextPacketSize
            if not frames.value:
                return self.resampler.convert(sound)
            data, flags = c_void_p(), wintypes.DWORD()
            call(self.capture, 3, byref(data), byref(frames), byref(flags), None, None)  # GetBuffer
            size = frames.value * self.block
            sound += bytes(size) if flags.value & SILENT else ctypes.string_at(data.value, size)
            call(self.capture, 4, wintypes.UINT(frames.value))  # ReleaseBuffer

    def close(self):
        self.close_stream()
        release(self.enumerator)
        self.enumerator = None
        ole32.CoUninitialize()
