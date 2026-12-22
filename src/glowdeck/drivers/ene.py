"""ENE V2 lighting on LD5BU016G-6000LA DDR5 modules."""
MODEL = b"LD5BU016G-6000LA"
CHIP = b"AUDA0-E6K5-0101\0"
LEDS = 8
SPD_PART_OFFSET, SPD_PART_SIZE = 521, 30
# Only RGB controllers. SPD (0x50) and voltage control (0x48) live on the same bus.
CONTROLLERS = range(0x70, 0x78)


def supported_part(field):
    """Compare the part number field read from the module's SPD."""
    return field.rstrip(b"\0 ") == MODEL


def controller_address(spd_address):
    return spd_address + 0x20


def check_address(address):
    if address not in CONTROLLERS:
        raise ValueError(f"Adres {address:#x} nie należy do kontrolera RGB pamięci")
    return address


class Ene:
    def __init__(self, device):
        self.device = device
        self.shown = None

    def select(self, register):
        self.device.write_word(0, int.from_bytes(register.to_bytes(2, "big"), "little"))

    def read(self, register, count):
        data = bytearray()
        for i in range(count):
            self.select(register + i)
            data.append(self.device.read_byte(0x81))
        return bytes(data)

    def write(self, register, value):
        self.select(register)
        self.device.write_byte(1, value)

    def validate(self):
        signature = bytes(self.device.read_byte(i) for i in range(0x90, 0xA0))
        if (signature != bytes(range(16, 32)) or self.read(0x1000, 16) != CHIP
                or self.read(0x1C02, 2) != bytes([LEDS, LEDS])):
            raise OSError("Nieznany kontroler RGB RAM")

    def start_direct(self):
        self.validate()
        self.shown = None
        self.write(0x8020, 1)

    def direct_color(self, rgb):
        if rgb == self.shown:
            return  # no needless traffic on the bus
        red, green, blue = rgb
        colors = bytes((red, blue, green)) * LEDS
        for offset in (0, 15):
            self.select(0x8100 + offset)
            self.device.write_block(3, colors[offset:offset+15])
        self.write(0x802F, 1)
        self.shown = rgb

    def apply(self, rgb, mode):
        if mode not in (0, 1, 2):
            raise ValueError("Nieznany tryb RGB")
        self.validate()
        red, green, blue = rgb
        colors = bytes((red, blue, green)) * LEDS
        for offset, value in enumerate(colors):
            self.write(0x8160 + offset, value)
        self.write(0x8020, 0)  # Internal hardware effect
        self.write(0x8021, mode)
        self.write(0x80A0, 1)  # Apply without saving to flash
        if self.read(0x8020, 2) != bytes([0, mode]) or self.read(0x8160, 3 * LEDS) != colors:
            raise OSError("RAM nie potwierdził koloru")


class Modules:
    """All recognised modules, set together."""
    def __init__(self, devices=()):
        self.chips = [Ene(device) for device in devices]

    def __len__(self):
        return len(self.chips)

    def validate(self):
        for chip in self.chips:
            chip.validate()

    def start_direct(self):
        for chip in self.chips:
            chip.start_direct()

    def direct_color(self, rgb):
        for chip in self.chips:
            chip.direct_color(rgb)

    def apply(self, rgb, mode):
        for chip in self.chips:
            chip.apply(rgb, mode)
