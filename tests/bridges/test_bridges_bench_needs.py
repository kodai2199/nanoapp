"""The bench's next step is per experiment: a role only one experiment needs does not hold the others."""

from tools.fakes import bench as bench_fake
from nanoapp.bridges.bench.convert import convert


def test_the_limits_step_looks_at_the_roles_of_the_ready_experiments_only() -> None:
    view = bench_fake.view(
        roles=(
            bench_fake.role("gate", "smu1:a", limits_state="none"),
            bench_fake.role("monitor", None, needed_by=("Output curve",)),
        ),
        ready=False,
    )
    assert convert(view, {}, {})["todo"] == {"code": "set-limits", "name": "gate"}
