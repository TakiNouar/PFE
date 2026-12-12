# Linux, GPU simulators, mod-file import and GeNN speed levers — findings

**Date:** 2026-12-11. Read-only research; builds on `findings.md` in this folder and repeats nothing from it unless new evidence changes it.
**Labels:** **VERIFIED** = read in the primary source (docs page, repo file, release notes, paper full text); **ABSTRACT** = abstract/metadata only; **ANECDOTAL** = issue or forum post (posts by maintainers in the official tracker are marked so); **ESTIMATE** = reasoning from cited numbers; **UNVERIFIED** = could not confirm.
**Local check:** the NEURON 9.0.2 install (`C:/nrn/lib/python/neuron/`) has **no `nmodl` Python module**; its `neuroml/` folder is a NeuroML-v1 importer into NEURON. VERIFIED (local listing).

## Second check (main session, 2026-12-11)
- The ~35 µs fixed cost per step is our own measurement (`Simulations/BLA/reports/06_engine_benchmark_oct2026.md`, line 52: flat ~0.35× real time up to 20,000 neurons). Its *cause* was our interpretation ("launching the GPU work from Python"); this report suggests it is mostly kernel launches plus Windows launch latency. Not yet profiled.
- The simplified network already uses float on the GPU and double on the CPU (`bla_simple/network.py` line 63).
- Installed PyGeNN is 5.4.0; the latest release is 5.5.0 (2026-10-06).

---

## Bottom line
- **Offline validation runs: stay on Windows with GeNN 5 and use batching.** `batch_size` runs many copies of the model in one kernel; the docs say small models "may not fully occupy the device, so running multiple copies at once can help." This spreads the ~35 µs fixed cost per step over N runs. Parameters and sparse connectivity are shared across batches, so per-run differences must live in per-neuron variables.
- **Live mode: GeNN on the RTX 3060, float, two 0.05 ms sub-steps inside `sim_code` per 0.1 ms GeNN step.** That halves kernel launches per 10 ms window (200 → 100). Record spikes in GeNN's GPU buffer and pull once per 10 ms. An LLM call will take far longer than 10 ms, so live mode will run in lockstep (the brain pauses while the LLM answers); "real time" effectively means "faster than the LLM", which relaxes the speed target (ESTIMATE).
- **WSL2 will not remove the ~35 µs per-step cost and may make it worse.** NVIDIA's WSL2 blog names our exact case as WSL2's weakness ("many extremely small sequential submissions"); total launch + synchronisation overhead in WSL2 is still higher than native Windows. Launch latency matters on Windows because its latency threshold is "an order of magnitude" larger than on native Linux. Only **native Linux (dual boot)** would cut the fixed cost; by how much is unmeasured (ESTIMATE; needs a benchmark).
- **WSL2 is worth it only as a toolbox, not as the runtime.** It unlocks the NMODL Python parser (standalone `nmodl` wheels are Linux/macOS only; NEURON 9 on Windows lacks it), JAX GPU (Jaxley, braincell), Brian2CUDA, and Arbor/CoreNEURON GPU builds. None beats a custom GeNN model for 1,000 six-compartment cells stepped from Python.
- **No existing pipeline turns Feng's .mod files into GeNN code.** GeNN 5 dropped GeNN 4's SpineML front end; NeuroML conversion of .mod channels is manual (official NeuroML docs); DendroTweaks converts simple .mod channels to Python/Jaxley classes. The realistic route is a small generator (NMODL AST in WSL2 or DendroTweaks' parser → GeNNCode), or hand-writing ~9 short channel ODEs and validating each against NEURON.
- **No GPU multi-compartment simulator meets all our needs** (.mod import, gap junctions, per-connection delays, Feng's net_send/net_move synapse, Python step loop): Arbor has no net_send and errors on WATCH, no VERBATIM/pointers; Jaxley has no synaptic delays (maintainer, 2025); EDEN is CPU-only and NeuroML-only; NEST GPU is point neurons only; CARLsim compartments are Izhikevich only; Brian2CUDA multi-compartment is "preliminary" with no Python loop in standalone mode; CoreNEURON GPU needs a Linux source build and is weak for small networks and gap junctions.
- **Recommended order:** (1) measure where the 35 µs goes (empty-model `step_time` loop, Nsight Systems, HAGS on/off); (2) float + sub-stepping; (3) batching for offline sweeps; (4) dual-boot Linux on the desktop only if (1) shows launch latency dominates and live mode is too slow; (5) cloud GPU only for big offline sweeps.
- **Billeh et al. 2020 (mouse V1) is the field's reference workflow:** the same network built twice, biophysical and point, in BMTK with identical connectivity, both validated against data — the same shape as this project's "detailed reference + fast model + validation" plan.

---

## Q1. Linux on these machines

### 1.1 WSL2 + CUDA: official facts
NVIDIA *CUDA on WSL User Guide* v13.5 (updated 2026-12-03), https://docs.nvidia.com/cuda/wsl-user-guide/index.html. VERIFIED.
- GeForce/RTX in WDDM mode supported (not data-center GPUs, not RTX in TCC mode). CUDA 13.x supports Turing and later: GTX 1650 Ti (CC 7.5) and RTX 3060 (CC 8.6) qualify.
- Install only the Windows driver: "you must not install any NVIDIA Linux GPU driver within WSL" (it would overwrite the mapped `libcuda.so`).
- From CUDA 13.4, use the normal Linux toolkit packages (`sudo apt install cuda-toolkit`); the WSL-Ubuntu repo is deprecated.
- Limitations: no full Unified/managed memory (may be slower, heavy host memory); no concurrent CPU/GPU access; limited pinned memory; partial NVML (no GPU utilisation query); no OpenGL–CUDA interop.
- Docker: latest NVIDIA Container Toolkit; `--gpus all` only.
- No direct performance comparison with native Linux in the guide.

Microsoft Learn, *Enable NVIDIA CUDA on WSL 2* (updated 2025-09-18), https://learn.microsoft.com/en-us/windows/ai/directml/gpu-cuda-in-wsl. VERIFIED. Windows 11 or Windows 10 21H2, WSL kernel ≥ 5.10.43.3; Docker and the Container Toolkit supported "as in a native Linux environment."

### 1.2 WSL2 vs native: performance numbers
NVIDIA Technical Blog, Boissel & Sundaram, 2021-08-10, https://developer.nvidia.com/blog/leveling-up-cuda-performance-on-wsl2-with-new-enhancements. VERIFIED.
- Blender Cycles (long kernels): "within 1%" of native Linux.
- Rodinia Myocyte: early WSL2 "up to 10 times slower" than native Linux; Myocyte = "many extremely small sequential submissions" (GeNN's per-step pattern).
- GenomeWorks (short kernels): "equal to or more than 90% of the native speed."
- Launch latency is "one of the leading causes of performance disparities" between native Linux and WSL2; on Windows "the threshold at which latency affects performance was an order of magnitude" larger than on native Linux. With the new driver, WSL2 launch latency is "comparable to native Windows", but total launch + sync overhead is still higher (VMBUS).
- Advice: keep the GPU busy, use streams and graphs; hardware-accelerated GPU scheduling (HAGS) "strongly recommend[ed]".

Earlier blog, 2020-09-02, https://developer.nvidia.com/blog/preview-for-cuda-on-wsl-updated-for-performance. VERIFIED: WSL2 "particularly lacking on small workloads without batching".

**ESTIMATE:** figures are from 2021; no newer controlled study found. For GeNN at 1,000 cells, WSL2 is expected to be no faster than native Windows per step, likely slower; native Linux expected faster, gain unknown. Free test: HAGS on/off on native Windows (a Windows setting the user toggles).

### 1.3 Docker with GPU on WSL2
NVIDIA: latest Container Toolkit, `--gpus all` only (VERIFIED). GeNN ships a `Dockerfile` with base `nvidia/cuda:11.5.0-devel-ubuntu20.04` (VERIFIED, https://github.com/genn-team/genn/blob/5.5.0/Dockerfile); dated, needs a newer `BASE` for CUDA 13. Docker adds nothing over plain WSL2 for one user (ESTIMATE).

### 1.4 Dual boot and cloud
- Dual boot: the only option that removes the Windows/WDDM launch-latency penalty (ESTIMATE from 1.2). Costs: setup, a second environment, possible driver issues on the hybrid-graphics laptop (UNVERIFIED). Best limited to the desktop RTX 3060.
- Cloud GPU: throughput for large offline sweeps, not capability (the model fits both local GPUs) (ESTIMATE). Prices not checked (UNVERIFIED).

### 1.5 What becomes available only on Linux or WSL2
PyPI metadata read 2026-12-11 via `pypi.org/pypi/<pkg>/json`; VERIFIED.

| Tool | Windows native? | What it needs | Evidence |
|---|---|---|---|
| Brian2CUDA 1.0b1 (2025-12-05) | No: "Linux operating system (support for Windows is planned)" ([install](https://brian2cuda.readthedocs.io/en/latest/introduction/install.html)) | WSL2 + CUDA toolkit; worked for one user, another needed version pinning (ANECDOTAL, `findings.md`) | VERIFIED |
| CoreNEURON GPU | No: Windows wheel "built with CoreNEURON off"; last GPU wheel `neuron-gpu` 8.2.2 (2022-12-15) | Linux source build with NVIDIA HPC SDK; set `-DCMAKE_CUDA_ARCHITECTURES` (default 70/80; ours 75/86) ([install](https://www.neuronsimulator.org/en/latest/coreneuron/installation.html)) | VERIFIED; HPC SDK under WSL2 UNVERIFIED |
| Arbor 0.12.2 (2026-05-19) | No: wheels x86-64 Linux and macOS; "simplest way is to use WSL" | GPU: source build `CMAKE_ARGS="-DARB_GPU=cuda" pip install ./arbor` ([install](https://docs.arbor-sim.org/en/latest/install/python.html)) | VERIFIED |
| JAX GPU (Jaxley 0.14.1, 2026-11-12; braincell 0.2.0, 2026-10-25) | No | WSL2 or Linux | VERIFIED |
| NEST GPU | OS not stated; point neurons only | CMake build | VERIFIED (models page) |
| NMODL standalone (`nmodl` 0.5, 2023-01-24) | No: manylinux and macOS wheels only; repo archived 2025-03-25, merged into NEURON | Linux or WSL2 | VERIFIED |
| EDEN 0.2.3 (2023-11-28) | **Yes**: `win_amd64` wheel | none; CPU only | VERIFIED |

---

## Q2. GPU simulators for multi-compartment HH cells with custom channels
Needs: Feng's 6-compartment cell × 1,000, gap junctions, event synapses with per-connection delays, a Python step loop.

**CoreNEURON GPU.** .mod import with rules (THREADSAFE, no written GLOBALs, Random123 only; `findings.md`). Gap junctions yes, but a CPU-GPU copy every step (Kumbhar 2019). Python stepping through NEURON, but "If you enable GPU execution you must launch your simulation using the special binary" (NEURON CoreNEURON docs, search snippet; UNVERIFIED for 9.x). Linux only. NetPyNE exposes it via `cfg.coreneuron`, `cfg.gpu` (VERIFIED, [simConfig.py](https://github.com/suny-downstate-medical-center/netpyne/blob/development/netpyne/specs/simConfig.py), "alpha version"). No published figure at ~1,000 cells; weak case per Kumbhar 2019. **Poor fit.**

**Arbor.** NMODL limits: no VERBATIM, TABLE, derivimplicit, loops, arrays or pointers (VERIFIED, [nmodl page](https://docs.arbor-sim.org/en/latest/fileformat/nmodl.html)). modcc has no `net_send`/`net_move` token and errors on WATCH ("WATCH statements are not supported in modcc.", [parser.cpp](https://github.com/arbor-sim/arbor/blob/master/modcc/parser.cpp)) — VERIFIED; so Feng's pulse synapses would be rewritten (ESTIMATE). Gap junctions yes, with `v_peer` (VERIFIED). Noise: WHITE_NOISE with `METHOD stochastic` replaces Gfluct's VERBATIM RNG (VERIFIED). `simulation.run(tfinal, dt)` runs "from the current simulation time to tfinal" (VERIFIED; repeated calls an inference); changing inputs between runs not documented (UNVERIFIED). WSL2/Linux; GPU via source build. Speed at ~1,000 small cells UNVERIFIED. **Possible but a heavy rewrite; no advantage over GeNN for live mode.**

**Jaxley.** .mod import via DendroTweaks ("This tool is available in the `DendroTweaks` toolbox", [how-to](https://jaxley.readthedocs.io/en/beta/how_to_guide/import_channels_from_neuron.html), VERIFIED). Maintainer, May 2025: "delays are not supported yet" ([issue #618](https://github.com/jaxleyverse/jaxley/issues/618), ANECDOTAL, still open). A third-party NeuroML→Jaxley translator is reported in [issue #810](https://github.com/jaxleyverse/jaxley/issues/810) (2026, ANECDOTAL; notes no conditional state-reset hook). WSL2 GPU only. **Offline fitting tool only.**

**braincell (JAX).** Multi-compartment cells, ion-channel library, NeuroML2 morphology reader (VERIFIED, [PyPI](https://pypi.org/project/braincell/)). .mod import, delays, gap junctions not found (UNVERIFIED). Same JAX/WSL2 constraint.

**EDEN (NeuroML).** Panagiotou S, Sidiropoulos H, Soudris D, Negrello M, Strydis C. *Front Neuroinform* 16:724336 (2022). DOI [10.3389/fninf.2022.724336](https://doi.org/10.3389/fninf.2022.724336); [arXiv 2106.06752](https://arxiv.org/abs/2106.06752). VERIFIED (full text via ar5iv; author list UNVERIFIED). CPU only (GPU future work). Gap junctions yes. NeuroML v2 + custom LEMS, no .mod import. "2∼28×" per thread and "9∼146×" on all cores of an i7-8700 vs NEURON 7.7; e.g. GCL (728 neurons, 6,824 compartments, 1 s): NEURON 83.7 s, EDEN 3.1 s on 6 cores (~3× slower than real time). `win_amd64` wheel; paper reports Ubuntu only. Python step loop UNVERIFIED. **A possible CPU reference engine; Feng's channels would be hand-written in NeuroML.**

**NEST GPU.** Point neurons only: aeif, iaf, Izhikevich, parrot (VERIFIED, [models list](https://nest-gpu.readthedocs.io/en/latest/models/index.html)). Not usable.

**Brian2 SpatialNeuron + Brian2CUDA.** Multi-compartment support "preliminary, though, and using Brian2CUDA might not give any performance benefits" (Alevi, Stimberg, Sprekeler, Obermayer, Augustin 2022, *Front Neuroinform* 16:883700, DOI [10.3389/fninf.2022.883700](https://doi.org/10.3389/fninf.2022.883700); Europe PMC PMC9660315). Brian2GeNN has no multi-compartment support (same paper). Standalone mode "only works for a fixed number of `run` statements, not with loops", no Python network operations ([Brian docs](https://brian2.readthedocs.io/en/stable/user/computation.html)). All VERIFIED. **No.**

**GeNN 5 custom models (current engine).** Latest 5.5.0 (2026-10-06): Toeplitz fixes, spike-count reset from a custom update; 5.4.0 (2026-01-20): HIP and CUDA 13 fixes ([releases](https://github.com/genn-team/genn/releases)). No .mod import: GeNN 4.9.0 had `src/spineml`, 5.5.0 `src/` has only `genn` (VERIFIED, repo trees). GeNNCode: no user functions, typedefs, structs or `&`; `for` loops appear in doc examples ([custom models](https://genn-team.github.io/genn/documentation/5/custom_models.html), VERIFIED); local arrays UNVERIFIED, so unrolled code for 6 compartments. Gap junctions not documented, but `synapse_dynamics_code` + `pre_neuron_var_refs` + `addToPost`/`addToPre` exist; docs warn time-driven synapse dynamics are "typically computationally very costly" (VERIFIED; negligible for ~100 FSIs, ESTIMATE — and already implemented this way in `bla_simple/network.py`). Per-synapse dendritic delay via `addToPostDelay(inc, delay)` (VERIFIED, already used). `gennrand_normal()` for OU noise (VERIFIED). Native Windows works today. **Best fit.**

**CARLsim 6.** Multi-compartment Izhikevich only (CARLsim 6.1.0 docs, https://uci-carl.github.io/CARLsim6/ch3_neurons_synapses_groups.html; search-snippet level, UNVERIFIED); Windows support restored (snippet, UNVERIFIED). No HH channels: not usable.

**Newer GPU multi-compartment tools (2022–2026).** SimHH: Engelen, Betting, Strydis, *IEEE Access* 13:46865–46880 (2025), DOI [10.1109/ACCESS.2025.3550444](https://doi.org/10.1109/ACCESS.2025.3550444), ABSTRACT — multi-GPU extended-HH networks with gap junctions (inferior olive style), ~7× vs NEST on 32 nodes; not a general .mod engine. NeuroGPU (Ben-Shalom et al., *J Neurosci Methods* 366:109400, 2022, DOI [10.1016/j.jneumeth.2021.109400](https://doi.org/10.1016/j.jneumeth.2021.109400)): 10–200× vs single-core NEURON (snippet, UNVERIFIED). DeepDendrite (`findings.md`): single large cells. None targets 1,000 small cells stepped from Python.

---

## Q3. Getting Feng's .mod files into a GPU engine
- **NMODL framework.** Repo archived 2025-03-25: "NMODL has been fully integrated into the NEURON repository" ([BlueBrain/nmodl](https://github.com/BlueBrain/nmodl)). Backends C++ and OpenACC (README also names OpenMP). Python API: `NmodlDriver().parse_string`, AST visitors, `to_nmodl`/`to_json`, SymPy solver (`--analytic`, `--cse`, `--pade`). "Flexibility to implement new simulator backends" is a stated goal; no third-party backend exists. VERIFIED. A Python visitor printing GeNNCode is feasible (ESTIMATE); needs Linux/WSL2 for `nmodl` 0.5, or NEURON 9 on Linux (a user reports `neuron.nmodl`, [nrn issue #3432](https://github.com/neuronsimulator/nrn/issues/3432), ANECDOTAL).
- **NeuroML.** Channel conversion is manual; the docs advise checking with `pynml-modchananalysis` against `pynml-channelanalysis`; only morphology export is automatic (`export_to_neuroml2`) (VERIFIED, [NeuroML docs](https://docs.neuroml.org/Userdocs/ConvertingModels.html)). pyNeuroML README lists .mod→NeuroML "best guess" as a todo (snippet, UNVERIFIED). GeNN is not among the NeuroML-supporting tools listed (VERIFIED). pyNeuroML 1.3.25 (2026-11-13) current.
- **DendroTweaks.** Makarov R, Chavlis S, Poirazi P. *eLife* 2025, DOI [10.7554/eLife.103324](https://doi.org/10.7554/eLife.103324) (ABSTRACT). PyParsing .mod parser, AST, Jinja templates to Python or Jaxley classes (VERIFIED, [tutorial](https://dendrotweaks.readthedocs.io/en/latest/tutorials/tutorial_mod.html)). Unsupported: KINETIC, VERBATIM, TABLE, INDEPENDENT, `FROM TO WITH`, LOCAL outside blocks; one USEION per NEURON block. ESTIMATE: a GeNN template could reuse it for na3, kdr, kap, hd, nap, im; `cadyn`/`capool`/`sahp` may break the one-USEION rule; Feng's synapses (NET_RECEIVE, net_send/net_move) and Gfluct (VERBATIM) would be hand-written.
- **Brian2 NMODL importer:** none found; brian2tools only exports to NeuroML (UNVERIFIED that none exists).
- **Practical path (ESTIMATE):** hand-write or semi-generate the ~9 channel ODEs once (short HH rate functions) and validate each against NEURON with voltage-clamp traces, as the NeuroML docs recommend. A full transpiler is more work than the channels at this scale.

---

## Q4. Speed levers inside GeNN 5
- **What a step does.** PyGeNN `step_time()` checks `_loaded` and calls the runtime (VERIFIED, [genn_model.py 5.5.0](https://github.com/genn-team/genn/blob/5.5.0/pygenn/genn_model.py)). C++ `Runtime::stepTime` calls the generated step function, advances delay-queue pointers, increments the timestep (VERIFIED, [runtime.cc 5.5.0](https://github.com/genn-team/genn/blob/5.5.0/src/genn/genn/runtime/runtime.cc)). On CUDA the loop "launches kernels asynchronously and does not synchronise" (VERIFIED, [simulating networks](https://genn-team.github.io/genn/documentation/5/simulating_networks.html)). ESTIMATE: Python overhead ~1 µs; the ~35 µs is mostly several tiny kernels per step plus Windows launch latency, unless something syncs each step (per-step pulls, `timing_enabled` — which "adds synchronization overhead" — or reading `current_values`).
- **No multi-step call in PyGeNN** (VERIFIED, source).
- **CUDA graphs:** [issue #322](https://github.com/genn-team/genn/issues/322) open; maintainer's test on a Titan RTX gave 2.45 → 2.38 s and 0.63 → 0.60 s, "best case … about a 7us improvement per timestep" (ANECDOTAL, maintainer). Not available in GeNN.
- **"Minimum-delay" step batching:** [issue #276](https://github.com/genn-team/genn/issues/276) (neuron kernels for the minimum delay before delivering events), labelled `wontfix`. Our minimum delay is 0.8 ms, so valid in principle but would need our own code (ESTIMATE).
- **Sub-stepping inside `sim_code`:** loops appear in the docs, or unroll. GeNN dt 0.1 ms with 2 × 0.05 ms internal steps halves launches; spike times quantised to ≤ 0.1 ms against 0.8–1.7 ms delays; one spike per 0.1 ms maximum per neuron, fine for ~35 Hz FSIs (ESTIMATE). Validate against the 0.05 ms reference.
- **Batching:** `model.batch_size = N`; "Parameters and sparse connectivity are shared across all batches" (VERIFIED, [building networks](https://genn-team.github.io/genn/documentation/5/building_networks.html)). [Issue #463](https://github.com/genn-team/genn/issues/463) (maintainer): duplicated variables are "initialised once and the same value is copied across all batches" (ANECDOTAL). ESTIMATE: push per-batch values from the host after `load()`.
- **Procedural connectivity:** "requires very little memory" (VERIFIED); no speed gain at 84,000 synapses (ESTIMATE). SPARSE is "the most efficient choice for very sparse unstructured connectivity" (VERIFIED).
- **Float vs double:** GeForce FP64 throughput ~1/64 of FP32 on Ampere GA10x (Tom's Hardware, secondary); CUDA guide Table 33 lists 32:1 and 64:1 for consumer parts, column mapping unreadable (UNVERIFIED). ESTIMATE: an exp-heavy HH cell in double could be many times slower than in float; use `GeNNModel("float", …)` on the GPU and check agreement with NEURON.
- **Single-threaded CPU vs CUDA at 1,000 cells (ESTIMATE):** NEURON 25 µs per cell-step → ~500× slower than real time; hand-written C ~1–3 µs per cell-step → ~20–60× slower than real time. CPU for debugging, not live mode.
- **Zero-copy memory:** "can improve performance if data is frequently copied" (VERIFIED); candidate for the 10 ms live-mode exchange.
- **Live-mode step budget (ESTIMATE):** at dt 0.05 ms, 200 launches per 10 ms ≈ 7 ms fixed cost; at dt 0.1 ms with 2 sub-steps, 100 launches ≈ 3.5 ms, leaving ~6.5 ms per 10 ms for compute. Spike recording with `num_recording_timesteps=100` and one `pull_recording_buffers_from_device()` per window.

---

## Q5. Workflows used by others
- **BMTK / Billeh et al. 2020.** Billeh YN et al., "Systematic Integration of Structural and Functional Data into Multi-scale Models of Mouse Primary Visual Cortex", *Neuron* 106:388–403 (2020), DOI [10.1016/j.neuron.2020.01.040](https://doi.org/10.1016/j.neuron.2020.01.040). ABSTRACT (page numbers UNVERIFIED). Built "at two levels of granularity, using either biophysically detailed or point neurons", with "identical network connectivity"; compared with each other and with recordings; performed "similarly at the level of firing rate distributions". The closest published analogue of our plan.
- **BMTK 1.2.0 engines:** BioNet (biophysical), PointNet (point), FilterNet, PopNet, DPointNet (GLIF3 only, TensorFlow, optional GPU; "a workflow demonstration", no speed claims) (VERIFIED, [docs](https://alleninstitute.github.io/bmtk/), [DPointNet](https://alleninstitute.github.io/bmtk/dpointnet_guide.html)). No GPU option for biophysical cells found.
- **NetPyNE 1.1.1 (2025-09-12):** `cfg.coreneuron` ("alpha version") and `cfg.gpu` hand off to CoreNEURON (VERIFIED), inheriting its Linux/GPU limits.
- **NeuroML as a hub:** one description runs on NEURON, NetPyNE, EDEN, Arbor, Brian and others (VERIFIED list), not GeNN; Feng's channels would be converted by hand.
- **ESTIMATE:** NEURON as reference, GeNN as fast model and a shared validation suite is already the right shape. Borrow the Billeh practice: identical connectivity for both levels (already done: `bla_sim` draws shared by `bla_simple`), compared on rate distributions and more.

---

## Options ranked

| # | Option | What it buys us | Effort | Risk | Evidence |
|---|---|---|---|---|---|
| 1 | GeNN on Windows: float, 2 sub-steps per step, spike recording buffers, no per-step pulls | Live mode near or faster than real time on the RTX 3060 | Low | Float accuracy; sub-step validity | Docs VERIFIED; speed ESTIMATE |
| 2 | GeNN `batch_size` for offline campaigns | N runs per launch; spreads the 35 µs cost | Low–medium | Sweeps limited by shared params (#463) | VERIFIED + ANECDOTAL |
| 3 | Profile the 35 µs (empty-model loop, Nsight Systems, HAGS on/off) | Whether launch latency dominates | Very low | None | ESTIMATE |
| 4 | Semi-automatic channel code generation (DendroTweaks parser or NMODL AST in WSL2 → GeNNCode) | Fewer transcription errors | Medium | KINETIC, USEION, VERBATIM gaps; synapses by hand | Tools VERIFIED; path ESTIMATE |
| 5 | Dual-boot Linux on the desktop | Lower per-launch latency | Medium | Second environment; gain unmeasured | NVIDIA blog VERIFIED; size ESTIMATE |
| 6 | WSL2 as a toolbox (NMODL, JAX/Jaxley fitting, Brian2CUDA) | Linux-only tools | Low–medium | Not faster for GeNN; WSL2 small-kernel penalty | VERIFIED |
| 7 | EDEN (NeuroML, CPU, Windows wheel) as a second reference engine | Independent check of NEURON; multicore | High (NeuroML channels by hand) | Feng's synapse and noise need custom LEMS | VERIFIED paper |
| 8 | Arbor GPU / CoreNEURON GPU / Brian2CUDA SpatialNeuron | Feng-like cells on GPU | High | No net_send (Arbor); small-network and gap-junction weakness (CoreNEURON); "preliminary" (Brian2CUDA) | VERIFIED limits |
| 9 | Cloud GPU | Throughput for large sweeps | Low | Cost; data transfer | Pricing UNVERIFIED |
| 10 | Jaxley / braincell / NEST GPU / CARLsim as runtime | — | — | No delays / point only / Izhikevich only | VERIFIED or ANECDOTAL |

---

## Open questions / unverified
- Where the ~35 µs per step goes (kernel count, WDDM latency, syncs in our loop): needs a profile on both GPUs.
- Native Linux vs Windows vs WSL2 per-step cost for GeNN at 1,000 neurons: no published number; must be measured.
- Whether HAGS changes native-Windows launch latency for GeNN.
- Float accuracy of Feng's channels (exp-heavy rates, 1 s Ca pool) vs NEURON's double.
- Whether GeNNCode accepts local arrays (for a tidy implicit 6-compartment solve).
- Exact FP32:FP64 ratios for CC 7.5 and 8.6 from NVIDIA's primary table.
- CoreNEURON GPU and the NVIDIA HPC SDK under WSL2: no report found.
- Arbor: changing event inputs between `run()` calls; speed at ~1,000 small cells.
- EDEN: Python step loop and maintenance status (last wheel 2023).
- CARLsim 6 details and NeuroGPU figures: search-snippet level only.
- Cloud GPU prices: not checked.
- 2021 is the newest NVIDIA source with WSL2 vs native numbers; drivers may have improved since.
