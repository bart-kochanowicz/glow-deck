"""Podświetlenie i pomiary bez okna, używane w sesji Gamescope."""
import signal
import time
from concurrent.futures import ThreadPoolExecutor

from gi.repository import GLib

from glowdeck import dashboard, lighting, platforms
from glowdeck.drivers.turing import Screen
from glowdeck.power import SleepGuard
from glowdeck.profiles import Profiles


class Background:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.screen = Screen()
        self.monitor = platforms.current().sensors()
        self.power = SleepGuard(self.pool, self.screen, self.resume)
        profiles = Profiles()
        if profiles.error:
            print(profiles.error, flush=True)
        self.profile = profiles.current
        self.power.rgb = (*self.profile.rgb, self.profile.cycle_seconds)
        self.next_sample = 0
        self.busy = False
        self.resume()

    def resume(self):
        self.needs_rgb = True

    def tick(self):
        if not self.busy and not self.power.sleeping:
            self.busy = True
            future = self.pool.submit(self.update, self.needs_rgb)
            self.needs_rgb = False
            future.add_done_callback(lambda f: GLib.idle_add(self.done, f))
        return True

    def update(self, apply_rgb):
        retry = False
        if apply_rgb:
            try:
                lighting.apply_rgb(*self.power.rgb)
            except OSError as error:
                print("RGB:", error, flush=True)
                retry = True
        try:
            p = self.profile
            now = time.monotonic()
            if now >= self.next_sample:
                self.sample = self.monitor.sample()
                self.next_sample = now + 1
            accent = p.display_color(lighting.spectrum.accent)
            image = dashboard.frame(self.sample, accent, p.layout, header=p.header)
            self.screen.display(dashboard.native_frame(image, p.reverse), p.lcd)
        except OSError as error:
            self.screen.close()
            print("LCD:", error, flush=True)
        return retry

    def done(self, future):
        self.busy = False
        if future.exception():
            print(future.exception(), flush=True)
        else:
            self.needs_rgb |= future.result()

    def close(self):
        self.power.close()
        self.pool.shutdown()
        lighting.spectrum.stop()
        self.screen.close()


def main():
    loop = GLib.MainLoop()
    worker = Background()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    GLib.timeout_add(200 if worker.profile.synced else 1000, worker.tick)
    try:
        loop.run()
    finally:
        worker.close()
