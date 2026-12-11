"""The simplified BLA network in GeNN (spec 14, sections 5 and 8).

Every random draw (placement, wiring, weights, delays, gap pairs, afferent targets and weights,
threat spikes) comes from the detailed model's code (simulation/bla_sim: network.py, inputs.py)
with the same named streams, so the two models differ only in their cells and synapses.
Config: simulation/bla_sim/config/run1.json (Feng's values with sources).

Populations: "PN" (PN-A then PN-C, which differ only in the sAHP conductance gs), "FSI", and
"aff" (Feng's afferent trains plus threat spikes, a spike source). Global ids follow
bla_sim.network.population: PN 0..n_pn-1, FSI n_pn..n-1.

Synapses (fitted, synapses_fitted.json): PN->PN and afferent->PN AMPA + NMDA on the PN dendrite
(Feng's pyrD2pyrD kinetics); PN->FSI and afferent->FSI AMPA + NMDA (pyrD2interD); FSI->PN and
FSI->FSI GABA-A on the soma. AMPA and NMDA of one connection share its weight (Feng's code).
Delays: Feng's formula (bla_sim.network.wire), rounded to the 0.1 ms step; GeNN itself delivers a
spike one step after it is emitted, so that step is taken off the dendritic delay.
Gap junctions: Feng's HalfGap, r = 5000 MOhm (g = 0.2 nS), on 8 % of FSI pairs.
"""
import json
import os
import sys

import numpy as np

from .cells import PN_PARAMS, FSI_PARAMS, initial_state, models as cell_models, noise_params
from .cell_check import load_params
from .paths import BUILD_DIR, CONFIG_DIR, SIMPLE_DIR
from .synapses import PRE_INIT, models as syn_models, psm_params, wu_params

sys.path.insert(0, str(SIMPLE_DIR.parent / "simulation"))
from bla_sim.inputs import afferent_connections, build_trains, train_layout  # noqa: E402
from bla_sim.network import PATH_CODE, gap_pairs, place, population, wire  # noqa: E402

DT = 0.1
E_REV = {"AMPA": 0.0, "NMDA": 0.0, "GABA": -75.0}
FIT_KEY = {"PN_PN": "PN_to_PN", "PN_FSI": "PN_to_FSI", "FSI_PN": "FSI_to_PN", "FSI_FSI": "FSI_to_FSI"}

_GAP = {}


def gap_model():
    if not _GAP:
        import pygenn as G
        ro = G.VarAccessMode.READ_ONLY
        _GAP["wu"] = G.create_weight_update_model(
            "gap_junction", params=["g"],
            pre_neuron_var_refs=[("Vpre", "scalar", ro)], post_neuron_var_refs=[("Vpost", "scalar", ro)],
            synapse_dynamics_code="addToPost(g*(Vpre - Vpost));")
    return _GAP["wu"]


def delay_steps(d_ms):
    return np.maximum(0, np.round(np.asarray(d_ms) / DT).astype(int) - 1)


class SimpleNetwork:
    """Draws the network (as bla_sim does) and builds it as one GeNN model."""

    def __init__(self, cfg, n_total, seed, sched, backend="single_threaded_cpu", weight_factor=None,
                 pnpn_ampa=True, fsi_ge0_factor=None):
        self.cfg, self.n, self.seed, self.sched = cfg, n_total, seed, sched
        self.backend = backend
        self.precision = "double" if backend == "single_threaded_cpu" else "float"
        self.types = population(n_total, cfg["network"]["fractions"])
        self.n_pn = int((self.types != "FSI").sum())
        self.pos, self.side_mm = place(n_total, cfg, seed)
        self.conns, self.scales = wire(self.types, self.pos, cfg, seed, cfg["simulation"]["dt_ms"])
        self.gaps = gap_pairs(self.types, cfg, seed)
        windows = [(tr["threat_on_ms"], tr["threat_off_ms"], tr["dose"]) for tr in sched["trials"]]
        self.trains, self.train_rates = build_trains(self.types, cfg, seed, sched["t_end_ms"], windows)
        self.aff = afferent_connections(self.types, cfg, seed)
        self.weight_factor = weight_factor or {}
        self.pnpn_ampa = pnpn_ampa
        tune = CONFIG_DIR / "network_tuning.json"
        self.fsi_ge0_factor = (fsi_ge0_factor if fsi_ge0_factor is not None else
                               json.loads(tune.read_text(encoding="utf-8"))["fsi_ge0_factor"] if tune.exists() else 1.0)

    # -- helpers -----------------------------------------------------------------
    def local(self, gid):
        gid = np.asarray(gid)
        return np.where(gid < self.n_pn, gid, gid - self.n_pn)

    def _add_syn(self, m, name, src, tgt, pathway, rec, pre, post, w, d, target_var, v_name, fits):
        import pygenn as G
        sm = syn_models()
        fit = fits[f"{FIT_KEY[pathway]}|{rec}"]
        order = np.lexsort((post, pre))                     # GeNN keeps rows sorted by (pre, post)
        psm = G.init_postsynaptic(sm["psm_nmda" if rec == "NMDA" else "psm"], psm_params(fit, E_REV[rec]),
                                  {"x": 0.0, "g": 0.0}, var_refs={"V": G.create_var_ref(tgt, v_name)})
        wu = G.init_weight_update(sm["wu"], wu_params(pathway, rec, fit), {"W": 0.0, "delay": 0},
                                  pre_vars=dict(PRE_INIT))
        sg = m.add_synapse_population(name, "SPARSE", src, tgt, wu, psm)
        sg.set_sparse_connections(pre[order], post[order])
        if target_var != "Isyn":
            sg.post_target_var = target_var
        ds = delay_steps(d)[order]
        sg.max_dendritic_delay_timesteps = int(ds.max()) + 1
        self._syn_values[name] = {"W": np.asarray(w, float)[order], "delay": ds}
        return sg

    # -- building ----------------------------------------------------------------
    def build(self, name=None):
        import pygenn as G
        fits = json.loads((CONFIG_DIR / "synapses_fitted.json").read_text(encoding="utf-8"))["fits"]
        pn_p, fsi_p = load_params()
        n_pn, n_fsi = self.n_pn, self.n - self.n_pn
        is_a = self.types[:n_pn] == "PN_A"

        pn_init = initial_state("PN", pn_p["ELd"])
        pn_init.update({k: pn_p[k] for k in PN_PARAMS if k in pn_p and k not in ("gs", "dCa", "Vgate", "tauC")})
        pn_init.update(gs=np.where(is_a, pn_p["gs_A"], 0.0), dCa=pn_p["dCa_A"], Vgate=pn_p["Vgate_A"],
                       tauC=pn_p["tauC_A"], Iamp=0.0, Ton=0.0, Toff=0.0, noise_on=1.0)
        assert set(PN_PARAMS) <= set(pn_init), set(PN_PARAMS) - set(pn_init)
        fsi_init = initial_state("FSI", fsi_p["EL"])
        fsi_init.update({k: fsi_p[k] for k in FSI_PARAMS}, Iamp=0.0, Ton=0.0, Toff=0.0, noise_on=1.0)

        BUILD_DIR.mkdir(parents=True, exist_ok=True)
        self._cwd = os.getcwd()
        os.chdir(BUILD_DIR)
        m = G.GeNNModel(self.precision, name or f"bla_n{self.n}_{self.backend}", backend=self.backend)
        m.dt = DT
        m.seed = 1000 + int(self.seed)                      # noise stream, fixed per seed
        cm = cell_models()
        pn = m.add_neuron_population("PN", n_pn, cm["pn"], noise_params("PN"), pn_init)
        fsi_noise = noise_params("FSI")
        fsi_noise["ge0"] *= self.fsi_ge0_factor            # S-DEV-5: FSI rest rate tuned to rat data (U30)
        fsi = m.add_neuron_population("FSI", n_fsi, cm["fsi"], fsi_noise, fsi_init)
        pn.spike_recording_enabled = fsi.spike_recording_enabled = True

        offs = np.concatenate([[0], np.cumsum([len(t) for t in self.trains])]).astype(int)
        aff = m.add_neuron_population("aff", len(self.trains), "SpikeSourceArray", {},
                                      {"startSpike": offs[:-1], "endSpike": offs[1:]})
        times = np.concatenate(self.trains) if offs[-1] else np.zeros(1)
        aff.extra_global_params["spikeTimes"].set_init_values(times.astype(float))

        self._syn_values = {}
        pops = {"PN": pn, "FSI": fsi}
        c = self.conns
        for path in ("PN_PN", "PN_FSI", "FSI_PN", "FSI_FSI"):
            src, dst = path.split("_")
            sel = c["path"] == PATH_CODE[path]
            pre, post = self.local(c["pre"][sel]), self.local(c["post"][sel])
            w = c["weight"][sel] * self.weight_factor.get(path, 1.0)
            for rec in (("GABA",) if src == "FSI" else ("AMPA", "NMDA")):
                wr = w * (0.0 if (path == "PN_PN" and rec == "AMPA" and not self.pnpn_ampa) else 1.0)
                dend = dst == "PN" and src == "PN"
                self._add_syn(m, f"{path}_{rec}", pops[src], pops[dst], path, rec, pre, post, wr, c["delay"][sel],
                              "IsynD" if dend else "Isyn", "Vd" if dend else "V", fits)

        a = np.array([(tr, g, 1 if k == "FSI" else 0, w, d) for tr, g, k, w, d in self.aff], float)
        for kind, path in (("PN", "PN_PN"), ("FSI", "PN_FSI")):
            sel = a[:, 2] == (1 if kind == "FSI" else 0)
            pre, post = a[sel, 0].astype(int), self.local(a[sel, 1].astype(int))
            for rec in ("AMPA", "NMDA"):
                dend = kind == "PN"
                self._add_syn(m, f"aff_{kind}_{rec}", aff, pops[kind], path, rec, pre, post, a[sel, 3], a[sel, 4],
                              "IsynD" if dend else "Isyn", "Vd" if dend else "V", fits)

        if self.gaps:
            g = 1.0 / self.cfg["gap_junction"]["r_megohm"]            # uS
            ga = self.local(np.array(self.gaps))
            pre = np.concatenate([ga[:, 0], ga[:, 1]])
            post = np.concatenate([ga[:, 1], ga[:, 0]])
            order = np.lexsort((post, pre))
            wu = G.init_weight_update(gap_model(), {"g": g}, pre_var_refs={"Vpre": "V"}, post_var_refs={"Vpost": "V"})
            sg = m.add_synapse_population("gap", "SPARSE", fsi, fsi, wu, G.init_postsynaptic("DeltaCurr"))
            sg.set_sparse_connections(pre[order], post[order])
        m.build()
        self.model, self.pops = m, pops
        return self

    def load(self, chunk_steps):
        self.model.load(num_recording_timesteps=chunk_steps)
        for name, vals in self._syn_values.items():
            sg = self.model.synapse_populations[name]
            for k, v in vals.items():
                sg.vars[k].values = v
                sg.vars[k].push_to_device()

    def close(self):
        self.model.unload()
        os.chdir(self._cwd)

    def coupling_coefficient(self):
        """Steady-state coupling of two isolated FSIs joined by one gap junction."""
        g = 1.0 / self.cfg["gap_junction"]["r_megohm"]
        gL = load_params()[1]["gL"]
        return g / (gL + g)

    def summary(self):
        c = self.conns
        m, per_pn, per_fsi = train_layout(self.types, self.cfg)
        return {"n_total": self.n, "seed": self.seed, "backend": self.backend, "precision": self.precision,
                "counts": {k: int((self.types == k).sum()) for k in ("PN_A", "PN_C", "FSI")},
                "cube_side_mm": self.side_mm, "connections": int(len(c["pre"])), "in_degree": self.scales,
                "gap_pairs": len(self.gaps), "gap_coupling_coefficient": self.coupling_coefficient(),
                "afferents": {"trains": m, "PNs_per_train": per_pn, "FSIs_per_train": per_fsi,
                              "connections": len(self.aff),
                              "train_rate_Hz_mean": float(self.train_rates.mean())},
                "delay_steps": {k: [int(v["delay"].min()), int(v["delay"].max())]
                                for k, v in self._syn_values.items()},
                "weight_factor": self.weight_factor, "pnpn_ampa": self.pnpn_ampa,
                "fsi_ge0_factor": self.fsi_ge0_factor}
