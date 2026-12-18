#!/usr/bin/env python3
"""Produce lower-volume stand-up audio while retaining the original video streams."""
import json
import math
import re
import subprocess
import sys
from pathlib import Path

CLIPS = [
    'videos/Wiseguys_Animated_Asher_TypeR_Cutaways.mp4',
    'Asher_Void_Clints_Standup_Clip.mp4',
    'videos/Asher_Void_River_North_Instagram_Subtitled.mp4',
    'videos/Asher_Void_Shakespeares_Quieter_Less_Room_Noise.mp4',
    'Asher_Void_Story_With_Standup_CC_Web.mp4',
]
RIVER = CLIPS[2]
DECLICK = 'adeclick=w=40:o=75:a=2:t=1.5:b=3:m=s,lowpass=f=10000'

def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True)

def measure(path):
    proc = run('ffmpeg','-hide_banner','-nostats','-i',str(path),'-map','0:a:0',
               '-af','loudnorm=I=-24:TP=-5:LRA=12:print_format=json','-f','null','-')
    matches = re.findall(r'\{\s*"input_i"\s*:.*?\}', proc.stderr, flags=re.S)
    assert matches, f'Cannot measure audio: {path}'
    data = json.loads(matches[-1])
    integrated, peak = float(data['input_i']), float(data['input_tp'])
    assert math.isfinite(integrated) and math.isfinite(peak), str(path)
    return integrated, peak

def visual_hash(path):
    return run('ffmpeg','-v','error','-i',str(path),'-map','0:v:0','-c','copy',
               '-f','hash','-hash','sha256','-').stdout.strip()

def duration(path):
    return float(run('ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                     '-of','default=noprint_wrappers=1:nokey=1',str(path)).stdout.strip())

def process(path, river=False):
    i,tp = measure(path)
    # No clip gets louder; ensure clear attenuation even on the quieter performances.
    gain = min(-6.0, -24.0-i, -5.0-tp)
    before_hash, before_duration = visual_hash(path), duration(path)
    dest=path.with_name(path.stem+'.quiet-temp.mp4')
    af = (DECLICK+',' if river else '')+f'volume={gain:.4f}dB'
    p=run('ffmpeg','-hide_banner','-nostats','-y','-i',str(path),'-map','0','-c','copy',
          '-c:a','aac','-b:a','128k','-af',af,'-movflags','+faststart',str(dest))
    if river:
        for line in p.stderr.splitlines():
            if 'Detected clicks' in line:
                print('River North:',line.strip(),flush=True)
    new_i,new_tp = measure(dest)
    assert visual_hash(dest)==before_hash, f'Video frames changed: {path}'
    assert abs(duration(dest)-before_duration)<0.20, f'Duration changed: {path}'
    assert new_i<=i-5.0 and new_i<=-23.3, (path,i,new_i)
    assert new_tp<=-4.0, (path,tp,new_tp)
    print(f'{path.name}: {i:.2f} -> {new_i:.2f} LUFS; {tp:.2f} -> {new_tp:.2f} dBTP; gain {gain:.2f} dB; video hash MATCHES',flush=True)
    dest.replace(path)

if __name__ == '__main__':
    root=Path(sys.argv[1])
    targets=CLIPS if len(sys.argv)==2 else sys.argv[2:]
    for rel in targets:
        process(root/rel, river=rel==RIVER or 'River_North' in rel)
