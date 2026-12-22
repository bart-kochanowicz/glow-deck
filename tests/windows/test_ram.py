"""Droga do modułów RAM z zastępczym sterownikiem. Prawdziwej magistrali test nie dotyka."""
import ctypes
import struct
import threading
import unittest
from contextlib import closing
from ctypes import wintypes
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from glowdeck.drivers import ene, msi
from glowdeck.platforms.windows import pawnio, ram, smbios
from tests.test_drivers import FakeEne

SLOTS = ("DIMMA1", "DIMMA2", "DIMMB1", "DIMMB2")


def structure(kind, fields, *strings):
    data = bytes((kind, len(fields) + 4, 0, 0)) + bytes(fields)
    return data + (b"\0".join(strings) + b"\0\0" if strings else b"\0\0")


def module(slot, part, kind=smbios.DDR5):
    fields = bytearray(0x1B - 4)
    fields[0x10 - 4], fields[0x12 - 4], fields[0x1A - 4] = 1, kind, 2
    return structure(smbios.MEMORY_DEVICE, fields, slot.encode(), part)


class SmbiosTests(unittest.TestCase):
    def test_only_known_modules_in_confirmed_slots(self):
        head = structure(1, bytes(20), b"MSI", b"B650") + structure(2, bytes(4))
        full = head + b"".join(module(slot, ene.MODEL + b"  ") for slot in SLOTS) + structure(127, b"")
        self.assertEqual(smbios.controllers(full), [0x71, 0x73])
        for table in (b"", head, full[:len(head) + 30], module("DIMMA2", b"OTHER"),
                      module("DIMMA2", ene.MODEL, 0x1A), module("DIMMA1", ene.MODEL)):
            self.assertEqual(smbios.controllers(table), [])
        self.assertTrue(set(smbios.SLOTS.values()) <= set(ene.CONTROLLERS))

    def test_reads_this_computer(self):
        self.assertIsInstance(smbios.controllers(smbios.table()), list)


class FakeBus(pawnio.Bus):
    """The driver module, with one RGB controller at each allowed address."""
    def __init__(self, chip=ene.CHIP):
        self.handle, self.mutex, self.held = None, pawnio.shared_mutex(), False
        self.chips = {address: FakeEne(chip) for address in (0x71, 0x73)}
        self.calls = []

    def execute(self, name, values, count):
        assert self.held
        if name == "ioctl_piix4_port_sel":
            self.calls.append("port")
            return (values[0],)
        address, read, command, protocol, *cells = values
        data = struct.pack("<5q", *cells)
        self.calls.append(address)
        chip, result = self.chips[address], 0
        if read:
            result = chip.read_byte(command)
        elif protocol == pawnio.BYTE:
            chip.write_byte(command, data[0])
        elif protocol == pawnio.WORD:
            chip.write_word(command, int.from_bytes(data[:2], "little"))
        else:
            chip.write_block(command, data[1:1 + data[0]])
        return (result, 0, 0, 0, 0)


class BusTests(unittest.TestCase):
    def test_only_rgb_controllers(self):
        for address in {*range(0x100)} - {*range(0x70, 0x78)}:
            with self.assertRaises(ValueError):
                pawnio.SMBusDevice(Mock(), address)

    def test_no_transfer_without_the_lock(self):
        bus = Mock(held=False)
        with self.assertRaises(RuntimeError):
            pawnio.SMBusDevice(bus, 0x71).write_byte(1, 1)
        bus.execute.assert_not_called()

    def test_waits_for_other_programs(self):
        bus, taken, done = FakeBus(), threading.Event(), threading.Event()

        def other():
            mutex = pawnio.shared_mutex()
            pawnio.kernel32.WaitForSingleObject(mutex.handle, 1000)
            taken.set()
            done.wait(5)
            pawnio.kernel32.ReleaseMutex(mutex.handle)

        thread = threading.Thread(target=other)
        thread.start()
        taken.wait(5)
        with patch.object(pawnio, "WAIT", 50), self.assertRaisesRegex(OSError, "zajmuje"), bus.lock():
            self.fail("Magistrala była zajęta")
        self.assertEqual(bus.calls, [])
        done.set()
        thread.join()
        with bus.lock():
            self.assertEqual(bus.calls, ["port"])
        self.assertFalse(bus.held)

    def test_block_layout(self):
        bus = Mock(held=True)
        bus.execute.return_value = (0,) * 5
        pawnio.SMBusDevice(bus, 0x71).write_block(3, bytes(range(1, 16)))
        name, values, count = bus.execute.call_args.args
        self.assertEqual((name, values[:4], count), ("ioctl_smbus_xfer", (0x71, 0, 3, 5), 5))
        self.assertEqual(struct.pack("<5q", *values[4:]), bytes([15, *range(1, 16)]).ljust(40, b"\0"))


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.bus = FakeBus()
        name = f"{ram.PIPE}-test-{id(self)}"
        for patcher in (patch.object(ram, "PIPE", name), patch.object(ram, "breaker", ram.Breaker()),
                        patch.object(ram, "enabled", return_value=True),
                        patch.object(ram.devices, "require_free"),
                        patch.object(ram.devices, "board_name", return_value=msi.BOARD),
                        patch.object(smbios, "controllers", return_value=[0x71, 0x73]),
                        patch.object(pawnio, "Bus", side_effect=self.open_bus),
                        patch.object(ram, "scheduler", side_effect=self.start)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.helper = None

    def open_bus(self):
        self.bus.mutex = pawnio.shared_mutex()
        return self.bus

    def start(self, *args):
        self.assertEqual(args, ("/Run", "/TN", ram.TASK))
        self.helper = threading.Thread(target=ram.serve, daemon=True)
        self.helper.start()

    def finish(self):
        ram.stop()
        self.helper.join(5)
        self.assertFalse(self.helper.is_alive())
        ram.stop()  # nothing is running

    def test_colors_reach_both_modules(self):
        with ram.connection() as memory:
            self.assertEqual(len(memory), 2)
            memory.start_direct()
            for _ in range(2):
                memory.direct_color((12, 34, 56))
        with ram.connection() as memory:  # the helper stays for the next change
            memory.apply((0, 191, 153), 1)
        self.finish()
        level, flags = wintypes.DWORD(), wintypes.DWORD()
        ram.kernel32.GetProcessShutdownParameters(ctypes.byref(level), ctypes.byref(flags))
        self.assertLess(level.value, 0x280)  # Windows ends the panel before the helper
        for chip in self.bus.chips.values():
            colors = bytes([12, 56, 34]) * 8
            self.assertEqual(chip.writes[:4], [(0x8020, 1), (0x8100, colors[:15]), (0x810F, colors[15:]),
                                               (0x802F, 1)])
            self.assertEqual(chip.writes[4:], [*enumerate(bytes([0, 153, 191]) * 8, 0x8160),
                                               (0x8020, 0), (0x8021, 1), (0x80A0, 1)])
        self.assertEqual({*self.bus.calls}, {"port", 0x71, 0x73})

    def test_unknown_controller_gets_no_write_and_ram_is_left_alone(self):
        self.bus = FakeBus(bytes(16))
        for _ in range(ram.FAILURES):
            with self.assertRaisesRegex(OSError, "Nieznany kontroler"), ram.connection():
                self.fail("Kontroler nie jest obsługiwany")
        calls = len(self.bus.calls)
        with ram.connection() as memory:
            self.assertEqual(len(memory), 0)
            memory.start_direct()
            memory.direct_color((1, 2, 3))
        self.assertEqual(len(self.bus.calls), calls)
        self.assertEqual([chip.writes for chip in self.bus.chips.values()], [[], []])
        self.finish()

    def test_lost_module_ends_the_session(self):
        with self.assertRaisesRegex(OSError, "Awaria"), ram.connection() as memory:
            memory.start_direct()
            self.bus.execute = Mock(side_effect=OSError("Awaria"))
            memory.direct_color((1, 2, 3))
        self.assertEqual(ram.breaker.errors, 1)
        self.finish()

    def test_board_error_does_not_blame_the_memory(self):
        with self.assertRaises(OSError), ram.connection():
            raise OSError("MSI")
        self.assertEqual(ram.breaker.errors, 0)
        self.finish()

    def test_other_board_or_modules(self):
        with patch.object(ram.devices, "board_name", return_value="Inna"), \
                self.assertRaisesRegex(OSError, "płyta"), ram.connection():
            self.fail("To nie ta płyta")
        with patch.object(smbios, "controllers", return_value=[]), \
                self.assertRaisesRegex(OSError, "obsługiwanych"), ram.connection():
            self.fail("Brak modułów")
        self.assertEqual(self.bus.calls, [])
        self.finish()

    def test_waits_until_msi_center_is_closed(self):
        ram.devices.require_free.side_effect = OSError("Najpierw zamknij MSI Center.")
        with self.assertRaisesRegex(OSError, "MSI Center"), ram.connection():
            self.fail("Inny program używa magistrali")
        self.assertEqual(self.bus.calls, [])
        self.finish()

    def test_unknown_request_is_refused(self):
        with closing(ram.Client()) as client, self.assertRaisesRegex(OSError, "Nieznane"):
            client.request(b"X")
        self.finish()


class SetupTests(unittest.TestCase):
    def test_disabled_by_default(self):
        with patch.object(ram, "enabled", return_value=False), patch.object(ram, "Client") as client:
            with ram.connection() as memory:
                self.assertEqual(len(memory), 0)
            client.assert_not_called()

    def test_only_an_installed_program_gets_rights(self):
        self.assertFalse(ram.protected(Path(__file__)))
        with patch.object(ram, "scheduler") as scheduler, self.assertRaisesRegex(OSError, "instalatora"):
            ram.enable()
        scheduler.assert_not_called()

    def test_task_starts_only_the_helper(self):
        text = ram.task(Path(r"C:\Program Files\Glow Deck\GlowDeck.exe"), r"PC\Jan & Ola")
        tree = ElementTree.fromstring(text.split("\n", 1)[1])
        value = {item.tag.split("}")[1]: item.text for item in tree.iter()}
        self.assertEqual(value["Command"], r'"C:\Program Files\Glow Deck\GlowDeck.exe"')
        self.assertEqual((value["Arguments"], value["UserId"]), ("ram-helper", r"PC\Jan & Ola"))
        self.assertNotIn("Triggers", value)

    def test_missing_driver(self):
        with patch.object(pawnio, "DEVICE", r"\\.\glow-deck-missing"), \
                self.assertRaisesRegex(OSError, "PawnIO"):
            pawnio.Module(b"")


if __name__ == "__main__":
    unittest.main()
