# Measurement principle

## Wiring

```
 Lock-in 7225                                   Sample
 ┌───────────────┐
 │ DAC1 (Vg, DC) ├──────┐
 │               │   ┌──┴───────┐
 │ OSC (Vac, AC) ├───┤  voltage │── gate ──┤├── 2DEG ──┐
 │               │   │  adder   │                      │
 │               │   └──────────┘                      │
 │  input A ◄────┼──── current preamp ◄────────────────┘
 └───────────────┘
```

- **Vg (DC)**: DAC1 (or DAC2) output of the lock-in, ±12 V. Set in the config by `GATE_NAME` / `GATE_PARAM`.
- **Vac (AC)**: internal oscillator of the lock-in, amplitude in Vrms (`OA.`), frequency `OF.`. Set by `EXC_NAME`.
- The adder combines the two and attenuates the AC part by `Vgain` (1/11 by default).
- The current through the sample goes through a current preamplifier of gain `Igain` (V/A, typically negative because the preamp inverts) into the lock-in, which measures X and Y.

## Formulas

For a pure capacitance, the current is 90° out of phase with the excitation, so it appears on Y:

$$ I = \frac{Y}{I_\text{gain}} $$

$$ C = \frac{I}{2\pi f \, V_\text{ac,rms} \, V_\text{gain}} $$

- `f` and `V_ac,rms` are read on the oscillator once per sweep (at every point in `sweep_frequency`).
- `V_ac,rms` is the oscillator setting, before the adder; `Vgain` converts it to the amplitude actually seen by the gate.
- The lock-in phase must be set so that the capacitive signal is on Y. A non-zero X means a resistive (dissipative) part: series resistance of the 2DEG, leakage, or a phase offset.

## Saved columns

Each data point stores:

| column | content |
|---|---|
| setpoints | `cycle`, `Vg`, frequency, `B` or `T` depending on the sweep |
| `I`, `C` | computed current (A) and capacitance (F); the name of `C` can be changed with `C_name` |
| `frequency`, `Vac_rms` | excitation actually applied |
| `elapsed_time` | time since start of the run (s) |
| `lockinN X`, `lockinN Y` | raw signals of every connected lock-in |
| `B`, temperatures | field and Lakeshore temperatures if those instruments are connected |

Raw X and Y are always saved, so C can be recomputed later with other gains.

## Practical tips

- `delay` between points should be at least 3–5 lock-in time constants.
- At low frequency, the time constant must be long compared with 1/f, so very low frequencies make sweeps slow.
- A frequency sweep at fixed Vg is a quick check of the RC cutoff of the 2DEG: C should not depend on f below the cutoff.
- The data go into a separate QCoDeS experiment named `capacitance`, so they don't mix with transport data in the same database.
