"""Render the documentation screenshots of the Raspberry Pi connection and
settings screens from the actual App, and of the Pi's Stage, in headless Edge.

Uses the local Vite Stage preview config: its index mounts the real App with
the Tauri shim, its stage-preview.html the shared Stage the Pi kiosk shows.
Every reply comes from the isolated page fixtures below. No hardware
connection and no device actions. Start the preview server first:

    cd editor && npx vite --config vite.stage-preview.config.ts
    python tools/rpi-hub/tests/browser_docs_screenshots.py

Writes into docs/ui-test-screenshots/:
  app-bluetooth-connection.png       Android: Raspberry Pi (Bluetooth), paired devices
  settings-footswitch-shortcuts.png  Settings: Footswitch shortcuts
  settings-pi-wifi.png               Settings: Raspberry Pi Wi-Fi (Pi session)
  stage-status-icons.png             Pi Stage on the 1920x440 HDMI bar: Bluetooth
                                     with the pairing badge, and the Pi's hotspot
"""

import argparse
import asyncio
import base64
import json
from pathlib import Path
import socket
import subprocess
import tempfile
from urllib.parse import urlparse

from browser_stage_bank_picker import capture, mouse, wait_for
from browser_stage_layout import fixture
from browser_stage_transition import EDGE, CdpSession, cdp_socket, cleanup_browser_profile

OUTPUT = Path(__file__).resolve().parents[3] / "docs" / "ui-test-screenshots"
SETTINGS_HEIGHT = 4000
ANDROID_UA = ("Mozilla/5.0 (Linux; Android 16; Pixel 8 Pro) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0.0.0 Mobile Safari/537.36")
DESKTOP_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")

# __CONNECTION__ and __CONNECTED__ are replaced per screenshot.
BOOTSTRAP = r"""(() => {
  localStorage.setItem('BOSUN_ONBOARDED', '1');
  localStorage.removeItem('BOSUN_SESSION');
  localStorage.setItem('BOSUN_CONNECTION', JSON.stringify(__CONNECTION__));
  localStorage.setItem('BOSUN_THEME', 'dark');
  localStorage.setItem('BOSUN_UI_SCALE', '1');
  const peer = window.__docsPeer = {commands:[], connected:__CONNECTED__};
  const profile = {id:'live',name:'Live',kind:'kemper_player',active:true};
  const patches = [1,2].flatMap(bank => [1,2,3,4,5].map(slot => ({bank,slot,name:'CLEAN'})));
  const labels = ['-','-','FLANG','-','BOOST','ACOUSTIC','CLEAN','CRUNCH','HEAVY','LEAD'];
  const patch = {name:'CLEAN',bindings:['1','2','3','4','up','A','B','C','D','down'].map((sw,index) =>
    ({switch:sw,mode:'latched',label:labels[index],actions:{},led:{on:'#3b82f6'}}))};
  const device = {version:1,long_press_ms:600,double_tap_window_ms:250,auto_momentary_on_hold:true,
    auto_momentary_ms:500,long_press_actions:{},autosave:{enabled:false,debounce_ms:2000},
    leds:{brightness:64,dim:4},
    tft:{brightness:80,rotation:180,boot_logo_seconds:2,screensaver_minutes:0,screensaver_effect:'mix'},
    shortcuts:{hold_seconds:2,bluetooth_pairing:['A','B'],wifi_toggle:['C','D']}};
  peer.push = message => {
    window.__stageInbox = [...(window.__stageInbox || []), JSON.stringify(message)];
    window.__stageDoorbell?.();
  };
  window.__stageInvoke = command => {
    if (command === 'is_connected') return peer.connected;
    if (command === 'tcp_connect' || command === 'bt_connect') { peer.connected = true; return null; }
    if (command === 'disconnect') { peer.connected = false; return null; }
    if (command === 'bt_list_devices') return [
      {address:'B8:27:EB:BC:54:31',name:'bosun-hub',bosun:true},
      {address:'AC:3E:B1:52:07:9D',name:'Pixel Buds Pro',bosun:false},
      {address:'00:1B:66:C4:2A:10',name:'Car audio',bosun:false}];
    if (['list_ports','tcp_list_ports','discover_hubs'].includes(command)) return [];
    if (command === 'midi_bridge_status') return {active:false,kemper_port:null,pedal_port:null};
    return null;
  };
  window.__stageCommand = message => {
    peer.commands.push(message);
    let reply;
    switch (message.type) {
      case 'GET_DEVICE_INFO': reply = {type:'DEVICE_INFO',fw:'0.8.8',device:'MIDI Captain',profile:'live',
        current:{bank:1,slot:1},stage_input:true,screensaver:true,shortcuts:true,boot_logo:'default',
        reboot_modes:['normal','bootloader']}; break;
      case 'LIST_PROFILES': reply = {type:'PROFILE_LIST',profiles:[profile],active:'live'}; break;
      case 'GET_MANIFEST': reply = {type:'MANIFEST',core_messages:[],plugins:[]}; break;
      case 'LIST_PATCHES': reply = {type:'PATCH_LIST',patches}; break;
      case 'GET_GLOBAL': reply = {type:'GLOBAL',profile:'live',device}; break;
      case 'GET_DIRTY': reply = {type:'DIRTY',patches:[]}; break;
      case 'GET_PATCH': reply = {type:'PATCH',active_profile:'live',bank:message.bank,slot:message.slot,patch}; break;
      case 'GET_CONTEXT': reply = {type:'CONTEXT',context:{bank:1,slot:1,kemper_rig_name:'CLEAN'}}; break;
      case 'HUB_INFO': reply = {type:'HUB_INFO',version:'0.8.8'}; break;
      case 'HUB_BOOT_LOGO': reply = {type:'HUB_BOOT_LOGO',supported:true,custom:false,early:'unavailable'}; break;
      case 'HUB_WIFI': reply = {type:'HUB_WIFI',supported:true,mode:'hotspot',
        hotspot:{ssid:'Bosun Stage',country:'IT'},client:{ssid:null},connected:true,busy:false,error:null}; break;
      default: reply = {type:'ACK'};
    }
    setTimeout(() => peer.push({...reply,id:message.id}), 5);
  };
})()"""


async def page(cdp, base, *, connection, connected, width, height, android):
    await cdp.command('Emulation.setDeviceMetricsOverride', {
        'width':width,'height':height,'deviceScaleFactor':2 if android else 1,'mobile':android})
    await cdp.command('Emulation.setTouchEmulationEnabled', {'enabled':android,'maxTouchPoints':1})
    await cdp.command('Emulation.setUserAgentOverride', {'userAgent':ANDROID_UA if android else DESKTOP_UA})
    init = BOOTSTRAP.replace('__CONNECTION__', json.dumps(connection)).replace(
        '__CONNECTED__', 'true' if connected else 'false')
    installed = await cdp.command('Page.addScriptToEvaluateOnNewDocument', {'source':init})
    await cdp.command('Page.navigate', {'url':base + '/'})
    return installed['identifier']


async def section(cdp, title, path, scale):
    """Capture the Settings section headed `title`, cropped to its box. The
    page runs in a viewport tall enough to show all of Settings unscrolled:
    Settings scrolls inside the App's own container, not the document."""
    finder = ("[...document.querySelectorAll('section h3')].find(h => h.textContent.trim() === "
              + json.dumps(title) + ")")
    await wait_for(cdp, '!!' + finder, title + ' section')
    await asyncio.sleep(.3)
    box = await cdp.evaluate("(() => { const r = " + finder + ".closest('section').getBoundingClientRect();"
                             " return {x:r.x, y:r.y, width:r.width, height:r.height, bottom:r.bottom}; })()")
    assert box['bottom'] <= SETTINGS_HEIGHT, ('Section below the viewport; raise SETTINGS_HEIGHT', title, box)
    pad = 8
    shot = await cdp.command('Page.captureScreenshot', {'format':'png','clip':{
        'x':max(0, box['x'] - pad),'y':max(0, box['y'] - pad),
        'width':box['width'] + 2 * pad,'height':box['height'] + 2 * pad,'scale':scale}})
    path.write_bytes(base64.b64decode(shot['data']))


# What the hub reports while the pairing window has 4 minutes left and the Pi
# runs its own hotspot (HUB frames, tools/rpi-hub/bosun_hub/hub.py).
STAGE_RADIOS = {'bluetooth': {'pairing': 240, 'clients': 0},
                'wifi': {'mode': 'hotspot', 'ssid': 'Bosun-RPi3'}}


async def pi_stage(cdp, base, path):
    """The Pi kiosk's Stage at the HDMI bar's 1920x440, with reduced motion as
    on the Pi, showing the hub's Bluetooth and Wi-Fi status icons."""
    await cdp.command('Emulation.setDeviceMetricsOverride', {
        'width':1920,'height':440,'deviceScaleFactor':1,'mobile':False})
    await cdp.command('Emulation.setTouchEmulationEnabled', {'enabled':False,'maxTouchPoints':1})
    await cdp.command('Emulation.setUserAgentOverride', {'userAgent':DESKTOP_UA})
    await cdp.command('Emulation.setEmulatedMedia', {'features':[{'name':'prefers-reduced-motion','value':'reduce'}]})
    init = ("localStorage.removeItem('BOSUN_STAGE_THEME');"
            "window.__docsPeer = {commands:[]};"
            "window.__stageCommand = message => { window.__docsPeer.commands.push(message); };"
            "window.__stagePreviewTitle = 'CLEAN';"
            "window.__stagePreviewRadios = " + json.dumps(STAGE_RADIOS) + ";")
    installed = await cdp.command('Page.addScriptToEvaluateOnNewDocument', {'source':init})
    try:
        await cdp.command('Page.navigate', {'url':base + '/stage-preview.html'})
        await wait_for(cdp, "!!document.querySelector('.stage__radios')", 'Stage status icons')
        await asyncio.sleep(.3)
        await fixture(cdp, 'WAH', bpm=120)
        names = await cdp.evaluate("[...document.querySelectorAll('.stage__radio')].map(el => el.getAttribute('aria-label'))")
        assert names == ['Bluetooth on, pairing open 4 min', 'Hotspot Bosun-RPi3'], names
        assert await cdp.evaluate("document.querySelector('.stage__radio-badge').textContent") == '4m'
        assert await cdp.evaluate("document.documentElement.scrollWidth <= 1920 && document.documentElement.scrollHeight <= 440")
        # The same frame of the border beam every time.
        await cdp.evaluate("document.getAnimations().forEach(a => { a.pause(); a.currentTime = 1200; })")
        await cdp.command('Input.dispatchMouseEvent', {'type':'mouseMoved','x':0,'y':0})
        await capture(cdp, path)
    finally:
        await cdp.command('Page.removeScriptToEvaluateOnNewDocument', {'identifier':installed['identifier']})
        await cdp.command('Emulation.setEmulatedMedia', {'features':[]})


async def device_actions(cdp):
    return await cdp.evaluate("window.__docsPeer.commands.filter(m => ['PUT_GLOBAL','ACTIVATE_SWITCH',"
                              "'SWITCH_PATCH','PUT_PATCH','SAVE_NOW'].includes(m.type) || "
                              "(m.type === 'HUB_WIFI' && m.action && m.action !== 'status'))")


async def run(args):
    parsed = urlparse(args.base)
    if parsed.hostname not in ('127.0.0.1', 'localhost') or parsed.scheme != 'http':
        raise ValueError('Only an isolated local preview server is allowed')
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    profile = tempfile.TemporaryDirectory(prefix='bosun-docs-shots-')
    browser = subprocess.Popen([args.edge, '--headless=new', '--disable-gpu', '--no-first-run',
        '--hide-scrollbars', '--remote-debugging-port=' + str(port), '--user-data-dir=' + profile.name,
        'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cdp, error = None, None
    try:
        cdp = CdpSession(await cdp_socket(port, args.base))
        await cdp.command('Page.enable')
        await cdp.command('Runtime.enable')

        # 1. Android, not connected: Raspberry Pi (Bluetooth) with the paired devices.
        script = await page(cdp, args.base, connected=False, width=412, height=760, android=True,
                            connection={'mode':'bluetooth','host':'','port':'9876','btAddress':'','btName':''})
        await wait_for(cdp, "!!document.querySelector('.connection__hubs')", 'Paired Bluetooth devices')
        await mouse(cdp, '.connection__hubs button')
        await wait_for(cdp, "document.querySelector('.connection__hubs button').getAttribute('aria-pressed') === 'true'",
                       'Raspberry Pi selected')
        await cdp.command('Input.dispatchMouseEvent', {'type':'mouseMoved','x':0,'y':0})
        await asyncio.sleep(.3)
        await capture(cdp, out / 'app-bluetooth-connection.png')
        assert not await cdp.evaluate("window.__docsPeer.commands.length"), 'Connection screen sent a command'
        await cdp.command('Page.removeScriptToEvaluateOnNewDocument', {'identifier':script})
        print('PASS app-bluetooth-connection.png', flush=True)

        # 2 and 3. Desktop on a Pi network session: Settings sections.
        script = await page(cdp, args.base, connected=True, width=1280, height=SETTINGS_HEIGHT, android=False,
                            connection={'mode':'network','host':'bosun-hub.local','port':'9876',
                                        'btAddress':'','btName':''})
        await wait_for(cdp, "[...document.querySelectorAll('.navitem .lbl')].some(el => el.textContent === 'Settings')",
                       'App navigation')
        await asyncio.sleep(.3)
        await cdp.evaluate("[...document.querySelectorAll('.navitem')].find(el => "
                           "el.querySelector('.lbl')?.textContent === 'Settings').click()")
        await section(cdp, 'Footswitch shortcuts', out / 'settings-footswitch-shortcuts.png', 1)
        print('PASS settings-footswitch-shortcuts.png', flush=True)
        await section(cdp, 'Raspberry Pi Wi-Fi', out / 'settings-pi-wifi.png', 1)
        print('PASS settings-pi-wifi.png', flush=True)
        actions = await device_actions(cdp)
        assert not actions, ('Screenshots must not change the pedal or the Pi', actions)
        await cdp.command('Page.removeScriptToEvaluateOnNewDocument', {'identifier':script})

        # 4. The Pi's Stage with its Bluetooth and Wi-Fi status icons.
        await pi_stage(cdp, args.base, out / 'stage-status-icons.png')
        actions = await device_actions(cdp)
        assert not actions, ('Screenshots must not change the pedal or the Pi', actions)
        print('PASS stage-status-icons.png', flush=True)
        print('PASS all documentation screenshots; isolated fixture, zero device actions', flush=True)
    except BaseException as exc:
        error = exc
        if cdp:
            try:
                print(await cdp.evaluate("({body:document.body.innerText.slice(0, 2000),"
                                         "commands:window.__docsPeer?.commands})"), flush=True)
            except Exception:  # noqa: BLE001 - diagnostics only
                pass
        raise
    finally:
        if cdp:
            await cdp.close()
        browser.terminate()
        try:
            browser.wait(timeout=5)
        except subprocess.TimeoutExpired:
            browser.kill()
            browser.wait(timeout=5)
        await cleanup_browser_profile(profile, primary_error=error)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='http://localhost:4732')
    parser.add_argument('--edge', default=EDGE)
    parser.add_argument('--output', default=str(OUTPUT))
    asyncio.run(run(parser.parse_args()))
