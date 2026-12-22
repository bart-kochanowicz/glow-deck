"""Kolory efektów, bez sprzętu i zegara."""
import itertools
import math
import unittest
from array import array
from unittest.mock import Mock

from glowdeck import effects
from glowdeck.platforms.base import Sample
from glowdeck.profiles import (
    ANIMATED,
    AURORA,
    CUSTOM,
    FIRE,
    MUSIC,
    OCEAN,
    SPECTRUM,
    THERMAL,
    Profile,
)

RED, GREEN, BLUE = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def tone(frequency, amplitude, seconds=0.05):
    rate = effects.Beat.RATE
    return array("h", (round(32767 * amplitude * math.sin(math.tau * frequency * i / rate))
                       for i in range(round(rate * seconds)))).tobytes()


class EffectTests(unittest.TestCase):
    def assertColor(self, actual, expected):
        for a, b in zip(actual, expected, strict=True):
            self.assertAlmostEqual(a, b, places=6)

    def test_spectrum(self):
        for phase, color in ((0, RED), (1 / 3, GREEN), (2 / 3, BLUE)):
            result, glow = effects.frame(Profile(mode=SPECTRUM), phase, 0)
            self.assertColor(result, color)
            self.assertEqual(glow, 1)

    def test_sequence_shows_each_color_in_order(self):
        colors = ("#FF0000", "#00FF00", "#0000FF")
        for fade in (0, 40, 100):
            for index, color in enumerate((RED, GREEN, BLUE)):
                self.assertColor(effects.sequence(colors, (index + 0.5) / 3, fade), color)

    def test_fade_controls_the_transition(self):
        colors = ("#FF0000", "#0000FF")
        self.assertColor(effects.sequence(colors, 0.5 - 1e-6, 0), RED)
        self.assertColor(effects.sequence(colors, 0.5 + 1e-6, 0), BLUE)
        self.assertColor(effects.sequence(colors, 0.5, 100), (0.5, 0, 0.5))
        self.assertColor(effects.sequence(colors, 0.375, 100), (0.75, 0, 0.25))
        self.assertColor(effects.sequence(colors, 0.375, 50), RED)

    def test_frames_stay_in_range_and_loop_smoothly(self):
        for mode in ANIMATED:
            profile = Profile(mode=mode)
            signal = {MUSIC: 0.5, THERMAL: 60}.get(mode)
            previous = effects.frame(profile, 1, 0, signal)
            for i in range(1000):
                now = 0 if mode != FIRE else i * 0.01
                color, glow = effects.frame(profile, i / 1000, now, signal)
                self.assertTrue(all(0 <= c <= 1 for c in color) and 0 <= glow <= 1, mode)
                if i or mode != FIRE:
                    change = max(abs(a - b) for a, b in zip((*color, glow), (*previous[0], previous[1]),
                                                           strict=True))
                    self.assertLess(change, 0.03, mode)
                previous = color, glow

    def test_fire_flickers_gently(self):
        profile = Profile(mode=FIRE)
        glow = [effects.frame(profile, 0, i * 0.05)[1] for i in range(12000)]  # 10 minutes of LED frames
        self.assertLess(max(abs(a - b) for a, b in itertools.pairwise(glow)), 0.06)
        self.assertGreater(max(glow) - min(glow), 0.4)

    def test_heat_scale(self):
        for celsius, color in ((20, "#0050FF"), (40, "#0050FF"), (55, "#00FF96"),
                               (85, "#FF0000"), (110, "#FF0000")):
            self.assertEqual(effects.to_hex(effects.heat_color(celsius)), color)

    def test_heat_uses_hotter_chip_and_survives_gaps(self):
        sensors = Mock()
        sensors.sample.return_value = Sample(1, 50, 1, 70, 4, 8)
        heat = effects.Heat(sensors)
        self.assertEqual(heat.read(10), 70)
        self.assertEqual(heat.read(10.5), 70)
        sensors.sample.assert_called_once_with()
        sensors.sample.return_value = Sample(1, None, 1, None, 4, 8)
        self.assertEqual(heat.read(11), 70)
        with self.assertRaises(OSError):
            effects.Heat(sensors).read(0)

    def test_beat_follows_bass_at_any_volume(self):
        for volume in (0.9, 0.05):
            audio = Mock()
            beat = effects.Beat(audio)
            audio.read.return_value = tone(60, volume)
            for _ in range(4):
                loud = beat.read(0)
            self.assertGreater(loud, 0.9)
            audio.read.return_value = tone(3000, volume)
            for _ in range(12):
                treble = beat.read(0)
            self.assertLess(treble, 0.1)

    def test_silence_goes_dark(self):
        audio = Mock()
        beat = effects.Beat(audio)
        audio.read.return_value = tone(60, 0.5)
        beat.read(0)
        audio.read.return_value = b""  # PipeWire sends nothing while the output sleeps
        for _ in range(30):
            level = beat.read(0)
        self.assertLess(level, 0.01)

    def test_bar_matches_the_effect(self):
        for mode in (0, 1, 2, *ANIMATED):
            for fade in (0, 35, 100):
                offsets = [offset for offset, _ in effects.stops(Profile(mode=mode, fade=fade))]
                self.assertEqual((offsets[0], offsets[-1]), (0, 1))
                self.assertEqual(offsets, sorted(offsets))
        for mode in (AURORA, OCEAN, CUSTOM):
            profile = Profile(mode=mode, fade=60)
            for offset, color in effects.stops(profile)[1:-1]:
                self.assertEqual(effects.to_hex(effects.sequence(
                    effects.PALETTES.get(mode, profile.colors), offset,
                    60 if mode == CUSTOM else 100)), color)
