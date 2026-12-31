"""Replace only the pilot's embedded stand-up caption region from its clean master.

The approved published title-cleanup and all audio processing run first. Retain
the original video packets before 26s and after 221s and copy all audio.
"""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

root=Path(sys.argv[1]).resolve()
source=Path(sys.argv[2]).resolve()
path=root/'Asher_Void_Story_With_Standup_CC_Web.mp4'
srt=root/'captions/pilot-wiseguys-synced.srt'
assert hashlib.sha256(source.read_bytes()).hexdigest()=='31d5919fb1b8b3b03d4a33ef19129e577efe37a2185855d3b0fcce8aa3750169'

def run(*args):
    subprocess.run([str(x) for x in args], check=True)
def ffmpeg(*args):
    run('ffmpeg','-hide_banner','-loglevel','error','-y',*args)
def probe(p):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_streams','-of','json',str(p)]))['streams'][0]
def audio_hash(p):
    return subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-map','0:a:0','-c','copy','-f','hash','-hash','sha256','-'])
def frame_signatures(p):
    data=subprocess.check_output(['ffmpeg','-v','error','-xerror','-i',str(p),'-map','0:v:0','-an','-fps_mode','passthrough','-enc_time_base','1/12288','-f','framemd5','-']).decode().splitlines()
    return [x for x in data if not x.startswith('#')]
def relative(m):
    h,mi,s,ms=map(int,m.groups())
    t=h*3600000+mi*60000+s*1000+ms-26000
    assert 0<=t<=195000
    return f'{t//3600000:02d}:{t//60000%60:02d}:{t//1000%60:02d},{t%1000:03d}'

before=probe(path)
assert (before['width'],before['height'],before['time_base'],int(before['nb_frames']))==(854,480,'1/12288',16083)
previous_audio=audio_hash(path)
with tempfile.TemporaryDirectory(dir=path.parent) as d:
    tmp=Path(d)
    rel=tmp/'relative.srt'
    rel.write_text(re.sub(r'(\d\d):(\d\d):(\d\d),(\d\d\d)',relative,srt.read_text()))
    # Both masters have exact keyframes at these boundaries. The clean
    # master has 5,850 original 30-fps frames in this 195-second interval.
    ffmpeg('-i',path,'-map','0:v:0','-an','-c','copy',
           '-f','segment','-segment_times','26,221','-segment_time_delta','0.0001',
           '-reset_timestamps','1','-segment_format_options','video_track_timescale=12288',tmp/'part%02d.mp4')
    parts=[tmp/f'part{i:02d}.mp4' for i in range(3)]
    assert [int(probe(p)['nb_frames']) for p in parts]==[624,5850,9609]
    mid=tmp/'middle.mp4'
    style="FontName=DejaVu Sans,FontSize=17,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=1,Shadow=0,MarginV=10,Alignment=2"
    ffmpeg('-ss','26','-i',source,'-t','195','-vf',f"subtitles={rel}:force_style='{style}'",
           '-map','0:v:0','-an','-c:v','libx264','-profile:v','high','-level:v','3.1',
           '-preset','fast','-crf','20','-pix_fmt','yuv420p','-r','30','-fps_mode','cfr',
           '-video_track_timescale','12288',mid)
    assert int(probe(mid)['nb_frames'])==5850
    assert abs(float(probe(mid)['duration'])-195)<.001
    concat=tmp/'concat.txt'
    concat.write_text("file 'part00.mp4'\nduration 26\nfile 'middle.mp4'\nduration 195\nfile 'part02.mp4'\n")
    joined,out=tmp/'joined.mp4',tmp/'out.mp4'
    ffmpeg('-f','concat','-safe','1','-i',concat,'-map','0:v:0','-c','copy','-video_track_timescale','12288',joined)
    ffmpeg('-i',joined,'-i',path,'-map','0:v:0','-map','1:a:0','-c','copy',
           '-movflags','+faststart','-video_track_timescale','12288',out)
    assert audio_hash(out)==previous_audio
    after=probe(out)
    assert int(after['nb_frames'])==int(before['nb_frames'])
    assert abs(float(after['duration'])-float(before['duration']))<.001
    # The previously approved opening and ending (including the cleaned
    # title card) must be identical in decoded image and frame timestamp.
    a,b=frame_signatures(path),frame_signatures(out)
    assert len(a)==len(b)==16083
    assert a[:624]==b[:624], 'Opening frames changed'
    assert a[6474:]==b[6474:], 'Ending frames changed'
    out.replace(path)
    print('Pilot caption synchronization: 5,850 original stand-up frames updated, opening/ending and audio bit-for-bit preserved.',flush=True)
