"""The pictures and the short animations of the guide (docs/guide/images), made with the Bosun App itself and a simulated pedal.

The editor's Stage preview (editor/vite.stage-preview.config.ts) runs the real App and the real Stage in a browser, with a shim
in place of the desktop host. tools/guide_simulated_pedal.js answers that shim as a MIDI Captain with Bosun would, with a few
profiles, rigs and settings, and with the manifest that firmware/cmake/build_manifest.py makes for the firmware. Each picture is
one view of the App in a headless Edge or Chrome, cut to the part that matters; an animation is a few such pictures in a row, as a
GIF, with its first picture beside it as a still one.

Offline: no device is opened, nothing is sent to a pedal, a Kemper or a Raspberry Pi, and the page asks no service for anything.
The pictures are of the App and of a simulated pedal, not of a pedal, and nothing here is a test of hardware or of sound.
Needs Pillow and websockets, and the editor's dependencies (npm install in editor/) for the preview.

Usage, from the repository root:
    python -B tools/make_guide_pictures.py --output build/guide-pictures
    python -B tools/make_guide_pictures.py --output build/guide-pictures-2 --only stage,patches
    python -B tools/make_guide_pictures.py --output build/guide-pictures-3 --base http://localhost:4732
Without --base the tool starts the preview itself and stops it at the end. The pictures are in OUTPUT/images, with
OUTPUT/images/pictures.json, which says what each was made from; they go to docs/guide/images by hand, after a look.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
EDITOR = ROOT / 'editor'
PEDAL = Path(__file__).with_name('guide_simulated_pedal.js')
BROWSERS = (r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe', r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
            r'C:\Program Files\Google\Chrome\Application\chrome.exe', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
            'microsoft-edge', 'google-chrome', 'chromium', 'chromium-browser')

DESKTOP = (1120, 720)                   # the window of the App in the pictures
PHONE = (412, 800)                      # a phone upright
STAND = ROOT / 'bosun-stand/final_stand/images/rear_tilted.png'       # the CAD preview of Bosun Stand: a picture that is there already
TABLET = (1180, 720)                    # Stage, as on a tablet across
PI_BAR = (1920, 440)                    # the wide HDMI panel of the Raspberry Pi
ANIMATION_WIDTH = 900                   # an animation is at most this wide
ANIMATION_COLOURS = 64
ANIMATION_BYTES = 300_000               # and at most this heavy: the guide is to stay light
FRAME_MS = 1800
PHONE_AGENT = ('Mozilla/5.0 (Linux; Android 16; Pixel 8 Pro) AppleWebKit/537.36 (KHTML, like Gecko) '
               'Chrome/140.0.0.0 Mobile Safari/537.36')
DESKTOP_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36'


def require(ok, message):
    if not ok:
        raise ValueError(message)


# -- the simulated pedal's contents ------------------------------------------------------------------------------------------

CHANNEL = 1
EFFECTS = (('1', 'A', '#3b82f6'), ('2', 'B', '#f97316'), ('3', 'Mod', '#a855f7'), ('4', 'Delay', '#22c55e'))      # switch, Kemper slot, LED
# The rigs of the Kemper profile: a name, what its four effect switches are called, and which effects are on when it loads.
RIGS = {
    1: (('ACOUSTIC', ('COMP', 'EQ', 'CHORUS', 'DELAY'), ('A',)),
        ('CLEAN', ('COMP', 'BOOST', 'CHORUS', 'DELAY'), ('A', 'Mod')),
        ('CRUNCH', ('COMP', 'DRIVE', 'PHASER', 'DELAY'), ('B',)),
        ('HEAVY', ('GATE', 'DRIVE', 'FLANGER', 'DELAY'), ('A', 'B')),
        ('LEAD', ('COMP', 'BOOST', 'CHORUS', 'DELAY'), ('B', 'Delay'))),
    2: (('FUNK', ('COMP', 'WAH', 'PHASER', 'DELAY'), ('A',)),
        ('BLUES', ('COMP', 'DRIVE', 'TREMOLO', 'DELAY'), ('B',)),
        ('ROCK', ('GATE', 'DRIVE', 'CHORUS', 'DELAY'), ('A', 'B')),
        ('AMBIENT', ('COMP', 'SHIMMER', 'CHORUS', 'DELAY'), ('Mod', 'Delay')),
        ('SOLO', ('COMP', 'BOOST', 'PITCH', 'DELAY'), ('B', 'Delay'))),
    3: (('JAZZ', ('COMP', 'EQ', 'CHORUS', 'DELAY'), ()),
        ('COUNTRY', ('COMP', 'BOOST', 'TREMOLO', 'DELAY'), ('A', 'Delay')),
        ('METAL', ('GATE', 'DRIVE', 'FLANGER', 'DELAY'), ('A', 'B'))),
}
BANK_COLOURS = {'1': '#6fd99b', '2': '#5aa9ff', '3': '#f5b14c'}
# The settings of a profile as the firmware makes them (firmware/src/config.c), and what this player has set up.
DEFAULT_DEVICE = {
    'version': 1, 'long_press_ms': 600, 'double_tap_window_ms': 250, 'auto_momentary_on_hold': True, 'auto_momentary_ms': 500,
    'long_press_actions': {}, 'autosave': {'enabled': False, 'debounce_ms': 2000}, 'leds': {'brightness': 64, 'dim': 4},
    'tft': {'brightness': 80, 'rotation': 180, 'boot_logo_seconds': 2, 'screensaver_minutes': 0, 'screensaver_effect': 'mix'},
    'shortcuts': {'hold_seconds': 2, 'bluetooth_pairing': [], 'wifi_toggle': []},
    'expression': [{'jack': jack, 'enabled': False, 'invert': False, 'calibration': {'min': 300, 'max': 65200}, 'curve': 'linear',
                    'message': {'type': 'cc', 'channel': 1, 'cc': 11, 'value': 0}} for jack in (1, 2)],
}
CAPTAIN = {'model': 'captain10', 'name': 'MIDI Captain', 'configured': True, 'switches': ['1', '2', '3', '4', 'up', 'A', 'B', 'C', 'D', 'down'],
           'rows': [['1', '2', '3', '4', 'up'], ['A', 'B', 'C', 'D', 'down']], 'led_count': 30, 'expression_jacks': 2,
           'models': ['captain10', 'mini6']}
HUB = {'name': 'bosun', 'host': 'bosun.local', 'tcp_port': 9876}


def version():
    return json.loads((EDITOR / 'package.json').read_text(encoding='utf-8'))['version']


def manifest():
    """The manifest as the firmware sends it: made by the firmware's own builder from the schemas of the repository."""
    spec = importlib.util.spec_from_file_location('bosun_build_manifest', ROOT / 'firmware/cmake/build_manifest.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    core, plugins, _ = module.manifest_values(ROOT)
    return {'core_messages': core, 'plugins': plugins}


def toggle(switch, label, colour, kind, **target):
    message = lambda value: {'type': kind, **target, 'value': value, 'channel': CHANNEL}
    return {'switch': switch, 'mode': 'latched', 'label': label, 'led': {'on': colour},
            'actions': {'toggle_on': {'messages': [message('on')]}, 'toggle_off': {'messages': [message('off')]}}}


def kemper_patch(bank, slot, name, labels):
    bindings = [toggle(switch, label, colour, 'kemper_effect_toggle', slot=block) for (switch, block, colour), label in zip(EFFECTS, labels)]
    bindings.append({'switch': 'up', 'mode': 'latched', 'label': 'TUNER', 'led': {'on': '#e5e7eb'},
                     'actions': {'toggle_on': {'messages': [{'type': 'kemper_tuner', 'state': 'on', 'channel': CHANNEL}]},
                                 'toggle_off': {'messages': [{'type': 'kemper_tuner', 'state': 'off', 'channel': CHANNEL}]}}})
    return {'name': name, 'tft_color': '#ffffff', 'on_enter': {'messages': [{'type': 'kemper_rig', 'bank': bank, 'rig': slot, 'channel': CHANNEL}]},
            'bindings': bindings}


def pedal_data(connected=True, present=True, connection=None, hub=False, profiles=True, storage=None, theme='dark', bridge=False,
               firmware=None, hub_version=None, installable=False, model='captain10', profiler=False, free=(), new=False):
    """What the simulated pedal holds and what the simulated host sees, for one page.

    free: switches of the first rig of bank 3 that are left without a binding, for the pictures of a binding being made.
    new: the Kemper profile as the welcome leaves it: no patch yet, and the settings the firmware gives a new profile."""
    release, plugins = version(), manifest()
    hardware = dict(CAPTAIN) if model == 'captain10' else {**CAPTAIN, 'model': 'mini6', 'name': 'MIDI Captain Mini 6', 'switches': ['1', '2', '3', 'A', 'B', 'C'],
                                                            'rows': [['1', '2', '3'], ['A', 'B', 'C']], 'led_count': 18, 'expression_jacks': 0}
    there = set(hardware['switches'])
    live = {f'{bank}/{slot}': kemper_patch(bank, slot, name, labels) for bank, rigs in RIGS.items() for slot, (name, labels, _) in enumerate(rigs, 1)}
    for patch in live.values():
        patch['bindings'] = [b for b in patch['bindings'] if b['switch'] in there]
    live['3/1']['bindings'] = [b for b in live['3/1']['bindings'] if b['switch'] not in free]
    synth = {f'1/{slot}': {'name': name, 'tft_color': '#ffffff', 'on_enter': {'messages': [{'type': 'pc', 'channel': 2, 'program': program}]}, 'bindings': []}
             for slot, (name, program) in enumerate((('PIANO', 0), ('ORGAN', 16), ('STRINGS', 48)), 1)}
    kind = 'kemper_head' if profiler else 'kemper_player'
    device = json.loads(json.dumps(DEFAULT_DEVICE))
    navigation = {'A': 1, 'B': 2, 'C': 3, 'D': 4, 'down': 5} if model == 'captain10' else {'A': 1, 'B': 2, 'C': 3}
    device.update({'midi_channel': CHANNEL, 'rigs_per_bank': 5, 'bank_count': 3,
                   'kemper': {'wah_pedal_volume': True, **({'generation': 'MK2', 'mode': 'performance'} if profiler else {})},
                   'preset_navigation': {'switches': navigation, 'bank_colors': BANK_COLOURS}})
    device['tft']['layout'] = plugins['plugins'][kind]['default_layout']
    if hardware['expression_jacks']:
        device['expression'][0].update(enabled=True, message={'type': 'kemper_wah', 'value': 0, 'channel': CHANNEL})
    else:
        del device['expression']
    if new:
        live, device = {}, json.loads(json.dumps(DEFAULT_DEVICE))
        if not hardware['expression_jacks']:
            del device['expression']
    synth_device = json.loads(json.dumps(DEFAULT_DEVICE))
    synth_device.update({'rigs_per_bank': 3, 'bank_count': 1})
    local = {'BOSUN_ONBOARDED': '1', 'BOSUN_SESSION': None, 'BOSUN_THEME': theme, 'BOSUN_UI_SCALE': '1', 'BOSUN_STAGE_THEME': None,
             'BOSUN_STAGE_BANK_SELECTION': None, 'BOSUN_SETLISTS_V1': None, 'BOSUN_SNIPPETS_V1': None, 'BOSUN_SETUP': None, 'BOSUN_KEMPER_SETUP': None,
             'BOSUN_PENDING_UPDATE': None,
             'BOSUN_CONNECTION': json.dumps(connection or {'mode': 'network' if hub else 'usb', 'host': HUB['host'] if hub else '', 'port': '9876',
                                                          'btAddress': '', 'btName': ''})}
    local.update(storage or {})
    return {
        'connected': connected, 'present': present, 'firmware': firmware or release, 'hardware': hardware, 'manifest': plugins, 'defaultDevice': DEFAULT_DEVICE,
        'profiles': [{'id': 'live', 'name': 'Live', 'kind': kind, 'color': '#6fd99b'},
                     {'id': 'synth', 'name': 'Rehearsal synth', 'kind': 'generic_midi', 'color': '#5aa9ff'}] if profiles else [],
        'active': 'live' if profiles else '',
        'patches': {'live': live, 'synth': synth} if profiles else {},
        'devices': {'live': device, 'synth': synth_device} if profiles else {},
        'rigs': {name: {block: 'on' if block in on else 'off' for _, block, _ in EFFECTS} for rigs in RIGS.values() for name, _, on in rigs},
        'hub': {'info': {'version': hub_version or release, 'pi_update': True, 'bluetooth': {'pairing': 240, 'clients': 0},
                         'wifi': {'mode': 'hotspot', 'ssid': 'Bosun Stage'}},
                'wifi': {'supported': True, 'mode': 'hotspot', 'hotspot': {'ssid': 'Bosun Stage', 'country': 'IT'}, 'client': {'ssid': None},
                         'connected': True, 'busy': False, 'error': None}} if hub else None,
        'host': {'port': 'COM7', 'release': release, 'hubs': [HUB], 'kemper': 'Profiler Player', 'captain': 'Bosun MIDI Captain',
                 'bundled': {'schema': 1, 'board': 'midi-captain-rp2040', 'release': release, 'family': 'native', 'firmware_version': release,
                             'flash_bytes': 8388608, 'firmware_sha256': hashlib.sha256(release.encode()).hexdigest()},
                 'piPackage': {'size': 3_412_345, 'sha256': hashlib.sha256(('pi' + release).encode()).hexdigest()},
                 'installable': [{'id': 'captain-1', 'label': 'Factory USB device - confirm your MIDI Captain - COM5 - E66138935F6A8C2B', 'port': 'COM5'}]
                 if installable else [],
                 'bluetooth': [{'address': 'B8:27:EB:BC:54:31', 'name': 'bosun', 'bosun': True},
                               {'address': 'AC:3E:B1:52:07:9D', 'name': 'Pixel Buds Pro', 'bosun': False},
                               {'address': '00:1B:66:C4:2A:10', 'name': 'Car audio', 'bosun': False}],
                 'bridge': {'active': bridge, 'kemper_port': 'Profiler Player' if bridge else None, 'pedal_port': 'Bosun MIDI Captain' if bridge else None},
                 'replies': {}},
        'storage': local,
    }


# -- the browser -------------------------------------------------------------------------------------------------------------

def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def find_browser(given=None):
    for candidate in ([given] if given else BROWSERS):
        found = candidate if Path(candidate).is_file() else shutil.which(candidate)
        if found:
            return str(found)
    raise ValueError('no Edge or Chrome was found: name one with --browser')


class Browser:
    """A headless Edge or Chrome with one page, driven through its debugging port. It may open the preview's address only."""

    def __init__(self, executable, base):
        host = urlparse(base)
        require(host.scheme == 'http' and host.hostname in ('127.0.0.1', 'localhost'), 'the preview is a local one: http://localhost:PORT')
        from websockets.sync.client import connect          # needed only where a page is opened
        self.base, self.profile, self.errors, self.scripts, self.serial = base.rstrip('/'), tempfile.mkdtemp(prefix='bosun-guide-'), [], [], 0
        port = free_port()
        self.process = subprocess.Popen([executable, '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars', '--force-color-profile=srgb',
                                         f'--remote-debugging-port={port}', f'--user-data-dir={self.profile}', 'about:blank'],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        target, deadline = None, time.monotonic() + 20
        while target is None:
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=2) as reply:
                    target = next((t for t in json.loads(reply.read()) if t.get('type') == 'page'), None)
            except OSError:
                pass
            if target is None:
                require(time.monotonic() < deadline, 'the browser did not open its debugging port')
                time.sleep(0.2)
        self.socket = connect(target['webSocketDebuggerUrl'], max_size=None, open_timeout=10)
        for domain in ('Page', 'Runtime', 'Network'):
            self.call(domain + '.enable')

    def call(self, method, params=None):
        self.serial += 1
        self.socket.send(json.dumps({'id': self.serial, 'method': method, 'params': params or {}}))
        while True:
            message = json.loads(self.socket.recv(timeout=60))
            if message.get('id') == self.serial:
                require('error' not in message, f'{method}: {message.get("error")}')
                return message.get('result', {})
            if message.get('method') == 'Runtime.exceptionThrown':
                self.errors.append(message['params']['exceptionDetails'].get('exception', {}).get('description', 'a script error'))
            elif message.get('method') == 'Network.requestWillBeSent':
                url = message['params']['request']['url']
                if not url.startswith((self.base + '/', 'data:', 'blob:', 'about:')) and url != self.base:
                    self.errors.append(f'the page asked for {url}')

    def evaluate(self, expression):
        result = self.call('Runtime.evaluate', {'expression': expression, 'awaitPromise': True, 'returnByValue': True})
        require('exceptionDetails' not in result, f'{expression[:120]}: {result.get("exceptionDetails", {}).get("exception", {}).get("description")}')
        return result['result'].get('value')

    def wait(self, expression, what, seconds=15):
        deadline = time.monotonic() + seconds
        while not self.evaluate(f'!!({expression})'):
            require(time.monotonic() < deadline, f'waited {seconds} s for {what}')
            time.sleep(0.1)

    def size(self, width, height, phone=False):
        self.call('Emulation.setDeviceMetricsOverride', {'width': width, 'height': height, 'deviceScaleFactor': 1, 'mobile': phone})
        self.call('Emulation.setTouchEmulationEnabled', {'enabled': phone, 'maxTouchPoints': 1})
        self.call('Emulation.setUserAgentOverride', {'userAgent': PHONE_AGENT if phone else DESKTOP_AGENT})

    def open(self, path, pedal, size=DESKTOP, phone=False, still=True):
        """A page of the preview with a pedal of its own: what an earlier page changed is gone."""
        for identifier in self.scripts:
            self.call('Page.removeScriptToEvaluateOnNewDocument', {'identifier': identifier})
        self.size(*size, phone=phone)
        self.call('Emulation.setEmulatedMedia', {'features': [{'name': 'prefers-reduced-motion', 'value': 'reduce' if still else 'no-preference'}]})
        source = PEDAL.read_text(encoding='utf-8').replace('__DATA__', json.dumps(pedal))
        self.scripts = [self.call('Page.addScriptToEvaluateOnNewDocument', {'source': source})['identifier']]
        self.call('Page.navigate', {'url': 'about:blank'})
        self.call('Page.navigate', {'url': self.base + path})
        self.wait('document.readyState === "complete" && window.__guidePedal', 'the page')

    def mouse(self, x, y, kind='mouseMoved', **more):
        self.call('Input.dispatchMouseEvent', {'type': kind, 'x': x, 'y': y, **more})

    def click(self, selector, text=None, nth=0):
        """A real click in the middle of an element: the one the selector names (whose text is this, when given), or the one that
        the script after "js:" gives."""
        if selector.startswith('js:'):
            find = f'({selector[3:]})'
        else:
            find = (f'[...document.querySelectorAll({json.dumps(selector)})].filter(e => e.getClientRects().length'
                    + (f' && e.textContent.replace(/\\s+/g, " ").trim() === {json.dumps(text)}' if text is not None else '') + f')[{nth}]')
        self.wait(find, f'{selector} {text or ""}')
        box = self.evaluate(f'(() => {{ const e = {find}; e.scrollIntoView({{block: "nearest"}}); const r = e.getBoundingClientRect(); '
                            'return [r.left + r.width / 2, r.top + r.height / 2]; })()')
        self.mouse(*box)
        self.mouse(*box, kind='mousePressed', button='left', clickCount=1)
        self.mouse(*box, kind='mouseReleased', button='left', clickCount=1)
        self.mouse(0, 0)
        time.sleep(0.25)

    def choose(self, selector, value):
        """An option of a list: the list that the selector (or the script after "js:") names gets this value, as if it was picked."""
        find = f'({selector[3:]})' if selector.startswith('js:') else f'document.querySelector({json.dumps(selector)})'
        self.wait(find, selector)
        self.evaluate(f'(() => {{ const e = {find}; e.value = {json.dumps(value)}; e.dispatchEvent(new Event("input", {{bubbles: true}})); '
                      'e.dispatchEvent(new Event("change", {bubbles: true})); })()')
        time.sleep(0.25)

    def fill(self, selector, text):
        """The words of a field: what is there is taken away, and this is typed in its place."""
        self.click(selector)
        self.key('a', 'KeyA', modifiers=2)
        self.type(text)
        time.sleep(0.2)

    def type(self, text):
        self.call('Input.insertText', {'text': text})

    def key(self, name, code=None, modifiers=0):
        for kind in ('keyDown', 'keyUp'):
            self.call('Input.dispatchKeyEvent', {'type': kind, 'key': name, 'code': code or name, 'modifiers': modifiers,
                                                 **({'commands': ['selectAll']} if modifiers == 2 and name == 'a' and kind == 'keyDown' else {})})

    def screenshot(self, clip=None):
        params = {'format': 'png', 'captureBeyondViewport': False}
        if clip:
            params['clip'] = {**clip, 'scale': 1}
        return base64.b64decode(self.call('Page.captureScreenshot', params)['data'])

    def close(self):
        try:
            self.socket.close()
        except Exception:               # noqa: BLE001 - the browser is stopped below whatever its socket says
            pass
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        shutil.rmtree(self.profile, ignore_errors=True)


class Preview:
    """The editor's Stage preview: one that runs already (--base), or one started here and stopped at the end."""

    def __init__(self, base=None):
        self.process, self.base = None, base
        if base:
            return
        require((EDITOR / 'node_modules').is_dir(), 'the preview needs the editor\'s dependencies: run "npm install" in editor/, or give --base')
        port = free_port()
        npx = shutil.which('npx') or shutil.which('npx.cmd')
        require(npx, 'npx was not found: the preview is started with Node')
        self.process = subprocess.Popen([npx, 'vite', '--config', 'vite.stage-preview.config.ts', '--port', str(port), '--strictPort'],
                                        cwd=EDITOR, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.base = f'http://localhost:{port}'
        deadline = time.monotonic() + 60
        while True:
            try:
                with urllib.request.urlopen(self.base + '/', timeout=2):
                    return
            except OSError:
                require(self.process.poll() is None and time.monotonic() < deadline, 'the preview did not start')
                time.sleep(0.3)

    def close(self):
        if self.process:
            if sys.platform == 'win32':     # npx is a script: its Node goes with it
                subprocess.run(['taskkill', '/pid', str(self.process.pid), '/t', '/f'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                self.process.terminate()
            self.process.wait(timeout=10)


# -- from the raw pictures to the guide's ------------------------------------------------------------------------------------

def still(source, target):
    """A picture as the guide has it: the same pixels with a palette of 256 colours, which the App's flat colours fit in."""
    image = Image.open(source).convert('RGB')
    image.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(target, optimize=True)


def animation(sources, target):
    """A GIF of the pictures in their order, and its first picture as a still one of the same size beside it. Pictures of different
    sizes (a window that grows) stand at the top left of one frame, on the colour of their own corner."""
    frames = [Image.open(source).convert('RGB') for source in sources]
    scale = min(1.0, ANIMATION_WIDTH / max(f.width for f in frames))
    frames = [f.resize((round(f.width * scale), round(f.height * scale)), Image.Resampling.LANCZOS) if scale < 1 else f for f in frames]
    size = (max(f.width for f in frames), max(f.height for f in frames))
    whole = []
    for f in frames:
        canvas = Image.new('RGB', size, f.getpixel((1, 1)))
        canvas.paste(f, (0, 0))
        whole.append(canvas)
    sheet = Image.new('RGB', (size[0], size[1] * len(whole)))
    for k, f in enumerate(whole):
        sheet.paste(f, (0, k * size[1]))
    palette = sheet.quantize(colors=ANIMATION_COLOURS, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)   # one palette for all
    whole = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in whole]
    whole[0].save(target, save_all=True, append_images=whole[1:], duration=[FRAME_MS] * (len(whole) - 1) + [FRAME_MS * 2], loop=0, optimize=False, disposal=1)
    whole[0].save(target.with_suffix('.png'), optimize=True)
    require(target.stat().st_size <= ANIMATION_BYTES, f'{target.name} is {target.stat().st_size} bytes: more than {ANIMATION_BYTES}')


def finish(shots, raw, images, made_from):
    """The raw pictures as the guide's, and the record of what they were made from."""
    images.mkdir()
    files = {}
    for name in shots.pictures:
        still(raw / f'{name}.png', images / f'{name}.png')
    for name, frames in shots.animations.items():
        if len(frames) > 1:
            animation([raw / f'{f}.png' for f in frames], images / f'{name}.gif')
    for path in sorted(images.iterdir()):
        files[path.name] = {'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    record = {'kind': 'bosun-guide-pictures', 'device_io': False, 'hardware_test': False,
              'what': 'Pictures of the Bosun App and of Stage with a simulated pedal, for the guide.',
              'made_from': made_from, 'animations': {name: len(frames) for name, frames in shots.animations.items()}, 'files': files}
    (images / 'pictures.json').write_text(json.dumps(record, indent=1) + '\n', encoding='utf-8', newline='\n')
    return record


# -- the views ---------------------------------------------------------------------------------------------------------------

NAVIGATION = '[...document.querySelectorAll(".navitem .lbl")].some(e => e.textContent === "Settings")'
BOX = ('(items => { const all = items.flatMap(s => { const v = s.startsWith("js:") ? eval(s.slice(3)) : [...document.querySelectorAll(s)]; '
       'return v == null ? [] : Array.isArray(v) ? v : [v]; }).filter(e => e && e.getClientRects().length).map(e => e.getBoundingClientRect()); '
       'if (!all.length) return null; const x = Math.min(...all.map(r => r.left)), y = Math.min(...all.map(r => r.top)); '
       'return [x, y, Math.max(...all.map(r => r.right)) - x, Math.max(...all.map(r => r.bottom)) - y, innerWidth, innerHeight]; })(%s)')
SETUPS = ('direct', 'android', 'desktop', 'pi', 'pi-display', 'pi-wireless')            # the six setups of the Setup guide, in its order
# What the installer and the updater say at each step (editor/src-tauri/src/usb_update.rs).
INSTALLING = (('backup', 42, 'Saving the complete original firmware and files on this computer'),
              ('writing', 67, 'Installing Bosun and preparing a fresh profile area. Keep USB and power connected.'),
              ('done', 100, 'Bosun installed and storage verified. Create a profile for your Kemper model to finish setup. '
                            'The complete original backup is retained on this computer.'))
UPDATING = (('backup', 0, 'Saving and verifying a complete 8 MiB recovery backup'),
            ('writing', 58, 'Installing firmware; saved settings stay in place'),
            ('done', 100, 'Firmware updated and configuration verified. Recovery backup retained.'))
BACKUP = r'C:\Users\you\AppData\Roaming\com.bosun.app\usb-updates\guide-job\flash-before.bin'


def section(title):
    """The part of Settings or of Maintenance under this heading."""
    return f'js:[...document.querySelectorAll("section h3")].find(h => h.textContent.trim() === {json.dumps(title)})?.closest("section")'


def by_text(selector, text):
    """The element of this kind that is seen and says exactly this."""
    return (f'js:[...document.querySelectorAll({json.dumps(selector)})].find(e => e.getClientRects().length && '
            f'e.textContent.replace(/\\s+/g, " ").trim() === {json.dumps(text)})')


def tile(name):
    """The tile of the patch of this name in the grid."""
    return f'js:[...document.querySelectorAll("button.tile.filled")].find(e => e.querySelector(".tile__name")?.textContent === {json.dumps(name)})'


class Shots:
    def __init__(self, browser, output):
        self.b, self.raw = browser, output / 'raw'
        self.raw.mkdir(parents=True)
        self.pictures, self.animations, self.failed = [], {}, {}

    # -- what every picture needs --------------------------------------------------------------------------------------------
    def shot(self, name, target=None, pad=10, frame_of=None):
        """A picture of the window, or of what the selectors (or the scripts after "js:") name, with a little around it."""
        time.sleep(0.5)
        self.b.mouse(0, 0)
        clip = None
        if target:
            box = self.b.evaluate(BOX % json.dumps([target] if isinstance(target, str) else list(target)))
            require(box and box[2] > 0 and box[3] > 0, f'{name}: nothing to see at {target}')
            x, y = max(0, box[0] - pad), max(0, box[1] - pad)
            clip = {'x': x, 'y': y, 'width': min(box[4], box[0] + box[2] + pad) - x, 'height': min(box[5], box[1] + box[3] + pad) - y}
        (self.raw / f'{name}.png').write_bytes(self.b.screenshot(clip))
        if frame_of:
            self.animations.setdefault(frame_of, []).append(name)
        elif name not in self.pictures:                               # a picture taken again takes the place of the first
            self.pictures.append(name)

    def frame(self, animation, target=None, pad=10):
        self.shot(f'{animation}-frame-{len(self.animations.get(animation, [])) + 1}', target, pad, frame_of=animation)

    def clean(self):
        """No notice in the corner and nothing under the pointer."""
        self.b.evaluate('document.querySelectorAll(".toast__close").forEach(e => e.click())')
        self.b.mouse(0, 0)
        time.sleep(0.3)

    def app(self, size=DESKTOP, **pedal):
        """The App with a pedal of its own, on its first page. It connects by itself as it does for a player, over USB or to the
        Raspberry Pi it was connected to before, so that it knows what it is connected through."""
        self.b.open('/', pedal_data(connected=False, **pedal), size=size)
        self.b.wait(NAVIGATION, 'the App, connected', 30)
        self.settle()

    def settle(self):
        """The App after it connected: the bridge it starts by itself is on, and its notice is gone."""
        time.sleep(1.0)
        if self.b.evaluate('[...document.querySelectorAll("header button")].some(e => /^Bridge (ON|OFF)$/.test(e.textContent.trim()))'):
            self.b.wait('[...document.querySelectorAll("header button")].some(e => e.textContent.trim() === "Bridge ON")', 'the MIDI bridge', 10)
        time.sleep(0.4)
        self.clean()

    def go(self, label):
        self.b.click(f'js:[...document.querySelectorAll(".navitem")].find(e => e.querySelector(".lbl")?.textContent === {json.dumps(label)})')
        time.sleep(0.9)
        self.clean()

    def open_patch(self, name):
        self.go('Patches')
        self.b.click(tile(name))
        self.b.wait('document.querySelector(".editor-tabs")', 'the patch in the editor')
        time.sleep(1.0)
        self.clean()

    def pedal(self, script):
        return self.b.evaluate(f'(pedal => {{ {script} }})(window.__guidePedal)')

    def no_device_actions(self):
        """A view that only looks changes nothing on the pedal."""
        changing = {'PUT_GLOBAL', 'PUT_PATCH', 'PUT_BINDING', 'SAVE_NOW', 'DISCARD', 'DELETE_PATCH', 'SWITCH_PATCH', 'ACTIVATE_SWITCH',
                    'CREATE_PROFILE', 'SWITCH_PROFILE', 'DELETE_PROFILE', 'RENAME_PROFILE', 'SET_HARDWARE', 'REBOOT', 'MORPH_CONTROL'}
        sent = [m['type'] for m in self.b.evaluate('window.__guidePedal.commands') if m['type'] in changing]
        require(not sent, f'the view changed the pedal: {sent}')

    # -- start ---------------------------------------------------------------------------------------------------------------
    def connect(self):
        """The App before it is connected: over USB, and through a Raspberry Pi on the network."""
        self.b.open('/', pedal_data(connected=False, present=False))
        self.b.wait('document.querySelector("main.welcome .card")', 'the connection screen')
        self.shot('connect', 'main.welcome .card', pad=24)
        self.b.click('.connection__modes button', 'Raspberry Pi (network)')
        self.b.click('.connection__discovery button', 'Find Raspberry Pi')
        self.b.wait('document.querySelector(".connection__hubs button")', 'the Raspberry Pi that was found')
        self.b.click('.connection__hubs button')
        self.shot('connect-network', 'main.welcome .card', pad=24)

    def bluetooth(self):
        """Android before it is connected: the Raspberry Pi among the paired Bluetooth devices."""
        self.b.open('/', pedal_data(connected=False, present=False, connection={'mode': 'bluetooth', 'host': '', 'port': '9876', 'btAddress': '', 'btName': ''}),
                    size=PHONE, phone=True)
        self.b.wait('document.querySelector(".connection__hubs button")', 'the paired devices')
        self.b.click('.connection__hubs button')
        self.shot('connect-bluetooth')

    def home(self):
        """Home after the App found the pedal by itself, and the bar at the top."""
        self.b.open('/', pedal_data(connected=False, bridge=True))
        self.b.wait(NAVIGATION, 'the App, connected by itself')
        self.settle()
        self.shot('home')
        self.b.size(960, 600)
        self.shot('topbar', '.app > header', pad=0)

    def setup_guide(self):
        """The Setup guide of the App: the choice, the diagram of each setup, and its five steps."""
        self.app(size=(1280, 1500))
        self.b.click('button.topbtn', 'Setup guide')
        self.b.wait('document.querySelector("dialog[open] .choices")', 'the Setup guide')
        self.shot('setup-guide', 'dialog[open]', pad=0)
        for number, name in enumerate(SETUPS):
            self.b.click('dialog[open] .choices button', nth=number)
            self.b.wait('document.querySelector("dialog[open] figure svg")', f'the diagram of {name}')
            self.shot(f'setup-{name}', 'dialog[open] figure .diagram-scroll', pad=6)
        self.b.choose('dialog[open] .fields select', 'stage')
        self.b.choose('js:[...document.querySelectorAll("dialog[open] .fields select")][1]', 'din')
        self.b.click('dialog[open] .choices button', nth=4)
        self.shot('setup-din', 'dialog[open] figure .diagram-scroll', pad=6)
        self.b.choose('dialog[open] .fields select', 'player')
        self.b.click('dialog[open] .choices button', nth=4)
        self.b.size(1000, 700)
        time.sleep(0.5)
        for step in range(5):
            self.b.click('dialog[open] nav button', nth=step)
            self.b.evaluate('document.querySelectorAll("dialog[open], dialog[open] main").forEach(e => { e.scrollTop = 0; })')
            self.frame('setup-guide-steps', 'dialog[open]', pad=0)
        self.no_device_actions()

    def install(self):
        """The first installation on a Captain with its factory firmware, from the question to "Bosun installed"."""
        self.b.open('/', pedal_data(connected=False, present=False, profiles=False, installable=True), size=(1120, 760))
        self.b.wait('document.querySelector("main.welcome .card")', 'the connection screen')
        self.b.click('button.linkbtn', 'Install firmware →')
        self.b.wait('document.querySelector("dialog[open] select")', 'the Captain in the installer')
        self.frame('install-steps', 'dialog[open]', pad=14)
        self.b.click('js:[...document.querySelectorAll("dialog[open] .models label")][0].querySelector("input")')
        self.b.click('dialog[open] .confirm input')
        self.frame('install-steps', 'dialog[open]', pad=14)
        self.b.click('dialog[open] footer button', 'Continue')
        self.b.wait('document.querySelector("dialog.update-dialog[open]")', 'the first installation')
        self.frame('install-steps', 'dialog[open]', pad=14)
        self.b.click('dialog[open] footer button', 'Install')
        for phase, percent, message in INSTALLING:
            self.pedal(f'pedal.job({json.dumps(phase)}, {percent}, {json.dumps(message)}, {{backup_path: {json.dumps(BACKUP)}}})')
            self.b.wait(f'document.querySelector("dialog[open] [role=status]")?.textContent === {json.dumps(message)}', f'the installer at {phase}')
            self.frame('install-steps', 'dialog[open]', pad=14)

    def first_profile(self):
        """A pedal with Bosun and no profile yet: the welcome, the first profile, and the pedal back with it as its active one."""
        modal = '.modal[role=dialog]'
        self.b.open('/', pedal_data(profiles=False, storage={'BOSUN_ONBOARDED': None}), size=DESKTOP)
        self.b.wait(f'document.querySelector("{modal} h1")', 'the welcome')
        self.settle()
        self.frame('first-profile-steps')
        for _ in range(4):                                            # the welcome, the pedal, its model: on to the profile
            if self.b.evaluate(f'!!document.querySelector("{modal} .form")'):
                break
            self.b.click(f'js:[...document.querySelectorAll("{modal} .actions button")].pop()')
            time.sleep(0.5)
        self.b.wait(f'document.querySelector("{modal} .form")', 'the first profile')
        self.b.choose(f'{modal} .form select', 'kemper_player')
        self.b.fill(f'js:document.querySelector("{modal} .form input[type=text]")', 'Live')
        self.clean()
        self.frame('first-profile-steps')
        self.b.click(f'{modal} .actions button.primary')              # Create profile: the App makes it and switches the pedal to it
        self.b.wait(f'document.querySelector("{modal} h1")?.textContent.trim() === "You\'re all set"', 'the profile, made')
        sent = [m['type'] for m in self.b.evaluate('window.__guidePedal.commands') if m['type'] in ('CREATE_PROFILE', 'SWITCH_PROFILE')]
        require(sent == ['CREATE_PROFILE', 'SWITCH_PROFILE'], f'the welcome makes the profile and switches to it: it sent {sent}')
        self.b.wait('document.querySelector("button.picker .label")?.textContent.trim() === "Live"', 'the pedal back with the profile', 40)
        self.clean()
        self.frame('first-profile-steps')
        self.b.click(f'{modal} .actions button.primary')              # Open Bosun
        self.b.wait(f'!document.querySelector("{modal}")', 'the welcome, closed')
        self.b.wait(NAVIGATION, 'the App with the profile', 40)
        self.settle()
        require(not self.b.evaluate(f'!!document.querySelector("{modal}")'), 'the welcome came up a second time')
        self.go('Home')
        self.frame('first-profile-steps')

    # -- build your sounds ---------------------------------------------------------------------------------------------------
    def profiles(self):
        self.app()
        self.b.click('button.picker')
        self.b.wait('document.querySelector(".panel[role=dialog] .plist")', 'the profiles')
        self.shot('profiles', ['button.picker', '.panel[role=dialog]'], pad=14)
        self.b.click('.panel[role=dialog] button.primary', '+ New profile')
        self.b.wait('document.querySelector(".panel[role=dialog] .createform")', 'the new profile')
        self.b.fill('.createform input', 'Acoustic duo')
        self.clean()
        self.shot('profile-new', ['button.picker', '.panel[role=dialog]'], pad=14)
        self.no_device_actions()

    def patches(self):
        """The grid of patches, and a new patch from an empty place to its tile."""
        self.app()
        self.go('Patches')
        self.shot('patches', 'main.content')
        self.frame('patch-new-steps')
        self.b.click('button.tile.placeholder')
        self.b.wait('document.querySelector(".editor-tabs")', 'the new patch in the editor')
        time.sleep(0.8)
        self.clean()
        self.frame('patch-new-steps')
        self.b.fill('js:[...document.querySelectorAll("main.content label")].find(e => /Patch name/.test(e.textContent))?.querySelector("input")', 'FUSION')
        self.b.key('Tab')
        time.sleep(0.6)
        self.frame('patch-new-steps')
        self.b.click('header.pageHead button.primary', 'Save')
        time.sleep(1.0)
        self.go('Patches')
        self.frame('patch-new-steps')

    def starter_layout(self):
        """A new Kemper profile from an empty grid to three banks of rigs: the starter layout, and what it wrote on the pedal."""
        dialog = '.modal[role=dialog]'
        self.app(new=True)
        self.go('Patches')
        self.b.wait('document.querySelector(".starter-card")', 'the profile without patches')
        self.frame('starter-layout-steps')
        self.b.click('.starter-card button.primary')                  # Starter layout…
        self.b.wait(f'document.querySelector("{dialog} .pedalrow")', 'the starter layout')
        self.b.fill(f'{dialog} .banks input', '3')
        self.b.wait(f'/Creates 15 patches: 3 banks of 5 rigs/.test(document.querySelector("{dialog} .summary")?.textContent.replace(/\\s+/g, " "))',
                    'the three banks')
        self.clean()
        self.shot('starter-layout', dialog, pad=14)
        self.frame('starter-layout-steps')
        self.b.click(f'{dialog} .actions button.primary')              # Create layout
        self.b.wait(f'!document.querySelector("{dialog}")', 'the layout, written', 40)
        self.b.wait('document.querySelectorAll("button.tile.filled").length === 15', 'the fifteen patches')
        made = self.pedal('return {saved: Object.keys(pedal.saved.live).length, drafts: Object.keys(pedal.drafts).length, '
                          'row: pedal.devices.live.preset_navigation.switches, patch: pedal.saved.live["2/4"], current: pedal.current};')
        require(made['saved'] == 15 and made['drafts'] == 0, f'the layout is fifteen saved patches: {made["saved"]} saved, {made["drafts"]} not')
        require(made['row'] == {'A': 1, 'B': 2, 'C': 3, 'D': 4, 'down': 5}, f'the bottom row loads the rigs: {made["row"]}')
        require(made['patch']['on_enter']['messages'] == [{'type': 'kemper_rig', 'bank': 2, 'rig': 4, 'channel': 1}],
                f'a patch loads the rig of its place: {made["patch"]["on_enter"]}')
        require([b['switch'] for b in made['patch']['bindings']] == ['1', '2', '3', '4', 'up'], 'the rig switches are left unbound')
        require(made['current'] == {'bank': 1, 'slot': 1}, f'the pedal is on the first patch: {made["current"]}')
        sent = [m['type'] for m in self.b.evaluate('window.__guidePedal.commands')]
        require(sent.count('PUT_GLOBAL') == 1 and sent.count('PUT_PATCH') == 15 and sent.count('SAVE_NOW') == 15 and 'SWITCH_PATCH' in sent,
                'one write of the settings, fifteen patches each saved, and the pedal switched to the first')
        time.sleep(0.8)
        self.clean()
        self.frame('starter-layout-steps')

    def editor(self):
        """A patch in the editor: the map of the pedal and its switches, and one of them open."""
        self.app(size=(1120, 1800))
        self.open_patch('CLEAN')
        self.shot('editor', 'main.content')
        self.b.click(by_text('main.content button', '2 latched BOOST ▸'))
        time.sleep(0.6)
        self.shot('switch-open', [by_text('main.content button', '2 latched BOOST ▾'), by_text('main.content button', 'Unbind switch 2')], pad=14)

    def quick_setup(self):
        """Quick setup: the recipes, and one of them from the choice of a switch to the binding it makes."""
        self.app(size=(1120, 800), free=('4',))
        self.open_patch('JAZZ')
        self.b.click('.editor-tabs button', 'Quick setup')
        self.b.wait('document.querySelector(".quicksetup")', 'Quick setup')
        self.clean()
        self.shot('quick-setup', ['main.content > p.muted', '.quicksetup'], pad=14)
        self.frame('quick-setup-steps')
        self.b.click('js:[...document.querySelectorAll(".quicksetup .cardhead")].find(e => e.querySelector(".label").textContent === "Tap tempo")')
        self.b.wait('document.querySelector(".quicksetup .card.open select")', 'the recipe')
        self.b.choose('.quicksetup .card.open select', '4')
        self.frame('quick-setup-steps')
        self.b.click('.quicksetup .card.open button.primary', 'Apply')
        time.sleep(1.0)
        self.frame('quick-setup-steps')

    def simulate(self):
        self.app()
        self.go('Editor')
        self.b.click('.editor-tabs button', 'Simulate')
        self.b.wait('document.querySelector(".sim .pedalmap")', 'the simulator')
        self.b.click('.sim .pedalmap button.cell', nth=0)
        self.b.click('.sim .pedalmap button.cell', nth=2)
        self.shot('simulate', 'main.content')

    def settings(self):
        """The parts of Settings, each as its own picture."""
        self.app(size=(1120, 4400))
        self.go('Settings')
        self.b.wait('document.querySelector("section h3")', 'Settings')
        time.sleep(0.8)
        for name, title in (('settings-switches', 'Switch behavior'), ('settings-banks', 'Banks'), ('settings-long-press', 'Global long-press'),
                            ('settings-navigation', 'Preset navigation row'), ('settings-preview', 'Preset preview'), ('settings-tuner', 'Tuner'),
                            ('settings-leds', 'LEDs'), ('settings-display', 'Display'), ('settings-logo', 'Startup logo'),
                            ('settings-expression', 'Expression pedals'), ('settings-kemper', 'Kemper Player target')):
            self.shot(name, section(title), pad=8)
        self.no_device_actions()

    def pi_settings(self):
        """Settings on a Captain behind a Raspberry Pi: the Pi's Wi-Fi and the footswitch shortcuts."""
        self.app(size=(1120, 4800), hub=True)
        self.go('Settings')
        self.b.wait(section('Raspberry Pi Wi-Fi')[3:], 'the Wi-Fi of the Raspberry Pi')
        time.sleep(0.8)
        self.shot('settings-pi-wifi', section('Raspberry Pi Wi-Fi'), pad=8)
        shortcuts = section('Footswitch shortcuts')[3:]
        for number, switch in enumerate(('A', 'B', 'C', 'D')):
            self.b.choose(f'js:[...{shortcuts}.querySelectorAll("select")][{number}]', switch)
        self.shot('settings-shortcuts', section('Footswitch shortcuts'), pad=8)
        self.no_device_actions()

    def screen_layout(self):
        self.app()
        self.go('Screen layout')
        time.sleep(0.6)
        self.shot('screen-layout', 'main.content')
        self.no_device_actions()

    def setlist(self):
        """A setlist from empty to five songs."""
        add = ('js:[...document.querySelectorAll("main.content button")].find(e => e.textContent.trim() === "Add" && '
               'e.parentElement.textContent.replace(/\\s+/g, " ").includes(%s))')
        self.app()
        self.go('Setlist')
        self.b.click('main.content button', '+ New')
        self.b.wait('document.querySelector("main.content input.name-input")', 'the new setlist')
        self.b.fill('main.content input.name-input', 'Friday gig')
        self.b.key('Tab')
        self.frame('setlist-steps')
        for name in ('CLEAN', 'FUNK', 'CRUNCH'):
            self.b.click(add % json.dumps(name))
        self.frame('setlist-steps')
        for name in ('SOLO', 'ACOUSTIC'):
            self.b.click(add % json.dumps(name))
        self.frame('setlist-steps')

    # -- keep it running -----------------------------------------------------------------------------------------------------
    def maintenance(self):
        self.app(size=(1120, 1400))
        self.go('Maintenance')
        time.sleep(0.8)
        self.shot('maintenance', 'main.content')
        self.shot('backup', section('Backup & restore'), pad=8)
        self.shot('pedal-model', section('Pedal model'), pad=8)
        self.no_device_actions()

    def update(self):
        """An update over USB: the offer in the bar at the top, and the window from the question to "Bosun updated"."""
        self.b.open('/', pedal_data(connected=False, firmware='0.8.7'), size=(960, 700))
        self.b.wait(NAVIGATION, 'the App, connected by itself')
        self.settle()
        self.b.wait(by_text('header button', 'Update firmware (USB)')[3:], 'the offer of the update')
        time.sleep(0.8)
        self.clean()
        self.shot('update-offer', '.app > header', pad=0)
        self.b.click('header button', 'Update firmware (USB)')
        self.b.wait('document.querySelector("dialog.update-dialog[open]")', 'the update window')
        self.frame('update-steps', 'dialog[open]', pad=14)
        self.b.click('dialog[open] footer button', 'Update')
        for phase, percent, message in UPDATING:
            self.pedal(f'pedal.job({json.dumps(phase)}, {percent}, {json.dumps(message)}, {{backup_path: {json.dumps(BACKUP)}}})')
            self.b.wait(f'document.querySelector("dialog[open] [role=status]")?.textContent === {json.dumps(message)}', f'the update at {phase}')
            self.frame('update-steps', 'dialog[open]', pad=14)

    def pi_update(self):
        """A Captain behind a Raspberry Pi with an older Bosun: the offer, and the window that it opens."""
        offer = '[...document.querySelectorAll("header button")].find(e => /^Update (Bosun|Raspberry Pi)/.test(e.textContent.trim()))'
        self.app(size=(960, 700), hub=True, firmware='0.8.7', hub_version='0.8.7')
        self.b.wait(offer, 'the offer of the update')
        self.shot('update-pi-offer', '.app > header', pad=0)
        self.b.click('js:' + offer)
        self.b.wait('document.querySelector(".update-dialog[role=dialog]")', 'the update window')
        time.sleep(0.8)
        self.shot('update-pi', '.update-dialog[role=dialog]', pad=14)
        self.no_device_actions()

    def mini6(self):
        self.app(size=(1120, 900), model='mini6')
        self.go('Editor')
        self.b.wait('document.querySelector(".editor-tabs")', 'the patch in the editor')
        time.sleep(0.8)
        self.shot('mini6', 'main.content')
        self.no_device_actions()

    def profiler(self):
        heading = '[...document.querySelectorAll("section h3")].find(h => /PROFILER/.test(h.textContent))'
        self.app(size=(1120, 4800), profiler=True)
        self.go('Settings')
        self.b.wait(heading, 'the PROFILER settings')
        time.sleep(0.8)
        self.shot('settings-profiler', f'js:{heading}.closest("section")', pad=8)
        self.no_device_actions()

    # -- Stage ---------------------------------------------------------------------------------------------------------------
    def stage_open(self, size=PI_BAR, **pedal):
        """Stage of the App with a pedal of its own, in a window of this size."""
        self.app(bridge=True, **pedal)
        self.go('Stage')
        self.b.wait('document.querySelector(".stage__header")', 'Stage')
        self.b.size(*size)
        time.sleep(1.2)
        self.clean()

    def stage(self):
        """Stage in a wide window, and what a tap on a tile does."""
        self.stage_open()
        self.shot('stage')
        self.frame('stage-steps')
        self.b.click('.stage__switch', nth=2)
        time.sleep(0.8)
        self.frame('stage-steps')
        self.b.click('.stage__switch', nth=6)
        time.sleep(1.5)
        self.frame('stage-steps')
        self.b.click('.stage__bank-btn[aria-label="Next bank"]')
        time.sleep(1.5)
        self.frame('stage-steps')

    def stage_pi(self):
        """Stage with a Raspberry Pi: its Bluetooth and Wi-Fi beside the buttons."""
        self.stage_open(hub=True)
        self.b.wait('document.querySelector(".stage__radios")', 'the icons of the Raspberry Pi')
        self.shot('stage-pi')
        self.shot('stage-icons', ['.stage__expression', '.stage__radios', '.stage__controls'], pad=10)

    def stage_bank(self):
        """The grid of banks, and a bank chosen first and its rig after."""
        self.stage_open()
        self.b.click('.stage__bank-readout')
        self.b.wait('document.querySelector(".bank-picker__bank")', 'the grid of banks')
        self.shot('stage-bank')
        self.stage_open(storage={'BOSUN_STAGE_BANK_SELECTION': 'preselect'})
        self.frame('stage-preselect-steps')
        self.b.click('.stage__bank-readout')
        self.b.wait('document.querySelector(".bank-picker__bank")', 'the grid of banks')
        self.frame('stage-preselect-steps')
        self.b.click('.bank-picker__bank', nth=1)
        time.sleep(1.2)
        self.frame('stage-preselect-steps')
        self.b.click('.stage__switch', nth=7)
        time.sleep(1.5)
        self.frame('stage-preselect-steps')

    def stage_tuner(self):
        """The tuner: flat, in tune and sharp."""
        self.stage_open()
        for deviance in (7350, 8192, 8900):
            self.pedal(f'pedal.tuner = "on"; pedal.note = "A"; pedal.deviance = {deviance}; pedal.sendContext()')
            self.b.wait('document.querySelector("dialog.tuner-screen")', 'the tuner')
            time.sleep(0.8)
            self.frame('stage-tuner-steps')
        self.pedal('pedal.tuner = "on"; pedal.note = "E"; pedal.deviance = 8192; pedal.sendContext()')
        time.sleep(0.8)
        self.shot('stage-tuner')

    def stage_morph(self):
        """The Morph bar: unknown, its controls, Morph, and a position."""
        self.stage_open()
        self.frame('stage-morph-steps')
        self.b.click('.morph__toggle')
        time.sleep(0.8)
        self.frame('stage-morph-steps')
        self.b.click(by_text('.morph button', 'Morph'))
        time.sleep(1.0)
        self.frame('stage-morph-steps')
        self.pedal('pedal.morph = Math.round(65 * 127 / 100); pedal.morphRevision += 1; pedal.sendContext()')
        time.sleep(0.8)
        self.frame('stage-morph-steps')
        self.shot('stage-morph', '.morph', pad=8)

    def stage_appearance(self):
        self.stage_open(size=(1280, 900))
        self.b.click('button[aria-label="Stage appearance"]')
        self.b.wait('document.querySelector(".theme-panel")', 'the appearance of Stage')
        time.sleep(0.8)
        self.shot('stage-appearance')

    def stage_shapes(self):
        """Stage on a tablet across and on a phone upright, with smaller text so that whole names show in a still picture."""
        smaller = lambda **scales: {'BOSUN_STAGE_THEME': json.dumps({'version': 2, 'sections': {k: {'scale': v} for k, v in scales.items()}})}
        self.stage_open(size=TABLET, storage=smaller(rigName=0.55, bank=0.55, switchLabel=0.55))
        self.shot('stage-tablet')
        self.stage_open(size=PHONE, storage=smaller(rigName=0.6, bank=0.5, switchLabel=0.45))
        self.shot('stage-phone')

    def android(self):
        """The App on a phone: its first page, and its menu."""
        self.b.open('/', pedal_data(), size=PHONE, phone=True)
        self.b.wait('document.querySelector(".app.mobile .content, .app.mobile main")', 'the App on a phone')
        self.settle()
        self.shot('android-home')
        self.b.click('button.hamburger')
        self.b.wait(NAVIGATION, 'the menu')
        self.shot('android-menu')
        self.no_device_actions()

    def stand(self):
        """Bosun Stand: the picture of its CAD preview, as the repository has it."""
        require(STAND.is_file(), f'{STAND} is not there')
        (self.raw / 'stand.png').write_bytes(STAND.read_bytes())
        self.pictures.append('stand')

    def run(self, only=None):
        views = {'connect': self.connect, 'bluetooth': self.bluetooth, 'home': self.home, 'setup_guide': self.setup_guide, 'install': self.install,
                 'first_profile': self.first_profile, 'profiles': self.profiles, 'patches': self.patches,
                 'starter_layout': self.starter_layout, 'editor': self.editor,
                 'quick_setup': self.quick_setup, 'simulate': self.simulate, 'settings': self.settings, 'pi_settings': self.pi_settings,
                 'screen_layout': self.screen_layout, 'setlist': self.setlist, 'maintenance': self.maintenance, 'update': self.update,
                 'pi_update': self.pi_update, 'mini6': self.mini6, 'profiler': self.profiler, 'stage': self.stage, 'stage_pi': self.stage_pi,
                 'stage_bank': self.stage_bank, 'stage_tuner': self.stage_tuner, 'stage_morph': self.stage_morph,
                 'stage_appearance': self.stage_appearance, 'stage_shapes': self.stage_shapes, 'android': self.android, 'stand': self.stand}
        for name in only or views:
            require(name in views, f'no view is called {name}: ' + ', '.join(views))
            self.b.errors.clear()
            try:
                views[name]()
                require(not self.b.errors, 'the page had errors: ' + ' / '.join(e.split('\n')[0] for e in self.b.errors[:3]))
            except Exception as error:      # noqa: BLE001 - a view that fails is told at the end, and the others are made
                self.failed[name] = str(error)


def editor_tree():
    """Which editor the pictures are of: the tree of editor/ in Git, when the repository is one."""
    try:
        return subprocess.run(['git', 'rev-parse', 'HEAD:editor'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def make(output, base=None, browser=None, only=None):
    output = Path(output).resolve()
    require(output.is_relative_to(ROOT / 'build') and not output.exists(), 'use a fresh directory under build/')
    output.mkdir(parents=True)
    preview = Preview(base)
    page = None
    try:
        page = Browser(find_browser(browser), preview.base)
        shots = Shots(page, output)
        shots.run(only)
    finally:
        if page:
            page.close()
        preview.close()
    made_from = {'tool': 'tools/make_guide_pictures.py', 'editor_version': version(), 'editor_tree': editor_tree(), 'pedal': 'simulated',
                 'preview': 'editor/vite.stage-preview.config.ts'}
    if 'stand' in shots.pictures:
        made_from['copied'] = {'stand.png': STAND.relative_to(ROOT).as_posix() + ' (a CAD preview, not made here)'}
    if shots.failed:
        print(json.dumps({'failed': shots.failed}, indent=1), file=sys.stderr)
    record = finish(shots, shots.raw, output / 'images', made_from)
    print(json.dumps({'kind': record['kind'], 'images': (output / 'images').relative_to(ROOT).as_posix(), 'pictures': len(shots.pictures),
                      'animations': record['animations'], 'failed': shots.failed, 'device_io': False}, indent=1))
    return 1 if shots.failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--output', type=Path, required=True, help='a fresh folder under build/')
    parser.add_argument('--base', help='the address of a Stage preview that runs already (http://localhost:PORT)')
    parser.add_argument('--browser', help='the Edge or Chrome to use')
    parser.add_argument('--only', help='some views only, by their names with commas between')
    args = parser.parse_args(argv)
    try:
        return make(args.output, args.base, args.browser, args.only.split(',') if args.only else None)
    except ValueError as error:
        print(f'make_guide_pictures: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
