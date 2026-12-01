import math
import os
import shutil
import subprocess
import tempfile
import weakref

from pydub import AudioSegment
from audio.lazy_audio_parts import LazyAudioParts


VIDEO_EXTENSIONS = {
    ".mp4",
    ".mkv",
    ".avi",
    ".mov",
    ".flv",
    ".webm"
}


def _delete_temporary_file(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except OSError as e:
        print(f"[WARNING] Could not delete {path}: {e}")


def get_total_audio_duration(path):

    if shutil.which("ffprobe"):
        try:
            result = subprocess.run(
                [
                    "ffprobe",
                    "-v", "error",
                    "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1",
                    path
                ],
                capture_output=True,
                text=True
            )

            if result.returncode == 0 and result.stdout.strip():
                return float(result.stdout.strip())

        except Exception as e:
            print(f"[WARNING] ffprobe error: {e}")

    return len(AudioSegment.from_file(path)) / 1000.0


class AudioSplitter:

    def __init__(self, audio_file, chunk_duration_seconds=30):

        self.audio_file = os.path.normpath(audio_file)
        self.chunk_duration_seconds = chunk_duration_seconds

        self._temp_audio_path = None
        self._finalizer = None

        self._extract_audio_if_video()

        self._chunks = self._build_chunks_metadata()

    def _extract_audio_if_video(self):

        ext = os.path.splitext(self.audio_file)[1].lower()

        if ext not in VIDEO_EXTENSIONS:
            return

        tmp = tempfile.NamedTemporaryFile(
            suffix=".wav",
            delete=False
        )

        output = tmp.name
        tmp.close()

        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i", self.audio_file,
                "-vn",
                "-acodec", "pcm_s16le",
                "-ar", "16000",
                "-ac", "1",
                "-f", "wav",
                output
            ],
            capture_output=True,
            text=True
        )

        if result.returncode != 0:

            _delete_temporary_file(output)

            raise RuntimeError(
                f"Failed to extract audio:\n{result.stderr}"
            )

        self.audio_file = output
        self._temp_audio_path = output

        self._finalizer = weakref.finalize(
            self,
            _delete_temporary_file,
            output
        )

    def _build_chunks_metadata(self):

        total_duration_seconds = get_total_audio_duration(
            self.audio_file
        )

        chunk_ms = self.chunk_duration_seconds * 1000

        total_duration_ms = int(round(total_duration_seconds * 1000))

        num_chunks = math.ceil(total_duration_ms / chunk_ms)

        chunks = []

        for i in range(num_chunks):

            chunks.append({
                "start": i * self.chunk_duration_seconds,
                "end": min(
                    (i + 1) * self.chunk_duration_seconds,
                    total_duration_ms / 1000
                )
            })

        return chunks

    def _cut_segment(self, start_sec, end_sec):

        if end_sec <= start_sec:
            return AudioSegment.empty()

        duration = end_sec - start_sec

        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v", "error",
                "-ss", f"{start_sec:.3f}",
                "-i", self.audio_file,
                "-t", f"{duration:.3f}",
                "-vn",
                "-ar", "16000",
                "-ac", "1",
                "-f", "s16le",
                "pipe:1"
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )

        if result.returncode != 0:

            error = result.stderr.decode(
                errors="replace"
            ).strip()

            raise RuntimeError(
                f"Failed to cut audio "
                f"[{start_sec:.3f}, {end_sec:.3f}): {error}"
            )

        return AudioSegment(
            data=result.stdout,
            sample_width=2,
            frame_rate=16000,
            channels=1
        )

    def split(self):
        return LazyAudioParts(self)

    @property
    def chunks(self):

        for i, part in enumerate(self._chunks):

            yield {
                "index": i,
                "start": part["start"],
                "end": part["end"],
                "audio": self._cut_segment(
                    part["start"],
                    part["end"]
                )
            }