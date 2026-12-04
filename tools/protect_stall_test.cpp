// Build with WinLibs g++ -std=c++20 -O2 -static protect_stall_test.cpp -lpsapi -ladvapi32.
// Usage: protect_stall_test <GiB> [normal|locked|large]
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <psapi.h>

#include <algorithm>
#include <charconv>
#include <cinttypes>
#include <cstdio>
#include <limits>
#include <memory>
#include <string_view>
#include <vector>

namespace {

constexpr std::uint64_t GiB = 1ull << 30;
constexpr std::size_t PageBytes = 4096;
constexpr int TestSeconds = 20;

struct ReleaseRegion {
    void operator()(void* address) const { VirtualFree(address, 0, MEM_RELEASE); }
};
using Region = std::unique_ptr<void, ReleaseRegion>;

int WindowsError(const char* operation, DWORD error = GetLastError()) {
    std::fprintf(stderr, "%s failed (Windows error %lu)\n", operation,
                 static_cast<unsigned long>(error));
    return 1;
}

DWORD EnableLargePages() {
    HANDLE token = nullptr;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_ADJUST_PRIVILEGES | TOKEN_QUERY, &token)) {
        return GetLastError();
    }
    TOKEN_PRIVILEGES privileges {};
    privileges.PrivilegeCount = 1;
    privileges.Privileges[0].Attributes = SE_PRIVILEGE_ENABLED;
    if (LookupPrivilegeValueW(nullptr, L"SeLockMemoryPrivilege", &privileges.Privileges[0].Luid)) {
        AdjustTokenPrivileges(token, FALSE, &privileges, 0, nullptr, nullptr);
    }
    const DWORD error = GetLastError();
    CloseHandle(token);
    return error;
}

double WorkingSetGiB() {
    PROCESS_MEMORY_COUNTERS counters {};
    if (!GetProcessMemoryInfo(GetCurrentProcess(), &counters, sizeof(counters))) {
        WindowsError("GetProcessMemoryInfo");
        return -1;
    }
    return static_cast<double>(counters.WorkingSetSize) / GiB;
}

std::uint64_t Now() {
    LARGE_INTEGER counter;
    QueryPerformanceCounter(&counter);
    return static_cast<std::uint64_t>(counter.QuadPart);
}

struct SlowCall {
    std::uint64_t start;
    std::uint64_t ticks;
    DWORD mode;
};

std::uint64_t Percentile(unsigned percent, std::uint64_t count,
                         const std::vector<std::uint64_t>& histogram,
                         const std::vector<std::uint64_t>& slow_ticks) {
    auto rank = (count * percent + 99) / 100;
    for (std::size_t ticks = 0; ticks < histogram.size(); ++ticks) {
        if (rank <= histogram[ticks]) {
            return ticks;
        }
        rank -= histogram[ticks];
    }
    return slow_ticks[rank - 1];
}

} // namespace

int main(int argc, char** argv) {
    const std::string_view mode = argc == 3 ? argv[2] : "normal";
    const std::string_view input = argc > 1 ? argv[1] : "";
    std::uint64_t gib = 0;
    const auto parsed = std::from_chars(input.data(), input.data() + input.size(), gib);
    if (argc < 2 || argc > 3 || parsed.ec != std::errc {} ||
        parsed.ptr != input.data() + input.size() || gib > std::numeric_limits<SIZE_T>::max() / GiB ||
        (mode != "normal" && mode != "locked" && mode != "large") || (gib == 0 && mode != "normal")) {
        std::fprintf(stderr, "Usage: protect_stall_test <GiB> [normal|locked|large]\n");
        return 2;
    }
    const auto bytes = static_cast<SIZE_T>(gib * GiB);
    SYSTEM_INFO system {};
    GetSystemInfo(&system);
    if (system.dwPageSize != PageBytes) {
        std::fprintf(stderr, "Expected a 4 KiB system page\n");
        return 1;
    }
    MEMORYSTATUSEX memory {};
    memory.dwLength = sizeof(memory);
    if (!GlobalMemoryStatusEx(&memory)) {
        return WindowsError("GlobalMemoryStatusEx");
    }
    std::printf("%s %" PRIu64 " GiB, physical total %.2f GiB, available %.2f GiB, commit headroom %.2f GiB\n",
                mode.data(), gib, static_cast<double>(memory.ullTotalPhys) / GiB,
                static_cast<double>(memory.ullAvailPhys) / GiB,
                static_cast<double>(memory.ullAvailPageFile) / GiB);
    const auto available = std::min(memory.ullAvailPhys, memory.ullAvailPageFile);
    constexpr auto Headroom = 2 * GiB;
    if (available < Headroom || bytes > available - Headroom) {
        std::fprintf(stderr, "Allocation would leave less than 2 GiB of RAM or commit headroom\n");
        return 1;
    }

    DWORD allocation = MEM_RESERVE | MEM_COMMIT;
    if (mode == "large") {
        const auto alignment = GetLargePageMinimum();
        if (alignment == 0 || bytes % alignment != 0) {
            std::fprintf(stderr, "Large pages unavailable for this allocation\n");
            return 1;
        }
        if (const auto error = EnableLargePages(); error != ERROR_SUCCESS) {
            return WindowsError("Enable SeLockMemoryPrivilege", error);
        }
        allocation |= MEM_LARGE_PAGES;
    }
    if (mode == "locked") {
        const auto minimum = bytes + 16 * 1024 * 1024;
        const auto maximum = bytes + 64 * 1024 * 1024;
        // VirtualLock needs working-set quota for the buffer and the process's own pages.
        if (!SetProcessWorkingSetSizeEx(GetCurrentProcess(), minimum, maximum, 0)) {
            return WindowsError("SetProcessWorkingSetSizeEx");
        }
    }
    Region resident;
    if (bytes != 0) {
        resident.reset(VirtualAlloc(nullptr, bytes, allocation, PAGE_READWRITE));
        if (!resident) {
            return WindowsError("VirtualAlloc resident memory");
        }
        auto* base = static_cast<volatile unsigned char*>(resident.get());
        for (SIZE_T offset = 0; offset < bytes; offset += PageBytes) {
            base[offset] = 1;
        }
        if (mode == "locked" && !VirtualLock(resident.get(), bytes)) {
            return WindowsError("VirtualLock resident memory");
        }
    }

    Region probe(VirtualAlloc(nullptr, PageBytes, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    if (!probe) {
        return WindowsError("VirtualAlloc 4 KiB probe");
    }
    auto* const probe_byte = static_cast<volatile unsigned char*>(probe.get());
    *probe_byte = 1;

    LARGE_INTEGER frequency;
    QueryPerformanceFrequency(&frequency);
    const auto ticks_per_second = static_cast<std::uint64_t>(frequency.QuadPart);
    const auto slow_threshold = ticks_per_second / 1000;
    // Count every latency in QPC ticks. Keep timestamps only for the calls over 1 ms.
    std::vector<std::uint64_t> histogram(slow_threshold + 1);
    std::vector<SlowCall> slow_calls;
    slow_calls.reserve(1024);
    std::printf("working set before %.3f GiB, timing for %d s\n", WorkingSetGiB(), TestSeconds);
    std::fflush(stdout);
    const auto start = Now();
    const auto deadline = start + TestSeconds * ticks_per_second;
    std::uint64_t count = 0;
    std::uint64_t max_ticks = 0;
    DWORD protect = PAGE_NOACCESS;
    for (;;) {
        DWORD old_protect;
        const auto before = Now();
        const auto ok = VirtualProtect(probe.get(), PageBytes, protect, &old_protect);
        const auto after = Now();
        if (!ok) {
            return WindowsError("VirtualProtect 4 KiB probe");
        }
        const auto elapsed = after - before;
        max_ticks = std::max(max_ticks, elapsed);
        ++count;
        if (elapsed > slow_threshold) {
            slow_calls.push_back({before - start, elapsed, protect});
        } else {
            ++histogram[elapsed];
        }
        if (after >= deadline) {
            break;
        }
        if (protect == PAGE_READONLY) {
            // Fault the probe back in if the no-access transition removed it from the working set.
            (void)*probe_byte;
        }
        protect = protect == PAGE_NOACCESS ? PAGE_READONLY : PAGE_NOACCESS;
    }

    const double tick_us = 1e6 / static_cast<double>(ticks_per_second);
    std::vector<std::uint64_t> slow_ticks;
    slow_ticks.reserve(slow_calls.size());
    for (const auto& call : slow_calls) {
        slow_ticks.push_back(call.ticks);
    }
    std::sort(slow_ticks.begin(), slow_ticks.end());
    std::printf("working set after %.3f GiB\n", WorkingSetGiB());
    std::printf("calls=%" PRIu64 " p50=%.3f us p99=%.3f us max=%.3f us over_1ms=%zu\n", count,
                Percentile(50, count, histogram, slow_ticks) * tick_us,
                Percentile(99, count, histogram, slow_ticks) * tick_us, max_ticks * tick_us,
                slow_calls.size());
    std::uint64_t previous = 0;
    for (const auto& call : slow_calls) {
        std::printf("over_1ms t=%.6f s gap=%.6f s call=%.3f ms %s\n", call.start * tick_us / 1e6,
                    previous ? (call.start - previous) * tick_us / 1e6 : 0, call.ticks * tick_us / 1e3,
                    call.mode == PAGE_NOACCESS ? "noaccess" : "readonly");
        previous = call.start;
    }
}
