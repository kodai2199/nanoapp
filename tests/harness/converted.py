"""The screen test modules converted to declared handles, by screen. Each list is read by its
guard in `tests/rules/test_*_handles.py` (no lookup by objectName in the source) and by the
autouse fixture `no_object_name_fallback` in `tests/conftest.py`, which fails a test of a
listed module when `Screen.handle` fell back to an objectName while it ran: the runtime half of
every guard is that fixture, so the guards re-run no module."""

from __future__ import annotations

BENCH = ["test_bench_screen_role_cards.py"]
EXPERIMENTS = ["test_experiments_screen.py", "test_experiments_screen_filter.py"]
RUNS = [
    "test_runs_screen.py",
    "test_run_subtitle_app.py",
    "test_runs_compare_key.py",
    "test_runs_screen_scope_and_moves.py",
    "test_run_source_card.py",
    "test_coded_record_window.py",
    "test_runs_analysis_row.py",
    "test_runs_window_keys_and_compare.py",
    "test_runs_screen_open.py",
]
ANALYSE = [
    "test_analyse_form.py",
    "test_analyse_form_language.py",
    "test_analyse_sheet.py",
    "test_analysis_problems_app.py",
    "test_analysis_wording_window.py",
    "test_runs_analysis_parameters.py",
]
COMPARE = [
    "test_compare_view.py",
    "test_compare_problems_app.py",
    "test_compare_language.py",
]
# The experiment page (part 1 of wave L3b converted these; part 2 takes the rest)
PAGE = [
    "test_experiment_page_bold_readings.py",
    "test_experiment_run_end_offers.py",
    "test_experiment_page_belongs.py",
    "test_experiment_page_free_during_run.py",
    "test_experiment_page_sections.py",
    "test_experiment_page_focus.py",
    "test_experiment_page_layout.py",
    "test_experiment_page_params.py",
    "test_experiment_page_roles.py",
    "test_experiment_page.py",
    "test_experiment_page_queue.py",
    "test_experiment_page_queue_blockers.py",
    "test_experiment_page_confirm.py",
    "test_experiment_page_queue_geometry.py",
    "test_experiment_page_queue_real.py",
    "test_experiment_page_run.py",
    "test_experiment_page_result.py",
    "test_experiment_page_ending.py",
    "test_experiment_page_outputs.py",
    "test_experiment_page_saved_as.py",
    "test_experiment_page_real.py",
    "test_sections.py",
    "test_log_keys_app.py",
]

# module -> (screen class, path prefix); "" matches any class or any path
CHECKED: dict[str, tuple[str, str]] = {
    **{name: ("BenchScreen", "") for name in BENCH},
    **{name: ("ExperimentsScreen", "") for name in EXPERIMENTS},
    **{name: ("RunsScreen", "") for name in RUNS},
    **{name: ("RunsScreen", "analyse") for name in ANALYSE},
    **{name: ("", "") for name in COMPARE},
    **{name: ("", "") for name in PAGE},
}
