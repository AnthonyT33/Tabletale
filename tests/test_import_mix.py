import numpy as np
import pytest


def blocks_of(value, sizes):
    return [np.full(n, value, np.float32) for n in sizes]


def mixed(*streams):
    from core.importer import mix_streams
    return list(mix_streams([iter(s) for s in streams]))


def joined(blocks):
    return np.concatenate(blocks) if blocks else np.zeros(0, np.float32)


def test_a_single_stream_comes_out_sample_for_sample_whatever_its_block_sizes():
    source = blocks_of(0.25, [7000, 7000, 2000])

    out = mixed(source)

    assert all(b.ndim == 1 and b.dtype == np.float32 for b in out)
    assert len(joined(out)) == 16000
    assert np.allclose(joined(out), 0.25, atol=1e-6)


def test_two_streams_are_averaged_and_the_tail_of_the_longer_one_is_divided_by_the_stream_count_not_by_the_streams_left():
    a = blocks_of(0.6, [2, 2, 1])
    b = blocks_of(-0.2, [3])

    out = mixed(a, b)

    assert all(x.ndim == 1 and x.dtype == np.float32 for x in out)
    assert np.allclose(joined(out), [0.2, 0.2, 0.2, 0.3, 0.3], atol=1e-6)
    assert len(joined(out)) == 5


def test_an_empty_stream_still_counts_in_the_divisor_and_does_not_end_the_mix():
    a = blocks_of(0.9, [4])
    b = []
    c = blocks_of(0.3, [4])

    out = mixed(a, b, c)

    assert np.allclose(joined(out), [0.4] * 4, atol=1e-6)
    assert len(joined(out)) == 4


@pytest.mark.parametrize("streams", [[], [[], []]], ids=["no-streams", "two-empty-streams"])
def test_no_streams_or_only_empty_streams_give_nothing(streams):
    assert mixed(*streams) == []


def test_a_stream_is_advanced_only_after_everything_already_pulled_from_it_has_been_yielded():
    from core.importer import mix_streams
    received = [0]
    violations = []

    def stream(name, value, block, count):
        handed = 0
        for _ in range(count):
            if handed > received[0]:
                violations.append((name, handed, received[0]))
            handed += block
            yield np.full(block, value, np.float32)
        if handed > received[0]:
            violations.append((name, handed, received[0]))

    out = []
    for block in mix_streams([stream("A", 0.1, 100, 20), stream("B", 0.3, 500, 4)]):
        out.append(block)
        received[0] += len(block)

    assert violations == []
    assert len(joined(out)) == 2000
    assert np.allclose(joined(out), 0.2, atol=1e-6)


def test_a_stream_that_fails_part_way_fails_the_whole_mix_with_its_own_error():
    from core.importer import DecodeError, mix_streams

    def failing():
        yield np.full(100, 0.1, np.float32)
        raise DecodeError("x")

    with pytest.raises(DecodeError, match="x"):
        list(mix_streams([failing(), iter(blocks_of(0.2, [300]))]))
