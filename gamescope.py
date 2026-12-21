"""Background lighting and telemetry in the Steam session, without GTK."""
import signal
import time
from concurrent.futures import ThreadPoolExecutor

from gi.repository import GLib

import dashboard
import hardware
from profiles import Profiles
from power import SleepGuard


class Background:
    def __init__(self):
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.screen = hardware.Screen()
        self.monitor = dashboard.Monitor()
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
                hardware.apply_rgb(*self.power.rgb)
            except OSError as error:
                print("RGB:", error, flush=True)
                retry = True
        try:
            p = self.profile
            now = time.monotonic()
            if now >= self.next_sample:
                self.sample = self.monitor.sample()
                self.next_sample = now + 1
            image = dashboard.frame(self.sample, p.display_color(hardware.spectrum.accent), p.layout, header=p.header)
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
        hardware.spectrum.stop()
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


if __name__ == "__main__":
    main()
