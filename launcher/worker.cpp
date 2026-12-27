#include "worker.h"

std::string Narrow(const std::wstring& text) {
	const int   size = WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), nullptr, 0, nullptr, nullptr);
	std::string out(static_cast<size_t>(size), '\0');
	WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), out.data(), size, nullptr, nullptr);
	return out;
}

std::wstring Widen(const std::string& text) {
	const int    size = MultiByteToWideChar(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), nullptr, 0);
	std::wstring out(static_cast<size_t>(size), L'\0');
	MultiByteToWideChar(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), out.data(), size);
	return out;
}

namespace {

// One argument as CommandLineToArgvW and the C runtime read it back.
std::wstring Quote(const std::wstring& argument) {
	std::wstring out         = L"\"";
	size_t       backslashes = 0;
	for (const wchar_t c: argument) {
		if (c == L'\\') {
			++backslashes;
			continue;
		}
		out.append(c == L'"' ? backslashes * 2 + 1 : backslashes, L'\\');
		backslashes = 0;
		out += c;
	}
	out.append(backslashes * 2, L'\\');
	return out + L"\"";
}

std::wstring Folder() {
	std::wstring path(32768, L'\0');
	path.resize(GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size())));
	return path.substr(0, path.find_last_of(L'\\'));
}

} // namespace

Worker::~Worker() {
	Cancel();
	if (m_reader.joinable()) {
		m_reader.join();
	}
}

bool Worker::Start(HWND window, const std::vector<std::string>& arguments) {
	if (m_running.load()) {
		return false;
	}
	if (m_reader.joinable()) {
		m_reader.join();
	}
	const auto   engine  = Folder() + L"\\engine";
	const auto   python  = engine + L"\\python\\python.exe";
	std::wstring command = Quote(python) + L" -I -X utf8 -m installer";
	for (const auto& argument: arguments) {
		command += L" " + Quote(Widen(argument));
	}

	SECURITY_ATTRIBUTES inherit {sizeof(inherit), nullptr, TRUE};
	HANDLE              read = nullptr, write = nullptr;
	if (CreatePipe(&read, &write, &inherit, 1 << 16) == 0) {
		return false;
	}
	SetHandleInformation(read, HANDLE_FLAG_INHERIT, 0);
	HANDLE nothing = CreateFileW(L"NUL", GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &inherit, OPEN_EXISTING, 0,
	                             nullptr);

	STARTUPINFOW start {};
	start.cb         = sizeof(start);
	start.dwFlags    = STARTF_USESTDHANDLES;
	start.hStdOutput = write;
	start.hStdError  = nothing;
	start.hStdInput  = nothing;
	PROCESS_INFORMATION process {};
	const BOOL made = CreateProcessW(python.c_str(), command.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW | CREATE_SUSPENDED, nullptr,
	                                 engine.c_str(), &start, &process);
	CloseHandle(write);
	if (nothing != INVALID_HANDLE_VALUE) {
		CloseHandle(nothing);
	}
	if (made == 0) {
		CloseHandle(read);
		return false;
	}
	// Its children (the relinker) end with it.
	if (m_job != nullptr) {
		CloseHandle(m_job);
	}
	m_job = CreateJobObjectW(nullptr, nullptr);
	if (m_job != nullptr) {
		JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits {};
		limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_BREAKAWAY_OK;
		SetInformationJobObject(m_job, JobObjectExtendedLimitInformation, &limits, sizeof(limits));
		AssignProcessToJobObject(m_job, process.hProcess);
	}
	ResumeThread(process.hThread);
	CloseHandle(process.hThread);
	m_process  = process.hProcess;
	m_released = false;
	m_running.store(true);
	m_reader = std::thread([this, window, read] { Read(window, read); });
	return true;
}

void Worker::Read(HWND window, HANDLE pipe) {
	std::string pending;
	char        buffer[4096];
	DWORD       got  = 0;
	const auto  push = [&](Json event) {
		{
			std::scoped_lock lock(m_mutex);
			m_events.push_back(std::move(event));
		}
		PostMessageW(window, WM_WORKER, 0, 0);
	};
	while (ReadFile(pipe, buffer, sizeof(buffer), &got, nullptr) != 0 && got != 0) {
		pending.append(buffer, got);
		for (size_t end = 0; (end = pending.find('\n')) != std::string::npos; pending.erase(0, end + 1)) {
			auto event = Json::parse(pending.begin(), pending.begin() + static_cast<ptrdiff_t>(end), nullptr, false);
			if (event.is_object() && event.contains("type")) {
				push(std::move(event));
			}
		}
	}
	CloseHandle(pipe);
	DWORD code = 1;
	WaitForSingleObject(m_process, INFINITE);
	GetExitCodeProcess(m_process, &code);
	CloseHandle(m_process);
	m_process = nullptr;
	m_running.store(false);
	push(Json {{"type", "exit"}, {"code", code}});
}

std::vector<Json> Worker::Take() {
	std::scoped_lock lock(m_mutex);
	return std::exchange(m_events, {});
}

void Worker::Cancel() {
	if (m_running.load() && m_job != nullptr && !m_released) {
		TerminateJobObject(m_job, 1);
	}
}

void Worker::Release() {
	m_released = true;
	if (m_job != nullptr) {
		JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits {};
		SetInformationJobObject(m_job, JobObjectExtendedLimitInformation, &limits, sizeof(limits));
	}
}
