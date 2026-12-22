"""Odczyt LibreHardwareMonitor. Nie wymaga Windows ani tego programu."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from glowdeck.platforms.windows import lhm


def sensor(identifier, kind, name, value, raw=None):
    node = {"SensorId": identifier, "Type": kind, "Text": name, "Value": value, "Children": []}
    return node if raw is None else {**node, "RawValue": raw}


TREE = {"Text": "Sensor", "Children": [{"Text": "PC", "Children": [
    {"Text": "AMD Ryzen", "HardwareId": "/amdcpu/0", "Children": [{"Text": "Temperatures", "Children": [
        sensor("/amdcpu/0/temperature/2", "Temperature", "Core (Tctl/Tdie)", "61,4 °C"),
        sensor("/amdcpu/0/temperature/3", "Temperature", "CCD1 (Tdie)", "44,0 °C"),
        sensor("/amdcpu/0/power/0", "Power", "Package", "38,6 W"),
        sensor("/amdcpu/0/power/1", "Power", "Core #1 (SMU)", "3,1 W")]}]},
    {"Text": "AMD Radeon(TM) Graphics", "HardwareId": "/gpu-amd/0", "Children": [
        sensor("/gpu-amd/0/temperature/0", "Temperature", "GPU Core", "40.0 °C"),
        sensor("/gpu-amd/0/smalldata/2", "SmallData", "GPU Memory Total", "512.0 MB", 512.0)]},
    {"Text": "AMD Radeon RX 7900", "HardwareId": "/gpu-amd/1", "Children": [
        sensor("/gpu-amd/1/temperature/0", "Temperature", "GPU Core", "49.0 °C", 49.0),
        sensor("/gpu-amd/1/load/0", "Load", "GPU Core", "0.0 %", 0.0),
        sensor("/gpu-amd/1/power/0", "Power", "GPU Core", "20.0 W", 20.0),
        sensor("/gpu-amd/1/power/3", "Power", "GPU Package", "41.2 W", 41.2),
        sensor("/gpu-amd/1/smalldata/2", "SmallData", "GPU Memory Total", "20464.0 MB", 20464.0)]},
]}]}


class LibreHardwareMonitorTests(unittest.TestCase):
    def test_picks_whole_chip_and_graphics_card(self):
        self.assertEqual(lhm.parse(TREE), lhm.Reading(61, 0, 49, 39, 41))

    def test_unread_sensors_are_missing(self):
        self.assertEqual(lhm.parse({"Children": []}), lhm.Reading())
        # Without administrator rights the processor sensors stay at zero or empty.
        tree = {"Children": [sensor("/amdcpu/0/temperature/2", "Temperature", "Core (Tctl/Tdie)", "0.0 °C"),
                             sensor("/amdcpu/0/power/0", "Power", "Package", "-")]}
        self.assertEqual(lhm.parse(tree), lhm.Reading())

    def test_reads_server_and_reports_missing_one(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps(TREE).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        url = f"http://127.0.0.1:{server.server_port}/data.json"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            self.assertEqual(lhm.read(url).cpu_temp, 61)
        finally:
            server.shutdown()
            server.server_close()
        with self.assertRaises(OSError):
            lhm.read(url)
