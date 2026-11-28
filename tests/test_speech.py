"""Speech tests that need no microphone and no Whisper model (fake audio and mocks)."""
import os
import sys
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from speech import audio_capture, stt_whisper
from speech.wake_word import is_wake_phrase, wait_for_wake_word


def test_silence_detection_logic():
    audio_capture.test_stops_after_silence_and_trims()
    audio_capture.test_no_speech_returns_empty()
    audio_capture.test_background_noise_is_not_speech()
    audio_capture.test_max_duration_is_respected()


def test_text_cleanup_and_stt_never_crashes():
    stt_whisper.test_clean_text()
    stt_whisper.test_missing_file_returns_empty_string()
    stt_whisper.test_too_short_audio_returns_empty_string()
    stt_whisper.test_empty_array_returns_empty_string()


def test_wake_phrase_detection():
    for text in ["hey linux", "Hey, Linux!", "hey linex open firefox", "hay linux"]:
        assert is_wake_phrase(text), text
    for text in ["open firefox", "hello", "", "a nice day"]:
        assert not is_wake_phrase(text), text


def test_wake_word_loop_with_fake_audio():
    heard = iter(["nothing", "blah", "hey linux"])
    assert wait_for_wake_word(listen=lambda: np.ones(10, dtype=np.int16), transcribe=lambda a: next(heard), max_attempts=5)
    assert not wait_for_wake_word(listen=lambda: np.ones(10, dtype=np.int16), transcribe=lambda a: "no", max_attempts=3)


def test_listen_and_transcribe_never_crashes():
    import speech

    with mock.patch("speech.audio_capture.record_until_silence", side_effect=OSError("no microphone")):
        assert speech.listen_and_transcribe() == ""


def test_pipeline_wrapper_statuses():
    from speech import pipeline

    with mock.patch("speech.listen_and_transcribe", return_value="open firefox"):
        assert pipeline.run_pipeline() == {"status": "ok", "text": "open firefox"}
    with mock.patch("speech.listen_and_transcribe", return_value=""):
        assert pipeline.run_pipeline() == {"status": "no_speech", "text": ""}
