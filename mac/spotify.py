import subprocess
import threading

SCRIPT = """
if application "Spotify" is not running then return ""
tell application "Spotify"
    set t to current track
    set AppleScript's text item delimiters to ASCII character 31
    return {player state as text, (get name of t), (get artist of t), (get artwork url of t), (get player position), (get duration of t), (get id of t)} as text
end tell
"""
actions = {'toggle': 'playpause', 'previous': 'previous track', 'next': 'next track'}
lock = threading.Lock()


def run(script):
    with lock:
        return subprocess.check_output(['osascript', '-e', script], timeout=4, text=True,
                                       stderr=subprocess.DEVNULL).strip()


def command(action):
    if action in ('up', 'down'):
        delta = 5 if action == 'up' else -5
        run(f"""
        tell application "Spotify"
            set targetVolume to (sound volume) + ({delta})
            if targetVolume > 100 then set targetVolume to 100
            if targetVolume < 0 then set targetVolume to 0
            set sound volume to targetVolume
        end tell
        """)
        return
    if action not in actions:
        raise ValueError('Unknown playback command')
    if action == 'previous':
        # Spotify restarts the current song when playback is past the intro.
        # Allow the app to finish seeking before checking its track ID.
        run("""
        tell application "Spotify"
            set originalID to id of current track
            set originalPosition to player position
            previous track
            if originalPosition > 2 then
                delay 0.65
                if (id of current track is originalID) and (player position < 2) then
                    previous track
                end if
            end if
        end tell
        """)
        return
    run('tell application "Spotify" to ' + actions[action])


def read():
    try:
        state, title, artist, url, pos, duration, uid = run(SCRIPT).split(chr(31))
        return dict(state=state, title=title, artist=artist, url=url, position=float(pos.replace(',', '.')),
                    duration=float(duration)/1000, uid=uid)
    except (ValueError, subprocess.SubprocessError):
        return dict(state='offline', title='Spotify', artist='請在 Mac 開啟歌曲', url='', position=0, duration=0, uid='')
