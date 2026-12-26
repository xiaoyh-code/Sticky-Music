"""Standalone USB + Wi-Fi display exercise. Stop bridge first. No Spotify commands."""
import socketserver
import time
import zlib
import bridge as b
import transfer


def make(song):
    data = b''.join(b.display.render(song,p)[1] for p in (True,False))
    return dict(data=data,crc=zlib.crc32(data),kind=b'G',song=song,layers=transfer.split(data))


if __name__=='__main__':
    s=b.spotify.read()
    if not s['url']:
        s=b.connect.player()
    print('Artwork',bool(s['url']))
    paused=make(dict(s,state='paused',position=42,duration=240,device='Sticky Test'))
    playing=make(dict(s,state='playing',position=46,duration=240,device='Sticky Test'))
    print('Layers',bool(paused['layers']),bool(playing['layers']))
    socketserver.ThreadingTCPServer.allow_reuse_address=True
    socketserver.ThreadingTCPServer.daemon_threads=True
    remote=socketserver.ThreadingTCPServer(('',b.PORT),b.Remote)
    for job in (b.usb,remote.serve_forever,b.beacon):
        b.start(job)
    for _ in range(240):
        if b.info()['wifi'] and b.info()['usb']: break
        time.sleep(.2)
    print('Ready',bool(b.info()['wifi']),b.info()['usb'])
    # Send the original uncompressed pair, prefetch the real artwork, then
    # time a cached cover change and alternating UI-only deltas.
    placeholder=make(dict(paused['song'],url=''))
    b.upcoming=(paused['layers'][0],)
    b.frame=dict(placeholder,layers=None)
    for _ in range(120):
        if b.board_crc == placeholder['crc']: break
        time.sleep(.2)
    time.sleep(3)
    b.frame=paused
    time.sleep(4)
    for i in range(14):
        b.frame=playing if i%2==0 else paused
        time.sleep(2.4)
    time.sleep(8)
