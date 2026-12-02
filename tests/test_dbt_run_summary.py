"""The dbt summary the pipeline posts to /sync."""

import json

from dbt_run_summary import summarize_build, summarize_freshness, sync_body


def node(unique_id, status):
    return {"unique_id": unique_id, "status": status}


def test_summarize_build_counts_models_and_tests_by_outcome():
    run_results = {
        "elapsed_time": 31.47,
        "results": [
            node("model.ufc_data_pipeline.fct_fights", "success"),
            node("model.ufc_data_pipeline.fct_fight_rounds", "success"),
            node("model.ufc_data_pipeline.broken", "error"),
            node("test.ufc_data_pipeline.unique_fct_fights_fight_id", "pass"),
            node("test.ufc_data_pipeline.not_null_x", "pass"),
            node("test.ufc_data_pipeline.relationships_y", "warn"),
            node("test.ufc_data_pipeline.accepted_values_z", "error"),
            node("test.ufc_data_pipeline.downstream", "skipped"),
            node("seed.ufc_data_pipeline.something", "success"),
        ],
    }

    assert summarize_build(run_results) == {
        "models": 2,
        "tests_passed": 2,
        "tests_warned": 1,
        "tests_failed": 1,
        "elapsed_seconds": 31.5,
    }


def test_summarize_freshness_reports_the_worst_status_and_latest_load():
    sources = {
        "results": [
            {"status": "pass", "max_loaded_at": "2026-12-02T22:38:11+00:00"},
            {"status": "warn", "max_loaded_at": "2026-12-01T12:01:46+00:00"},
        ]
    }

    assert summarize_freshness(sources) == {
        "freshness": "warn",
        "latest_scrape_at": "2026-12-02T22:38:11+00:00",
    }


def test_summarize_freshness_with_nothing_to_report():
    assert summarize_freshness({}) == {}
    assert summarize_freshness({"results": [{"status": "something new"}]}) == {}


def test_sync_body_survives_missing_and_broken_files(tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")

    body = sync_body(str(tmp_path / "missing.json"), str(broken), github_run_id=None)

    assert body == {
        "trigger": "pipeline",
        "dbt": {"models": 0, "tests_passed": 0, "tests_warned": 0, "tests_failed": 0},
    }


def test_sync_body_includes_a_numeric_run_id(tmp_path):
    build = tmp_path / "build_results.json"
    build.write_text(json.dumps({"results": [node("test.x.y", "pass")]}), encoding="utf-8")

    assert sync_body(str(build), str(tmp_path / "none.json"), "46986661177")["github_run_id"] == 46986661177
    assert "github_run_id" not in sync_body(str(build), str(tmp_path / "none.json"), "abc")
