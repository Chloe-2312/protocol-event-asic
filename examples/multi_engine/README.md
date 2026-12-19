# Multi-engine examples

Run from the repository root with Python, cocotb 2.0.1 and Icarus Verilog:

```sh
bash examples/multi_engine/run.sh            # functional tests
bash examples/multi_engine/run.sh shift      # SPI shift instruction
bash examples/multi_engine/run.sh latency    # 175 triggers
```

| Test | What it checks |
| --- | --- |
| Pin ownership | Overlapping claims are refused, running engines keep their pins, each engine has its own run limit |
| Instructions | Both memory banks, mailbox flags, blocked sends, reserved encodings, old NOP words |
| Shared memory | The host reads and writes while a copy loop uses the same memory |
| Four UARTs | One 21-word image runs on four engines and pin pairs, sending 256, 200, 150 and 100 bytes |
| I2C memory | A 256-byte device at 100 and 400 kHz. Long reads, writes that wrap, a value changed by the host during service |
| Gateway | UART bytes cross to SPI and the replies return on another UART with no host action, beside an I2C memory |
| Recorder | 255 recorded changes match the wires to the clock. A framing fault stops a circular recording |
| Shift | Controller and target in four modes, frames cut short, and two engines talking to each other |
| Latency | 25 clock phases for each of seven load conditions |

The models on the other end of each wire do not share code with the programs.
`stream_programs.py` generates the programs.
