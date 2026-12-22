# Copyright 2026 Reksmei Arkadiusz-Davidavic
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""FFmpeg video normalization utilities for dual-camera browser uploads.

Transcodes raw MediaRecorder WebM/MP4 streams into mobile-compatible H.264 Main@3.1
(`yuv420p` + `+faststart`) MP4 files so playback works across iOS Safari, Android,
desktop browsers, and Gemini Platform video ingestion.
"""

import os
import shutil
import subprocess
import tempfile


def get_ffmpeg_binary() -> str:
    """Locates an executable FFmpeg binary from system PATH or `imageio_ffmpeg`."""
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def build_atempo_filter(speed_factor: float) -> str:
    """Builds a chained FFmpeg `atempo` filter string within FFmpeg's [0.5, 2.0] stage bounds."""
    if speed_factor <= 0:
        return "atempo=1.0"
    stages = []
    remaining = float(speed_factor)
    while remaining < 0.5:
        stages.append("atempo=0.5")
        remaining /= 0.5
    while remaining > 2.0:
        stages.append("atempo=2.0")
        remaining /= 2.0
    stages.append(f"atempo={round(remaining, 5)}")
    return ",".join(stages)


def process_video(video_bytes: bytes, speed_factor: float = 1.0, rotate_ccw: bool = False) -> bytes:
    """Normalizes uploaded camera bytes into a 30 FPS H.264 Main@3.1 MP4 (falling back safely on error)."""
    if not video_bytes:
        return video_bytes

    ffmpeg_bin = get_ffmpeg_binary()
    is_realtime = abs(float(speed_factor) - 1.0) < 1e-4

    filters = []
    if not is_realtime:
        pts_multiplier = round(1.0 / speed_factor, 5)
        filters.append(f"setpts={pts_multiplier}*PTS")
    if rotate_ccw:
        filters.append("transpose=2")  # Rotate 90 degrees counter-clockwise
    # Enforce even dimensions and TV color range for iOS Safari / Android hardware decoders
    filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2:out_range=tv")
    filters.append("format=yuv420p")

    with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as in_f:
        in_path = in_f.name
        in_f.write(video_bytes)

    out_path = in_path.replace(".webm", "_processed.mp4")

    try:
        common_encode_args = [
            "-r", "30",
            "-c:v", "libx264",
            "-profile:v", "main",
            "-level", "3.1",
            "-pix_fmt", "yuv420p",
            "-color_range", "tv",
            "-preset", "veryfast",
            "-crf", "22",
        ]

        cmd = [ffmpeg_bin, "-y", "-i", in_path, "-filter:v", ",".join(filters)]
        if not is_realtime:
            cmd.extend(["-filter:a", build_atempo_filter(speed_factor)])
        cmd.extend([*common_encode_args, "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out_path])

        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if result.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            with open(out_path, "rb") as out_f:
                return out_f.read()

        # Retry without audio track when the source WebM stream is video-only
        cmd_no_audio = [
            ffmpeg_bin, "-y", "-i", in_path,
            "-filter:v", ",".join(filters),
            "-an",
            *common_encode_args,
            "-movflags", "+faststart",
            out_path,
        ]
        result_no_audio = subprocess.run(cmd_no_audio, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if result_no_audio.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            with open(out_path, "rb") as out_f:
                return out_f.read()

        print(f"FFmpeg processing failed with code {result.returncode}. Falling back to original video.")
        return video_bytes

    except Exception as exc:
        print(f"Error in process_video: {exc}. Falling back to original video.")
        return video_bytes

    finally:
        for p in (in_path, out_path):
            if os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
