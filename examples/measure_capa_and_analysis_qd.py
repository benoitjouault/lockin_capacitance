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
# RUN_ID  = 16
#RUN_ID  = 21
# RUN_ID=22
RUN_ID=29
LOCKIN  = "lockin1"      # lock-in de rôle "I"
IGAIN   = -1e6          # V/A, comme dans setup_config_capa.py
VGAIN   = 1 / 11.0       # atténuation de l'additionneur
# ---------------------------------------------------------------------------

RUNS= [27,28,29,]


fig, (ax1, ax2, ax3) = plt.subplots(3, 1, sharex=True, figsize=(8, 9))
for RUN_ID in RUNS:
      
    
    initialise_or_create_database_at(DB_PATH)
    ds = load_by_run_spec(captured_run_id=RUN_ID)
    
    df = ds.to_pandas_dataframe().reset_index()
      
    
    f    = df["frequency"].to_numpy()          # Hz, relu à chaque point
    vrms = df["Vac_rms"].to_numpy()            # Vrms (avant l'additionneur)
    X    = df[f"{LOCKIN}_x"].to_numpy()
    Y    = df[f"{LOCKIN}_y"].to_numpy()
    
        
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
# %%
# =============================================================================
# 2D — balayage de grille(N cycles DOWN/UP) balayage frequence à tension constante
# =============================================================================

run_down, run_up = worker.sweep_gate_frequency(
    frequencies=None,
    f_initial = 10.0,
    f_final = 1000.0,
    nfreq = 50,
    scale = "log",
    Vmin = -4.50,
    Vmax = 0.0,
    step = 0.05,
    N= 1,
    delay = 0.05,
    f_delay = 1.0,
    n_periods = 10.0,
    auto_tc= False,
    tc_periods = 3.0,
    tc_settle = 5.0,
    tc_point = 0.0,
    addname = "Test Corbino1 ",
    C_name = "C",
    abort_event=None,)
# %%
#%%
# -*- coding: utf-8 -*-
"""
plot_C(Vg) en fonction pour differente fréquence_CR_phase.py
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
from matplotlib.lines import Line2D
from qcodes.dataset import initialise_or_create_database_at, load_by_run_spec

# ---------------------------------------------------------------------------
DB_PATH = "2026_TEST.db"
RUNS    = [28]
LOCKIN  = "lockin1"        # lock-in de rôle "I"
IGAIN   = -1e6             # V/A, comme dans setup_config_capa.py
VGAIN   = 1 / 11.0         # atténuation de l'additionneur
VG_COL  = "lockin1_dac1"   # colonne de la tension de grille
F_RTOL  = 0.01             # deux fréquences à moins de 1 % l'une de l'autre = même groupe
F_STEP  = 10               # n'affiche qu'une fréquence sur F_STEP (1 = toutes)
F_START = 0                # décalage : 0 = commence à la plus basse, 1 = à la 2e, ...
# ---------------------------------------------------------------------------


def group_frequencies(freqs, rtol=F_RTOL):
    """Regroupe des fréquences proches ; renvoie la fréquence représentative
    (médiane) de chaque groupe, triée par ordre croissant."""
    u = np.sort(np.unique(freqs[np.isfinite(freqs)]))
    groups, current = [], [u[0]]
    for x in u[1:]:
        if abs(x - current[-1]) <= rtol * current[-1]:
            current.append(x)
        else:
            groups.append(current)
            current = [x]
    groups.append(current)
    return np.array([np.median(g) for g in groups])


def fmt_freq(f):
    if f >= 1e6:
        return f"{f/1e6:.3g} MHz"
    if f >= 1e3:
        return f"{f/1e3:.3g} kHz"
    return f"{f:.3g} Hz"


# --- 1) Lecture de tous les runs -------------------------------------------
initialise_or_create_database_at(DB_PATH)
data = []
for run_id in RUNS:
    ds = load_by_run_spec(captured_run_id=run_id)
    df = ds.to_pandas_dataframe().reset_index()

    f    = df["frequency"].to_numpy()
    vrms = df["Vac_rms"].to_numpy()
    X    = df[f"{LOCKIN}_x"].to_numpy()
    Y    = df[f"{LOCKIN}_y"].to_numpy()
    Vg   = df[VG_COL].to_numpy()

    I_complex = (X + 1j * Y) / IGAIN
    C_Y = I_complex.imag / (2 * np.pi * f * vrms * VGAIN)

    # Contrôle : C_Y doit coïncider avec la colonne C enregistrée
    C_saved = df["C"].to_numpy()
    ecart = np.nanmax(np.abs(C_Y - C_saved) / np.abs(C_saved))
    print(f"run {run_id} : écart max C_Y / C enregistré = {ecart:.2e}")

    data.append(dict(run=run_id, name=ds.name, f=f, Vg=Vg, C=C_Y))

# --- 2) Détermination des groupes de fréquence (tous runs confondus) -------
all_f   = np.concatenate([d["f"] for d in data])
f_groups = group_frequencies(all_f)
print("Fréquences détectées :", ", ".join(fmt_freq(x) for x in f_groups))

# Filtre : indices des groupes de fréquence à afficher
shown = np.arange(F_START, len(f_groups), F_STEP)
print("Fréquences affichées :", ", ".join(fmt_freq(f_groups[k]) for k in shown))

# Une couleur par fréquence affichée
colors = {}
if len(shown) <= 10:
    for j, k in enumerate(shown):
        colors[k] = plt.cm.tab10(j)
else:
    lf = np.log10(f_groups[shown])
    for k, x in zip(shown, lf):
        colors[k] = plt.cm.viridis((x - lf.min()) / np.ptp(lf))

# Un marqueur par run
markers = ["o", "s", "^", "v", "D", "P", "X", "*", "<", ">"]

# --- 3) Tracé ---------------------------------------------------------------
fig, ax = plt.subplots(figsize=(8, 5.5))

for i, d in enumerate(data):
    # chaque point est affecté au groupe le plus proche (en échelle log)
    idx = np.argmin(np.abs(np.log(d["f"][:, None]) - np.log(f_groups[None, :])), axis=1)
    m = markers[i % len(markers)]
    for k in np.unique(idx):
        if k not in colors:                 # fréquence filtrée
            continue
        sel = idx == k                     # ordre d'acquisition conservé
        ax.plot(d["Vg"][sel], d["C"][sel] * 1e9, ls="-", marker=m, ms=3, lw=1,
                color=colors[k])

ax.set_xlabel(r"$V_g$ (V)")
ax.set_ylabel("C (nF)")
ax.grid(ls="--", alpha=0.5)
ax.set_title(f"{data[0]['name']} — runs {', '.join(map(str, RUNS))}")

# Légende 1 : couleurs = fréquences ; légende 2 : marqueurs = runs
h_f = [Line2D([], [], color=colors[k], lw=2, label=fmt_freq(f_groups[k])) for k in shown]
leg1 = ax.legend(handles=h_f, title="Fréquence", loc="upper left", fontsize=8)
ax.add_artist(leg1)
if len(data) > 1:
    h_r = [Line2D([], [], color="k", ls="", marker=markers[i % len(markers)],
                  label=f"run {d['run']}") for i, d in enumerate(data)]
    ax.legend(handles=h_r, title="Run", loc="upper right", fontsize=8)

fig.tight_layout()
plt.show()

# %%

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from qcodes.dataset import initialise_or_create_database_at, load_by_run_spec

# ---------------------------------------------------------------------------
DB_PATH = "2026_TEST.db"
RUNS    = [ 29]
LOCKIN  = "lockin1"        # lock-in de rôle "I"
IGAIN   = -1e6             # V/A, comme dans setup_config_capa.py
VGAIN   = 1 / 11.0         # atténuation de l'additionneur
VG_COL  = "lockin1_dac1"   # colonne de la tension de grille
F_RTOL  = 0.01             # deux fréquences à moins de 1 % l'une de l'autre = même groupe
F_RANGES = [(100, 2e3), (5e2, 1e3)]   # gammes (fmin, fmax) en Hz à garder ; None = toutes
                                      # None possible pour une borne : (None, 500), (1e4, None)
F_STEP  = 1                # puis n'affiche qu'une fréquence sur F_STEP parmi celles gardées (1 = toutes)
F_START = 0                # décalage : 0 = commence à la plus basse, 1 = à la 2e, ...
# ---------------------------------------------------------------------------


def group_frequencies(freqs, rtol=F_RTOL):
    """Regroupe des fréquences proches ; renvoie la fréquence représentative
    (médiane) de chaque groupe, triée par ordre croissant."""
    u = np.sort(np.unique(freqs[np.isfinite(freqs)]))
    groups, current = [], [u[0]]
    for x in u[1:]:
        if abs(x - current[-1]) <= rtol * current[-1]:
            current.append(x)
        else:
            groups.append(current)
            current = [x]
    groups.append(current)
    return np.array([np.median(g) for g in groups])


def fmt_freq(f):
    if f >= 1e6:
        return f"{f/1e6:.3g} MHz"
    if f >= 1e3:
        return f"{f/1e3:.3g} kHz"
    return f"{f:.3g} Hz"


# --- 1) Lecture de tous les runs -------------------------------------------
initialise_or_create_database_at(DB_PATH)
data = []
for run_id in RUNS:
    ds = load_by_run_spec(captured_run_id=run_id)
    df = ds.to_pandas_dataframe().reset_index()

    f    = df["frequency"].to_numpy()
    vrms = df["Vac_rms"].to_numpy()
    X    = df[f"{LOCKIN}_x"].to_numpy()
    Y    = df[f"{LOCKIN}_y"].to_numpy()
    Vg   = df[VG_COL].to_numpy()

    I_complex = (X + 1j * Y) / IGAIN
    C_Y = I_complex.imag / (2 * np.pi * f * vrms * VGAIN)

    # Contrôle : C_Y doit coïncider avec la colonne C enregistrée
    C_saved = df["C"].to_numpy()
    ecart = np.nanmax(np.abs(C_Y - C_saved) / np.abs(C_saved))
    print(f"run {run_id} : écart max C_Y / C enregistré = {ecart:.2e}")

    data.append(dict(run=run_id, name=ds.name, f=f, Vg=Vg, C=C_Y))

# --- 2) Détermination des groupes de fréquence (tous runs confondus) -------
all_f   = np.concatenate([d["f"] for d in data])
f_groups = group_frequencies(all_f)
print("Fréquences détectées :", ", ".join(fmt_freq(x) for x in f_groups))

# Filtre : indices des groupes de fréquence à afficher
def in_ranges(f, ranges=F_RANGES):
    if ranges is None:
        return True
    for lo, hi in ranges:
        if (lo is None or f >= lo) and (hi is None or f <= hi):
            return True
    return False

in_range = np.array([k for k, x in enumerate(f_groups) if in_ranges(x)], dtype=int)
shown = in_range[F_START::F_STEP]
if len(shown) == 0:
    raise ValueError("Aucune fréquence dans les gammes F_RANGES demandées.")
print("Fréquences affichées :", ", ".join(fmt_freq(f_groups[k]) for k in shown))

# Une couleur par fréquence affichée
colors = {}
if len(shown) <= 10:
    for j, k in enumerate(shown):
        colors[k] = plt.cm.tab10(j)
else:
    lf = np.log10(f_groups[shown])
    for k, x in zip(shown, lf):
        colors[k] = plt.cm.viridis((x - lf.min()) / np.ptp(lf))

# Un marqueur par run
markers = ["o", "s", "^", "v", "D", "P", "X", "*", "<", ">"]

# --- 3) Tracé ---------------------------------------------------------------
fig, ax = plt.subplots(figsize=(8, 5.5))

for i, d in enumerate(data):
    # chaque point est affecté au groupe le plus proche (en échelle log)
    idx = np.argmin(np.abs(np.log(d["f"][:, None]) - np.log(f_groups[None, :])), axis=1)
    m = markers[i % len(markers)]
    for k in np.unique(idx):
        if k not in colors:                 # fréquence filtrée
            continue
        sel = idx == k                     # ordre d'acquisition conservé
        ax.plot(d["Vg"][sel], d["C"][sel] * 1e9, ls="-", marker=m, ms=3, lw=1,
                color=colors[k])

ax.set_xlabel(r"$V_g$ (V)")
ax.set_ylabel("C (nF)")
ax.grid(ls="--", alpha=0.5)
ax.set_title(f"{data[0]['name']} — runs {', '.join(map(str, RUNS))}")

# Légende 1 : couleurs = fréquences ; légende 2 : marqueurs = runs
h_f = [Line2D([], [], color=colors[k], lw=2, label=fmt_freq(f_groups[k])) for k in shown]
leg1 = ax.legend(handles=h_f, title="Fréquence", loc="upper left", fontsize=8)
ax.add_artist(leg1)
if len(data) > 1:
    h_r = [Line2D([], [], color="k", ls="", marker=markers[i % len(markers)],
                  label=f"run {d['run']}") for i, d in enumerate(data)]
    ax.legend(handles=h_r, title="Run", loc="upper right", fontsize=8)

fig.tight_layout()
plt.show()

#%% Inventaire de la base
runs = list_runs()
for rid, name in runs:
    print(f"run {rid:4d}  {name}")

#%% Chargement
if RUN_IDS is None:
    ids = [rid for rid, name in runs if re.search(NAME_FILTER, name)]
else:
    ids = list(RUN_IDS)

frames = [df for df in (load_run(r) for r in ids) if df is not None]
if not frames:
    raise RuntimeError("Aucun run avec les colonnes C et frequency trouvé.")
df = pd.concat(frames, ignore_index=True)
if CYCLES is not None:
    df = df[df["cycle"].isin(CYCLES)]

freqs = np.sort(df["f"].unique())
print(f"\n{len(ids)} runs, {len(freqs)} fréquences : {freqs} Hz")
print(df.groupby(["f", "direction"])["run_id"].unique())

#%% Tracé C(Vg) pour chaque fréquence
norm = (LogNorm if LOG_COLOR and freqs.min() > 0 else Normalize)(freqs.min(), freqs.max())
cmap = plt.get_cmap("viridis")

directions = [d for d in ("DOWN", "UP", "?") if d in df["direction"].values]
fig, axes = plt.subplots(1, len(directions), figsize=(5.5 * len(directions), 4.5),
                         sharey=True, squeeze=False)
axes = axes[0]

for ax, d in zip(axes, directions):
    sub = df[df["direction"] == d]
    for f in freqs:
        for (rid, cyc), g in sub[sub["f"] == f].groupby(["run_id", "cycle"]):
            g = g.sort_values("Vg")
            ax.plot(g["Vg"], g["C"] * 1e12, "-", color=cmap(norm(f)), lw=1.2)
    ax.set_title(d)
    ax.set_xlabel(r"$V_g$ (V)")
axes[0].set_ylabel("C (pF)")

sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
fig.colorbar(sm, ax=axes, label="f (Hz)")
fig.suptitle(DB_PATH)
plt.show()

#%% Variante : une figure par fréquence (DOWN et UP superposés)
for f in freqs:
    plt.figure(figsize=(5, 4))
    for d, ls in (("DOWN", "-"), ("UP", "--")):
        for (rid, cyc), g in df[(df["f"] == f) & (df["direction"] == d)].groupby(["run_id", "cycle"]):
            g = g.sort_values("Vg")
            plt.plot(g["Vg"], g["C"] * 1e12, ls, label=f"{d} (run {rid}, cycle {int(cyc)})")
    plt.xlabel(r"$V_g$ (V)")
    plt.ylabel("C (pF)")
    plt.title(f"f = {f:g} Hz")
    plt.legend(fontsize=8)
    plt.tight_layout()
plt.show()

#%% Export (optionnel) : une colonne C par fréquence, pour DOWN et UP
# for d in directions:
#     wide = (df[(df["direction"] == d) & (df["cycle"] == 0)]
#             .pivot_table(index="Vg", columns="f", values="C"))
#     wide.to_csv(f"C_vs_Vg_{d}.csv")
# %%

worker.plot_CV_all(run_down, run_up)  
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