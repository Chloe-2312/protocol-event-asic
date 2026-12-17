"""Programs for both sides of the wire. 20 MHz, frozen 3551ad5 instruction set."""

BIT = 174  # 115200 baud


def delay(clocks):
    while clocks > 0:
        n = min(256, clocks)
        yield f"WAIT {n-1}"
        clocks -= n


def id_receiver():
    """Three back-to-back 8N1 bytes on UIO0. Results in R1, R2, R3."""
    p = ["DIR 0", "idle:", "READ R0", "ANDI R0, 1", "JNZ R0, first", "JMP idle", "first:"]
    for k in (1, 2, 3):
        p += [f"start{k}:", "READ R0", "ANDI R0, 1", f"JNZ R0, start{k}", *delay(BIT * 3 // 2 - 6)]
        for i in range(8):
            t = f"b{k}_{i}"
            p += ["READ R0", f"SHR R{k}", "ANDI R0, 1", f"JNZ R0, {t}_one", f"JMP {t}_next",
                  f"{t}_one:", f"ADDI R{k}, 128", f"{t}_next:", *delay(BIT - 5)]
        p += ["READ R0", "ANDI R0, 1", f"JNZ R0, stop{k}", "FAULT", f"stop{k}:"]
    return p + ["HALT"]


def wait_loop(units):
    """About 258 clocks per unit."""
    return [] if not units else [f"MOVI R1, {units}", "late:", "WAIT 255", "ADDI R1, 255", "JNZ R1, late"]


def id_source(text, *, late=0, bad_stop=False):
    """Play the code reader. A high level on UIO0 requests an ID on UIO1."""
    p = ["SET 2", "DIR 2", "request:", "READ R0", "ANDI R0, 1", "JNZ R0, reply", "JMP request", "reply:"]
    p += wait_loop(late)
    if text is None:  # Present on the wire but silent.
        return p + ["mute:", "WAIT 255", "JMP mute"]
    for n, byte in enumerate(text):
        stop = int(not (bad_stop and n == 1))
        for level in [0] + [byte >> i & 1 for i in range(8)] + [stop]:
            p += [f"SET {2*level}", f"WAIT {BIT-2}"]
    return p + ["SET 2", "WAIT 50", "HALT"]


def scale_source(sample, *, late=0):
    """Play the HX711 digital side. DOUT on UIO0, PD_SCK on UIO4."""
    p = ["SET 1", "DIR 1", *wait_loop(late)]
    if sample is None:
        return p + ["mute:", "WAIT 255", "JMP mute"]
    p += ["SET 0"]
    for k, byte in enumerate(sample.to_bytes(3, "big")):
        p += [f"MOVI R0, {byte}", "MOVI R1, 8", f"rise{k}:", "READ R2", "ANDI R2, 16",
              f"JNZ R2, put{k}", f"JMP rise{k}", f"put{k}:", "MOV R3, R0", "ANDI R3, 128",
              f"JNZ R3, one{k}", "SET 0", f"JMP sent{k}", f"one{k}:", "SET 1", f"sent{k}:", "SHL R0",
              f"fall{k}:", "READ R2", "ANDI R2, 16", f"JNZ R2, fall{k}", "ADDI R1, 255", f"JNZ R1, rise{k}"]
    return p + ["last:", "READ R2", "ANDI R2, 16", "JNZ R2, done", "JMP last", "done:", "SET 1", "WAIT 20", "HALT"]
