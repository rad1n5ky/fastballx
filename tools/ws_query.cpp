// ws_query <process name> <interval ms> <seconds>: reads the working set of a running process the way
// memory monitors do (QueryWorkingSet, every page of it), every <interval ms>. A test aid for the "slow page
// protection" state of the Kyty hybrid (docs/port-notes.md, 2026-12-04): does another program reading the
// game's working set make its VirtualProtect calls slow? Prints each query's time.
// Build: toolchain/mingw64/bin/g++ -O2 -o work/tools/ws_query.exe tools/ws_query.cpp -lpsapi
#include <windows.h>
#include <psapi.h>
#include <tlhelp32.h>

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

static DWORD FindProcess(const char* name) {
	HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
	if (snapshot == INVALID_HANDLE_VALUE) {
		return 0;
	}
	PROCESSENTRY32 entry {};
	entry.dwSize = sizeof(entry);
	DWORD pid    = 0;
	for (BOOL ok = Process32First(snapshot, &entry); ok; ok = Process32Next(snapshot, &entry)) {
		if (_stricmp(entry.szExeFile, name) == 0) {
			pid = entry.th32ProcessID;
			break;
		}
	}
	CloseHandle(snapshot);
	return pid;
}

int main(int argc, char** argv) {
	if (argc < 4) {
		std::fprintf(stderr, "usage: ws_query <process name> <interval ms> <seconds>\n");
		return 2;
	}
	const DWORD pid = FindProcess(argv[1]);
	if (pid == 0) {
		std::fprintf(stderr, "process %s not found\n", argv[1]);
		return 1;
	}
	HANDLE process = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, FALSE, pid);
	if (process == nullptr) {
		std::fprintf(stderr, "OpenProcess failed: %lu\n", GetLastError());
		return 1;
	}
	const int interval = std::atoi(argv[2]);
	const int seconds  = std::atoi(argv[3]);
	std::vector<ULONG_PTR> buffer(size_t {1} << 22);
	const auto start = std::chrono::steady_clock::now();
	while (std::chrono::steady_clock::now() - start < std::chrono::seconds(seconds)) {
		const auto t0 = std::chrono::steady_clock::now();
		BOOL       ok = QueryWorkingSet(process, buffer.data(),
		                                static_cast<DWORD>(buffer.size() * sizeof(ULONG_PTR)));
		if (!ok && GetLastError() == ERROR_BAD_LENGTH) {
			buffer.resize(buffer.size() * 2);
			continue;
		}
		const auto ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
		std::printf("t+%.1f s: QueryWorkingSet %s, %llu pages, %.2f ms\n",
		            std::chrono::duration<double>(t0 - start).count(), ok ? "ok" : "failed",
		            ok ? static_cast<unsigned long long>(buffer[0]) : 0ull, ms);
		std::fflush(stdout);
		Sleep(static_cast<DWORD>(interval));
	}
	CloseHandle(process);
	return 0;
}
