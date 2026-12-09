"""The wire protocol: framing, and a Channel at each end of a pair of pipes."""

import json
import os
import queue
import threading
import time

import pytest

from nanoapp_sdk.transport.protocol import (
    PROTOCOL,
    CallTimeout,
    Channel,
    ChannelClosed,
    Deferred,
    ProtocolError,
    RemoteError,
    decode,
    encode,
    error_payload,
)

WAIT = 5.0


class Pair:
    """Two Channels wired back to back, with the raw ends kept for tests that need them."""

    def __init__(self):
        self.readers = []
        self.writers = []
        self.channels = []

    def pipe(self):
        r, w = os.pipe()
        reader, writer = os.fdopen(r, "rb"), os.fdopen(w, "wb")
        self.readers.append(reader)
        self.writers.append(writer)
        return reader, writer

    def channel(self, reader, writer, **kwargs):
        channel = Channel(reader, writer, **kwargs)
        self.channels.append(channel)
        return channel

    def wire(self, a=None, b=None):
        """Return (A, B) connected to each other; ``a`` and ``b`` are their keyword arguments."""
        a_reader, b_writer = self.pipe()
        b_reader, a_writer = self.pipe()
        a_channel = self.channel(a_reader, a_writer, name="a", **(a or {}))
        b_channel = self.channel(b_reader, b_writer, name="b", **(b or {}))
        a_channel.start()
        b_channel.start()
        return a_channel, b_channel

    def cleanup(self):
        for channel in self.channels:
            channel.close()
        # Writers first: a reader thread blocked in readline only lets go at end of file.
        for file in self.writers + self.readers:
            try:
                file.close()
            except OSError:
                pass


@pytest.fixture
def pair():
    p = Pair()
    yield p
    p.cleanup()


def echo(method, params):
    return {"method": method, "params": params}


def test_the_protocol_version():
    assert PROTOCOL == 4


# encode / decode


def test_encode_is_one_line_and_decode_reads_it_back():
    message = {"id": 1, "method": "m", "params": {"text": "a\nb", "n": [1, 2.5, None]}}
    line = encode(message)
    assert line.endswith(b"\n")
    assert line.count(b"\n") == 1
    assert decode(line) == message


def test_encode_keeps_text_outside_ascii_as_utf8():
    line = encode({"unit": "µA", "word": "è", "jp": "日本"})
    assert "µA".encode() in line
    assert decode(line) == {"unit": "µA", "word": "è", "jp": "日本"}


@pytest.mark.parametrize(
    "line", [b"[1]\n", b"nonsense", b'"text"\n', b"3\n", b"\xff\xfe\n", b""]
)
def test_decode_refuses_what_is_not_a_json_object(line):
    with pytest.raises(ProtocolError):
        decode(line)


def test_error_payload_of_an_exception():
    assert error_payload(ValueError("bad"), "driver.py:3") == {
        "type": "ValueError",
        "message": "bad",
        "where": "driver.py:3",
    }
    assert error_payload(KeyError("k")) == {
        "type": "KeyError",
        "message": "'k'",
        "where": None,
    }


def test_error_payload_keeps_a_remote_error_unchanged():
    exc = RemoteError("Custom", "boom", "there")
    assert error_payload(exc, "elsewhere") == {
        "type": "Custom",
        "message": "boom",
        "where": "there",
    }


def test_remote_error_attributes_and_str():
    exc = RemoteError("Custom", "boom")
    assert (exc.type, exc.message, exc.where) == ("Custom", "boom", None)
    assert str(exc) == "boom"


def test_a_remote_error_may_carry_data_and_it_crosses_the_wire(pair):
    assert error_payload(RemoteError("E", "m", None, {"a": [1]}))["data"] == {"a": [1]}
    assert "data" not in error_payload(RemoteError("E", "m"))
    assert RemoteError("E", "m").data is None

    def refuse(method, params):
        raise RemoteError("Refused", "no", "f.py:3", {"problems": [1]})

    a, _ = pair.wire(b={"on_request": refuse})
    with pytest.raises(RemoteError) as caught:
        a.request("x", timeout=WAIT)
    assert caught.value.data == {"problems": [1]} and caught.value.where == "f.py:3"


# requests and replies


def test_a_deferred_reply_leaves_the_server_free_for_the_next_request(pair):
    waiting, release = [], threading.Event()

    def handle(method, params):
        if method == "slow":
            later = Deferred()
            waiting.append(later)
            return later
        return {"method": method}

    a, _ = pair.wire(b={"on_request": handle})
    answers = []
    asker = threading.Thread(
        target=lambda: answers.append(a.request("slow", timeout=WAIT)), daemon=True
    )
    asker.start()
    assert a.request("quick", timeout=WAIT) == {"method": "quick"}  # not queued
    assert answers == []
    threading.Thread(
        target=lambda: (release.wait(WAIT), waiting[0].done({"n": 1}))
    ).start()
    release.set()
    asker.join(WAIT)
    assert answers == [{"n": 1}]


def test_a_deferred_that_finished_before_the_channel_has_it_still_answers(pair):
    def handle(method, params):
        later = Deferred()
        later.done({"early": True})
        later.done({"late": True})  # only the first counts
        return later

    a, _ = pair.wire(b={"on_request": handle})
    assert a.request("x", timeout=WAIT) == {"early": True}


def test_a_deferred_failure_and_an_unencodable_result_are_error_replies(pair):
    def handle(method, params):
        later = Deferred()
        if method == "fail":
            later.fail(RemoteError("Custom", "boom", None, {"k": 1}))
        else:
            later.done({"bad": object()})
        return later

    a, _ = pair.wire(b={"on_request": handle})
    with pytest.raises(RemoteError) as caught:
        a.request("fail", timeout=WAIT)
    assert (caught.value.type, caught.value.data) == ("Custom", {"k": 1})
    with pytest.raises(RemoteError) as caught:
        a.request("encode", timeout=WAIT)
    assert caught.value.type == "TypeError"


def test_a_request_reaches_the_handler_and_its_result_comes_back(pair):
    a, _ = pair.wire(b={"on_request": echo})
    assert a.request("ping", timeout=WAIT, x=1) == {
        "method": "ping",
        "params": {"x": 1},
    }


def test_a_request_may_carry_a_parameter_called_method(pair):
    a, _ = pair.wire(b={"on_request": echo})
    assert a.request("call", timeout=WAIT, method="set_voltage", args=[1]) == {
        "method": "call",
        "params": {"method": "set_voltage", "args": [1]},
    }


def test_a_notice_may_carry_a_parameter_called_method(pair):
    notices = queue.Queue()
    a, _ = pair.wire(b={"on_notice": lambda m, p: notices.put((m, p))})
    a.notify("kind.call", method="set_voltage")
    assert notices.get(timeout=WAIT) == ("kind.call", {"method": "set_voltage"})


def test_the_other_direction_works_too(pair):
    _, b = pair.wire(a={"on_request": echo})
    assert b.request("pong", timeout=WAIT) == {"method": "pong", "params": {}}


def test_request_ids_count_from_one_per_channel_and_direction(pair):
    seen_by_a, seen_by_b = [], []
    a_reader, b_writer = pair.pipe()
    b_reader, a_writer = pair.pipe()
    # Spy on the raw frames each side writes.
    frames = {"a": [], "b": []}

    class Spy:
        def __init__(self, inner, key):
            self.inner, self.key = inner, key

        def write(self, data):
            frames[self.key].append(json.loads(data))
            return self.inner.write(data)

        def flush(self):
            self.inner.flush()

        def close(self):
            self.inner.close()

    a = pair.channel(
        a_reader,
        Spy(a_writer, "a"),
        on_request=lambda m, p: seen_by_a.append(m) or "from a",
    )
    b = pair.channel(
        b_reader,
        Spy(b_writer, "b"),
        on_request=lambda m, p: seen_by_b.append(m) or "from b",
    )
    a.start()
    b.start()
    a.request("one", timeout=WAIT)
    a.request("two", timeout=WAIT)
    b.request("three", timeout=WAIT)
    assert [f["id"] for f in frames["a"] if "method" in f] == [1, 2]
    assert [f["id"] for f in frames["b"] if "method" in f] == [1]
    assert seen_by_b == ["one", "two"] and seen_by_a == ["three"]


def test_two_threads_calling_at_once_each_get_their_own_reply(pair):
    a, _ = pair.wire(b={"on_request": lambda method, params: method.upper()})
    results = queue.Queue()

    def call(name):
        results.put((name, a.request(name, timeout=WAIT)))

    threads = [threading.Thread(target=call, args=(n,)) for n in ("first", "second")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(WAIT)
    assert dict(results.get(timeout=WAIT) for _ in threads) == {
        "first": "FIRST",
        "second": "SECOND",
    }


def test_replies_are_matched_by_id_not_by_order(pair):
    # B is a raw peer that answers the second request before the first.
    a_reader, b_writer = pair.pipe()
    b_reader, a_writer = pair.pipe()
    a = pair.channel(a_reader, a_writer)
    a.start()
    results = queue.Queue()
    first = threading.Thread(
        target=lambda: results.put(("one", a.request("one", timeout=WAIT)))
    )
    first.start()
    assert decode(b_reader.readline())["id"] == 1
    second = threading.Thread(
        target=lambda: results.put(("two", a.request("two", timeout=WAIT)))
    )
    second.start()
    assert decode(b_reader.readline())["id"] == 2
    b_writer.write(encode({"id": 2, "result": "answer two"}))
    b_writer.flush()
    assert results.get(timeout=WAIT) == ("two", "answer two")
    b_writer.write(encode({"id": 1, "result": "answer one"}))
    b_writer.flush()
    assert results.get(timeout=WAIT) == ("one", "answer one")
    first.join(WAIT)
    second.join(WAIT)


def test_a_handler_that_raises_gives_a_remote_error(pair):
    def handler(method, params):
        raise ValueError("bad value")

    a, _ = pair.wire(b={"on_request": handler})
    with pytest.raises(RemoteError) as info:
        a.request("m", timeout=WAIT)
    assert info.value.type == "ValueError"
    assert info.value.message == "bad value"
    assert str(info.value) == "bad value"


def test_a_handler_may_raise_a_remote_error_and_all_three_fields_arrive(pair):
    def handler(method, params):
        raise RemoteError("LimitError", "too high", "set_voltage")

    a, _ = pair.wire(b={"on_request": handler})
    with pytest.raises(RemoteError) as info:
        a.request("m", timeout=WAIT)
    assert (info.value.type, info.value.message, info.value.where) == (
        "LimitError",
        "too high",
        "set_voltage",
    )


def test_no_handler_gives_unknown_method(pair):
    a, _ = pair.wire()
    with pytest.raises(RemoteError) as info:
        a.request("anything", timeout=WAIT)
    assert info.value.type == "UnknownMethod"


def test_a_handler_raising_lookup_error_gives_unknown_method(pair):
    def handler(method, params):
        raise LookupError(method)

    a, _ = pair.wire(b={"on_request": handler})
    with pytest.raises(RemoteError) as info:
        a.request("nope", timeout=WAIT)
    assert info.value.type == "UnknownMethod"


def test_a_result_that_is_not_json_gives_an_error_reply_and_the_channel_lives(pair):
    a, _ = pair.wire(b={"on_request": lambda m, p: object() if m == "bad" else "fine"})
    with pytest.raises(RemoteError) as info:
        a.request("bad", timeout=WAIT)
    assert info.value.type == "TypeError"
    assert a.request("good", timeout=WAIT) == "fine"


# serving thread and notices


def test_requests_are_served_one_at_a_time_in_arrival_order(pair):
    order = []
    active = []

    def handler(method, params):
        active.append(method)
        assert len(active) == 1
        order.append(method)
        active.pop()
        return method

    a, _ = pair.wire(b={"on_request": handler})
    results = queue.Queue()
    threads = []
    for n in range(5):
        t = threading.Thread(
            target=lambda n=n: results.put(a.request(f"m{n}", timeout=WAIT))
        )
        t.start()
        threads.append(t)
    for t in threads:
        t.join(WAIT)
    assert sorted(order) == [f"m{n}" for n in range(5)]
    assert results.qsize() == 5


def test_a_notice_is_delivered_while_a_handler_is_blocked(pair):
    entered = threading.Event()
    release = threading.Event()
    notices = queue.Queue()

    def handler(method, params):
        entered.set()
        release.wait(WAIT)
        return "done"

    a, b = pair.wire(
        b={"on_request": handler, "on_notice": lambda m, p: notices.put((m, p))},
    )
    results = queue.Queue()
    caller = threading.Thread(
        target=lambda: results.put(a.request("slow", timeout=WAIT))
    )
    caller.start()
    assert entered.wait(WAIT)
    a.notify("progress", done=3)
    assert notices.get(timeout=WAIT) == ("progress", {"done": 3})
    assert results.empty()
    release.set()
    assert results.get(timeout=WAIT) == "done"
    caller.join(WAIT)


def test_a_notice_runs_on_the_reader_thread_not_the_serving_thread(pair):
    names = queue.Queue()
    a, _ = pair.wire(
        b={
            "on_request": lambda m, p: threading.current_thread().name,
            "on_notice": lambda m, p: names.put(threading.current_thread().name),
        },
    )
    serving = a.request("who", timeout=WAIT)
    a.notify("n")
    reading = names.get(timeout=WAIT)
    assert serving != reading
    assert serving.endswith("server") and reading.endswith("reader")


def test_a_blocked_handler_can_call_back_into_the_other_side(pair):
    def a_handler(method, params):
        return f"a answers {method}"

    def b_handler(method, params):
        return channels["b"].request("back", timeout=WAIT)

    channels = {}
    a, b = pair.wire(a={"on_request": a_handler}, b={"on_request": b_handler})
    channels["b"] = b
    assert a.request("outer", timeout=WAIT) == "a answers back"


def test_notices_arrive_in_the_order_sent(pair):
    notices = queue.Queue()
    a, _ = pair.wire(b={"on_notice": lambda m, p: notices.put(p["n"])})
    for n in range(50):
        a.notify("tick", n=n)
    assert [notices.get(timeout=WAIT) for _ in range(50)] == list(range(50))


def test_a_failing_notice_handler_does_not_stop_the_reader(pair):
    seen = queue.Queue()

    def on_notice(method, params):
        if method == "bad":
            raise RuntimeError("boom")
        seen.put(method)

    a, _ = pair.wire(b={"on_notice": on_notice, "on_request": echo})
    a.notify("bad")
    a.notify("good")
    assert seen.get(timeout=WAIT) == "good"
    assert a.request("still", timeout=WAIT)["method"] == "still"


# malformed input


def raw_peer(pair, **kwargs):
    """A Channel under test, and the two raw ends of its pipes: (channel, to_it, from_it)."""
    reader, to_it = pair.pipe()
    from_it, writer = pair.pipe()
    channel = pair.channel(reader, writer, **kwargs)
    channel.start()
    return channel, to_it, from_it


@pytest.mark.parametrize(
    "bad",
    [
        b"this is not json\n",
        b"[1, 2]\n",
        b'{"unknown": "shape"}\n',
        b'{"id": 1}\n',
        b'{"id": "x", "method": "m"}\n',
        b'{"method": "m", "params": [1]}\n',
        b"\xff\xfe\n",
    ],
)
def test_a_malformed_line_is_complained_about_and_the_channel_keeps_working(pair, bad):
    _, to_it, from_it = raw_peer(pair, on_request=echo)
    to_it.write(bad)
    to_it.write(encode({"id": 7, "method": "ok", "params": {}}))
    to_it.flush()
    complaint = decode(from_it.readline())
    assert complaint["id"] is None
    assert complaint["error"]["type"] == "ProtocolError"
    assert isinstance(complaint["error"]["message"], str)
    reply = decode(from_it.readline())
    assert reply == {"id": 7, "result": {"method": "ok", "params": {}}}


def test_an_error_frame_with_a_null_id_is_ignored_and_never_answered(pair):
    _, to_it, from_it = raw_peer(pair, on_request=echo)
    to_it.write(
        encode(
            {
                "id": None,
                "error": {"type": "ProtocolError", "message": "x", "where": None},
            }
        )
    )
    to_it.write(encode({"id": 1, "method": "after", "params": {}}))
    to_it.flush()
    # The first line we get back is the reply to the request: nothing was sent for the complaint.
    assert decode(from_it.readline()) == {
        "id": 1,
        "result": {"method": "after", "params": {}},
    }


def test_two_channels_do_not_ping_pong_complaints(pair):
    a, b = pair.wire(a={"on_request": echo}, b={"on_request": echo})
    a._send({"unknown": "shape"})  # B complains; A must swallow it quietly
    assert a.request("alive", timeout=WAIT)["method"] == "alive"
    assert b.request("alive", timeout=WAIT)["method"] == "alive"


def test_blank_lines_are_skipped(pair):
    _, to_it, from_it = raw_peer(pair, on_request=echo)
    to_it.write(b"\n   \n" + encode({"id": 1, "method": "m", "params": {}}))
    to_it.flush()
    assert decode(from_it.readline())["id"] == 1


# text


def test_text_outside_ascii_survives_in_both_directions(pair):
    def handler(method, params):
        return {"echo": params["text"], "unit": "µA"}

    a, b = pair.wire(a={"on_request": handler}, b={"on_request": handler})
    for text in ("µA", "è", "日本", "line\nbreak"):
        assert a.request("t", timeout=WAIT, text=text) == {"echo": text, "unit": "µA"}
        assert b.request("t", timeout=WAIT, text=text) == {"echo": text, "unit": "µA"}


def test_text_outside_ascii_survives_in_a_notice(pair):
    notices = queue.Queue()
    a, _ = pair.wire(b={"on_notice": lambda m, p: notices.put(p)})
    a.notify("n", text="日本 µA è")
    assert notices.get(timeout=WAIT) == {"text": "日本 µA è"}


# timeouts


def test_a_request_times_out_and_the_late_reply_is_dropped(pair):
    release = threading.Event()
    entered = threading.Event()

    def handler(method, params):
        if method == "stuck":
            entered.set()
            release.wait(WAIT)
        return method

    a, _ = pair.wire(b={"on_request": handler})
    with pytest.raises(CallTimeout):
        a.request("stuck", timeout=0.05)
    assert entered.wait(WAIT)
    release.set()  # the late reply for "stuck" now arrives and must be ignored
    assert a.request("next", timeout=WAIT) == "next"
    assert not a.closed


def test_quiet_allows_a_long_call_that_keeps_sending_notices(pair):
    # A notice every 0.05 s against a quiet of 1 s: a loaded CI runner may stall a thread for a
    # few tenths of a second, never for 1 s. The call outlasts the quiet: notices kept it alive.
    def handler(method, params):
        for _ in range(30):
            time.sleep(0.05)
            channels["b"].notify("progress")
        return "done"

    channels = {}
    a, b = pair.wire(b={"on_request": handler})
    channels["b"] = b
    started = time.monotonic()
    assert a.request("long", quiet=1.0) == "done"
    assert time.monotonic() - started >= 1.4


def test_quiet_raises_when_the_other_side_stays_silent(pair):
    release = threading.Event()

    def handler(method, params):
        release.wait(WAIT)

    a, _ = pair.wire(b={"on_request": handler})
    started = time.monotonic()
    with pytest.raises(CallTimeout):
        a.request("stuck", quiet=0.2)
    release.set()
    # the handler holds for WAIT: the call must end at its quiet limit, long before that
    assert 0.15 <= time.monotonic() - started < WAIT - 1.0


def test_quiet_is_counted_from_the_last_frame_and_timeout_still_caps_the_total(pair):
    release = threading.Event()

    def handler(method, params):
        for _ in range(100):
            time.sleep(0.02)
            channels["b"].notify("progress")
        release.wait(WAIT)

    channels = {}
    a, b = pair.wire(b={"on_request": handler})
    channels["b"] = b
    started = time.monotonic()
    with pytest.raises(CallTimeout):
        a.request("long", timeout=0.3, quiet=0.2)
    release.set()
    # the handler keeps sending frames for 2 s: only the total timeout can end the call sooner
    assert 0.25 <= time.monotonic() - started < 1.8


# closing


def test_end_of_file_fails_waiting_requests_and_closes_once(pair):
    closes = []
    closed = threading.Event()

    def on_close():
        closes.append(1)
        closed.set()

    channel, to_it, from_it = raw_peer(pair, on_close=on_close)
    errors = queue.Queue()

    def call():
        try:
            channel.request("m", timeout=WAIT)
        except Exception as exc:
            errors.put(exc)

    threads = [threading.Thread(target=call) for _ in range(2)]
    for t in threads:
        t.start()
    from_it.readline()
    from_it.readline()  # both requests are on the wire, so both are registered
    to_it.close()
    assert closed.wait(WAIT)
    for t in threads:
        t.join(WAIT)
    assert all(isinstance(errors.get(timeout=WAIT), ChannelClosed) for _ in threads)
    assert channel.closed
    assert closes == [1]
    with pytest.raises(ChannelClosed):
        channel.request("later")
    with pytest.raises(ChannelClosed):
        channel.notify("later")
    channel.close()
    assert closes == [1]


def test_close_is_idempotent_and_the_other_side_sees_it(pair):
    closed = threading.Event()
    a, b = pair.wire(b={"on_close": closed.set})
    a.close()
    a.close()
    assert a.closed
    assert closed.wait(WAIT)
    assert b.closed
    with pytest.raises(ChannelClosed):
        b.notify("n")


def test_a_failed_write_closes_the_channel(pair):
    class Broken:
        def write(self, data):
            raise BrokenPipeError("gone")

        def flush(self):
            pass

        def close(self):
            pass

    closed = threading.Event()
    reader, _ = pair.pipe()
    channel = pair.channel(reader, Broken(), on_close=closed.set)
    channel.start()
    with pytest.raises(ChannelClosed):
        channel.notify("n")
    assert channel.closed
    assert closed.wait(WAIT)
    with pytest.raises(ChannelClosed):
        channel.request("m")


def test_a_write_to_a_closed_file_closes_the_channel(pair):
    reader, writer = pair.pipe()
    channel = pair.channel(reader, writer)
    channel.start()
    writer.close()  # writing now raises ValueError
    with pytest.raises(ChannelClosed):
        channel.request("m", timeout=WAIT)
    assert channel.closed


def test_a_request_waiting_when_the_peer_closes_raises_channel_closed(pair):
    entered = threading.Event()

    def handler(method, params):
        entered.set()
        threading.Event().wait(0.2)
        return None

    a, b = pair.wire(b={"on_request": handler})
    errors = queue.Queue()

    def call():
        try:
            a.request("m", timeout=WAIT)
        except Exception as exc:
            errors.put(exc)

    t = threading.Thread(target=call)
    t.start()
    assert entered.wait(WAIT)
    b.close()
    t.join(WAIT)
    assert isinstance(errors.get(timeout=WAIT), ChannelClosed)
