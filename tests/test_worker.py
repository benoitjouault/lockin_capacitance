# -*- coding: utf-8 -*-
"""
Tests hors-ligne : un lock-in simulé renvoie Y = Igain · 2π f Vac Vgain · C0,
on vérifie que le worker retrouve C0 dans la base QCoDeS.
"""

import numpy as np
import pytest
from qcodes.dataset import load_by_id
from qcodes.instrument import Instrument
from qcodes.parameters import ManualParameter
from qcodes.validators import Ints

from lockin_capacitance import CapacitanceWorker, build_ctx_and_worker
from lockin_capacitance.worker import _make_lin_sweep

C0 = 1.5e-12      # F
IGAIN = -1e6
VGAIN = 1 / 11.0
TC_TABLE = [0.001, 0.01, 0.1, 0.2, 0.5, 1.0]   # s


class FakeLockin(Instrument):
    def __init__(self, name, address=None, **kw):
        super().__init__(name, **kw)
        self.add_parameter("oscillator_frequency", parameter_class=ManualParameter,
                           initial_value=17.0, unit="Hz")
        self.add_parameter("oscillator_amplitude", parameter_class=ManualParameter,
                           initial_value=0.011, unit="V")
        self.add_parameter("dac1", parameter_class=ManualParameter,
                           initial_value=0.0, unit="V")
        self.add_parameter("time_constant", parameter_class=ManualParameter,
                           initial_value=2, vals=Ints(0, len(TC_TABLE) - 1))
        self.add_parameter("time_constant_value", unit="s",
                           get_cmd=lambda: TC_TABLE[self.time_constant()])
        self.add_parameter("x", get_cmd=lambda: 0.0, unit="V")
        self.add_parameter("y", get_cmd=self._y, unit="V")

    def _y(self):
        f = self.oscillator_frequency()
        v = self.oscillator_amplitude()
        return IGAIN * 2 * np.pi * f * v * VGAIN * C0


@pytest.fixture
def worker(tmp_path):
    ctx, w = build_ctx_and_worker(
        db_path=str(tmp_path / "test.db"),
        sample_name="fake",
        instrument_defs={"lockin1": {"cls": FakeLockin, "address": None}},
        lockin_roles={"I": "lockin1"},
        gate_name="lockin1",
        Igain=IGAIN,
        Vgain=VGAIN,
    )
    yield w
    Instrument.close_all()


def test_make_lin_sweep():
    s = _make_lin_sweep(1.0, -1.0, 0.5)
    assert np.allclose(s, [1.0, 0.5, 0.0, -0.5, -1.0])
    with pytest.raises(ValueError):
        _make_lin_sweep(0, 1, 0)


def test_sweep_gate_recovers_C(worker):
    worker.set_Vg(0.0, step=0.1, delay=0)
    run_id = worker.sweep_gate(Vg_initial=0.0, Vg_final=0.4, npts=5, delay=0)
    data = load_by_id(run_id).get_parameter_data("C")["C"]
    assert set(data) == {"lockin1_dac1", "C"}          # pas de "cycle"
    assert np.allclose(data["lockin1_dac1"], [0.0, 0.1, 0.2, 0.3, 0.4])
    assert np.allclose(data["C"], C0)
    assert worker._vg() == pytest.approx(0.4)          # la grille reste à Vg_final


def test_sweep_gate_v_step_and_args(worker):
    worker.set_Vg(0.0, step=0.1, delay=0)
    run_id = worker.sweep_gate(Vg_initial=0.0, Vg_final=-0.3, v_step=0.1, delay=0)
    vg = load_by_id(run_id).get_parameter_data("C")["C"]["lockin1_dac1"]
    assert np.allclose(vg, [0.0, -0.1, -0.2, -0.3])     # balayage descendant
    with pytest.raises(ValueError):
        worker.sweep_gate(Vg_initial=0, Vg_final=1)                    # ni l'un ni l'autre
    with pytest.raises(ValueError):
        worker.sweep_gate(Vg_initial=0, Vg_final=1, npts=5, v_step=0.1)  # les deux


def test_sweep_gate_auto_tc(worker, monkeypatch):
    waits = []
    monkeypatch.setattr(worker, "_sleep_abortable", lambda d, a=None: waits.append(d))
    li = worker._li_i
    li.time_constant(5)
    worker.set_frequency(20.0)                  # TC ≥ 3/20 = 0.15 s → 0.2 s
    worker.set_Vg(0.0, step=0.1, delay=0)
    worker.sweep_gate(Vg_initial=0.0, Vg_final=0.2, npts=3,
                      delay=0.05, auto_tc=True)
    assert np.allclose(waits, [1.0, 1.0, 1.0])  # 5 × 0.2 s
    assert li.time_constant() == 5              # TC d'origine remise


def test_sweep_frequency_recovers_C_and_restores_f(worker):
    worker.set_frequency(17.0)
    run_id = worker.sweep_frequency(f_initial=30, f_final=10, npts=3, delay=0)
    data = load_by_id(run_id).get_parameter_data("C")["C"]
    assert set(data) == {"lockin1_oscillator_frequency", "C"}   # pas de "cycle"
    assert np.allclose(data["lockin1_oscillator_frequency"], [30, 20, 10])
    assert np.allclose(data["C"], C0)
    assert worker.excitation()[0] == 17.0


def test_sweep_frequency_log(worker):
    run_id = worker.sweep_frequency(f_initial=10, f_final=1000, npts=3, scale="log", delay=0)
    f = load_by_id(run_id).get_parameter_data("C")["C"]["lockin1_oscillator_frequency"]
    assert np.allclose(f, [10, 100, 1000])
    with pytest.raises(ValueError):
        worker.sweep_frequency(f_initial=10, f_final=100, npts=3, scale="logarithmic")


def test_pick_time_constant():
    table = dict(enumerate(TC_TABLE))
    assert CapacitanceWorker._pick_time_constant(table, 0.15) == (3, 0.2)
    assert CapacitanceWorker._pick_time_constant(table, 10.0) == (5, 1.0)   # plafonné


def test_sweep_frequency_adaptive_wait(worker, monkeypatch):
    waits, tcs = [], []
    li = worker._li_i
    monkeypatch.setattr(worker, "_sleep_abortable",
                        lambda d, a=None: (waits.append(d), tcs.append(li.time_constant_value())))
    li.time_constant(2)
    worker.sweep_frequency(f_initial=10, f_final=1000, npts=3, scale="log",
                           delay=0.05, n_periods=2, auto_tc=True)
    # TC ≥ 3/f : 10 Hz → 0.5 s ; 100 Hz → 0.1 s ; 1 kHz → 0.01 s
    assert tcs == [0.5, 0.1, 0.01]
    # attente = max(0.05, 2/f, 5·TC)
    assert np.allclose(waits, [2.5, 0.5, 0.05])
    assert li.time_constant() == 2          # TC d'origine remise
