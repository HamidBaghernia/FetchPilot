import json, sys, time
from pathlib import Path

def emit(prefix,*values):
    print(prefix+'\t'.join(json.dumps(v) for v in values),flush=True)
mode=sys.argv[1]
path=Path('video.mp4.part'); final=Path('video.mp4')
emit('__VQ_META__','Sample video','136+140')
if mode=='fail':
    print('ERROR: network connection timed out',flush=True); sys.exit(1)
with path.open('ab') as f:
    for i in range(path.stat().st_size,30):
        f.write(b'x'); f.flush()
        emit('__VQ_PROGRESS__',i+1,30,None,10,30-i)
        time.sleep(.035)
path.replace(final)
emit('__VQ_FILE__',str(final.resolve()))
