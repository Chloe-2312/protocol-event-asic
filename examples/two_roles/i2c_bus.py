"""Bus monitor and controller model for I2C, independent of the chip programs."""


class Monitor:
    """Decode SCL (bit 7) and SDA (bit 0) without knowing either program."""

    def __init__(self):
        self.last = (1, 1)
        self.text = []
        self.bits = []
        self.rises = []
        self.t = 0

    def see(self, bus):
        self.t += 1
        scl, sda = bus >> 7 & 1, bus & 1
        was_scl, was_sda = self.last
        if scl and was_scl and sda != was_sda:
            assert len(self.bits) <= 1, "SDA moved while SCL was high"
            self.text.append("P" if sda else "S")
            self.bits = []
        elif scl and not was_scl:
            self.bits.append(sda)
            self.rises.append(self.t)
        elif was_scl and not scl and len(self.bits) == 9:
            self.text.append(f"{int(''.join(map(str, self.bits[:8])), 2):02X}{'N' if self.bits[8] else 'A'}")
            self.bits = []
        self.last = scl, sda


class I2cController:
    """Independent open-drain controller that honours clock stretching."""

    def __init__(self, w, lo, hi):
        self.w, self.lo, self.hi = w, lo, hi

    async def put(self, scl, sda, n):
        self.w.external = ((not scl) << 7 | (not sda), 0)
        await self.w.tick(1)
        while scl and not self.w.bus >> 7:
            await self.w.tick(1)
        await self.w.tick(n - 1)
        return self.w.bus & 1

    async def start(self):
        await self.put(0, 1, self.lo) if self.active else None
        await self.put(1, 1, self.hi)
        await self.put(1, 0, self.hi)
        self.active = True

    async def bit(self, b):
        await self.put(0, b, self.lo)
        return await self.put(1, b, self.hi)

    async def write(self, byte):
        for i in range(7, -1, -1):
            await self.bit(byte >> i & 1)
        return not await self.bit(1)

    async def read(self, last):
        v = 0
        for _ in range(8):
            v = v << 1 | await self.bit(1)
        await self.bit(int(last))
        return v

    async def stop(self):
        await self.put(0, 0, self.lo)
        await self.put(1, 0, self.hi)
        await self.put(1, 1, self.hi)

    async def transfer(self, address, register, *, data=None, count=0):
        self.active = False
        await self.start()
        acks = [await self.write(address << 1)]
        got = []
        if acks[-1]:
            acks.append(await self.write(register))
        if all(acks) and data is not None:
            for b in data:
                acks.append(await self.write(b))
        elif all(acks):
            await self.start()
            acks.append(await self.write(address << 1 | 1))
            got = [await self.read(i == count - 1) for i in range(count)]
        await self.stop()
        return acks, got
