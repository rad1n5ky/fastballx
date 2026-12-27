// Runs the setup's commands (python -m installer ..., installer/cli.py) without a window and hands over their events.
#pragma once

#include <windows.h>

#include <atomic>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "nlohmann/json.hpp"

using Json = nlohmann::json;

std::string  Narrow(const std::wstring& text); // UTF-8
std::wstring Widen(const std::string& text);

// Events that are read from a worker wake this window.
constexpr UINT WM_WORKER = WM_APP + 1;

class Worker {
public:
	Worker() = default;
	~Worker();
	Worker(const Worker&)            = delete;
	Worker& operator=(const Worker&) = delete;

	// False when the process did not start. One command at a time.
	bool Start(HWND window, const std::vector<std::string>& arguments);
	// The events since the last call. The last one of a command is {"type": "exit", "code": n}.
	std::vector<Json> Take();
	[[nodiscard]] bool Running() const { return m_running.load(); }
	// Ends the command and everything it started.
	void Cancel();
	// From here on the command goes on when the launcher closes (the game, an update's file swap). The launcher then
	// ends with ExitProcess: the reader thread still waits.
	void Release();
	[[nodiscard]] bool Released() const { return m_released; }

private:
	void Read(HWND window, HANDLE pipe);

	std::thread       m_reader;
	std::mutex        m_mutex;
	std::vector<Json> m_events;
	std::atomic<bool> m_running {false};
	HANDLE            m_process = nullptr;
	HANDLE            m_job      = nullptr;
	bool              m_released = false;
};
