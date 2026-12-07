import json

from token_report import summarize, to_markdown


def line(**kw):
    return json.dumps(kw)


def assistant(msg_id, usage=None, content=None, model="claude-opus-5-5", ts="2026-12-08T01:00:00Z"):
    msg = {"role": "assistant", "id": msg_id, "model": model, "content": content or []}
    if usage is not None:
        msg["usage"] = usage
    return line(timestamp=ts, message=msg)


U1 = {
    "input_tokens": 10,
    "cache_creation_input_tokens": 1000,
    "cache_read_input_tokens": 50_000,
    "output_tokens": 200,
    "cache_creation": {"ephemeral_1h_input_tokens": 1000},
}
U2 = {
    "input_tokens": 5,
    "cache_creation_input_tokens": 500,
    "cache_read_input_tokens": 80_000,
    "output_tokens": 100,
}


def test_usage_is_deduplicated_by_message_id_and_tools_counted_per_line():
    lines = [
        line(timestamp="2026-12-08T00:59:00Z", message={"role": "user", "content": "hi"}),
        assistant("m1", U1, [{"type": "text", "text": "x"}]),
        assistant("m1", U1, [{"type": "tool_use", "name": "Read"}]),  # same response, next block
        assistant("m2", U2, [{"type": "tool_use"}, {"type": "tool_use"}]),
        "not json",
    ]
    s = summarize("abcdef1234", lines)
    assert s.date  # local date of the first timestamp
    assert s.requests == 2
    assert s.tool_calls == 3
    assert s.cache_read == 130_000 and s.cache_write == 1500 and s.output_tokens == 300
    assert s.max_context == 80_505
    assert s.avg_context == (15 + 1500 + 130_000) // 2


def test_cost_uses_ttl_specific_write_price():
    s = summarize("s", [assistant("m1", U1)])
    # opus 5.5: input 4, output 20, cache read 0.20; 1h write = 2x input
    expected = (10 * 4 + 1000 * 8 + 50_000 * 0.20 + 200 * 20) / 1_000_000
    assert abs(s.cost_usd - expected) < 1e-9


def test_markdown_has_one_row_per_session():
    md = to_markdown([summarize("session-1", [assistant("m1", U1)])])
    assert md.count("\n") == 2 and "| session- |" in md
