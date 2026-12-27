// Buttons, rows and the focus that arrow keys and a controller move between them. Immediate mode: every frame each
// control names itself and its place, and learns whether it was used.
#pragma once

#include "paint.h"

#include <cstdint>
#include <initializer_list>
#include <vector>

struct Hit {
	bool hover   = false;
	bool focus   = false; // to be drawn as focused (keyboard or controller in use)
	bool pressed = false;
	int  step    = 0; // left or right on a control that takes them
};

class Ui {
public:
	ImVec2 mouse {};
	bool   clicked = false, down = false, pad = false, keys = false;
	float  wheel = 0.0f, dt = 0.0f, time = 0.0f;
	bool   animating = false; // something moves: draw the next frame at once

	void Begin(const Painter& painter) {
		const auto& io = ImGui::GetIO();
		mouse          = {(io.MousePos.x - painter.origin.x) / painter.scale, (io.MousePos.y - painter.origin.y) / painter.scale};
		clicked        = ImGui::IsMouseClicked(ImGuiMouseButton_Left);
		down           = ImGui::IsMouseDown(ImGuiMouseButton_Left);
		wheel          = io.MouseWheel;
		dt             = std::min(io.DeltaTime, 0.05f);
		time           = static_cast<float>(ImGui::GetTime());
		animating      = false;
		m_top          = m_next_top;
		m_next_top     = 0;
		m_layer        = 0;
		m_step         = 0;
		if (clicked || io.MouseDelta.x != 0.0f || io.MouseDelta.y != 0.0f) {
			pad = keys = false;
		}
		if (Pressed({ImGuiKey_UpArrow, ImGuiKey_GamepadDpadUp, ImGuiKey_GamepadLStickUp}, true)) {
			Move(0, -1);
		}
		if (Pressed({ImGuiKey_DownArrow, ImGuiKey_GamepadDpadDown, ImGuiKey_GamepadLStickDown}, true)) {
			Move(0, 1);
		}
		if (Pressed({ImGuiKey_LeftArrow, ImGuiKey_GamepadDpadLeft, ImGuiKey_GamepadLStickLeft}, true)) {
			Move(-1, 0);
		}
		if (Pressed({ImGuiKey_RightArrow, ImGuiKey_GamepadDpadRight, ImGuiKey_GamepadLStickRight}, true)) {
			Move(1, 0);
		}
		m_activate = Pressed({ImGuiKey_Enter, ImGuiKey_KeypadEnter, ImGuiKey_Space, ImGuiKey_GamepadFaceDown});
		m_items.clear();
	}

	// Keys and buttons; notes which of the two the player uses.
	bool Pressed(std::initializer_list<ImGuiKey> which, bool repeat = false) {
		bool any = false;
		for (const auto key: which) {
			if (ImGui::IsKeyPressed(key, repeat)) {
				any  = true;
				pad  = key >= ImGuiKey_GamepadStart && key <= ImGuiKey_GamepadRStickDown;
				keys = !pad;
			}
		}
		return any;
	}

	// Controls after this belong to a dialog; those of lower layers stop answering while it is open.
	void Layer(int layer) {
		m_layer    = layer;
		m_next_top = std::max(m_next_top, layer);
		if (layer > m_top) {
			m_top = layer;
		}
	}

	Hit Control(const char* name, const Rect& r, bool sides = false, bool enabled = true) {
		const auto id = Hash(name);
		if (m_layer < m_top || !enabled) {
			return {};
		}
		m_items.push_back({id, r, sides});
		Hit hit;
		hit.hover        = !(pad || keys) && r.Contains(mouse);
		const bool chosen = m_focus == id;
		hit.focus        = chosen && (pad || keys);
		hit.pressed      = (hit.hover && clicked) || (hit.focus && m_activate);
		hit.step         = hit.focus && sides ? m_step : 0;
		if (hit.hover && clicked) {
			m_focus = id;
		}
		return hit;
	}
	void Focus(const char* name) { m_focus = Hash(name); }
	// The control used last: a row shows it as chosen with the mouse too.
	[[nodiscard]] bool Focused(const char* name) const { return m_focus == Hash(name); }

	bool Button(const Painter& p, const char* name, const Rect& r, std::string_view label, bool enabled = true) {
		const auto hit = Control(name, r, false, enabled);
		p.Fill(r, 7.0f, hit.hover || hit.focus ? HOVER : SURFACE);
		if (hit.focus) {
			p.Outline(r.Grow(2.0f), 9.0f, ACCENT_TOP, 1.8f);
		}
		p.Centered(g_fonts.strong, 14.5f, r.Center(), enabled ? FG : DISABLED, label);
		return hit.pressed;
	}
	// The one thing to do on a screen.
	bool Main(const Painter& p, const char* name, const Rect& r, std::string_view label, float size = 17.0f, bool enabled = true) {
		const auto hit = Control(name, r, false, enabled);
		if (enabled) {
			Slab(p, r, r.h * 0.13f, 6.0f, hit.hover || hit.focus ? 0.14f : 0.0f);
		} else {
			p.Fill(r, 7.0f, SURFACE);
		}
		if (hit.focus) {
			p.Outline(r.Grow(6.0f), 10.0f, FG, 1.6f);
		}
		p.Centered(g_fonts.italic, size, r.Center(), enabled ? WHITE : DISABLED, label);
		return hit.pressed;
	}

private:
	struct Item {
		ImGuiID id;
		Rect    r;
		bool    sides;
	};

	void Move(int dx, int dy) {
		const Item* from = nullptr;
		for (const auto& item: m_items) { // the frame before this one
			if (item.id == m_focus) {
				from = &item;
			}
		}
		if (from == nullptr) {
			if (!m_items.empty()) {
				m_focus = m_items.front().id;
			}
			return;
		}
		if (dx != 0 && from->sides) {
			m_step = dx;
			return;
		}
		const auto  gap  = [](float a0, float a1, float b0, float b1) { return std::max({0.0f, b0 - a1, a0 - b1}); };
		const Item* best = nullptr;
		float       best_score = std::numeric_limits<float>::max();
		for (const auto& item: m_items) {
			const ImVec2 a = from->r.Center(), b = item.r.Center();
			const float  ahead = dx != 0 ? (b.x - a.x) * static_cast<float>(dx) : (b.y - a.y) * static_cast<float>(dy);
			if (&item == from || ahead < 4.0f) {
				continue;
			}
			const float aside = dx != 0 ? gap(from->r.y, from->r.Bottom(), item.r.y, item.r.Bottom())
			                            : gap(from->r.x, from->r.Right(), item.r.x, item.r.Right());
			const float score = ahead + aside * 3.0f;
			if (score < best_score) {
				best_score = score;
				best       = &item;
			}
		}
		if (best != nullptr) {
			m_focus = best->id;
		}
	}

	static ImGuiID Hash(const char* name) { // FNV-1a
		ImGuiID hash = 2166136261u;
		for (; *name != '\0'; ++name) {
			hash = (hash ^ static_cast<unsigned char>(*name)) * 16777619u;
		}
		return hash;
	}

	std::vector<Item> m_items;
	ImGuiID           m_focus    = 0;
	int               m_layer    = 0, m_top = 0, m_next_top = 0, m_step = 0;
	bool              m_activate = false;
};
