"""Reproducible, synthetic renderer benchmark; no Windows/real audio needed."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time
import tracemalloc

parser=argparse.ArgumentParser()
parser.add_argument('--source',type=Path,default=Path(__file__).resolve().parents[1])
args=parser.parse_args()
sys.path.insert(0,str(args.source.resolve()))
from PIL import Image
from glasbar import __version__, renderer
from glasbar.model import Shortcut

def check(w,h,direction):
    return renderer.gradient_rgb(w,h,'#142d48','#475a62',direction,'#376780',42,219)

result={'version':__version__,'gradient_hashes':{},'gradient_benchmarks':{}}
for w,h in ((1,1),(1,12),(12,1),(260,150),(960,600)):
    for direction in ('horizontal','vertical','diagonal','diagonal_reverse','custom'):
        im=check(w,h,direction)
        result['gradient_hashes'][f'{w}x{h}:{direction}']=hashlib.sha256(im.tobytes()).hexdigest()
for direction in ('diagonal','custom'):
    times=[]
    for i in range(5):
        start=time.perf_counter();im=check(960,600,direction);times.append(time.perf_counter()-start)
    tracemalloc.start();im=check(960,600,direction)
    _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    result['gradient_benchmarks'][direction]={'median_ms':round(statistics.median(times)*1000,3),'python_peak_bytes':peak}
with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'fixture.png';Image.new('RGBA',(2048,2048),(23,134,221,255)).save(p)
    source=renderer._source_icon('test',str(p),renderer._stamp(str(p)))
    result['cached_custom_icon']={'size':source.size,'rgba_pixel_bytes':source.width*source.height*4}
    renderer.clear_icons()
print(json.dumps(result,ensure_ascii=False,indent=2))
