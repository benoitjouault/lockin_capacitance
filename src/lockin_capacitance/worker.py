# -*- coding: utf-8 -*-
"""
lockin_capacitance.worker
=========================
Classe CapacitanceWorker — mesures capacitives sur QCoDeS.

  1. La grille est pilotée sans SMU :
        Vg (DC)   → sortie DAC1/DAC2 d'un lock-in (gate_name / gate_param)
        Vac_rms   → excitation AC : oscillateur interne d'un lock-in (exc_name),
                    amplitude directement en Vrms (OA. du 7225)
  2. I et C sont calculés par _compute_IC :
        I = Y / Igain                       (Y du lock-in de rôle "I")
        C = I / (2π · f · V_ac,rms · Vgain)
     Vgain est l'atténuation de l'additionneur de tension (1/11 par défaut).
     f et V_ac,rms sont lus sur l'oscillateur une fois par sweep (à chaque
     point pour sweep_frequency) et enregistrés comme colonnes
     (frequency, Vac_rms).

Sweeps disponibles :
    - sweep_B         : balayage champ magnétique (1D, pendant rampe continue)
    - sweep_gate      : balayage tension de grille (1D, Vg_initial → Vg_final)
    - sweep_frequency : balayage de fréquence (1D, f_initial → f_final)
    - sweep_B_Vg      : 2D champ × grille  (step=B, sweep=Vg UP+DOWN)
    - sweep_T_B       : 2D température × champ (rampe continue)
    - sweep_T_Vg      : 2D température × grille (UP+DOWN)

Les sweeps en courant (sweep_I, sweep_I_B, sweep_I_Vg, sweep_T_I) et
multiprobes n'existent pas ici : pas de source de courant ni de matrice.

Utilitaires partagés :
    - go_to_B        : rampe vers un champ cible et attend la stabilisation
    - set_Vg         : rampe douce de Vg (DAC d'un lock-in)
    - set_Vac        : amplitude d'excitation (Vrms)
    - set_frequency  : fréquence d'excitation (Hz)
"""

import time
import numpy as np
from qcodes.dataset import Measurement
from qcodes.parameters import Parameter, ManualParameter

try:   # version du labo si le paquet `instruments` est installé
    from instruments.elapsedtime import ElapsedTime
except ImportError:
    from ._elapsed import ElapsedTime


# ---------------------------------------------------------------------------
# Exception d'annulation
# ---------------------------------------------------------------------------

class MeasurementAborted(Exception):
    """
    Levée quand l'utilisateur demande l'arrêt d'une mesure en cours.
    Ne signale pas une erreur instrument : c'est une sortie volontaire.
    """
    pass


# ---------------------------------------------------------------------------
# Helpers internes
# ---------------------------------------------------------------------------

def _make_lin_sweep(v_start: float, v_end: float, step: float) -> np.ndarray:
    """Grille linéaire entre v_start et v_end avec pas step (inclusif)."""
    if step <= 0:
        raise ValueError("step doit être > 0")
    npts = int(round(abs(v_end - v_start) / step)) + 1
    return np.linspace(v_start, v_end, npts)


# ---------------------------------------------------------------------------
# Classe principale
# ---------------------------------------------------------------------------

class CapacitanceWorker:
    """
    Centralise les mesures capacitives sur QCoDeS.

    Parameters
    ----------
    ctx : objet contexte QCoDeS
        Doit exposer .instruments (dict), .experiment et .station.
    magnet_name : str
        Clé de l'aimant dans ctx.instruments.
    exc_name : str
        Clé du lock-in dont l'oscillateur interne fournit l'excitation AC.
    exc_amp_param, exc_freq_param : str
        Paramètres de cet oscillateur : amplitude (Vrms) et fréquence (Hz).
    lakeshore_name : str
        Clé du Lakeshore dans ctx.instruments.
    lockin_roles : dict
        Mapping {"I": ...} vers la clé du lock-in qui mesure le courant.
    gate_name, gate_param : str
        Instrument et paramètre qui fixent Vg (DC), ex. ("lockin1", "dac1")
        pour la sortie DAC1 d'un lock-in 7225.
    Igain : float
        Gain du préampli courant (V_lock-in / I_réel), typiquement négatif.
    Vgain : float
        Gain (ou plutôt perte...) de l'additionneur de tension (1/11 par défaut).
    """

    def __init__(
        self,
        ctx,
        magnet_name: str | None = None,
        exc_name: str | None = None,
        lakeshore_name: str | None = None,
        lockin_roles: dict | None = None,
        Igain: float = -1e6,
        Vgain: float = 1/11.0,
        gate_name: str | None = None,
        gate_param: str = "dac1",
        exc_amp_param: str = "oscillator_amplitude",
        exc_freq_param: str = "oscillator_frequency",
    ):
        self.ctx = ctx
        self.magnet_name = magnet_name
        self.exc_name = exc_name
        self.exc_amp_param = exc_amp_param
        self.exc_freq_param = exc_freq_param
        self.gate_name = gate_name
        self.gate_param = gate_param
        self.lakeshore_name = lakeshore_name
        self.lockin_roles = lockin_roles or {}
        self.Igain = Igain
        self.Vgain = Vgain

    # -----------------------------------------------------------------------
    # Propriétés / accès aux instruments
    # -----------------------------------------------------------------------

    def _require(self, name: str | None, label: str):
        """Lève une erreur explicite si un instrument n'a pas été configuré."""
        if name is None:
            raise RuntimeError(
                f"{label} non défini — passez {label.lower().replace(' ', '_')}=... au constructeur"
            )
        if name not in self.ctx.instruments:
            raise RuntimeError(
                f"{label} introuvable : '{name}' absent de ctx.instruments"
            )
        return self.ctx.instruments[name]

    @staticmethod
    def _check_abort(abort_event) -> None:
        """Lève MeasurementAborted si abort_event est fourni et a été déclenché."""
        if abort_event is not None and abort_event.is_set():
            raise MeasurementAborted("Mesure interrompue par l'utilisateur")

    @property
    def _magnet(self):
        return self._require(self.magnet_name, "magnet_name")

    @property
    def _exc(self):
        return self._require(self.exc_name, "exc_name")

    @property
    def _vg(self):
        """Paramètre QCoDeS qui fixe Vg (DAC d'un lock-in)."""
        inst = self._require(self.gate_name, "gate_name")
        return getattr(inst, self.gate_param)

    @property
    def _ls(self):
        return self._require(self.lakeshore_name, "lakeshore_name")

    @property
    def _li_i(self):
        key = self.lockin_roles.get("I")
        return self._require(key, "lockin_roles['I']")

    # -----------------------------------------------------------------------
    # Utilitaires partagés
    # -----------------------------------------------------------------------

    def go_to_B(self, B: float = 0.0, ramp_rate: float = 0.005, abort_event=None) -> None:
        """Rampe vers le champ B (T) et attend la stabilisation."""
        magnet = self._magnet
        print(f"→ B cible = {B} T (rate = {ramp_rate} T/s)...")
        magnet.GRPZ.ramp_status("HOLD")
        time.sleep(1.0)
        magnet.GRPZ.field_ramp_rate(ramp_rate)
        magnet.GRPZ.field_target(B)
        magnet.ramp(mode="simul")
        while magnet.GRPZ.ramp_status() == "TO SET":
            if abort_event is not None and abort_event.is_set():
                magnet.GRPZ.ramp_status("HOLD")   # on sécurise l'aimant AVANT de lever
                print("  Rampe stoppée (HOLD) — abort demandé")
                raise MeasurementAborted("go_to_B interrompu")
            print(f"  B = {magnet.GRPZ.field():.4f} T — stabilisation...")
            time.sleep(0.5)
        print(f"  B = {magnet.GRPZ.field():.4f} T ✓")

    def set_Vg(self, V: float = 0.0, step: float = 0.01, delay: float = 0.1, abort_event=None) -> None:
        """Rampe douce de Vg (DAC d'un lock-in) vers V (V)."""
        vg_p = self._vg
        v_start = vg_p()
        sweep = _make_lin_sweep(v_start, V, step)

        for vg in sweep:
            self._check_abort(abort_event)
            vg_p(float(np.round(vg, 10)))
            print(f"  Vg = {vg:.3f} V")
            time.sleep(delay)
        print(f"  Vg = {V:.3f} V ✓")

    def set_Vac(self, Vrms: float) -> None:
        """Règle l'excitation AC : amplitude de l'oscillateur du lock-in, en Vrms."""
        getattr(self._exc, self.exc_amp_param)(Vrms)
        print(f"  Vac = {Vrms:.4g} Vrms ✓")

    def set_frequency(self, f: float) -> None:
        """Règle la fréquence d'excitation (Hz)."""
        getattr(self._exc, self.exc_freq_param)(f)
        print(f"  f = {f:.4g} Hz ✓")

    def excitation(self) -> tuple[float, float]:
        """Lit (f [Hz], V_ac,rms [V]) sur l'oscillateur du lock-in."""
        exc = self._exc
        return getattr(exc, self.exc_freq_param)(), getattr(exc, self.exc_amp_param)()

    def wait_stabilization(
        self,
        T: float,
        tol: float = 0.016,
        check_interval: float = 5.0,
        recheck_delay: float = 15.0,
        stable_delay: float = 30.0,
        channel: str = "A",
        abort_event=None,
    ) -> None:
        """
        Attend que la température du Lakeshore soit stable à T ± tol (K).

        Algorithme :
          1. Attend que |T_meas - T| < tol
          2. Attend recheck_delay secondes, re-vérifie
          3. Si toujours stable, attend stable_delay avant de rendre la main
        """
        ls = self._ls
        sensor = getattr(ls, channel)
        print(f"→ Attente stabilisation T = {T} K (tol = {tol} K)...")
        while True:
            self._check_abort(abort_event)
            Ta = sensor.temperature()
            if abs(Ta - T) < tol:
                print(f"  T={Ta:.3f} K — vérifié une fois, attente {recheck_delay:.0f}s...")
                time.sleep(recheck_delay)
                self._check_abort(abort_event)
                Ta = sensor.temperature()
                if abs(Ta - T) < tol:
                    print(f"  T={Ta:.3f} K — stabilisé ✓, attente {stable_delay:.0f}s avant mesure")
                    time.sleep(stable_delay)
                    return
                else:
                    print(f"  T={Ta:.3f} K — double-vérification échouée, on continue...")
            else:
                print(f"  T={Ta:.3f} K ≠ {T} K, attente...")
            time.sleep(check_interval)

    # -----------------------------------------------------------------------
    # Collecteurs de paramètres
    # -----------------------------------------------------------------------

    def _collect_params(self, exclude: list[str] | None = None) -> list:
        """
        Collecte automatique de tous les paramètres loggables
        (champ, températures Lakeshore, X et Y des lock-ins)
        en excluant les instruments listés dans `exclude`.
        """
        exclude = set(exclude or [])
        params = []
        for name, inst in self.ctx.instruments.items():
            if name in exclude:
                continue
            if hasattr(inst, "GRPZ") and hasattr(inst.GRPZ, "field"):
                params.append(inst.GRPZ.field)
            for ch in ("A", "B", "D"):
                ch_obj = getattr(inst, ch, None)
                if ch_obj is not None and hasattr(ch_obj, "temperature"):
                    params.append(ch_obj.temperature)
            if hasattr(inst, "x"):
                params.append(inst.x)
            if hasattr(inst, "y"):
                params.append(inst.y)
        return params

    # -----------------------------------------------------------------------
    # Calculs I/C à partir du lock-in (remplace _compute_RRI)
    # -----------------------------------------------------------------------

    def _compute_IC(self, measured_values: dict, f: float, vrms: float) -> tuple[float, float]:
        """
        Retourne (I, C) calculés depuis Y du lock-in de rôle "I".
        `measured_values` est un dict {param_obj: valeur}.
        f et vrms : excitation lue sur l'oscillateur (Hz, V rms).
        """
        y_i = measured_values[self._li_i.y]
        I = y_i / self.Igain
        C = I / (2 * np.pi * f * vrms * self.Vgain) if f > 0 and vrms > 0 else np.nan
        return I, C

    # -----------------------------------------------------------------------
    # Enregistrement des paramètres QCoDeS
    # -----------------------------------------------------------------------

    @staticmethod
    def _make_IC_params(C_name: str = "C") -> tuple[Parameter, Parameter, Parameter, Parameter]:
        """I, C, et l'excitation (f, V_ac,rms) enregistrée à chaque point."""
        return (
            Parameter(name="I",         label="I",                    unit="A"),
            Parameter(name=C_name,      label=C_name,                 unit="F"),
            Parameter(name="frequency", label="Excitation frequency", unit="Hz"),
            Parameter(name="Vac_rms",   label="Excitation Vac (rms)", unit="V"),
        )

    def _register_params(self, meas, setpoints: tuple, params: list) -> None:
        for p in params:
            meas.register_parameter(p, setpoints=setpoints)

    # -----------------------------------------------------------------------
    # Kernel générique : sweep 2D point-à-point avec directions UP et DOWN
    # -----------------------------------------------------------------------

    def _run_2d_sweep(
        self,
        name: str,
        step_param,
        step_values: np.ndarray,
        sweep_param,
        sweep_values_dn: np.ndarray,
        sweep_values_up: np.ndarray,
        go_to_step,
        go_to_sweep_start,
        set_sweep,
        params: list,
        delay_sweep: float = 0.01,
        delay_point: float = 0.05,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> tuple[int, int]:
        """
        Kernel générique pour les sweeps 2D point-à-point avec UP et DOWN.

        Pour chaque valeur de `step_values` :
          1. positionne l'axe lent via go_to_step(val)
          2. pour DOWN : repart de sweep_values_dn[0], balaie point par point
          3. pour UP   : repart de sweep_values_up[0], balaie point par point
        Les deux directions sont enregistrées dans deux datasets séparés.

        Returns
        -------
        (run_id_down, run_id_up)
        """
        f, vrms = self.excitation()

        def _build_meas(suffix):
            """Crée et enregistre un Measurement pour une direction."""
            I_p, C_p, f_p, v_p = self._make_IC_params(C_name)
            t_p = ElapsedTime()
            meas = Measurement(
                name=f"{name}_{suffix}_{addname}",
                exp=self.ctx.experiment,
                station=self.ctx.station,
            )
            meas.register_parameter(step_param)
            meas.register_parameter(sweep_param)
            sp = (step_param, sweep_param)
            self._register_params(meas, sp, params)
            for p in (I_p, C_p, f_p, v_p, t_p):
                meas.register_parameter(p, setpoints=sp)
            return meas, I_p, C_p, f_p, v_p, t_p

        meas_d, I_d, C_d, f_d, v_d, t_d = _build_meas("DOWN")
        meas_u, I_u, C_u, f_u, v_u, t_u = _build_meas("UP")

        with meas_d.run() as ds_d, meas_u.run() as ds_u:
            t_d.reset()
            t_u.reset()
            for step_val in step_values:
                self._check_abort(abort_event)
                step_val = float(np.round(step_val, 10))
                # go_to_step peut retourner la valeur réelle (ex. T lue)
                # ou None → on lit step_param() pour les params instruments.
                step_now = go_to_step(step_val)
                if step_now is None:
                    step_now = step_param()

                for ds, I_p, C_p, f_p, v_p, t_p, sweep_vals in [
                    (ds_d, I_d, C_d, f_d, v_d, t_d, sweep_values_dn),
                    (ds_u, I_u, C_u, f_u, v_u, t_u, sweep_values_up),
                ]:
                    go_to_sweep_start(sweep_vals[0])

                    for sw_val in sweep_vals:
                        self._check_abort(abort_event)
                        sw_val = float(np.round(sw_val, 10))
                        set_sweep(sw_val)
                        time.sleep(delay_sweep)
                        t = t_p()
                        measured = {p: p() for p in params}
                        I, C = self._compute_IC(measured, f, vrms)
                        ds.add_result(
                            (step_param, step_now),
                            (sweep_param, sw_val),
                            (t_p, t),
                            *[(p, v) for p, v in measured.items()],
                            (I_p, I), (C_p, C), (f_p, f), (v_p, vrms),
                        )
                        print(
                            f"[{name}] step={step_now:.4g} | "
                            f"sweep={sw_val:.4g} | "
                            f"I={I:.3e} A | C={C:.3e} F | t={t:.1f}s"
                        )
                        time.sleep(delay_point)

        print(f"{name} — DOWN run_id: {ds_d.run_id} | UP run_id: {ds_u.run_id}")
        return ds_d.run_id, ds_u.run_id

    # -----------------------------------------------------------------------
    # Kernel rampe magnet : axe rapide = rampe continue de champ (GRPZ)
    # Utilisé par sweep_T_B (2D).
    # -----------------------------------------------------------------------

    def _run_ramp_sweep(
        self,
        name: str,
        step_param,
        step_values: np.ndarray,
        go_to_step,
        B_start: float,
        B_target: float,
        B_rate: float,
        params: list,
        sleep: float = 0.5,
        alternate_B: bool = False,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> int:
        """
        Kernel pour les sweeps où l'axe rapide est la rampe continue du magnet.

        Pour chaque step : retour à B_start, go_to_step(val), puis rampe vers
        B_target. alternate_B=True inverse B_start ↔ B_target à chaque step.

        Returns
        -------
        int : run_id
        """
        magnet = self._magnet
        f, vrms = self.excitation()
        I_p, C_p, f_p, v_p = self._make_IC_params(C_name)
        t_p  = ElapsedTime()

        meas = Measurement(
            name=f"{name}_{addname}",
            exp=self.ctx.experiment,
            station=self.ctx.station,
        )
        meas.register_parameter(step_param)
        meas.register_parameter(magnet.GRPZ.field)
        sp = (step_param, magnet.GRPZ.field)
        meas.register_parameter(t_p, setpoints=sp)
        self._register_params(meas, sp, params)
        for p in (I_p, C_p, f_p, v_p):
            meas.register_parameter(p, setpoints=sp)

        b_from, b_to = B_start, B_target

        with meas.run() as ds:
            for step_val in step_values:
                self._check_abort(abort_event)
                step_val = float(np.round(step_val, 10))
                self.go_to_B(b_from, B_rate, abort_event=abort_event)
                step_now = go_to_step(step_val)

                magnet.GRPZ.ramp_status("HOLD")
                magnet.GRPZ.field_ramp_rate(B_rate)
                magnet.GRPZ.field_target(b_to)
                t_p.reset()
                magnet.ramp(mode="simul")

                while magnet.GRPZ.ramp_status() == "TO SET":
                    if abort_event is not None and abort_event.is_set():
                        magnet.GRPZ.ramp_status("HOLD")
                        print("  Rampe stoppée (HOLD) — abort demandé")
                        raise MeasurementAborted(f"{name} interrompu pendant la rampe")
                    B = magnet.GRPZ.field()
                    t = t_p()
                    measured = {p: p() for p in params}
                    I, C = self._compute_IC(measured, f, vrms)
                    ds.add_result(
                        (step_param, step_now),
                        (magnet.GRPZ.field, B),
                        (t_p, t),
                        *[(p, v) for p, v in measured.items()],
                        (I_p, I), (C_p, C), (f_p, f), (v_p, vrms),
                    )
                    print(
                        f"[{name}] step={step_now:.4g} | "
                        f"B={B:.4f} T | C={C:.3e} F | t={t:.1f}s"
                    )
                    time.sleep(sleep)

                if alternate_B:
                    b_from, b_to = b_to, b_from   # zigzag pour le prochain step

        print(f"{name} — run_id: {ds.run_id}")
        return ds.run_id

    # -----------------------------------------------------------------------
    # 1D — Sweep champ magnétique (rampe continue, seul setpoint = B)
    # -----------------------------------------------------------------------

    def sweep_B(
        self,
        B_target: float = 0.0,
        ramp_rate: float = 0.005,
        sleep: float = 0.5,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> int:
        """
        Balayage 1D du champ magnétique pendant la rampe continue.

        Returns
        -------
        int : run_id QCoDeS
        """
        magnet = self._magnet
        params = self._collect_params(exclude=[self.magnet_name])
        f, vrms = self.excitation()
        I_p, C_p, f_p, v_p = self._make_IC_params(C_name)
        t_p  = ElapsedTime()

        meas = Measurement(
            name=f"sweep_B_{addname}",
            exp=self.ctx.experiment,
            station=self.ctx.station,
        )
        meas.register_parameter(magnet.GRPZ.field)
        sp = (magnet.GRPZ.field,)
        meas.register_parameter(t_p, setpoints=sp)
        self._register_params(meas, sp, params)
        for p in (I_p, C_p, f_p, v_p):
            meas.register_parameter(p, setpoints=sp)

        t_p.reset()

        with meas.run() as ds:
            magnet.GRPZ.ramp_status("HOLD")
            magnet.GRPZ.field_ramp_rate(ramp_rate)
            magnet.GRPZ.field_target(B_target)
            magnet.ramp(mode="simul")
            while magnet.GRPZ.ramp_status() == "TO SET":
                if abort_event is not None and abort_event.is_set():
                    magnet.GRPZ.ramp_status("HOLD")
                    print("  Rampe stoppée (HOLD) — abort demandé")
                    raise MeasurementAborted("sweep_B interrompu")
                B = magnet.GRPZ.field()
                t = t_p()
                measured = {p: p() for p in params}
                I, C = self._compute_IC(measured, f, vrms)
                ds.add_result(
                    (magnet.GRPZ.field, B),
                    (t_p, t),
                    *[(p, v) for p, v in measured.items()],
                    (I_p, I), (C_p, C), (f_p, f), (v_p, vrms),
                )
                print(f"B={B:.4f} T | I={I:.3e} A | C={C:.3e} F | t={t:.1f}s")
                time.sleep(sleep)

        print(f"sweep_B — run_id: {ds.run_id}")
        return ds.run_id

    # -----------------------------------------------------------------------
    # 1D — Sweep tension de grille (balayage unique, TC adaptée à f)
    # -----------------------------------------------------------------------

    def sweep_gate(
        self,
        Vg_initial: float = -1.0,
        Vg_final: float = 0.0,
        npts: int | None = None,
        v_step: float | None = None,
        delay: float = 0.1,
        n_periods: float = 0.0,
        auto_tc: bool = False,
        tc_periods: float = 3.0,
        tc_settle: float = 5.0,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> int:
        """
        Balayage unique de la grille de Vg_initial à Vg_final, à fréquence fixe.

        Parameters
        ----------
        Vg_initial, Vg_final : float
            Bornes (V), incluses. Vg_final < Vg_initial → balayage descendant.
        npts, v_step :
            Donner l'un OU l'autre : nombre de points, ou pas en tension (V).
            Avec v_step, le pas est légèrement ajusté pour tomber exactement
            sur Vg_final.
        delay, n_periods, auto_tc, tc_periods, tc_settle :
            Comme pour sweep_frequency. La fréquence f est lue sur
            l'oscillateur au début ; l'attente à chaque point vaut
                max(delay, n_periods / f, tc_settle · TC   si auto_tc)
            avec, si auto_tc, TC = plus petite constante de temps ≥ tc_periods / f
            (réglée une seule fois, TC d'origine remise à la fin).

        La grille est d'abord amenée doucement à Vg_initial (set_Vg), et reste
        à Vg_final à la fin.

        Returns
        -------
        int : run_id QCoDeS
        """
        if (npts is None) == (v_step is None):
            raise ValueError("Donner soit npts, soit v_step (et pas les deux).")
        if npts is not None:
            if npts < 2:
                raise ValueError("npts doit être ≥ 2.")
            sweep = np.linspace(Vg_initial, Vg_final, npts)
        else:
            sweep = _make_lin_sweep(Vg_initial, Vg_final, v_step)

        vg_p   = self._vg
        params = self._collect_params()
        f, vrms = self.excitation()

        tc_state = self._prepare_time_constant(auto_tc)
        wait, tc_txt = self._apply_wait(f, delay, n_periods, tc_state,
                                        tc_periods, tc_settle)
        n = len(sweep)
        print(f"  f = {f:.4g} Hz | {n} points | attente/point = {wait:.2f} s{tc_txt} "
              f"| durée ≈ {n * wait / 60:.1f} min")

        I_p, C_p, f_p, v_p = self._make_IC_params(C_name)
        t_p = ElapsedTime()

        meas = Measurement(
            name=f"Vg_sweep_{addname}",
            exp=self.ctx.experiment,
            station=self.ctx.station,
        )
        meas.register_parameter(vg_p)
        sp = (vg_p,)
        self._register_params(meas, sp, params)
        for p in (I_p, C_p, f_p, v_p, t_p):
            meas.register_parameter(p, setpoints=sp)

        try:
            self.set_Vg(Vg_initial, abort_event=abort_event)
            with meas.run() as ds:
                t_p.reset()
                for vg in sweep:
                    self._check_abort(abort_event)
                    vg = float(np.round(vg, 10))
                    vg_p(vg)
                    self._sleep_abortable(wait, abort_event)
                    t = t_p()
                    measured = {p: p() for p in params}
                    I, C = self._compute_IC(measured, f, vrms)
                    ds.add_result(
                        (vg_p, vg), (t_p, t),
                        *[(p, v) for p, v in measured.items()],
                        (I_p, I), (C_p, C), (f_p, f), (v_p, vrms),
                    )
                    print(f"Vg={vg:.4f} V | I={I:.3e} A | C={C:.3e} F | t={t:.1f}s")
        finally:
            self._restore_time_constant(tc_state)

        print(f"sweep_gate — run_id: {ds.run_id}")
        return ds.run_id

    # -----------------------------------------------------------------------
    # Helpers pour sweep_gate / sweep_frequency
    # -----------------------------------------------------------------------

    @staticmethod
    def _time_constant_table(li) -> dict[int, float]:
        """
        {index: TC en s} pour toutes les constantes de temps du lock-in.
        Lit chaque valeur en réglant l'index puis en lisant time_constant_value,
        et remet l'index d'origine.
        """
        if not (hasattr(li, "time_constant") and hasattr(li, "time_constant_value")):
            raise RuntimeError(
                f"auto_tc : {li.name} n'a pas les paramètres "
                f"time_constant et time_constant_value"
            )
        v = li.time_constant.vals
        idx_range = range(v.min_value, v.max_value + 1)
        current = li.time_constant()
        table = {}
        try:
            for i in idx_range:
                li.time_constant(i)
                table[i] = li.time_constant_value()
        finally:
            li.time_constant(current)
        return table

    @staticmethod
    def _pick_time_constant(table: dict[int, float], tc_min: float) -> tuple[int, float]:
        """Plus petite TC ≥ tc_min ; à défaut, la plus grande disponible."""
        ok = [(tc, i) for i, tc in table.items() if tc >= tc_min]
        tc, i = min(ok) if ok else max((tc, i) for i, tc in table.items())
        return i, tc

    def _sleep_abortable(self, duration: float, abort_event=None) -> None:
        """time.sleep découpé en tranches de 0,5 s pour réagir à un abort."""
        end = time.monotonic() + duration
        while True:
            self._check_abort(abort_event)
            remaining = end - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(0.5, remaining))

    def _prepare_time_constant(self, auto_tc: bool):
        """Si auto_tc : (lock-in I, TC d'origine, table des TC) ; sinon None."""
        if not auto_tc:
            return None
        li = self._li_i
        tc_before = li.time_constant()
        table = self._time_constant_table(li)
        print(f"  TC disponibles : {min(table.values()):.3g} s "
              f"→ {max(table.values()):.3g} s ({len(table)} valeurs)")
        return li, tc_before, table

    def _apply_wait(self, f, delay, n_periods, tc_state, tc_periods, tc_settle):
        """
        Règle la TC pour la fréquence f (si tc_state) et renvoie
        (attente en s, texte à afficher).
        """
        wait = max(delay, n_periods / f)
        if tc_state is None:
            return wait, ""
        li, _, table = tc_state
        idx, tc = self._pick_time_constant(table, tc_periods / f)
        li.time_constant(idx)
        return max(wait, tc_settle * tc), f" | TC={tc:.3g}s"

    @staticmethod
    def _restore_time_constant(tc_state) -> None:
        if tc_state is not None:
            li, tc_before, _ = tc_state
            li.time_constant(tc_before)

    def sweep_frequency(
        self,
        f_initial: float = 10.0,
        f_final: float = 1000.0,
        npts: int = 101,
        scale: str = "lin",
        delay: float = 0.1,
        n_periods: float = 0.0,
        auto_tc: bool = False,
        tc_periods: float = 3.0,
        tc_settle: float = 5.0,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> int:
        """
        Balayage unique de la fréquence de f_initial à f_final (Vac constant).

        Parameters
        ----------
        f_initial, f_final : float
            Bornes (Hz), incluses. f_final < f_initial → balayage descendant.
        npts : int
            Nombre de points (≥ 2).
        scale : "lin" ou "log"
            Points espacés régulièrement en f ("lin") ou en log f ("log",
            même nombre de points par décade).
        delay : float
            Attente minimale après chaque changement de fréquence (s).
        n_periods : float
            Attente d'au moins n_periods périodes : max(delay, n_periods / f).
        auto_tc : bool
            Si True, la constante de temps du lock-in de rôle "I" est réglée à
            chaque fréquence sur la plus petite TC disponible ≥ tc_periods / f,
            et l'attente vaut au moins tc_settle · TC. La TC d'origine est
            remise à la fin. Le lock-in doit exposer `time_constant` (index)
            et `time_constant_value` (s), comme le driver PerkinElmer7225.
        tc_periods, tc_settle : float
            Voir auto_tc (défauts : TC ≥ 3 périodes, attente ≥ 5 TC).

        Attente effective à chaque point :
            max(delay, n_periods / f, tc_settle · TC si auto_tc)

        f et V_ac,rms sont relus sur l'oscillateur à chaque point. À la fin,
        l'oscillateur revient à la fréquence qu'il avait avant le balayage.

        Returns
        -------
        int : run_id QCoDeS
        """
        if f_initial <= 0 or f_final <= 0:
            raise ValueError("Les fréquences doivent être positives.")
        if npts < 2:
            raise ValueError("npts doit être ≥ 2.")
        if scale == "lin":
            sweep = np.linspace(f_initial, f_final, npts)
        elif scale == "log":
            sweep = np.geomspace(f_initial, f_final, npts)
        else:
            raise ValueError("scale doit valoir 'lin' ou 'log'.")

        freq_p   = getattr(self._exc, self.exc_freq_param)
        f_before = freq_p()
        params   = self._collect_params()

        tc_state = self._prepare_time_constant(auto_tc)

        I_p, C_p, f_p, v_p = self._make_IC_params(C_name)
        t_p = ElapsedTime()

        meas = Measurement(
            name=f"frequency_sweep_{addname}",
            exp=self.ctx.experiment,
            station=self.ctx.station,
        )
        meas.register_parameter(freq_p)
        sp = (freq_p,)
        self._register_params(meas, sp, params)
        for p in (I_p, C_p, f_p, v_p, t_p):
            meas.register_parameter(p, setpoints=sp)

        self.set_frequency(f_initial)

        try:
            with meas.run() as ds:
                t_p.reset()
                for f_set in sweep:
                    self._check_abort(abort_event)
                    freq_p(float(np.round(f_set, 10)))
                    wait, tc_txt = self._apply_wait(f_set, delay, n_periods, tc_state,
                                                    tc_periods, tc_settle)
                    self._sleep_abortable(wait, abort_event)
                    f, vrms = self.excitation()
                    t = t_p()
                    measured = {p: p() for p in params}
                    I, C = self._compute_IC(measured, f, vrms)
                    ds.add_result(
                        (freq_p, f), (t_p, t),
                        *[(p, v) for p, v in measured.items()],
                        (I_p, I), (C_p, C), (f_p, f), (v_p, vrms),
                    )
                    print(f"f={f:.3f} Hz | Vac={vrms:.4g} Vrms | "
                          f"I={I:.3e} A | C={C:.3e} F | "
                          f"attente={wait:.2f}s{tc_txt} | t={t:.1f}s")
        finally:
            self.set_frequency(f_before)
            self._restore_time_constant(tc_state)

        print(f"sweep_frequency — run_id: {ds.run_id}")
        return ds.run_id

    # -----------------------------------------------------------------------
    # 2D — Champ × Grille  →  délégué à _run_2d_sweep
    # -----------------------------------------------------------------------

    def sweep_B_Vg(
        self,
        Bmin: float = -12.0,
        Bmax: float = 0.0,
        Bstep: float = 0.1,
        B_rate: float = 0.005,
        Vgmin: float = -5.0,
        Vgmax: float = 5.0,
        Vgstep: float = 0.01,
        delay_vg: float = 0.01,
        delay_point: float = 0.05,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> tuple[int, int]:
        """
        2D : pour chaque champ B fixé, balayage Vg DOWN puis UP.

        Returns
        -------
        (run_id_down, run_id_up)
        """
        vg_p   = self._vg
        params = self._collect_params(exclude=[self.magnet_name])

        self.set_Vg(Vgmax, Vgstep, abort_event=abort_event)

        return self._run_2d_sweep(
            name            = "2D_B_Vg",
            step_param      = self._magnet.GRPZ.field,
            step_values     = _make_lin_sweep(Bmin, Bmax, Bstep),
            sweep_param     = vg_p,
            sweep_values_dn = _make_lin_sweep(Vgmax, Vgmin, Vgstep),
            sweep_values_up = _make_lin_sweep(Vgmin, Vgmax, Vgstep),
            go_to_step      = lambda B: self.go_to_B(B, B_rate, abort_event=abort_event),
            go_to_sweep_start = lambda V: self.set_Vg(V, Vgstep, abort_event=abort_event),
            set_sweep       = vg_p,
            params          = params,
            delay_sweep     = delay_vg,
            delay_point     = delay_point,
            addname         = addname,
            C_name          = C_name,
            abort_event     = abort_event,
        )

    # -----------------------------------------------------------------------
    # 2D — Température × Champ  →  délégué à _run_ramp_sweep
    # -----------------------------------------------------------------------

    def sweep_T_B(
        self,
        T_list: np.ndarray | list,
        Bmin: float = -0.3,
        Bmax: float = 0.3,
        B_rate: float = 0.0005,
        sleep: float = 2.0,
        alternate_B: bool = True,
        tol_T: float = 0.016,
        recheck_delay: float = 15.0,
        stable_delay: float = 30.0,
        lakeshore_output: int = 1,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> int:
        """
        2D : pour chaque température fixée, balayage continu du champ (rampe).
        Le sens Bmin→Bmax s'inverse à chaque T si alternate_B=True (zigzag).

        Returns
        -------
        int : run_id
        """
        T_p    = Parameter(name="T", label="Temperature", unit="K")
        params = self._collect_params(exclude=[self.magnet_name])

        def _go_to_step(T_target: float) -> float:
            ls = self._ls
            output = getattr(ls, f"output_{lakeshore_output}")
            output.setpoint.set(T_target)
            self.wait_stabilization(
                T_target,
                tol=tol_T,
                recheck_delay=recheck_delay,
                stable_delay=stable_delay,
                abort_event=abort_event,
            )
            return ls.D.temperature()   # valeur réelle lue

        return self._run_ramp_sweep(
            name        = "2D_T_B",
            step_param  = T_p,
            step_values = np.asarray(T_list),
            go_to_step  = _go_to_step,
            B_start     = Bmin,
            B_target    = Bmax,
            B_rate      = B_rate,
            params      = params,
            sleep       = sleep,
            alternate_B = alternate_B,
            addname     = addname,
            C_name      = C_name,
            abort_event = abort_event,
        )

    # -----------------------------------------------------------------------
    # 2D — Température × Grille  →  délégué à _run_2d_sweep
    # -----------------------------------------------------------------------

    def sweep_T_Vg(
        self,
        T_list: np.ndarray | list,
        Vgmin: float = -5.0,
        Vgmax: float = 5.0,
        Vgstep: float = 0.01,
        delay_vg: float = 0.01,
        delay_point: float = 0.05,
        tol_T: float = 0.016,
        recheck_delay: float = 15.0,
        stable_delay: float = 30.0,
        lakeshore_output: int = 1,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> tuple[int, int]:
        """
        2D : pour chaque température fixée, balayage Vg DOWN puis UP.

        Returns
        -------
        (run_id_down, run_id_up)
        """
        vg_p   = self._vg
        T_p    = Parameter(name="T", label="Temperature", unit="K")
        params = self._collect_params()

        def _go_to_step(T_target: float) -> float:
            ls = self._ls
            output = getattr(ls, f"output_{lakeshore_output}")
            output.setpoint.set(T_target)
            self.wait_stabilization(
                T_target,
                tol=tol_T,
                recheck_delay=recheck_delay,
                stable_delay=stable_delay,
                abort_event=abort_event,
            )
            return ls.D.temperature()

        self.set_Vg(Vgmax, Vgstep, abort_event=abort_event)

        return self._run_2d_sweep(
            name              = "2D_T_Vg",
            step_param        = T_p,
            step_values       = np.asarray(T_list),
            sweep_param       = vg_p,
            sweep_values_dn   = _make_lin_sweep(Vgmax, Vgmin, Vgstep),
            sweep_values_up   = _make_lin_sweep(Vgmin, Vgmax, Vgstep),
            go_to_step        = _go_to_step,
            go_to_sweep_start = lambda V: self.set_Vg(V, Vgstep, abort_event=abort_event),
            set_sweep         = vg_p,
            params            = params,
            delay_sweep       = delay_vg,
            delay_point       = delay_point,
            addname           = addname,
            C_name            = C_name,
            abort_event       = abort_event,
        )


# -----------------------------------------------------------------------
# 2D — Frequence × Grille  
# -----------------------------------------------------------------------


    def sweep_gate_frequency(
        self,
        frequencies=None,
        f_initial: float = 10.0,
        f_final: float = 1000.0,
        nfreq: int = 5,
        scale: str = "log",
        Vmin: float = -5.0,
        Vmax: float = 5.0,
        step: float = 0.01,
        N: int = 1,
        delay: float = 0.05,
        f_delay: float = 1.0,
        n_periods: float = 0.0,
        auto_tc: bool = False,
        tc_periods: float = 3.0,
        tc_settle: float = 5.0,
        tc_point: float = 0.0,
        addname: str = "",
        C_name: str = "C",
        abort_event=None,
    ) -> tuple[int, int]:
        """
        Balayages de grille (N cycles DOWN / UP) répétés à plusieurs fréquences.

        Boucle externe : fréquence. À chaque fréquence, N cycles
        Vmax → Vmin (DOWN) puis Vmin → Vmax (UP), comme sweep_gate.
        Chaque cycle se termine à Vmax : pas de rampe entre deux fréquences.

        Parameters
        ----------
        frequencies : array-like ou None
            Liste explicite de fréquences (Hz). Si None, la liste est
            construite à partir de f_initial, f_final, nfreq et scale.
        f_initial, f_final : float
            Bornes (Hz), incluses (si frequencies est None).
        nfreq : int
            Nombre de fréquences (≥ 1).
        scale : "lin" ou "log"
            Espacement des fréquences.
        Vmin, Vmax, step, N : voir sweep_gate.
        delay : float
            Attente minimale à chaque point de Vg (s).
        f_delay : float
            Attente minimale après chaque changement de fréquence (s).
        n_periods : float
            Attente après changement de fréquence d'au moins n_periods / f.
        auto_tc : bool
            Si True, la TC du lock-in de rôle "I" est réglée à chaque
            fréquence sur la plus petite TC ≥ tc_periods / f (voir
            sweep_frequency). La TC d'origine est remise à la fin.
        tc_periods, tc_settle : float
            TC ≥ tc_periods périodes ; attente après changement de
            fréquence ≥ tc_settle · TC.
        tc_point : float
            Si auto_tc, attente à chaque point de Vg ≥ tc_point · TC
            (0 = désactivé, seul `delay` compte).

        Attentes effectives :
            après changement de f : max(f_delay, n_periods / f, tc_settle · TC)
            à chaque point de Vg  : max(delay, tc_point · TC)

        Données : deux datasets (DOWN et UP), setpoints (f_set, cycle, Vg).
        f_set est un ManualParameter dédié (fréquence de consigne), distinct
        du paramètre de fréquence de l'instrument : il ne peut donc pas
        entrer en conflit avec les paramètres lus sur les instruments.
        f et V_ac,rms sont relus sur l'oscillateur à chaque fréquence.
        À la fin, l'oscillateur revient à sa fréquence initiale.

        Returns
        -------
        (run_id_down, run_id_up)
        """
        # --- liste des fréquences ---
        if frequencies is not None:
            freqs = np.asarray(frequencies, dtype=float).ravel()
        else:
            if nfreq < 1:
                raise ValueError("nfreq doit être ≥ 1.")
            if scale == "lin":
                freqs = np.linspace(f_initial, f_final, nfreq)
            elif scale == "log":
                freqs = np.geomspace(f_initial, f_final, nfreq)
            else:
                raise ValueError("scale doit valoir 'lin' ou 'log'.")
        if freqs.size == 0 or np.any(freqs <= 0):
            raise ValueError("Les fréquences doivent être positives.")

        vg_p     = self._vg
        freq_p   = getattr(self._exc, self.exc_freq_param)
        f_before = freq_p()
        sweep_down = _make_lin_sweep(Vmax, Vmin, step)
        sweep_up   = _make_lin_sweep(Vmin, Vmax, step)

        # Setpoint dédié : jamais le paramètre instrument lui-même.
        SETPOINT_NAMES = {"f_set", "cycle", vg_p.full_name}

        # Paramètres mesurés : on retire la fréquence de l'oscillateur
        # (relue séparément via self.excitation()) et tout paramètre dont
        # le nom entrerait en conflit avec un setpoint.
        params = [
            p for p in self._collect_params()
            if p is not freq_p
            and p.full_name != freq_p.full_name
            and p.full_name not in SETPOINT_NAMES
        ]

        if auto_tc:
            li = self._li_i
            tc_before = li.time_constant()
            tc_table = self._time_constant_table(li)
            print(f"  TC disponibles : {min(tc_table.values()):.3g} s "
                  f"→ {max(tc_table.values()):.3g} s ({len(tc_table)} valeurs)")

        def _register(meas):
            f_set_p = ManualParameter("f_set", label="Fréquence (consigne)", unit="Hz")
            cycle   = ManualParameter("cycle", label="Cycle", unit="")
            I_p, C_p, f_p, v_p = self._make_IC_params(C_name)
            t_p = ElapsedTime()

            # Vérification des collisions de noms (cause du bug d'origine)
            names = [p.full_name for p in (I_p, C_p, f_p, v_p, t_p)]
            names += [p.full_name for p in params]
            clash = [n for n in set(names)
                     if names.count(n) > 1 or n in SETPOINT_NAMES]
            if clash:
                raise ValueError(
                    f"Noms de paramètres en conflit dans le dataset : {clash}")

            meas.register_parameter(f_set_p)
            meas.register_parameter(cycle)
            meas.register_parameter(vg_p)
            sp = (f_set_p, cycle, vg_p)
            self._register_params(meas, sp, params)
            for p in (I_p, C_p, f_p, v_p, t_p):
                meas.register_parameter(p, setpoints=sp)
            return f_set_p, cycle, I_p, C_p, f_p, v_p, t_p

        meas_d = Measurement(name="Vg_f_sweep_DOWN_" + addname, exp=self.ctx.experiment, station=self.ctx.station)
        meas_u = Measurement(name="Vg_f_sweep_UP_"   + addname, exp=self.ctx.experiment, station=self.ctx.station)
        fs_d, cyc_d, I_d, C_d, f_d, v_d, t_d = _register(meas_d)
        fs_u, cyc_u, I_u, C_u, f_u, v_u, t_u = _register(meas_u)

        elapsed = ElapsedTime()
        self.set_frequency(float(freqs[0]))
        self.set_Vg(Vmax, step, abort_event=abort_event)

        try:
            with meas_d.run() as ds_d, meas_u.run() as ds_u:
                elapsed.reset()
                for f_set in freqs:
                    self._check_abort(abort_event)
                    f_set = float(np.round(f_set, 2))
                    freq_p(f_set)

                    wait = max(f_delay, n_periods / f_set)
                    point_wait = delay
                    tc_txt = ""
                    if auto_tc:
                        idx, tc = self._pick_time_constant(tc_table, tc_periods / f_set)
                        li.time_constant(idx)
                        wait = max(wait, tc_settle * tc)
                        point_wait = max(delay, tc_point * tc)
                        tc_txt = f" | TC={tc:.3g}s"
                    self._sleep_abortable(wait, abort_event)

                    f, vrms = self.excitation()
                    print(f"=== f={f:.3f} Hz | Vac={vrms:.4g} Vrms | "
                          f"attente={wait:.2f}s | délai/point={point_wait:.3g}s{tc_txt}")

                    for n in range(N):
                        self._check_abort(abort_event)
                        for ds, fs_p, cyc, I_p, C_p, f_p, v_p, t_p, vg_sweep in [
                            (ds_d, fs_d, cyc_d, I_d, C_d, f_d, v_d, t_d, sweep_down),
                            (ds_u, fs_u, cyc_u, I_u, C_u, f_u, v_u, t_u, sweep_up),
                        ]:
                            for vg in vg_sweep:
                                self._check_abort(abort_event)
                                vg = float(np.round(vg, 10))
                                vg_p(vg)
                                time.sleep(point_wait)
                                t = elapsed()
                                measured = {p: p() for p in params}
                                I, C = self._compute_IC(measured, f, vrms)
                                ds.add_result(
                                    (fs_p, f_set), (cyc, n), (vg_p, vg), (t_p, t),
                                    *[(p, v) for p, v in measured.items()],
                                    (I_p, I), (C_p, C), (f_p, f), (v_p, vrms),
                                )
                                print(f"[f={f:.2f} Hz | n={n}] Vg={vg:.3f} V | "
                                      f"I={I:.3e} A | C={C:.3e} F | t={t:.1f}s")
        finally:
            self.set_frequency(f_before)
            if auto_tc:
                li.time_constant(tc_before)

        print(f"sweep_gate_frequency — DOWN run_id: {ds_d.run_id} | UP run_id: {ds_u.run_id}")
        return ds_d.run_id, ds_u.run_id