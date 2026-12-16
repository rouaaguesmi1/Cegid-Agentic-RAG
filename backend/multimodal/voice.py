"""Voice processing using OpenAI Whisper and TTS APIs."""
from __future__ import annotations

import io

import openai

import config

TTS_VOICES = {"alloy", "echo", "fable", "onyx", "nova", "shimmer"}
TTS_MAX_CHARS = 4096


def _client() -> openai.OpenAI:
    if not config.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY not set")
    return openai.OpenAI(api_key=config.OPENAI_API_KEY, timeout=config.LLM_TIMEOUT_S)


def speech_to_text(audio_bytes: bytes, filename: str) -> str:
    audio = io.BytesIO(audio_bytes)
    audio.name = filename       # the API infers the format from the extension
    return _client().audio.transcriptions.create(
        model=config.OPENAI_STT_MODEL, file=audio
    ).text


def text_to_speech(text: str, voice: str = config.OPENAI_TTS_VOICE) -> bytes:
    return _client().audio.speech.create(
        model=config.OPENAI_TTS_MODEL, voice=voice, input=text
    ).read()
