"""Programs for the multi-engine chip at 20 MHz. They use LD, ST, PUT and GET."""
import importlib.util
from pathlib import Path
_spec = importlib.util.spec_from_file_location("protocol_programs", Path(__file__).resolve().parents[1] / "protocols" / "programs.py")
_base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_base)
delay, spi, uart_rx = _base.delay, _base.spi, _base.uart_rx


def uart_stream_rx(to, baud=115200):
    """8N1 on program pin 0. Send every byte to another engine. A framing error is a FAULT."""
    p = uart_rx(baud)
    assert p[-1] == "HALT"
    return [*p[:-1], f"PUT {to}, R1", "MOVI R3, 8", "JMP idle"]


def spi_stream(mode, source, sink):
    """Controller, MOSI/SCK/MISO/CS_n = program pins 0/1/2/3. One frame per byte from
    `source`. The byte read back goes to `sink`."""
    p = spi(mode, 0)
    load = p.index("MOVI R0, 0")
    select = p.index("WAIT 7") + 1              # CS_n falls here.
    p[load] = "NOP"
    assert p[-1] == "HALT"
    return [*p[:select], "byte:", f"GET R0, {source}", *p[select:-1], f"PUT {sink}, R1", "JMP byte"]


def _uart_byte(bit):
    """Send R0 on program pin 1. Uses R1 and R3."""
    return ["SET 0", *delay(bit - 5), "MOVI R3, 8",
            "bit:", "MOV R1, R0", "ANDI R1, 1", "SHL R1", "OUT R1", "SHR R0", "ADDI R3, 255",
            *delay(bit - 7), "JNZ R3, bit", "WAIT 2", "SET 2", *delay(bit)]


def uart_stream_tx(source, bit=174):
    """8N1 on program pin 1. Send every byte that arrives from another engine."""
    return ["SET 2", "DIR 2", "byte:", f"GET R0, {source}", *_uart_byte(bit), "JMP byte"]


def uart_memory_tx(length, bit=174):
    """8N1 on program pin 1. Send `length` bytes (1 to 256) from data memory bank 0."""
    return ["SET 2", "DIR 2", "byte:", "LD R0, [R2+]", *_uart_byte(bit),
            "MOV R1, R2", f"ADDI R1, {-length % 256}", "JNZ R1, byte", "HALT"]


def i2c_memory(address, *, stretch=False):
    """A 256-byte I2C memory. SCL/SDA = program pins 7/0, open drain.

    Reads and writes of any length with address auto-increment, as in a serial
    EEPROM. The contents are data memory bank 0, so the host can change them
    while the program runs. Other bus addresses are ignored. Runs until the limit.
    stretch holds SCL low while the program works, as needed at 400 kHz.
    """
    low = ["SET 1"] if stretch else []

    def high(tag):
        return [f"{tag}:", "READ R2", "ANDI R2, 128", f"JNZ R2, {tag}_up", f"JMP {tag}", f"{tag}_up:"]

    def fall(tag):
        return [f"{tag}:", "READ R2", "ANDI R2, 128", f"JNZ R2, {tag}", *low]

    return [
        "; R0 byte, R1 memory pointer, R3 received bits (bit 6: read transfer).",
        "SET 129", "DIR 129",
        "idle:", "SET 129", "READ R2", "ANDI R2, 129", "ADDI R2, 127", "JNZ R2, idle",
        "armed:", "READ R2", "ANDI R2, 129", "ADDI R2, 128", "JNZ R2, waiting", "JMP start",
        "waiting:", "ANDI R2, 128", "JNZ R2, idle", "JMP armed",
        "start:", "MOVI R3, 0", *fall("first"),
        "bit:", "SET 129", *high("rise"), "READ R2", "ANDI R2, 1", "JNZ R2, one",
        "zero:", "READ R2", "ANDI R2, 129", "ADDI R2, 127", "JNZ R2, zero_on", "JMP idle",  # STOP
        "zero_on:", "ADDI R2, 1", "JNZ R2, zero_end", "JMP zero",
        "zero_end:", *low, "SHL R0", "JMP count",
        "one:", "READ R2", "ANDI R2, 129", "ADDI R2, 128", "JNZ R2, one_on", "JMP start",  # START
        "one_on:", "ANDI R2, 128", "JNZ R2, one_end", "JMP one",
        "one_end:", *low, "SHL R0", "ADDI R0, 1",
        "count:", "ADDI R3, 1", "MOV R2, R3", "ANDI R2, 7", "JNZ R2, bit",
        "MOV R2, R3", "ADDI R2, 248", "JNZ R2, not_address",
        "MOV R2, R0", f"ADDI R2, {-(address << 1) % 256}", "JNZ R2, not_write", "JMP ack",
        "not_write:", "ADDI R2, 255", "JNZ R2, idle", "MOVI R3, 64", "JMP ack",
        "not_address:", "ADDI R2, 248", "JNZ R2, data", "MOV R1, R0", "JMP ack",
        "data:", "ST [R1+], R0", "MOVI R3, 16",
        "ack:", *(["SET 0"] if stretch else []), "SET 128", *high("ack_rise"), *fall("ack_fall"),
        "MOV R2, R3", "ANDI R2, 64", "JNZ R2, send", "JMP bit",
        "send:", "LD R0, [R1+]", "MOVI R3, 8",
        "send_bit:", "MOV R2, R0", "ANDI R2, 128", "JNZ R2, send_one",
        *(["SET 0"] if stretch else []), "SET 128", "JMP sent", "send_one:", "SET 129", "sent:",
        *high("send_rise"), *fall("send_fall"), "SHL R0", "ADDI R3, 255", "JNZ R3, send_bit",
        "SET 129", *high("reply_rise"), "READ R2", "ANDI R2, 1", "JNZ R2, last",
        *fall("more"), "JMP send", "last:", *fall("last_fall"), "JMP bit",
    ]


def spi_shift_controller(mode, length, half=3):
    """Exchange `length` bytes of data memory in one frame, then HALT.

    Sends bank 0 and stores the replies in bank 1. SCK half period in clocks, 3 or more.
    """
    idle = (mode >> 1) << 1
    return [f"SET {8 | idle}", "DIR 11", f"MOVI R1, {half - 3}", "WAIT 7", f"SET {idle}", "WAIT 3",
            "byte:", "LD R0, [R2]", f"SFT R0, R1, {4 | mode}", "ST [R2+], R0, 1",
            "MOV R3, R2", f"ADDI R3, {-length % 256}", "JNZ R3, byte", "WAIT 7", f"SET {8 | idle}", "HALT"]


def spi_memory(mode):
    """A 256-byte SPI memory on data memory bank 0, as a target.

    03 address: read any number of bytes. 02 address: write any number.
    MISO is driven only while CS_n is low. Runs until the limit.
    """
    return ["idle:", "DIR 0", "wait:", "READ R2", "ANDI R2, 8", "JNZ R2, wait", "DIR 4",
            f"SFT R0, R2, {mode}", "ADDI R0, 253", "JNZ R0, other", f"SFT R1, R2, {mode}",
            "read:", "LD R0, [R1+]", f"SFT R0, R2, {mode}", "JNZ R2, read", "JMP idle",
            "other:", "ADDI R0, 1", "JNZ R0, ignore", f"SFT R1, R2, {mode}",
            "write:", f"SFT R0, R2, {mode}", "ADDI R2, 248", "JNZ R2, end", "ST [R1+], R0", "JMP write",
            "ignore:", "DIR 0", "end:", "READ R2", "ANDI R2, 8", "JNZ R2, idle", "JMP end"]
