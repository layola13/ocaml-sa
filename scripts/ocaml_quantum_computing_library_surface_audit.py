#!/usr/bin/env python3
"""Audit: the OCaml quantum-computing library surface.

The scientific audit pins GSL/BLAS/FFTW numeric
shapes, the crypto audit pins cipher primitives and
the electronics audit pins GPIO/embedded shapes, but
nothing pinned the established OCaml quantum-
computing library surface (found 2026-12-29):
qubit circuits and gates, Shor/Grover algorithms,
Qiskit/Cirq/QASM backends, quantum error
correction and post-quantum schemes such as Kyber/
Dilithium are how quantum software is written, and
a user project written against one of them has no
step here. Census: all 443 tracked .ml name none of
the 110 quantum words below (qubit/superposition/
entanglement/hadamard/cnot/pauli/shor/grover/
qiskit/cirq/qasm/openqasm/variational/vqe/qaoa/
ansatz/hamiltonian/unitary/quantum_circuit/
quantum_gate/quantum_state/quantum_algorithm/
surface_code/stabilizer/decoherence/tomography/
bloch/phase_estimation/deutsch/jozsa/post_quantum/
kyber/dilithium/sphincs/falcon/mceliece/ntru/
isogeny/supersingular/rainbow/picnic/pqc/qkd/
bb84/quantum_key_distribution/quantum_network/
quantum_sensor/quantum_simulation/fermionic/
jordan_wigner/qubit_mapping/transpiler/
quantum_compiler/quantum_backend/ion_trap/
superconducting/trapped_ion/photonic/neutral_atom/
topological_qubit/majorana/anyon/braiding etc.),
quoted or bare; quantum/circuit/circuits/gate/
phase/spin/density/simulation/hash appear only
exactly as censused -- thread preemption time-slice,
short-circuit and gate prose, compiler phase names,
busy-spin tests, binary density accounting,
simulation prose and hash tables, not a quantum
library -- and no tracked quantum-token path exists
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract;
quantum devices and PQC providers are the host side
of the contract, deliberately. That shape should
change only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent quantum-library names appear nowhere in
  any tracked .ml, quoted included;
- quantum/circuit/circuits/gate/phase/spin/density/
  simulation/hash totals exactly as censused;
- no tracked quantum-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_quantum_computing_library_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_WORDS = ['qubit', 'qubits', 'superposition', 'entanglement', 'entangled', 'bell_state', 'hadamard', 'cnot', 'pauli', 'shor', 'grover', 'qiskit', 'cirq', 'braket', 'qasm', 'openqasm', 'variational', 'vqe', 'qaoa', 'ansatz', 'hamiltonian', 'unitary', 'gates', 'circuit_depth', 'quantum_circuit', 'quantum_gate', 'quantum_state', 'quantum_computer', 'quantum_algorithm', 'quantum_error_correction', 'surface_code', 'stabilizer', 'syndrome', 'decoherence', 'coherence_time', 'fidelity', 'tomography', 'density_matrix', 'bloch', 'phase_estimation', 'amplitude_amplification', 'deutsch', 'jozsa', 'bernstein_vazirani', 'simon_algorithm', 'post_quantum', 'lattice_based', 'kyber', 'dilithium', 'sphincs', 'falcon', 'mceliece', 'ntru', 'code_based', 'hash_based', 'isogeny', 'supersingular', 'multivariate', 'rainbow', 'unicorn', 'picnic', 'sphincs_plus', 'crystals_kyber', 'crystals_dilithium', 'saber', 'frodo', 'bike', 'hqc', 'classic_mceliece', 'nist_pqc', 'pqc', 'quantum_safe', 'quantum_resistant', 'qkd', 'bb84', 'e91', 'quantum_key_distribution', 'quantum_network', 'quantum_repeater', 'quantum_memory', 'quantum_sensor', 'quantum_metrology', 'quantum_simulation', 'quantum_chemistry', 'fermionic', 'jordan_wigner', 'bravyi_kitaev', 'qubit_mapping', 'transpiler', 'quantum_compiler', 'quantum_backend', 'quantum_hardware', 'ion_trap', 'superconducting', 'trapped_ion', 'photonic', 'neutral_atom', 'spin_qubit', 'topological_qubit', 'majorana', 'anyon', 'braiding', 'fusion_rules', 'oracle', 'lattice', 'fusion', 'coherence', 'amplitude', 'sensor', 'chemistry']
QUOTED_ZERO = ['"qubit"', '"qiskit"', '"qasm"', '"kyber"', '"dilithium"', '"grover"']
WORD_TOTALS = {'quantum': 3, 'circuit': 5, 'circuits': 1, 'gate': 21, 'phase': 89, 'spin': 24, 'density': 7, 'simulation': 2, 'hash': 176}
SELF = "scripts/ocaml_quantum_computing_library_surface_audit.py"


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent quantum-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent quantum-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"quantum|qubit|qiskit|cirq|qasm|kyber|dilithium", p.lower())
    and p != SELF)
check("no tracked quantum-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
