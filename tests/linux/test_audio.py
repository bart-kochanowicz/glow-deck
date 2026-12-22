import sys
import time
import unittest

from glowdeck.platforms.linux.audio import COMMAND, SystemAudio


def script(code):
    return sys.executable, "-c", "import sys, time; out = sys.stdout.buffer; " + code


class AudioTests(unittest.TestCase):
    def read_until(self, audio, size):
        data, deadline = b"", time.monotonic() + 10
        while len(data) < size and time.monotonic() < deadline:
            data += audio.read()
            time.sleep(.01)
        return data

    def test_reads_whole_samples_without_waiting(self):
        audio = SystemAudio(script("out.write(b'abc'); out.flush(); time.sleep(60)"))
        try:
            self.assertEqual(self.read_until(audio, 2), b"ab")
            started = time.monotonic()
            self.assertEqual(audio.read(), b"")
            self.assertLess(time.monotonic() - started, 1)
        finally:
            audio.close()
        self.assertIsNotNone(audio.process.returncode)

    def test_reports_missing_and_stopped_recorder(self):
        with self.assertRaisesRegex(OSError, "pw-record"):
            SystemAudio(("/nonexistent/pw-record",))
        audio = SystemAudio(script("pass"))
        try:
            with self.assertRaises(OSError):
                self.read_until(audio, 1)
        finally:
            audio.close()

    def test_captures_output_not_microphone(self):
        self.assertIn("stream.capture.sink=true", COMMAND[COMMAND.index("-P") + 1])
