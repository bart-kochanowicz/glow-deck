"""MSI Mystic Light, raport HID 0x52 płyty MS-7D75."""
BOARD = "MAG B650 TOMAHAWK WIFI (MS-7D75)"
REPORT_ID = 0x52
REPORT_SIZE = 185


def lighting_report(original, rgb, mode):
    if len(original) != REPORT_SIZE or original[0] != REPORT_ID or mode not in (0, 1, 2):
        raise ValueError("Nieobsługiwany raport MSI")
    packet = bytearray(original)
    if original[74] == 0x16:
        packet[82] |= 0x80  # Restore custom color after MSI Color Shift.
    # JRGB1, JARGB1, JARGB2, JRGB2. Preserve LED counts and unrelated zones.
    for offset in (1, 31, 42, 174):
        packet[offset:offset+10] = bytes([mode, *rgb, 0x28, *rgb, 0, 0])
    # The synced headers follow the master zone on this board (MS-7D75).
    # Retain its synchronization mask and brightness flag.
    packet[74:82] = bytes([mode, *rgb, 0xA8, *rgb])
    packet[-1] = 0  # no flash write
    return packet


def read(device):
    return device.get_feature(REPORT_ID, REPORT_SIZE)


def write(device, report, rgb, mode):
    device.send_feature(lighting_report(report, rgb, mode))
