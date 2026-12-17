# -*- coding: utf-8 -*-
"""
measure_capa.py
===============
Script de mesures capacitives — seule partie à modifier entre deux expériences.
Le setup matériel est défini dans setup_config_capa.py.

À exécuter cellule par cellule (#%%) dans Spyder.
Interrompre une mesure : Ctrl+C dans la console (le dataset en cours est
finalisé proprement).
"""

import os, sys
try:
    _HERE = os.path.dirname(os.path.abspath(__file__))
except NameError:   # cellule #%% exécutée seule
    _HERE = os.getcwd()
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from setup_config_capa import build_ctx_and_worker_capa

# ---------------------------------------------------------------------------
# ← Les lignes à changer entre deux expériences
# ---------------------------------------------------------------------------
DB_PATH     = "2026_TEST.db"
SAMPLE_NAME = "my_sample"
# ---------------------------------------------------------------------------

ctx, worker = build_ctx_and_worker_capa(
    db_path     = DB_PATH,
    sample_name = SAMPLE_NAME,
    # Igain = -1e7,      # surcharge du gain défini dans setup_config_capa.py
)

#%%
# =============================================================================
# Excitation et positionnement (sans enregistrement)
# =============================================================================

worker.set_frequency(17.0)                    # Hz
worker.set_Vac(0.011)                         # Vrms
worker.set_Vg(V=0.0, step=0.01, delay=0.1)    # V (DAC1 du lock-in)
print(worker.excitation())                    # (f, Vrms) lus sur l'oscillateur

# worker.go_to_B(B=0.5, ramp_rate=0.005)
# worker.wait_stabilization(T=4.2, tol=0.016, recheck_delay=15.0, stable_delay=30.0)

#%%
# =============================================================================
# 1D — balayage de grille (fréquence fixe, TC adaptée à f)
# =============================================================================

worker.set_frequency(25.6)           # Hz
worker.sweep_gate(
    Vg_initial = -4.5,   # V
    Vg_final   = 0.0,    # V
    v_step     = 0.05,   # V  (ou npts = 91, mais pas les deux)
    delay      = 0.1,    # s, attente minimale
    auto_tc    = True,   # TC du lock-in ≥ tc_periods/f, attente ≥ tc_settle·TC
    tc_periods = 10,
    tc_settle  = 10,
    addname    = "",
    C_name     = "C",
)

#%%
# =============================================================================
# 1D — balayage de fréquence (Vac constant)
# =============================================================================

worker.sweep_frequency(
    f_initial = 10,     # Hz
    f_final   = 1000,   # Hz (peut être < f_initial)
    npts      = 101,    # nombre de points
    scale     = "log",  # "lin" ou "log"
    delay     = 0.25,   # s, attente minimale
    n_periods = 0,      # attente ≥ n_periods / f
    auto_tc   = True,   # TC du lock-in ≥ 3/f, attente ≥ 5·TC
    addname   = "",
    C_name    = "C",
)

#%%
# =============================================================================
# 1D — balayage du champ magnétique (rampe continue)
# =============================================================================

worker.sweep_B(
    B_target  = 1.0,     # T
    ramp_rate = 0.005,   # T/s
    sleep     = 0.5,     # s
    addname   = "",
    C_name    = "C",
)

#%%
# =============================================================================
# 2D — Champ (paliers) × Grille (balayage rapide)
# =============================================================================

worker.sweep_B_Vg(
    Bmin = -1.0, Bmax = 1.0, Bstep = 0.1, B_rate = 0.005,   # T, T, T, T/s
    Vgmin = -5.0, Vgmax = 5.0, Vgstep = 0.01,                # V
    delay_vg = 0.3, delay_point = 0.0,                       # s
    addname = "",
    C_name  = "C",
)

#%%
# =============================================================================
# 2D avec température — attend la stabilisation à chaque palier de T
# =============================================================================

T_LIST = [5, 10, 15, 20, 30, 40, 50]   # K

# --- Température (paliers) × Champ (rampe continue) ---
worker.sweep_T_B(
    T_list = T_LIST,
    Bmin = -0.3, Bmax = 0.3, B_rate = 0.0005,                   # T, T, T/s
    sleep = 2.0,
    alternate_B = True,
    tol_T = 0.016, recheck_delay = 15.0, stable_delay = 30.0,   # K, s, s
    lakeshore_output = 1,
    addname = "",
    C_name  = "C",
)

#%%
# --- Température (paliers) × Grille (balayage rapide) ---
worker.sweep_T_Vg(
    T_list = T_LIST,
    Vgmin = -5.0, Vgmax = 5.0, Vgstep = 0.01,                   # V
    delay_vg = 0.3, delay_point = 0.0,                          # s
    tol_T = 0.016, recheck_delay = 15.0, stable_delay = 30.0,   # K, s, s
    lakeshore_output = 1,
    addname = "",
    C_name  = "C",
)
