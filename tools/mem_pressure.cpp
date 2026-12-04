// mem_pressure <GiB> <seconds>: allocates <GiB> of private memory and keeps touching every page for
// <seconds>, so Windows has to trim other processes' working sets. A test aid for the "slow page
// protection" state of the Kyty hybrid (docs/port-notes.md, 2026-12-04): does memory pressure make the
// game's VirtualProtect calls slow? Prints the free physical memory every 5 s.
// Build: toolchain/mingw64/bin/g++ -O2 -o work/tools/mem_pressure.exe tools/mem_pressure.cpp
#include <windows.h>

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>

int main(int argc, char** argv) {
	if (argc < 3) {
		std::fprintf(stderr, "usage: mem_pressure <GiB> <seconds>\n");
		return 2;
	}
	const double gib     = std::atof(argv[1]);
	const int    seconds = std::atoi(argv[2]);
	const size_t chunk   = size_t {256} << 20;
	const size_t total   = static_cast<size_t>(gib * 1024.0 * 1024.0 * 1024.0);
	std::vector<unsigned char*> blocks;
	for (size_t done = 0; done < total; done += chunk) {
		auto* p = static_cast<unsigned char*>(
		    VirtualAlloc(nullptr, chunk, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
		if (p == nullptr) {
			std::printf("allocation stopped at %.1f GiB\n", static_cast<double>(done) / (1 << 30));
			break;
		}
		blocks.push_back(p);
	}
	std::printf("allocated %.1f GiB\n", static_cast<double>(blocks.size() * chunk) / (1 << 30));
	std::fflush(stdout);
	const auto start = std::chrono::steady_clock::now();
	auto       last  = start;
	unsigned   value = 1;
	while (std::chrono::steady_clock::now() - start < std::chrono::seconds(seconds)) {
		for (auto* p: blocks) {
			for (size_t offset = 0; offset < chunk; offset += 4096) {
				p[offset] = static_cast<unsigned char>(value);
			}
			const auto now = std::chrono::steady_clock::now();
			if (now - last >= std::chrono::seconds(5)) {
				MEMORYSTATUSEX status {};
				status.dwLength = sizeof(status);
				GlobalMemoryStatusEx(&status);
				std::printf("t+%lld s: free physical %.2f GiB\n",
				            static_cast<long long>(
				                std::chrono::duration_cast<std::chrono::seconds>(now - start).count()),
				            static_cast<double>(status.ullAvailPhys) / (1 << 30));
				std::fflush(stdout);
				last = now;
			}
			if (now - start >= std::chrono::seconds(seconds)) {
				break;
			}
		}
		value++;
	}
	for (auto* p: blocks) {
		VirtualFree(p, 0, MEM_RELEASE);
	}
	return 0;
}
