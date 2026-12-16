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

from lockin_capacitance import build_ctx_and_worker
from lockin_capacitance.worker import _make_lin_sweep

C0 = 1.5e-12      # F
IGAIN = -1e6
VGAIN = 1 / 11.0


class FakeLockin(Instrument):
    def __init__(self, name, address=None, **kw):
        super().__init__(name, **kw)
        self.add_parameter("oscillator_frequency", parameter_class=ManualParameter,
                           initial_value=17.0, unit="Hz")
        self.add_parameter("oscillator_amplitude", parameter_class=ManualParameter,
                           initial_value=0.011, unit="V")
        self.add_parameter("dac1", parameter_class=ManualParameter,
                           initial_value=0.0, unit="V")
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
    id_d, id_u = worker.sweep_gate(Vmin=-0.2, Vmax=0.2, step=0.1, N=2, delay=0)
    for run_id in (id_d, id_u):
        C = load_by_id(run_id).get_parameter_data("C")["C"]["C"]
        assert len(C) == 2 * 5
        assert np.allclose(C, C0)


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
