"""Offline runs of the simplified BLA network (spec 14, sections 5 and 6).

Blocks and schedules are the detailed model's (simulation/bla_sim/run.py): C_rest (settle and
rest: gate S3), B (one trial each at x2, x4, x8), C_main (5 trials per dose: gate S4), C_inhoff
(FSI->PN off, 5 trials at x4: gate S5), C_noff and C_nmda (diagnostics). Spikes are saved in the
same format, so bla_sim/metrics.py reads both models.

Usage (from Simulations/BLA/simplified, in with_gpu_env.cmd):
    <venv python> -m bla_simple.run --block C_rest --n 1000 --seed 1 [--backend cuda]
Writes outputs/runs/<block>_n<N>[_<backend>]/seed<seed>/: spikes.npz, run.json (network summary,
schedule, metrics, timing).
"""
import argparse
import copy
import json
import time

import numpy as np

from .network import DT, SimpleNetwork
from .paths import OUTPUT_DIR

from bla_sim.metrics import all_metrics  # noqa: E402  (path set by .network)
from bla_sim.nrn import load_config  # noqa: E402
from bla_sim.run import BLOCKS, schedule  # noqa: E402

CHUNK_MS = 1000.0


def simulate(block, n, seed, backend="single_threaded_cpu", cfg=None, log=print, fsi_ge0_factor=None):
    cfg = copy.deepcopy(cfg or load_config())
    sched = schedule(block, cfg)
    spec = BLOCKS[block]
    wf = {}
    if spec.get("inhibition_off"):
        wf["FSI_PN"] = 0.0
    if spec.get("pnpn_off"):
        wf["PN_PN"] = 0.0
    t0 = time.perf_counter()
    net = SimpleNetwork(cfg, n, seed, sched, backend, weight_factor=wf,
                        pnpn_ampa=not spec.get("pnpn_ampa_off"), fsi_ge0_factor=fsi_ge0_factor).build()
    chunk = int(round(CHUNK_MS / DT))
    net.load(chunk)
    build_s = time.perf_counter() - t0
    s = net.summary()
    log(f"[{block} n={n} seed={seed} {backend}] built in {build_s:.0f} s: {s['connections']} connections, "
        f"{s['afferents']['trains']} afferent trains, {s['gap_pairs']} gap pairs; "
        f"simulating {sched['t_end_ms'] / 1000:g} s")
    m = net.model
    n_steps = int(round(sched["t_end_ms"] / DT))
    assert n_steps % chunk == 0, "schedules end on whole seconds; the recording buffer holds one chunk"
    t_list, g_list = [], []
    t_start = time.perf_counter()
    try:
        for _ in range(n_steps // chunk):
            for _ in range(chunk):
                m.step_time()
            m.pull_recording_buffers_from_device()
            for name, off in (("PN", 0), ("FSI", net.n_pn)):
                t, i = net.pops[name].spike_recording_data[0]
                t_list.append(np.asarray(t))
                g_list.append(np.asarray(i).astype(np.int32) + off)
    finally:
        net.close()
    wall = time.perf_counter() - t_start
    spikes = {"t_ms": np.concatenate(t_list), "gid": np.concatenate(g_list), "types": net.types}
    out = {"block": block, "n": n, "seed": seed, "schedule": sched, "network": s,
           "conditions": {k: v for k, v in spec.items() if k != "trials"},
           "timing": {"build_s": build_s, "simulate_wall_s": wall,
                      "real_time_factor": wall / (sched["t_end_ms"] / 1000.0)},
           "metrics": all_metrics(spikes, sched, seed), "dt_ms": DT}
    return out, spikes


def save(out, spikes, run_dir):
    run_dir.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(run_dir / "spikes.npz", **spikes)
    (run_dir / "run.json").write_text(json.dumps(out, indent=1, default=float), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", choices=[b for b in BLOCKS if b not in ("bench", "demo")], required=True)
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--backend", choices=("single_threaded_cpu", "cuda"), default="single_threaded_cpu")
    ap.add_argument("--fsi-ge0-factor", type=float, default=None,
                    help="tuning scans only: overrides config/network_tuning.json")
    args = ap.parse_args()
    out, spikes = simulate(args.block, args.n, args.seed, args.backend, fsi_ge0_factor=args.fsi_ge0_factor)
    name = f"{args.block}_n{args.n}" + ("" if args.backend == "single_threaded_cpu" else f"_{args.backend}")
    if args.fsi_ge0_factor is not None:
        name += f"_fsige{args.fsi_ge0_factor:g}"
    run_dir = OUTPUT_DIR / "runs" / name / f"seed{args.seed}"
    save(out, spikes, run_dir)
    r = out["metrics"]["rest"]
    print(f"rest: PN-A {r['PN_A']['mean_Hz']:.2f} Hz, PN-C {r['PN_C']['mean_Hz']:.2f} Hz, "
          f"FSI {r['FSI']['mean_Hz']:.1f} Hz; synchrony {out['metrics']['synchrony']['index']}, "
          f"ISI CV {out['metrics']['isi_cv']['mean']}; real-time factor {out['timing']['real_time_factor']:.2f}")
    print(f"-> {run_dir}")


if __name__ == "__main__":
    main()
