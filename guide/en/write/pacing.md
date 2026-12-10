# Stop, Pause and time

What happens when the user presses **Stop**{.ui} or **Pause**{.ui}, and how to pace readings in time. The examples use the
fuller IV curve below, which adds to the one of [your first experiment](first-experiment.md) a wait after
each voltage, a progress bar, a log line and a current limit.

## The fuller IV curve {#iv-curve}

```python
--8<-- "plugins/iv-curve/iv_curve.py:imports"


--8<-- "plugins/iv-curve/iv_curve.py:experiment"
```

Four things are new, all in the loop and in two more parameters:

- `run.sleep(settle)` waits for the instrument to settle after each voltage change. It is a
  checkpoint ([below](#checkpoints)).
- `run.progress(n + 1, points)` tells the app how far the run is.
- `run.log(...)` writes a line in the run's log.
- `limit` is a current the sweep must not pass: the source meter does not limit the current by
  itself, so the loop checks every reading, logs it and `break`s. The output still goes back to 0 V.

## Stop and Pause checkpoints {#checkpoints}

**Stop**{.ui} and **Pause**{.ui} act at a **checkpoint**, not in the middle of a line. Every call to
`run` (`emit`, `log`, `progress`, `sweep`, `sleep`) is a checkpoint, and so is every instrument
call. A long wait is one all the way through: `run.sleep(settle)` ends early on Stop, and paused time
does not count. Use `run.sleep`, never `time.sleep`.

- **Pause** holds the experiment at the next checkpoint until **Resume**{.ui}.
- **Stop** raises `Aborted` at the next checkpoint and the channel returns to 0 V. `Aborted` is not an
  ordinary error: `except Exception` does not catch it, and it should not be caught. Clean up in
  `finally`.

A loop with no `run` call and no instrument call needs `run.check()` inside, or Stop waits for the
loop to end.

Without the app, Ctrl+C is Stop. In the folder of the fuller IV curve, `settle=1` leaves a second between points,
enough to try it:

```sh
uv run python -m nanoapp_sdk run --role smu=c --set settle=1
```

```text
       v (V)         i (A)
          -1   9.41705e-10
       -0.95  -1.39659e-09
        -0.9  -6.79724e-10
stopped: 3 points; the instruments are at their safe state
```

The number after `stopped:` is where Ctrl+C caught the run; it differs from one run to the next.

## The elapsed column {#elapsed}

NanoApp appends one column to every point, `elapsed`: seconds since the run began, pauses included.
It is the only reserved name, and a plot cannot use it. For current against time, declare and emit a
time column of your own ([reference](reference.md#names)).

## Readings paced in time {#time}

An experiment that reads every few seconds for a while, instead of sweeping a value, needs the point
count and a wait. The count is the duration over the interval plus one, because there is a reading at
0 s and another at the end. Use `round`, not `int` (`0.3 / 0.1` is `2.9999999999999996`), and give the
interval a `min` in its `Param` so it cannot be zero. `run.progress(done, total)` tells the app how far
the run is; `run.sweep` does it for you, a loop of your own calls it, as the IV curve does. A fragment,
assuming `duration` and `interval` are parameters in seconds, `smu` a source-meter role and `i` the
only column:

```python
points = round(duration / interval) + 1
for n in range(points):
    run.emit(i=smu.measure_current())
    run.progress(n + 1, points)
    if n < points - 1:
        run.sleep(interval)
```

Each reading takes time of its own, so the real spacing exceeds `interval`; `elapsed` records when
each point was taken.
