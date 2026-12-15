# -*- coding: utf-8 -*-
"""
load_data.py
============
Relire un run enregistré et tracer C en fonction de la variable balayée.
Aucun instrument n'est nécessaire.
"""

import matplotlib.pyplot as plt
from qcodes.dataset import initialise_or_create_database_at, load_by_run_spec

DB_PATH = "2026_TEST.db"
RUN_ID  = 1

initialise_or_create_database_at(DB_PATH)
ds = load_by_run_spec(captured_run_id=RUN_ID)

#%% Inventaire des colonnes
data = ds.get_parameter_data()
for name, values in data.items():
    print("\nPARAMÈTRE :", name)
    for key, array in values.items():
        print(f"   {key:30s} premier = {array.flat[0]:.4g} | dernier = {array.flat[-1]:.4g}")

#%% Tracé C(x) — x = dernier setpoint (Vg, fréquence ou B)
c = data["C"]
x_name = [k for k in c if k != "C"][-1]
plt.figure()
plt.plot(c[x_name], c["C"] * 1e12, ".-")
plt.xlabel(x_name)
plt.ylabel("C (pF)")
plt.title(f"{ds.name} — run {RUN_ID}")
plt.tight_layout()
plt.show()

#%% Export pandas (pour analyse ou CSV)
df = ds.to_pandas_dataframe()
print(df.head())
# df.to_csv(f"run_{RUN_ID}.csv")
