"""Convert and preview audio with ffmpeg."""

import os
import re
import shutil
import subprocess
import sys
import tempfile

TARGET_MEAN_DB = -18.0   # average loudness every track is brought to
PEAK_DB = -1.0
MAX_LIMITING_DB = 6.0    # how far the limiter may push peaks down

FORMATS = {
    "MP3 128 kbps": ("mp3", ["-c:a", "libmp3lame", "-b:a", "128k",
                             "-write_xing", "0", "-id3v2_version", "0"]),
    "WAV 16-bit": ("wav", ["-c:a", "pcm_s16le", "-fflags", "+bitexact"]),
}
DEFAULT_FORMAT = "MP3 128 kbps"
SAMPLE_RATE = "44100"

_TRIM_START = "silenceremove=start_periods=1:start_threshold=-50dB"
TRIM = ",".join([_TRIM_START, "areverse", _TRIM_START, "areverse"])


class AudioError(Exception):
    pass


def find_ffmpeg():
    """Next to the program, on PATH, or from the imageio-ffmpeg package."""
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    local = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), exe)
    if getattr(sys, "frozen", False) and os.path.isfile(local):
        return local
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        return None


def _run(args):
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise AudioError("ffmpeg tidak ditemukan. Lihat README bagian Instal.")
    flags = 0x08000000 if os.name == "nt" else 0   # CREATE_NO_WINDOW
    proc = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-y"] + args,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          stdin=subprocess.DEVNULL, creationflags=flags)
    text = proc.stderr.decode("utf-8", "replace")
    if proc.returncode != 0:
        lines = [x for x in text.strip().splitlines() if x.strip()]
        raise AudioError("Audio tidak bisa diproses: %s" % (lines[-1] if lines else "?"))
    return text


def measure(path, trim=False):
    """Return (mean dB, peak dB, seconds)."""
    chain = (TRIM + "," if trim else "") + "volumedetect"
    text = _run(["-i", path, "-vn", "-af", chain, "-f", "null", "-"])
    mean = re.search(r"mean_volume: (-?[\d.]+) dB", text)
    peak = re.search(r"max_volume: (-?[\d.]+) dB", text)
    times = re.findall(r"time=(\d+):(\d+):([\d.]+)", text)
    if not mean or not peak:
        raise AudioError("Tidak ada suara di file ini.")
    h, m, s = times[-1] if times else (0, 0, 0)
    return float(mean.group(1)), float(peak.group(1)), int(h) * 3600 + int(m) * 60 + float(s)


def gain_for(mean, peak):
    return min(TARGET_MEAN_DB - mean, PEAK_DB - peak + MAX_LIMITING_DB)


def convert(source, target, fmt):
    """Trim silence, even out the loudness, write mono. Return seconds."""
    mean, peak, _ = measure(source, trim=True)
    if peak < -60:
        raise AudioError("File ini hening (tidak ada suara).")
    chain = "%s,volume=%.2fdB,alimiter=limit=%.3f:level=disabled" % (
        TRIM, gain_for(mean, peak), 10 ** (PEAK_DB / 20))
    ext, codec = FORMATS[fmt]
    part = target + ".part." + ext
    try:
        _run(["-i", source, "-vn", "-map_metadata", "-1", "-af", chain,
              "-ar", SAMPLE_RATE, "-ac", "1"] + codec + [part])
        seconds = measure(part)[2]
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return seconds


class Player:
    """Preview on this computer: decode to WAV, then use the system player."""

    def __init__(self):
        self._proc = None
        self._dir = tempfile.mkdtemp(prefix="pcless-sound-")
        self._wav = os.path.join(self._dir, "preview.wav")

    def play(self, path):
        self.stop()
        _run(["-i", path, "-vn", "-c:a", "pcm_s16le", self._wav])
        if os.name == "nt":
            import winsound
            winsound.PlaySound(self._wav, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        for cmd in (["paplay"], ["aplay", "-q"], ["afplay"]):
            if shutil.which(cmd[0]):
                self._proc = subprocess.Popen(cmd + [self._wav], stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL)
                return
        raise AudioError("Pemutar tidak ada. Pasang alsa-utils.")

    def stop(self):
        if os.name == "nt":
            import winsound
            winsound.PlaySound(None, 0)
        elif self._proc is not None:
            if self._proc.poll() is None:
                self._proc.terminate()
            self._proc.wait()
            self._proc = None

    def close(self):
        self.stop()
        shutil.rmtree(self._dir, ignore_errors=True)
