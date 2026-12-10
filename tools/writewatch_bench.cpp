// Cost of Windows write-watch at MLB's sizes (docs/command-processor-rework.md, Part A).
//
// Build: toolchain/mingw64/bin/g++ -O2 -std=c++20 tools/writewatch_bench.cpp -o work/tools/writewatch_bench.exe
// Run:   work/tools/writewatch_bench.exe [GiB reserved=10] [GiB resident=4] [dirty pages=450] [window MiB=64]
//
// Reserves and commits <GiB reserved> of MEM_WRITE_WATCH memory in windows of <window MiB> (one allocation
// each, as Regaliant's mixed range does: the kernel serializes queries within one allocation), touches
// <GiB resident> of it (pages with page-table entries, as a running game has), then repeats: write <dirty
// pages> random 4 KiB pages, take the written pages of every window (GetWriteWatch with reset). Prints the
// take's cost (all windows; only windows with writes, when the caller knows them) and the per-write cost
// of the first write to a watched page after a reset (the soft fault that marks the page).

#include <windows.h>

#include <algorithm>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <vector>

namespace {

double NowUs() {
	return std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

double Percentile(std::vector<double> v, double q) {
	std::sort(v.begin(), v.end());
	return v[std::min(v.size() - 1, static_cast<size_t>(v.size() * q))];
}

} // namespace

int main(int argc, char** argv) {
	const double   reserved_gib = argc > 1 ? std::atof(argv[1]) : 10.0;
	const double   resident_gib = argc > 2 ? std::atof(argv[2]) : 4.0;
	const int      dirty_pages  = argc > 3 ? std::atoi(argv[3]) : 450;
	const uint64_t window       = (argc > 4 ? std::strtoull(argv[4], nullptr, 10) : 64ull) << 20u;
	const uint64_t reserved     = static_cast<uint64_t>(reserved_gib * (1ull << 30u)) / window * window;
	const uint64_t resident     = std::min<uint64_t>(static_cast<uint64_t>(resident_gib * (1ull << 30u)), reserved);
	const uint64_t windows      = reserved / window;

	std::vector<uint8_t*> bases;
	for (uint64_t w = 0; w < windows; w++) {
		auto* p = static_cast<uint8_t*>(
		    VirtualAlloc(nullptr, window, MEM_RESERVE | MEM_COMMIT | MEM_WRITE_WATCH, PAGE_READWRITE));
		if (p == nullptr) {
			std::printf("VirtualAlloc failed at window %llu: %lu\n", static_cast<unsigned long long>(w),
			            GetLastError());
			return 1;
		}
		bases.push_back(p);
	}
	const double touch_start = NowUs();
	for (uint64_t off = 0; off < resident; off += 4096) {
		bases[off / window][off % window] = 1;
	}
	std::printf("%llu windows of %llu MiB (%.1f GiB), %.1f GiB touched in %.0f ms\n",
	            static_cast<unsigned long long>(windows), static_cast<unsigned long long>(window >> 20u),
	            reserved / double(1ull << 30u), resident / double(1ull << 30u), (NowUs() - touch_start) / 1000.0);

	std::vector<void*> addresses(window / 4096);
	auto take = [&](uint8_t* base, uint64_t& found) {
		ULONG_PTR count = addresses.size();
		DWORD     granularity = 0;
		if (GetWriteWatch(WRITE_WATCH_FLAG_RESET, base, window, addresses.data(), &count, &granularity) != 0) {
			std::printf("GetWriteWatch failed: %lu\n", GetLastError());
			std::exit(1);
		}
		found += count;
	};
	uint64_t found = 0;
	for (auto* base: bases) {
		take(base, found); // start clean
	}

	std::mt19937_64       rng(1);
	std::vector<double>   all_us, touched_us, write_ns;
	const uint64_t        resident_pages = resident / 4096;
	for (int round = 0; round < 200; round++) {
		std::vector<uint64_t> pages(dirty_pages);
		for (auto& p: pages) {
			p = rng() % resident_pages;
		}
		std::vector<bool> written(windows, false);
		const double w0 = NowUs();
		for (auto p: pages) {
			bases[p * 4096 / window][(p * 4096) % window] += 1;
			written[p * 4096 / window] = true;
		}
		write_ns.push_back((NowUs() - w0) * 1000.0 / dirty_pages);
		found = 0;
		const double t0 = NowUs();
		if (round % 2 == 0) {
			for (auto* base: bases) {
				take(base, found);
			}
			all_us.push_back(NowUs() - t0);
		} else {
			for (uint64_t w = 0; w < windows; w++) {
				if (written[w]) {
					take(bases[w], found);
				}
			}
			touched_us.push_back(NowUs() - t0);
		}
	}
	std::printf("take of all windows: median %.0f us, p95 %.0f us\n", Percentile(all_us, 0.5),
	            Percentile(all_us, 0.95));
	std::printf("take of written windows only: median %.0f us, p95 %.0f us\n", Percentile(touched_us, 0.5),
	            Percentile(touched_us, 0.95));
	std::printf("first write to a watched page after a take: median %.0f ns, p95 %.0f ns\n",
	            Percentile(write_ns, 0.5), Percentile(write_ns, 0.95));
	return 0;
}
