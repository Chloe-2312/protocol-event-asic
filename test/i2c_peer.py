"""Small synchronous I2C target model used by the event-control tests."""


class Peer:
    def __init__(self, ack=True, stretch=0, rise_delay=0):
        self.ack = ack
        self.stretch = stretch
        self.rise_delay = rise_delay
        self.sda_low = False
        self.sda_until = 0
        self.stuck_scl = False
        self.stuck_sda = False
        self.hang_on_fall = False
        self.until = 0
        self.master_low = False
        self.scl = self.sda = 1
        self.drive_ack = False
        self.active = None
        self.frames = []
        self.edge = 0

    def resolve(self, oe, edge):
        self.edge = edge
        master_low = bool(oe & 1)
        if self.master_low and not master_low and self.active is not None and self.stretch:
            self.until = edge + self.stretch
        self.master_low = master_low
        scl = int(not (master_low or self.stuck_scl or edge < self.until))
        want_low = bool((oe & 2) or self.stuck_sda or self.drive_ack)
        if self.sda_low and not want_low:
            self.sda_until = edge + self.rise_delay
        self.sda_low = want_low
        sda = int(not (want_low or edge < self.sda_until))
        if self.scl == scl == 1 and self.sda != sda:
            if not sda:
                self.active = dict(start=edge, bits=[], ack=None, stop=None, rises=0)
                self.drive_ack = False
            elif self.active is not None:
                self.active["stop"] = edge
                self.frames.append(self.active)
                self.active = None
                self.drive_ack = False
        if self.active is not None and self.scl != scl:
            frame = self.active
            if not scl:
                if self.hang_on_fall:
                    self.stuck_scl = True
                if frame["rises"] == 8:
                    address = sum(bit << (7 - i) for i, bit in enumerate(frame["bits"]))
                    self.drive_ack = self.ack and address == 0xA0
                elif frame["rises"] >= 9:
                    self.drive_ack = False
            else:
                frame["rises"] += 1
                if frame["rises"] <= 8:
                    frame["bits"].append(sda)
                elif frame["rises"] == 9:
                    frame["ack"] = not bool(sda)
        self.scl, self.sda = scl, sda
        return scl, sda
