// thread_sampler: where the threads of a running process spend their time, by sampling.
//
//   thread_sampler <exe name> <seconds> <interval ms> <out file>
//
// Every interval, each thread of the process is suspended, its instruction pointer read and the
// thread resumed. A sample is counted under (thread, module+offset of the instruction pointer,
// module+offset of the first return-address-like value on the stack outside the system DLLs), so a
// thread waiting in ntdll shows who waits. The report lists, per thread, its CPU time over the
// window (from GetThreadTimes), its samples by module and the top locations.
#include <windows.h>
#include <psapi.h>
#include <tlhelp32.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <tuple>
#include <vector>

namespace {

struct Module {
    std::uintptr_t base;
    std::uintptr_t end;
    std::string name;
    bool system;
};

std::vector<Module> LoadModules(HANDLE process) {
    std::vector<HMODULE> handles(4096);
    DWORD needed = 0;
    std::vector<Module> modules;
    if (!EnumProcessModulesEx(process, handles.data(), static_cast<DWORD>(handles.size() * sizeof(HMODULE)), &needed, LIST_MODULES_ALL)) return modules;
    handles.resize(std::min<std::size_t>(handles.size(), needed / sizeof(HMODULE)));
    for (const auto handle : handles) {
        MODULEINFO info{};
        char name[MAX_PATH] = "";
        if (!GetModuleInformation(process, handle, &info, sizeof(info))) continue;
        GetModuleBaseNameA(process, handle, name, sizeof(name));
        std::string lower = name;
        for (auto& c : lower) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        const bool system = lower == "ntdll.dll" || lower == "kernelbase.dll" || lower == "kernel32.dll" || lower == "ucrtbase.dll" || lower == "msvcrt.dll" || lower == "win32u.dll" || lower == "user32.dll";
        modules.push_back({reinterpret_cast<std::uintptr_t>(info.lpBaseOfDll), reinterpret_cast<std::uintptr_t>(info.lpBaseOfDll) + info.SizeOfImage, name, system});
    }
    std::sort(modules.begin(), modules.end(), [](const Module& a, const Module& b) { return a.base < b.base; });
    return modules;
}

const Module* Find(const std::vector<Module>& modules, std::uintptr_t address) {
    auto it = std::upper_bound(modules.begin(), modules.end(), address, [](std::uintptr_t value, const Module& module) { return value < module.base; });
    if (it == modules.begin()) return nullptr;
    --it;
    return address < it->end ? &*it : nullptr;
}

std::string Describe(const std::vector<Module>& modules, std::uintptr_t address) {
    char text[160];
    if (address == 0) return "-";
    if (const auto* module = Find(modules, address)) {
        std::snprintf(text, sizeof(text), "%s+%llx", module->name.c_str(), static_cast<unsigned long long>(address - module->base));
    } else {
        std::snprintf(text, sizeof(text), "?%llx", static_cast<unsigned long long>(address));
    }
    return text;
}

std::uint64_t ThreadCpu(HANDLE thread) {
    FILETIME created, exited, kernel, user;
    if (!GetThreadTimes(thread, &created, &exited, &kernel, &user)) return 0;
    return (static_cast<std::uint64_t>(kernel.dwHighDateTime) << 32 | kernel.dwLowDateTime) + (static_cast<std::uint64_t>(user.dwHighDateTime) << 32 | user.dwLowDateTime);
}

struct ThreadState {
    HANDLE handle = nullptr;
    std::uint64_t lastCpu = 0;
    std::uint64_t firstCpu = 0;
    std::uint64_t samples = 0;
    std::uint64_t idle = 0;
    std::wstring description;
};

}  // namespace

int main(int argc, char** argv) {
    if (argc != 5) {
        std::fprintf(stderr, "usage: thread_sampler <exe name> <seconds> <interval ms> <out file>\n");
        return 2;
    }
    const std::string exe = argv[1];
    const double seconds = std::atof(argv[2]);
    const DWORD interval = static_cast<DWORD>(std::atoi(argv[3]));
    DWORD pid = 0;
    {
        HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        PROCESSENTRY32 entry{sizeof(entry)};
        for (BOOL ok = Process32First(snapshot, &entry); ok; ok = Process32Next(snapshot, &entry)) {
            if (_stricmp(entry.szExeFile, exe.c_str()) == 0) pid = entry.th32ProcessID;
        }
        CloseHandle(snapshot);
    }
    if (pid == 0) {
        std::fprintf(stderr, "thread_sampler: %s is not running\n", exe.c_str());
        return 1;
    }
    HANDLE process = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, FALSE, pid);
    if (process == nullptr) {
        std::fprintf(stderr, "thread_sampler: cannot open process %lu (error %lu)\n", pid, GetLastError());
        return 1;
    }
    auto modules = LoadModules(process);
    std::map<DWORD, ThreadState> threads;
    std::map<std::tuple<DWORD, std::uintptr_t, std::uintptr_t>, std::uint64_t> counts;
    const auto start = GetTickCount64();
    auto lastRefresh = start - 2000;
    std::uint64_t rounds = 0;
    while (GetTickCount64() - start < static_cast<ULONGLONG>(seconds * 1000.0)) {
        const auto now = GetTickCount64();
        if (now - lastRefresh >= 1000) {
            lastRefresh = now;
            modules = LoadModules(process);
            HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
            THREADENTRY32 entry{sizeof(entry)};
            for (BOOL ok = Thread32First(snapshot, &entry); ok; ok = Thread32Next(snapshot, &entry)) {
                if (entry.th32OwnerProcessID != pid || threads.count(entry.th32ThreadID) != 0) continue;
                HANDLE thread = OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT | THREAD_QUERY_INFORMATION, FALSE, entry.th32ThreadID);
                if (thread == nullptr) continue;
                auto& state = threads[entry.th32ThreadID];
                state.handle = thread;
                state.lastCpu = state.firstCpu = ThreadCpu(thread);
                PWSTR description = nullptr;
                if (SUCCEEDED(GetThreadDescription(thread, &description)) && description != nullptr) {
                    state.description = description;
                    LocalFree(description);
                }
            }
            CloseHandle(snapshot);
        }
        DWORD code = 0;
        if (!GetExitCodeProcess(process, &code) || code != STILL_ACTIVE) break;
        for (auto& [id, state] : threads) {
            // Thread CPU times advance by clock ticks (about 15.6 ms), too coarse to tell a busy
            // thread from a waiting one at this interval: every thread is sampled, and a wait
            // shows as an instruction pointer in ntdll.
            if (SuspendThread(state.handle) == static_cast<DWORD>(-1)) continue;
            CONTEXT context{};
            context.ContextFlags = CONTEXT_CONTROL | CONTEXT_INTEGER;
            const bool got = GetThreadContext(state.handle, &context) != 0;
            std::uintptr_t caller = 0;
            if (got) {
                std::uint64_t stack[256] = {};
                SIZE_T read = 0;
                ReadProcessMemory(process, reinterpret_cast<const void*>(context.Rsp), stack, sizeof(stack), &read);
                for (std::size_t index = 0; index < read / sizeof(std::uint64_t); ++index) {
                    const auto* module = Find(modules, static_cast<std::uintptr_t>(stack[index]));
                    if (module != nullptr && !module->system) {
                        caller = static_cast<std::uintptr_t>(stack[index]);
                        break;
                    }
                }
            }
            ResumeThread(state.handle);
            if (!got) continue;
            const auto* leaf = Find(modules, static_cast<std::uintptr_t>(context.Rip));
            ++state.samples;
            ++counts[{id, static_cast<std::uintptr_t>(context.Rip), leaf != nullptr && leaf->system ? caller : 0}];
        }
        ++rounds;
        Sleep(interval);
    }
    const auto elapsed = (GetTickCount64() - start) / 1000.0;
    FILE* out = std::fopen(argv[4], "w");
    if (out == nullptr) return 1;
    std::fprintf(out, "pid %lu, %.1f s, %llu rounds of %lu ms\n", pid, elapsed, static_cast<unsigned long long>(rounds), interval);
    std::vector<std::pair<DWORD, ThreadState*>> order;
    for (auto& [id, state] : threads) order.emplace_back(id, &state);
    for (auto& [id, state] : order) state->lastCpu = ThreadCpu(state->handle);
    std::sort(order.begin(), order.end(), [](const auto& a, const auto& b) { return a.second->lastCpu - a.second->firstCpu > b.second->lastCpu - b.second->firstCpu; });
    for (const auto& [id, state] : order) {
        if (state->samples == 0) continue;
        const double cpuSeconds = (ThreadCpu(state->handle) - state->firstCpu) / 1e7;
        if (cpuSeconds < 0.02 * elapsed) continue;
        std::fprintf(out, "\n== thread %lu \"%ls\": samples %llu, cpu %.1f s of %.1f s\n", id, state->description.c_str(), static_cast<unsigned long long>(state->samples), cpuSeconds, elapsed);
        std::vector<std::pair<std::uint64_t, std::pair<std::uintptr_t, std::uintptr_t>>> top;
        for (const auto& [key, count] : counts) {
            if (std::get<0>(key) == id) top.emplace_back(count, std::make_pair(std::get<1>(key), std::get<2>(key)));
        }
        std::sort(top.begin(), top.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
        // By module first, then the top exact locations.
        std::map<std::string, std::uint64_t> byModule;
        for (const auto& [count, where] : top) {
            const auto* module = Find(modules, where.first);
            std::string key = module != nullptr ? module->name : "?";
            if (module != nullptr && module->system && where.second != 0) {
                const auto* callerModule = Find(modules, where.second);
                key += " <- " + (callerModule != nullptr ? callerModule->name : std::string("?"));
            }
            byModule[key] += count;
        }
        std::vector<std::pair<std::uint64_t, std::string>> modulesSorted;
        for (const auto& [name, count] : byModule) modulesSorted.emplace_back(count, name);
        std::sort(modulesSorted.rbegin(), modulesSorted.rend());
        for (const auto& [count, name] : modulesSorted) std::fprintf(out, "  module %6.1f%% %s\n", 100.0 * count / state->samples, name.c_str());
        for (std::size_t index = 0; index < top.size() && index < 25; ++index) {
            const auto& [count, where] = top[index];
            std::fprintf(out, "  %6.1f%% %s  <- %s\n", 100.0 * count / state->samples, Describe(modules, where.first).c_str(), Describe(modules, where.second).c_str());
        }
    }
    std::fclose(out);
    return 0;
}
