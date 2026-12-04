// vq_test <GiB> <private|section>: commit and touch a large mapping, then time VirtualQuery at its start, a quarter
// in and near its end (RegionSize = the run of pages with equal attributes after the address), and the per-page
// answer of QueryWorkingSetEx. Shows why a VirtualQuery inside multi-GiB guest memory stalls the process: Windows
// walks the page table to the end of the run while it holds the address-space lock (docs/port-notes.md, 2026-12-04).
// Build: toolchain/mingw64/bin/g++.exe -O2 -o work/tools/vq_test.exe tools/vq_test.cpp
#include <windows.h>
#include <psapi.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
int main(int argc, char** argv) {
    const unsigned long long gib = argc > 1 ? std::strtoull(argv[1], nullptr, 10) : 4;
    const bool section = argc > 2 && std::strcmp(argv[2], "section") == 0;
    const SIZE_T size = static_cast<SIZE_T>(gib) << 30;
    char* base = nullptr;
    if (section) {
        HANDLE h = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE | SEC_COMMIT,
                                      static_cast<DWORD>(size >> 32), static_cast<DWORD>(size), nullptr);
        base = static_cast<char*>(MapViewOfFile(h, FILE_MAP_ALL_ACCESS, 0, 0, size));
    } else {
        base = static_cast<char*>(VirtualAlloc(nullptr, size, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    }
    if (!base) { std::printf("map failed %lu\n", GetLastError()); return 1; }
    for (SIZE_T o = 0; o < size; o += 4096) base[o] = 1;
    for (int touched = 0; touched < 2; ++touched) {
        if (touched) { DWORD old; VirtualProtect(base + size / 2, 4096, PAGE_READONLY, &old); }
        for (SIZE_T off : {SIZE_T(0), size / 4, size - 8192}) {
            MEMORY_BASIC_INFORMATION mbi{};
            const auto t0 = std::chrono::steady_clock::now();
            for (int i = 0; i < 10; ++i) VirtualQuery(base + off, &mbi, sizeof(mbi));
            const auto us = std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - t0).count() / 10;
            std::printf("%s %llu GiB%s: query at +%zu MiB: %.1f us, region %zu MiB\n", section ? "section" : "private",
                        gib, touched ? " (one page read-only mid-way)" : "", off >> 20, us, mbi.RegionSize >> 20);
        }
    }
    // The same question per page through the working set: 16 pages at the start, and one page of a fresh
    // (never touched, so not resident) commit, which the working set cannot answer.
    PSAPI_WORKING_SET_EX_INFORMATION info[16]{};
    for (int i = 0; i < 16; ++i) info[i].VirtualAddress = base + i * 4096;
    auto t0 = std::chrono::steady_clock::now();
    for (int i = 0; i < 1000; ++i) K32QueryWorkingSetEx(GetCurrentProcess(), info, sizeof(info));
    std::printf("QueryWorkingSetEx 16 pages: %.2f us, valid %u protection 0x%x\n",
                std::chrono::duration<double, std::micro>(std::chrono::steady_clock::now() - t0).count() / 1000,
                static_cast<unsigned>(info[0].VirtualAttributes.Valid),
                static_cast<unsigned>(info[0].VirtualAttributes.Win32Protection));
    char* fresh = static_cast<char*>(VirtualAlloc(nullptr, 1 << 20, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
    PSAPI_WORKING_SET_EX_INFORMATION one{};
    one.VirtualAddress = fresh;
    K32QueryWorkingSetEx(GetCurrentProcess(), &one, sizeof(one));
    std::printf("fresh commit: valid %u protection 0x%x (raw 0x%llx)\n", static_cast<unsigned>(one.VirtualAttributes.Valid),
                static_cast<unsigned>(one.VirtualAttributes.Win32Protection),
                static_cast<unsigned long long>(one.VirtualAttributes.Flags));
    return 0;
}
