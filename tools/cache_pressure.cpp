// cache_pressure.exe <MiB> <threads> <seconds>: reads and writes a buffer in random order, so that the processor's shared
// cache and its memory are as busy as in a match. A replay has them to itself: there a draw of the crowd view costs the
// command thread 3.2 us, beside this program with 128 MiB and 2 threads 3.8-4.3, in a match 4.5 (docs/frame-replay.md).
// The threads stay off logical processors 8 and 9, the command thread's core. Control run: 1 MiB (the same processor
// time, but in the threads' own caches).
//
// Build: toolchain/mingw64/bin/g++ -O2 -std=c++20 -static tools/cache_pressure.cpp -o work/tools/cache_pressure.exe
// tools/replay.sh starts it with PRESSURE=<MiB>:<threads>.
#include <windows.h>

#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>

int main(int argc, char** argv) {
	const size_t   mib     = argc > 1 ? std::strtoull(argv[1], nullptr, 10) : 128;
	const unsigned threads = argc > 2 ? std::strtoul(argv[2], nullptr, 10) : 2;
	const uint64_t seconds = argc > 3 ? std::strtoull(argv[3], nullptr, 10) : 10;
	if (mib == 0 || threads == 0 || threads > 8) {
		std::printf("usage: cache_pressure <MiB> <threads, 1-8> <seconds>\n");
		return 2;
	}
	constexpr unsigned    processors[] = {0, 2, 4, 6, 10, 1, 3, 5};
	const auto            end          = GetTickCount64() + seconds * 1000u;
	std::atomic<uint64_t> total {0};
	std::vector<std::thread> workers;
	for (unsigned i = 0; i < threads; i++) {
		workers.emplace_back([&, i] {
			SetThreadAffinityMask(GetCurrentThread(), DWORD_PTR {1} << processors[i]);
			const size_t lines = (mib << 20u) / 64u / threads;
			auto*        data  = static_cast<volatile uint64_t*>(
                VirtualAlloc(nullptr, lines * 64u, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
			if (data == nullptr) {
				return;
			}
			uint64_t x = 88172645463325252ull + i;
			uint64_t n = 0;
			while (GetTickCount64() < end) {
				for (int k = 0; k < 4096; k++) {
					x ^= x << 13u;
					x ^= x >> 7u;
					x ^= x << 17u;
					data[(x % lines) * 8u] = data[(x % lines) * 8u] + 1u;
				}
				n += 4096;
			}
			total += n;
		});
	}
	for (auto& worker: workers) {
		worker.join();
	}
	std::printf("cache_pressure: %.0f million cache lines a second\n",
	            static_cast<double>(total.load()) / 1e6 / static_cast<double>(seconds));
	return 0;
}
