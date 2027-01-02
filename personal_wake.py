"""Optional user-enrolled acoustic templates, complementary to Vosk."""
import json

from tools_gwen import ROOT

PROFILE = ROOT / ".runtime" / "personal-wake.dpapi"


def pcm16(data, rate):
    import numpy as np
    x = np.frombuffer(data, dtype="<i2")
    if rate == 16000 or not len(x):
        return data
    if rate % 16000 == 0:
        k = rate // 16000
        y = x[:len(x)//k*k].reshape(-1, k).mean(axis=1)
    else:
        y = np.interp(np.arange(round(len(x)*16000/rate)) * rate/16000, np.arange(len(x)), x)
    return y.astype("<i2").tobytes()


def features(data, rate):
    """Normalized log-band trajectories. Reject silence and very short impulses."""
    import numpy as np
    x = np.frombuffer(pcm16(data, rate), dtype="<i2").astype(float) / 32768
    if len(x) < 2400:
        return None
    frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::160]
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    active = np.flatnonzero(rms > max(.0015, rms.max() * .12))
    if len(active) < 12:
        return None
    frames = frames[active[0]:active[-1]+1]
    if len(frames) > 105:
        return None
    power = abs(np.fft.rfft(frames * np.hanning(400), n=512)) ** 2
    bands = np.add.reduceat(power[:, 3:185], [0,3,6,10,15,21,28,37,48,62,80,102,130,158], axis=1)
    log = np.log(bands + bands.max() * 1e-5)
    log -= log.mean(axis=1, keepdims=True)
    log /= np.maximum(np.linalg.norm(log, axis=1, keepdims=True), 1e-8)
    return log[np.linspace(0, len(log)-1, 24).round().astype(int)]


class Detector:
    def __init__(self, examples):
        import numpy as np
        self.templates = np.asarray(examples, dtype=float)
        if self.templates.shape != (3, 24, 14) or not np.isfinite(self.templates).all():
            raise ValueError("Invalid wake profile")

    def matches(self, sample):
        import numpy as np
        if sample is None:
            return False
        scores = (self.templates * sample).sum(axis=2).mean(axis=1)
        return np.count_nonzero(scores >= .90) >= 2

    def heard(self, frames, rate):
        # Limit search to the recent end of speech. Avoid matching old audio.
        audio = b"".join(frames)
        for ms in (400, 700, 1000):
            if self.matches(features(audio[-int(rate * ms / 1000)*2:], rate)):
                return True
        return False


def save(examples, path=PROFILE):
    import win32crypt
    detector = Detector(examples)
    if not all(detector.matches(s) for s in examples):
        raise ValueError("The samples differ too much. Try again in a quieter spot.")
    payload = json.dumps(detector.templates.tolist()).encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(win32crypt.CryptProtectData(payload, "GWEN wake", None, None, None, 1))
    tmp.replace(path)


def load(path=PROFILE):
    if not path.is_file():
        return None
    import win32crypt
    import pywintypes
    try:
        raw = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1]
        return Detector(json.loads(raw))
    except (OSError, ValueError, TypeError, pywintypes.error):
        return None
