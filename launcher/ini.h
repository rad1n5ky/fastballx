// KEY=VALUE files: launcher.ini and the game's settings.ini (Kyty's common/hostSettings.cpp reads and writes the same
// format). Keys this program does not know are kept.
#pragma once

#include <windows.h>

#include <filesystem>
#include <fstream>
#include <map>
#include <string>

class Ini {
public:
	Ini(std::filesystem::path path, std::string comment): m_path(std::move(path)), m_comment(std::move(comment)) { Load(); }

	void Load() {
		m_values.clear();
		std::ifstream file(m_path);
		for (std::string line; std::getline(file, line);) {
			const auto equals = line.find('=');
			const auto end    = line.find_last_not_of(" \t\r");
			if (!line.empty() && line[0] != '#' && equals != std::string::npos && end != std::string::npos && end > equals) {
				m_values.insert_or_assign(line.substr(0, equals), line.substr(equals + 1, end - equals));
			}
		}
	}
	[[nodiscard]] std::string Get(const std::string& key, const std::string& fallback = {}) const {
		const auto found = m_values.find(key);
		return found != m_values.end() ? found->second : fallback;
	}
	[[nodiscard]] int GetInt(const std::string& key, int fallback) const {
		const auto text = Get(key);
		try {
			return text.empty() ? fallback : std::stoi(text);
		} catch (const std::exception&) {
			return fallback;
		}
	}
	// An empty value removes the key (its default). Written at once; false when the file could not be.
	bool Set(const std::string& key, const std::string& value) {
		if (Get(key) == value) {
			return true;
		}
		if (value.empty()) {
			m_values.erase(key);
		} else {
			m_values.insert_or_assign(key, value);
		}
		std::error_code error;
		std::filesystem::create_directories(m_path.parent_path(), error);
		auto temporary = m_path;
		temporary += L".new";
		{
			std::ofstream file(temporary, std::ios::trunc);
			file << "# " << m_comment << '\n';
			for (const auto& [name, text]: m_values) {
				file << name << '=' << text << '\n';
			}
			file.flush();
			if (!file) {
				return false;
			}
		}
		return MoveFileExW(temporary.c_str(), m_path.c_str(), MOVEFILE_REPLACE_EXISTING) != 0;
	}

private:
	std::filesystem::path              m_path;
	std::string                        m_comment;
	std::map<std::string, std::string> m_values;
};
