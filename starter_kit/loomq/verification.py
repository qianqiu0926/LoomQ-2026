"""Independent target-IR readers used for translation validation and tests.

These readers intentionally consume the emitted text again instead of reusing the
source AST.  That catches dropped operands, wrong gate names, index flattening,
and measurement/bit-order mistakes at the serialization boundary.
"""

from __future__ import annotations

import re

from .ir import Circuit, QASMError, parse_qasm2, strip_comments
from .simulator import exact_probabilities


def parse_spinq(text: str) -> Circuit:
    return parse_qasm2(text)


def parse_braket(text: str) -> Circuit:
    statements = [item.strip() for item in strip_comments(text).split(";") if item.strip()]
    if not statements or not re.fullmatch(r"OPENQASM\s+3\.0", statements[0], re.IGNORECASE):
        raise QASMError("Braket IR must begin with OPENQASM 3.0;")
    qasm2 = ['OPENQASM 2.0;', 'include "qelib1.inc";']
    for statement in statements[1:]:
        if re.fullmatch(r'include\s+["\']stdgates\.inc["\']', statement, re.IGNORECASE):
            continue
        declaration = re.fullmatch(
            r"(qubit|bit)\s*\[\s*(\d+)\s*\]\s*([A-Za-z_]\w*)",
            statement,
            re.IGNORECASE,
        )
        if declaration:
            kind, size, name = declaration.groups()
            qasm2.append(f"{'qreg' if kind.lower() == 'qubit' else 'creg'} {name}[{size}];")
            continue
        measurement = re.fullmatch(r"(.+?)\s*=\s*measure\s+(.+)", statement, re.IGNORECASE)
        if measurement:
            cbit, qubit = measurement.groups()
            qasm2.append(f"measure {qubit.strip()} -> {cbit.strip()};")
            continue
        gate = re.match(r"([A-Za-z_]\w*)", statement)
        if not gate:
            raise QASMError(f"malformed Braket statement: {statement!r}")
        name = gate.group(1).lower()
        replacement = {"cnot": "cx", "cp": "cu1"}.get(name, name)
        qasm2.append(replacement + statement[len(gate.group(1)) :] + ";")
    return parse_qasm2("\n".join(qasm2))


def parse_originq(text: str) -> Circuit:
    lines = [line.strip() for line in strip_comments(text).splitlines() if line.strip()]
    if len(lines) < 2:
        raise QASMError("OriginIR requires QINIT and CREG headers")
    qinit = re.fullmatch(r"QINIT\s+(\d+)", lines[0], re.IGNORECASE)
    creg = re.fullmatch(r"CREG\s+(\d+)", lines[1], re.IGNORECASE)
    if not qinit or not creg:
        raise QASMError("OriginIR requires QINIT then CREG")
    qasm2 = [
        "OPENQASM 2.0;",
        'include "qelib1.inc";',
        f"qreg q[{qinit.group(1)}];",
        f"creg c[{creg.group(1)}];",
    ]
    reverse_names = {
        "H": "h",
        "X": "x",
        "S": "s",
        "SDAG": "sdg",
        "T": "t",
        "TDAG": "tdg",
        "RY": "ry",
        "RZ": "rz",
        "CNOT": "cx",
        "CU1": "cu1",
        "CR": "cu1",
        "SWAP": "swap",
        "TOFFOLI": "ccx",
        "CCX": "ccx",
    }
    for line in lines[2:]:
        measurement = re.fullmatch(r"MEASURE\s+(q\[\d+\])\s*,\s*(c\[\d+\])", line, re.IGNORECASE)
        if measurement:
            qasm2.append(f"measure {measurement.group(1)} -> {measurement.group(2)};")
            continue
        gate = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)\s*(?:\((.*?)\))?\s+(.+)", line)
        if not gate:
            raise QASMError(f"malformed OriginIR statement: {line!r}")
        raw_name, parameter, operands = gate.groups()
        name = reverse_names.get(raw_name.upper())
        if not name:
            raise QASMError(f"unsupported OriginIR gate: {raw_name}")
        suffix = f"({parameter})" if parameter is not None else ""
        qasm2.append(f"{name}{suffix} {operands};")
    return parse_qasm2("\n".join(qasm2))


def parse_target(text: str, target: str) -> Circuit:
    if target == "spinq":
        return parse_spinq(text)
    if target == "braket":
        return parse_braket(text)
    if target == "originq":
        return parse_originq(text)
    raise ValueError(f"unknown target: {target}")


def distribution_delta(left: Circuit, right: Circuit) -> float:
    first, second = exact_probabilities(left), exact_probabilities(right)
    return max((abs(first.get(key, 0.0) - second.get(key, 0.0)) for key in set(first) | set(second)), default=0.0)


def verify_translation(source: Circuit, artifact: str, target: str, tolerance: float = 1e-11) -> float:
    translated = parse_target(artifact, target)
    delta = distribution_delta(source, translated)
    if delta > tolerance:
        raise ValueError(f"{target} translation changes measurement probabilities (max delta {delta:g})")
    return delta
