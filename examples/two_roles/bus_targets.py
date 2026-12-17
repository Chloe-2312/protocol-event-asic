"""Play an SPI or I2C target. 20 MHz, frozen 3551ad5 instruction set.

The pins match the controller programs in examples/protocols, so two chips
can be wired pin to pin.
"""


def spi_target(mode, reply):
    """One MSB-first byte. MOSI/SCK/MISO/CS_n = UIO0/1/2/3. Received byte in R1.

    reply=None leaves MISO undriven until the run limit. Deselecting the chip in the middle of a byte reports FAULT.
    """
    if mode not in range(4):
        raise ValueError("choose mode 0..3")
    if reply is None:
        return ["DIR 0", "mute:", "WAIT 255", "JMP mute"]
    idle, phase = divmod(mode, 2)
    out = [(reply >> i & 1) << 2 for i in range(7, -1, -1)]

    def wait(tag, level):
        p = [f"{tag}:", "READ R2", "MOV R3, R2", "ANDI R3, 8", "JNZ R3, abort", "ANDI R2, 2"]
        return p + ([f"JNZ R2, {tag}_seen", f"JMP {tag}", f"{tag}_seen:"] if level else [f"JNZ R2, {tag}"])

    p = [f"; SPI target, mode {mode}. Drive MISO only while selected.", f"SET {out[0]}", "DIR 0",
         "arm:", "READ R2", "ANDI R2, 8", "JNZ R2, select", "JMP arm",
         "select:", "READ R2", "ANDI R2, 8", "JNZ R2, select", "DIR 4"]
    for i in range(8):
        if phase:  # CPHA=1 changes data on the leading edge.
            p += [*wait(f"lead{i}", 1 - idle), f"SET {out[i]}"]
        p += [*wait(f"sample{i}", 1 - idle if not phase else idle), "READ R2", "SHL R1", "ANDI R2, 1",
              f"JNZ R2, one{i}", f"JMP next{i}", f"one{i}:", "ADDI R1, 1", f"next{i}:"]
        if not phase and i < 7:
            p += [*wait(f"trail{i}", idle), f"SET {out[i+1]}"]
    return p + ["release:", "READ R2", "ANDI R2, 8", "JNZ R2, done", "JMP release", "done:", "HALT",
                "abort:", "FAULT"]


def spi_target_fast(mode, reply):
    """Two MSB-first bytes while CS_n stays low, up to 1 MHz. Same pins.

    Received bytes in R1 and R0. CS_n is checked only after the last bit, so
    an aborted transfer ends at the run limit. Use spi_target to detect it.
    """
    if mode not in range(4) or len(reply) != 2:
        raise ValueError("choose mode 0..3 and two reply bytes")
    idle, phase = divmod(mode, 2)
    out = [(byte >> i & 1) << 2 for byte in reply for i in range(7, -1, -1)]

    def wait(tag, level):
        p = [f"{tag}:", "READ R2", "ANDI R2, 2"]
        return p + ([f"JNZ R2, {tag}_seen", f"JMP {tag}", f"{tag}_seen:"] if level else [f"JNZ R2, {tag}"])

    p = [f"; Fast SPI target, mode {mode}, two bytes.", f"SET {out[0]}", "DIR 0",
         "arm:", "READ R2", "ANDI R2, 8", "JNZ R2, select", "JMP arm",
         "select:", "READ R2", "ANDI R2, 8", "JNZ R2, select", "DIR 4"]
    for i, level in enumerate(out):
        reg = "R1" if i < 8 else "R0"
        if phase:
            p += [*wait(f"lead{i}", 1 - idle), f"SET {level}"]
        p += [*wait(f"sample{i}", idle if phase else 1 - idle), "READ R2", f"SHL {reg}", "ANDI R2, 1",
              f"JNZ R2, one{i}", f"JMP next{i}", f"one{i}:", f"ADDI {reg}, 1", f"next{i}:"]
        if not phase and i < 15:
            p += [*wait(f"trail{i}", idle), f"SET {out[i+1]}"]
    return p + ["release:", "READ R2", "ANDI R2, 8", "JNZ R2, done", "JMP release", "done:", "HALT"]


def i2c_target(address, register, reply=(0xff, 0xff), *, stretch=False, hang=False, serve=False):
    """One register of one or two bytes, SCL/SDA = UIO7/0. Set open-drain mask 0x81.

    Answers one addressed write or combined read, then completes at STOP.
    A written byte is in R1 and the last written byte in R0. Other addresses
    are ignored. An unknown register is not acknowledged and reports FAULT.
    stretch holds SCL low while the program works, as needed at 400 kHz.
    hang holds SCL low after the address until the run limit.
    serve returns to idle after every transfer until the run limit. The host can
    read R1 and R0 meanwhile. R1 keeps the first byte of the last write.
    """
    if address not in range(8, 0x78):
        raise ValueError("use a non-reserved 7-bit address")
    low = ["SET 1"] if stretch else []  # SCL held, SDA released.

    def high(tag):
        return [f"{tag}:", "READ R2", "ANDI R2, 128", f"JNZ R2, {tag}_up", f"JMP {tag}", f"{tag}_up:"]

    def fall(tag):
        return [f"{tag}:", "READ R2", "ANDI R2, 128", f"JNZ R2, {tag}", *low]

    def equal(value, otherwise):
        return ["MOV R2, R0", f"ADDI R2, {256 - value}", f"JNZ R2, {otherwise}"]

    return [
        f"; I2C target 0x{address:02X}, register 0x{register:02X}.",
        "SET 129", "DIR 129",
        "; START is SDA falling while SCL stays high.",
        "idle:", "SET 129", "READ R2", "ANDI R2, 129", "ADDI R2, 127", "JNZ R2, idle",
        "armed:", "READ R2", "ANDI R2, 129", "ADDI R2, 128", "JNZ R2, waiting", "JMP start",
        "waiting:", "ANDI R2, 128", "JNZ R2, idle", "JMP armed",
        "; R3 counts received bits. A repeated START moves it to 64.",
        "start:", "MOVI R3, 0", "JMP first", "restart:", "MOVI R3, 64",
        *fall("first"),
        "bit:", "SET 129", *high("rise"),
        "READ R2", "ANDI R2, 1", "JNZ R2, one",
        "zero:", "READ R2", "ANDI R2, 129", "ADDI R2, 127", "JNZ R2, zero_on", "JMP idle" if serve else "HALT",  # SDA rose: STOP.
        "zero_on:", "ADDI R2, 1", "JNZ R2, zero_end", "JMP zero",
        "zero_end:", *low, "SHL R0", "JMP count",
        "one:", "READ R2", "ANDI R2, 129", "ADDI R2, 128", "JNZ R2, one_on", "JMP restart",
        "one_on:", "ANDI R2, 128", "JNZ R2, one_end", "JMP one",
        "one_end:", *low, "SHL R0", "ADDI R0, 1",
        "count:", "ADDI R3, 1", "MOV R2, R3", "ANDI R2, 7", "JNZ R2, bit",
        "; A byte is complete: write address, register, data, data or read address.",
        "MOV R2, R3", "ADDI R2, 248", "JNZ R2, not_address", *equal(address << 1, "idle"), "JMP ack",
        "not_address:", "ADDI R2, 248", "JNZ R2, not_register", *equal(register, "refuse"), "JMP ack",
        "not_register:", "ADDI R2, 248", "JNZ R2, not_data", "MOV R1, R0", "JMP ack",
        "not_data:", "ADDI R2, 248", "JNZ R2, not_second", "JMP ack",
        "not_second:", "ADDI R2, 216", "JNZ R2, refuse", *equal(address << 1 | 1, "idle"),
        "ack:", *(["SET 1", "hold:", "JMP hold"] if hang else
                  [*(["SET 0"] if stretch else []), "SET 128"]),
        *high("ack_rise"), *fall("ack_fall"),
        "MOV R2, R3", "ADDI R2, 184", "JNZ R2, bit",
        f"MOVI R0, {reply[0]}",
        "send:", "MOVI R3, 8",
        "send_bit:", "MOV R2, R0", "ANDI R2, 128", "JNZ R2, send_one",
        *(["SET 0"] if stretch else []), "SET 128", "JMP sent", "send_one:", "SET 129", "sent:",
        *high("send_rise"), *fall("send_fall"), "SHL R0", "ADDI R3, 255", "JNZ R3, send_bit",
        "SET 129", *high("reply_rise"), "READ R2", "ANDI R2, 1", "JNZ R2, last",
        *fall("more"), f"MOVI R0, {reply[-1]}", "JMP send",
        "last:", *fall("last_fall"), "JMP bit",
        "refuse:", "JMP idle" if serve else "FAULT",
    ]
