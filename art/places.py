"""Second step after render.py: copies the pictures into report-art and writes places.json.

python art/places.py <render output folder>
places.json says where each picture goes on the board, the outline that can be clicked,
and the outline used for the small picture beside a result.
"""
import glob, json, math, os, shutil, sys
src = sys.argv[1]
dst = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'report-art')
os.makedirs(dst, exist_ok=True)
view = json.load(open(os.path.join(src, 'view.json')))
UNIT, (OX, OY), PLACES = view['unit'], view['origin'], view['places']
K = math.sqrt(2 / 3)


def px(x, y, z):
    """Board position (x along a row, y across rows, z up) to a point in the picture."""
    return OX + (x - y) * math.sqrt(.5) * UNIT, OY + ((x + y) * .5 - z) * K * UNIT


def path(points):
    return 'M' + ' '.join('%d,%d' % (round(x), round(y)) for x, y in points) + 'Z'


places = {'board': json.load(open(os.path.join(src, 'board.json')))}
for check, (row, slot) in sorted(PLACES.items()):
    a, b = slot * view['pitch'], row * view['pitch']
    for status, z in (('Pass', .46), ('Fail', 1.08), ('Unknown', .1)):
        d = json.load(open(os.path.join(src, f'{check}-{status}.json')))
        if status == 'Unknown':
            d['hit'] = path([px(a, b, z), px(a + 2, b, z), px(a + 2, b + 2, z), px(a, b + 2, z)])
            cut = [px(a - .06, b - .06, z), px(a + 2.06, b - .06, z), px(a + 2.06, b + 2.06, z), px(a - .06, b + 2.06, z)]
        else:
            up = z + 1.15    # the model on the tile is part of the link
            d['hit'] = path([px(a, b + 2, z), px(a, b, z), px(a + .3, b + .5, up), px(a + 1.6, b + .5, up),
                             px(a + 2, b, z), px(a + 2, b + 2, z), px(a + 2, b + 2, z - .34)])
            cut = [px(a, b + 2, z), px(a, b + 2, .32), px(a + 2, b + 2, .32), px(a + 2, b, .32), px(a + 2, b, z),
                   px(a + 1.8, b + .2, z + 1.5), px(a + .2, b + .2, z + 1.6), px(a + .2, b + 1.3, z + 1.3)]
        if status != 'Pass':
            xs, ys = [p[0] for p in cut], [p[1] for p in cut]
            d['clip'] = path(cut)
            d['view'] = '%d %d %d %d' % (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        places[f'{check}-{status}'] = d
with open(os.path.join(dst, 'places.json'), 'w') as f:
    json.dump(places, f, indent=1)
for f in glob.glob(os.path.join(src, '*.webp')):
    shutil.copy(f, dst)
