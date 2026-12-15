# -*- coding: utf-8 -*-
"""
lockin_capacitance.setup
========================
Construction générique du contexte QCoDeS (instruments, station, base,
expérience) et du CapacitanceWorker.

Le câblage propre à un cryostat (adresses, rôles des lock-ins, gains) n'est
pas ici : il est décrit dans un fichier de configuration (voir
examples/setup_config_capa.py) qui appelle build_ctx_and_worker().
"""

from dataclasses import dataclass

from qcodes.station import Station
from qcodes.dataset import initialise_or_create_database_at, load_or_create_experiment
from qcodes.instrument import Instrument

from .worker import CapacitanceWorker


@dataclass
class Ctx:
    station: object
    experiment: object
    instruments: dict


def connect_instruments(instrument_defs: dict, close_existing: bool = True) -> dict:
    """
    Instancie les instruments décrits par instrument_defs :
        {name: {"cls": Classe, "address": "GPIB0::13::INSTR", "post_init": f}}
    """
    if close_existing:
        Instrument.close_all()

    instruments = {}
    for name, cfg in instrument_defs.items():
        inst = cfg["cls"](name, cfg["address"])
        instruments[name] = inst
        if "post_init" in cfg:
            cfg["post_init"](inst)
    print("Instruments connectés :", list(instruments.keys()))
    return instruments


def build_ctx_and_worker(
    db_path: str,
    sample_name: str,
    instrument_defs: dict,
    lockin_roles: dict,
    gate_name: str,
    gate_param: str = "dac1",
    exc_name: str | None = None,
    Igain: float = -1e6,
    Vgain: float = 1 / 11.0,
    magnet_name: str | None = None,
    lakeshore_name: str | None = None,
    experiment_name: str = "capacitance",
    close_existing: bool = True,
) -> tuple[Ctx, CapacitanceWorker]:
    """
    Instancie les instruments, crée le contexte QCoDeS et le CapacitanceWorker.

    Parameters
    ----------
    db_path : str
        Chemin vers la base de données QCoDeS (.db).
    sample_name : str
        Nom de l'échantillon.
    instrument_defs : dict
        Description des instruments (voir connect_instruments).
    lockin_roles : dict
        {"I": nom du lock-in qui mesure le courant}.
    gate_name, gate_param : str
        Instrument et paramètre qui fixent Vg (DC), ex. ("lockin1", "dac1").
    exc_name : str | None
        Lock-in dont l'oscillateur fournit l'excitation AC (défaut : gate_name).
    Igain : float
        Gain du préampli courant (V_lock-in / I_réel).
    Vgain : float
        Atténuation de l'additionneur de tension sur l'excitation AC.
    magnet_name, lakeshore_name : str | None
        Noms de l'aimant et du Lakeshore dans instrument_defs (optionnels).
    experiment_name : str
        Nom de l'expérience QCoDeS (séparée du transport par défaut).
    close_existing : bool
        Si True, ferme les instruments déjà ouverts avant de reconnecter.
    """
    instruments = connect_instruments(instrument_defs, close_existing)

    station = Station()
    for inst in instruments.values():
        station.add_component(inst)
    station.snapshot()

    initialise_or_create_database_at(db_path)
    experiment = load_or_create_experiment(
        experiment_name=experiment_name,
        sample_name=sample_name,
    )

    ctx = Ctx(station=station, experiment=experiment, instruments=instruments)

    exc_name = exc_name or gate_name
    worker = CapacitanceWorker(
        ctx,
        magnet_name=magnet_name,
        exc_name=exc_name,
        lakeshore_name=lakeshore_name,
        lockin_roles=lockin_roles,
        Igain=Igain,
        Vgain=Vgain,
        gate_name=gate_name,
        gate_param=gate_param,
    )

    # Vg : libellé lisible dans les données
    worker._vg.label = f"Vg ({gate_name} {gate_param})"
    print(f"Vg piloté par {gate_name}.{gate_param} = {worker._vg():.4g} V")

    f, vrms = worker.excitation()
    print(f"Excitation ({exc_name}) : f = {f:.4g} Hz | Vac = {vrms:.4g} Vrms")

    return ctx, worker
