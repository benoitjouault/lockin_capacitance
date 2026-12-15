# lockin_capacitance

Capacitance measurements with a PerkinElmer 7225 lock-in amplifier, driven from Python with [QCoDeS](https://qcodes.github.io/).

The lock-in provides both the DC gate voltage (DAC output) and the AC excitation (internal oscillator), and measures the out-of-phase current through a current preamplifier. The capacitance is computed at each point and stored in a QCoDeS database together with the raw lock-in signals, field and temperatures.

## Repository layout

```
src/lockin_capacitance/
    worker.py      CapacitanceWorker: all sweeps (gate, frequency, B, 2D B×Vg, T×B, T×Vg)
    setup.py       build_ctx_and_worker(): connects instruments, station, database
    _elapsed.py    fallback ElapsedTime parameter
examples/
    setup_config_capa.py   cryostat wiring: addresses, gains, lock-in roles  ← edit when wiring changes
    measure_capa.py        measurement script, one Spyder cell per sweep      ← edit for each experiment
    load_data.py           reload a run and plot C
docs/
    measurement_principle.md   wiring and formulas
    sweeps.md                  reference of all sweeps and their parameters
tests/
    test_worker.py         offline tests with a simulated lock-in
```

## Installation

In your Anaconda environment:

```bash
git clone git@github.com:benoitjouault/lockin_capacitance.git
cd lockin_capacitance
pip install -e .
```

`-e` (editable) means changes to the source are picked up without reinstalling.

The example configuration also needs the lab's `instruments` package (drivers `PerkinElmer7225`, `MercuryiTC`, `ElapsedTime`) to be importable. The module itself only needs `numpy` and `qcodes`.

## Quick start

1. Check `examples/setup_config_capa.py`: GPIB addresses, `IGAIN` (preamplifier), `VGAIN` (voltage adder), which lock-in drives the gate.
2. In `examples/measure_capa.py`, set `DB_PATH` and `SAMPLE_NAME`.
3. Run the cells one by one in Spyder:

```python
worker.set_frequency(17.0)   # Hz
worker.set_Vac(0.011)        # Vrms
worker.sweep_gate(Vmin=-1, Vmax=0, step=0.01, N=1, delay=0.3)
```

Stop a measurement with Ctrl+C: the running dataset is closed cleanly.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The tests use a simulated lock-in and a temporary database, so they run without hardware.

## Documentation

- [Measurement principle](docs/measurement_principle.md)
- [Sweep reference](docs/sweeps.md)
