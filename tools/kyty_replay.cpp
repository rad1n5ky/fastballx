// kyty_replay.exe <kyty_gpu.dll> <recording folder>: plays a frame recording (Kyty's
// graphics/guest_gpu/frameReplay.h, docs/frame-replay.md) through a kyty_gpu.dll with the game closed.
//
// Guest addresses are host addresses, so the recorded ones must be free. Windows places stacks, heaps
// and the PEB wherever it likes, so the first process starts a second one suspended, reserves the
// ranges in it before it runs any code, and tries again when one was already taken.
//
// Built by tools/build_kyty_replay.cmd into work/tools; tools/replay.sh sets the player's switches.

#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>

#include "hybrid/kytyGpuApi.h"

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

namespace {

struct Range {
	uint64_t base;
	uint64_t size;
	bool     placeholder; // handed to Kyty, which splits and maps it
};

using VirtualAlloc2Fn = PVOID(WINAPI*)(HANDLE, PVOID, SIZE_T, ULONG, ULONG, MEM_EXTENDED_PARAMETER*, ULONG);

VirtualAlloc2Fn GetVirtualAlloc2() {
	return reinterpret_cast<VirtualAlloc2Fn>(
	    reinterpret_cast<void*>(GetProcAddress(GetModuleHandleW(L"kernelbase.dll"), "VirtualAlloc2")));
}

constexpr uint64_t Gib  = uint64_t {1} << 30u;
constexpr uint64_t Unit = 0x10000;

// The ranges the bridge asks for by address (kytyGpuBridge.cpp ApiStartGraphics).
std::vector<Range> KytyRanges() {
	const char* text     = std::getenv("KYTY_GPU_USER_GIB");
	const auto  user_gib = text != nullptr && std::atoi(text) > 0 ? static_cast<uint64_t>(std::atoi(text)) : 256u;
	return {{0x0fe0000000ull, 0x20000000ull, true},
	        {0x200000000ull, 0x7ffff0000ull - 0x200000000ull, true},
	        {0x1000000000ull, user_gib * Gib, true}};
}

bool ReadForeign(const std::string& directory, std::vector<Range>& ranges) {
	std::FILE* file = std::fopen((directory + "\\foreign.txt").c_str(), "r");
	if (file == nullptr) {
		return false;
	}
	unsigned long long base = 0, size = 0;
	while (std::fscanf(file, "%llx %llx", &base, &size) == 2) {
		// One reservation per 64 KiB (Windows' unit), so a taken one costs only itself.
		for (uint64_t at = base & ~(Unit - 1); at < base + size; at += Unit) {
			if (ranges.back().base != at) {
				ranges.push_back({at, Unit, false});
			}
		}
	}
	std::fclose(file);
	return true;
}

int Parent(int argc, char** argv) {
	auto ranges = KytyRanges();
	if (!ReadForeign(argv[2], ranges)) {
		std::printf("kyty_replay: %s holds no recording\n", argv[2]);
		return 2;
	}
	const auto allocate = GetVirtualAlloc2();
	char       self[MAX_PATH] {};
	GetModuleFileNameA(nullptr, self, MAX_PATH);
	std::string command = std::string("\"") + self + "\"";
	for (int i = 1; i < argc; i++) {
		command += std::string(" \"") + argv[i] + "\"";
	}
	SetEnvironmentVariableA("KYTY_REPLAY_CHILD", "1");
	// The game window's process ends with this one.
	HANDLE                               job = CreateJobObjectW(nullptr, nullptr);
	JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits {};
	limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
	SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits, sizeof(limits));
	for (int attempt = 0; attempt < 64; attempt++) {
		STARTUPINFOA        startup {};
		PROCESS_INFORMATION process {};
		startup.cb        = sizeof(startup);
		std::string line  = command;
		if (CreateProcessA(nullptr, line.data(), nullptr, nullptr, TRUE, CREATE_SUSPENDED, nullptr, nullptr, &startup,
		                   &process) == 0) {
			std::printf("kyty_replay: could not start the player (error %lu)\n", GetLastError());
			return 3;
		}
		AssignProcessToJobObject(job, process.hProcess);
		const Range* taken = nullptr;
		for (const auto& range: ranges) {
			void* const address = reinterpret_cast<void*>(range.base);
			void* const got     = range.placeholder
			                          ? allocate(process.hProcess, address, range.size, MEM_RESERVE | MEM_RESERVE_PLACEHOLDER,
			                                     PAGE_NOACCESS, nullptr, 0)
			                          : VirtualAllocEx(process.hProcess, address, range.size, MEM_RESERVE, PAGE_NOACCESS);
			// The first 64 KiB of the game's executable (its file header) is always taken by the new
			// process's own PEB. After a few tries the player goes on without such pieces and names them.
			if (got != address && (range.placeholder || attempt < 4)) {
				taken = &range;
				break;
			}
		}
		if (taken == nullptr) {
			ResumeThread(process.hThread);
			WaitForSingleObject(process.hProcess, INFINITE);
			DWORD code = 0;
			GetExitCodeProcess(process.hProcess, &code);
			return static_cast<int>(code);
		}
		if (attempt == 63) {
			std::printf("kyty_replay: 0x%llx + 0x%llx is taken in every new process, by\n",
			            static_cast<unsigned long long>(taken->base), static_cast<unsigned long long>(taken->size));
			for (auto address = taken->base; address < taken->base + taken->size;) {
				MEMORY_BASIC_INFORMATION info {};
				if (VirtualQueryEx(process.hProcess, reinterpret_cast<void*>(address), &info, sizeof(info)) == 0) {
					break;
				}
				if (info.State != MEM_FREE) {
					std::printf("   %p + 0x%llx state 0x%lx protection 0x%lx type 0x%lx\n", info.BaseAddress,
					            static_cast<unsigned long long>(info.RegionSize), info.State, info.Protect, info.Type);
				}
				address = reinterpret_cast<uint64_t>(info.BaseAddress) + info.RegionSize;
			}
		}
		TerminateProcess(process.hProcess, 1);
		WaitForSingleObject(process.hProcess, INFINITE);
		CloseHandle(process.hThread);
		CloseHandle(process.hProcess);
	}
	return 4;
}

void Log(void*, int level, const char* message) {
	std::printf("[kyty-gpu %d] %s\n", level, message);
	std::fflush(stdout);
}

int Donate(void*, uint64_t size, uint64_t* base) {
	if (*base != 0) {
		MEMORY_BASIC_INFORMATION info {};
		return VirtualQuery(reinterpret_cast<void*>(*base), &info, sizeof(info)) != 0 && info.State == MEM_RESERVE ? 0 : -1;
	}
	const auto allocate = GetVirtualAlloc2();
	for (uint64_t at = 0xec00000000ull; at < 0x7000000000000ull; at += 64 * Gib) {
		if (allocate(GetCurrentProcess(), reinterpret_cast<void*>(at), size, MEM_RESERVE | MEM_RESERVE_PLACEHOLDER,
		             PAGE_NOACCESS, nullptr, 0) != nullptr) {
			*base = at;
			return 0;
		}
	}
	return -1;
}

// An address the recording does not hold ends the run with its name.
LONG CALLBACK Unhandled(EXCEPTION_POINTERS* info) {
	const auto* record = info->ExceptionRecord;
	std::printf("kyty_replay: exception 0x%lx at %p", record->ExceptionCode, record->ExceptionAddress);
	if (record->ExceptionCode == EXCEPTION_ACCESS_VIOLATION && record->NumberParameters >= 2) {
		std::printf(", %s 0x%llx", record->ExceptionInformation[0] == 0 ? "read" : "write",
		            static_cast<unsigned long long>(record->ExceptionInformation[1]));
	}
	HMODULE module = nullptr;
	char    name[MAX_PATH] {};
	if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
	                       static_cast<const char*>(record->ExceptionAddress), &module) != 0) {
		GetModuleFileNameA(module, name, MAX_PATH);
		std::printf(" (%s+0x%llx)", name,
		            static_cast<unsigned long long>(static_cast<const char*>(record->ExceptionAddress) -
		                                            reinterpret_cast<const char*>(module)));
	}
	std::printf("\n");
	std::fflush(stdout);
	TerminateProcess(GetCurrentProcess(), 5);
	return EXCEPTION_EXECUTE_HANDLER;
}

int Child(char** argv) {
	SetUnhandledExceptionFilter(Unhandled);
	// RenderDoc has to be in the process before Vulkan starts; its layer is switched on by replay.sh.
	if (const char* renderdoc = std::getenv("KYTY_REPLAY_RENDERDOC_DLL"); renderdoc != nullptr && renderdoc[0] != '\0') {
		if (LoadLibraryA(renderdoc) == nullptr) {
			std::printf("kyty_replay: %s did not load (error %lu)\n", renderdoc, GetLastError());
			return 2;
		}
	}
	char dll[MAX_PATH] {};
	GetFullPathNameA(argv[1], MAX_PATH, dll, nullptr);
	HMODULE module = LoadLibraryExA(dll, nullptr, LOAD_WITH_ALTERED_SEARCH_PATH);
	if (module == nullptr) {
		std::printf("kyty_replay: %s did not load (error %lu)\n", dll, GetLastError());
		return 2;
	}
	using ReplayFn    = int (*)(const KytyGpuHostCallbacks*, const char*);
	const auto replay = reinterpret_cast<ReplayFn>(reinterpret_cast<void*>(GetProcAddress(module, "KytyGpuReplay")));
	if (replay == nullptr) {
		std::printf("kyty_replay: %s has no player (built before Kyty patch 0034)\n", dll);
		return 2;
	}
	KytyGpuHostCallbacks host {};
	host.struct_size        = sizeof(host);
	host.abi_version        = KYTY_GPU_ABI_VERSION;
	host.log                = Log;
	host.donate_guest_range = Donate;
	const int result        = replay(&host, argv[2]);
	std::printf("kyty_replay: ended with %d\n", result);
	std::fflush(stdout);
	std::fflush(stderr);
	// The renderer still runs; nothing of it has to be saved.
	TerminateProcess(GetCurrentProcess(), static_cast<UINT>(result));
	return result;
}

} // namespace

int main(int argc, char** argv) {
	if (argc != 3 && argc != 4) {
		std::printf("usage: kyty_replay <kyty_gpu.dll> <recording folder> [<file of NAME=value lines>]\n");
		return 2;
	}
	if (std::getenv("KYTY_REPLAY_CHILD") != nullptr) {
		return Child(argv);
	}
	// The switches from a file, for launchers that take a program and nothing else (Nsight). The player
	// process inherits them.
	if (argc == 4) {
		std::ifstream file(argv[3]);
		if (!file) {
			std::printf("kyty_replay: %s cannot be read\n", argv[3]);
			return 2;
		}
		for (std::string line; std::getline(file, line);) {
			const auto equals = line.find('=');
			if (equals != std::string::npos && equals != 0) {
				_putenv_s(line.substr(0, equals).c_str(), line.substr(equals + 1).c_str());
			}
		}
	}
	return Parent(3, argv);
}
