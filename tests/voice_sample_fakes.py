"""Fixtures for the DM voice-sample tests: sample files on disk, scripted decoders and a view-model rig."""
import hashlib
import json
from pathlib import Path

import numpy as np
from import_fakes import FakeDecoder, FakeFile

SR = 16000
FLAC_NAME = "voice_sample.flac"
INFO_NAME = "voice_sample.json"
HOSTILE = "<b>x</b>"


def message(key, **fields):
    from app.messages import MESSAGES
    return MESSAGES[key].format(**fields)


def ramp(samples, reverse=False):
    """A deterministic signal whose values are exact 16-bit steps, so a FLAC round trip is bit-exact."""
    data = ((np.arange(samples) % 2000 - 1000).astype(np.float32) / 32768).astype(np.float32)
    return data[::-1].copy() if reverse else data


def seconds(value):
    return int(round(value * SR))


def write_flac(path, data):
    import soundfile
    soundfile.write(str(path), data, SR, format="FLAC", subtype="PCM_16")
    return Path(path).read_bytes()


def read_flac(path):
    import soundfile
    return soundfile.read(str(path), dtype="float32")[0]


def sha_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_sample(campaign, length=12.0, *, person="Jordan", sha=None, reverse=False):
    """A valid saved sample: the FLAC of `length` seconds and its JSON; returns the audio written."""
    campaign = Path(campaign)
    campaign.mkdir(parents=True, exist_ok=True)
    data = ramp(seconds(length), reverse)
    write_flac(campaign / FLAC_NAME, data)
    put_info(campaign, {"person": person, "sha256": sha or sha_of(campaign / FLAC_NAME)})
    return data


def put_info(campaign, info):
    (Path(campaign) / INFO_NAME).write_text(json.dumps(info), encoding="utf-8")


def read_info(campaign):
    return json.loads((Path(campaign) / INFO_NAME).read_text(encoding="utf-8"))


def read_audio(path):
    return read_flac(path)


def one_file(path, samples, block=SR, **kwargs):
    return FakeDecoder({path: FakeFile(samples, block=block, duration=len(samples) / SR, **kwargs)})


class CountingDecoder(FakeDecoder):
    def __init__(self, files):
        super().__init__(files)
        self.opened = []

    def blocks(self, path):
        self.opened.append(str(path))
        return super().blocks(path)


class FlakyEncoder:
    """Writes 16 kHz mono PCM_16 FLAC like the recorder's encoder, except that the first `fail` writes raise `error`."""

    def __init__(self, fail=0, error=None):
        self.fail = fail
        self.error = error if error is not None else OSError("disk full")
        self.writes = 0

    def write(self, f, audio16k):
        import soundfile
        self.writes += 1
        if self.writes <= self.fail:
            raise self.error
        soundfile.write(f, audio16k, SR, format="FLAC", subtype="PCM_16")


def party_file(campaign, *names):
    Path(campaign).mkdir(parents=True, exist_ok=True)
    rows = "".join(f'"{name}" = "x"\n' for name in names)
    (Path(campaign) / "campaign.toml").write_text("[party]\n" + rows, encoding="utf-8")


class SampleRig:
    """A campaign folder with a scripted decoder holding good, broken, empty and short recordings."""

    def __init__(self, campaign, *, party=("Jordan", "Anthony"), encoder_fails=0, encoder_error=None):
        self.campaign = Path(campaign)
        self.campaign.mkdir(parents=True, exist_ok=True)
        if party:
            party_file(self.campaign, *party)
        self.dir = self.campaign.parent / "recordings"
        self.dir.mkdir(exist_ok=True)
        self.good, self.broken, self.empty, self.short = (
            str(self.dir / name) for name in ("memo 12-10.M4A", "broken.m4a", "empty.wav", "short.ogg"))
        self.decoder = CountingDecoder({
            self.good: FakeFile(ramp(seconds(12)), block=SR, duration=12.0),
            self.broken: FakeFile(ramp(SR), block=SR, duration=1.0, fail_on_open=True),
            self.empty: FakeFile(np.zeros(0, np.float32), block=SR, duration=0.0),
            self.short: FakeFile(ramp(seconds(5)), block=SR, duration=5.0)})
        self.encoder = FlakyEncoder(encoder_fails, encoder_error)

    def vm(self):
        from app.voice_sample_vm import VoiceSampleViewModel
        return VoiceSampleViewModel(self.campaign, decoder=self.decoder, encoder=self.encoder)

    def factory(self):
        made, folders = [], []

        def make(*args, **kwargs):
            folders.append(Path(args[0] if args else next(iter(kwargs.values()))))
            made.append(self.vm())
            return made[-1]
        make.made, make.folders = made, folders
        return make
