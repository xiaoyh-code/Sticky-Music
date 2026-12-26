"""Render one image for both the browser and the Sticky 2-bit canvas."""
from functools import lru_cache
from glob import glob
from io import BytesIO
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

PING = next(iter(glob('/System/Library/AssetsV2/com_apple_MobileAsset_Font*/*.asset/AssetData/PingFang.ttc')), None)


@lru_cache(maxsize=128)
def font(size, bold=False, lang='latin'):
    if lang == 'ko':
        return ImageFont.truetype('/System/Library/Fonts/AppleSDGothicNeo.ttc', size, index=6 if bold else 0)
    if lang == 'cjk':
        if PING:
            return ImageFont.truetype(PING, size, index=8 if bold else 0)
        return ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', size)
    return ImageFont.truetype('/System/Library/Fonts/HelveticaNeue.ttc', size, index=int(bold))


def label(draw, text, top, maximum, bold=True, lines=2, x=478, width=292):
    lang = 'latin'
    if any('\uac00' <= ch <= '\ud7a3' for ch in text):
        lang = 'ko'
    elif any(ord(ch) >= 0x3000 for ch in text):
        lang = 'cjk'
    for size in range(maximum, 19, -2):
        face = font(size, bold, lang)
        parts = []
        rest = text.strip()
        while rest and len(parts) < lines:
            end = min(40, len(rest))
            while end > 1 and face.getlength(rest[:end]) > width:
                end -= 1
            space = rest.rfind(' ', 0, end + 1)
            if end < len(rest) and space > end // 2:
                end = space
            parts.append(rest[:end].strip())
            rest = rest[end:].strip()
        if not rest:
            break
    if rest:
        last = parts[-1]
        while face.getlength(last + '…') > width:
            last = last[:-1]
        parts[-1] = last + '…'
    for line in parts:
        draw.text((x, top), line, 0, face, anchor='lt')
        top += int(size * 1.12)
    return top


@lru_cache(maxsize=6)
def artwork(url):
    if not url.startswith(('https://i.scdn.co/', 'https://image-cdn-ak.spotifycdn.com/',
                           'https://image-cdn-fa.spotifycdn.com/', 'https://mosaic.scdn.co/')):
        return None
    raw = subprocess.check_output(['curl', '-fsS', '--max-time', '6', '--max-filesize', '8000000', url])
    with Image.open(BytesIO(raw)) as image:
        return ImageOps.fit(image.convert('L'), (432, 432), method=Image.Resampling.LANCZOS)


@lru_cache(maxsize=12)
def cover(url):
    image = artwork(url)
    if image is None:
        image = Image.new('L', (432, 432), 0)
        draw = ImageDraw.Draw(image)
        for r in range(198, 64, -9):
            draw.ellipse((216-r, 216-r, 216+r, 216+r), outline=85, width=2)
        draw.ellipse((150, 150, 282, 282), fill=255)
        draw.ellipse((203, 203, 229, 229), fill=0)
        return image
    palette = Image.new('P', (1, 1))
    palette.putpalette([v for v in (0, 85, 170, 255) for _ in range(3)])
    return image.convert('RGB').quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG).convert('L')


def pack(pixels):
    return ((pixels[:, ::4] << 6) | (pixels[:, 1::4] << 4) |
            (pixels[:, 2::4] << 2) | pixels[:, 3::4]).tobytes()


def packed_cover(url):
    return pack(np.asarray(cover(url), dtype=np.uint8)//85)


def stamp(seconds):
    return f'{int(seconds)//60}:{int(seconds)%60:02}'


@lru_cache(maxsize=12)
def controls_layer(portrait, state, device):
    frame = Image.new('L', (480, 800) if portrait else (800, 480), 255)
    draw = ImageDraw.Draw(frame)
    playing = state == 'playing'
    status = {'playing': 'NOW PLAYING', 'paused': 'PAUSED', 'stopped': 'STOPPED'}.get(state, 'OFFLINE')
    if portrait:
        left, right, bar, cx, cy, span = 26, 454, 636, 240, 734, 142
    else:
        left, right, bar, cx, cy, span = 480, 766, 288, 624, 399, 104
        draw.line((478, 83, 770, 83), 0, 2)
    sy = 35 if portrait else 52
    for i, height in enumerate((12, 26, 18, 32, 12)):
        x = left + i * 7
        draw.rounded_rectangle((x, sy-height//2, x+3, sy+height//2), 2, fill=0)
    header = device or '裝置'
    if portrait:
        header = status + ' · ' + header
    face = font(18 if portrait else 16, True, 'cjk')
    width = 255 if portrait else 112
    while header and face.getlength(header) > width:
        header = header[:-1]
    draw.text((left+44, sy), header, 0, face, anchor='lm')
    arrow = left + 50 + round(face.getlength(header))
    draw.polygon([(arrow,sy-3),(arrow+12,sy-3),(arrow+6,sy+4)],fill=0)
    for direction in (-1, 1):
        x = cx + span*direction
        draw.polygon([(x-17*direction, cy-18), (x-17*direction, cy+18), (x+10*direction, cy)], fill=0)
        draw.line((x+14*direction, cy-18, x+14*direction, cy+18), 0, 6)
    draw.ellipse((cx-48, cy-48, cx+48, cy+48), fill=0)
    if playing:
        for x in (cx-16, cx+6):
            draw.rounded_rectangle((x, cy-20, x+10, cy+20), 2, fill=255)
    else:
        draw.polygon([(cx-11, cy-22), (cx-11, cy+22), (cx+23, cy)], fill=255)
    return frame


def render(song, portrait=True):
    # Preserve the device header and buttons across track changes. The
    # progress indicator has its own clock independent of the artwork.
    frame = controls_layer(portrait, song['state'], song.get('device')).copy()
    frame.paste(cover(song['url']), (24, 68 if portrait else 24))
    draw = ImageDraw.Draw(frame)
    if portrait:
        left, right, bar = 26, 454, 636
        y = label(draw, song['title'], 518, 32, x=24, width=432)
        label(draw, song['artist'], y+5, 24, False, 1, 24, 432)
    else:
        left, right, bar = 480, 766, 288
        y = label(draw, song['title'], 112, 44)
        label(draw, song['artist'], y+9, 26, False, 1)
    if song.get('menu'):
        top = 68 if portrait else 24
        draw.rectangle((24, top,455,top+431), fill=255, outline=0, width=2)
        for i, (name, _) in enumerate(song['menu']):
            row = top + i*432//5
            if i:
                draw.line((40,row,439,row),0,2)
            if name:
                label(draw,name,row+28,26,True,1,46,382)
    pos = song['position']
    duration = song['duration']
    head = left + round(min(1, max(0, pos / max(duration, 1))) * (right-left))
    draw.line((left, bar, right, bar), 0, 2)
    draw.line((left, bar, head, bar), 0, 7)
    draw.ellipse((head-7, bar-7, head+7, bar+7), fill=0)
    draw.text((left, bar+15), stamp(pos), 0, font(20), anchor='lt')
    draw.text((right, bar+15), stamp(round(duration)), 0, font(20), anchor='rt')
    pixels = ((np.asarray(frame).astype(np.uint16) + 42) // 85).astype(np.uint8)
    png = BytesIO()
    Image.fromarray(pixels * 85).save(png, 'PNG')
    return png.getvalue(), pack(pixels)


# Same 5x7 glyphs and scale as the firmware Canvas (Seeed dashboard font).
GLYPHS = dict(zip('0123456789%-', [
    '3e5149453e', '00427f4000', '4261514946', '2141454b31', '1814127f10',
    '2745454539', '3c4a494930', '0171090503', '3649494936', '064949291e',
    '2313086462', '0808080808']))


@lru_cache(maxsize=4)
def battery_overlay(png, level):
    image = Image.open(BytesIO(png))
    draw = ImageDraw.Draw(image)
    right, y = (456, 35) if image.width == 480 else (768, 52)
    label = f'{level}%' if 0 <= level <= 100 else '--%'
    start = right - 41 - 18 * len(label)
    for i, char in enumerate(label):
        for col, bits in enumerate(bytes.fromhex(GLYPHS[char])):
            for row in range(7):
                if bits & (1 << row):
                    x, top = start + 18*i + 3*col, y-10 + 3*row
                    draw.rectangle((x, top, x+2, top+2), 0)
    draw.rectangle((right-34, y-10, right-4, y+10), outline=0, width=2)
    draw.rectangle((right-3, y-4, right-1, y+4), 0)
    if level > 0:
        draw.rectangle((right-30, y-6, right-31+(level*23+99)//100, y+6), 0)
    result = BytesIO()
    image.save(result, 'PNG')
    return result.getvalue()
