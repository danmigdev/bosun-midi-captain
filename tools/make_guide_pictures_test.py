"""What tools/make_guide_pictures.py makes of the raw pictures: the still ones, the animations with their still picture, and the
record of what they were made from; and what its simulated pedal holds. With made-up pictures; no App, no browser and no pedal is
opened."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
try:
    from PIL import Image
    import make_guide_pictures as pictures
except ImportError:                     # without Pillow there are no pictures to make
    Image = pictures = None


def raw(folder, name, size, colour, mark=(0, 0)):
    """A made-up picture of the editor: one colour, with a square of another somewhere."""
    image = Image.new('RGB', size, colour)
    image.paste((230, 240, 235), (mark[0], mark[1], mark[0] + 40, mark[1] + 40))
    image.save(Path(folder) / f'{name}.png')
    return Path(folder) / f'{name}.png'


class Shots:
    """What the views leave behind: the names of the pictures and of the frames of each animation."""

    def __init__(self, pictures, animations):
        self.pictures, self.animations, self.failed = pictures, animations, {}


@unittest.skipUnless(Image, 'Pillow is not installed')
class ThePictures(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def test_the_driver_of_the_page_is_not_loaded_for_this(self):
        self.assertFalse([name for name in sys.modules if name.split('.')[0] == 'websockets'])       # needed only where a page is opened

    def test_a_still_picture_keeps_its_size_and_gets_a_palette(self):
        source = raw(self.folder, 'one', (1280, 800), (12, 26, 24), (100, 100))
        pictures.still(source, self.folder / 'out.png')
        with Image.open(self.folder / 'out.png') as image:
            self.assertEqual((image.size, image.mode), ((1280, 800), 'P'))
            self.assertEqual(image.convert('RGB').getpixel((110, 110)), (230, 240, 235))
            self.assertEqual(image.convert('RGB').getpixel((600, 600)), (12, 26, 24))

    def test_an_animation_is_its_pictures_in_their_order_with_the_first_as_a_still_one(self):
        frames = [raw(self.folder, f'f{k}', (1280, 800), (12, 26, 24), (100 + 300 * k, 200)) for k in range(4)]
        pictures.animation(frames, self.folder / 'steps.gif')
        with Image.open(self.folder / 'steps.gif') as moving:
            self.assertEqual(moving.size, (900, 562))             # no wider than the guide needs
            self.assertEqual(moving.n_frames, 4)
            self.assertEqual(moving.info.get('loop'), 0)
            durations = []
            for k in range(4):
                moving.seek(k)
                durations.append(moving.info['duration'])
                x = round((100 + 300 * k + 20) * 900 / 1280)
                self.assertGreater(sum(moving.convert('RGB').getpixel((x, 150))), 600, f'the mark of picture {k}')
            self.assertEqual(durations, [pictures.FRAME_MS] * 3 + [pictures.FRAME_MS * 2])      # the last one stays longer
            self.assertLessEqual(len(moving.getcolors() or []), pictures.ANIMATION_COLOURS)
        with Image.open(self.folder / 'steps.png') as still:
            self.assertEqual(still.size, (900, 562))              # the still picture has the animation's size: nothing jumps
            self.assertGreater(sum(still.convert('RGB').getpixel((round(120 * 900 / 1280), 150))), 600)
        self.assertLessEqual((self.folder / 'steps.gif').stat().st_size, pictures.ANIMATION_BYTES)

    def test_pictures_of_different_sizes_stand_in_one_frame(self):
        frames = [raw(self.folder, 'short', (800, 400), (10, 20, 30), (100, 100)), raw(self.folder, 'tall', (800, 600), (10, 20, 30), (0, 500))]
        pictures.animation(frames, self.folder / 'grows.gif')
        with Image.open(self.folder / 'grows.gif') as moving:
            self.assertEqual((moving.size, moving.n_frames), ((800, 600), 2))
            self.assertEqual(moving.convert('RGB').getpixel((400, 550)), (10, 20, 30))          # under the short one: its own colour
            moving.seek(1)
            self.assertGreater(sum(moving.convert('RGB').getpixel((20, 520))), 600)

    def test_an_animation_that_is_too_heavy_is_refused(self):
        frames = [raw(self.folder, f'f{k}', (400, 300), (12, 26, 24), (40 * k, 40)) for k in range(3)]
        limit = pictures.ANIMATION_BYTES
        pictures.ANIMATION_BYTES = 200
        self.addCleanup(setattr, pictures, 'ANIMATION_BYTES', limit)
        with self.assertRaises(ValueError) as caught:
            pictures.animation(frames, self.folder / 'heavy.gif')
        self.assertIn('heavy.gif', str(caught.exception))

    def test_the_record_says_what_each_picture_is_and_that_no_pedal_was_there(self):
        folder = self.folder / 'raw'
        folder.mkdir()
        raw(folder, 'editor', (640, 400), (12, 26, 24))
        for k in (1, 2):
            raw(folder, f'steps-frame-{k}', (640, 400), (12, 26, 24), (100 * k, 100))
        made_from = {'tool': 'tools/make_guide_pictures.py', 'pedal': 'simulated'}
        record = pictures.finish(Shots(['editor'], {'steps': ['steps-frame-1', 'steps-frame-2'], 'alone': ['editor']}), folder, self.folder / 'images', made_from)
        there = sorted(p.name for p in (self.folder / 'images').iterdir())
        self.assertEqual(there, ['editor.png', 'pictures.json', 'steps.gif', 'steps.png'])       # one picture is no animation
        self.assertEqual(record, json.loads((self.folder / 'images/pictures.json').read_text(encoding='utf-8')))
        self.assertEqual((record['kind'], record['device_io'], record['hardware_test']), ('bosun-guide-pictures', False, False))
        self.assertEqual(record['made_from'], made_from)
        self.assertEqual(sorted(record['files']), ['editor.png', 'steps.gif', 'steps.png'])
        for name, entry in record['files'].items():
            data = (self.folder / 'images' / name).read_bytes()
            self.assertEqual(entry, {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})

    def test_the_tool_says_what_its_pictures_are(self):
        self.assertIn('not of a pedal', pictures.__doc__)
        self.assertIn('nothing here is a test of hardware or of sound', pictures.__doc__)

    def test_a_view_that_does_not_exist_is_refused_before_anything_is_opened(self):
        shots = pictures.Shots(None, self.folder / 'out')
        with self.assertRaises(ValueError) as caught:
            shots.run(['no-such-view'])
        self.assertIn('no view is called no-such-view', str(caught.exception))

    def test_only_a_local_preview_is_opened(self):
        for base in ('https://localhost:4732', 'http://example.com', 'http://192.168.1.91:8080'):
            with self.assertRaises(ValueError) as caught:
                pictures.Browser('no-such-browser', base)
            self.assertIn('local', str(caught.exception))


@unittest.skipUnless(Image, 'Pillow is not installed')
class TheSimulatedPedal(unittest.TestCase):
    """What the page is given in place of a pedal: nothing of it comes from a device or goes to one."""

    def test_it_has_the_manifest_that_the_firmware_is_built_with(self):
        pedal = pictures.pedal_data()
        self.assertEqual(sorted(pedal['manifest']['plugins']), ['generic_midi', 'kemper_head', 'kemper_player'])
        self.assertIn('captain_bank_step', pedal['manifest']['core_messages'])
        self.assertEqual(pedal['firmware'], json.loads((ROOT / 'editor/package.json').read_text(encoding='utf-8'))['version'])

    def test_its_patches_use_messages_of_the_manifest_and_switches_of_the_pedal(self):
        for model in ('captain10', 'mini6'):
            pedal = pictures.pedal_data(model=model)
            known = {**pedal['manifest']['core_messages'], **pedal['manifest']['plugins']['kemper_player']['messages']}
            self.assertEqual(len(pedal['patches']['live']), 13)
            for patch in pedal['patches']['live'].values():
                self.assertRegex(patch['tft_color'], r'^#[0-9a-f]{6}$')
                for binding in patch['bindings']:
                    self.assertIn(binding['switch'], pedal['hardware']['switches'])
                    for action in binding['actions'].values():
                        for message in action['messages']:
                            self.assertIn(message['type'], known)
            for switch in pedal['devices']['live']['preset_navigation']['switches']:
                self.assertIn(switch, pedal['hardware']['switches'])
        self.assertNotIn('expression', pictures.pedal_data(model='mini6')['devices']['live'])     # the Mini 6 has no expression jacks

    def test_a_new_profile_has_no_patch_and_the_settings_the_firmware_gives_it(self):
        for model in ('captain10', 'mini6'):
            pedal = pictures.pedal_data(new=True, model=model)
            self.assertEqual(pedal['patches']['live'], {})
            self.assertEqual(pedal['active'], 'live')
            wanted = {k: v for k, v in pictures.DEFAULT_DEVICE.items() if k != 'expression' or model == 'captain10'}
            self.assertEqual(pedal['devices']['live'], wanted)
            self.assertNotIn('preset_navigation', pedal['devices']['live'])            # the row of rig switches is not set yet
        self.assertEqual(len(pictures.pedal_data()['patches']['live']), 13)            # the other pictures keep their rigs

    def test_a_pedal_without_a_profile_has_nothing_but_the_firmware(self):
        pedal = pictures.pedal_data(profiles=False, installable=True)
        self.assertEqual((pedal['profiles'], pedal['active'], pedal['patches'], pedal['devices']), ([], '', {}, {}))
        self.assertEqual(len(pedal['host']['installable']), 1)

    def test_the_script_of_the_pedal_asks_no_one_and_keeps_to_the_preview(self):
        script = pictures.PEDAL.read_text(encoding='utf-8')
        for word in ('fetch(', 'XMLHttpRequest', 'WebSocket', 'sendBeacon', 'navigator.', 'import(', 'eval('):
            self.assertNotIn(word, script, word)
        self.assertIn("if (location.protocol !== 'http:') return;", script)
        self.assertEqual(script.count('__DATA__'), 2)                  # once where it says what it is, once where it is put
        self.assertFalse(re.findall(r'https?://', script))

    def test_what_the_installer_and_the_updater_say_is_what_the_program_says(self):
        source = (ROOT / 'editor/src-tauri/src/usb_update.rs').read_text(encoding='utf-8')
        for _, _, message in (*pictures.INSTALLING, *pictures.UPDATING):
            self.assertIn(message, source, message)


if __name__ == '__main__':
    unittest.main()
