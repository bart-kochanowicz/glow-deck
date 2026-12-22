"""Dźwięk odtwarzany w systemie, z PipeWire."""
import os
import subprocess

from glowdeck.effects import Beat

# Capture the default output, never a microphone. The passive link lets
# the sound card sleep when nothing is playing.
PROPERTIES = "{ stream.capture.sink=true node.passive=true node.name=glow-deck media.name=\"Glow Deck\" }"
COMMAND = ("pw-record", "--raw", "--rate", str(Beat.RATE), "--channels", "1", "--format", "s16",
           "--latency", "20ms", "-P", PROPERTIES, "-")


class SystemAudio:
    def __init__(self, command=COMMAND):
        try:
            self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, bufsize=0)
        except FileNotFoundError as error:
            raise OSError("Efekt Muzyka wymaga programu pw-record z PipeWire.") from error
        self.fd = self.process.stdout.fileno()
        os.set_blocking(self.fd, False)
        self.rest = b""

    def read(self):
        data = self.rest
        while True:
            try:
                chunk = os.read(self.fd, 65536)
            except BlockingIOError:
                break
            if not chunk:
                raise OSError("PipeWire przerwał odczyt dźwięku.")
            data += chunk
        even = len(data) & ~1
        self.rest = data[even:]
        return data[:even]

    def close(self):
        self.process.kill()
        self.process.wait()
        self.process.stdout.close()
