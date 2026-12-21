"""Wygaszanie urządzeń przed snem i przywracanie ich po wybudzeniu."""
from glowdeck import lighting, platforms


class SleepGuard:
    def __init__(self, pool, screen, resume):
        self.pool = pool
        self.screen = screen
        self.resume = resume
        self.sleeping = False
        self.rgb = None
        self.events = platforms.current().sleep_events(self.prepare)

    def prepare(self, going_down):
        if self.sleeping == going_down:
            return
        self.sleeping = going_down
        if going_down:
            self.pool.submit(self.blackout, self.events.take())
        else:
            self.events.hold()
            self.resume()

    def blackout(self, release):
        try:
            try:
                self.screen.power_off()
            except OSError as error:
                print("LCD:", error, flush=True)
            if self.rgb is not None:
                try:
                    lighting.apply_rgb((0, 0, 0), 0)
                except OSError as error:
                    print("RGB:", error, flush=True)
        finally:
            release()

    def close(self):
        self.events.close()
