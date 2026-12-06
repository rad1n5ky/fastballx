"""Opcode histogram of a SPIR-V module, without a disassembler.

usage: py -3 -I tools/spv_ops.py <module.spv> [<top N>]

Prints the word count, the number of instructions, the most frequent opcodes, and the OpSwitch
statements with their case counts (large switches are the recompiler's indexed-register ladders,
see docs/handoff-movreld-switch.md).
"""
import struct
import sys
from collections import Counter

NAMES = {
    15: "OpEntryPoint", 54: "OpFunction", 57: "OpFunctionCall", 59: "OpVariable", 61: "OpLoad",
    62: "OpStore", 65: "OpAccessChain", 79: "OpVectorShuffle", 80: "OpCompositeConstruct",
    81: "OpCompositeExtract", 82: "OpCompositeInsert", 109: "OpConvertFToU", 110: "OpConvertFToS",
    111: "OpConvertSToF", 112: "OpConvertUToF", 124: "OpBitcast", 128: "OpIAdd", 129: "OpFAdd",
    130: "OpISub", 131: "OpFSub", 132: "OpIMul", 133: "OpFMul", 136: "OpFDiv", 148: "OpDot",
    164: "OpLogicalEqual", 166: "OpLogicalOr", 167: "OpLogicalAnd", 168: "OpLogicalNot",
    169: "OpSelect", 170: "OpIEqual", 171: "OpINotEqual", 172: "OpUGreaterThan",
    174: "OpUGreaterThanEqual", 176: "OpULessThan", 178: "OpULessThanEqual", 180: "OpFOrdEqual",
    184: "OpFOrdLessThan", 186: "OpFOrdGreaterThan", 190: "OpFOrdGreaterThanEqual",
    194: "OpShiftRightLogical", 195: "OpShiftRightArithmetic", 196: "OpShiftLeftLogical",
    197: "OpBitwiseOr", 198: "OpBitwiseXor", 199: "OpBitwiseAnd", 200: "OpNot",
    201: "OpBitFieldInsert", 202: "OpBitFieldSExtract", 203: "OpBitFieldUExtract", 224: "OpControlBarrier",
    225: "OpMemoryBarrier", 245: "OpPhi", 246: "OpLoopMerge", 247: "OpSelectionMerge", 248: "OpLabel",
    249: "OpBranch", 250: "OpBranchConditional", 251: "OpSwitch", 253: "OpReturn", 12: "OpExtInst",
    234: "OpAtomicIAdd", 227: "OpAtomicLoad", 228: "OpAtomicStore", 337: "OpGroupNonUniformElect",
    4421: "OpSubgroupBallotKHR", 349: "OpGroupNonUniformBroadcastFirst", 339: "OpGroupNonUniformBallot",
}


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    data = open(sys.argv[1], "rb").read()
    top = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    words = struct.unpack("<%dI" % (len(data) // 4), data)
    ops = Counter()
    switches = []
    i = 5
    count = 0
    while i < len(words):
        word_count = words[i] >> 16
        opcode = words[i] & 0xFFFF
        if word_count == 0:
            sys.exit("malformed instruction at word %d" % i)
        ops[opcode] += 1
        if opcode == 251:
            switches.append((word_count - 3) // 2)
        count += 1
        i += word_count
    print("%d words, %d instructions" % (len(words), count))
    for opcode, n in ops.most_common(top):
        print("%8d  %s" % (n, NAMES.get(opcode, "op%d" % opcode)))
    if switches:
        sizes = Counter(switches)
        print("OpSwitch: %d statements, cases per statement: %s" %
              (len(switches), ", ".join("%d x%d" % (k, v) for k, v in sorted(sizes.items()))))


if __name__ == "__main__":
    main()
