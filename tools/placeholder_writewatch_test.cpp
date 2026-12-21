// Can a placeholder reservation (as Kyty reserves the guest address space, memory.cpp) be replaced by
// private MEM_WRITE_WATCH memory at its fixed address, and does GetWriteWatch then see writes there?
// Proof A, docs/cp-coherence.md.
//
// Build: toolchain/mingw64/bin/g++ -O2 -std=c++20 tools/placeholder_writewatch_test.cpp -o work/tools/placeholder_writewatch_test.exe
// Run:   work/tools/placeholder_writewatch_test.exe

#include <windows.h>

#include <cstdint>
#include <cstdio>

#ifndef MEM_RESERVE_PLACEHOLDER
#define MEM_RESERVE_PLACEHOLDER 0x00040000
#endif
#ifndef MEM_REPLACE_PLACEHOLDER
#define MEM_REPLACE_PLACEHOLDER 0x00004000
#endif
#ifndef MEM_PRESERVE_PLACEHOLDER
#define MEM_PRESERVE_PLACEHOLDER 0x00000002
#endif

using VirtualAlloc2Fn = PVOID(WINAPI*)(HANDLE, PVOID, SIZE_T, ULONG, ULONG, void*, ULONG);

int main() {
	auto* alloc2 = reinterpret_cast<VirtualAlloc2Fn>(
	    GetProcAddress(GetModuleHandleA("kernelbase.dll"), "VirtualAlloc2"));
	if (alloc2 == nullptr) {
		std::puts("no VirtualAlloc2");
		return 1;
	}
	const uint64_t total = 1ull << 30u; // a 1 GiB placeholder, as a guest block
	const uint64_t part  = 64ull << 20u; // the part made write-watched memory, in the middle
	auto*          base  = static_cast<uint8_t*>(
	    alloc2(GetCurrentProcess(), nullptr, total, MEM_RESERVE | MEM_RESERVE_PLACEHOLDER, PAGE_NOACCESS, nullptr, 0));
	if (base == nullptr) {
		std::printf("placeholder reserve failed: %lu\n", GetLastError());
		return 1;
	}
	uint8_t* target = base + (256ull << 20u);
	// Split the placeholder so [target, target + part) is a placeholder of its own.
	if (!VirtualFree(base, target - base, MEM_RELEASE | MEM_PRESERVE_PLACEHOLDER) ||
	    !VirtualFree(target, part, MEM_RELEASE | MEM_PRESERVE_PLACEHOLDER)) {
		std::printf("placeholder split failed: %lu\n", GetLastError());
		return 1;
	}
	auto* p = static_cast<uint8_t*>(alloc2(GetCurrentProcess(), target, part,
	                                       MEM_RESERVE | MEM_COMMIT | MEM_REPLACE_PLACEHOLDER | MEM_WRITE_WATCH,
	                                       PAGE_READWRITE, nullptr, 0));
	if (p != target) {
		std::printf("replace placeholder with MEM_WRITE_WATCH failed: %p, error %lu\n", static_cast<void*>(p),
		            GetLastError());
		return 1;
	}
	std::printf("write-watched private memory at the placeholder's address %p (+%llu MiB)\n",
	            static_cast<void*>(p), static_cast<unsigned long long>(part >> 20u));
	for (uint64_t off = 0; off < part; off += 4096) {
		p[off] = 1;
	}
	void*     found[64];
	ULONG_PTR count = 64;
	DWORD     gran  = 0;
	// A GetWriteWatch with reset resets only the pages it returns; ResetWriteWatch resets the range.
	ResetWriteWatch(p, part);
	GetWriteWatch(WRITE_WATCH_FLAG_RESET, p, part, found, &count, &gran);
	std::printf("after reset: %llu pages reported\n", static_cast<unsigned long long>(count));
	p[5 * 4096 + 7]  = 2;
	p[900 * 4096]    = 3;
	DWORD old        = 0;
	// Write-watch with protection on top (Kyty protects GPU-owned pages): a read-only page that is
	// made writable and written must still be reported.
	VirtualProtect(p + 2000 * 4096, 4096, PAGE_READONLY, &old);
	VirtualProtect(p + 2000 * 4096, 4096, PAGE_READWRITE, &old);
	p[2000 * 4096 + 1] = 4;
	count              = 64;
	if (GetWriteWatch(WRITE_WATCH_FLAG_RESET, p, part, found, &count, &gran) != 0) {
		std::printf("GetWriteWatch failed: %lu\n", GetLastError());
		return 1;
	}
	std::printf("after 3 writes: %llu pages reported:", static_cast<unsigned long long>(count));
	for (ULONG_PTR i = 0; i < count; i++) {
		std::printf(" +%llu", static_cast<unsigned long long>((static_cast<uint8_t*>(found[i]) - p) / 4096));
	}
	std::printf("\n%s\n", count == 3 ? "PASS" : "FAIL");
	return count == 3 ? 0 : 1;
}
