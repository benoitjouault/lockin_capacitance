# -*- coding: utf-8 -*-
"""Paramètre QCoDeS « temps écoulé » (utilisé si le paquet `instruments` du labo est absent)."""

import time
from qcodes.parameters import Parameter


class ElapsedTime(Parameter):
    """Temps écoulé (s) depuis la création ou le dernier reset()."""

    def __init__(self, name: str = "elapsed_time", **kwargs):
        super().__init__(name, label="Elapsed time", unit="s", **kwargs)
        self._t0 = time.perf_counter()

    def reset(self) -> None:
        self._t0 = time.perf_counter()

    def get_raw(self) -> float:
        return time.perf_counter() - self._t0
