import struct
import sys

SELF_MAGIC = 0x1D3D154F
ELF_MAGIC = b"\x7fELF"


class SceElf:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = f.read()
        d = self.data
        magic = struct.unpack_from("<I", d, 0)[0]
        self.segment_base = {}
        if magic == SELF_MAGIC:
            count = struct.unpack_from("<H", d, 0x18)[0]
            records = [struct.unpack_from("<QQQQ", d, 0x20 + i * 0x20) for i in range(count)]
            self.elf_off = 0x20 + count * 0x20
            for flags, offset, filesz, memsz in records:
                if flags & 0x800:
                    if flags & 0x2 or flags & 0x8:
                        raise ValueError("encrypted or compressed segment")
                    self.segment_base[(flags >> 20) & 0xFFF] = offset
        elif d[:4] == ELF_MAGIC:
            self.elf_off = 0
        else:
            raise ValueError("not a SELF or ELF")
        e = self.elf_off
        if d[e:e + 4] != ELF_MAGIC:
            raise ValueError("no inner ELF")
        (self.e_type, _, _, self.e_entry, self.e_phoff, _, _, _, self.e_phentsize, self.e_phnum) = struct.unpack_from(
            "<HHIQQQIHHH", d, e + 0x10)
        self.phdrs = []
        for i in range(self.e_phnum):
            p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from(
                "<IIQQQQQQ", d, e + self.e_phoff + i * self.e_phentsize)
            self.phdrs.append(dict(index=i, type=p_type, flags=p_flags, offset=p_offset, vaddr=p_vaddr,
                                   filesz=p_filesz, memsz=p_memsz, align=p_align))
        self.is_self = magic == SELF_MAGIC

    def read_off(self, off, size):
        if not self.is_self:
            return self.data[off:off + size]
        for p in self.phdrs:
            if p["filesz"] and p["offset"] <= off and off + size <= p["offset"] + p["filesz"]:
                base = self.segment_base.get(p["index"])
                if base is not None:
                    start = base + off - p["offset"]
                    return self.data[start:start + size]
        raise KeyError("file offset 0x%x not backed by a segment" % off)

    def read_va(self, va, size):
        for p in self.phdrs:
            if p["type"] == 1 and p["vaddr"] <= va and va + size <= p["vaddr"] + p["filesz"]:
                return self.read_off(p["offset"] + va - p["vaddr"], size)
        raise KeyError("va 0x%x not in a load segment" % va)

    def dynamic(self):
        for p in self.phdrs:
            if p["type"] == 2:
                raw = self.read_off(p["offset"], p["filesz"])
                return [struct.unpack_from("<qQ", raw, i) for i in range(0, len(raw) - 15, 16)]
        return []


if __name__ == "__main__":
    elf = SceElf(sys.argv[1])
    print("type 0x%x entry 0x%x self=%s" % (elf.e_type, elf.e_entry, elf.is_self))
    for p in elf.phdrs:
        print("  %2d type 0x%08x flags %x off 0x%x va 0x%x filesz 0x%x memsz 0x%x backed=%s" % (
            p["index"], p["type"], p["flags"], p["offset"], p["vaddr"], p["filesz"], p["memsz"],
            p["index"] in elf.segment_base))
    tags = {}
    for tag, val in elf.dynamic():
        tags.setdefault(tag & 0xFFFFFFFFFFFFFFFF, []).append(val)
    for tag in sorted(tags):
        vals = tags[tag]
        print("  tag 0x%x x%d first 0x%x" % (tag, len(vals), vals[0]))
