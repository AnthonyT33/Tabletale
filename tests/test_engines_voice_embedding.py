import sys
import types

import numpy as np
import pytest

UNAVAILABLE = "diarization_model_unavailable"


class Anything:
    """A stand-in for torch objects and pipeline internals that accepts any use and hands itself back."""

    def __call__(self, *args, **kwargs):
        return self

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return self

    def __getitem__(self, key):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Waveform:
    """A torch-tensor stand-in that keeps the real array and its shape, so the batch layout can be checked."""

    def __init__(self, array):
        self.array = np.asarray(array)

    def __getitem__(self, key):
        return Waveform(self.array[key])

    def unsqueeze(self, dim):
        return Waveform(np.expand_dims(self.array, dim))

    def reshape(self, *shape):
        return Waveform(self.array.reshape(*shape))

    view = reshape

    def to(self, *args, **kwargs):
        return self

    def float(self):
        return self

    contiguous = cpu = float


class EmbeddingModel(Anything):
    def __init__(self, output, seen):
        self.output = output
        self.seen = seen

    def __call__(self, *args, **kwargs):
        self.seen.extend(a for a in args if isinstance(a, Waveform))
        return np.array(self.output, np.float32)


class Pipe(Anything):
    """Every route to the speaker-embedding model answers with `output`; everything else is inert."""

    def __init__(self, output):
        self.output = output
        self.seen = []

    def __getattr__(self, name):
        if name in ("_embedding", "embedding", "embedding_model", "_embedding_model"):
            return EmbeddingModel(self.output, self.seen)
        return super().__getattr__(name)


def install_stubs(monkeypatch, pipe):
    from core import engines
    torch = types.ModuleType("torch")
    torch.__getattr__ = lambda name: Anything()
    for name in ("from_numpy", "as_tensor", "tensor", "asarray"):
        setattr(torch, name, lambda array, *args, **kwargs: Waveform(array))
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setattr(engines, "load_pipeline", lambda token: pipe)


def embed(audio=None):
    from core.engines import Engines
    return Engines().voice_embedding(np.ones(32000, np.float32) if audio is None else audio,
                                     token="tok", device="cpu")


def test_a_pipeline_that_cannot_be_loaded_raises_the_model_unavailable_error(monkeypatch):
    from core import engines
    from core.processing import ProcessingError
    monkeypatch.setattr(engines, "load_pipeline", lambda token: None)

    with pytest.raises(ProcessingError) as caught:
        embed()

    assert caught.value.kind == UNAVAILABLE


def test_an_embedding_model_that_yields_nan_gives_no_vector(monkeypatch):
    install_stubs(monkeypatch, Pipe([[np.nan, np.nan, np.nan, np.nan]]))

    assert embed() is None


def test_an_embedding_model_that_yields_numbers_gives_one_float32_vector_of_those_numbers(monkeypatch):
    install_stubs(monkeypatch, Pipe([[1.0, 2.0, 3.0, 4.0]]))

    vector = embed()

    assert vector.dtype == np.float32 and vector.shape == (4,)
    assert np.allclose(vector, [1, 2, 3, 4])


def test_the_audio_reaches_the_embedding_model_as_one_batch_of_one_channel_with_every_sample_in_order(monkeypatch):
    pipe = Pipe([[1.0, 2.0, 3.0, 4.0]])
    install_stubs(monkeypatch, pipe)
    audio = np.arange(32000, dtype=np.float32) / 32000

    embed(audio)

    assert [w.array.shape for w in pipe.seen] == [(1, 1, 32000)]
    assert np.array_equal(pipe.seen[0].array.reshape(-1), audio)
