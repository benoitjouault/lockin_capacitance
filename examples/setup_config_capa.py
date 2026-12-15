# -*- coding: utf-8 -*-
"""
setup_config_capa.py
====================
Configuration matérielle du cryostat pour les mesures CAPACITIVES.
À modifier seulement si le câblage change.

  - Vg (DC)       → sortie DAC1 d'un lock-in             : GATE_NAME / GATE_PARAM
  - excitation AC → oscillateur interne d'un lock-in (Vrms) : EXC_NAME
  - le lock-in de rôle "I" mesure Y → I = Y / IGAIN
  - C = I / (2π f V_ac,rms · VGAIN)

Les drivers d'instruments (PerkinElmer7225, MercuryiTC) viennent du paquet
`instruments` du labo, qui doit être importable.

Usage :
    from setup_config_capa import build_ctx_and_worker_capa
    ctx, worker = build_ctx_and_worker_capa(db_path=..., sample_name=...)
"""

from functools import partial

from qcodes.validators import Numbers
from qcodes.instrument_drivers.oxford import OxfordMercuryiPS
from instruments.perkinelmer_7225 import PerkinElmer7225
from instruments.mercury_itc import MercuryiTC

from lockin_capacitance import build_ctx_and_worker

# ---------------------------------------------------------------------------
# Constantes matériel
# ---------------------------------------------------------------------------

MAX_RAMP_RATE    = 0.0136   # T/s — limite physique de l'aimant
GENTLE_RAMP_RATE = 0.005    # T/s

IGAIN = -1e6        # V_lock-in / I_réel (préampli courant)
VGAIN = 1 / 11.0    # atténuation de l'additionneur de tension (excitation AC)

# ---------------------------------------------------------------------------
# Post-inits instruments
# ---------------------------------------------------------------------------

def _post_init_lockin(name):
    def _post(li):
        li.x.label = f"{name} X"
        li.y.label = f"{name} Y"
    return _post


def _post_init_temp(name):
    def _post(ls):
        ls.A.temperature.label = f"{name} T_Sorb"
        ls.B.temperature.label = f"{name} T_1Kpot"
        ls.D.temperature.label = f"{name} T_sample"
    return _post

# ---------------------------------------------------------------------------
# Instruments (décommenter ceux qui sont branchés)
# ---------------------------------------------------------------------------

INSTRUMENT_DEFS = {
    "lockin1": {
        "cls":       PerkinElmer7225,
        "address":   "GPIB0::13::INSTR",
        "post_init": _post_init_lockin("Lock-in 1"),
    },
    # "lockin2": {
    #     "cls":       PerkinElmer7225,
    #     "address":   "GPIB0::14::INSTR",
    #     "post_init": _post_init_lockin("Lock-in 2"),
    # },
    # "lockin3": {
    #     "cls":       PerkinElmer7225,
    #     "address":   "GPIB0::15::INSTR",
    #     "post_init": _post_init_lockin("Lock-in 3"),
    # },
    # "magnet": {
    #     "cls":       OxfordMercuryiPS,
    #     "address":   "ASRL13::INSTR",
    #     "post_init": lambda m: setattr(
    #         m.GRPZ.field_ramp_rate, "vals", Numbers(0, MAX_RAMP_RATE)
    #     ),
    # },
    # "ITC": {
    #     "cls": partial(
    #         MercuryiTC,
    #         serial    = {"baud_rate": 115200, "data_bits": 8,
    #                      "parity": "none", "stop_bits": 1},
    #         sensors   = {"A": "VTI_MB1", "B": "Probe_DB8"},
    #         pressures = {"P1": "Pressure_DB5"},
    #         loops     = {1: {"sensor": "MB1.T1", "heater": "MB0.H1"}},
    #     ),
    #     "address": "ASRL14::INSTR",
    # },
}

# Rôles des lock-ins dans le montage (câblage)
LOCKIN_ROLES = {"I": "lockin1"}

# Noms des instruments dans le worker
MAGNET_NAME    = "magnet"
LAKESHORE_NAME = "ls340"

# Grille : Vg (DC) sur une sortie DAC d'un lock-in (±12 V)
GATE_NAME  = "lockin1"
GATE_PARAM = "dac1"        # "dac1" ou "dac2"
# Excitation AC : oscillateur interne d'un lock-in (OA. / OF. du 7225)
EXC_NAME   = "lockin1"

# ---------------------------------------------------------------------------

def build_ctx_and_worker_capa(
    db_path: str,
    sample_name: str,
    close_existing: bool = True,
    Igain: float | None = None,
    Vgain: float | None = None,
):
    """Connecte le setup ci-dessus et renvoie (ctx, worker)."""
    return build_ctx_and_worker(
        db_path         = db_path,
        sample_name     = sample_name,
        instrument_defs = INSTRUMENT_DEFS,
        lockin_roles    = LOCKIN_ROLES,
        gate_name       = GATE_NAME,
        gate_param      = GATE_PARAM,
        exc_name        = EXC_NAME,
        Igain           = Igain if Igain is not None else IGAIN,
        Vgain           = Vgain if Vgain is not None else VGAIN,
        magnet_name     = MAGNET_NAME,
        lakeshore_name  = LAKESHORE_NAME,
        close_existing  = close_existing,
    )
