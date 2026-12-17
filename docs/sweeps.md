# Sweep reference

All sweeps are methods of `CapacitanceWorker`. Each returns the QCoDeS run id(s). Sweeps with two directions save DOWN and UP in two separate datasets. All accept:

- `addname`: suffix appended to the dataset name
- `C_name`: name of the capacitance column (default `"C"`)
- `abort_event`: optional `threading.Event` to stop the sweep from another thread (raises `MeasurementAborted`)

## Utilities (no recording)

| method | action |
|---|---|
| `set_Vg(V, step=0.01, delay=0.1)` | gentle ramp of the gate voltage to V |
| `set_Vac(Vrms)` | oscillator amplitude (Vrms) |
| `set_frequency(f)` | oscillator frequency (Hz) |
| `excitation()` | returns `(f, Vrms)` read on the oscillator |
| `go_to_B(B, ramp_rate=0.005)` | ramps the magnet and waits for it to reach B |
| `wait_stabilization(T, tol=0.016, ...)` | waits until the Lakeshore reads T ± tol |

## 1D sweeps

### `sweep_gate(Vg_initial, Vg_final, npts=None, v_step=None, delay=0.1, n_periods=0, auto_tc=False, tc_periods=3, tc_settle=5)`
Single gate sweep from Vg_initial to Vg_final (descending if Vg_final < Vg_initial) at the current excitation frequency. Give either `npts` or `v_step` (not both); with `v_step` the step is slightly adjusted to land exactly on Vg_final. The gate is first ramped gently to Vg_initial and stays at Vg_final at the end. Setpoint: `Vg` only. Returns `run_id`.

The frequency f is read on the oscillator at the start, and the wait at each point is computed as in `sweep_frequency`: `max(delay, n_periods / f, tc_settle · TC)`, where with `auto_tc=True` the lock-in time constant is set once to the smallest value ≥ `tc_periods / f` and restored at the end. The expected duration is printed before the sweep starts.

### `sweep_frequency(f_initial, f_final, npts=101, scale="lin", delay=0.1, n_periods=0, auto_tc=False, tc_periods=3, tc_settle=5)`
Single sweep of `npts` points from f_initial to f_final (both included, descending if f_final < f_initial) at constant Vac. `scale="lin"` spaces the points evenly in f, `scale="log"` evenly in log f (same number of points per decade). Setpoint: `frequency` only. f and Vac are read back at every point. The oscillator returns to the frequency it had before the sweep, also if the sweep is interrupted. Returns `run_id`.

Waiting time at each point adapts to the frequency:

    wait = max(delay, n_periods / f, tc_settle · TC   if auto_tc)

With `auto_tc=True`, the time constant of the "I" lock-in is set at each frequency to the smallest available value ≥ `tc_periods / f`, so low frequencies are properly filtered while high frequencies stay fast. The available time constants are read once at the start of the sweep (requires `time_constant` index and `time_constant_value` parameters, as in the `PerkinElmer7225` driver of `lab_instrument`), and the original time constant is restored at the end.

### `sweep_B(B_target, ramp_rate=0.005, sleep=0.5)`
Records continuously while the magnet ramps from its current field to `B_target`, one point every `sleep` seconds. Returns `run_id`.

## 2D sweeps

### `sweep_B_Vg(Bmin, Bmax, Bstep, B_rate, Vgmin, Vgmax, Vgstep, delay_vg, delay_point)`
For each field from Bmin to Bmax (step Bstep): Vg DOWN then UP. Returns `(run_id_down, run_id_up)`.

### `sweep_T_B(T_list, Bmin, Bmax, B_rate, sleep=2.0, alternate_B=True, tol_T, recheck_delay, stable_delay, lakeshore_output=1)`
For each temperature in `T_list`: stabilise, then record during a continuous field ramp. With `alternate_B=True` the ramp direction alternates (zigzag), which avoids going back to Bmin at each step. Returns `run_id`.

### `sweep_T_Vg(T_list, Vgmin, Vgmax, Vgstep, delay_vg, delay_point, tol_T, recheck_delay, stable_delay, lakeshore_output=1)`
For each temperature in `T_list`: stabilise, then Vg DOWN and UP. Returns `(run_id_down, run_id_up)`.

## Temperature stabilisation

`wait_stabilization` waits until |T − T_target| < `tol`, waits `recheck_delay`, checks again, then waits `stable_delay` before returning. It reads Lakeshore channel `"A"` by default, while the T stored in 2D sweeps is read on channel `"D"` (sample).
