# Stop, Pause and time

What happens when the user presses **Stop**{.ui} or **Pause**{.ui}, and how to pace readings in time. The examples use the output curve, a plugin that ships with the app: a drain sweep for each gate voltage, with a
wait after each voltage change.

## A sweep with a wait {#sweep}

```python
--8<-- "plugins/output-curve/output_curve.py:sweeps"
```

Two things to see in the loop:

- `run.sleep(settle)` waits for the instrument to settle after each voltage change. It is a
  checkpoint ([below](#checkpoints)).
- `run.sweep(...)` yields the voltages and tells the app how far the run is; a loop of your own calls
  `run.progress(done, total)` ([Readings paced in time](#time)).

`run.log(...)` writes a line in the run's log. A source meter does not limit the current itself: a loop that must
not pass a current checks every reading, logs and `break`s. The output still goes back to 0 V.

## Stop and Pause checkpoints {#checkpoints}

**Stop**{.ui} and **Pause**{.ui} act at a **checkpoint**, not in the middle of a line. Every call to
`run` (`emit`, `log`, `progress`, `sweep`, `sleep`) is a checkpoint, and so is every instrument
call. A long wait is one all the way through: `run.sleep(settle)` ends early on Stop, and paused time
does not count. Use `run.sleep`, never `time.sleep`.

- **Pause** suspends the experiment at the next checkpoint until **Resume**{.ui}.
- **Stop** raises `Aborted` at the next checkpoint and the channel returns to 0 V. `Aborted` is not an
  ordinary error: `except Exception` does not catch it, and it should not be caught. Clean up in
  `finally`.

A loop with no `run` call and no instrument call needs `run.check()` inside, or Stop waits for the
loop to end.

Without the app, Ctrl+C is Stop. In the folder of the output curve, `settle=1` leaves a second between points,
enough to try it:

```sh
uv run python -m nanoapp_sdk run --role gate=a --role drain=b --set settle=1
```

```text
     vds (V)        vg (V)       ids (A)        ig (A)
           0             0             0             0
         0.5             0   9.93203e-12             0
           1             0   9.89837e-12             0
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
the run is; `run.sweep` does it for you, a loop of your own calls it. A fragment,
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
