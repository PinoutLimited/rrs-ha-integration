"""The log file is written in batches, with repeats of a message folded."""

import json

import pytest
from log_buffer import REPEAT_WINDOW_SECONDS, LogBuffer, message_key


def record(ts: str, message: str = "Can't connect to 192.168.13.83", level="ERROR"):
    return {"ts": ts, "level": level, "name": "roombapy.remote_client", "message": [message]}


def lines(buffer: LogBuffer, now: float, everything: bool = False) -> list[dict]:
    return [json.loads(line) for line in buffer.drain(now, everything)]


def test_a_message_is_written_once_and_its_repeats_are_counted():
    buffer = LogBuffer()
    for i in range(20):  # every 30 s, as a device that cannot be reached
        buffer.add(record(f"t{i}"), now=i * 30)

    # Still inside the window: only the first occurrence is written.
    assert [line["ts"] for line in lines(buffer, now=19 * 30 + 1)] == ["t0"]

    # When the window closes, one line stands for the repeats.
    [folded] = lines(buffer, now=REPEAT_WINDOW_SECONDS + 1)
    assert folded["ts"] == "t19"
    assert folded["repeats"] == 19 and folded["first_ts"] == "t0"


def test_after_the_window_the_message_is_written_again():
    buffer = LogBuffer()
    buffer.add(record("a"), now=0)
    buffer.drain(now=1)
    buffer.add(record("b"), now=REPEAT_WINDOW_SECONDS + 5)

    assert [line["ts"] for line in lines(buffer, now=REPEAT_WINDOW_SECONDS + 6)] == ["b"]


def test_different_messages_are_not_folded():
    buffer = LogBuffer()
    buffer.add(record("a", "first"), now=0)
    buffer.add(record("b", "second"), now=1)
    buffer.add(record("c", "first", level="WARNING"), now=2)

    assert [line["ts"] for line in lines(buffer, now=3)] == ["a", "b", "c"]


def test_draining_everything_closes_the_windows():
    buffer = LogBuffer()
    buffer.add(record("a"), now=0)
    buffer.add(record("b"), now=10)

    [first, folded] = lines(buffer, now=11, everything=True)

    assert first["ts"] == "a" and folded["repeats"] == 1
    assert buffer.drain(now=12) == []


def test_a_single_occurrence_leaves_no_folded_line():
    buffer = LogBuffer()
    buffer.add(record("a"), now=0)
    buffer.drain(now=1)

    assert buffer.drain(now=REPEAT_WINDOW_SECONDS + 1) == []


@pytest.mark.parametrize(
    "first, second",
    [
        (  # go2rtc: 177 of these were 177 "unique issues" (HT00012)
            "21:04:15.080 WRN producer.go:177 > error=EOF url=rtsp://10.0.0.4:554/stream1",
            "23:12:56.336 WRN producer.go:177 > error=EOF url=rtsp://10.0.0.4:554/stream1",
        ),
        ("(<AlexaLogin object at 0x7f12ab34cd0>,)", "(<AlexaLogin object at 0x7f12aa>,)"),
        ("[1234567890123] Error handling message", "[1234567890456] Error handling message"),
        ("late since 2026-12-30T21:04:15+00:00", "late since 2026-12-31T09:00:01.5Z"),
    ],
)
def test_a_time_or_an_object_address_does_not_make_a_new_message(first, second):
    assert message_key(record("a", first)) == message_key(record("b", second))


@pytest.mark.parametrize(
    "first, second",
    [
        ("Cannot connect to 10.0.0.15:80", "Cannot connect to 10.0.0.16:80"),
        ("No reply from 00:12:34:56:78:90", "No reply from 00:12:34:56:78:91"),
        ("No reply from 0x00124b0022ad1234", "No reply from 0x00124b0022ad1235"),
        ("No reply from the device at 0x1a2b", "No reply from the device at 0x1a2c"),
        ("Update took 12 s", "Update took 13 s"),
    ],
)
def test_what_may_name_another_device_keeps_messages_apart(first, second):
    assert message_key(record("a", first)) != message_key(record("b", second))
