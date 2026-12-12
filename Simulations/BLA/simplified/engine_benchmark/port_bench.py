"""Step 0 of option A (2026-12-12): can a 6-compartment Feng-like cell run in GeNN, stably and fast?

Stand-in cell, not Feng's channels: Feng's coarse_d2_p3 geometry (soma 1, dend 2, p_dend 3
compartments; outputs/port_reference/coarse_d2_p3_index.json) with K = 15 Hodgkin-Huxley-style
gates per compartment (about Feng's count: na3 3, nap 1, kdr 1, kap 2, hd 1, cadyn 2, im 1, sAHP 1,
capool 2, plus margin), each with exponential rate functions, and strong conductances
(somatic total ~0.1 S/cm2, Feng's gNa x3 + gsAHP). The numerical scheme is the candidate for the real port:
  - two 0.05 ms sub-steps per 0.1 ms GeNN step;
  - gates: exponential Euler (exact for fixed V);
  - voltage: implicit in each compartment's own conductances (unconditionally stable),
    explicit in the axial coupling (stable below 0.28 ms for this geometry).
Measures: (1) the fixed cost of an empty GeNN step; (2) the real-time factor of 1,000 stand-in
cells (float on CUDA, plus double on CUDA); (3) stability: no NaN/inf and voltages bounded.

Usage (from Simulations/BLA/simplified, in with_gpu_env.cmd):
    <venv python> -m engine_benchmark.port_bench
Writes outputs/engine_benchmark/port_bench.json.
"""
import json
import math
import os
import time

import numpy as np

from bla_simple.paths import BUILD_DIR, OUTPUT_DIR, REFERENCE_DIR

DT = 0.1
SUB = 2
K = 15
rng = np.random.default_rng(12)


def geometry():
    g = json.loads((REFERENCE_DIR / "port_reference" / "coarse_d2_p3_index.json").read_text())["geometry"]
    comps = []
    for name in ("soma", "dend", "p_dend"):
        s = g[name]
        L, r = s["L_um"] * 1e-4 / s["nseg"], s["diam_um"] * 1e-4 / 2
        for i in range(s["nseg"]):
            area = 2 * math.pi * r * L                                      # cm2
            comps.append({"name": f"{name}{i}", "area": area, "C": s["cm"] * area * 1e3,   # nF
                          "L": L, "r": r, "Ra": s["Ra"]})
    def gax(a, b):
        ra = lambda c: c["Ra"] * (c["L"] / 2) / (math.pi * c["r"] ** 2)
        return 1e6 / (ra(a) + ra(b))                                           # uS
    idx = {c["name"]: i for i, c in enumerate(comps)}
    pairs = [("soma0", "dend0"), ("soma0", "p_dend0"), ("dend0", "dend1"),
             ("p_dend0", "p_dend1"), ("p_dend1", "p_dend2")]
    return comps, [(idx[a], idx[b], gax(comps[idx[a]], comps[idx[b]])) for a, b in pairs]


def neuron_code(comps, links):
    n = len(comps)
    lines = ["const scalar dts = dt / %d.0;" % SUB, "for (int sub = 0; sub < %d; sub++) {" % SUB]
    for c in range(n):                                       # explicit axial currents from old voltages
        terms = [f"{g:.6g}*(V{b if a == c else a} - V{c})" for a, b, g in links if c in (a, b)]
        lines.append(f"  const scalar Iax{c} = {' + '.join(terms)};")
    for c, comp in enumerate(comps):
        gsum, gE = [], []
        dens_total = 0.10 if c == 0 else 0.02                # S/cm2: soma strong (Na x3 + sAHP), dendrites weaker
        for k in range(K):
            vh, s1, s2 = rng.uniform(-65, -30), rng.uniform(6, 20), rng.uniform(6, 20)
            A, B = rng.uniform(0.05, 1.0), rng.uniform(0.05, 1.0)
            x = f"x{c}_{k}"
            lines.append(f"  {{ const scalar a = {A:.4g}*exp((V{c} - ({vh:.4g}))/{s1:.4g});"
                         f" const scalar b = {B:.4g}*exp(-(V{c} - ({vh:.4g}))/{s2:.4g});"
                         f" const scalar tau = 1.0/(a + b + 1e-9); const scalar inf = a*tau;"
                         f" {x} = inf + ({x} - inf)*exp(-dts/tau); }}")
            if k % 2 == 0:                                   # half the gates gate a conductance
                gbar = dens_total / (K // 2 + 1) * comp["area"] * 1e6          # uS
                E = 50.0 if k % 4 == 0 else -80.0
                gsum.append(f"{gbar:.6g}*{x}")
                gE.append(f"{gbar * E:.6g}*{x}")
        gL = 3e-5 * comp["area"] * 1e6
        Cdt = f"({comp['C']:.6g}/dts)"
        inj = " + Iinj" if c == 0 else ""
        lines.append(f"  const scalar gs{c} = {gL:.6g} + {' + '.join(gsum)};")
        lines.append(f"  const scalar ge{c} = {gL * -70.0:.6g} + {' + '.join(gE)};")
        lines.append(f"  const scalar Vn{c} = ({Cdt}*V{c} + ge{c} + Iax{c}{inj})/({Cdt} + gs{c});")
    for c in range(n):
        lines.append(f"  V{c} = Vn{c};")
    lines.append("}")
    return "\n".join(lines), n


def build(backend, precision, n_cells, kind):
    import pygenn as G
    m = G.GeNNModel(precision, f"portbench_{kind}_{backend}_{precision}_{n_cells}", backend=backend)
    m.dt = DT
    if kind == "empty":
        model = G.create_neuron_model("empty_nm", vars=[("V0", "scalar")], sim_code="", threshold_condition_code="false")
        pop = m.add_neuron_population("p", n_cells, model, {}, {"V0": 0.0})
        n_comp = 0
    else:
        comps, links = geometry()
        code, n_comp = neuron_code(comps, links)
        vars_ = [(f"V{c}", "scalar") for c in range(n_comp)] + \
                [(f"x{c}_{k}", "scalar") for c in range(n_comp) for k in range(K)] + \
                [("Iinj", "scalar", G.VarAccess.READ_ONLY), ("above", "scalar")]
        model = G.create_neuron_model("port_standin", vars=vars_, sim_code=code,
                                      threshold_condition_code="V0 > 0.0 && above < 0.5",
                                      reset_code="above = 1.0;")
        init = {f"V{c}": -70.0 for c in range(n_comp)}
        init.update({f"x{c}_{k}": 0.1 for c in range(n_comp) for k in range(K)})
        init.update(Iinj=np.linspace(0.0, 1.5, n_cells), above=0.0)
        pop = m.add_neuron_population("p", n_cells, model, {}, init)
        pop.spike_recording_enabled = True
    m.build()
    return m, pop, n_comp


def run(backend, precision, n_cells, kind, sim_ms):
    m, pop, n_comp = build(backend, precision, n_cells, kind)
    steps = int(round(sim_ms / DT))
    m.load(num_recording_timesteps=steps if kind != "empty" else None)
    for _ in range(200):                                     # warm-up
        m.step_time()
    t0 = time.perf_counter()
    for _ in range(steps - 200):
        m.step_time()
    if backend == "cuda":
        pop.vars["V0"].pull_from_device()                    # forces the queue to finish
    wall = time.perf_counter() - t0
    out = {"backend": backend, "precision": precision, "n": n_cells, "kind": kind, "sim_ms": sim_ms,
           "us_per_step": 1e6 * wall / (steps - 200), "real_time_factor": wall / ((steps - 200) * DT / 1000)}
    if kind != "empty":
        vs = []
        for c in range(n_comp):
            pop.vars[f"V{c}"].pull_from_device()
            vs.append(pop.vars[f"V{c}"].values.copy())
        v = np.concatenate(vs)
        out.update(finite=bool(np.all(np.isfinite(v))), v_min=float(np.nanmin(v)), v_max=float(np.nanmax(v)))
    m.unload()
    return out


def main():
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    cwd = os.getcwd()
    os.chdir(BUILD_DIR)
    results = []
    try:
        for args in (("cuda", "float", 1000, "empty", 5000.0),
                     ("cuda", "float", 1000, "standin", 5000.0),
                     ("cuda", "double", 1000, "standin", 2000.0),
                     ("single_threaded_cpu", "double", 1000, "standin", 200.0)):
            r = run(*args)
            results.append(r)
            print(json.dumps(r))
    finally:
        os.chdir(cwd)
    note = "Run while 4 NEURON processes occupied the CPU (overnight 2026-12-12); GPU timings may be slightly pessimistic."
    out = {"date": time.strftime("%Y-%m-%d %H:%M"), "K_gates_per_compartment": K, "substeps": SUB, "dt_ms": DT,
           "note": note, "results": results}
    d = OUTPUT_DIR / "engine_benchmark"
    d.mkdir(parents=True, exist_ok=True)
    (d / "port_bench.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
