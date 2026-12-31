#include "app.h"

#include <shellapi.h>
#include <shobjidl.h>

#include <ctime>
#include <functional>

namespace {

constexpr float WIDTH = 1060.0f, HEIGHT = 630.0f, EDGE = 26.0f, FOOT = 52.0f, TOP = 66.0f, BOTTOM = HEIGHT - FOOT - 16.0f;
constexpr float SIDE_W = 300.0f, SIDE_X = WIDTH - EDGE - SIDE_W, LIST_W = SIDE_X - 18.0f - EDGE;
constexpr std::array<const char*, 4> TABS {"Play", "Saves", "Settings", "Tools"};

std::string Text(const Json& event, const char* key) {
	const auto found = event.find(key);
	return found != event.end() && found->is_string() ? found->get<std::string>() : std::string();
}
bool Flag(const Json& event, const char* key) {
	const auto found = event.find(key);
	return found != event.end() && found->is_boolean() && found->get<bool>();
}
long long Number(const Json& event, const char* key) {
	const auto found = event.find(key);
	return found != event.end() && found->is_number() ? found->get<long long>() : 0;
}

std::string Day(long long time) {
	const auto at = static_cast<time_t>(time);
	tm         local {};
	char       text[64] {};
	if (time <= 0 || localtime_s(&local, &at) != 0) {
		return {};
	}
	strftime(text, sizeof(text), "%b %d, %Y", &local);
	return text;
}

Game ReadGame(const Json& event) {
	return {Text(event, "path"), Text(event, "version"), Text(event, "problem"), Flag(event, "ok")};
}

ImU32 StateColor(const std::string& state) {
	return state == "ok" ? GOOD : state == "warn" ? WARN : ACCENT_TOP;
}

} // namespace

App::App(std::filesystem::path root, HWND window)
    : m_root(std::move(root)), m_window(window), m_ini(m_root / "launcher.ini", "Written by FastballX.exe."),
      m_settings(m_root / "game" / "settings.ini", "Written by the settings menu (F1 in the game).") {}

// ---- commands

void App::Start(bool menu, bool updated) {
	m_straight = !menu && !updated && m_ini.GetInt("start_now", 0) != 0;
	show       = !m_straight;
	m_game.path = m_ini.Get("game_folder");
	if (updated) {
		Say("FastballX was updated.");
	}
	Run(Task::State, {"state"});
}

void App::Run(Task task, std::vector<std::string> arguments) {
	if (m_task != Task::None) {
		Say("One moment: something else is still running.");
		return;
	}
	m_progress.clear();
	m_fraction = -1.0f;
	m_shown    = 0.0f;
	m_failed   = false;
	if (task == Task::CheckUpdate) {
		m_asked_nightly = Nightly();
	}
	if (m_worker.Start(m_window, arguments)) {
		m_task = task;
	} else {
		show = true;
		Tell("FastballX is incomplete", "Its engine folder did not start. Unpack the whole download into a folder of its own (not "
		                                "inside the zip viewer) and start FastballX.exe there. If it happens again, a virus scanner may "
		                                "have removed a file.");
	}
}

void App::Find() {
	if (!m_finder.Running()) {
		m_found_all = false;
		m_finder.Start(m_window, {"find"});
	}
}

void App::Play() {
	Run(Task::Play, {"play", "--resolution", m_ini.Get("resolution", "1080")});
}

void App::Install() {
	if (m_game.path.empty()) {
		return;
	}
	m_ini.Set("game_folder", m_game.path);
	m_tab = 0;
	Run(Task::Install, {"install", "--game", m_game.path});
}

void App::Transfer(bool replace) {
	std::vector<std::string> arguments {"transfer"};
	if (replace) {
		arguments.emplace_back("--replace");
	}
	for (const auto& slot: m_slots) {
		if (slot.chosen) {
			arguments.push_back(slot.path);
		}
	}
	Run(Task::Transfer, std::move(arguments));
}

void App::Say(std::string text) {
	m_status    = std::move(text);
	m_status_at = static_cast<float>(ImGui::GetTime());
}

void App::Tell(std::string title, std::string text, std::string link) {
	m_dialog    = Dialog::Message;
	m_title     = std::move(title);
	m_text      = std::move(text);
	m_link      = std::move(link);
	m_opened_at = static_cast<float>(ImGui::GetTime());
}

void App::Pump() {
	for (const auto& event: m_finder.Take()) {
		OnFinder(event);
	}
	for (const auto& event: m_worker.Take()) {
		OnEvent(event);
	}
}

void App::OnFinder(const Json& event) {
	const auto type = Text(event, "type");
	if (type == "game") {
		const auto game = ReadGame(event.value("game", Json::object()));
		if (!m_installed && (m_game.path.empty() || (!m_game.ok && game.ok))) {
			m_game = game;
		}
	} else if (type == "saves") {
		ReadSlots(event.value("slots", Json::array()));
	} else if (type == "exit") {
		m_found_all = true;
		if (m_offer && Count("new") != 0) {
			m_dialog    = Dialog::Offer;
			m_opened_at = static_cast<float>(ImGui::GetTime());
		}
		m_offer = false;
	}
}

void App::ReadSlots(const Json& slots) {
	std::vector<Slot> next;
	for (const auto& item: slots) {
		Slot slot {Text(item, "id"), Text(item, "kind"), Text(item, "source"), Text(item, "path"), Text(item, "title"), Text(item, "state"),
		           Number(item, "time"), Number(item, "size")};
		slot.chosen = slot.state == "new";
		for (const auto& old: m_slots) {
			if (old.path == slot.path && old.state == slot.state) {
				slot.chosen = old.chosen;
			}
		}
		next.push_back(std::move(slot));
	}
	m_slots = std::move(next);
}

void App::OnEvent(const Json& event) {
	const auto type = Text(event, "type");
	if (type == "progress") {
		m_progress = Text(event, "text");
		m_fraction = event.value("fraction", -1.0f);
	} else if (type == "warning") {
		Say(Text(event, "text"));
	} else if (type == "error") {
		m_failed = true;
		if (m_quiet) {
			return;
		}
		show    = true;
		restore = true;
		static constexpr std::array NAMES {"", "", "That folder does not work", "The game was not installed", "The game did not start", "No saves found",
		                                   "Nothing was transferred", "No backup was made", "No report was made", "No shortcut was made",
		                                   "The shader cache is still there", "The game is still there", "No answer about updates",
		                                   "FastballX was not updated"};
		Tell(NAMES[static_cast<size_t>(m_task)], Text(event, "text"));
	} else if (type == "started") {
		m_worker.Release(); // the game goes on without the launcher
		minimize = true;
	} else if (type == "ended") {
		restore = true;
		if (!Flag(event, "ok")) {
			show            = true;
			const auto why  = Text(event, "text");
			Tell("The game stopped", (why.empty() ? "It ended with code " + Text(event, "code") + "." : why) +
			                             " If it happens again, Tools > Problem report makes a file for a bug report.");
		} else if (m_straight) {
			quit = true;
		}
	} else if (type == "done") {
		OnDone(event);
	} else if (type == "exit") {
		const auto task = std::exchange(m_task, Task::None);
		m_quiet         = false;
		if (task == Task::State && (m_failed || !m_known)) {
			show = true;
		} else if (task == Task::State) {
			if (m_straight) {
				if (m_installed && !m_outdated && !m_gone) {
					Play();
					return;
				}
				m_straight = false;
				show       = true;
			}
			if (m_installed && m_outdated && !m_gone && !m_rebuilt) { // a new version: what it builds may have changed
				m_rebuilt = true;
				Install();
				return;
			}
			LookForUpdate();
		} else if (task == Task::Install || task == Task::Transfer || task == Task::Remove) {
			Run(Task::State, {"state"});
		} else if (task == Task::CheckUpdate && m_asked_nightly != Nightly()) { // switched meanwhile
			LookForUpdate();
		}
	}
}

std::vector<std::string> App::UpdateCommand(const char* command) const {
	std::vector<std::string> arguments {command};
	if (Nightly()) {
		arguments.emplace_back("--nightly");
	}
	return arguments;
}

std::string App::Offer() const {
	return m_way_back ? "Back to version " + m_new_version : "Version " + m_new_version + " is out";
}

// Once a day, when nothing else runs and the player did not turn it off.
void App::LookForUpdate() {
	if (m_task != Task::None || m_ini.GetInt("updates", 1) == 0 || !m_new_version.empty() ||
	    std::time(nullptr) - m_ini.GetInt("update_asked", 0) <= 20 * 3600) {
		return;
	}
	m_ini.Set("update_asked", std::to_string(std::time(nullptr)));
	Run(Task::CheckUpdate, UpdateCommand("check-update"));
	m_quiet = true;
}

void App::Update() {
	auto arguments = UpdateCommand("update");
	arguments.insert(arguments.end(), {"--wait", std::to_string(GetCurrentProcessId())});
	Run(Task::Update, arguments);
}

void App::OnDone(const Json& event) {
	switch (m_task) {
		case Task::State: {
			m_known           = true;
			m_release         = Text(event, "release");
			m_installed       = Flag(event, "installed");
			m_outdated        = Flag(event, "outdated");
			m_saves_here      = static_cast<int>(Number(event, "saves"));
			const auto record = event.value("record", Json::object());
			const auto game   = event.value("game", Json::object());
			m_built           = Number(record, "installed");
			if (m_installed) {
				m_game      = ReadGame(game);
				m_gone      = !m_game.ok;
				m_game.path = Text(record, "game");
			} else {
				m_gone = false;
			}
			m_checks.clear();
			for (const auto& check: event.value("checks", Json::array())) {
				m_checks.push_back({Text(check, "label"), Text(check, "state"), Text(check, "text"), Text(check, "link")});
			}
			if ((!m_installed || m_gone) && !m_found_all) {
				Find();
			}
			break;
		}
		case Task::Look:
			m_game = ReadGame(event.value("game", Json::object()));
			if (m_game.ok && (m_installed || m_gone)) { // the game moved, or another copy of it
				m_gone = false;
				Say("The game is linked to its new folder.");
			}
			break;
		case Task::Install:
			Say("The game is ready.");
			if (m_ini.GetInt("saves_offered", 0) == 0) { // once: the Switch saves on this PC
				m_ini.Set("saves_offered", "1");
				m_offer = true;
				Find();
			}
			break;
		case Task::Saves:
			ReadSlots(event.value("slots", Json::array()));
			m_tab = 1;
			Say(std::to_string(m_slots.size()) + (m_slots.size() == 1 ? " save found." : " saves found."));
			break;
		case Task::Transfer: {
			const auto count = Number(event, "transferred");
			Say(std::to_string(count) + (count == 1 ? " save transferred." : " saves transferred.") + " Load it in the game.");
			for (auto& slot: m_slots) {
				if (slot.chosen) {
					slot.state = "here";
				}
				slot.chosen = false;
			}
			break;
		}
		case Task::Backup:
			Say("Backup made: " + Narrow(std::filesystem::path(Widen(Text(event, "path"))).filename().wstring()));
			Open(m_root / "backups");
			break;
		case Task::Report:
			Say("Report made. Look through it before you share it.");
			Open(m_root / "reports");
			break;
		case Task::Shortcut: Say("The shortcut is on the desktop."); break;
		case Task::ClearCache: Say("Cleared. The next start takes longer: it builds the shaders again."); break;
		case Task::Remove: Say("The built game is gone. Your saves and settings are still here."); break;
		case Task::CheckUpdate:
			if (m_asked_nightly != Nightly()) {
				break;
			}
			m_new_version = Flag(event, "newer") ? Text(event, "version") : "";
			m_page        = Text(event, "page");
			m_way_back    = Flag(event, "back");
			if (!m_new_version.empty()) {
				Say(Offer() + ".");
			} else if (m_tab == 3) {
				Say("This is the newest version.");
			}
			break;
		case Task::Update: // the new version's own Python waits for this program to end
			m_worker.Release();
			quit = true;
			break;
		default: break;
	}
}

void App::Open(const std::filesystem::path& path) const {
	std::error_code error;
	std::filesystem::create_directories(path, error);
	ShellExecuteW(m_window, L"open", path.c_str(), nullptr, nullptr, SW_SHOWNORMAL);
}

std::string App::PickFolder(const wchar_t* title) const {
	std::string      out;
	IFileOpenDialog* dialog = nullptr;
	if (FAILED(CoCreateInstance(CLSID_FileOpenDialog, nullptr, CLSCTX_ALL, IID_PPV_ARGS(&dialog)))) {
		return out;
	}
	DWORD options = 0;
	dialog->GetOptions(&options);
	dialog->SetOptions(options | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST);
	dialog->SetTitle(title);
	IShellItem* item = nullptr;
	if (SUCCEEDED(dialog->Show(m_window)) && SUCCEEDED(dialog->GetResult(&item))) {
		PWSTR path = nullptr;
		if (SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &path))) {
			out = Narrow(path);
			CoTaskMemFree(path);
		}
		item->Release();
	}
	dialog->Release();
	return out;
}

size_t App::Count(const char* state) const {
	return static_cast<size_t>(std::count_if(m_slots.begin(), m_slots.end(), [&](const Slot& s) { return s.state == state; }));
}

bool App::Blocked() const {
	return std::any_of(m_checks.begin(), m_checks.end(), [](const Check& c) { return c.state == "bad"; });
}

// ---- the frame around every screen

void App::Draw(const Painter& p, Ui& ui) {
	ui.Begin(p);
	if (m_dialog == Dialog::None) {
		if (ui.Pressed({ImGuiKey_Q, ImGuiKey_GamepadL1})) {
			m_tab = (m_tab + TABS.size() - 1) % TABS.size();
		}
		if (ui.Pressed({ImGuiKey_E, ImGuiKey_Tab, ImGuiKey_GamepadR1})) {
			m_tab = (m_tab + 1) % TABS.size();
		}
	}
	DrawHeader(p, ui);
	switch (m_tab) {
		case 0:
			if (m_task == Task::Install || m_task == Task::Update) {
				DrawProgress(p, ui);
			} else if (m_known && (!m_installed || m_gone)) {
				DrawSetup(p, ui);
			} else {
				DrawPlay(p, ui);
			}
			break;
		case 1: DrawSaves(p, ui); break;
		case 2: DrawSettings(p, ui); break;
		default: DrawTools(p, ui); break;
	}
	DrawFooter(p, ui);
	if (m_dialog != Dialog::None) {
		DrawDialog(p, ui);
	}
	ui.animating |= Busy() || ui.time - m_status_at < 5.0f;
}

void App::DrawHeader(const Painter& p, Ui& ui) {
	Baseball(p, {EDGE + 15.0f, 32.0f}, 15.0f);
	float x = EDGE + 50.0f;
	for (size_t i = 0; i < TABS.size(); ++i) {
		const Rect tab {x, 15.0f, p.Measure(g_fonts.italic, 17.0f, TABS[i]) + 36.0f, 34.0f};
		const bool hover = tab.Contains(ui.mouse) && m_dialog == Dialog::None;
		if (i == m_tab) {
			Slab(p, tab);
		}
		p.Centered(g_fonts.italic, 17.0f, tab.Center(), i == m_tab ? WHITE : hover ? FG : MUTED, TABS[i]);
		if (i == 1 && m_installed && Count("new") != 0 && m_tab != 1) {
			p.Circle({tab.Right() - 9.0f, tab.y + 8.0f}, 3.5f, ACCENT_TOP);
		}
		if (i == 3 && !m_new_version.empty() && m_tab != 3) {
			p.Circle({tab.Right() - 9.0f, tab.y + 8.0f}, 3.5f, GOOD);
		}
		if (hover && ui.clicked) {
			m_tab = i;
		}
		x = tab.Right() + 6.0f;
	}
	const auto version = m_release.substr(0, m_release.find('+'));
	p.Right(g_fonts.italic, 17.0f, WIDTH - EDGE, 32.0f, FG, "FastballX");
	if (!version.empty()) {
		p.Right(g_fonts.regular, 14.0f, WIDTH - EDGE - p.Measure(g_fonts.italic, 17.0f, "FastballX") - 10.0f, 33.0f, MUTED, version);
	}
}

void App::DrawFooter(const Painter& p, Ui& ui) {
	const Rect  foot {0.0f, HEIGHT - FOOT, WIDTH, FOOT};
	const float y = foot.Center().y;
	p.Fill({-2000.0f, foot.y, 5000.0f, 3000.0f}, 0.0f, PANEL);
	p.Fill({-2000.0f, foot.y, 5000.0f, 1.0f}, 0.0f, LINE);

	struct Hint {
		std::array<const char*, 2> keys;
		const char*                action;
	};
	static constexpr std::array KEYS {Hint {{"Enter", nullptr}, "Choose"}, Hint {{"Q", "E"}, "Tabs"}};
	static constexpr std::array PAD {Hint {{"pad:A", nullptr}, "Choose"}, Hint {{"LB", "RB"}, "Tabs"}};
	float                       x = WIDTH - EDGE;
	const auto&                 hints = ui.pad ? PAD : KEYS;
	for (size_t i = hints.size(); i-- > 0;) {
		float width = 5.0f + p.Measure(g_fonts.regular, 14.0f, hints[i].action);
		for (const char* key: hints[i].keys) {
			width += key != nullptr ? 3.0f + CapWidth(p, key) : 0.0f;
		}
		x -= width;
		float at = x;
		for (const char* key: hints[i].keys) {
			if (key != nullptr) {
				at += Cap(p, at, y, key) + 3.0f;
			}
		}
		p.Text(g_fonts.regular, 14.0f, at + 2.0f, y, MUTED, hints[i].action);
		x -= 16.0f;
	}
	const float room = x - EDGE - 20.0f;
	const float age  = ui.time - m_status_at;
	if (!m_status.empty() && age < 5.0f) {
		Painter faded = p;
		faded.alpha *= std::clamp((5.0f - age) / 0.6f, 0.0f, 1.0f);
		faded.Text(g_fonts.strong, 14.0f, EDGE, y, FG, p.Fit(g_fonts.strong, 14.0f, m_status, room));
	} else if (m_task != Task::None && m_task != Task::Install && m_task != Task::Play && m_task != Task::State) {
		Spinner(p, {EDGE + 8.0f, y}, 7.0f, ui.time);
		p.Text(g_fonts.regular, 14.0f, EDGE + 26.0f, y, MUTED, p.Fit(g_fonts.regular, 14.0f, m_progress.empty() ? "Working" : m_progress, room));
	} else if (m_finder.Running()) {
		Spinner(p, {EDGE + 8.0f, y}, 7.0f, ui.time);
		p.Text(g_fonts.regular, 14.0f, EDGE + 26.0f, y, MUTED, m_installed ? "Looking for Switch saves" : "Looking for the game on your disks");
	} else {
		p.Text(g_fonts.regular, 14.0f, EDGE, y, MUTED,
		       p.Fit(g_fonts.regular, 14.0f, "Fan project. Not affiliated with Sony Interactive Entertainment, San Diego Studio or MLB.", room));
	}
}

// ---- Play

namespace {

// The large card with the ball at its right.
void Hero(const Painter& p, const Rect& r, float time) {
	p.Fill(r, 12.0f, PANEL);
	p.draw->PushClipRect(p.At(r.x + 1.0f, r.y + 1.0f), p.At(r.Right() - 1.0f, r.Bottom() - 1.0f), true);
	// Light from the ball's side, in rings
	const ImVec2 ball {r.Right() - 158.0f, r.Bottom() - 150.0f};
	for (int i = 26; i > 0; --i) {
		p.draw->AddCircleFilled(p.At(ball.x, ball.y), (150.0f + static_cast<float>(i) * 13.0f) * p.scale, p.Fade(Hex(0x2f5da8, 4)), 128);
	}
	BigBaseball(p, ball, 162.0f, -0.42f + time * 0.10f);
	p.draw->PopClipRect();
	p.draw->PushClipRect(p.At(r.x, r.y), p.At(r.Right(), r.Bottom()), true); // the card's round corners over the ball
	p.draw->AddRect(p.At(r.x - 6.0f, r.y - 6.0f), p.At(r.Right() + 6.0f, r.Bottom() + 6.0f), p.Fade(BG), 18.0f * p.scale, 0, 12.0f * p.scale);
	p.draw->PopClipRect();
	p.Outline(r, 12.0f, LINE);
}

} // namespace

void App::DrawPlay(const Painter& p, Ui& ui) {
	const Rect hero {EDGE, TOP, WIDTH - EDGE * 2.0f, 348.0f};
	Hero(p, hero, 0.0f);
	const float left = hero.x + 36.0f;
	p.Text(g_fonts.strong, 14.0f, left, hero.y + 52.0f, ACCENT_TOP, "PLAYSTATION 5 VERSION, NATIVE ON WINDOWS");
	p.Text(g_fonts.italic, 46.0f, left, hero.y + 96.0f, FG, "MLB The Show 26");
	const bool playing = m_task == Task::Play;
	const bool ready   = m_known && m_installed && m_task == Task::None;
	p.Paragraph(g_fonts.regular, 15.5f, {left, hero.y + 130.0f, 480.0f, 80.0f}, MUTED,
	            playing      ? "The game is running. This window can stay open or be closed."
	            : !m_known   ? "One moment"
	                         : "Exhibition, Road to the Show and Franchise, offline. In the game, F1 or both sticks pressed (L3 + R3) opens the settings.",
	            22.0f);
	const Rect button {left + 8.0f, hero.Bottom() - 104.0f, 220.0f, 60.0f};
	if (playing) {
		Spinner(p, {left + 14.0f, button.Center().y}, 11.0f, ui.time);
		p.Text(g_fonts.strong, 17.0f, left + 38.0f, button.Center().y, FG, "Running");
	} else if (ui.Main(p, "play", button, "PLAY", 25.0f, ready)) {
		Play();
	}
	if (ready && !ui.Focused("play") && !ui.pad && !ui.keys) {
		ui.Focus("play");
	}

	// What is behind it
	const float y = hero.Bottom() + 14.0f, h = BOTTOM - y, w = (hero.w - 28.0f) / 3.0f;
	const auto  card = [&](int i, const char* title, const std::string& value, const std::string& below) {
		const Rect r {EDGE + static_cast<float>(i) * (w + 14.0f), y, w, h};
		Card(p, r);
		p.Text(g_fonts.strong, 14.0f, r.x + 18.0f, r.y + 24.0f, MUTED, title);
		p.Text(g_fonts.strong, 17.0f, r.x + 18.0f, r.y + 50.0f, FG, p.Fit(g_fonts.strong, 17.0f, value, w - 36.0f));
		p.Paragraph(g_fonts.regular, 14.0f, {r.x + 18.0f, r.y + 66.0f, w - 36.0f, 42.0f}, MUTED, below, 19.0f);
		return r;
	};
	card(0, "Game", m_installed ? "Version " + m_game.version : "", p.Fit(g_fonts.regular, 14.0f, m_game.path, w - 36.0f, true));
	const auto fresh = Count("new");
	const auto saves = card(1, "Saves", m_saves_here == 1 ? "1 save" : std::to_string(m_saves_here) + " saves",
	                        fresh == 0 ? "Road to the Show and Franchise" : "");
	if (fresh != 0 && ui.Button(p, "bring", {saves.x + 18.0f, saves.y + 72.0f, saves.w - 36.0f, 34.0f},
	                            "Transfer " + std::to_string(fresh) + (fresh == 1 ? " Switch save" : " Switch saves"))) {
		m_tab = 1;
	}
	const auto worst = std::find_if(m_checks.begin(), m_checks.end(), [](const Check& c) { return c.state != "ok"; });
	if (!m_new_version.empty()) {
		const auto r = card(2, "Update", Offer(), "");
		if (ui.Button(p, "update", {r.x + 18.0f, r.y + 72.0f, r.w - 36.0f, 34.0f}, "Download and restart", m_task == Task::None)) {
			Update();
		}
	} else if (worst != m_checks.end()) {
		card(2, "This PC", worst->label, worst->text);
	} else {
		const auto gpu = m_checks.size() > 2 ? m_checks[2].text : "";
		card(2, "This PC", m_known ? "Everything is ready" : "", gpu);
	}
}

void App::DrawChecks(const Painter& p, Ui& ui, const Rect& card) {
	Card(p, card);
	p.Text(g_fonts.strong, 14.0f, card.x + 18.0f, card.y + 24.0f, MUTED, "This PC");
	float y = card.y + 40.0f;
	for (const auto& check: m_checks) {
		if (y > card.Bottom() - 24.0f) {
			break;
		}
		const ImVec2 dot {card.x + 26.0f, y + 12.0f};
		if (check.state == "ok") {
			Tick(p, dot, GOOD);
		} else {
			p.Circle(dot, 4.5f, StateColor(check.state));
		}
		p.Text(g_fonts.strong, 14.0f, card.x + 42.0f, y + 12.0f, FG, check.label);
		if (check.state == "ok") {
			y = p.Paragraph(g_fonts.regular, 13.0f, {card.x + 42.0f, y + 22.0f, card.w - 58.0f, card.Bottom() - y - 30.0f}, MUTED, check.text, 17.0f) + 13.0f;
		} else {
			y = p.Paragraph(g_fonts.regular, 13.0f, {card.x + 42.0f, y + 22.0f, card.w - 58.0f, card.Bottom() - y - 30.0f}, StateColor(check.state), check.text, 17.0f) + 13.0f;
			if (!check.link.empty()) {
				if (ui.Button(p, check.label.c_str(), {card.x + 42.0f, y - 2.0f, 150.0f, 30.0f}, "Get it")) {
					ShellExecuteW(m_window, L"open", Widen(check.link).c_str(), nullptr, nullptr, SW_SHOWNORMAL);
				}
				y += 36.0f;
			}
		}
	}
	if (ui.Button(p, "again", {card.Right() - 98.0f, card.y + 10.0f, 84.0f, 28.0f}, "Check", m_task == Task::None)) {
		Run(Task::State, {"state"});
	}
}

void App::DrawSetup(const Painter& p, Ui& ui) {
	const Rect card {EDGE, TOP, LIST_W, BOTTOM - TOP};
	Card(p, card);
	const float left = card.x + 30.0f, width = card.w - 60.0f;
	p.Text(g_fonts.italic, 30.0f, left, card.y + 48.0f, FG, m_gone ? "Where is the game now?" : "Set up the game");
	float y = p.Paragraph(g_fonts.regular, 15.0f, {left, card.y + 78.0f, width, 100.0f}, MUTED,
	                      m_gone ? "The game reads its data from your copy of MLB The Show 26, and that copy is no longer in its folder. Connect its "
	                               "disk, or choose the folder it is in now."
	                             : "FastballX contains no part of the game. It builds it on this PC, in about a minute, from your own copy of MLB The "
	                               "Show 26 for PS5, version 01.018.000. Your copy is only read, and must stay where it is afterwards.",
	                      22.0f);
	y += 34.0f;
	p.Text(g_fonts.strong, 14.0f, left, y, MUTED, "Your copy of the game");
	const Rect field {left, y + 16.0f, width - 122.0f, 40.0f};
	p.Fill(field, 7.0f, Hex(0x0a1528));
	p.Outline(field, 7.0f, m_game.ok ? Hex(0x2c7a5a) : LINE_STRONG);
	const bool searching = m_finder.Running() && m_game.path.empty();
	p.Text(g_fonts.regular, 14.5f, field.x + 14.0f, field.Center().y, m_game.path.empty() ? MUTED : FG,
	       m_game.path.empty() ? std::string(searching ? "Looking for it" : "Not found yet: choose the folder with eboot.bin")
	                           : p.Fit(g_fonts.regular, 14.5f, m_game.path, field.w - 28.0f, true));
	if (ui.Button(p, "browse", {field.Right() + 10.0f, field.y, 112.0f, 40.0f}, "Choose", m_task == Task::None)) {
		if (const auto folder = PickFolder(L"The folder with eboot.bin of MLB The Show 26 for PS5"); !folder.empty()) {
			Run(Task::Look, {"look", folder});
		}
	}
	y = field.Bottom() + 24.0f;
	if (m_game.ok) {
		Tick(p, {left + 6.0f, y}, GOOD);
		p.Text(g_fonts.regular, 14.5f, left + 20.0f, y, FG, "MLB The Show 26 for PS5, version " + m_game.version);
	} else if (!m_game.problem.empty()) {
		p.Circle({left + 5.0f, y}, 4.5f, WARN);
		p.Paragraph(g_fonts.regular, 14.5f, {left + 20.0f, y - 10.0f, width - 20.0f, 64.0f}, FG, m_game.problem);
	}
	const bool ready = m_game.ok && !Blocked() && m_task == Task::None;
	const Rect button {left + 8.0f, card.Bottom() - 86.0f, 230.0f, 54.0f};
	if (ui.Main(p, "install", button, m_gone ? "LINK AGAIN" : "INSTALL", 21.0f, ready)) {
		Install();
	}
	p.Paragraph(g_fonts.regular, 14.0f, {button.Right() + 28.0f, button.y + 7.0f, card.Right() - button.Right() - 54.0f, 60.0f}, MUTED,
	            Blocked() ? "First solve what is marked red on the right." : "Takes under 1 GB; the game's data is linked, not copied.");
	DrawChecks(p, ui, {SIDE_X, TOP, SIDE_W, BOTTOM - TOP});
}

void App::DrawProgress(const Painter& p, Ui& ui) {
	const Rect hero {EDGE, TOP, WIDTH - EDGE * 2.0f, BOTTOM - TOP};
	Hero(p, hero, ui.time);
	const float left = hero.x + 36.0f, width = 540.0f;
	p.Text(g_fonts.italic, 36.0f, left, hero.y + 130.0f, FG, m_task == Task::Update ? "Updating FastballX" : "Building the game");
	p.Paragraph(g_fonts.regular, 15.5f, {left, hero.y + 164.0f, width, 70.0f}, MUTED,
	            m_task == Task::Update ? "FastballX restarts by itself when the new version is here. Saves and settings stay."
	                                   : "From your own files, on this PC. The first start of the game then builds its shaders, which takes a few minutes "
	                                     "once; the first matches may stutter while the rest follow.",
	            22.0f);
	const float target = std::max(m_fraction, 0.0f);
	m_shown += (target - m_shown) * std::min(1.0f, ui.dt * 6.0f);
	const Rect bar {left, hero.y + 268.0f, width, 10.0f};
	p.Fill(bar, 5.0f, LINE_STRONG);
	p.Fill({bar.x, bar.y, std::max(10.0f, bar.w * std::clamp(m_shown, 0.0f, 1.0f)), bar.h}, 5.0f, ACCENT_TOP);
	Spinner(p, {left + 9.0f, bar.Bottom() + 26.0f}, 7.5f, ui.time);
	p.Text(g_fonts.strong, 15.0f, left + 28.0f, bar.Bottom() + 26.0f, FG, m_progress.empty() ? "Starting" : m_progress);
	if (ui.Button(p, "cancel", {left, bar.Bottom() + 60.0f, 120.0f, 38.0f}, "Cancel")) {
		m_worker.Cancel();
		m_failed = true;
		Say("Stopped.");
	}
}

// ---- Saves

bool App::DrawSlot(const Painter& p, Ui& ui, size_t index, const Rect& line) {
	auto&      slot = m_slots[index];
	const auto name = "slot" + std::to_string(index);
	const auto hit  = ui.Control(name.c_str(), line, false, m_task == Task::None);
	if (hit.hover || hit.focus) {
		p.Fill(line, 9.0f, hit.focus ? SURFACE : Hex(0x14233f, 150));
		if (hit.focus) {
			p.Fill({line.x, line.y + 13.0f, 3.0f, line.h - 26.0f}, 1.5f, ACCENT_TOP);
		}
	}
	const Rect box {line.x + 16.0f, line.Center().y - 11.0f, 22.0f, 22.0f};
	p.Fill(box, 6.0f, slot.chosen ? ACCENT : Hex(0x0a1528));
	p.Outline(box, 6.0f, slot.chosen ? ACCENT_TOP : LINE_STRONG);
	if (slot.chosen) {
		Tick(p, box.Center(), WHITE);
	}
	const char* tag   = slot.state == "new" ? "" : slot.state == "here" ? "In the PS5 game already" : "Older copy";
	const float right = p.Measure(g_fonts.regular, 13.0f, tag);
	p.Right(g_fonts.regular, 13.0f, line.Right() - 16.0f, line.Center().y, MUTED, tag);
	const float left = box.Right() + 16.0f, width = line.Right() - left - right - 34.0f;
	p.Text(g_fonts.strong, 15.5f, left, line.y + 19.0f, FG, p.Fit(g_fonts.strong, 15.5f, slot.title, width));
	p.Text(g_fonts.regular, 13.0f, left, line.y + 39.0f, MUTED,
	       p.Fit(g_fonts.regular, 13.0f, slot.kind + "  \xC2\xB7  " + slot.source + "  \xC2\xB7  saved " + Day(slot.time), width));
	if (hit.pressed) {
		slot.chosen = !slot.chosen;
		for (auto& other: m_slots) { // one copy of each save
			if (&other != &slot && other.id == slot.id) {
				other.chosen = false;
			}
		}
	}
	return hit.pressed;
}

void App::DrawSaves(const Painter& p, Ui& ui) {
	const Rect list {EDGE, TOP, LIST_W, BOTTOM - TOP};
	Card(p, list);
	p.Text(g_fonts.strong, 17.0f, list.x + 20.0f, list.y + 28.0f, FG, "Saves of the Switch version on this PC");
	p.Fill({list.x + 1.0f, list.y + 52.0f, list.w - 2.0f, 1.0f}, 0.0f, LINE);
	const Rect  view {list.x + 8.0f, list.y + 58.0f, list.w - 16.0f, list.h - 66.0f};
	const float row = 58.0f, whole = static_cast<float>(m_slots.size()) * row;
	if (m_slots.empty()) {
		const bool searching = m_finder.Running() || m_task == Task::Saves;
		p.Paragraph(g_fonts.regular, 15.0f, {list.x + 20.0f, view.y + 16.0f, list.w - 40.0f, 120.0f}, MUTED,
		            searching ? "Looking through Ryujinx, yuzu and its successors, and Fastball."
		                      : "None found yet. FastballX looks in Ryujinx, yuzu and its successors, and in Fastball (the Switch port). Search this "
		                        "PC, or choose the folder yourself.",
		            22.0f);
	}
	if (view.Contains(ui.mouse) && ui.wheel != 0.0f) {
		m_scroll_to -= ui.wheel * row;
	}
	m_scroll_to = std::clamp(m_scroll_to, 0.0f, std::max(0.0f, whole - view.h));
	if (std::abs(m_scroll_to - m_scroll) > 0.5f) {
		m_scroll += (m_scroll_to - m_scroll) * std::min(1.0f, ui.dt * 16.0f);
		ui.animating = true;
	}
	p.draw->PushClipRect(p.At(view.x, view.y), p.At(view.Right(), view.Bottom()), true);
	for (size_t i = 0; i < m_slots.size(); ++i) {
		const Rect line {view.x, view.y + static_cast<float>(i) * row - m_scroll, view.w, row - 2.0f};
		if ((ui.pad || ui.keys) && ui.Focused(("slot" + std::to_string(i)).c_str())) { // the focus stays in view
			m_scroll_to = std::clamp(m_scroll_to, static_cast<float>(i + 1) * row - view.h, static_cast<float>(i) * row);
		}
		if (line.Bottom() > view.y - row && line.y < view.Bottom() + row) {
			DrawSlot(p, ui, i, line);
		}
	}
	p.draw->PopClipRect();

	const Rect side {SIDE_X, TOP, SIDE_W, 262.0f};
	Card(p, side);
	const float left = side.x + 18.0f, width = side.w - 36.0f;
	p.Text(g_fonts.strong, 17.0f, left, side.y + 28.0f, FG, "Transfer to PS5");
	p.Paragraph(g_fonts.regular, 14.0f, {left, side.y + 46.0f, width, 110.0f}, MUTED,
	            "Road to the Show and Franchise saves go on where they are. FastballX converts a copy; the Switch save itself is not touched, and what the "
	            "PS5 game already has is kept unless you choose to replace it.");
	const auto chosen  = std::count_if(m_slots.begin(), m_slots.end(), [](const Slot& s) { return s.chosen; });
	const bool replace = std::any_of(m_slots.begin(), m_slots.end(), [&](const Slot& s) {
		return s.chosen && (s.state == "here" || std::any_of(m_slots.begin(), m_slots.end(), [&](const Slot& o) { return o.id == s.id && o.state == "here"; }));
	});
	const auto label = !m_installed ? std::string("Install the game first") : chosen == 0 ? std::string("Choose a save") : "Transfer " + std::to_string(chosen);
	if (ui.Main(p, "transfer", {left + 5.0f, side.Bottom() - 62.0f, width - 10.0f, 44.0f}, label, 17.0f, m_installed && chosen != 0 && m_task == Task::None)) {
		if (replace) {
			m_dialog    = Dialog::Replace;
			m_opened_at = ui.time;
		} else {
			Transfer(false);
		}
	}
	const Rect more {SIDE_X, side.Bottom() + 12.0f, SIDE_W, BOTTOM - side.Bottom() - 12.0f};
	Card(p, more);
	const bool idle = m_task == Task::None;
	float      y    = more.y + 16.0f;
	const auto next = [&] {
		const Rect r {left, y, width, 38.0f};
		y += 46.0f;
		return r;
	};
	if (ui.Button(p, "search", next(), "Search this PC", idle && !m_finder.Running())) {
		Find();
	}
	if (ui.Button(p, "folder", next(), "Choose a folder", idle)) {
		if (const auto folder = PickFolder(L"A Ryujinx, yuzu or Fastball folder, or a folder with CARR... or FRAN... saves"); !folder.empty()) {
			Run(Task::Saves, {"saves", "--from", folder});
		}
	}
	if (ui.Button(p, "backup", next(), "Back up the PS5 saves", idle && m_installed)) {
		Run(Task::Backup, {"backup"});
	}
	if (ui.Button(p, "savesfolder", next(), "Open the PS5 saves' folder", m_installed)) {
		Open(m_root / "game" / "_sd" / "savedata");
	}
}

// ---- Settings: the in-game menu's rows, in its file, and the launcher's own

namespace {

enum class Kind : uint8_t { Stepper, Switch, Slider };

struct Setting {
	const char*              heading;
	const char*              label;
	const char*              about;
	Kind                     kind;
	bool                     launcher; // in launcher.ini
	const char*              key;
	std::vector<std::string> values; // what the file holds; "" the default's
	std::vector<std::string> names;
	size_t                   fallback;
};

const std::vector<Setting>& Settings() {
	static const std::vector<Setting> SETTINGS {
	    {"Picture", "Render resolution",
	     "The size the 3D picture is drawn at. 1080p is what the port is tuned for; the higher ones need a much faster graphics card.", Kind::Stepper, true,
	     "resolution", {"", "1440", "1800", "2160"}, {"1080p", "1440p", "1800p", "4K"}, 0},
	    {nullptr, "Frame rate limit",
	     "The most frames a second the game may draw. It keeps its normal speed at any limit. A higher limit works the graphics card and the processor harder.",
	     Kind::Stepper, false, "fps_limit", {"30", "40", "50", "", "75", "90", "100", "120", "144", "165", "240", "none", "display"},
	     {"30 FPS", "40 FPS", "50 FPS", "60 FPS", "75 FPS", "90 FPS", "100 FPS", "120 FPS", "144 FPS", "165 FPS", "240 FPS", "No limit", "Display's rate"}, 3},
	    {nullptr, "Fullscreen", "Fills the whole display. In the game, F11 and Alt+Enter switch it too.", Kind::Switch, false, "fullscreen", {"", "1"},
	     {"Off", "On"}, 0},
	    {nullptr, "Performance overlay", "Shows the frame rate in a corner of the picture. F2 turns it on and off in the game.", Kind::Stepper, false,
	     "overlay", {"", "1", "2", "3"}, {"Off", "Frame rate", "Compact", "Detailed"}, 0},
	    {"Controller", "Vibration", "How strong the controller vibrates. At 0 it stays still.", Kind::Slider, false, "vibration", {}, {}, 100},
	    {nullptr, "Trigger effects", "How much a DualSense's triggers push back. Other controllers have no such triggers.", Kind::Slider, false, "triggers",
	     {}, {}, 100},
	    {nullptr, "Button icons", "Whose buttons the game shows. Automatic follows the controller you play with. The tutorial films always show a PS5 controller.",
	     Kind::Stepper, false, "button_icons", {"", "playstation", "xbox"}, {"Automatic", "PlayStation", "Xbox"}, 0},
	    {"Launcher", "Start the game straight away",
	     "FastballX.exe starts the game without this window. Hold Shift while you start it to see the window.", Kind::Switch, true, "start_now", {"", "1"},
	     {"Off", "On"}, 0},
	    {nullptr, "Look for updates", "Asks GitHub once a day whether there is a new version. Nothing about you or this PC is sent.", Kind::Switch, true,
	     "updates", {"0", ""}, {"Off", "On"}, 1},
	    {nullptr, "Nightly builds",
	     "Offers the builds made between two versions as well: the newest changes first, tested less, and now and then broken. Saves and settings stay. "
	     "Switched off, the launcher offers the way back to the newest finished version.",
	     Kind::Switch, true, "nightly", {"", "1"}, {"Off", "On"}, 0},
	};
	return SETTINGS;
}

} // namespace

void App::DrawSettings(const Painter& p, Ui& ui) {
	const auto& all  = Settings();
	const auto  file = [&](const Setting& s) -> Ini& { return s.launcher ? m_ini : m_settings; };
	const auto  get  = [&](const Setting& s) -> int {
		if (s.kind == Kind::Slider) {
			return std::clamp(file(s).GetInt(s.key, static_cast<int>(s.fallback)), 0, 100);
		}
		const auto value = std::find(s.values.begin(), s.values.end(), file(s).Get(s.key));
		return static_cast<int>(value != s.values.end() ? static_cast<size_t>(value - s.values.begin()) : s.fallback);
	};
	const auto name = [&](const Setting& s, int value) {
		return s.kind == Kind::Slider ? std::to_string(value) + " %" : s.names[static_cast<size_t>(value)];
	};
	const auto set = [&](const Setting& s, int value) {
		const int most = s.kind == Kind::Slider ? 100 : static_cast<int>(s.values.size()) - 1;
		value          = std::clamp(value, 0, most);
		if (value == get(s)) {
			return;
		}
		const auto text = s.kind == Kind::Slider ? (value == static_cast<int>(s.fallback) ? "" : std::to_string(value)) : s.values[static_cast<size_t>(value)];
		Say(file(s).Set(s.key, text) ? std::string(s.label) + ": " + name(s, value) : "The settings file could not be written.");
		if (std::string_view(s.key) == "nightly") { // what was offered before belongs to the other choice
			m_new_version.clear();
			m_ini.Set("update_asked", "");
			LookForUpdate();
		}
	};
	if (!ui.down) {
		m_dragging = -1;
	}
	const bool enabled = m_task != Task::Play; // the game writes its file when its menu closes
	float      y       = TOP - 6.0f;
	for (size_t i = 0; i < all.size(); ++i) {
		const auto& s = all[i];
		if (s.heading != nullptr) {
			p.Text(g_fonts.strong, 14.0f, EDGE, y + (i == 0 ? 15.0f : 21.0f), MUTED, s.heading);
			y += i == 0 ? 30.0f : 36.0f;
		}
		const Rect line {EDGE - 12.0f, y, LIST_W + 12.0f, 40.0f}; // ten of them and three headings end at BOTTOM
		y += line.h;
		const auto id  = std::string("set") + s.key;
		const auto hit = ui.Control(id.c_str(), line, true, enabled);
		if (hit.focus || (hit.hover && ui.clicked)) {
			m_setting = i;
		}
		const bool chosen = m_setting == i;
		if (chosen) {
			p.Fill(line, 9.0f, SURFACE);
			p.Fill({line.x, line.y + 11.0f, 3.0f, line.h - 22.0f}, 1.5f, ACCENT_TOP);
		} else if (hit.hover) {
			p.Fill(line, 9.0f, Hex(0x14233f, 120));
		}
		const int   value = get(s);
		const float label = p.Text(g_fonts.regular, 15.5f, EDGE + 2.0f, line.Center().y, enabled ? FG : DISABLED, s.label);
		if (value != static_cast<int>(s.fallback)) {
			p.Circle({EDGE + 14.0f + label, line.Center().y + 1.0f}, 3.5f, ACCENT_TOP);
		}
		const float right = line.Right() - 12.0f, middle = line.Center().y;
		if (s.kind == Kind::Switch) {
			const Rect r {right - 48.0f, middle - 13.0f, 48.0f, 26.0f};
			auto&      knob = m_knobs[i];
			const auto goal = static_cast<float>(value);
			knob += (goal - knob) * std::min(1.0f, ui.dt * 18.0f);
			ui.animating |= std::abs(goal - knob) > 0.01f;
			p.Fill(r, 13.0f, value != 0 ? ACCENT : LINE_STRONG);
			p.Circle({r.x + 13.0f + (r.w - 26.0f) * knob, middle}, 10.0f, WHITE);
			if (hit.step != 0 || (hit.pressed && (hit.focus || r.Grow(4.0f).Contains(ui.mouse)))) {
				set(s, hit.step != 0 ? (hit.step > 0 ? 1 : 0) : 1 - value);
			}
		} else if (s.kind == Kind::Slider) {
			const Rect  r {right - 236.0f, middle - 12.0f, 178.0f, 24.0f};
			const float x = r.x + 9.0f + (r.w - 18.0f) * static_cast<float>(value) / 100.0f;
			p.Fill({r.x, middle - 2.5f, r.w, 5.0f}, 2.5f, LINE_STRONG);
			p.Fill({r.x, middle - 2.5f, x - r.x, 5.0f}, 2.5f, ACCENT_TOP);
			p.Circle({x, middle}, 9.0f, FG);
			p.Right(g_fonts.strong, 15.0f, right, middle, FG, name(s, value));
			if (hit.hover && ui.clicked && r.Contains(ui.mouse)) {
				m_dragging = static_cast<int>(i);
			}
			if (m_dragging == static_cast<int>(i)) {
				set(s, static_cast<int>(std::lround(std::clamp((ui.mouse.x - r.x - 9.0f) / (r.w - 18.0f), 0.0f, 1.0f) * 100.0f)));
			} else if (hit.step != 0) {
				set(s, hit.step > 0 ? (value / 5 + 1) * 5 : (value - 1) / 5 * 5);
			}
		} else {
			const Rect r {right - 236.0f, middle - 17.0f, 236.0f, 34.0f}, before {r.x, r.y, 34.0f, r.h}, after {r.Right() - 34.0f, r.y, 34.0f, r.h};
			const int  count = static_cast<int>(s.values.size());
			p.Fill(r, 7.0f, chosen ? Hex(0x0a1528) : SURFACE);
			for (const auto& [part, on, direction]: {std::tuple {before, value > 0, -1.0f}, std::tuple {after, value < count - 1, 1.0f}}) {
				const bool over = on && enabled && hit.hover && part.Contains(ui.mouse);
				if (over) {
					p.Fill(part, 7.0f, HOVER);
				}
				Chevron(p, part.Center(), direction, !on ? DISABLED : over ? FG : MUTED);
				if (over && ui.clicked) {
					set(s, value + static_cast<int>(direction));
				}
			}
			p.Centered(g_fonts.strong, 15.0f, {r.Center().x, middle - 3.5f}, FG, name(s, value));
			const float gap = 3.0f, wide = std::min(12.0f, (r.w - 68.0f - gap * static_cast<float>(count - 1)) / static_cast<float>(count));
			float       x = r.Center().x - (wide * static_cast<float>(count) + gap * static_cast<float>(count - 1)) * 0.5f;
			for (int k = 0; k < count; ++k, x += wide + gap) {
				p.Fill({x, r.Bottom() - 8.0f, wide, 3.0f}, 1.5f, k == value ? ACCENT_TOP : LINE_STRONG);
			}
			if (hit.step != 0) {
				set(s, value + hit.step);
			} else if (hit.focus && hit.pressed) {
				set(s, (value + 1) % count);
			}
		}
	}

	const auto& s = all[m_setting];
	const Rect  card {SIDE_X, TOP, SIDE_W, 250.0f};
	Card(p, card);
	const float left = card.x + 18.0f;
	p.Text(g_fonts.strong, 17.0f, left, card.y + 28.0f, FG, s.label);
	p.Paragraph(g_fonts.regular, 14.0f, {left, card.y + 46.0f, card.w - 36.0f, card.h - 100.0f}, MUTED, s.about);
	if (get(s) == static_cast<int>(s.fallback)) {
		p.Text(g_fonts.regular, 14.0f, left, card.Bottom() - 28.0f, MUTED, "Default");
		p.Right(g_fonts.strong, 14.0f, card.Right() - 18.0f, card.Bottom() - 28.0f, FG, name(s, get(s)));
	} else {
		const auto label = "Back to " + name(s, static_cast<int>(s.fallback));
		if (ui.Button(p, "default", {left, card.Bottom() - 46.0f, p.Measure(g_fonts.strong, 14.5f, label) + 28.0f, 34.0f}, label, enabled)) {
			set(s, static_cast<int>(s.fallback));
		}
	}
	const Rect note {SIDE_X, card.Bottom() + 12.0f, SIDE_W, 128.0f};
	Card(p, note);
	p.Text(g_fonts.strong, 14.0f, left, note.y + 24.0f, FG, "While you play");
	p.Paragraph(g_fonts.regular, 14.0f, {left, note.y + 38.0f, note.w - 36.0f, 80.0f}, MUTED,
	            enabled ? "F1, or both sticks pressed (L3 + R3), opens the same settings in the game, and its volume."
	                    : "The game is running: change its settings there, with F1 or both sticks pressed (L3 + R3).");
}

// ---- Tools

void App::DrawTools(const Painter& p, Ui& ui) {
	const Rect list {EDGE, TOP, LIST_W, BOTTOM - TOP};
	Card(p, list);
	const bool idle = m_task == Task::None;
	float      y    = list.y + 8.0f;
	const auto row  = [&](const char* id, const char* title, const std::string& about, const char* button, bool enabled, const std::function<void()>& run) {
		const Rect line {list.x + 20.0f, y, list.w - 40.0f, 60.0f};
		y += 60.0f;
		p.Text(g_fonts.strong, 15.5f, line.x, line.y + 20.0f, FG, title);
		p.Text(g_fonts.regular, 13.0f, line.x, line.y + 41.0f, MUTED, p.Fit(g_fonts.regular, 13.0f, about, line.w - 160.0f));
		if (y < list.Bottom() - 10.0f) {
			p.Fill({line.x, y - 0.5f, line.w, 1.0f}, 0.0f, LINE);
		}
		if (ui.Button(p, id, {line.Right() - 140.0f, line.Center().y - 18.0f, 140.0f, 36.0f}, button, enabled)) {
			run();
		}
	};
	if (m_new_version.empty()) {
		row("check", "Updates", "This is version " + m_release.substr(0, m_release.find('+')) + ".", "Look now", idle, [&] { Run(Task::CheckUpdate, UpdateCommand("check-update")); });
	} else {
		row("check", "Updates", Offer() + ". Saves and settings stay.", m_way_back ? "Go back" : "Update", idle, [&] {
			m_tab = 0;
			Update();
		});
	}
	row("repair", "Repair the game", "Builds it again from your copy, in about a minute.", "Repair", idle && m_installed && !Blocked(), [&] { Install(); });
	row("move", "Game folder", m_game.path.empty() ? "Not chosen yet" : m_game.path, "Change", idle, [&] {
		if (const auto folder = PickFolder(L"The folder with eboot.bin of MLB The Show 26 for PS5"); !folder.empty()) {
			m_gone = m_installed; // the setup screen shows the folder and links it
			m_tab  = 0;
			Run(Task::Look, {"look", folder});
		}
	});
	row("shortcut", "Desktop shortcut", "Starts FastballX from the desktop.", "Create", idle, [&] { Run(Task::Shortcut, {"shortcut"}); });
	row("report", "Problem report", "The logs and facts about this PC in one zip, without your name. Nothing is sent.", "Create", idle, [&] { Run(Task::Report, {"report"}); });
	row("logs", "Logs", "What the game wrote in its last two runs.", "Open", m_installed, [&] { Open(m_root / "game" / "logs"); });
	row("cache", "Shader cache", "Clear it when the picture looks wrong after a driver change.", "Clear", idle && m_installed, [&] { Run(Task::ClearCache, {"clear-cache"}); });
	row("remove", "Remove the built game", "Before you delete FastballX's folder. Saves and your copy stay.", "Remove", idle && m_installed, [&] {
		m_dialog    = Dialog::Remove;
		m_opened_at = ui.time;
	});
	DrawChecks(p, ui, {SIDE_X, TOP, SIDE_W, BOTTOM - TOP});
}

// ---- dialogs

void App::DrawDialog(const Painter& p, Ui& ui) {
	ui.Layer(1);
	const float age  = std::clamp((ui.time - m_opened_at) / 0.16f, 0.0f, 1.0f);
	const float ease = 1.0f - std::pow(1.0f - age, 3.0f);
	ui.animating |= age < 1.0f;
	Painter shade = p;
	shade.alpha *= ease;
	shade.Fill({-2000.0f, -2000.0f, 6000.0f, 6000.0f}, 0.0f, IM_COL32(3, 7, 15, 165));
	Painter d = shade;
	d.origin.y += (1.0f - ease) * 14.0f * p.scale;

	const bool  offer = m_dialog == Dialog::Offer;
	const auto  shown = std::min<size_t>(m_slots.size(), 4);
	std::string title = m_title, text = m_text, yes = "OK", no;
	if (offer) {
		title = "Bring your Switch saves along?";
		text  = "FastballX found saves of the Switch version. It can convert a copy for the PS5 version; the originals are not touched.";
		yes   = "Transfer";
		no    = "Not now";
	} else if (m_dialog == Dialog::Replace) {
		title = "Replace the PS5 saves?";
		text  = "The PS5 game already has at least one of the chosen saves. Its own is moved to the backups folder, and the Switch one takes its place.";
		yes   = "Replace";
		no    = "Cancel";
	} else if (m_dialog == Dialog::Remove) {
		title = "Remove the built game?";
		text  = "This takes away what FastballX built and linked. Your copy of the game, your saves and your settings stay. Installing again takes about a minute.";
		yes   = "Remove";
		no    = "Cancel";
	} else if (!m_link.empty()) {
		no = "Get it";
	}
	const float width = offer ? 620.0f : 520.0f;
	const float words = p.Paragraph(g_fonts.regular, 15.0f, {0.0f, 0.0f, width - 64.0f, 1000.0f}, 0, text, 22.0f) + 11.0f;
	const float slots = offer ? static_cast<float>(shown) * 58.0f + 12.0f : 0.0f;
	const float height = 86.0f + words + slots + 84.0f;
	const Rect  panel {(WIDTH - width) * 0.5f, (HEIGHT - height) * 0.5f, width, height};
	for (int i = 6; i > 0; --i) {
		d.Fill(panel.Grow(static_cast<float>(i) * 4.0f), 12.0f + static_cast<float>(i) * 4.0f, IM_COL32(0, 0, 0, 16));
	}
	d.Fill(panel, 12.0f, BG);
	d.Outline(panel, 12.0f, LINE_STRONG);
	d.Text(g_fonts.italic, 24.0f, panel.x + 32.0f, panel.y + 44.0f, FG, title);
	d.Paragraph(g_fonts.regular, 15.0f, {panel.x + 32.0f, panel.y + 72.0f, width - 64.0f, words + 30.0f}, MUTED, text, 22.0f);
	bool any = !offer;
	for (size_t i = 0; offer && i < shown; ++i) {
		DrawSlot(d, ui, i, {panel.x + 16.0f, panel.y + 84.0f + words + static_cast<float>(i) * 58.0f, width - 32.0f, 56.0f});
	}
	for (const auto& slot: m_slots) {
		any |= offer && slot.chosen;
	}
	const float y     = panel.Bottom() - 64.0f;
	const Rect  main {panel.Right() - 32.0f - 150.0f, y, 144.0f, 42.0f};
	bool        close = ui.Pressed({ImGuiKey_Escape, ImGuiKey_GamepadFaceRight});
	const bool  go    = ui.Main(d, "yes", main, yes, 17.0f, any);
	if (!no.empty() && ui.Button(d, "no", {main.x - 142.0f, y, 122.0f, 42.0f}, no)) {
		if (m_dialog == Dialog::Message) {
			ShellExecuteW(m_window, L"open", Widen(m_link).c_str(), nullptr, nullptr, SW_SHOWNORMAL);
		}
		close = true;
	}
	if (age < 1.0f && !ui.Focused("yes") && !ui.Focused("no")) {
		ui.Focus("yes");
	}
	if (go) {
		const auto which = std::exchange(m_dialog, Dialog::None);
		if (which == Dialog::Offer) {
			Transfer(false);
		} else if (which == Dialog::Replace) {
			Transfer(true);
		} else if (which == Dialog::Remove) {
			Run(Task::Remove, {"remove"});
		}
	} else if (close) {
		if (offer) {
			Say("They stay in the Saves tab, for whenever you want them.");
		}
		m_dialog = Dialog::None;
	}
}

// ---- pictures

bool App::Sample(int n) {
	m_known     = true;
	m_installed = n != 0 && n != 1;
	m_release   = "0.1.0";
	m_game      = {"D:\\Games\\PPSA30630-app", "01.018.000", "", true};
	m_saves_here = 2;
	m_checks     = {{"Windows", "ok", "Windows 11, build 26200", ""}, {"Processor", "ok", "AVX2, 12 threads", ""},
	                {"Graphics card", "ok", "NVIDIA GeForce RTX 3060 Ti, 8 GB", ""}, {"Memory", "ok", "32 GB", ""},
	                {"Visual C++ runtime", "ok", "Installed", ""}, {"Free space", "ok", "120 GB free; the game files are not copied", ""}};
	m_slots      = {{"CARR0000000000000001", "Road to the Show", "Ryujinx", "a", "Sam Fielder, Cubs SS, July 27, 2028", "new", 1793000000, 4359304, true},
	                {"FRAN0000000000000002", "Franchise", "Fastball", "b", "Rays, March 25, 2026", "new", 1792000000, 1875315, true},
	                {"CARR0000000000000001", "Road to the Show", "yuzu", "c", "Sam Fielder, Cubs SS, April 2, 2027", "older", 1785000000, 4059304, false}};
	m_dialog     = Dialog::None;
	m_task       = Task::None;
	m_opened_at  = -10.0f;
	m_status.clear();
	switch (n) {
		case 0: m_tab = 0; return true;
		case 1:
			m_tab      = 0;
			m_task     = Task::Install;
			m_progress = "Building the game for Windows";
			m_fraction = m_shown = 0.62f;
			return true;
		case 2: m_tab = 0; return true;
		case 3: m_tab = 1; return true;
		case 4: m_tab = 2; return true;
		case 5: m_tab = 3; return true;
		case 6:
			m_tab    = 0;
			m_dialog = Dialog::Offer;
			return true;
		case 7:
			m_tab = 0;
			Tell("The game stopped", "The graphics driver stopped answering. Update it, and take any overclock of the graphics card away.");
			m_opened_at = -10.0f;
			return true;
		default: return false;
	}
}
