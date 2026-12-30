"""Model of the UART of spec section 2.4, one clock cycle at a time."""

from dataclasses import dataclass, field


@dataclass
class Request:
    write: bool
    addr: int  # in the 4 KiB of the UART
    data: int = 0
    strobe: int = 0


@dataclass
class UartModel:
    divisor: int = 22
    lcr: int = 0x03
    waiting: list[int] = field(default_factory=list)  # THR: at most one byte
    line: list[int] = field(default_factory=list)  # what is still to come of this byte
    sent: list[int] = field(default_factory=list)  # bytes that began, in order

    def read(self, addr: int) -> int:
        """The aligned word at the address."""
        dlab = self.lcr >> 7
        registers = {2: 0x01, 3: self.lcr}
        if dlab:
            registers |= {0: self.divisor & 0xFF, 1: self.divisor >> 8}
        registers[5] = 0x20 * (not self.waiting) + 0x40 * (not self.waiting and not self.line)
        base = addr & ~3
        return sum(registers.get(base + b, 0) << 8 * b for b in range(4))

    def write(self, addr: int, data: int, strobe: int) -> None:
        dlab = self.lcr >> 7  # from before the write, for all bytes
        for b in range(4):
            if not strobe >> b & 1:
                continue
            value = data >> 8 * b & 0xFF
            match (addr & ~3) + b, dlab:
                case 0, 0:
                    self.waiting = [value]
                case 0, 1:
                    self.divisor = self.divisor & 0xFF00 | value
                case 1, 1:
                    self.divisor = self.divisor & 0xFF | value << 8
                case 3, _:
                    self.lcr = value

    def step(self, request: Request | None) -> tuple[int | None, int]:
        """One clock edge. The answer (None without one) and the level of the line after it."""
        answer = self.read(request.addr) if request else None
        self.line = self.line[1:]
        if self.waiting and not self.line:
            byte = self.waiting.pop()
            self.sent.append(byte)
            bits = [0, *(byte >> n & 1 for n in range(8)), 1]
            self.line = [bit for bit in bits for _ in range(16 * max(1, self.divisor))]
        if request and request.write:
            self.write(request.addr, request.data, request.strobe)
        return answer, self.line[0] if self.line else 1
