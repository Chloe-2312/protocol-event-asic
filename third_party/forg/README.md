The [active protocol engine](../../src/event_protocol_engine.v) adapts
instruction execution from `src/protocol_engine.v` in
[`yibeizzZZ/FoRG-protocol-emulator`](https://github.com/yibeizzZZ/FoRG-protocol-emulator/tree/b027c8ffaded2337e71058af6655c95ea1ec44c2).
The active engine adds host-loadable instruction memory, a wall-clock timeout,
and integration with independent event control. The original engine's source
hash is recorded in [provenance.json](provenance.json).

The upstream [ISA document](isa-v0.1.md) and Apache-2.0 [license](LICENSE)
are included here.
