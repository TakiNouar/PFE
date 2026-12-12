"""Reference traces for porting Feng's 6-segment cell (coarse_d2_p3) to GeNN (option A, 2026-12-12).

For PN-A and PN-C, without noise, runs the Block A protocols (passive -0.05 nA; 1 s steps
0.1/0.4/1.0/1.5 nA; 4 s steps 0.4/1.0 nA) and records every 0.1 ms:
  - membrane voltage in every segment;
  - every channel state and the calcium concentration (casi) in every segment;
  - the somatic ionic currents (ina, ik, ica, i_leak).
A GeNN port must reproduce these traces state by state, so a mismatch shows which channel drifts.

Usage (from Simulations/BLA/simulation, system Python with NEURON):
    python -m bla_sim.port_reference
Writes outputs/port_reference/coarse_d2_p3_traces.npz (keys "kind|protocol|seg|var", float32)
and coarse_d2_p3_index.json (protocols, segments, variables, cell geometry).
"""
import json
import time

import numpy as np

from . import cells as C
from .nrn import OUTPUT_DIR, load_config, setup
from .provenance import run_metadata

LEVEL = "coarse_d2_p3"
REC_DT = 0.1                                       # ms, the GeNN time step
SETTLE, AFTER = 1000.0, 500.0
PROTOCOLS = [("passive", -0.05, 1000.0)] + [(f"step{a}", a, 1000.0) for a in (0.1, 0.4, 1.0, 1.5)] \
    + [(f"long{a}", a, 4000.0) for a in (0.4, 1.0)]
# mechanism -> state / range variables to record (from the .mod STATE blocks)
STATES = {"na3": ("m", "h", "s"), "nap": ("m",), "kdr": ("n",), "kap": ("n", "l"), "hd": ("l",),
          "cadyn": ("u", "z"), "capool": ("xx",), "sAHP": ("c",), "im": ("n",)}


def segments(cell):
    for name in ("soma", "dend", "p_dend"):
        sec = getattr(cell, name, None)
        if sec is not None:
            for i, seg in enumerate(sec):
                yield f"{name}{i}", seg


def record(h, cell):
    recs = {}
    for sname, seg in segments(cell):
        recs[(sname, "v")] = h.Vector().record(seg._ref_v, REC_DT)
        if hasattr(seg, "casi"):
            recs[(sname, "casi")] = h.Vector().record(seg._ref_casi, REC_DT)
        for mech, names in STATES.items():
            if not hasattr(seg, mech):
                continue
            for v in names:
                ref = getattr(getattr(seg, mech), f"_ref_{v}", None)
                if ref is not None:
                    recs[(sname, f"{mech}.{v}")] = h.Vector().record(ref, REC_DT)
    soma = cell.soma(0.5)
    for ion in ("ina", "ik", "ica"):
        recs[("soma0", ion)] = h.Vector().record(getattr(soma, f"_ref_{ion}"), REC_DT)
    if hasattr(soma, "leak"):
        recs[("soma0", "i_leak")] = h.Vector().record(soma.leak._ref_il, REC_DT)
    return recs


def geometry(cell):
    out = {}
    for name in ("soma", "dend", "p_dend"):
        sec = getattr(cell, name, None)
        if sec is not None:
            out[name] = {"L_um": sec.L, "diam_um": sec.diam, "nseg": sec.nseg, "Ra": sec.Ra, "cm": sec.cm}
    return out


def main():
    cfg = load_config()
    h = setup(cfg)
    meta = run_metadata(h)
    reduced = C.load_reduced_params()
    d = OUTPUT_DIR / "port_reference"
    d.mkdir(parents=True, exist_ok=True)
    arrays, index = {}, {"meta": meta, "level": LEVEL, "rec_dt_ms": REC_DT, "nrn_dt_ms": h.dt,
                         "settle_ms": SETTLE, "protocols": [], "variables": {}}
    for kind in ("PN_A", "PN_C"):
        for pname, amp, dur in PROTOCOLS:
            t0 = time.perf_counter()
            cell = C.make_cell(h, kind, LEVEL, reduced)
            index.setdefault("geometry", geometry(cell))
            stim = h.IClamp(cell.soma(0.5))
            setattr(stim, "del", SETTLE)
            stim.dur, stim.amp = dur, amp
            recs = record(h, cell)
            nc, spikes = C.spike_detector(h, cell)
            h.finitialize(h.v_init)
            h.continuerun(SETTLE + dur + AFTER)
            for (sname, var), vec in recs.items():
                arrays[f"{kind}|{pname}|{sname}|{var}"] = np.asarray(vec, np.float32)
            arrays[f"{kind}|{pname}|spikes"] = np.asarray(spikes, np.float64)
            index["variables"].setdefault(kind, sorted({f"{s}|{v}" for s, v in recs}))
            index["protocols"].append({"kind": kind, "name": pname, "amp_nA": amp, "dur_ms": dur,
                                       "spikes": len(spikes), "wall_s": round(time.perf_counter() - t0, 1)})
            print(f"{kind} {pname}: {len(spikes)} spikes, {len(recs)} traces")
            del cell, stim, recs, nc, spikes
    np.savez_compressed(d / f"{LEVEL}_traces.npz", **arrays)
    (d / f"{LEVEL}_index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print(f"wrote {d}")


if __name__ == "__main__":
    main()
