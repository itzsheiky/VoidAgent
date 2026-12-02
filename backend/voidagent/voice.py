"""Persistent local microphone capture and Faster-Whisper transcription with RTX 4050 CUDA acceleration."""
from __future__ import annotations

import logging
import importlib.util
import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

logger = logging.getLogger("voidagent.voice")

# Ensure CUDA and cuBLAS/cuDNN DLLs can be loaded by ctranslate2 on Windows
_torch_spec = importlib.util.find_spec("torch")
_TORCH_LIB = Path(_torch_spec.origin).resolve().parent / "lib" if _torch_spec and _torch_spec.origin else None
if _TORCH_LIB and _TORCH_LIB.is_dir():
    try:
        os.add_dll_directory(str(_TORCH_LIB))
        if str(_TORCH_LIB) not in os.environ.get("PATH", ""):
            os.environ["PATH"] = str(_TORCH_LIB) + os.pathsep + os.environ.get("PATH", "")
    except Exception as _exc:
        logger.debug("Failed adding external torch lib dll directory: %s", _exc)

_VENV_CTRANSLATE2 = Path(__file__).resolve().parents[2] / ".venv" / "Lib" / "site-packages" / "ctranslate2"
if _VENV_CTRANSLATE2.is_dir():
    try:
        os.add_dll_directory(str(_VENV_CTRANSLATE2))
    except Exception:
        pass


class VoiceService:
    def __init__(self):
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._model = None
        self._model_device = None
        self._vad_model = None
        self._active_kind = None
        self._speaking = threading.Event()
        self._speak_proc = None
        self._latest_level = {"rms": 0.0, "peak": 0.0, "active": False, "speaking": False}
        self._settings = {"device": None, "sensitivity": 0.50, "speech_timeout": 15.0}

    def status(self):
        return {
            "available": os.name == "nt",
            "recognizer": "Faster-Whisper small.en",
            "device": self._settings["device"],
            "model_loaded": self._model is not None,
            "compute": self._model_device,
            "sensitivity": self._settings["sensitivity"],
            "speech_timeout": self._settings["speech_timeout"],
            "modes": ["push", "wake", "continuous"],
        }

    def configure(self, device=None, sensitivity=None, speech_timeout=None):
        if sensitivity is not None:
            self._settings["sensitivity"] = max(0.1, min(0.9, float(sensitivity)))
        if speech_timeout is not None:
            self._settings["speech_timeout"] = max(3.0, min(45.0, float(speech_timeout)))
        self._settings["device"] = device if device is not None and str(device).strip() != "" else None
        return self.status()

    def level(self):
        result = dict(self._latest_level)
        result["speaking"] = self._speaking.is_set()
        return result

    def devices(self):
        try:
            import sounddevice as sd
            devs = sd.query_devices()
            default_in = sd.default.device[0] if sd.default.device else None
            results = []
            for i, d in enumerate(devs):
                if d.get("max_input_channels", 0) > 0:
                    raw_name = d.get("name", f"Microphone {i}")
                    # Clean up long driver paths
                    clean_name = raw_name
                    if ";" in raw_name and "(" in raw_name:
                        parts = raw_name.split("(")
                        clean_name = parts[-1].rstrip(")")
                    results.append({
                        "index": i,
                        "name": clean_name,
                        "raw_name": raw_name,
                        "channels": d.get("max_input_channels", 1),
                        "default_samplerate": int(d.get("default_samplerate", 16000)),
                        "is_default": (i == default_in),
                    })
            return {"devices": results, "default_index": default_in}
        except Exception as exc:
            return {"error": str(exc), "devices": [], "default_index": None}

    def _load_model(self):
        with self._lock:
            if self._model is not None:
                return
            from faster_whisper import WhisperModel
            from voidagent.config import Settings
            model_dir = Settings.load().home / "models" / "faster-whisper-small.en"
            model_dir.mkdir(parents=True, exist_ok=True)

            # Try RTX 4050 CUDA acceleration first
            try:
                import ctranslate2
                if ctranslate2.get_cuda_device_count() > 0:
                    self._model = WhisperModel(
                        "small.en",
                        device="cuda",
                        compute_type="float16",
                        download_root=str(model_dir),
                        local_files_only=True,
                    )
                    # Warmup encode to verify CUDA cuBLAS kernels run without error
                    self._model.encode(np.zeros((1, 80, 3000), dtype=np.float32))
                    self._model_device = "cuda"
                    logger.info("Faster-Whisper small.en loaded on RTX 4050 CUDA (float16)")
                    return
            except Exception as exc:
                logger.warning("CUDA initialization failed (%s); falling back to CPU", exc)

            # CPU fallback with int8 quantization
            self._model = WhisperModel(
                "small.en",
                device="cpu",
                compute_type="int8",
                download_root=str(model_dir),
                local_files_only=True,
            )
            self._model_device = "cpu"
            logger.info("Faster-Whisper small.en loaded on CPU (int8)")

    def _load_vad(self):
        if self._vad_model is not None:
            return self._vad_model
        try:
            from silero_vad import load_silero_vad
            self._vad_model = load_silero_vad()
        except Exception as exc:
            logger.warning("Silero VAD failed to load (%s); will use adaptive energy VAD", exc)
            self._vad_model = None
        return self._vad_model

    def _transcribe(self, audio: np.ndarray, sample_rate: int):
        self._load_model()
        if sample_rate != 16000:
            import scipy.signal
            audio = scipy.signal.resample_poly(audio, 16000, sample_rate).astype(np.float32)

        # Light bandpass filtering to remove low rumble (<90Hz) and high hiss (>7800Hz)
        try:
            import scipy.signal
            sos = scipy.signal.butter(4, [90, 7800], btype="bandpass", fs=16000, output="sos")
            audio = scipy.signal.sosfilt(sos, audio).astype(np.float32)
        except Exception:
            pass

        # Normalize audio peak
        peak = float(np.max(np.abs(audio), initial=0.0))
        if peak > 0.001:
            audio = audio / max(peak, 0.01) * 0.9

        # Indian English pronunciation tuning + domain vocabulary prompt
        prompt = (
            "Indian English pronunciation. VoidAgent, open application, launch game, browse website, "
            "YouTube video, terminal command, cybersecurity, scan file, Python code, calculator."
        )

        segments, info = self._model.transcribe(
            audio,
            language="en",
            initial_prompt=prompt,
            vad_filter=True,
            vad_parameters={
                "min_silence_duration_ms": 600,
                "speech_pad_ms": 300,
                "threshold": max(0.25, min(0.75, self._settings["sensitivity"])),
            },
            beam_size=5,
            best_of=5,
            temperature=[0.0, 0.2, 0.4],
            condition_on_previous_text=False,
        )

        parts = list(segments)
        text = " ".join(s.text.strip() for s in parts).strip()
        confidence = 0.0
        if parts:
            avg_logprob = sum(float(s.avg_logprob) for s in parts) / len(parts)
            # Map avg_logprob (-1.0 to 0.0) into confidence (0.0 to 1.0)
            confidence = max(0.0, min(1.0, float(np.exp(avg_logprob))))

        return {
            "status": "recognized" if text else "no_speech",
            "text": text,
            "confidence": round(confidence, 3),
            "language": info.language if info else "en",
            "sample_rate": 16000,
            "compute": self._model_device,
        }

    def listen(self):
        if os.name != "nt":
            return {"status": "unavailable", "error": "Microphone capture is supported on Windows only"}
        if not self._lock.acquire(blocking=False):
            return {"status": "busy", "error": "Another microphone operation is active"}

        self._stop.clear()
        self._active_kind = "listen"
        self._latest_level["active"] = True

        try:
            import sounddevice as sd
            import torch

            device = self._settings["device"]
            input_info = None

            # Verify chosen microphone or gracefully fall back to default
            try:
                if device is not None:
                    device = int(device)
                    input_info = sd.query_devices(device, "input")
                else:
                    device = sd.default.device[0]
                    input_info = sd.query_devices(device, "input")
            except Exception as exc:
                logger.warning("Selected microphone %s unavailable (%s); falling back to default", device, exc)
                try:
                    device = sd.default.device[0]
                    input_info = sd.query_devices(device, "input")
                    self._settings["device"] = None
                except Exception as inner:
                    return {
                        "status": "microphone_error",
                        "error": f"No working microphone found: {inner}. Please connect a microphone.",
                    }

            vad_model = self._load_vad()
            native_rate = int(input_info.get("default_samplerate", 16000))

            # Prefer 16000Hz direct capture if device supports it; else capture native_rate
            rate = 16000
            try:
                sd.check_input_settings(device=device, samplerate=16000, channels=1, dtype="float32")
                rate = 16000
            except Exception:
                rate = native_rate

            block_samples = 512 if rate == 16000 else int(native_rate * 0.032)
            chunks = []
            level = {"rms": 0.0, "peak": 0.0}

            started = time.monotonic()
            speech_started = None
            last_voice = None
            voice_frames_count = 0

            # Dynamic adaptive noise calibration
            noise_floor = 0.003
            sensitivity = self._settings["sensitivity"]
            speech_timeout = self._settings["speech_timeout"]

            try:
                with sd.InputStream(
                    device=device,
                    samplerate=rate,
                    channels=1,
                    dtype="float32",
                    blocksize=block_samples,
                ) as stream:
                    while not self._stop.is_set():
                        # Echo cancellation: if assistant is speaking and user hasn't interrupted, mute/skip
                        if self._speaking.is_set():
                            data, _ = stream.read(block_samples)
                            frame = data[:, 0].astype(np.float32, copy=False)
                            rms = float(np.sqrt(np.mean(frame * frame)))
                            # Barge-in: if user speaks loud and clear while assistant speaks, stop speech!
                            if rms > 0.08:
                                logger.info("Barge-in detected: stopping speech synthesizer")
                                self.stop("speak")
                            else:
                                time.sleep(0.01)
                                continue

                        data, overflow = stream.read(block_samples)
                        if overflow:
                            continue

                        raw_frame = data[:, 0].astype(np.float32, copy=False)

                        # Resample to 16000Hz if needed
                        if rate != 16000:
                            import scipy.signal
                            frame_16k = scipy.signal.resample_poly(raw_frame, 16000, rate).astype(np.float32)
                        else:
                            frame_16k = raw_frame

                        rms = float(np.sqrt(np.mean(frame_16k * frame_16k)))
                        peak = float(np.max(np.abs(frame_16k)))
                        level.update(rms=round(rms, 4), peak=round(peak, 4))
                        self._latest_level.update(rms=rms, peak=peak, active=True)

                        now = time.monotonic()

                        # Adaptive noise floor adjustment during non-speech
                        if speech_started is None:
                            noise_floor = noise_floor * 0.95 + rms * 0.05

                        # Calculate adaptive energy threshold
                        adaptive_threshold = max(0.003, noise_floor * (1.5 + (1.0 - sensitivity) * 2.2))

                        # Voice Activity Detection: combine Silero VAD probability + energy
                        speech_detected = False
                        if vad_model is not None and frame_16k.size >= 512:
                            try:
                                tensor = torch.from_numpy(frame_16k[:512].copy())
                                prob = vad_model(tensor, 16000).item()
                                vad_threshold = max(0.20, min(0.65, 0.60 - sensitivity * 0.35))
                                speech_detected = (prob >= vad_threshold) and (rms >= adaptive_threshold * 0.8)
                            except Exception:
                                speech_detected = rms >= adaptive_threshold
                        else:
                            speech_detected = rms >= adaptive_threshold

                        if speech_detected:
                            voice_frames_count += 1
                            if speech_started is None:
                                speech_started = now
                            last_voice = now
                            chunks.append(frame_16k.copy())
                        else:
                            if speech_started is not None:
                                chunks.append(frame_16k.copy())

                        # Timeout if no speech ever started within speech_timeout
                        if speech_started is None:
                            if now - started > speech_timeout:
                                return {
                                    "status": "no_speech",
                                    "text": "",
                                    "confidence": 0.0,
                                    "message": f"No speech detected. Microphone level was low (RMS: {rms:.4f}, noise floor: {noise_floor:.4f}). Check if microphone is unmuted.",
                                    "input_level": level,
                                    "microphone": input_info.get("name", "Unknown"),
                                }
                        else:
                            # Natural pause handling: allow 1.6s of silence before closing
                            silence_tolerance = 1.6
                            speech_duration = now - speech_started
                            time_since_last_voice = now - last_voice if last_voice else 0

                            # Support both short commands (e.g. 1-2 words after 1.6s pause) and long conversations
                            if speech_duration >= 0.5 and time_since_last_voice >= silence_tolerance:
                                break
                            # Max speech cap (30s) to prevent runaway recording
                            if speech_duration >= 30.0:
                                break

                    if self._stop.is_set():
                        return {"status": "cancelled", "message": "Listening was cancelled"}

            except Exception as exc:
                return {
                    "status": "microphone_error",
                    "error": f"Audio capture error: {exc}. Verify device permissions in Windows.",
                    "input": input_info,
                }

            audio = np.concatenate(chunks) if chunks else np.array([], dtype=np.float32)
            if audio.size < 4000 or voice_frames_count < 3:
                return {
                    "status": "no_speech",
                    "text": "",
                    "confidence": 0.0,
                    "message": "Sound level was too low or brief to contain spoken words. Please speak clearly into your microphone.",
                    "input_level": level,
                    "calibration_rms": noise_floor,
                    "microphone": input_info.get("name", "Unknown"),
                }

            try:
                result = self._transcribe(audio, 16000)
                result.update(
                    input_level=level,
                    calibration_rms=round(noise_floor, 4),
                    microphone=input_info.get("name", "Unknown"),
                )
                if not result.get("text"):
                    result["status"] = "no_speech"
                    result["message"] = "Audio was recorded but no words could be recognized. Try speaking closer to the microphone."
                return result
            except Exception as exc:
                logger.exception("Transcription failed: %s", exc)
                return {
                    "status": "model_error",
                    "error": f"Transcription error: {exc}",
                    "compute": self._model_device,
                }

        except Exception as exc:
            logger.exception("Listen failed: %s", exc)
            return {"status": "microphone_error", "error": str(exc)}
        finally:
            self._active_kind = None
            self._latest_level["active"] = False
            self._lock.release()

    def stop(self, kind=None):
        stopped_anything = False
        if kind in (None, "speak"):
            self._speaking.clear()
            proc = self._speak_proc
            if proc is not None:
                try:
                    proc.terminate()
                    proc.kill()
                    stopped_anything = True
                except Exception:
                    pass
                self._speak_proc = None

        if kind in (None, "listen") and self._active_kind == "listen":
            self._stop.set()
            stopped_anything = True

        return stopped_anything

    def speak(self, text: str):
        if os.name != "nt":
            return {"status": "unavailable", "error": "Speech synthesis is supported on Windows only"}

        # Stop any previous utterance
        self.stop("speak")

        # Clean text for speech output
        clean_text = str(text).strip()[:3000]
        if not clean_text:
            return {"status": "complete", "completed": True}

        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; "
            "try { $s.Speak([Console]::In.ReadToEnd()) } finally { $s.Dispose() }"
        )

        self._speaking.set()
        try:
            proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self._speak_proc = proc

            try:
                _stdout, stderr = proc.communicate(input=clean_text, timeout=45)
                return {
                    "status": "complete" if proc.returncode == 0 else "error",
                    "completed": proc.returncode == 0,
                    "error": "" if proc.returncode == 0 else (stderr.strip()[-500:] or
                              f"Speech synthesizer exited with code {proc.returncode}"),
                }
            except subprocess.TimeoutExpired:
                proc.kill()
                return {"status": "timeout", "completed": False, "error": "Speech synthesis timed out"}
        except Exception as exc:
            return {"status": "error", "completed": False, "error": str(exc)}
        finally:
            self._speaking.clear()
            self._speak_proc = None

    def warmup(self):
        try:
            self._load_model()
            self._load_vad()
            return self.status()
        except Exception as exc:
            return {**self.status(), "model_error": str(exc)}
        finally:
            self._speaking.clear()


voice = VoiceService()
