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
//
// Replay (proof A, docs/cp-coherence.md):
//   work/tools/writewatch_bench.exe replay <replay.txt> <ww|prot> [repeats=3]
// replays the take list tools/coherence_trace.py --replay wrote from a game trace: the regions ("R base
// bytes") are laid out side by side, and for each take ("T frame page...") the pages are written (one
// byte each, as the game's first store after a take), then the detector delivers them and each page is
// copied into a staging buffer (what a mirror upload costs on the CPU).
//   ww:   private MEM_WRITE_WATCH memory, one allocation per region; a take is GetWriteWatch with reset
//         over every region.
//   prot: one pagefile section (as Kyty's guest memory), a view over all regions, pages read-only; the
//         first write faults into a minimal vectored handler that makes the page writable and logs it; a
//         take copies the logged pages and makes them read-only again (one VirtualProtect per run).
// Prints per frame: writer time (the game's stores, faults included), take time, copy time, takes, pages.

#include <windows.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <random>
#include <sstream>
#include <string>
#include <vector>

namespace {

double NowUs() {
	return std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

double Percentile(std::vector<double> v, double q) {
	std::sort(v.begin(), v.end());
	return v[std::min(v.size() - 1, static_cast<size_t>(v.size() * q))];
}

struct Take {
	uint32_t              frame = 0;
	std::vector<uint64_t> pages; // offsets into the replay layout
};

// prot mode: the view and the pages its handler made writable since the last take.
uint8_t*              g_view      = nullptr;
uint64_t              g_view_size = 0;
std::vector<uint64_t> g_dirty;
std::atomic<uint64_t> g_dirty_count {0};

LONG CALLBACK WriteFaultHandler(EXCEPTION_POINTERS* info) {
	const auto* record = info->ExceptionRecord;
	if (record->ExceptionCode != EXCEPTION_ACCESS_VIOLATION || record->NumberParameters < 2 ||
	    record->ExceptionInformation[0] != 1) {
		return EXCEPTION_CONTINUE_SEARCH;
	}
	const auto address = static_cast<uint64_t>(record->ExceptionInformation[1]);
	const auto base    = reinterpret_cast<uint64_t>(g_view);
	if (address < base || address >= base + g_view_size) {
		return EXCEPTION_CONTINUE_SEARCH;
	}
	const auto page = (address - base) & ~uint64_t {0xfff};
	DWORD      old  = 0;
	VirtualProtect(g_view + page, 4096, PAGE_READWRITE, &old);
	g_dirty[g_dirty_count.fetch_add(1, std::memory_order_relaxed)] = page;
	return EXCEPTION_CONTINUE_EXECUTION;
}

int Replay(const char* path, const std::string& mode, int repeats) {
	std::ifstream in(path);
	if (!in) {
		std::printf("cannot open %s\n", path);
		return 1;
	}
	// Regions laid out side by side, each on a 64 KiB boundary.
	std::map<uint64_t, std::pair<uint64_t, uint64_t>> regions; // guest base -> (layout offset, bytes)
	std::vector<Take>                                 takes;
	uint64_t                                          layout = 0;
	std::string                                       line;
	while (std::getline(in, line)) {
		std::istringstream s(line);
		std::string        tag;
		s >> tag;
		if (tag == "R") {
			std::string base, bytes;
			s >> base >> bytes;
			const auto b = std::stoull(base, nullptr, 16), n = std::stoull(bytes, nullptr, 16);
			regions[b] = {layout, n};
			layout += (n + 0xffff) & ~uint64_t {0xffff};
		} else if (tag == "T") {
			Take        take;
			std::string page;
			s >> take.frame;
			while (s >> page) {
				const auto p  = std::stoull(page, nullptr, 16);
				auto       it = regions.upper_bound(p);
				if (it == regions.begin()) {
					continue;
				}
				--it;
				if (p >= it->first + it->second.second) {
					continue;
				}
				take.pages.push_back(it->second.first + (p - it->first));
			}
			takes.push_back(std::move(take));
		}
	}
	std::printf("%zu regions, %.1f MiB laid out, %zu takes\n", regions.size(), layout / double(1 << 20),
	            takes.size());
	std::vector<uint8_t> staging(64ull << 20u);
	uint64_t             staging_at = 0;
	auto copy_page = [&](const uint8_t* page) {
		if (staging_at + 4096 > staging.size()) {
			staging_at = 0;
		}
		std::memcpy(staging.data() + staging_at, page, 4096);
		staging_at += 4096;
	};

	std::vector<uint8_t*> bases; // ww: one allocation per region
	std::vector<uint64_t> sizes;
	if (mode == "ww") {
		for (const auto& [guest, r]: regions) {
			const auto size = (r.second + 0xffff) & ~uint64_t {0xffff};
			auto*      p    = static_cast<uint8_t*>(
			    VirtualAlloc(nullptr, size, MEM_RESERVE | MEM_COMMIT | MEM_WRITE_WATCH, PAGE_READWRITE));
			if (p == nullptr) {
				std::printf("VirtualAlloc failed: %lu\n", GetLastError());
				return 1;
			}
			for (uint64_t off = 0; off < size; off += 4096) {
				p[off] = 1;
			}
			bases.push_back(p);
			sizes.push_back(size);
		}
	} else if (mode == "prot") {
		const HANDLE section = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
		                                          static_cast<DWORD>(layout >> 32u),
		                                          static_cast<DWORD>(layout & 0xffffffffu), nullptr);
		g_view = section != nullptr ? static_cast<uint8_t*>(
		                                  MapViewOfFile(section, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, layout))
		                            : nullptr;
		if (g_view == nullptr) {
			std::printf("section failed: %lu\n", GetLastError());
			return 1;
		}
		g_view_size = layout;
		for (uint64_t off = 0; off < layout; off += 4096) {
			g_view[off] = 1;
		}
		g_dirty.resize(layout / 4096 + 1);
		DWORD old = 0;
		VirtualProtect(g_view, layout, PAGE_READONLY, &old);
		AddVectoredExceptionHandler(1, WriteFaultHandler);
	} else {
		std::printf("mode must be ww or prot\n");
		return 2;
	}
	// Address of a layout offset (ww: inside its region's allocation).
	std::vector<uint64_t> region_offsets;
	for (const auto& [guest, r]: regions) {
		region_offsets.push_back(r.first);
	}
	auto address = [&](uint64_t offset) -> uint8_t* {
		if (mode == "prot") {
			return g_view + offset;
		}
		const auto i = static_cast<size_t>(
		    std::upper_bound(region_offsets.begin(), region_offsets.end(), offset) - region_offsets.begin() - 1);
		return bases[i] + (offset - region_offsets[i]);
	};
	std::vector<void*> found(1u << 20u);
	auto take_all = [&]() -> uint64_t {
		uint64_t pages = 0;
		if (mode == "ww") {
			for (size_t i = 0; i < bases.size(); i++) {
				// The output array sized to the region: the kernel probes the whole array it is given.
				ULONG_PTR count       = std::min<ULONG_PTR>(found.size(), sizes[i] / 4096);
				DWORD     granularity = 0;
				if (GetWriteWatch(WRITE_WATCH_FLAG_RESET, bases[i], sizes[i], found.data(), &count, &granularity) != 0) {
					std::printf("GetWriteWatch failed: %lu\n", GetLastError());
					std::exit(1);
				}
				for (ULONG_PTR k = 0; k < count; k++) {
					copy_page(static_cast<const uint8_t*>(found[k]));
				}
				pages += count;
			}
		} else {
			const auto n = g_dirty_count.exchange(0, std::memory_order_relaxed);
			std::sort(g_dirty.begin(), g_dirty.begin() + static_cast<ptrdiff_t>(n));
			for (uint64_t k = 0; k < n;) {
				uint64_t j = k;
				while (j + 1 < n && g_dirty[j + 1] == g_dirty[j] + 4096) {
					j++;
				}
				for (uint64_t m = k; m <= j; m++) {
					copy_page(g_view + g_dirty[m]);
				}
				DWORD old = 0;
				VirtualProtect(g_view + g_dirty[k], (j - k + 1) * 4096, PAGE_READONLY, &old);
				k = j + 1;
			}
			pages = n;
		}
		return pages;
	};
	take_all(); // start clean

	for (int rep = 0; rep < repeats; rep++) {
		std::map<uint32_t, std::array<double, 5>> frames; // writer us, take us, takes, pages delivered, pages written
		for (const auto& take: takes) {
			const double w0 = NowUs();
			for (const auto offset: take.pages) {
				*address(offset) += 1;
			}
			const double t0     = NowUs();
			const auto   pages  = take_all();
			const double t1     = NowUs();
			auto&        f      = frames[take.frame];
			f[0] += t0 - w0;
			f[1] += t1 - t0;
			f[2] += 1;
			f[3] += static_cast<double>(pages);
			f[4] += static_cast<double>(take.pages.size());
		}
		std::vector<double> writer, taking, count, delivered, written, total;
		for (const auto& [frame, f]: frames) {
			writer.push_back(f[0]);
			taking.push_back(f[1]);
			count.push_back(f[2]);
			delivered.push_back(f[3]);
			written.push_back(f[4]);
			total.push_back(f[0] + f[1]);
		}
		std::printf("%s pass %d, %zu frames, per frame median / p95: writer %.0f / %.0f us, take+copy %.0f / "
		            "%.0f us, total %.0f / %.0f us; takes %.0f, pages written %.0f, delivered %.0f\n",
		            mode.c_str(), rep, frames.size(), Percentile(writer, 0.5), Percentile(writer, 0.95),
		            Percentile(taking, 0.5), Percentile(taking, 0.95), Percentile(total, 0.5),
		            Percentile(total, 0.95), Percentile(count, 0.5), Percentile(written, 0.5),
		            Percentile(delivered, 0.5));
	}
	return 0;
}

} // namespace

int main(int argc, char** argv) {
	if (argc > 1 && std::strcmp(argv[1], "replay") == 0) {
		if (argc < 4) {
			std::printf("usage: writewatch_bench replay <replay.txt> <ww|prot> [repeats]\n");
			return 2;
		}
		return Replay(argv[2], argv[3], argc > 4 ? std::atoi(argv[4]) : 3);
	}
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
