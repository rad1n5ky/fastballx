// protect_section_test: times VirtualProtect on single 4 KiB pages of private memory or of a
// pagefile-backed section view (how AnyPS5/Kyty map guest memory: CreateFileMapping +
// MapViewOfFile3, plus a second "backing alias" view), with optional background threads that keep
// touching other pages of the same memory, as game threads do.
// Build: g++ -std=c++20 -O2 -static protect_section_test.cpp -lonecore -o protect_section_test.exe
// Usage: protect_section_test <GiB> <private|section|alias> <touch threads> [seconds]
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define _WIN32_WINNT 0x0A00
#define NTDDI_VERSION 0x0A000006
#include <windows.h>

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>

namespace {

constexpr std::uint64_t Page = 4096;

double Now() {
	static LARGE_INTEGER frequency = [] {
		LARGE_INTEGER f;
		QueryPerformanceFrequency(&f);
		return f;
	}();
	LARGE_INTEGER t;
	QueryPerformanceCounter(&t);
	return static_cast<double>(t.QuadPart) / static_cast<double>(frequency.QuadPart);
}

} // namespace

int main(int argc, char** argv) {
	if (argc < 4) {
		std::fprintf(stderr, "usage: %s <GiB> <private|section|alias> <touch threads> [seconds]\n",
		             argv[0]);
		return 2;
	}
	const std::uint64_t bytes   = std::strtoull(argv[1], nullptr, 10) << 30u;
	const char*         mode    = argv[2];
	const int           threads = std::atoi(argv[3]);
	const int           seconds = argc > 4 ? std::atoi(argv[4]) : 20;
	// "hot": the touch threads also read the protected pages (they stay readable), so other
	// cores hold their translations as the game's threads do.
	const bool          hot     = argc > 5 && std::strcmp(argv[5], "hot") == 0;

	std::uint8_t* base  = nullptr;
	std::uint8_t* alias = nullptr;
	if (std::strcmp(mode, "private") == 0) {
		base = static_cast<std::uint8_t*>(
		    VirtualAlloc(nullptr, bytes, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
	} else {
		HANDLE section = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
		                                    static_cast<DWORD>(bytes >> 32u),
		                                    static_cast<DWORD>(bytes), nullptr);
		if (section == nullptr) {
			std::fprintf(stderr, "CreateFileMapping failed %lu\n", GetLastError());
			return 1;
		}
		base = static_cast<std::uint8_t*>(MapViewOfFile3(section, GetCurrentProcess(), nullptr, 0,
		                                                 bytes, 0, PAGE_READWRITE, nullptr, 0));
		if (std::strcmp(mode, "alias") == 0) {
			alias = static_cast<std::uint8_t*>(MapViewOfFile3(
			    section, GetCurrentProcess(), nullptr, 0, bytes, 0, PAGE_READWRITE, nullptr, 0));
			if (alias == nullptr) {
				std::fprintf(stderr, "alias view failed %lu\n", GetLastError());
				return 1;
			}
		}
	}
	if (base == nullptr) {
		std::fprintf(stderr, "allocation failed %lu\n", GetLastError());
		return 1;
	}
	const double t_touch = Now();
	for (std::uint64_t offset = 0; offset < bytes; offset += Page) {
		base[offset] = 1;
	}
	std::printf("%s %llu GiB, %d touch threads: touched in %.1f s\n", mode,
	            static_cast<unsigned long long>(bytes >> 30u), threads, Now() - t_touch);

	// Protected pages: the first 64 MiB. Touch threads use the rest (through the alias when there
	// is one, as Kyty's backing writes do).
	const std::uint64_t protect_span = 64ull << 20u;
	std::atomic<bool>   stop {false};
	std::atomic<std::uint64_t> sink {0};
	std::vector<std::thread> workers;
	for (int i = 0; i < threads; i++) {
		workers.emplace_back([&, i] {
			std::uint8_t*  target = alias != nullptr ? alias : base;
			std::uint64_t  state  = 0x9e3779b97f4a7c15ull * static_cast<std::uint64_t>(i + 1);
			const auto     pages  = (bytes - protect_span) / Page;
			while (!stop.load(std::memory_order_relaxed)) {
				state ^= state << 13u;
				state ^= state >> 7u;
				state ^= state << 17u;
				target[protect_span + (state % pages) * Page + (state & 0xff0u)] += 1;
				if (hot) {
					sink += *reinterpret_cast<volatile std::uint8_t*>(
					    base + (state >> 20u) % (protect_span / Page) * Page);
				}
			}
		});
	}

	std::vector<double> samples;
	samples.reserve(2'000'000);
	std::uint64_t state = 12345;
	const double  end   = Now() + seconds;
	while (Now() < end) {
		state ^= state << 13u;
		state ^= state >> 7u;
		state ^= state << 17u;
		void* page = base + (state % (protect_span / Page)) * Page;
		DWORD old  = 0;
		double t0  = Now();
		VirtualProtect(page, Page, PAGE_READONLY, &old);
		samples.push_back((Now() - t0) * 1e6);
		t0 = Now();
		VirtualProtect(page, Page, PAGE_READWRITE, &old);
		samples.push_back((Now() - t0) * 1e6);
	}
	stop = true;
	for (auto& worker: workers) {
		worker.join();
	}
	std::vector<double> sorted = samples;
	std::sort(sorted.begin(), sorted.end());
	const auto at = [&](double q) { return sorted[static_cast<size_t>(q * (sorted.size() - 1))]; };
	const auto over = std::count_if(samples.begin(), samples.end(), [](double us) { return us > 1000.0; });
	std::printf("  %zu calls: p50 %.2f us, p99 %.2f us, p99.9 %.1f us, max %.1f ms, over 1 ms %lld\n",
	            samples.size(), at(0.5), at(0.99), at(0.999), sorted.back() / 1000.0,
	            static_cast<long long>(over));
	return 0;
}
