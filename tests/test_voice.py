"""Voice input passes decoded samples to Whisper without PyAV file decoding."""

import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from ui.voice_input import VoiceQuery


class _WhisperStub:
    def transcribe(self, audio, **kwargs):
        assert isinstance(audio, np.ndarray)
        assert audio.dtype == np.float32
        assert audio.size == 32000
        return [type("Segment", (), {"text": "sample query"})()], None


class VoiceTests(unittest.TestCase):
    def test_transcribe_uses_waveform(self):
        with tempfile.TemporaryDirectory() as directory:
            audio_path = Path(directory) / "query.wav"
            samples = (np.sin(np.arange(32000) * 2 * np.pi * 440 / 16000)
                       * 1000).astype("<i2")
            with wave.open(str(audio_path), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(16000)
                out.writeframes(samples.tobytes())
            prior = VoiceQuery._model
            VoiceQuery._model = _WhisperStub()
            try:
                self.assertEqual(VoiceQuery.transcribe(audio_path), "sample query")
            finally:
                VoiceQuery._model = prior


if __name__ == "__main__":
    unittest.main()
