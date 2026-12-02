"""Decode the RPM panel's green CPU thermometer from labelled OMEN captures."""
from pathlib import Path
from itertools import groupby
from time import sleep, time
import base64
import hashlib
import io
import json
import os
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[3] / 'test_results/ai-pvp80-r1/reinforce-economy'
D = ROOT / 'cpu-midrank-01'


def split_display(image, left, right):
    rgb = np.asarray(image.convert('RGB'), dtype=np.int16)[19:59, left:right]
    mask = (rgb[:, :, 1] > 125) & (rgb[:, :, 1] > rgb[:, :, 0]+60)
    glyphs = []
    for _, group in groupby(enumerate(np.flatnonzero(mask.any(axis=0))), lambda p: p[0]-p[1]):
        cols = [v for _, v in group]
        a = mask[:,cols]
        y = np.flatnonzero(a.any(axis=1))
        glyphs.append(a[y[0]:y[-1]+1])
    if len(glyphs) not in (4,5) or not 7 <= len(glyphs[-2]) <= 11 or not 20 <= len(glyphs[-1]) <= 24:
        raise ValueError('missing Celsius indicator')
    return glyphs[:-2]


def normal(glyph):
    if not 20 <= glyph.shape[0] <= 24:
        raise ValueError('unexpected numeral height')
    # Keep the narrow numeral one distinct from full-width numerals.
    width = 9 if glyph.shape[1] < 14 else 27
    return np.asarray(Image.fromarray(glyph).resize((width,22),Image.Resampling.NEAREST))


def templates():
    seen = {}
    files = list(zip(sorted((ROOT/'cpu85-trial').glob('basic-*.png')),('885749','915749','895749','895749')))
    files.append((D/'calibration-68-52-46.png','685246'))
    for f in D.glob('label-*.png'):
        files.append((f,f.stem.split('-')[1]))
    for file, values in files:
        with Image.open(file) as image:
            digits = sum((split_display(image,a,b) for a,b in ((0,181),(181,348),(348,535))),[])
        if len(values) != len(digits):raise ValueError(file)
        for n, glyph in zip(values, digits):seen.setdefault(n,[]).append(normal(glyph))
    return seen


def read_cpu(image, seen):
    digits = split_display(image,0,181)
    if len(digits)==3:return 100  # Any three-digit reading trips the guard.
    number = ''
    for glyph in digits:
        n = normal(glyph)
        scores = sorted((min(float(np.mean(n!=v)) for v in data if v.shape==n.shape),key)
                        for key,data in seen.items() if any(v.shape==n.shape for v in data))
        if not scores or scores[0][0]>.11 or len(scores)>1 and scores[1][0]-scores[0][0]<.026:
            raise ValueError('unclassified numeral')
        number += scores[0][1]
    return int(number)


def monitor():
    last=0
    changed=time()
    fingerprint=None
    while not (D/'end-capture').exists():
        path=D/'frame.json'
        if not path.exists():sleep(.15);continue
        frame=json.loads(path.read_bytes())
        if frame['t']==last:sleep(.15);continue
        last=frame['t']
        sample={'t':last/1000,'cpu':None,'status':'no current labelled display'}
        if frame['ok'] and 0<=time()-last/1000<9:
            raw=base64.b64decode(frame['roi'])
            with Image.open(io.BytesIO(raw)) as im:
                seen=templates()
                try:
                    cpu=read_cpu(im,seen)
                    signature=(cpu,hashlib.md5(frame['fan'].encode()).hexdigest())
                    if signature!=fingerprint:
                        fingerprint=signature
                        changed=time()
                    if time()-changed<60:sample.update(cpu=cpu,status='ok')
                    else:sample['status']='unchanged display'
                except ValueError as err:
                    sample['status']=str(err)
                    name=D/('unknown-'+str(last)+'.png')
                    if len(list(D.glob('unknown-*.png')))<24:name.write_bytes(raw)
        tmp=D/'temperature.tmp'
        tmp.write_text(json.dumps(sample))
        os.replace(tmp,D/'temperature.json')
        with (D/'temperatures.jsonl').open('a') as f:f.write(json.dumps(sample)+'\n')


if __name__=='__main__':monitor()
