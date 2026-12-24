"""Remove outdated wording from the two published Burn the Circuit videos.

Only the intro frames are encoded. The rest of each H.264 stream and the
entire existing audio stream are copied; the source repository assets stay
unchanged. The matching patches are cropped from the approved clean posters.
"""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(sys.argv[1]).resolve()

def run(*args):
    subprocess.run(args, check=True)

def ffmpeg(*args):
    run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args))

def probe(path):
    return json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)
    ]))["streams"]

def audio_hash(path):
    return subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy",
        "-f", "hash", "-hash", "sha256", "-"
    ])

# Soft edges preserve the artwork surrounding the old lettering.
def feather(margin):
    return ("format=rgba,geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':"
            f"a='255*min(1,min(min(X,W-1-X),min(Y,H-1-Y))/{margin})'")

album = root / "images/burn-the-circuit-poster.webp"
live = root / "images/burn-the-circuit-live-poc-poster.jpg"
poc_filter = (
    "[1:v]scale=960:540,crop=250:112:355:125,format=rgba,"
    "fade=t=out:st=1.833333:d=0.166667:alpha=0," + feather(18) + "[cover];"
    "[2:v]scale=960:540,crop=250:112:355:125,scale=140:62,format=rgba,"
    "fade=t=in:st=2:d=0.333333:alpha=0," + feather(9) + "[tv];"
    "[0:v][cover]overlay=355:125:enable='lt(n,60)'[v1];"
    "[v1][tv]overlay=460:215:enable='between(n,60,268)'[v]"
)
original_filter = (
    "[1:v]scale=960:540,crop=250:112:355:125," + feather(18) + "[cover];"
    "[0:v][cover]overlay=355:125:enable='lt(n,164)'[v]"
)

def clean(path, posters, filters, fps, frames, cut, profile, timescale, expected_sha256):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected_sha256, f'Unexpected source video: {path.name}'
    before = probe(path)
    video = next(s for s in before if s["codec_type"] == "video")
    assert (video["width"], video["height"], video["r_frame_rate"]) == (960, 540, f"{fps}/1")
    original_audio = audio_hash(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        tmp = Path(d)
        args = ["-i", str(path)]
        for poster in posters:
            args += ["-loop", "1", "-framerate", str(fps), "-i", str(poster)]
        intro, rest, joined, output = [tmp / x for x in ("intro.mp4", "rest.mp4", "joined.mp4", "out.mp4")]
        ffmpeg(*args, "-filter_complex_threads", 2, "-filter_complex", filters,
               "-map", "[v]", "-frames:v", frames, "-an", "-c:v", "libx264",
               "-profile:v", profile, "-level:v", "3.1", "-pix_fmt", "yuv420p",
               "-preset", "medium", "-crf", "16", "-video_track_timescale", timescale,
               intro)
        ffmpeg("-ss", cut, "-i", path, "-map", "0:v:0", "-an", "-c:v", "copy", rest)
        first = probe(intro)[0]
        tail = probe(rest)[0]
        assert int(first["nb_frames"]) == frames
        assert int(tail["nb_frames"]) + frames == int(video["nb_frames"]), (path, tail["nb_frames"], video["nb_frames"])
        (tmp / "concat.txt").write_text("file 'intro.mp4'\nfile 'rest.mp4'\n")
        ffmpeg("-f", "concat", "-safe", 1, "-i", tmp / "concat.txt", "-map", "0:v:0",
               "-c:v", "copy", joined)
        ffmpeg("-i", joined, "-i", path, "-map", "0:v:0", "-map", "1:a:0",
               "-c", "copy", "-movflags", "+faststart", "-video_track_timescale", timescale, output)
        after = probe(output)
        new_video = next(s for s in after if s["codec_type"] == "video")
        assert int(new_video["nb_frames"]) == int(video["nb_frames"])
        assert abs(float(new_video["duration"]) - float(video["duration"])) < 1 / fps
        assert audio_hash(output) == original_audio
        # Verify every frame can decode, including the splice.
        ffmpeg("-xerror", "-i", output, "-map", "0:v:0", "-an", "-f", "null", "-")
        output.replace(path)
        print(f"Cleaned {path.name}: {path.stat().st_size:,} bytes; audio bit-for-bit unchanged.")

clean(root / "videos/burn-the-circuit-live-poc-20261219.mp4", [live, album],
      poc_filter, 30, 269, "8.966667", "high", 15360,
      "204029f3730fc54aeb0b5bb14dac1aa9f595b0556134603b0309c5c731617e52")
clean(root / "Burn_the_Circuit_Louder_Music.mp4", [album],
      original_filter, 24, 164, "6.833333", "main", 12288,
      "9d3159afd30cdfc64b4f7444701268c51d5f2702dcbd6dd2946be4e4f17400a9")
