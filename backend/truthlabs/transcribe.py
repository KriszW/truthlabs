import io
import logging
import threading
from typing import Protocol

import av
import numpy as np

from .errors import CheckError, ServiceError

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000


class AudioError(Exception):
    """The upload cannot be used. The message is shown to the user."""


class Transcriber(Protocol):
    def transcribe(self, samples: np.ndarray) -> str: ...


def decode_audio(data: bytes, max_seconds: int) -> np.ndarray:
    """Decode any format FFmpeg reads to 16 kHz mono samples.

    Stops as soon as the recording is too long: a small, highly compressed file could otherwise
    expand to gigabytes.
    """
    chunks: list[np.ndarray] = []
    total = 0
    try:
        with av.open(io.BytesIO(data)) as container:
            if not container.streams.audio:
                raise AudioError("That file has no audio in it.")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
            # The trailing None flushes samples still buffered in the resampler.
            for frame in _with_flush(container.decode(audio=0)):
                for out in resampler.resample(frame):
                    chunk = out.to_ndarray().reshape(-1)
                    total += chunk.size
                    if total > max_seconds * SAMPLE_RATE:
                        raise AudioError(
                            f"That recording is longer than {max_seconds // 60} minutes. "
                            "Trim it and try again."
                        )
                    chunks.append(chunk)
    except av.error.FFmpegError:
        raise AudioError(
            "That file could not be read as audio. Try an MP3, M4A, WAV, OGG or WebM file."
        ) from None
    if not total:
        raise AudioError("That recording is empty.")
    return np.concatenate(chunks)


def _with_flush(frames):
    yield from frames
    yield None


class WhisperTranscriber:
    """Runs OpenAI's Whisper speech recognition model on this machine.

    The weights load on first use. If they are not on disk yet, faster-whisper downloads them
    from Hugging Face.
    """

    def __init__(self, model: str, device: str, compute_type: str):
        self._options = (model, device, compute_type)
        self._model = None
        # One transcription at a time: each already uses every core or the whole GPU.
        self._lock = threading.Lock()

    def _load(self):
        from faster_whisper import WhisperModel

        model, device, compute_type = self._options
        try:
            return WhisperModel(model, device=device, compute_type=compute_type)
        except Exception as exc:
            log.exception("Could not load the Whisper model %r", model)
            raise ServiceError("Speech recognition is not set up correctly on the server.") from exc

    def transcribe(self, samples: np.ndarray) -> str:
        with self._lock:
            if self._model is None:
                self._model = self._load()
            segments, _info = self._model.transcribe(
                samples.astype(np.float32) / 32768.0,
                # Skips silence, where Whisper otherwise tends to make up words.
                vad_filter=True,
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
        if not text:
            raise CheckError("No speech was found in that recording.")
        return text
