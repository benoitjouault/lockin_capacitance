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
SAMPLE_NAME = "Guillaume Corbino 1"
# ---------------------------------------------------------------------------

ctx, worker = build_ctx_and_worker_capa(
    db_path     = DB_PATH,
    sample_name = SAMPLE_NAME,
    Igain = -1e6,      # surcharge du gain défini dans setup_config_capa.py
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

worker.sweep_frequency(f_initial=10, f_final=100, npts=60, scale="log",
                       auto_tc=True, tc_periods=10, tc_settle=10)

# worker.sweep_frequency(
#     f_initial = 2, f_final = 100, npts = 60, scale = "log",
#     delay     = 0.25,   # attente minimale (s)
#     n_periods = 0,      # attente ≥ n_periods / f
#     auto_tc   = True,   # TC du lock-in ≥ 3/f, attente ≥ 5·TC
#)
#%%
# # =============================================================================
# # 1D — balayage de fréquence (Vac constant)
# # =============================================================================

worker.sweep_frequency(
    f_initial = 10,     # Hz
    f_final   = 1000,   # Hz (peut être < f_initial)
    #step      = 5,      # Hz
    npts= 100,
    delay     = 0.5,   # s
    addname   = "",
    C_name    = "C",
)



#%%
# -*- coding: utf-8 -*-
"""
plot_CY_CR_phase.py
===================
Relit un run de sweep_frequency et compare :
    C_Y   : capacité calculée sur Y seul (ce que fait le worker)
    C_R   : capacité calculée sur le module R = √(X² + Y²)
    C_Z   : capacité série tirée de l'impédance Z = V/I, C = -1/(ω·Im Z)
            → élimine exactement une résistance en série (fils, additionneur,
              entrée du préampli)
    R_s   : résistance série correspondante, Re Z
    phase : phase du courant par rapport à l'excitation (90° = capa pure)

Si C_Z reste plat alors que C_Y chute, la chute vient d'une résistance série.
Si C_Z chute aussi, c'est plutôt la bande passante du préampli (filtre).
"""

import numpy as np
import matplotlib.pyplot as plt
from qcodes.dataset import initialise_or_create_database_at, load_by_run_spec

# ---------------------------------------------------------------------------
DB_PATH = "2026_TEST.db"
RUN_ID  = 16
#RUN_ID  = 21
RUN_ID=22
RUN_ID=24
LOCKIN  = "lockin1"      # lock-in de rôle "I"
IGAIN   = -1e6          # V/A, comme dans setup_config_capa.py
VGAIN   = 1 / 11.0       # atténuation de l'additionneur
# ---------------------------------------------------------------------------

RUNS= [16,22,24,26]
RUNS= [5,]

fig, (ax1, ax2, ax3) = plt.subplots(3, 1, sharex=True, figsize=(8, 9))
for RUN_ID in RUNS:
    
    initialise_or_create_database_at(DB_PATH)
    ds = load_by_run_spec(captured_run_id=RUN_ID)
    df = ds.to_pandas_dataframe().reset_index()
    
    f    = df["frequency"].to_numpy()          # Hz, relu à chaque point
    vrms = df["Vac_rms"].to_numpy()            # Vrms (avant l'additionneur)
    X    = df[f"{LOCKIN}_x"].to_numpy()
    Y    = df[f"{LOCKIN}_y"].to_numpy()
    
    if RUN_ID==26:
        X=X/100.0
        Y=Y/100.0
        
    order = np.argsort(f)
    f, vrms, X, Y = f[order], vrms[order], X[order], Y[order]
    
    I_complex = (X + 1j * Y) / IGAIN           # courant complexe (A)
    norm      = 2 * np.pi * f * vrms * VGAIN   # ω·V sur la grille
    
    C_Y   = I_complex.imag / norm
    C_R   = np.abs(I_complex) / norm
    phase = np.degrees(np.angle(I_complex))    # 90° pour une capa idéale
    
    Z   = (vrms * VGAIN) / I_complex           # impédance vue par l'excitation (Ω)
    C_Z = -1 / (2 * np.pi * f * Z.imag)
    R_s = Z.real
    
    # Contrôle : C_Y doit coïncider avec la colonne C enregistrée
    C_saved = df["C"].to_numpy()[order]
    ecart = np.nanmax(np.abs(C_Y - C_saved) / np.abs(C_saved))
    print(f"Écart max C_Y / C enregistré : {ecart:.2e}  (≈0 si IGAIN et VGAIN sont les bons)")

# ---------------------------------------------------------------------------

    
    ax1.plot(f, C_Y * 1e9, "o-", ms=3, label=r"$C_Y$ (Y seul)")
    ax1.plot(f, C_R * 1e9, "s-", ms=3, label=r"$C_R$ ($\sqrt{X^2+Y^2}$)")
    ax1.plot(f, C_Z * 1e9, "^-", ms=3, label=r"$C_Z = -1/(\omega\,\mathrm{Im}\,Z)$")
    ax1.set_ylabel("C (nF)")
    ax1.legend()
    ax1.grid(ls="--", alpha=0.5)
    ax1.set_title(f"{ds.name} — run {RUN_ID}")
    
    ax2.plot(f, phase, "o-", ms=3, color="C2")
    ax2.axhline(90, color="k", ls=":", lw=1, label="capa idéale (90°)")
    ax2.set_ylabel("Phase du courant (°)")
    ax2.legend()
    ax2.grid(ls="--", alpha=0.5)
    
    ax3.plot(f, R_s / 1e3, "o-", ms=3, color="C3")
    ax3.set_xlabel("Fréquence (Hz)")
    ax3.set_ylabel(r"$R_s$ = Re Z (k$\Omega$)")
    ax3.grid(ls="--", alpha=0.5)
    
    fig.tight_layout()
plt.show()


#%%
sys.exit()

#%%
# =============================================================================
# 1D — balayage de grille (N cycles DOWN/UP)
# =============================================================================

worker.sweep_gate(
    Vmin    = -1.0,   # V
    Vmax    = 0.0,    # V
    step    = 0.01,   # V
    N       = 1,
    delay   = 0.6,    # s (≳ 3-5 constantes de temps du lock-in)
    addname = "",
    C_name  = "C",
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