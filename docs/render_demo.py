"""Generate both screenshots offline using the app's renderer and fictional metadata."""
from pathlib import Path
import sys
from unittest.mock import patch
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mac'))
import display

art = Image.new('L', (432,432), 170)
draw = ImageDraw.Draw(art)
draw.ellipse((153,41,343,231),255)
for layer, shade in enumerate((85,0)):
    for x in range(432):
        y = 105 + layer*98 + abs(x-100-205*layer)*.47
        draw.line((x,int(y),x,432), shade)
for i in range(38):
    y = 270 + i*4
    draw.line((0,y,431,y),85 if i % 3 else 170)
    w = 44-i + (i*17)%24
    draw.line((241-w,y,241+w,y),255,2)
song = dict(state='playing', device='MacBook', url='', title='Low Tide', artist='Paper Harbour',
            position=72, duration=210)
with patch.object(display,'cover',return_value=art):
    for portrait in (True,False):
        png,_=display.render(song,portrait)
        Path(__file__).with_name('portrait.png' if portrait else 'landscape.png').write_bytes(
            display.battery_overlay(png,84))
