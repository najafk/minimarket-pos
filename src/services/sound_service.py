"""Layanan notifikasi suara offline saat pembayaran QRIS masuk (Chime WAV + TTS Bahasa Indonesia).

Bekerja 100% offline di Windows (menggunakan ``winsound`` + Windows SAPI PowerShell)
tanpa ketergantungan internet, dan tetap aman (tidak crash) di lingkungan headless/Linux.
"""

import math
from pathlib import Path
import struct
import subprocess
import sys
import threading
from typing import Optional, Union
import wave

from src import database

_ONES = (
    "",
    "satu",
    "dua",
    "tiga",
    "empat",
    "lima",
    "enam",
    "tujuh",
    "delapan",
    "sembilan",
    "sepuluh",
    "sebelas",
)


def number_to_indonesian_words(amount: float) -> str:
    """Mengubah nominal angka menjadi teks terbilang Bahasa Indonesia."""
    n = int(round(abs(float(amount))))
    if n == 0:
        return "nol"

    def _spell(val: int) -> str:
        if val < 12:
            return _ONES[val]
        if val < 20:
            return f"{_ONES[val - 10]} belas"
        if val < 100:
            puluh, sisa = divmod(val, 10)
            return f"{_ONES[puluh]} puluh" + (f" {_spell(sisa)}" if sisa else "")
        if val < 200:
            sisa = val - 100
            return "seratus" + (f" {_spell(sisa)}" if sisa else "")
        if val < 1000:
            ratus, sisa = divmod(val, 100)
            return f"{_ONES[ratus]} ratus" + (f" {_spell(sisa)}" if sisa else "")
        if val < 2000:
            sisa = val - 1000
            return "seribu" + (f" {_spell(sisa)}" if sisa else "")
        if val < 1_000_000:
            ribu, sisa = divmod(val, 1000)
            return f"{_spell(ribu)} ribu" + (f" {_spell(sisa)}" if sisa else "")
        if val < 1_000_000_000:
            juta, sisa = divmod(val, 1_000_000)
            return f"{_spell(juta)} juta" + (f" {_spell(sisa)}" if sisa else "")
        miliar, sisa = divmod(val, 1_000_000_000)
        return f"{_spell(miliar)} miliar" + (f" {_spell(sisa)}" if sisa else "")

    prefix = "minus " if float(amount) < 0 else ""
    return f"{prefix}{_spell(n)}"


def format_qris_announcement(amount: float) -> str:
    """Membuat kalimat pengumuman suara pembayaran QRIS masuk."""
    terbilang = number_to_indonesian_words(amount)
    return f"Pembayaran QRIS masuk sebesar {terbilang} rupiah. Terima kasih."


def ensure_chime_wav(output_path: Optional[Union[str, Path]] = None) -> Path:
    """Menghasilkan file nada ding-dong 2-tone (WAV) murni Python jika belum ada."""
    wav_path = (
        Path(output_path)
        if output_path is not None
        else (database.DATA_DIR / "sounds" / "qris_chime.wav")
    )
    if wav_path.exists() and wav_path.stat().st_size > 44:
        return wav_path

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    sample_rate = 22050
    # Dua nada harmonis ramah telinga kasir: C6 (1046.5 Hz) -> E6 (1318.5 Hz)
    notes = ((1046.5, 0.22), (1318.5, 0.38))
    frames = bytearray()

    for freq, duration in notes:
        total_samples = int(sample_rate * duration)
        for i in range(total_samples):
            t = i / sample_rate
            # Envelope fade-in cepat & exponential decay lembut seperti bel kasir
            attack = min(1.0, i / (sample_rate * 0.015))
            decay = math.exp(-4.5 * t)
            amp = 0.45 * attack * decay
            sample = amp * (
                0.75 * math.sin(2.0 * math.pi * freq * t)
                + 0.25 * math.sin(2.0 * math.pi * (freq * 2.0) * t)
            )
            pcm_val = max(-32767, min(32767, int(sample * 32767)))
            frames.extend(struct.pack("<h", pcm_val))

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

    return wav_path


def _play_audio_sync(wav_path: Path, announcement: str, speak_text: bool) -> None:
    """Memutar chime WAV lalu TTS offline secara aman tanpa melempar error ke UI."""
    try:
        if sys.platform.startswith("win"):
            import winsound  # type: ignore[import-not-found]

            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)

            if speak_text:
                safe_text = announcement.replace("'", "''")
                ps_script = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'id-*' } | Select-Object -First 1; "
                    "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
                    "$s.Rate = 0; "
                    f"$s.Speak('{safe_text}');"
                )
                subprocess.run(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        else:
            # Fallback opsional di Linux desktop jika aplay/espeak tersedia (tidak crash jika tidak ada)
            for cmd in (["aplay", "-q", str(wav_path)], ["paplay", str(wav_path)]):
                try:
                    subprocess.run(
                        cmd,
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                    )
                    break
                except FileNotFoundError:
                    continue

            if speak_text:
                for cmd in (
                    ["espeak-ng", "-v", "id", announcement],
                    ["espeak", "-v", "id", announcement],
                ):
                    try:
                        subprocess.run(
                            cmd,
                            check=False,
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                            timeout=10,
                        )
                        break
                    except FileNotFoundError:
                        continue
    except Exception:
        # Jangan pernah mengganggu alur kasir bila audio/speaker tidak tersedia
        pass


def play_qris_notification(
    amount: float,
    speak_text: bool = True,
    async_play: bool = True,
    mode: str = "auto",
    chime_path: Optional[Union[str, Path]] = None,
) -> dict:
    """Memutar notifikasi suara pembayaran QRIS masuk secara non-blocking.

    Args:
        amount: Nominal transaksi QRIS yang masuk.
        speak_text: Jika True, ucapkan nominal dengan TTS setelah nada chime.
        async_play: Jika True, jalankan di thread background agar UI tidak macet.
        mode: ``'auto'`` (putar suara di desktop) atau ``'simulate'`` (untuk unit test).
    """
    if mode not in ("auto", "simulate"):
        raise ValueError("mode harus 'auto' atau 'simulate'.")

    wav_path = ensure_chime_wav(chime_path)
    announcement = format_qris_announcement(amount)

    if mode == "simulate":
        return {
            "played": False,
            "mode": "simulate",
            "wav_path": str(wav_path),
            "announcement": announcement,
        }

    if async_play:
        thread = threading.Thread(
            target=_play_audio_sync,
            args=(wav_path, announcement, speak_text),
            daemon=True,
        )
        thread.start()
    else:
        _play_audio_sync(wav_path, announcement, speak_text)

    return {
        "played": True,
        "mode": "auto",
        "wav_path": str(wav_path),
        "announcement": announcement,
    }
