import threading

import pytest

from app.utils.file_parser import split_text_into_chunks


def _split_with_watchdog(text, chunk_size, overlap, timeout=5.0):
    """Run the splitter with a hard timeout so a regression fails, not hangs."""

    result = {}

    def target():
        try:
            result["chunks"] = split_text_into_chunks(text, chunk_size, overlap)
        except BaseException as error:  # pragma: no cover - re-raised below
            result["error"] = error

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(timeout)

    assert not worker.is_alive(), (
        "split_text_into_chunks did not finish for "
        f"chunk_size={chunk_size}, overlap={overlap}"
    )
    if "error" in result:
        raise result["error"]
    return result["chunks"]


def test_split_advances_when_a_sentence_break_falls_inside_the_overlap():
    # The first window snaps back to the ". " at offset 171, which is shorter
    # than the overlap. The next window must still move forward.
    text = ("a" * 170) + ". " + ("b" * 20000)

    chunks = _split_with_watchdog(text, chunk_size=500, overlap=160)

    assert chunks[0] == ("a" * 170) + "."
    assert all(chunk for chunk in chunks)
    assert chunks[-1].endswith("b")
    assert len("".join(chunks)) >= len(text)


def test_split_advances_with_an_overlap_close_to_the_chunk_size():
    text = "This is a sentence. " * 6000

    chunks = _split_with_watchdog(text, chunk_size=500, overlap=499)

    assert chunks
    assert all(chunk for chunk in chunks)
    assert chunks[-1].endswith("sentence.")


def test_split_advances_with_chinese_sentence_breaks():
    text = "这是一句话。" * 6000

    chunks = _split_with_watchdog(text, chunk_size=500, overlap=499)

    assert chunks
    assert all(chunk.endswith("。") for chunk in chunks)


@pytest.mark.parametrize(
    ("chunk_size", "overlap"),
    [(0, 0), (-1, 0), (500, -1), (500, 500), (500, 600)],
)
def test_split_rejects_impossible_chunk_parameters(chunk_size, overlap):
    with pytest.raises(ValueError):
        split_text_into_chunks("some text", chunk_size, overlap)


def test_split_keeps_the_requested_overlap_for_a_plain_text():
    text = "x" * 1200

    chunks = split_text_into_chunks(text, chunk_size=500, overlap=50)

    assert [len(chunk) for chunk in chunks] == [500, 500, 300]
    assert len("".join(chunks)) == len(text) + 2 * 50


def test_split_keeps_the_short_and_blank_text_behavior():
    assert split_text_into_chunks("short text", 500, 50) == ["short text"]
    assert split_text_into_chunks("   ", 500, 50) == []
