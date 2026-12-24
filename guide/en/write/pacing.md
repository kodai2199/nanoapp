# Stop, Pause and time

What happens when the user presses **Stop**{.ui} or **Pause**{.ui}, and how to pace readings in time. The examples use the output curve of `fet-sweeps`, a plugin that ships with the app: a drain sweep for each gate voltage, with a
wait after each voltage change.

## A sweep with a wait {#sweep}

```python
--8<-- "plugins/fet-sweeps/fet_sweeps.py:sweeps"
```

`legs` makes the list of drain voltages and `walk`, in `fet_core.py`, steps the gate through its levels and the drain
through that list, giving each point once it has settled:

```python
--8<-- "plugins/fet-sweeps/fet_core.py:walk"
```

Two things to see in the loop:

- `run.sleep(settle)` waits for the instrument to settle after each voltage change. It is a
  checkpoint ([below](#checkpoints)).
- `run.progress(done, total)` tells the app how far the run is; a loop of your own calls it
  ([Readings paced in time](#time)).

`run.log(...)` writes a line in the run's log. A source meter holds the current to its **Current limit (compliance)**{.ui}
([The instruments](../use/instruments.md#limits)); a loop that must stop at a current of its own checks every reading,
logs and `break`s. The output still goes back to 0 V.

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

Without the app, Ctrl+C is Stop. In the folder `plugins/fet-sweeps` of a copy of NanoApp's repository, `settle=1` leaves a second between points, enough to try it, and
the plugin has three experiments, so the command names the one to run:

```sh
uv run python -m nanoapp_sdk run fet_sweeps:output_curve --role gate=a --role drain=b --set settle=1
```

```text
     vds (V)        vg (V)       ids (A)        ig (A)
           0             0             0             0
         0.5             0   9.93203e-12             0
           1             0   9.89837e-12             0
stopped: 3 points; the instruments are at their safe state
```

The number after `stopped:` is where Ctrl+C caught the run; it differs from one run to the next.

## Direct edges: jump, max_edge and check_level {#edges}

`set_voltage` on a source meter walks: a change larger than `max_step` is made in steps, with a wait between them. A
pulse is the opposite, one command to the new level. `jump(volts)` sends exactly one `set_voltage`, and never a walk:

```python
--8<-- "plugins/pulses/pulses/measure.py:jump"
```

What lets a jump through is the channel's `max_edge`, the "Largest direct edge" the user sets on the instrument, in V.
It is optional and empty by default, which means the channel allows no direct edge:

- `jump` raises `LimitError` when no `max_edge` is set, when the target is beyond `max_voltage`, or when the change from
  the last level is larger than `max_edge`. No level is set in any of these cases.
- If the run has set no level on the channel yet, `jump` reads the voltage back first to know the change.
- It is a checkpoint like any call to an instrument, so Stop and Pause act on it.

A run that jumps should say so before it starts: check the sequence against `picks[...].limits.get("max_edge")` in
`check`, as in [What a pick tells the code](roles.md#limits), so the user sees the row that is too large instead of a
failed run.

`check_level(volts)` refuses a level the channel cannot give, and sets no level. If the driver has a `check_level(channel,
volts)` method, it decides, and the Keithley driver does so against the instrument's envelope; otherwise the limit is
`max_voltage` or 200 V, whichever is smaller. Call it at the start of the run, on the channel, to refuse a bad level before
the first change:

```python
--8<-- "plugins/keithley/keithley/base.py:check_level"
```

A driver's `check_level` raises `LimitError` with a sentence the user can act on.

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
