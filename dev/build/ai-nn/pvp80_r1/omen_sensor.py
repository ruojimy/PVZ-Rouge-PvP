"""Timestamped CPU package readings from the labelled Celsius row in OMEN advanced vitals."""
import base64
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import time
from PIL import Image, ImageOps

HERE = Path(__file__).resolve().parent
DEST = HERE.parents[2] / 'test_results/ai-pvp80-r1/reinforce-economy/cpu85-trial'


def save(path, row):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(row, separators=(',', ':')), encoding='utf8')
    os.replace(tmp, path)


def images(raw):
    original = Image.frombytes('L',(48,21),raw)
    original = ImageOps.autocontrast(ImageOps.invert(original), cutoff=1)
    encoded = []
    for scale in (5, 6):
        large = original.resize((48*scale,21*scale),Image.Resampling.BICUBIC)
        image = ImageOps.expand(large,border=35,fill=255).convert('RGB')
        stream = io.BytesIO()
        image.save(stream,format='PNG')
        encoded.append(base64.b64encode(stream.getvalue()))
    return b' '.join(encoded)+b'\n'


def sensor_loop():
    command = [str(HERE/'OmenOcr.exe')]
    last_frame, last_motion, moving_at = 0, '', 0.
    with subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as reader:
        try:
            while not (DEST/'sensor-stop').exists():
                path=DEST/'frame.json'
                if not path.is_file():
                    time.sleep(.15)
                    continue
                frame=json.loads(path.read_bytes())
                if frame['time']==last_frame:
                    time.sleep(.15)
                    continue
                last_frame=frame['time']
                now=time.time()
                record=dict(captured=last_frame/1000,read_at=now,valid=False,c=None)
                if frame['valid'] and now-last_frame/1000<8:
                    motion=hashlib.sha256(frame['motion'].encode()).hexdigest()
                    if motion!=last_motion:
                        moving_at=now
                        last_motion=motion
                    reader.stdin.write(images(base64.b64decode(frame['roi'])))
                    reader.stdin.flush()
                    response=reader.stdout.readline()
                    if not response:raise RuntimeError('Windows OCR reader exited')
                    words=response.decode('utf8').rstrip('\r\n').split('\t')
                    numbers=[re.fullmatch(r'\s*(\d{2,3})\s*[^\d\w]*[cCＣ℃]\s*',x) for x in words]
                    result=[int(m[1]) if m else None for m in numbers]
                    ok=len(result)==2 and result[0] is not None and result[0]==result[1] and 25<=result[0]<=115
                    record.update(ocr=words,valid=bool(ok and time.time()-moving_at<7),
                                  c=result[0] if ok else None,motion_age=round(time.time()-moving_at,2))
                record['time']=datetime.now().astimezone().isoformat(timespec='milliseconds')
                save(DEST/'temperature.json',record)
                with (DEST/'temperatures.jsonl').open('a',encoding='utf8') as out:
                    out.write(json.dumps(record,separators=(',',':'))+'\n')
        finally:
            reader.stdin.close()
            reader.wait(timeout=5)


if __name__=='__main__':
    sensor_loop()
