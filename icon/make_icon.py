"""Draws the app icon and writes app.ico, icon.svg and the Windows resource that puts it in the .exe."""
import io, struct, pathlib
from playwright.sync_api import sync_playwright
from PIL import Image
root = pathlib.Path(__file__).resolve().parent.parent
def svg(px):
    # An arcade stick seen from above: ball top on the left, buttons on the right.
    if px <= 24:
        btn = [(166, 96), (222, 96), (166, 160), (222, 160)]
        r, stick = 23, '<circle cx="78" cy="128" r="50" fill="#fff"/>'
    else:
        btn = [(146, 108), (186, 94), (226, 100), (146, 160), (186, 146), (226, 152)]
        r, stick = 16.5, '<circle cx="75" cy="128" r="45" fill="none" stroke="#fff" stroke-width="12"/><circle cx="75" cy="128" r="25" fill="#fff"/>'
    b = ''.join(f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y in btn)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="{px}" height="{px}"><rect x="2" y="2" width="252" height="252" rx="54" fill="#ec008c"/>{stick}<g fill="#fff">{b}</g></svg>'
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
png = {}
with sync_playwright() as p:
    pg = p.chromium.launch().new_page()
    for s in sizes:
        pg.set_viewport_size({'width': s, 'height': s})
        pg.set_content(f'<style>*{{margin:0}}svg{{display:block}}</style>{svg(s)}')
        png[s] = pg.screenshot(omit_background=True)
(root / 'icon' / 'icon.svg').write_text(svg(256))
def dib(b):  # small sizes as plain bitmaps, which every part of Windows can read
    im = Image.open(io.BytesIO(b)).convert('RGBA'); w, h = im.size
    r, g, bl, a = im.split()
    px = Image.merge('RGBA', (bl, g, r, a)).transpose(Image.FLIP_TOP_BOTTOM).tobytes()
    return struct.pack('<IiiHHIIiiII', 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0) + px + bytes(((w + 31) // 32) * 4 * h)
img = {s: png[s] if s == 256 else dib(png[s]) for s in sizes}
ico = struct.pack('<HHH', 0, 1, len(sizes)); off = 6 + 16 * len(sizes)
for s in sizes:
    ico += struct.pack('<BBBBHHII', s % 256, s % 256, 0, 0, 1, 32, len(img[s]), off); off += len(img[s])
(root / 'icon' / 'app.ico').write_bytes(ico + b''.join(img[s] for s in sizes))
# --- COFF object with an .rsrc section: Go links any *_windows_amd64.syso file it finds
grp = struct.pack('<HHH', 0, 1, len(sizes)) + b''.join(struct.pack('<BBBBHHIH', s % 256, s % 256, 0, 0, 1, 32, len(img[s]), i + 1) for i, s in enumerate(sizes))
tree = {3: {i + 1: img[s] for i, s in enumerate(sizes)}, 14: {1: grp}}
D = lambda n: struct.pack('<IIHHHH', 0, 0, 0, 0, 0, n)
leaves = [(t, i, d) for t, e in tree.items() for i, d in e.items()]
pos = 16 + 8 * len(tree); l2 = {}
for t, e in tree.items(): l2[t] = pos; pos += 16 + 8 * len(e)
l3 = {}
for t, i, _ in leaves: l3[t, i] = pos; pos += 24
ent = {}
for t, i, _ in leaves: ent[t, i] = pos; pos += 16
dat = {}
for t, i, d in leaves: pos = (pos + 7) & ~7; dat[t, i] = pos; pos += len(d)
o = bytearray((pos + 7) & ~7)
def put(at, b): o[at:at + len(b)] = b
put(0, D(len(tree)) + b''.join(struct.pack('<II', t, 0x80000000 | l2[t]) for t in tree))
for t, e in tree.items(): put(l2[t], D(len(e)) + b''.join(struct.pack('<II', i, 0x80000000 | l3[t, i]) for i in e))
rel = b''
for t, i, d in leaves:
    put(l3[t, i], D(1) + struct.pack('<II', 1033, ent[t, i])); put(ent[t, i], struct.pack('<IIII', dat[t, i], len(d), 0, 0)); put(dat[t, i], d)
    rel += struct.pack('<IIH', ent[t, i], 0, 3)
raw = 60; rp = raw + len(o); sp = rp + len(rel)
head = struct.pack('<HHIIIHH', 0x8664, 1, 0, sp, 1, 0, 0) + struct.pack('<8sIIIIIIHHI', b'.rsrc', 0, 0, len(o), raw, rp, 0, len(leaves), 0, 0x40000040)
(root / 'icon_windows_amd64.syso').write_bytes(head + bytes(o) + rel + struct.pack('<8sIhHBB', b'.rsrc', 0, 1, 0, 3, 0) + struct.pack('<I', 4))
