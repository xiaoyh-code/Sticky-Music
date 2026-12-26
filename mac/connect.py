"""User-authorized Spotify Connect access for the local companion."""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError

cooldown = 0

TOKEN = Path(__file__).resolve().parents[1] / 'private' / 'spotify.json'
CALLBACK = 'http://127.0.0.1:47361/callback'
pending = None
lock = threading.Lock()
auth = json.loads(TOKEN.read_text()) if TOKEN.exists() else {}


def begin(client):
    global pending
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(24)
    pending = (client, state, verifier, time.monotonic()+600)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    return 'https://accounts.spotify.com/authorize?' + urlencode(dict(
        response_type='code', client_id=client, redirect_uri=CALLBACK,
        scope='user-read-playback-state user-modify-playback-state',
        state=state, code_challenge_method='S256', code_challenge=challenge))


def token(client, **fields):
    global auth
    data = urlencode(dict(client_id=client, **fields)).encode()
    with urlopen('https://accounts.spotify.com/api/token', data, timeout=6) as response:
        result = json.load(response)
    result['client'] = client
    result['expiry'] = time.time() + result['expires_in'] - 60
    result.setdefault('refresh_token', fields.get('refresh_token'))
    tmp = TOKEN.with_suffix('.tmp')
    tmp.write_text(json.dumps(result))
    os.chmod(tmp, 0o600)
    tmp.replace(TOKEN)
    auth = result


def finish(params):
    global pending
    with lock:
        if not pending or not secrets.compare_digest(params['state'][0], pending[1]) or time.monotonic()>pending[3]:
            raise ValueError()
        client, _, verifier, _ = pending
        pending = None
        token(client, grant_type='authorization_code', code=params['code'][0],
              redirect_uri=CALLBACK, code_verifier=verifier)


def api(path='', method='GET', body=None):
    global cooldown
    if time.monotonic() < cooldown:
        raise OSError('Spotify rate limit')
    try:
        return _api(path, method, body)
    except HTTPError as error:
        if error.code == 429:
            seconds = error.headers.get('Retry-After','')
            cooldown = time.monotonic()+max(1,int(seconds) if seconds.isdigit() else 30)
        raise


def _api(path, method, body):
    with lock:
        if auth['expiry'] < time.time():
            token(auth['client'], grant_type='refresh_token', refresh_token=auth['refresh_token'])
        headers = {'Authorization': 'Bearer '+auth['access_token'], 'Content-Type':'application/json'}
    request = Request('https://api.spotify.com/v1/me/player'+path,
                      data=json.dumps(body).encode() if body else None, headers=headers, method=method)
    with urlopen(request, timeout=5) as response:
        # Player commands acknowledge success with either plain text or no body.
        # urlopen raises HTTPError for failed commands. Only queries need JSON.
        if method != 'GET' or response.status == 204:
            return {}
        return json.load(response)


def player():
    state = api()
    track = state.get('item') or {}
    device = state.get('device') or {}
    images = (track.get('album') or {}).get('images') or track.get('images') or [{}]
    return dict(state='playing' if state.get('is_playing') else 'paused',
                title=track.get('name') or 'Spotify',
                artist=', '.join(a['name'] for a in track.get('artists', [])),
                url=images[0].get('url',''), position=(state.get('progress_ms') or 0)/1000,
                duration=track.get('duration_ms',0)/1000, uid=track.get('uri',''),
                device=device.get('name') or '選擇裝置', device_type=device.get('type'))


def control(action):
    if action in ('up','down'):
        device = api().get('device') or {}
        if not device.get('supports_volume') or device.get('volume_percent') is None:
            raise ValueError('volume unavailable')
        volume = device['volume_percent'] + (5 if action=='up' else -5)
        api('/volume?volume_percent='+str(max(0,min(100,volume))), 'PUT')
    elif action == 'toggle':
        state = api()
        path = '/pause' if state.get('is_playing') else '/play'
        device_id = (state.get('device') or {}).get('id')
        if device_id:
            path += '?' + urlencode({'device_id': device_id})
        api(path, 'PUT')
    else:
        api('/'+action, 'POST')
