# BLA reduction and simulation options — findings

**Date:** 2026-12-11. Read-only check of literature, official docs and code; each claim carries its source.
**Labels:** **VERIFIED** = read in the primary source (paper full text, official docs, or the repo file itself); **ABSTRACT** = abstract/metadata only (via Europe PMC); **ANECDOTAL** = forum post; **ESTIMATE** = reasoning from cited numbers, not a published result; **UNVERIFIED** = could not confirm.
**Access:** pmc.ncbi.nlm.nih.gov, modeldb.science and neuron.yale.edu blocked automated fetches; paper texts were read through the Europe PMC REST API (same PMC full text), ModelDB code through the official GitHub mirror (github.com/ModelDBRepository). Reddit (old.reddit.com, www.reddit.com, `.json`) refused automated fetches; `site:reddit.com` searches returned nothing.

## Second check (main session, 2026-12-11)

Checked against the repo's copy of Feng's files (`Simulations/BLA/simulation/mechanisms/`) and outputs:

| Claim | Result |
|---|---|
| Feng's PN dendrites are active (na3, cadyn, hd, kap; nap/im in the first segment) | **Confirmed** (`BLcells_template_…hoc` lines 67–136) |
| sAHP is somatic only (dendrites `gsAHPbar_sAHP = 0`) | **Confirmed** (lines 82, 105, 134) |
| `na3.mod` writes GLOBALs and has no THREADSAFE | **Confirmed** (`na3.mod` line 10) |
| `coarse_d2_p3` passes Gate R1 with one exception | **Confirmed**: 47 of 48 checks (`outputs/blockA/reduction_R1_coarse_d2_p3.json`); afferent-drive match from `reports/04` row A2 |
| NMDA block factor at −70 mV "~0.025 of maximum" | **Corrected**: 1 / (1 + 0.33 e^(0.06·70)) = **0.043** (~4 %). The conclusion stands: the −70 mV clamp test barely constrains NMDA |

Not re-checked here: the literature citations (read by the research pass via Europe PMC) and the speed estimates in Q3.8, which are estimates and need a benchmark.

---

## Bottom line

- **There is a better route, and part of it is already in this repo.** Feng's principal cell is already small (3 sections, 16 segments); its cost is the channels and synapses, not the morphology. The project's own Block A test shows Feng's *unchanged* channels on 6 segments (`coarse_d2_p3`) pass the step gate (1 approved exception) **and** fire like Feng's cell under Feng's afferent trains on the dendrite (PN-A 0.66 vs 0.69 Hz; PN-C 3.36 vs 3.25 Hz). The fitted two-compartment AdEx was never shown to do that. Source: `Simulations/BLA/reports/04_run1_redesign_oct2026.md` (row A2), `Simulations/BLA/simulation/outputs/blockA/reduction_R1_coarse_d2_p3.json`.
- **Most promising option 1: port `coarse_d2_p3` into GeNN as a hand-written neuron model** (Feng's real HH channels, 6 compartments, Feng's kinetic synapses; one GPU thread per cell, all 6 compartments in its `sim_code`). Keeps active dendrites, the real Ca-driven sAHP and the NMDA Mg block, so no bAP kick and no kD gain. GeNN allows extra input variables per neuron and lets a synapse group target any of them (GeNN 5 docs). Risks: GeNNCode is restricted C (no user functions), so the code would be generated from Python; the step budget at dt = 0.05 ms is tight (ESTIMATE ~0.7–1× real time on the RTX 3060, see Q3.8).
- **Most promising option 2 (if option 1 is too slow): a reduced model rebuilt the way the literature recommends.** A few active compartments (Dendrify-style event-driven dendritic spikes, or a Pinsky-Rinzel-style split: Na in the soma, Ca and Ca-dependent K in the dendrite), **fitted to fluctuating or synaptic input produced by the detailed cell**, not to steps. Brette & Gerstner 2005 tested AdEx on noisy conductance input and predicted 96 % of a detailed model's spikes (±2 ms). Rössert et al. 2016 automated point-neuron reduction of a detailed circuit at an in-vivo-like operating point, moving dendritic synapses to the soma with a fitted filter.
- **Option 3 (a tool, not a runtime): Jaxley or brian2modelfitting offline** to fit the reduced model to the detailed one on long fluctuating traces, by gradient (Jaxley) or global search (brian2modelfitting). JAX GPU is not supported on native Windows (WSL2 only, "experimental"), and Jaxley has no .mod import (none described in the paper or README), so Feng's channels would be rewritten in Python.
- **Running the detailed NEURON model near real time on one RTX 3060 is not realistic.** NEURON's Windows wheel has CoreNEURON off; the GPU wheel was removed after 8.2.2; GPU builds need the NVIDIA HPC SDK on Linux. CoreNEURON reports 2–7× CPU gains and weak GPU gains for few cells and for gap junctions (Feng's FSIs have them). `Gfluct_new_*.mod` uses VERBATIM plus a POINTER to a hoc Random, which CoreNEURON does not accept as is. The speed-up needed is ~500×.
- **Neuron_Reduce and NEAT are the wrong tool for this cell.** They shrink large dendritic trees (642 → 50 compartments in Neuron_Reduce's L5 example); Feng's cell is already 16 segments, and the project's `coarse` series already did the equivalent step.
- **The four weak points of the current reduction are all named in the literature:** step-only fitting does not constrain behaviour under fluctuating input; a passive lumped dendrite loses local NMDA depolarization (the project's own test: 35 % too weak); synapses checked only under clamp at −70 mV leave NMDA voltage dependence and dendritic filtering unconstrained; a dual-exponential NMDA without the right kinetics changes summation (Q5).
- **No published simplified version of Feng's cells was found.** Two Nair-lab descendants (AmygdalaTheta, LargeScaleBLA) reuse Feng's 16-segment templates unchanged in NEURON/BMTK. Other BLA models use leaky IF (Vlachos et al. 2011) or Izhikevich cells (2025 seizure work), none fitted to Feng.

---

## Q1. Reduction methods that keep correct responses to synaptic / fluctuating input

### 1.1 Dendrify (Pagkalos, Chavlis & Poirazi 2023)
Pagkalos M, Chavlis S, Poirazi P. Introducing the Dendrify framework for incorporating dendrites to spiking neural networks. *Nat Commun* 14:131 (2023). DOI [10.1038/s41467-022-35747-8](https://doi.org/10.1038/s41467-022-35747-8), PMID 36627284. [Europe PMC PMC9832130](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC9832130/fullTextXML). VERIFIED.
- **What it is:** a Python package on Brian 2 that writes equations for few-compartment neurons. Soma: leaky IF with conductance-based adaptation. Dendrites: passive compartments, AMPA/NMDA synapses, **event-driven dendritic spikes** (crossing a threshold adds a fixed Na conductance step that decays exponentially, then a delayed K current and a refractory period). Dendritic spikes are not made "by clamping segment voltages", so currents can sum.
- **Preserves:** passive properties (tau, Rin, sag), F-I curve, synapse location, axial attenuation, bAPs, dendritic spikes, NMDA input.
- **Evidence under in-vivo-like input:** validated with current steps, single and near-synchronous synaptic pulses, and Poisson EC vs CA3 streams for coincidence detection; matched *qualitative* findings, not a detailed model's spike trains.
- **Cost:** build + 1 s simulated "no more than 4 s" for N ≤ 1,000 on a laptop; ~11 s at 10^4; ~101 s at 10^5 (build included).
- **Stated limits:** no detailed spatial resolution; depends on Brian's explicit integrators; "Since we do not utilize the HH formalism, certain experimentally observed phenomena cannot be replicated" (e.g. depolarization block); only Na dendritic spikes fully supported, Ca partial; plasticity added by hand.
- **Windows / GPU:** wherever Brian 2 runs (CPU on Windows); GPU only via Brian2CUDA (Linux) or Brian2GeNN. A 2024 Dendrify / Brian2CUDA version conflict was fixed in Dendrify 2.1.3 (ANECDOTAL, [t/1223](https://brian.discourse.group/t/1223)).
- **Fit to our case:** the event-driven dendritic spike ports directly to GeNN (threshold, conductance jump, decay). A Ca-dependent sAHP is not built in.

### 1.2 Neuron_Reduce (Amsalem et al. 2020)
Amsalem O, Eyal G, Rogozinski N, Gevaert M, Kumbhar P, Schürmann F, Segev I. An efficient analytical reduction of detailed nonlinear neuron models. *Nat Commun* 11:288 (2020). DOI [10.1038/s41467-019-13932-6](https://doi.org/10.1038/s41467-019-13932-6), PMID 31941884. [Europe PMC PMC6962154](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6962154/fullTextXML). VERIFIED.
- **Method:** each stem dendrite becomes one cylinder preserving the transfer-impedance magnitude from each dendritic site to the soma; synapses and channels mapped to equivalent places, each synapse keeps its own activation times.
- **Evidence under in-vivo-like input:** L5 model with 8,000 excitatory (AMPA+NMDA) and 2,000 inhibitory Poisson synapses: detailed 11.8 Hz vs reduced 11.3 Hz, SPIKE-synchronization 0.8; 0.74–0.91 across 13 cell types; 0.71 with input from an active Blue Brain circuit.
- **Cost:** 40–250× faster; 642 → 50 compartments (L5).
- **Stated limits:** local input impedance lower; local dendritic spikes "averaged out"; NMDA EPSPs larger in the reduced model (+4.80 ± 0.74 mV); lower accuracy at low output rates with NMDA (better above ~7 Hz); "cannot merge synapses with different kinetics"; mapping at 0 Hz.
- **Windows:** NEURON-based; package installation on Windows UNVERIFIED.
- **Fit to our case:** poor. Feng's PN is already small, and BLA PN rates (0.2–1.5 Hz) are in the regime with lower NMDA accuracy.

### 1.3 NEAT (Wybo et al. 2021) and NEST `cm_default`
Wybo WA, Jordan J, Ellenberger B, Marti Mengual U, Nevian T, Senn W. Data-driven reduction of dendritic morphologies with preserved dendro-somatic responses. *eLife* 10:e60936 (2021). DOI [10.7554/eLife.60936](https://doi.org/10.7554/eLife.60936), PMID 33494860. [Europe PMC PMC7837682](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC7837682/fullTextXML) (first 100k characters). VERIFIED.
- **Method:** choose a few dendritic locations; fit coupling and leak conductances to the full model's resistance matrix (linear least squares); then fit each channel conductance to "quasi-active" resistance matrices at several holding potentials.
- **Results:** bAPs, Ca2+ spikes and NMDA spikes with few compartments; 97 % (L5) and 89 % (Purkinje) of APs within 6 ms with clustered AMPA+NMDA and GABA input.
- **Limits:** single-compartment reduction cannot reproduce fast AP onset; fitted leak reversals may be unphysiological; moving NMDA synapses needs a workaround (rescaling assumes small conductance fluctuations).
- **NEST:** `cm_default` is "based on work by Wybo et al.", with AMPA, GABA and AMPA+NMDA receptors, channels customizable through NESTML ([NEST docs](https://nest-simulator.readthedocs.io/en/latest/models/cm_default.html)).
- **Fit to our case:** the recipe (fit channel conductances at several holding potentials, not only at rest) suits any reduced Feng cell; the tool targets large trees.

### 1.4 Pinsky & Rinzel 1994
Pinsky PF, Rinzel J. Intrinsic and network rhythmogenesis in a reduced Traub model for CA3 neurons. *J Comput Neurosci* 1(1-2):39-60 (1994). DOI [10.1007/BF00962717](https://doi.org/10.1007/BF00962717), PMID 8792224. ABSTRACT.
- Two compartments, 8 variables, reduced from a 19-compartment Traub model. Soma: fast Na/K; dendrite: slower Ca and Ca-mediated currents. Behaviour depends on the coupling conductance; with tight coupling it collapses to one compartment and stops bursting. Network results with AMPA and NMDA resemble the full cable model.
- **Fit to our case:** classic evidence that an *active* dendrite plus a tuned coupling keeps dendrite-driven behaviour. Ours has the coupling but a passive dendrite. The exact Ca-dependent K current is UNVERIFIED (full text not read).

### 1.5 Fitting simple models to fluctuating input or to detailed models
- **Brette & Gerstner 2005** (AdEx). *J Neurophysiol* 94(5):3637-3642. DOI [10.1152/jn.00686.2005](https://doi.org/10.1152/jn.00686.2005). ABSTRACT. Parameters from pulses and ramps, then **tested on noisy synaptic conductance input** against a detailed model: "predicts correctly the timing of 96% of the spikes" (±2 ms). That test step is what our pipeline lacks.
- **Jolivet et al. 2008.** *J Neurosci Methods* 169(2):417-424. DOI [10.1016/j.jneumeth.2007.11.006](https://doi.org/10.1016/j.jneumeth.2007.11.006). ABSTRACT. Benchmark of spike prediction under temporally structured current injection.
- **Rossant et al. 2010.** *Front Neuroinform* 4:2. DOI [10.3389/neuro.11.002.2010](https://doi.org/10.3389/neuro.11.002.2010). ABSTRACT. GPU-parallel fitting with Brian on time-varying input.
- **Rossant et al. 2011.** *Front Neurosci* 5:9. DOI [10.3389/fnins.2011.00009](https://doi.org/10.3389/fnins.2011.00009). ABSTRACT. "A complex multicompartmental model can be reduced to a simple effective spiking model" by fitting to its spike trains.
- **brian2modelfitting:** fits Brian 2 models to "recorded traces and spike trains" ([docs](https://brian2modelfitting.readthedocs.io/en/stable/)).
- **Naud et al. 2008.** *Biol Cybern* 99:335-347. DOI [10.1007/s00422-008-0264-7](https://doi.org/10.1007/s00422-008-0264-7). ABSTRACT. AdEx firing patterns under **step** current only.
- **Naud, Bathellier & Gerstner 2014.** *Front Comput Neurosci* 8:90. DOI [10.3389/fncom.2014.00090](https://doi.org/10.3389/fncom.2014.00090). ABSTRACT. Noisy current into soma **and** apical dendrite; "a simple two-compartment model can predict spike times".
- **Pozzorini et al. 2013** (*Nat Neurosci* 16:942-948, DOI [10.1038/nn.3431](https://doi.org/10.1038/nn.3431)) and **2015** (*PLoS Comput Biol* 11:e1004275, DOI [10.1371/journal.pcbi.1004275](https://doi.org/10.1371/journal.pcbi.1004275)). ABSTRACT. Adaptation over multiple timescales up to >20 s (power law) under in-vivo-like input; one fitted adaptation timescale may be too few.
- **Rössert et al. 2016/2017.** arXiv [1604.00087](https://arxiv.org/abs/1604.00087). VERIFIED (abstract page). Synapses moved to the soma with a **low-pass filter fitted separately for excitation and inhibition**; GIF fitted using currents and voltages of the detailed neuron at three depolarization levels, around an **in-vivo-like operating point**. The reduced network was "slightly more sub-critical" than the reference — the same symptom as ours.
- **Beniaguev, Segev & London 2021.** *Neuron* 109:2727-2739. DOI [10.1016/j.neuron.2021.07.002](https://doi.org/10.1016/j.neuron.2021.07.002). ABSTRACT. A 5–8 layer temporal convolutional network was needed to mimic an L5 cell with NMDA; one hidden layer without NMDA. NMDA is what makes reduction hard.

### 1.6 Other reduction evidence
- **Hendrickson, Edgerton & Jaeger 2011.** *J Comput Neurosci* 30:301-321. DOI [10.1007/s10827-010-0258-z](https://doi.org/10.1007/s10827-010-0258-z). ABSTRACT. No reduced model reproduced active dendritic Na spike generation and propagation; branched reductions kept dendritic-input responses better.
- **Bahl et al. 2012.** *J Neurosci Methods* 210:22-34. DOI [10.1016/j.jneumeth.2012.04.006](https://doi.org/10.1016/j.jneumeth.2012.04.006). ABSTRACT. Reduced L5 cell with active dendrites: collapse branches; fit with multiple objectives including pinched-dendrite traces; tune dendritic Ca channels.
- **Not found:** a paper reducing a cell with both a slow Ca-pool sAHP and NMDA dendritic nonlinearity, validated under synaptic input.

---

## Q2. Existing reduced or large-scale BLA / amygdala models

### 2.1 Feng et al. 2019 (reference)
Feng F, Headley DB, Amir A, Kanta V, Chen Z, Paré D, Nair SS. *eNeuro* 6(1):ENEURO.0388-18.2018. DOI [10.1523/ENEURO.0388-18.2018](https://doi.org/10.1523/ENEURO.0388-18.2018), PMID 30805556. [Europe PMC PMC6361623](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC6361623/fullTextXML). Code [github.com/ModelDBRepository/247968](https://github.com/ModelDBRepository/247968). VERIFIED.
- **Network:** 27,000 cells (1:2.7 scale-down), NEURON 7.4, dt 50 µs, NeuroScience Gateway; a 1,000-neuron version for some experiments.
- **PN geometry** ([template](https://raw.githubusercontent.com/ModelDBRepository/247968/master/BLcells_template_LFP_segconsider_all_Iinject_recordingimembrane.hoc)): soma; `dend` 270 µm, nseg 8, carries the glutamatergic synapses; `p_dend` 555 µm, nseg 7.
- **Both dendrites active:** `na3` (1/3 of somatic density), `kdr`, `hd`, `cadyn` (eca 120), `kap` (dend only), `nap`/`im` in the first segment.
- **sAHP:** gbar 0 in the dendrites, so somatic only (0.05 PN-A, 0.0002 PN-C); soma `capool taucas = 1000`.
- **[sahp.mod](https://raw.githubusercontent.com/ModelDBRepository/247968/master/sahp.mod):** one gate, fixed 48 ms time constant, Ca-dependent steady state, forced to 0 below −65 mV.
- **[pyrD2pyrD_STFD_new.mod](https://raw.githubusercontent.com/ModelDBRepository/247968/master/pyrD2pyrD_STFD_new.mod):** **kinetic scheme** (transmitter pulse of length Cdur; r' = αT·on·(1−r) − β·r); NMDA block `1/(1+0.33*exp(-0.06*v))`; two-component depression; Ca-based plasticity frozen by a 1e-12 factor.
- **Discrepancy:** the paper's Methods say "dual-exponential kinetics"; the code is a kinetic scheme.
- **Background input:** OU noise PN g_e0 3.2 nS, g_i0 21 nS; FSI g_e0 1.2 nS, g_i0 5.7 nS; 1,800 Poisson afferent trains, each to 40 PNs. FSI noise was made weaker "to ensure FSIs spike with input from PNs, but not with solely background inputs". Inference: FSI rate is a readout of PN drive, so our FSI 19 vs 35 Hz may reflect weak PN drive rather than an FSI fault.

### 2.2 Kim, Paré & Nair 2013 (ModelDB 150288)
- Paper: *Learn Mem* 20(8):421-430. DOI [10.1101/lm.030262.113](https://doi.org/10.1101/lm.030262.113). ABSTRACT.
- Code ([repo](https://github.com/ModelDBRepository/150288)): NEURON, 1,000-cell LA network, same .mod family as Feng (`na3`, `sahp`, `capool`, `cadyn`). Compartment count UNVERIFIED.
- Kim, Samarth, Feng, Paré, Nair 2016 (*Brain Struct Funct* 221:2163-2182, DOI [10.1007/s00429-015-1037-4](https://doi.org/10.1007/s00429-015-1037-4)): "multi-compartment conductance-based models of 800 PNs and 200 interneurons".
- Search snippet: Izhikevich cells (Hummos 2014) "could not match passive properties and current injection responses simultaneously". UNVERIFIED.

### 2.3 tjbanks/AmygdalaTheta
[Repo](https://github.com/tjbanks/AmygdalaTheta), [feng.hoc](https://raw.githubusercontent.com/tjbanks/AmygdalaTheta/master/components/templates/feng.hoc). VERIFIED. NEURON + BMTK with an optional CoreNEURON path. `Cell_Af` / `Cell_Cf` = soma + dend (nseg 8) + apic (nseg 7), same channels as Feng; `InterneuronCellf` 2 compartments; SOM and CR cells added. README: "1000 Cell models typically run for 4-6 hours on a single core." **Not simplified.**

### 2.4 GregGlickert/LargeScaleBLA
[Repo](https://github.com/GregGlickert/LargeScaleBLA), [build_network.py](https://raw.githubusercontent.com/GregGlickert/LargeScaleBLA/main/Model-Parameters/build_network.py). VERIFIED. BMTK, all populations `biophysical` (`hoc:Cell_Af`, `Cell_Cf`, `InterneuronCellf`, `LTS_Cell`, `CR_Cell`); 1,000 cells × `scale = 5` = 5,000 biophysical cells plus 14,650 virtual inputs; same 16-segment `feng.hoc`. **Not simplified.** Related LA paper: Glickert, Latimer, Sah, Nair, IEEE NER 2023, DOI [10.1109/ner52421.2023.10123856](https://doi.org/10.1109/ner52421.2023.10123856). ABSTRACT.

### 2.5 Others (all ABSTRACT)
- Vlachos et al. 2011, *PLoS Comput Biol* 7:e1001104, DOI [10.1371/journal.pcbi.1001104](https://doi.org/10.1371/journal.pcbi.1001104): leaky IF basal amygdala network.
- Li, Nair, Quirk 2009, *J Neurophysiol* 101:1629-1646, DOI [10.1152/jn.90765.2008](https://doi.org/10.1152/jn.90765.2008): biophysical LA network.
- Ball, Hummos, Nair 2012, *Neuroscience* 224:249-267, DOI [10.1016/j.neuroscience.2012.08.030](https://doi.org/10.1016/j.neuroscience.2012.08.030): firing-rate model.
- Alturki et al. 2016, *Neuroscience* 334:309-331, DOI [10.1016/j.neuroscience.2016.08.016](https://doi.org/10.1016/j.neuroscience.2016.08.016): which current modules shape LA PN dynamics (possibly useful for deciding which currents to drop).
- Cattani et al. 2024, *eLife* 12:RP89519, DOI [10.7554/eLife.89519](https://doi.org/10.7554/eLife.89519): biophysical BLA model with PV, SOM, VIP interneurons.
- Hojjatinia et al. 2020, *Basic Clin Neurosci* 11:79-90, DOI [10.32598/bcn.9.10.435](https://doi.org/10.32598/bcn.9.10.435): Izhikevich model fitted to rat BLA recordings.
- da Silva Lima et al. 2025, *IEEE TNSRE* 33:868-880, DOI [10.1109/TNSRE.2025.3543756](https://doi.org/10.1109/TNSRE.2025.3543756): Izhikevich BLA network for seizure control.

**Simplified version of Feng's cells:** not found.

---

## Q3. Faster ways to run the detailed model

### 3.1 Feng's .mod files (VERIFIED from code)
- **[na3.mod](https://raw.githubusercontent.com/ModelDBRepository/247968/master/na3.mod):** `GLOBAL minf, hinf, mtau, htau, sinf, taus` written in `trates`; no THREADSAFE, VERBATIM or TABLE.
- **sahp.mod, PN-PN synapse:** no GLOBAL, VERBATIM or POINTER.
- **[Gfluct_new_exc.mod](https://raw.githubusercontent.com/ModelDBRepository/247968/master/Gfluct_new_exc.mod):** THREADSAFE, but VERBATIM `nrn_random_pick` through `POINTER randObjPtr` to a hoc Random.
- **NEURON rule:** "GLOBAL variables that are read-write and THREADSAFE can be converted to thread variables" ([NEURON 9.0.1 docs](https://www.neuronsimulator.org/en/9.0.1/nmodl/transpiler/contents/globals.html)). Adding THREADSAFE to na3.mod should allow multithreading (not tested).
- **CoreNEURON rules** ([compatibility](https://www.neuronsimulator.org/en/latest/coreneuron/compatibility.html)): THREADSAFE required; written GLOBALs must become RANGE; VERBATIM wrapped in `#ifndef NRNBBCORE`; POINTER data not transferred (needs BBCOREPOINTER); "CoreNEURON only supports Random123"; no TABLE for GPU builds.

### 3.2 CoreNEURON / NEURON GPU
- [Installation](https://www.neuronsimulator.org/en/latest/coreneuron/installation.html), VERIFIED: "The Windows `win_amd64` wheel is built with CoreNEURON off." GPU builds need the NVIDIA HPC SDK (OpenACC, nvc++), default compute capability 7.0/8.0 (the RTX 3060 is 8.6; flag UNVERIFIED). The GPU wheel existed only for 8.1–8.2.2. No report of CoreNEURON GPU under WSL2 (UNVERIFIED).
- **Kumbhar et al. 2019,** *Front Neuroinform* 13:63, DOI [10.3389/fninf.2019.00063](https://doi.org/10.3389/fninf.2019.00063). VERIFIED. "2-7x less execution time" (CPU); limited GPU gain for "a small number of cells exposing limited parallelism"; "Gap junctions which require copying of voltages between CPU and GPU every timestep." Feng's network (1,000 cells, FSI gap junctions) hits both weak cases.
- **Awile et al. 2022,** *Front Neuroinform* 16:884046, DOI [10.3389/fninf.2022.884046](https://doi.org/10.3389/fninf.2022.884046). ABSTRACT. CoreNEURON on GPUs.
- **DeepDendrite** (Zhang et al., *Nat Commun* 14:5798, 2023, DOI [10.1038/s41467-023-41553-7](https://doi.org/10.1038/s41467-023-41553-7)): GPU Hines solver, "2-3 orders of magnitude" vs serial CPU, for single large cells. Search-snippet level only.

### 3.3 Arbor
- NVIDIA and AMD GPUs ([docs](https://docs.arbor-sim.org/en/latest/)). Wheels for Linux and macOS; Windows "the simplest way is to use WSL" ([install](https://docs.arbor-sim.org/en/latest/install/python.html)).
- NMODL limits ([page](https://docs.arbor-sim.org/en/latest/fileformat/nmodl.html)): no VERBATIM, TABLE, derivimplicit or pointers; Gfluct would need rewriting. `net_send`/`net_move` support UNVERIFIED.

### 3.4 Jaxley
Deistler et al. *Nat Methods* 22:2649-2657 (2025). DOI [10.1038/s41592-025-02895-w](https://doi.org/10.1038/s41592-025-02895-w). [Europe PMC PMC12695658](https://www.ebi.ac.uk/europepmc/webservices/rest/PMC12695658/fullTextXML). VERIFIED.
- Implicit Euler for voltage, exponential Euler for gates. CPU "at least as fast as Neuron"; A100 GPU about two orders of magnitude faster for large or many parallel simulations. Shown: 2,000 detailed neurons with 1 million synapses; up to 1 million single-compartment neurons.
- Channels written in Python; no .mod import described ([README](https://github.com/jaxleyverse/jaxley)).
- Limits: long simulations hard to backpropagate through (fits shown up to 1 s); memory for the forward pass; spike counts not differentiable; local minima.
- Windows: JAX NVIDIA pip installs "do not work with Windows"; WSL2 NVIDIA GPU experimental ([JAX docs](https://docs.jax.dev/en/latest/installation.html)).
- Gradient-fitting a reduced model to the detailed one: not demonstrated in the paper. ESTIMATE: feasible for short dendritic and subthreshold windows, harder for the 1 s sAHP.

### 3.5 Brian2CUDA
- Alevi et al. 2022, *Front Neuroinform* 16:883700, DOI [10.3389/fninf.2022.883700](https://doi.org/10.3389/fninf.2022.883700): up to three orders of magnitude over Brian's CPU backend.
- Docs: "Linux operating system (support for Windows is planned...)" ([install](https://brian2cuda.readthedocs.io/en/latest/introduction/install.html)).
- WSL2 (ANECDOTAL): "runs in WSL2 under Windows 11 without any issues!" (2024, [t/1039](https://brian.discourse.group/t/1039)); another user needed pinned older versions in 2025 ([t/1504](https://brian.discourse.group/t/1504)).
- `SpatialNeuron` support in Brian2CUDA: UNVERIFIED.

### 3.6 NEST
`cm_default` (see 1.3). CPU/MPI only. Windows options page returned 404 (Windows support UNVERIFIED). Feng's channels would be rewritten in NESTML.

### 3.7 GeNN (current engine)
- Windows needs VS2019+ and CUDA ([install](https://genn-team.github.io/genn/documentation/5/installation.html)).
- Neuron models can define "additional input variables"; a synapse group's `post_target_var` chooses which one it feeds; postsynaptic models reference neuron variables through `neuron_var_refs` ([custom models](https://genn-team.github.io/genn/documentation/5/custom_models.html)).
- GeNNCode is "essentially C99" with no user functions.
- Schmitt, Rostami, Nawrot 2023 (*Front Neuroinform* 17:941696, DOI [10.3389/fninf.2023.941696](https://doi.org/10.3389/fninf.2023.941696)): "Real-time simulation was achieved for networks with 100, 000 neurons" (point neurons).
- PyGeNN: Knight et al. 2021, DOI [10.3389/fninf.2021.659005](https://doi.org/10.3389/fninf.2021.659005).

### 3.8 ~1,000 Feng cells near real time on an RTX 3060 (ESTIMATE)
Inputs: 83 µs per PN per step (16 segments), 25 µs (6 segments), network 565× slower than real time, GeNN ~35 µs fixed cost per step (`reports/04`, `reports/06`).
- NEURON with 6 threads after fixing na3.mod: ~90–100× slower than real time.
- CoreNEURON CPU: ~15–50× slower than real time.
- CoreNEURON GPU: too few cells, plus a CPU-GPU copy every step for the gap junctions; not real time (no published figure at this size).
- Custom 6-compartment GeNN cell: ~0.7–1× real time, limited by the ~35 µs fixed cost against a 50 µs step. Two internal 0.05 ms sub-steps per 0.1 ms GeNN step would help; stability unchecked.

---

## Q4. Community discussion (ANECDOTAL)
- **Reddit** (read 2026-12-11 through the Manifold Reddit connector, after direct fetches were blocked): 4 post searches (r/compmathneuro and all of Reddit: reduced/dendritic neuron models, multicompartment vs point neurons, GPU simulators GeNN/Brian2/NEURON, amygdala spiking models) and 3 comment searches (Dendrify, GeNN, fitting reduced models). The comment searches returned nothing. **No thread discusses reducing detailed neurons, Dendrify, GeNN, or BLA/amygdala network models.** Two marginal items:
  - The OCNS software working group keeps a simulator comparison tool: https://simselect.fly.dev/project_browser (cited in [this thread](https://www.reddit.com/r/compmathneuro/comments/1dzxqcg/advice_on_simulators_nengo_brian2_or_nest/)). ANECDOTAL pointer, not opened.
  - A hobbyist running multi-region brain simulations (thalamus, cortex, hippocampus) uses point neurons ("LIFs with exponential spike attack, spike rate adaptation, bursting") at a 100 µs step for 600×600 cell arrays ([thread](https://www.reddit.com/r/compmathneuro/comments/1nxa61r/simulation_of_a_rat_brain_on_a_track/)). ANECDOTAL; no validation against detailed models.
  - Conclusion: Reddit adds nothing on our questions; the evidence stays with the papers, docs and code above.
- **Neurostars:** no hits.
- **NEURON forum:** connection refused. **Not read.**
- **Brian Discourse:** Brian2CUDA on WSL2 works for one user, needed version pinning for another ([t/1039](https://brian.discourse.group/t/1039), [t/1504](https://brian.discourse.group/t/1504)); Dendrify / Brian2CUDA conflict fixed ([t/1223](https://brian.discourse.group/t/1223)); few-compartment questions pointed to Dendrify (t/966, t/928, search blurbs).
- **GeNN Discussions:** page 1 has nothing on Windows, multi-compartment models or real-time stepping; page 2 not read.
- Nothing found on fitting reduced models to detailed ones, or on real-time networks feeding an application.

---

## Q5. Critical review of the current reduction

**(a) Fitting to steps.** Steps test the DC regime only; in vivo the cell sits in a fluctuating, high-conductance state. Models are judged under noisy or structured input (Brette & Gerstner 2005; Jolivet 2008), and multi-timescale adaptation appears under long fluctuating drive (Pozzorini 2013). Our symptom: Feng's PN-A shortens its sAHP pauses under synaptic input; ours does less. Feng's sAHP follows Ca entry through somatic `cadyn` into a 1 s pool; fluctuating depolarization changes that entry between spikes, which a step-fitted, spike-triggered term misses (inference from the .mod files). **Recommended:** fit or validate on long traces of the detailed cell under Feng's OU noise plus afferent trains at several drive levels (Rössert used three), scored with a coincidence factor and the mean rate.

**(b) Passive lumped dendrite + 35 mV bAP kick + kD = 3.3.** Feng's dendrites carry Na, Ca, K and h currents, so a passive dendrite removes local amplification. The project measured the lumped dendrite 35 % too weak because it "loses the local depolarization that relieves the NMDA Mg2+ block". Neuron_Reduce and Hendrickson 2011 report the same class of problem. A constant gain cannot copy a voltage- and NMDA-dependent nonlinearity (Beniaguev 2021). **Recommended:** an active dendrite (Pinsky-Rinzel or Dendrify dendritic spikes), or Feng's own channels on 6 compartments; fit conductances at several holding potentials (NEAT).

**(c) Synapses checked only under clamp at −70 mV.** At −70 mV Feng's NMDA block factor is ~0.043 (about 4 % of its maximum; corrected from the research pass's 0.025), so the clamp test barely constrains NMDA, and clamp hides dendritic filtering. Rössert 2016 fits a dendritic filter, separately for excitation and inhibition, when synapses are moved; Neuron_Reduce finds NMDA EPSPs the hardest thing to keep. **Recommended:** current-clamp unitary EPSPs (amplitude, rise, half-width) at rest and at depolarized levels, plus trains through the dendrite, compared with Feng's cell.

**(d) Dual-exponential instead of kinetic NMDA.** Feng's kinetic scheme saturates and sums sub-linearly by construction (Destexhe, Mainen & Sejnowski 1994, *J Comput Neurosci* 1:195-230, DOI [10.1007/BF00961734](https://doi.org/10.1007/BF00961734)); a dual exponential is linear in its input, and our saturation term only patches this. The kinetic form costs one ODE per receptor, and the project already reproduced it exactly (1.4e-13, `reports/04` row A3). **Recommended:** the exact kinetic form.

---

## Options ranked

| # | Option | What it fixes | Cost/effort | Risk | Windows | Evidence |
|---|---|---|---|---|---|---|
| 1 | Port `coarse_d2_p3` (Feng channels, 6 compartments, kinetic synapses) to a GeNN custom neuron model | a, b, c, d (no fitting) | Medium-high (generate GeNNCode, validate against NEURON) | Speed ~0.7–1× real time (ESTIMATE); explicit coupling stability; GeNNCode limits | Good | Strong for the cell (R1 + afferent match); speed is an estimate |
| 2 | Active-dendrite reduced cell fitted to the detailed cell under noise + afferent trains at several drive levels | a, b, c (+d with kinetic NMDA) | Medium | May still miss low-rate PN-A behaviour | Good | Strong in general (Brette 2005, Naud 2014, Rössert 2016); not shown for BLA |
| 3 | Quick fixes: exact kinetic NMDA/AMPA, current-clamp EPSP tests at several holding levels, noise/train validation | c, d; diagnoses a/b | Low | Still needs the bAP kick and kD | Good | Medium |
| 4 | Jaxley as an offline gradient fitter for option 2 | Better fits | High (rewrite channels, WSL2) | JAX GPU on WSL2 experimental; long sAHP traces | WSL2 only | Medium |
| 5 | NEURON multithreading (THREADSAFE in na3.mod) for reference runs | Faster ground truth (up to ~6×, ESTIMATE) | Very low | Re-check results; changes a Feng file (Gate 0 hashes) | Good | Strong (rule in docs) |
| 6 | CoreNEURON GPU / Arbor / Brian2CUDA running the detailed model | Speed of the detailed model | High | Small network + gap junctions; far from real time | WSL2/Linux only | Medium-weak at this size |
| 7 | Neuron_Reduce / NEAT | Morphology reduction | Medium | Little to gain (cell already small) | NEURON | Strong in general, not relevant here |

---

## Open questions / unverified
- GeNN speed of a 6-compartment HH cell × 1,000 cells on the RTX 3060 and on the 4 GB GTX 1650 Ti: needs a benchmark.
- Stability of explicit or exponential-Euler cable coupling at dt 0.05 ms in GeNN.
- How Feng's `net_move` pulse extension maps onto GeNN event code.
- Feng 2019 paper ("dual-exponential") vs code (kinetic scheme): which produced the published figures.
- Pinsky & Rinzel full text: exact Ca-dependent K current.
- Kim 2013 compartment count.
- The Izhikevich/Hummos quote (search snippet only).
- CoreNEURON GPU under WSL2; Arbor `net_send` and noise mechanisms; Brian2CUDA `SpatialNeuron`.
- Reddit and the NEURON forum could not be read by the automated pass.
- No paper found that reduces a cell with both a Ca-pool sAHP and NMDA nonlinearity and validates it under synaptic input (absence not proven).
