# LoomQ Quantum RISC-V Extension v1.0

## 目标与边界

本扩展证明经典控制器可以用可编码指令调度基础量子门与测量。它使用 RISC-V 保留的 `custom-0` opcode，不占用标准 ISA 空间。参数化旋转仍保留在 LoomQ 可移植 IR 中，不在 v1 基础扩展里压缩为低精度立即数。

## 32 位编码

采用 R-type 字段布局：

```text
31          25 24      20 19      15 14   12 11       7 6       0
+--------------+----------+----------+-------+-----------+---------+
| funct7 = 0   | q1 / rs2 | q0 / rs1 | funct3| rd / q2  | 0001011 |
+--------------+----------+----------+-------+-----------+---------+
```

- `opcode[6:0] = 0001011` (`0x0B`, RISC-V `custom-0`)
- `funct7[31:25] = 0`，非零编码保留并拒绝执行
- `q0/q1` 为 5 位量子比特索引，范围 0..31
- `rd` 在 `QMEASURE` 中是经典目标 `xN`，在 `QCCX` 中是第三个量子比特；其他指令必须视为保留字段

| funct3 | 指令 | 语义 |
|---:|---|---|
| `000` | `QH q0` | Hadamard |
| `001` | `QX q0` | Pauli-X |
| `010` | `QS q0` | S phase |
| `011` | `QT q0` | T phase |
| `100` | `QCX q0,q1` | q0 控制、q1 目标 |
| `101` | `QSWAP q0,q1` | 交换两个 qubit |
| `110` | `QCCX q0,q1,rd` | q0/q1 控制、rd 目标 |
| `111` | `QMEASURE q0 -> xrd` | Born 采样、状态坍缩、写经典寄存器 |

`.qinit N` 是加载器 directive，用于分配 `N` qubit 的 `|0...0〉` 状态，不是自定义 opcode。可执行指令必须以 `.word 0x????????` 进入模拟器；行尾助记注释不参与执行。

## 分解

- `SDG = S³`
- `TDG = T⁷`
- `H/X/S/T/CX/SWAP/CCX/MEASURE` 直接编码
- `RY/RZ/CU1` 在 v1 中明确拒绝，避免未规范化角度立即数导致不可移植数值误差

## 参考实现

- 编解码与 QASM 汇编：`loomq/quantum_riscv.py`
- `.word` 解码、状态演化与测量：`riscv_emulator.py`
- 端到端测试：`tests/test_quantum_riscv.py`

```bash
python3 -m loomq riscv circuits/bell.qasm
python3 -m unittest tests.test_quantum_riscv -v
```

测试覆盖八种 funct3 往返、保留位拒绝、Bell 的 100 个测量种子和 CCX 语义。
