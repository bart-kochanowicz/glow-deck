"""Wygaszanie urządzeń przed snem i na czas streamu z Sunshine."""
from glowdeck import lighting, platforms
from glowdeck.profiles import OFF

# Video, control and audio. Sunshine keeps them open only while someone is watching.
STREAM_PORTS = {47998, 47999, 48000}


class Blackout:
    def __init__(self, pool, screen, resume):
        self.pool = pool
        self.screen = screen
        self.resume = resume
        self.sleeping = self.hosting = False
        self.light = None  # the profile to show on the LEDs
        self.events = platforms.current().sleep_events(self.prepare)

    @property
    def dark(self):
        return self.sleeping or self.hosting

    def prepare(self, going_down):
        if self.sleeping == going_down:
            return
        self.sleeping = going_down
        if going_down:
            self.pool.submit(self.darken, self.events.take())
        else:
            self.events.hold()
            self.restore()

    def check_stream(self):
        """Call it regularly. Return True when a stream has started or ended."""
        hosting = platforms.current().udp_ports() >= STREAM_PORTS
        if hosting == self.hosting:
            return False
        self.hosting = hosting
        if not self.sleeping:
            self.restore()
        return True

    def restore(self):
        if self.hosting:  # the devices may light up by themselves after sleep
            self.pool.submit(self.darken)
        else:
            self.resume()

    def darken(self, release=lambda: None):
        try:
            try:
                self.screen.power_off()
            except OSError as error:
                print("LCD:", error, flush=True)
            if self.light is not None:
                try:
                    lighting.apply_rgb(OFF)
                except OSError as error:
                    print("RGB:", error, flush=True)
        finally:
            release()

    def close(self):
        self.events.close()
