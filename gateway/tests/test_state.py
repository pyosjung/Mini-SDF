from gateway.state import BridgeState, units_lost


def status(eq, s, reason=None):
    return {"ts": "t", "equipment": eq, "status": s, "idle_reason": reason}


def test_telemetry_only_larger_seq_per_machine():
    st = BridgeState()
    st.on_session("B1")
    assert st.accept_telemetry("A", 1)
    assert not st.accept_telemetry("A", 1)  # duplicate notification
    assert not st.accept_telemetry("A", 0)  # older
    assert st.accept_telemetry("A", 3)  # skipped 2 is fine (ingest reports the gap)
    assert st.accept_telemetry("B", 1)  # per machine


def test_seq_zero_before_first_tick_is_not_forwarded():
    st = BridgeState()
    st.on_session("B1")
    assert not st.accept_telemetry("A", 0)


def test_status_only_on_change_of_status_or_reason():
    st = BridgeState()
    assert st.status_changed(status("A", "IDLE", "STARVED"))
    assert not st.status_changed(status("A", "IDLE", "STARVED"))
    assert st.status_changed(status("A", "IDLE", "BLOCKED"))  # reason alone counts
    assert st.status_changed(status("A", "RUN"))
    assert st.status_changed(status("B", "RUN"))
    st.clear_status()  # MQTT reconnect: publish all again
    assert st.status_changed(status("A", "RUN"))


def test_same_boot_keeps_positions():
    st = BridgeState()
    assert st.on_session("B1")
    st.accept_telemetry("A", 5)
    st.status_changed(status("A", "RUN"))
    st.ack("B1", 10)
    assert not st.on_session("B1")  # OPC UA reconnect only
    assert st.acked == 10
    assert not st.accept_telemetry("A", 5)
    assert not st.status_changed(status("A", "RUN"))


def test_new_boot_resets_seq_status_and_acked():
    st = BridgeState()
    st.on_session("B1")
    st.accept_telemetry("A", 500)
    st.status_changed(status("A", "RUN"))
    st.ack("B1", 10)
    assert st.on_session("B2")  # simulator restarted
    assert st.acked == 0
    assert st.accept_telemetry("A", 1)  # seq starts at 1 again
    assert st.status_changed(status("A", "RUN"))


def test_ack_moves_forward_only_and_ignores_old_boot():
    st = BridgeState()
    st.on_session("B1")
    st.ack("B1", 5)
    st.ack("B1", 3)
    assert st.acked == 5
    st.on_session("B2")
    st.ack("B1", 7)  # a publish of the old boot that finished late
    assert st.acked == 0


def test_units_lost():
    assert units_lost(0, []) == 0
    assert units_lost(0, [{"unit_seq": 1}]) == 0
    assert units_lost(4, [{"unit_seq": 5}]) == 0
    assert units_lost(0, [{"unit_seq": 3}]) == 2  # 1, 2 pushed out
    assert units_lost(10, [{"unit_seq": 11}, {"unit_seq": 12}]) == 0
