// What the launcher knows and does; app.cpp draws it, main.cpp is the window around it.
#pragma once

#include "ini.h"
#include "ui.h"
#include "worker.h"

#include <array>
#include <filesystem>
#include <string>
#include <vector>

struct Check {
	std::string label, state, text, link;
};

struct Game {
	std::string path, version, problem;
	bool        ok = false;
};

struct Slot {
	std::string id, kind, source, path, title, state;
	long long   time = 0, size = 0;
	bool        chosen = false;
};

enum class Task : uint8_t { None, State, Look, Install, Play, Saves, Transfer, Backup, Report, Shortcut, ClearCache, Remove, CheckUpdate, Update, Diamond };
struct Setting; // a row of the settings (app.cpp)
enum class Dialog : uint8_t { None, Message, Offer, Replace, Remove };

class App {
public:
	App(std::filesystem::path root, HWND window);

	// The first questions to the setup. `menu`: the window was asked for; `updated`: a new version was just put in place.
	void Start(bool menu, bool updated);
	// Reads what the workers said.
	void Pump();
	void Draw(const Painter& p, Ui& ui);
	// Made-up contents for screen n, for pictures and the release's check (main.cpp, --tour); false after the last one.
	bool Sample(int n);

	bool               quit = false;      // the window should close
	bool               show = false;      // the window should be visible
	bool               minimize = false;  // once: the game started
	bool               restore  = false;  // once: it ended
	[[nodiscard]] bool Busy() const { return m_task != Task::None || m_finder.Running(); }
	[[nodiscard]] bool Playing() const { return m_task == Task::Play; }
	Worker&            Commands() { return m_worker; }

private:
	void Run(Task task, std::vector<std::string> arguments);
	void OnEvent(const Json& event);
	void OnFinder(const Json& event);
	void OnDone(const Json& event);
	void ReadSlots(const Json& slots);
	void Find();
	void Play();
	void Install();
	void Transfer(bool replace);
	void LookForUpdate();
	void Update();
	[[nodiscard]] bool                     Nightly() const { return m_ini.GetInt("nightly", 0) != 0; }
	[[nodiscard]] std::vector<std::string> UpdateCommand(const char* command) const;
	[[nodiscard]] std::string              Offer() const; // "Version 0.1.3 is out"
	void Say(std::string text);
	void Tell(std::string title, std::string text, std::string link = {});
	void Open(const std::filesystem::path& path) const;
	std::string PickFolder(const wchar_t* title) const;

	void DrawHeader(const Painter& p, Ui& ui);
	void DrawFooter(const Painter& p, Ui& ui);
	void DrawPlay(const Painter& p, Ui& ui);
	void DrawSetup(const Painter& p, Ui& ui);
	void DrawProgress(const Painter& p, Ui& ui);
	void DrawSaves(const Painter& p, Ui& ui);
	void DrawSettings(const Painter& p, Ui& ui);
	void DrawDiamond(const Painter& p, Ui& ui);
	void DrawTools(const Painter& p, Ui& ui);
	float DrawRows(const Painter& p, Ui& ui, const std::vector<Setting>& all, size_t& selected, size_t knobs, float y, bool enabled);
	float DrawAbout(const Painter& p, Ui& ui, const Setting& s, float height, bool enabled);
	void DrawName(const Painter& p, Ui& ui, const Setting& s, const Rect& r, bool pressed, bool enabled);
	int  Value(const Setting& s);
	static std::string ValueName(const Setting& s, int value);
	void SetValue(const Setting& s, int value);
	void DrawDialog(const Painter& p, Ui& ui);
	void DrawChecks(const Painter& p, Ui& ui, const Rect& card);
	bool DrawSlot(const Painter& p, Ui& ui, size_t index, const Rect& line);

	[[nodiscard]] size_t Count(const char* state) const;
	[[nodiscard]] bool   Blocked() const; // a check stops an install

	std::filesystem::path m_root;
	HWND                  m_window;
	Ini                   m_ini, m_settings;
	Worker                m_worker, m_finder;

	Task        m_task = Task::None;
	std::string m_progress;
	float       m_fraction = -1.0f, m_shown = 0.0f;
	bool        m_failed = false;

	size_t             m_tab = 0;
	std::string        m_release;
	bool               m_known = false, m_installed = false, m_outdated = false, m_gone = false, m_found_all = false;
	bool               m_straight = false, m_offer = false;
	bool               m_rebuilt  = false; // the build after an update was started, once
	bool               m_quiet    = false; // nobody asked for the running command: no dialog when it fails
	int                m_saves_here = 0;
	long long          m_built      = 0;
	Game               m_game;
	std::vector<Check> m_checks;
	std::vector<Slot>  m_slots;
	float              m_scroll = 0.0f, m_scroll_to = 0.0f;

	Dialog      m_dialog = Dialog::None;
	std::string m_title, m_text, m_link;
	std::string m_status;
	float       m_status_at = -10.0f, m_opened_at = 0.0f;
	std::string m_new_version, m_page;
	bool        m_way_back      = false; // m_new_version is a release older than the installed nightly build
	bool        m_asked_nightly = false; // what the running or last check was about

	std::array<float, 32> m_knobs {}; // the settings page's, then Diamond Dynasty's
	int                   m_dragging = -1;
	size_t                m_setting  = 0, m_row = 0;

	bool        m_offered = false, m_typing = false; // Diamond Dynasty: this build has its server; the name is being typed
	long long   m_cards = 0, m_pictures = 0;
	std::string m_name;
};
