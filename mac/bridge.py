import hmac
import json
import re
import os
from pathlib import Path
from queue import Queue, Empty, Full
import secrets
import socket
import socketserver
import struct
import subprocess
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import serial
import connect
from urllib.parse import parse_qs
import transfer
import display
import spotify

ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT.parent / 'private'
PRIVATE.mkdir(mode=0o700, exist_ok=True)
PORT = 47362
HTTP = 47361
settings_path = PRIVATE / 'settings.json'
settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
USB = os.environ.get('STICKY_PORT') or settings.get('port', '')
MAC_NAME = settings.get('mac', '').strip().casefold()
PHONE_NAME = settings.get('iphone', '').strip().casefold()
INTERFACE = settings.get('interface', 'en0')


def is_phone(name):
    return name.casefold() == PHONE_NAME if PHONE_NAME else 'iphone' in name.casefold()



KEYFILE = PRIVATE / 'pair.key'
if not KEYFILE.exists():
    KEYFILE.write_bytes(secrets.token_bytes(32))
KEY = KEYFILE.read_bytes()
assert len(KEY) == 32
usb_seen = wifi_seen = 0
angle = 1
battery = -1
pair_status = ''
peer = ''
frame = None
commands = Queue(10)
credentials = Queue(1)
actions = {b'T': 'toggle', b'N': 'next', b'P': 'previous'}


def start(target, *args):
    threading.Thread(target=target, args=args, daemon=True).start()


actions.update({b'+':'up', b'-':'down', b'D':'devices', b'Q':'quick_switch'})
actions.update({str(i).encode():str(i) for i in range(5)})
menu = None
page = 0
wake = threading.Event()
upcoming = ()
burst_until = fast_until = 0
prefetch = Queue(1)


def warm():
    global upcoming
    while True:
        uid = prefetch.get()
        try:
            result = connect.api('/queue')
            arts = []
            for track in result.get('queue', [])[:2]:
                images = (track.get('album') or {}).get('images') or track.get('images')
                if images and frame and frame['song']['uid'] == uid:
                    arts.append(display.packed_cover(images[0]['url']))
            if frame and frame['song']['uid'] == uid:
                upcoming = tuple(arts)
                print('Prefetched',len(arts))
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            print('Queue unavailable')



def quick_target(devices):
    """Only transfer to a unique matching endpoint, never to a browser."""
    available = [d for d in devices if d.get('id') and not d.get('is_restricted')]
    macs = [d for d in available if d['type'].lower() == 'computer'
            and MAC_NAME and d['name'].casefold() == MAC_NAME]
    phones = [d for d in available if d['type'].lower() == 'smartphone'
              and is_phone(d['name'])]
    active = next((d for d in devices if d.get('is_active')), None)
    if active in phones:
        targets, label = macs, 'MacBook'
    elif active in macs:
        targets, label = phones, 'iPhone'
    else:
        return None, '請先選擇播放裝置'
    if len(targets) != 1:
        return None, ('未見 ' if not targets else '多於一部 ') + label
    return targets[0]['id'], label


def transfer_to(target):
    connect.api('', 'PUT', {'device_ids':[target], 'play':False})


def device_choices(offset):
    devices = connect.api('/devices')['devices']
    rows = [(('使用中 · ' if d['is_active'] else '') + d['name'], d['id'])
            for d in devices if d.get('id') and not d.get('is_restricted')]
    if not rows:
        return [('沒有可用裝置', None)]
    if len(rows) <= 5:
        return rows
    start = offset if offset < len(rows) else 0
    return rows[start:start+4] + [('下一頁' if start+4 < len(rows) else '第一頁', 'more')]


def perform(action):
    global menu, page
    if action == 'close_menu':
        menu = None
        return
    if action == 'quick_switch':
        if menu is not None:
            menu = None
            return
        if not connect.auth:
            action = 'devices'
        else:
            target, label = quick_target(connect.api('/devices')['devices'])
            if target:
                transfer_to(target)
                print('Transfer requested', label)
            else:
                print('Quick switch unavailable', label)
                menu = [(label,None), ('請開啟 Spotify',None), ('返回',None)]
            return
    if action == 'devices':
        if menu is not None:
            menu = None
        elif connect.auth:
            page = 0
            menu = device_choices(page)
        else:
            menu = [('Spotify Connect', None), ('請在 Mac 預覽頁', None),
                    ('登入 Spotify', None), ('', None), ('返回', None)]
        return
    if action.isdigit():
        if menu is None:
            action = 'toggle'
        else:
            idx = int(action)
            if idx >= len(menu):
                return
            target = menu[idx][1]
            if target == 'more':
                page = page+4 if menu[idx][0] == '下一頁' else 0
                menu = device_choices(page)
                return
            if target:
                transfer_to(target)
            menu = None
            return
    if connect.auth:
        connect.control(action)
    else:
        spotify.command(action)


def controls():
    global menu, burst_until, fast_until
    while True:
        action = commands.get()
        if action in ('next','previous'):
            burst_until = time.monotonic()+.32
        try:
            print('Control', action)
            perform(action)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            print('Spotify error', type(exc).__name__)
            menu = [('操作未完成', None), ('請檢查裝置或授權', None), ('返回', None)]
        if action in ('next','previous') and not commands.empty():
            burst_until = time.monotonic()+.32
        fast_until = time.monotonic()+2
        wake.set()


def update():
    global frame, upcoming
    warmed = None
    anchor = 0
    last = None
    retry = 0
    while True:
        wake.clear()
        if time.monotonic() < burst_until:
            wake.wait(burst_until-time.monotonic())
            continue
        if connect.cooldown > time.monotonic():
            wake.wait(connect.cooldown-time.monotonic())
            continue
        try:
            song = connect.player() if connect.auth else spotify.read()
            if connect.auth and not song['uid'] and not song.get('device_type'):
                local = spotify.read()
                if local['uid']:
                    song = dict(local,device='Mac · Spotify')
        except (OSError, ValueError, KeyError):
            if connect.cooldown > time.monotonic():
                continue
            song = spotify.read()
            song['device'] = '連線失敗'
        song['menu'] = menu
        identity = (song['uid'], song['url'], song['title'], song['artist'], song['state'],
                    menu, song.get('device'),song.get('device_type'))
        now = time.monotonic()
        elapsed = now-anchor if song['state']=='playing' else 0
        seek = frame and abs(frame['song']['position']+elapsed-song['position'])>3
        if now < burst_until or wake.is_set():
            continue
        if identity != last or seek or elapsed >= 90 or (retry and time.monotonic() > retry):
            try:
                portrait, vertical = display.render(song)
                landscape, horizontal = display.render(song, False)
                retry = 0
            except (OSError, ValueError, subprocess.SubprocessError):
                song['url'] = ''
                portrait, vertical = display.render(song)
                landscape, horizontal = display.render(song, False)
                retry = time.monotonic() + 15
            data = vertical + horizontal
            crc = zlib.crc32(data)
            if wake.is_set() or time.monotonic() < burst_until:
                continue
            anchor = now
            frame = dict(layers=transfer.split(data),portrait=portrait, landscape=landscape, data=data, crc=crc,
                         kind=b'G', song=song)
            if connect.auth and song['uid'] and song['uid'] != warmed:
                upcoming = ()
                try:
                    prefetch.put_nowait(song['uid'])
                    warmed = song['uid']
                except Full:
                    pass
            last = identity
            print('Frame', hex(crc), song['state'],song.get('device_type'))
        delay = 2 if song['state']=='playing' else 3
        if song['duration'] and song['state']=='playing' and song['duration']-song['position'] < 3:
            delay = .75
        wake.wait(.45 if time.monotonic()<fast_until else delay if connect.auth else .65)


def packet(kind, data):
    return b'SMU1' + kind + struct.pack('<I', zlib.crc32(data)) + data


def usb_writer(link, closed):
    try:
        send_updates(link, closed)
    except (OSError, serial.SerialException):
        closed.set()


def send_updates(link, closed):
    last_sent = 0
    deadline = 0
    while not closed.wait(.05):
        if time.monotonic() - usb_seen > 4:
            continue
        try:
            data = credentials.get_nowait()
        except Empty:
            data = None
        if data:
            link.write(packet(b'C', data))
            data = None
            closed.wait(2)
            continue
        current = frame
        if not current or board_wifi or time.monotonic()-wifi_seen < 2 or board_crc == current['crc']:
            continue
        if current['crc'] == last_sent and time.monotonic() < deadline:
            continue
        raw = current['data']
        compressed = zlib.compress(raw, level=3)
        if len(compressed) < len(raw):
            stream = b'SMU1' + current['kind'].lower() + struct.pack('<II', current['crc'], len(compressed)) + compressed
        else:
            stream = packet(current['kind'], raw)
        link.write(stream)
        print('USB sent', hex(current['crc']), len(stream))
        last_sent = current['crc']
        deadline = time.monotonic()+3


board_crc = 0
board_wifi = False


def usb():
    if not USB:
        return
    global usb_seen, angle, pair_status, board_crc, board_wifi, battery
    while True:
        closed = threading.Event()
        try:
            with serial.Serial(USB, 921600, timeout=.2, write_timeout=8, exclusive=True) as link:
                usb_seen = 0
                start(usb_writer, link, closed)
                while not closed.is_set():
                    line = link.read_until(b'\n', 512).strip()
                    if line.startswith(b'SM CMD ') and line[7:] in actions:
                        commands.put(actions[line[7:]])
                    elif line.startswith(b'SM BAT '):
                        battery = int(line.split()[2])
                    elif line.startswith(b'SM READY '):
                        _, _, crc, rotation, network = line.split()
                        board_crc = int(crc, 16)
                        board_wifi = network == b'1'
                        angle = int(rotation)
                        usb_seen = time.monotonic()
                    elif line.startswith(b'SM CONFIG'):
                        print(line.decode(errors='replace'))
                        pair_status = '已儲存，等待 Wi-Fi 連線' if line.endswith(b'OK') else '設定儲存失敗'
                    elif b'sta ip:' in line:
                        print('Station', line.split(b'sta ip:')[-1].decode(errors='replace'))
                    elif b'wifi:state:' in line:
                        print('Station transition', line.split(b'wifi:state:')[-1].decode(errors='replace'))
                    elif b'Backtrace:' in line or b'sticky_display:' in line or b'phone_volume:' in line or b'BLE GAP AUTH' in line or b'music:' in line or b'rejected' in line or b'panic' in line:
                        print(line.decode(errors='replace'))
        except (OSError, ValueError, serial.SerialException):
            time.sleep(.5)
        finally:
            closed.set()
            usb_seen = 0
            time.sleep(1)


class Remote(socketserver.StreamRequestHandler):
    timeout = 6

    def handle(self):
        global wifi_seen, angle, peer, pair_status, battery
        stream = transfer.Stream()
        try:
            while True:
                challenge = secrets.token_bytes(16)
                self.wfile.write(challenge)
                request = self.rfile.read(54)
                if len(request) != 54:
                    return
                expected = hmac.digest(KEY, challenge + request[:22], 'sha256')
                if not hmac.compare_digest(expected, request[22:]):
                    return
                nonce, action, crc, capabilities = struct.unpack('<16scIB', request[:22])
                angle = capabilities & 3
                if time.monotonic()-wifi_seen > 6:
                    print('Wi-Fi connected', self.client_address[0])
                peer = self.client_address[0]
                wifi_seen = time.monotonic()
                pair_status = ''
                current = frame
                song = current['song'] if current else {}
                phone_volume = (capabilities & 0x80 and action in (b'+', b'-')
                                and (song.get('device_type') or '').lower() == 'smartphone'
                                and is_phone(song.get('device','')))
                if phone_volume:
                    print('Wi-Fi requests iPhone Bluetooth volume', actions[action])
                elif action in actions:
                    print('Wi-Fi command', actions[action])
                    commands.put(actions[action])
                elif action[0] >= 128:
                    reading = action[0] - 128
                    battery = reading if reading <= 100 else -1
                reply = b'-'
                if phone_volume:
                    reply = b'U' if action == b'+' else b'L'
                elif current and capabilities & 0x40:
                    reply = stream.reply(current,crc,upcoming)
                elif current and current['crc'] != crc:
                    print('Wi-Fi sent', hex(current['crc']))
                    reply = current['kind'] + current['data']
                wire = reply
                if reply[:1] in (b'A',b'Z',b'X'):
                    wire = reply[:1]+struct.pack('<I',len(reply)-1)+reply[1:]
                    print('Frame TX',reply[:1],len(wire))
                self.wfile.write(wire + hmac.digest(KEY, nonce + reply, 'sha256'))
        except OSError:
            return


def beacon():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while True:
            if time.monotonic() - wifi_seen > 5:
                interfaces = subprocess.run(['/sbin/ifconfig', INTERFACE], capture_output=True, text=True)
                targets = re.findall(r'broadcast ([0-9.]+)', interfaces.stdout)
                for address in targets or ['255.255.255.255']:
                    try:
                        sock.sendto(b'StickyMusic1', (address, PORT))
                    except OSError as error:
                        print('Local discovery', error)
            time.sleep(2)


def info():
    now = time.monotonic()
    return dict(authorized=bool(connect.auth), usb=now-usb_seen < 6, wifi=peer if now-wifi_seen < 6 else '',
                angle=angle, message=pair_status, battery=battery if now-max(wifi_seen, usb_seen)<6 else -1,
                version=frame['crc'] if frame else 0,
                song=frame['song'] if frame else {})


class Preview(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, body, mime='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get('Host') == f'127.0.0.1:{HTTP}'

    def do_GET(self):
        if not self.valid_host():
            return self.send_error(403)
        path = self.path.split('?')[0]
        if path == '/':
            self.respond((ROOT / 'index.html').read_bytes(), 'text/html; charset=utf-8')
        elif path == '/callback':
            try:
                connect.finish(parse_qs(self.path.partition('?')[2]))
                commands.put('close_menu')
                self.send_response(303)
                self.send_header('Location','/')
                self.end_headers()
            except (ValueError, KeyError, OSError):
                self.send_error(400, 'Spotify authorization failed')
        elif path == '/state':
            self.respond(json.dumps(info()).encode())
        elif path in ('/portrait', '/landscape') and frame:
            self.respond(display.battery_overlay(frame[path[1:]], info()['battery']), 'image/png')
        else:
            self.send_error(404)

    def do_POST(self):
        global pair_status
        if not self.valid_host() or self.headers.get('X-Sticky') != '1':
            return self.send_error(403)
        try:
            size = int(self.headers['Content-Length'])
            if not 0 < size <= 1024:
                raise ValueError()
            values = json.loads(self.rfile.read(size))
            if self.path == '/login' and re.fullmatch('[a-zA-Z0-9]{32}', values['client']):
                return self.respond(json.dumps({'url':connect.begin(values['client'])}).encode())
            if self.path == '/control' and values['action'] in actions.values():
                commands.put(values['action'])
            elif self.path == '/wifi':
                ssid = values['ssid'].encode()
                password = values['password'].encode()
                if not info()['usb'] or not 1 <= len(ssid) <= 32 or not 8 <= len(password) <= 63:
                    raise ValueError()
                if b'\0' in ssid + password or credentials.full():
                    raise ValueError()
                credentials.put_nowait(struct.pack('32s64s32s', ssid, password, KEY))
                pair_status = '等待 USB 寫入'
            else:
                raise ValueError()
        except (ValueError, KeyError, TypeError, AttributeError, Full):
            return self.respond(b'{}', status=400)
        self.respond(b'{}')


if __name__ == '__main__':
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    server = ThreadingHTTPServer(('127.0.0.1', HTTP), Preview)
    remote = socketserver.ThreadingTCPServer(('', PORT), Remote)
    for job in (controls, update, warm, usb, remote.serve_forever, beacon):
        start(job)
    print(f'Sticky Music http://127.0.0.1:{HTTP}')
    server.serve_forever()
