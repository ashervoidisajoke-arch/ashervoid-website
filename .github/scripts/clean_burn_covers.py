"""Remove outdated wording from published Burn the Circuit videos and the narrative pilot.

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


# The narrative pilot uses the same approved Burn the Circuit cover, but its
# separate, captioned source retains the old logo at 07:08.625–07:15.458.
# Split at the two actual keyframes so only those 164 frames are re-encoded.
def clean_pilot(path):
    visual_hash = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0",
        "-c", "copy", "-f", "hash", "-hash", "sha256", "-"
    ]).decode().strip()
    # The synchronized pilot already includes the exact approved title cleanup.
    # Verify its complete H.264 stream before bypassing the legacy patch.
    if visual_hash == "SHA256=70a5bd2d8ec51265181341d37fda20ca56211ca3e7e50948a2c37ddf82269fa5":
        print("Narrative pilot: verified synchronized captions and cleaned title card.", flush=True)
        return
    assert visual_hash == "SHA256=26839039b3da102007969c5292f379effe7dd1f21619f7549ffaf25c316e5020", "Unexpected pilot source"
    v = next(s for s in probe(path) if s["codec_type"] == "video")
    assert (v["width"], v["height"], v["time_base"], int(v["nb_frames"])) == (854, 480, "1/12288", 16083)
    original_audio = audio_hash(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        tmp = Path(d)
        ffmpeg("-i", path, "-map", "0:v:0", "-an", "-c", "copy",
               "-f", "segment", "-segment_times", "428.625,435.458333",
               "-segment_time_delta", "0.0001", "-reset_timestamps", 1,
               "-segment_format_options", "video_track_timescale=12288", tmp / "part%02d.mp4")
        parts = [tmp / f"part{i:02d}.mp4" for i in range(3)]
        assert [int(probe(p)[0]["nb_frames"]) for p in parts] == [11467, 164, 4452]
        patch = tmp / "patch.mp4"
        cover_filter = (
            "[1:v]scale=854:480,crop=224:100:315:110," + feather(16) + "[cover];"
            "[0:v][cover]overlay=315:110:shortest=1[v]"
        )
        ffmpeg("-i", parts[1], "-loop", 1, "-framerate", 24, "-i", album,
               "-filter_complex_threads", 2, "-filter_complex", cover_filter, "-map", "[v]",
               "-an", "-c:v", "libx264", "-profile:v", "high", "-level:v", "3.0",
               "-pix_fmt", "yuv420p", "-preset", "medium", "-crf", 16,
               "-video_track_timescale", 12288, "-fps_mode", "passthrough", patch)
        assert int(probe(patch)[0]["nb_frames"]) == 164
        concat = tmp / "concat.txt"
        concat.write_text("file 'part00.mp4'\nduration 428.625\nfile 'patch.mp4'\nduration 6.833333333\nfile 'part02.mp4'\n")
        joined, output = tmp / "joined.mp4", tmp / "out.mp4"
        ffmpeg("-f", "concat", "-safe", 1, "-i", concat, "-map", "0:v:0", "-c:v", "copy",
               "-video_track_timescale", 12288, joined)
        ffmpeg("-i", joined, "-i", path, "-map", "0:v:0", "-map", "1:a:0", "-c", "copy",
               "-movflags", "+faststart", "-video_track_timescale", 12288, output)
        assert audio_hash(output) == original_audio
        after = next(s for s in probe(output) if s["codec_type"] == "video")
        assert int(after["nb_frames"]) == int(v["nb_frames"])
        assert after["duration_ts"] == v["duration_ts"]
        # Compare decoded frame content and exact presentation times, not
        # encoded packet headers (the concat demuxer repeats SPS/PPS).
        def frame_signatures(video_path):
            data = subprocess.check_output([
                "ffmpeg", "-v", "error", "-xerror", "-i", str(video_path),
                "-map", "0:v:0", "-an", "-fps_mode", "passthrough",
                "-enc_time_base", "1/12288", "-f", "framemd5", "-"
            ]).decode().splitlines()
            return [x for x in data if not x.startswith("#")]
        before, after = frame_signatures(path), frame_signatures(output)
        assert len(before) == len(after) == 16083
        assert before[:11467] == after[:11467]
        assert before[11631:] == after[11631:]
        output.replace(path)
        print("Cleaned narrative pilot: 164 title-card frames; every other decoded video frame, timestamp and audio packet unchanged.", flush=True)

clean_pilot(root / "Asher_Void_Story_With_Standup_CC_Web.mp4")
