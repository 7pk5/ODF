"""Local microphone capture and offline Whisper transcription for search queries."""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np

from utils.paths import paths


class VoiceQuery:
    """Record at 16 kHz, then transcribe locally; keep no audio after use."""

    _model = None
    _model_lock = threading.Lock()

    def __init__(self):
        self.audio_path = None
        self.process = None
        self.stream = None
        self.frames = []

    def start(self):
        with tempfile.NamedTemporaryFile(prefix="odf-voice-", suffix=".wav", delete=False) as out:
            self.audio_path = Path(out.name)
        try:
            if sys.platform.startswith("linux"):
                recorder = shutil.which("pw-record")
                if recorder:
                    command = [recorder, "--rate", "16000", "--channels", "1",
                               "--format", "s16", str(self.audio_path)]
                else:
                    recorder = shutil.which("arecord")
                    if not recorder:
                        raise RuntimeError("No microphone recorder found. Install PipeWire tools or alsa-utils.")
                    command = [recorder, "-q", "-f", "S16_LE", "-r", "16000",
                               "-c", "1", "-t", "wav", str(self.audio_path)]
                self.process = subprocess.Popen(command, stdout=subprocess.DEVNULL,
                                                stderr=subprocess.PIPE)
            else:
                import sounddevice as sd
                self.stream = sd.InputStream(
                    samplerate=16000, channels=1, dtype="float32",
                    callback=lambda data, frames, timing, status: self.frames.append(data.copy()),
                )
                self.stream.start()
        except Exception:
            self.cleanup()
            raise

    def stop(self):
        if self.process:
            if self.process.poll() is None:
                self.process.send_signal(signal.SIGINT)
            try:
                _, errors = self.process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                _, errors = self.process.communicate()
            self.process = None
            if not self.audio_path or self.audio_path.stat().st_size < 2000:
                raise RuntimeError(errors.decode(errors="replace").strip() or "No microphone audio was recorded.")
        elif self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
            audio = np.concatenate(self.frames, axis=0).reshape(-1) if self.frames else np.array([])
            if audio.size < 6400:
                raise RuntimeError("Recording was too short. Please speak for at least a second.")
            pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
            with wave.open(str(self.audio_path), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(16000)
                out.writeframes(pcm.tobytes())
        else:
            raise RuntimeError("Microphone recording did not start.")
        return self.audio_path

    @classmethod
    def transcribe(cls, audio_path):
        from faster_whisper import WhisperModel

        with wave.open(str(audio_path), "rb") as source:
            frames = source.readframes(source.getnframes())
            samples = np.frombuffer(frames, dtype="<i2")
        audio = samples.astype("float32") / 32768
        if samples.size < 6400 or np.sqrt(np.mean(audio ** 2)) < 0.0015:
            return ""

        with cls._model_lock:
            if cls._model is None:
                cache = paths.model_cache_dir / "whisper"
                cache.mkdir(parents=True, exist_ok=True)
                cls._model = WhisperModel("base", device="cpu", compute_type="int8",
                                          download_root=str(cache),
                                          cpu_threads=max(1, min(4, os.cpu_count() or 2)))
            segments, _ = cls._model.transcribe(
                audio, task="translate", beam_size=2,
                vad_filter=True, condition_on_previous_text=False,
            )
            return " ".join(segment.text.strip() for segment in segments).strip()

    def cleanup(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        if self.audio_path:
            self.audio_path.unlink(missing_ok=True)
            self.audio_path = None
        self.frames.clear()
