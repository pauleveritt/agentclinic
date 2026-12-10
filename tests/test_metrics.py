from pathlib import Path

import pytest

from agentclinic import metrics as M

FIX = Path(__file__).parent / "fixtures"
SESSION = FIX / "mellum-q8-ext.session.jsonl"


def test_session_totals_match_the_old_table_script():
    """Mellum Q8 with extensions, 2026-12-09: the old table-rows.py gave these (gen 113 without its LM Studio rule)."""
    w = M.session_window(M.read_session(SESSION))
    assert (w.turns, w.tool_calls, w.failed_tool_calls, w.output_tokens) == (54, 51, 3, 13897)
    assert round(w.generation_tps) == 113
    assert round(w.prefill_tps) == 2050


def test_without_a_cache_split_generation_ignores_new_input_and_prefill_is_unknown():
    records = [
        {"type": "message", "timestamp": "2026-01-01T00:00:00Z", "message": {"role": "user"}},
        {
            "type": "message",
            "timestamp": "2026-01-01T00:00:10Z",
            "message": {"role": "assistant", "usage": {"input": 9000, "output": 500, "cacheRead": 0}},
        },
    ]
    w = M.session_window(records)
    assert w.generation_tps == 50
    assert w.prefill_tps is None


def test_window_limits_to_its_span():
    records = M.read_session(SESSION)
    stamps = [t for r in records if (t := M._stamp(r)) is not None]
    mid = stamps[len(stamps) // 2]
    a, b = M.session_window(records, stamps[0], mid), M.session_window(records, mid, stamps[-1] + 1)
    whole = M.session_window(records)
    assert a.turns + b.turns == whole.turns
    assert a.output_tokens + b.output_tokens == whole.output_tokens


def test_llama_cpp_server_log():
    r = M.server_rates((FIX / "mellum-q8-ext.server.log").read_text())
    assert r.requests == 54
    assert r.gen_tokens == 13897
    assert r.acceptance == pytest.approx(0.86, abs=0.01)


def test_ds4_server_log():
    r = M.server_rates((FIX / "ds4.server.log").read_text())
    assert r.prefill_tokens > 0 and r.gen_tokens > 0
    assert 60 < r.generation_tps < 75
    assert r.acceptance is None


def test_run_metrics_splits_stages_and_excludes_finish_from_timed_total():
    records = M.read_session(SESSION)
    stamps = [t for r in records if (t := M._stamp(r)) is not None]
    t0, t3 = stamps[0], stamps[-1] + 1
    t1, t2 = t0 + (t3 - t0) / 3, t0 + 2 * (t3 - t0) / 3
    stages = [
        {"phase": 2, "stage": "design", "start": t0, "end": t1},
        {"phase": 2, "stage": "plan", "start": t1, "end": t2},
        {"phase": 2, "stage": "finish", "start": t2, "end": t3},
    ]
    m = M.run_metrics(SESSION, stages, FIX / "mellum-q8-ext.server.log")
    assert [s["stage"] for s in m["stages"]] == ["design", "plan", "finish"]
    assert m["phases"]["2"]["timed_seconds"] == pytest.approx(t2 - t0)
    assert m["phases"]["2"]["finish_seconds"] == pytest.approx(t3 - t2)
    assert m["total"]["turns"] == 54
    assert m["server"]["requests"] == 54
