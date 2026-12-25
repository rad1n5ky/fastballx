// thread_sampler: where the threads of a running process spend their time, by sampling.
//
//   thread_sampler <exe name | pid:N> <seconds> <interval ms> <out file>
//                  [<samples.csv> <origin ns> [<stop event name>]]
//
// Every interval, each thread of the process is suspended, its instruction pointer read and the
// thread resumed. A sample is counted under (thread, module+offset of the instruction pointer,
// module+offset of the first return-address-like value on the stack outside the system DLLs), so a
// thread waiting in ntdll shows who waits. The report lists, per thread, its CPU time over the
// window (from GetThreadTimes), its samples by module and the top locations.
//
// With <samples.csv> (the performance capture, Kyty's common/perfCapture.h): every sample of a
// thread that was running (not stopped right after a system call, i.e. not waiting) is also kept
// with its time, "t_us,tid,stack" (us since <origin ns> on the steady clock of MSVC, which is
// QueryPerformanceCounter scaled to ns), and <samples.csv minus .csv>-stacks.txt lists each stack:
// "<id> module+offset;module+offset;..." (the instruction pointer, then up to 7 return-address-like
// stack values inside loaded modules, innermost first: a heuristic, frames can be stale). The
// thread names go to <samples.csv minus .csv>-threads.csv. The named event, when given and set,
// ends the run early ("-": none).
//
// Run profile (Kyty's KYTY_RUN_PROFILE, common/perfCapture.h): <seconds> 0 samples until the process
// exits, and a last argument <windows mapping> names the game's shared window ring. Then the
// running samples stay in memory for the last kRingUs (8 s) and only those inside a window the game
// published (a hitch, a baseline frame, a player mark) go to <samples.csv>; the summary file is
// still the whole run.
//
// Two more files beside <samples.csv>:
// - <samples.csv minus .csv>-waits.csv, same columns and stack ids: the samples of the game's own threads
//   that were waiting (Kyty's worker threads are left out). They tell what a frame that nobody worked
//   on waited for.
// - other-programs.csv, twice a second: how many logical processors were in use, by the game and by
//   everything else, how busy the two halves of the command thread's core were (it has that core to
//   itself inside the game only: another program there slows it by a fifth or more), and the programs
//   that used most.
#include <windows.h>
#include <winternl.h>
#include <psapi.h>
#include <tlhelp32.h>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <map>
#include <memory>
#include <string>
#include <tuple>
#include <unordered_map>
#include <vector>

#include <x86intrin.h>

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

// The steady clock of MSVC's std::chrono (QueryPerformanceCounter in ns), the capture's clock.
std::uint64_t SteadyNs() {
    static const std::uint64_t frequency = [] {
        LARGE_INTEGER f{};
        QueryPerformanceFrequency(&f);
        return static_cast<std::uint64_t>(f.QuadPart);
    }();
    LARGE_INTEGER counter{};
    QueryPerformanceCounter(&counter);
    const auto value = static_cast<std::uint64_t>(counter.QuadPart);
    return (value / frequency) * 1000000000ull + (value % frequency) * 1000000000ull / frequency;
}

struct ThreadState {
    HANDLE handle = nullptr;
    std::uint64_t lastCpu = 0;
    std::uint64_t firstCpu = 0;
    std::uint64_t checkCpu = 0;  // CPU time at the last activity check
    bool active = true;          // used CPU since the last check: sampled
    std::uint64_t samples = 0;
    std::uint64_t idle = 0;
    std::wstring description;
};

constexpr std::size_t kRawFrames = 8;

// The game's window ring (Kyty common/perfCapture.cpp, SharedWindows: same layout).
constexpr std::uint32_t kWindowsMagic = 0x5750524bu;  // "KRPW"
constexpr std::uint32_t kWindowsCapacity = 1024;
struct SharedWindows {
    std::uint32_t magic;
    std::uint32_t capacity;
    volatile LONG64 count;
    struct {
        std::uint64_t begin_ns;
        std::uint64_t end_ns;
    } windows[kWindowsCapacity];
};

// Run profile: running samples kept until no window can ask for them any more.
constexpr std::uint64_t kRingUs = 8000000;
struct RingSample {
    std::uint64_t t_us;
    DWORD tid;
    std::string frames;
    bool waiting;
};

// Kyty's own workers: what they wait for is known.
bool IsWorker(const std::wstring& name) {
    for (const wchar_t* prefix : {L"CpSequencer", L"CP recorder", L"DrawPrep", L"Upload DMA", L"Vulkan queue"}) {
        if (name.rfind(prefix, 0) == 0) return true;
    }
    return false;
}

// What the other programs take from the game (other-programs.csv). Reads counters only; works without
// administrator rights, also for programs this user may not open.
class OtherPrograms {
public:
    OtherPrograms(const std::string& path, DWORD game) : m_game(game) {
        m_query = reinterpret_cast<Query>(reinterpret_cast<void*>(GetProcAddress(GetModuleHandleA("ntdll.dll"), "NtQuerySystemInformation")));
        SYSTEM_INFO info{};
        GetSystemInfo(&info);
        m_processors = std::min<DWORD>(info.dwNumberOfProcessors, 64);
        m_file = m_query != nullptr ? std::fopen(path.c_str(), "w") : nullptr;
        if (m_file != nullptr) std::fprintf(m_file, "t_us,span_us,in_use,game,others,cp_core_a,cp_core_b,programs\n");
    }
    ~OtherPrograms() {
        if (m_file != nullptr) std::fclose(m_file);
    }
    OtherPrograms(const OtherPrograms&) = delete;
    OtherPrograms& operator=(const OtherPrograms&) = delete;

    // `core`: the processors the command thread may use (0: not known).
    void Sample(std::uint64_t t_us, std::uint64_t core) {
        if (m_file == nullptr) return;
        ULONG got = 0;
        // 5: SystemProcessInformation. It grows with the number of threads.
        while (m_query(5, m_buffer.data(), static_cast<ULONG>(m_buffer.size()), &got) < 0) {
            if (got <= m_buffer.size() || m_buffer.size() > (64u << 20)) return;
            m_buffer.resize(got + (got >> 2));
        }
        ULONG64 idle[64] = {};
        ULONG bytes = sizeof(idle);
        if (!QueryIdleProcessorCycleTime(&bytes, idle)) return;
        const std::uint64_t now = __rdtsc();
        const double span = static_cast<double>(now - m_lastTsc);
        std::vector<std::pair<double, std::string>> use;
        std::unordered_map<std::uint64_t, std::uint64_t> cycles;
        double game = 0;
        for (std::size_t at = 0;;) {
            const auto* p = m_buffer.data() + at;
            std::uint32_t next = 0;
            std::uint64_t spent = 0, pid = 0;
            UNICODE_STRING name{};
            std::memcpy(&next, p, sizeof(next));
            std::memcpy(&spent, p + 0x18, sizeof(spent));  // CycleTime
            std::memcpy(&name, p + 0x38, sizeof(name));    // ImageName
            std::memcpy(&pid, p + 0x50, sizeof(pid));      // UniqueProcessId
            if (pid != 0) {
                cycles.emplace(pid, spent);
                const auto before = m_cycles.find(pid);
                const double used = before != m_cycles.end() && spent > before->second ? static_cast<double>(spent - before->second) / span : 0.0;
                if (pid == m_game) {
                    game = used;
                } else if (used >= 0.02) {
                    std::string text;
                    for (USHORT i = 0; name.Buffer != nullptr && i < name.Length / 2; ++i) {
                        const wchar_t c = name.Buffer[i];
                        text += c >= 32 && c < 127 && c != ',' && c != ';' && c != ':' ? static_cast<char>(c) : '_';
                    }
                    use.emplace_back(used, std::move(text));
                }
            }
            if (next == 0) break;
            at += next;
        }
        if (m_lastTsc != 0) {
            double inUse = 0, half[2] = {};
            int halves = 0;
            for (DWORD i = 0; i < m_processors; ++i) {
                const double busy = std::clamp(1.0 - static_cast<double>(idle[i] - m_idle[i]) / span, 0.0, 1.0);
                inUse += busy;
                if ((core >> i & 1) != 0 && halves < 2) half[halves++] = busy;
            }
            std::sort(use.rbegin(), use.rend());
            std::string programs;
            for (std::size_t i = 0; i < use.size() && i < 5; ++i) {
                char text[200];
                std::snprintf(text, sizeof(text), "%s%s:%.2f", i != 0 ? ";" : "", use[i].second.c_str(), use[i].first);
                programs += text;
            }
            std::fprintf(m_file, "%llu,%llu,%.2f,%.2f,%.2f,%.2f,%.2f,%s\n", static_cast<unsigned long long>(t_us), static_cast<unsigned long long>(t_us - m_lastUs), inUse, game,
                         std::max(0.0, inUse - game), half[0], half[1], programs.c_str());
        }
        m_lastTsc = now;
        m_lastUs = t_us;
        m_cycles = std::move(cycles);
        std::copy(std::begin(idle), std::end(idle), std::begin(m_idle));
    }

private:
    using Query = LONG(NTAPI*)(ULONG, PVOID, ULONG, PULONG);
    Query m_query = nullptr;
    FILE* m_file = nullptr;
    DWORD m_game = 0;
    DWORD m_processors = 0;
    std::vector<unsigned char> m_buffer = std::vector<unsigned char>(1u << 20);
    std::unordered_map<std::uint64_t, std::uint64_t> m_cycles;
    ULONG64 m_idle[64] = {};
    std::uint64_t m_lastTsc = 0;
    std::uint64_t m_lastUs = 0;
};

}  // namespace

int main(int argc, char** argv) {
    if (argc != 5 && argc != 7 && argc != 8 && argc != 9) {
        std::fprintf(stderr, "usage: thread_sampler <exe name | pid:N> <seconds, 0 = until it exits> <interval ms> <out file> [<samples.csv> <origin ns> [<stop event | -> [<windows mapping>]]]\n");
        return 2;
    }
    const std::string exe = argv[1];
    const double seconds = std::atof(argv[2]);
    const double interval = std::max(0.5, std::atof(argv[3]));
    DWORD pid = 0;
    if (exe.rfind("pid:", 0) == 0) {
        pid = static_cast<DWORD>(std::strtoul(exe.c_str() + 4, nullptr, 10));
    } else {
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
    HANDLE process = OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ | SYNCHRONIZE, FALSE, pid);
    if (process == nullptr) {
        std::fprintf(stderr, "thread_sampler: cannot open process %lu (error %lu)\n", pid, GetLastError());
        return 1;
    }
    // Raw samples (performance capture).
    FILE* raw = nullptr;
    std::string rawBase;
    std::uint64_t origin = 0;
    HANDLE stop = nullptr;
    if (argc >= 7) {
        raw = std::fopen(argv[5], "w");
        if (raw != nullptr) std::fprintf(raw, "t_us,tid,stack\n");
        rawBase = argv[5];
        if (rawBase.size() > 4 && rawBase.compare(rawBase.size() - 4, 4, ".csv") == 0) rawBase.resize(rawBase.size() - 4);
        origin = std::strtoull(argv[6], nullptr, 10);
    }
    if (argc >= 8 && std::strcmp(argv[7], "-") != 0) stop = OpenEventA(SYNCHRONIZE, FALSE, argv[7]);
    // Run profile: the game's windows; samples wait in `ring` until a window covers them or they age out.
    const SharedWindows* windows = nullptr;
    if (argc == 9 && raw != nullptr) {
        if (HANDLE mapping = OpenFileMappingA(FILE_MAP_READ, FALSE, argv[8]); mapping != nullptr) {
            const auto* view = static_cast<const SharedWindows*>(MapViewOfFile(mapping, FILE_MAP_READ, 0, 0, sizeof(SharedWindows)));
            if (view != nullptr && view->magic == kWindowsMagic && view->capacity == kWindowsCapacity) windows = view;
        }
        if (windows == nullptr) std::fprintf(stderr, "thread_sampler: no window ring %s (error %lu); writing every sample\n", argv[8], GetLastError());
    }
    std::deque<RingSample> ring;
    LONG64 windowsSeen = 0;
    std::uint64_t writtenUntil = 0;  // t_us of the last sample written
    std::uint64_t windowsLost = 0;
    std::unordered_map<std::string, std::uint32_t> stackIds;
    std::vector<const std::string*> stackOrder;
    std::unordered_map<std::uintptr_t, bool> afterSyscall;  // instruction pointer -> waiting
    FILE* waits = raw != nullptr ? std::fopen((rawBase + "-waits.csv").c_str(), "w") : nullptr;
    if (waits != nullptr) std::fprintf(waits, "t_us,tid,stack\n");
    const auto writeRaw = [&](std::uint64_t t_us, DWORD tid, const std::string& frames, bool waiting) {
        FILE* file = waiting ? waits : raw;
        if (file == nullptr) return;
        auto [it, added] = stackIds.try_emplace(frames, static_cast<std::uint32_t>(stackOrder.size()));
        if (added) stackOrder.push_back(&it->first);
        std::fprintf(file, "%llu,%lu,%u\n", static_cast<unsigned long long>(t_us), tid, it->second);
    };
    std::unique_ptr<OtherPrograms> others;
    if (raw != nullptr) others = std::make_unique<OtherPrograms>(rawBase.substr(0, rawBase.find_last_of("/\\") + 1) + "other-programs.csv", pid);
    std::uint64_t lastOthers = 0;
    std::uint64_t commandCore = 0;  // the processors "Thread_Gpu" was given (Kyty's KYTY_CPU_RESERVE)
    // The windows published since the last round: their samples go to the file, then the ring
    // forgets what is older than kRingUs.
    const auto drainWindows = [&](std::uint64_t now_us) {
        // A plain acquire load: the view is read-only, and a locked compare-exchange writes even when
        // it changes nothing (an access violation here).
        const LONG64 count = __atomic_load_n(&windows->count, __ATOMIC_ACQUIRE);
        if (count - windowsSeen > static_cast<LONG64>(kWindowsCapacity)) {
            windowsLost += static_cast<std::uint64_t>(count - windowsSeen - kWindowsCapacity);
            windowsSeen = count - kWindowsCapacity;
        }
        bool wrote = false;
        for (; windowsSeen < count; ++windowsSeen) {
            const auto& w = windows->windows[static_cast<std::uint64_t>(windowsSeen) % kWindowsCapacity];
            const std::uint64_t begin = w.begin_ns > origin ? (w.begin_ns - origin) / 1000 : 0;
            const std::uint64_t end = w.end_ns > origin ? (w.end_ns - origin) / 1000 : 0;
            for (const auto& sample : ring) {
                if (sample.t_us < begin || (writtenUntil != 0 && sample.t_us <= writtenUntil)) continue;
                if (sample.t_us > end) break;
                writeRaw(sample.t_us, sample.tid, sample.frames, sample.waiting);
                wrote = true;
            }
            writtenUntil = std::max(writtenUntil, end);
        }
        if (wrote) std::fflush(raw);
        if (wrote && waits != nullptr) std::fflush(waits);
        while (!ring.empty() && ring.front().t_us + kRingUs < now_us) ring.pop_front();
    };

    HANDLE timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
    auto modules = LoadModules(process);
    std::map<DWORD, ThreadState> threads;
    std::map<std::tuple<DWORD, std::uintptr_t, std::uintptr_t>, std::uint64_t> counts;
    const auto start = SteadyNs();
    auto lastRefresh = start - 2000000000ull;
    auto lastActivity = start;
    // Not preempted while a thread of the game is suspended.
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST);
    std::uint64_t rounds = 0;
    while (seconds <= 0 || SteadyNs() - start < static_cast<std::uint64_t>(seconds * 1e9)) {
        const auto now = SteadyNs();
        if (windows != nullptr) drainWindows(now > origin ? (now - origin) / 1000 : 0);
        if (others != nullptr && now - lastOthers >= 500000000ull) {
            lastOthers = now;
            others->Sample(now > origin ? (now - origin) / 1000 : 0, commandCore);
        }
        if (now - lastRefresh >= 1000000000ull) {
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
                state.lastCpu = state.firstCpu = state.checkCpu = ThreadCpu(thread);
                PWSTR description = nullptr;
                if (SUCCEEDED(GetThreadDescription(thread, &description)) && description != nullptr) {
                    state.description = description;
                    LocalFree(description);
                }
            }
            CloseHandle(snapshot);
        }
        // Every second: only threads that used at least 5% of a core since the last check are
        // sampled. Each sample suspends the thread (and whoever waits on it); the frame-time cost
        // grows with suspensions per second (measured: ~11,000/s +1.9 ms, ~3,200/s +0.7 ms,
        // docs/port-notes.md). Threads below 5% do not decide a frame's time.
        if (now - lastActivity >= 1000000000ull) {
            lastActivity = now;
            for (auto& [id, state] : threads) {
                const auto cpu = ThreadCpu(state.handle);
                state.active = cpu - state.checkCpu >= 500000;  // 50 ms in 100 ns units
                state.checkCpu = cpu;
                if (state.description == L"Thread_Gpu") {  // each second: KYTY_CPU_RESERVE_CORE is live
                    GROUP_AFFINITY sets[4] = {};
                    USHORT count = 0;
                    if (GetThreadSelectedCpuSetMasks(state.handle, sets, 4, &count) && count > 0) commandCore = sets[0].Mask;
                }
            }
        }
        DWORD code = 0;
        if (!GetExitCodeProcess(process, &code) || code != STILL_ACTIVE) break;
        if (stop != nullptr && WaitForSingleObject(stop, 0) == WAIT_OBJECT_0) break;
        for (auto& [id, state] : threads) {
            if (!state.active) continue;
            // Thread CPU times advance by clock ticks (about 15.6 ms), too coarse to tell a busy
            // thread from a waiting one at this interval: every active thread is sampled, and a
            // wait shows as an instruction pointer right after a syscall.
            if (SuspendThread(state.handle) == static_cast<DWORD>(-1)) continue;
            const auto sampleNs = SteadyNs();
            CONTEXT context{};
            context.ContextFlags = CONTEXT_CONTROL | CONTEXT_INTEGER;
            const bool got = GetThreadContext(state.handle, &context) != 0;
            std::uint64_t stack[256] = {};
            SIZE_T read = 0;
            if (got) {
                ReadProcessMemory(process, reinterpret_cast<const void*>(context.Rsp), stack, sizeof(stack), &read);
            }
            ResumeThread(state.handle);
            if (!got) continue;
            std::uintptr_t caller = 0;
            for (std::size_t index = 0; index < read / sizeof(std::uint64_t); ++index) {
                const auto* module = Find(modules, static_cast<std::uintptr_t>(stack[index]));
                if (module != nullptr && !module->system) {
                    caller = static_cast<std::uintptr_t>(stack[index]);
                    break;
                }
            }
            const auto rip = static_cast<std::uintptr_t>(context.Rip);
            const auto* leaf = Find(modules, rip);
            ++state.samples;
            ++counts[{id, rip, leaf != nullptr && leaf->system ? caller : 0}];
            if (raw == nullptr) continue;
            // A thread stopped right after a `syscall` instruction (0F 05) is in the kernel: waiting.
            auto waitIt = afterSyscall.find(rip);
            if (waitIt == afterSyscall.end()) {
                unsigned char bytes[2] = {};
                SIZE_T got2 = 0;
                const bool waiting = ReadProcessMemory(process, reinterpret_cast<const void*>(rip - 2), bytes, 2, &got2) && got2 == 2 && bytes[0] == 0x0F && bytes[1] == 0x05;
                waitIt = afterSyscall.emplace(rip, waiting).first;
            }
            const bool waiting = waitIt->second;
            if (waiting && (waits == nullptr || IsWorker(state.description))) continue;
            std::string frames = Describe(modules, rip);
            std::size_t kept = 1;
            for (std::size_t index = 0; index < read / sizeof(std::uint64_t) && kept < kRawFrames; ++index) {
                const auto value = static_cast<std::uintptr_t>(stack[index]);
                const auto* module = Find(modules, value);
                // The first page is the image header (module handles kept on the stack), not code.
                if (value == rip || module == nullptr || value - module->base < 0x1000) continue;
                frames += ';';
                frames += Describe(modules, value);
                ++kept;
            }
            const std::uint64_t t_us = sampleNs > origin ? (sampleNs - origin) / 1000 : 0;
            if (windows != nullptr) {
                ring.push_back({t_us, id, std::move(frames), waiting});
            } else {
                writeRaw(t_us, id, frames, waiting);
            }
        }
        ++rounds;
        if (timer != nullptr) {
            LARGE_INTEGER due{};
            due.QuadPart = -static_cast<LONGLONG>(interval * 10000.0);
            SetWaitableTimer(timer, &due, 0, nullptr, nullptr, FALSE);
            WaitForSingleObject(timer, INFINITE);
        } else {
            Sleep(static_cast<DWORD>(interval));
        }
    }
    const auto elapsed = (SteadyNs() - start) / 1e9;
    if (raw != nullptr) {
        // The windows of the last frames before the exit.
        if (windows != nullptr) drainWindows(~0ull - kRingUs);
        if (windowsLost != 0) std::fprintf(stderr, "thread_sampler: %llu windows lost (ring overrun)\n", static_cast<unsigned long long>(windowsLost));
        std::fclose(raw);
        if (waits != nullptr) std::fclose(waits);
        if (FILE* file = std::fopen((rawBase + "-stacks.txt").c_str(), "w"); file != nullptr) {
            for (std::size_t index = 0; index < stackOrder.size(); ++index) std::fprintf(file, "%zu %s\n", index, stackOrder[index]->c_str());
            std::fclose(file);
        }
        if (FILE* file = std::fopen((rawBase + "-threads.csv").c_str(), "w"); file != nullptr) {
            std::fprintf(file, "tid,name,cpu_s,samples\n");
            for (const auto& [id, state] : threads) {
                std::string name;
                for (const wchar_t c : state.description) name += (c >= 32 && c < 127 && c != ',') ? static_cast<char>(c) : '_';
                std::fprintf(file, "%lu,%s,%.3f,%llu\n", id, name.c_str(), (ThreadCpu(state.handle) - state.firstCpu) / 1e7, static_cast<unsigned long long>(state.samples));
            }
            std::fclose(file);
        }
    }
    FILE* out = std::fopen(argv[4], "w");
    if (out == nullptr) return 1;
    std::fprintf(out, "pid %lu, %.1f s, %llu rounds of %.1f ms\n", pid, elapsed, static_cast<unsigned long long>(rounds), interval);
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
