import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from glowdeck.drivers import ene
from glowdeck.platforms.linux import smbus


class SmbusTests(unittest.TestCase):
    def test_only_rgb_controllers_can_be_opened(self):
        with patch.object(smbus.ctypes, "CDLL"), patch.object(smbus.fcntl, "ioctl") as ioctl:
            for address in {*range(0x80)} - {*range(0x70, 0x78)}:
                with self.subTest(address=hex(address)), self.assertRaises(ValueError):
                    smbus.I2CDevice(3, address)
            ioctl.assert_not_called()
            for address in range(0x70, 0x78):
                smbus.I2CDevice(3, address)
                ioctl.assert_called_with(3, smbus.I2C_SLAVE, address)

    def test_every_slot_leads_to_an_allowed_address(self):
        for slot in range(0x50, 0x58):
            self.assertIn(ene.controller_address(slot), smbus.CONTROLLERS)

    def test_only_known_modules_are_used(self):
        with tempfile.TemporaryDirectory() as folder:
            for slot, driver, part in (("9-0051", "spd5118", ene.MODEL), ("9-0053", "spd5118", b"OTHER"),
                                       ("9-0052", "ee1004", ene.MODEL), ("9-0071", "spd5118", ene.MODEL)):
                path = Path(folder, slot)
                path.mkdir()
                (path / "name").write_text(driver + "\n")
                (path / "eeprom").write_bytes(bytes(ene.SPD_PART_OFFSET) + part.ljust(30, b"\0"))
            self.assertEqual(list(smbus.modules(Path(folder))), [(Path("/dev/i2c-9"), 0x71)])


if __name__ == "__main__":
    unittest.main()
