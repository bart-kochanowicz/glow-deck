"""Podświetlenie RAM przez pomocnika z uprawnieniami administratora.

Panel działa bez tych uprawnień. Pomocnika uruchamia zadanie Harmonogramu,
a panel przesyła mu przez potok nazwany same kolory. Adresy i operacje na
magistrali zna tylko pomocnik.
"""
import ctypes
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import winreg
from contextlib import closing, contextmanager
from ctypes import wintypes
from pathlib import Path
from xml.sax.saxutils import escape

from glowdeck.drivers import ene, msi
from glowdeck.platforms.windows import devices, smbios
from glowdeck.platforms.windows.win32 import (
    INVALID_HANDLE,
    WINDOW_CLASS,
    Handle,
    SecurityAttributes,
    check,
    kernel32,
    open_device,
)

TASK = "Glow Deck RAM"
KEY = r"SOFTWARE\Glow Deck"
PIPE = r"\\.\pipe\glow-deck-ram"
# System, administrators and the person at the computer. Not the network.
ACCESS = "D:P(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGW;;;IU)"
REQUEST = struct.Struct("<c4B")
REPLY = struct.Struct("<?B254s")  # success, number of modules, error text
HELLO, DIRECT, COLOR, APPLY, QUIT = b"H", b"D", b"C", b"A", b"Q"
START, ANSWER, IDLE = 20, 5, 60  # s
FAILURES = 3
BUSY = 231
BROKEN = (109, 232, 233)  # the other side has closed the pipe
CREATE_NO_WINDOW = 0x08000000

kernel32.CreateNamedPipeW.restype = wintypes.HANDLE
kernel32.CreateNamedPipeW.argtypes = (wintypes.LPCWSTR, *[wintypes.DWORD] * 6, ctypes.c_void_p)
kernel32.ConnectNamedPipe.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
kernel32.FlushFileBuffers.argtypes = kernel32.DisconnectNamedPipe.argtypes = (wintypes.HANDLE,)
kernel32.PeekNamedPipe.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                   ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
kernel32.GetNamedPipeServerProcessId.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
kernel32.ReadFile.argtypes = kernel32.WriteFile.argtypes = (
    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)


class Pipe(Handle):
    def read(self, size):
        data = b""
        while len(data) < size:
            part, count = ctypes.create_string_buffer(size - len(data)), wintypes.DWORD()
            check(kernel32.ReadFile(self.handle, part, len(part), ctypes.byref(count), None))
            data += part.raw[:count.value]
        return data

    def write(self, data):
        check(kernel32.WriteFile(self.handle, data, len(data), ctypes.byref(wintypes.DWORD()), None))

    def wait(self, size, seconds):
        count, deadline = wintypes.DWORD(), time.monotonic() + seconds
        while count.value < size:
            check(kernel32.PeekNamedPipe(self.handle, None, 0, None, ctypes.byref(count), None))
            if time.monotonic() > deadline:
                raise TimeoutError("Pomocnik RAM nie odpowiada")
            time.sleep(.001)


# --- helper ---------------------------------------------------------------

class Session:
    """Work for one connected panel."""
    def __init__(self):
        self.bus = None
        self.modules = ene.Modules()
        self.checked = 0

    def open(self):
        from glowdeck.platforms.windows.pawnio import Bus, SMBusDevice
        if devices.board_name() != msi.BOARD:
            raise OSError("Wymagana płyta MSI MAG B650 Tomahawk WiFi.")
        addresses = smbios.controllers(smbios.table())
        if not addresses:
            raise OSError("Nie znaleziono obsługiwanych modułów RAM")
        self.bus = Bus()
        self.modules = ene.Modules([SMBusDevice(self.bus, address) for address in addresses])

    def handle(self, action, rgb, mode):
        if time.monotonic() - self.checked > 5:
            devices.require_free(devices.BUS_RIVALS)
            self.checked = time.monotonic()
        if action == HELLO and not self.bus:
            self.open()
        if not self.bus:
            raise OSError("Pomocnik RAM nie jest gotowy")
        with self.bus.lock():
            if action == HELLO:
                self.modules.validate()
            elif action == DIRECT:
                self.modules.start_direct()
            elif action == COLOR:
                self.modules.direct_color(rgb)
            elif action == APPLY:
                self.modules.apply(rgb, mode)
            else:
                raise ValueError("Nieznane polecenie")

    def close(self):
        if self.bus:
            self.bus.close()


def talk(pipe):
    """Serve one client. Any error ends the session. Return False to end the helper."""
    with closing(Session()) as session:
        while True:
            action, *rgb, mode = REQUEST.unpack(pipe.read(REQUEST.size))
            if action == QUIT:
                pipe.write(REPLY.pack(True, 0, b""))
                return False
            try:
                session.handle(action, tuple(rgb), mode)
            except (OSError, ValueError) as error:
                pipe.write(REPLY.pack(False, 0, str(error).encode()[:254]))
                return True
            pipe.write(REPLY.pack(True, len(session.modules), b""))


def serve():
    # At the end of the session Windows ends the panel first (0x280), so nothing is being sent.
    kernel32.SetProcessShutdownParameters(0x100, 0)
    # One instance, first of its name, bytes, blocking, local clients only.
    pipe = Pipe(kernel32.CreateNamedPipeW(PIPE, 0x3 | 0x80000, 0x8, 1, 4096, 4096, 0,
                                          ctypes.byref(SecurityAttributes(ACCESS))))
    check(pipe.handle != INVALID_HANDLE)
    connected = threading.Event()

    def watch():
        while True:
            time.sleep(IDLE)
            if not connected.is_set() and not ctypes.windll.user32.FindWindowW(WINDOW_CLASS, None):
                os._exit(0)  # nobody needs the helper and nothing is being sent

    threading.Thread(target=watch, daemon=True).start()
    running = True
    while running:
        if not kernel32.ConnectNamedPipe(pipe.handle, None) and ctypes.get_last_error() != 535:
            check(ctypes.get_last_error() in BROKEN)  # 535 means already connected
            kernel32.DisconnectNamedPipe(pipe.handle)
            continue
        connected.set()
        try:
            running = talk(pipe)
            kernel32.FlushFileBuffers(pipe.handle)
        except OSError as error:
            if error.winerror not in BROKEN:
                raise
        finally:
            connected.clear()
            kernel32.DisconnectNamedPipe(pipe.handle)
    pipe.close()


# --- panel ----------------------------------------------------------------

class Client:
    """Same methods as ene.Modules, carried out by the helper."""
    def __init__(self):
        self.pipe = None
        self.count = 0
        self.shown = None
        deadline, started = time.monotonic() + START, False
        while True:
            try:
                self.pipe = Pipe(open_device(PIPE))
                self.request(HELLO)
                return
            except OSError as error:
                code = getattr(error, "winerror", None)
                self.close()
                # Not running yet, busy with a closing connection or just ending.
                if code not in (2, BUSY, *BROKEN) or time.monotonic() > deadline:
                    raise
                if code == 2 and not started:
                    started = True
                    scheduler("/Run", "/TN", TASK)
            time.sleep(.05)

    def __len__(self):
        return self.count

    def request(self, action, rgb=(0, 0, 0), mode=0):
        self.pipe.write(REQUEST.pack(action, *rgb, mode))
        self.pipe.wait(REPLY.size, ANSWER)
        success, self.count, message = REPLY.unpack(self.pipe.read(REPLY.size))
        if not success:
            raise OSError(message.rstrip(b"\0").decode(errors="ignore"))

    def start_direct(self):
        self.request(DIRECT)
        self.shown = None

    def direct_color(self, rgb):
        if rgb != self.shown:
            self.request(COLOR, rgb)
            self.shown = rgb

    def apply(self, rgb, mode):
        self.request(APPLY, rgb, mode)

    def close(self):
        if self.pipe:
            self.pipe.close()


class Breaker:
    """Leave the modules alone after a few errors, until the panel starts again."""
    def __init__(self):
        self.errors = 0

    @contextmanager
    def watch(self):
        try:
            yield
        except OSError as error:
            self.errors += 1
            if self.errors == FAILURES:
                print("Podświetlenie RAM wyłączone do ponownego uruchomienia:", error, flush=True)
            raise


breaker = Breaker()


class Guarded:
    def __init__(self, client):
        self.client = client

    def __len__(self):
        return len(self.client)

    def __getattr__(self, name):
        method = getattr(self.client, name)

        def call(*args):
            with breaker.watch():
                return method(*args)
        return call


@contextmanager
def connection():
    if not enabled() or breaker.errors >= FAILURES:
        yield ene.Modules()
        return
    with breaker.watch():
        client = Client()
    with closing(client):
        yield Guarded(client)


def stop(seconds=5):
    """End the helper, so that its files can be replaced."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            return end(Pipe(open_device(PIPE)), seconds)
        except FileNotFoundError:
            return
        except OSError as error:  # still closing the previous connection
            if error.winerror not in (BUSY, *BROKEN) or time.monotonic() > deadline:
                raise
        time.sleep(.05)


def end(pipe, seconds):
    owner = wintypes.DWORD()
    kernel32.GetNamedPipeServerProcessId(pipe.handle, ctypes.byref(owner))
    process = Handle(kernel32.OpenProcess(0x100000, False, owner.value) or None)  # SYNCHRONIZE
    with closing(pipe), closing(process):
        pipe.write(REQUEST.pack(QUIT, 0, 0, 0, 0))
        pipe.wait(REPLY.size, ANSWER)
        pipe.read(REPLY.size)
        if process.handle and owner.value != os.getpid():
            kernel32.WaitForSingleObject(process.handle, int(seconds * 1000))


# --- setup ----------------------------------------------------------------

def enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY) as key:
            return bool(winreg.QueryValueEx(key, "RamLighting")[0])
    except OSError:
        return False


def scheduler(*args):
    folder = ctypes.create_unicode_buffer(260)
    check(kernel32.GetSystemDirectoryW(folder, len(folder)))
    result = subprocess.run([native(Path(folder.value) / "schtasks.exe"), *args], capture_output=True,
                            creationflags=CREATE_NO_WINDOW)
    if result.returncode:
        message = result.stderr.decode("oem", "replace").strip()
        raise OSError(f"Harmonogram zadań — {message or result.returncode}")


def account():
    size = wintypes.ULONG(256)
    name = ctypes.create_unicode_buffer(size.value)
    check(ctypes.WinDLL("secur32").GetUserNameExW(2, name, ctypes.byref(size)))  # DOMAIN\user
    return name.value


def native(path):
    return str(path).replace("/", "\\")  # Python from MSYS2 may use slashes


def task(program, user):
    """A task without a trigger. The person at the computer may start it."""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Podświetlenie RAM dla Glow Deck</Description>
    <SecurityDescriptor>D:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;GRGX;;;IU)</SecurityDescriptor>
  </RegistrationInfo>
  <Principals>
    <Principal id="Author">
      <UserId>{escape(user)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>"{escape(native(program))}"</Command>
      <Arguments>ram-helper</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def protected(program):
    """True if only an administrator can replace the program."""
    folder = devices.value(r"SOFTWARE\Microsoft\Windows\CurrentVersion", "ProgramFilesDir")
    return bool(folder) and program.resolve().is_relative_to(Path(folder).resolve())


def enable():
    program = Path(sys.executable).with_name("GlowDeck.exe")
    if not getattr(sys, "frozen", False) or not protected(program):
        raise OSError("Podświetlenie RAM działa tylko po użyciu instalatora Glow Deck.")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise OSError("Uruchom to polecenie jako administrator.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "task.xml")
        path.write_text(task(program, account()), encoding="utf-16")
        scheduler("/Create", "/TN", TASK, "/XML", native(path), "/F")
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, KEY) as key:
        winreg.SetValueEx(key, "RamLighting", 0, winreg.REG_DWORD, 1)
    print("Włączono podświetlenie RAM.")


def disable():
    if not enabled():
        return
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise OSError("Uruchom to polecenie jako administrator.")
    stop()
    winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, KEY)
    scheduler("/Delete", "/TN", TASK, "/F")
    print("Wyłączono podświetlenie RAM.")


def report():
    """Recognise the modules without changing their colours."""
    if not enabled():
        print("RAM — podświetlenie wyłączone. Włącza je instalator.")
        return True
    try:
        with closing(Client()) as client:
            print(f"RAM — rozpoznane moduły: {len(client)}")
            return True
    except OSError as error:
        print(f"RAM — {error}")
        return False
