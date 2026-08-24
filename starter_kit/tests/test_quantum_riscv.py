import unittest

from loomq.quantum_riscv import FUNCT3, QuantumInstruction, assemble_qasm, decode, encode
from riscv_emulator import TinyRISCVEmulator


BELL = '''OPENQASM 2.0;
include "qelib1.inc";
qreg q[2];
creg c[2];
h q[0];
cx q[0], q[1];
measure q -> c;
'''


class QuantumRiscVTests(unittest.TestCase):
    def test_all_opcode_variants_round_trip(self):
        for name in FUNCT3:
            if name in {"qh", "qx", "qs", "qt"}:
                instruction = QuantumInstruction(name, q0=1)
            elif name in {"qcx", "qswap"}:
                instruction = QuantumInstruction(name, q0=1, q1=2)
            elif name == "qccx":
                instruction = QuantumInstruction(name, q0=1, q1=2, destination=3)
            else:
                instruction = QuantumInstruction(name, q0=1, destination=3)
            with self.subTest(name=name):
                self.assertEqual(decode(encode(instruction)), instruction)

    def test_reserved_encoding_is_rejected(self):
        with self.assertRaises(ValueError):
            decode(encode(QuantumInstruction("qh", 0)) | (1 << 31))
        with self.assertRaises(ValueError):
            decode(encode(QuantumInstruction("qh", 0)) | (1 << 20))

    def test_bell_end_to_end_has_only_correlated_measurements(self):
        assembly = assemble_qasm(BELL)
        outcomes = set()
        for seed in range(100):
            emulator = TinyRISCVEmulator(seed=seed)
            emulator.load_program(assembly)
            state = emulator.execute()
            left, right = state.get("x10", 0), state.get("x11", 0)
            self.assertEqual(left, right)
            outcomes.add(left)
        self.assertEqual(outcomes, {0, 1})

    def test_ccx_encoded_semantics(self):
        instructions = [
            ".qinit 3",
            f".word 0x{encode(QuantumInstruction('qx', 0)):08x}",
            f".word 0x{encode(QuantumInstruction('qx', 1)):08x}",
            f".word 0x{encode(QuantumInstruction('qccx', 0, 1, 2)):08x}",
            f".word 0x{encode(QuantumInstruction('qmeasure', 2, destination=12)):08x}",
        ]
        emulator = TinyRISCVEmulator()
        emulator.load_program("\n".join(instructions))
        self.assertEqual(emulator.execute()["x12"], 1)


if __name__ == "__main__":
    unittest.main()
