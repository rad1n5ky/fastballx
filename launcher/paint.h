// The look of the in-game settings menu (Kyty patch 0089, presentation/settingsMenu.cpp), for the launcher: the same
// colours, fonts, leaning tab, baseball, rows, switches and key hints. Everything is drawn with Dear ImGui's draw list in
// design units, which Painter scales to the window.
#pragma once

#include "imgui.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <span>
#include <string>
#include <string_view>

constexpr ImU32 Hex(uint32_t rgb, uint32_t alpha = 255) {
	return IM_COL32((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255, alpha);
}

constexpr ImU32 BG          = Hex(0x070f1e);
constexpr ImU32 PANEL       = Hex(0x0d1830);
constexpr ImU32 SURFACE     = Hex(0x14233f);
constexpr ImU32 HOVER       = Hex(0x1d3156);
constexpr ImU32 LINE        = Hex(0x1d2f50);
constexpr ImU32 LINE_STRONG = Hex(0x35507f);
constexpr ImU32 FG          = Hex(0xf5f8fd);
constexpr ImU32 MUTED       = Hex(0x9fb2d0);
constexpr ImU32 DISABLED    = Hex(0x3b4d6e);
constexpr ImU32 ACCENT      = Hex(0xd9213c);
constexpr ImU32 ACCENT_TOP  = Hex(0xf0455c);
constexpr ImU32 WARN        = Hex(0xffbf47);
constexpr ImU32 GOOD        = Hex(0x3fd68f);
constexpr ImU32 WHITE       = IM_COL32_WHITE;

struct Rect {
	float x = 0, y = 0, w = 0, h = 0;

	[[nodiscard]] float  Right() const { return x + w; }
	[[nodiscard]] float  Bottom() const { return y + h; }
	[[nodiscard]] ImVec2 Center() const { return {x + w * 0.5f, y + h * 0.5f}; }
	[[nodiscard]] bool   Contains(ImVec2 p) const { return p.x >= x && p.x < Right() && p.y >= y && p.y < Bottom(); }
	[[nodiscard]] Rect   Grow(float by) const { return {x - by, y - by, w + by * 2.0f, h + by * 2.0f}; }
};

struct Fonts {
	ImFont* regular = nullptr;
	ImFont* strong  = nullptr;
	ImFont* italic  = nullptr;
};
inline Fonts g_fonts;

struct Painter {
	ImDrawList* draw;
	ImVec2      origin;
	float       scale;
	float       alpha = 1.0f;

	[[nodiscard]] ImVec2 At(float x, float y) const { return {origin.x + x * scale, origin.y + y * scale}; }
	[[nodiscard]] ImU32  Fade(ImU32 color) const {
		const auto a = static_cast<float>((color >> IM_COL32_A_SHIFT) & 255) * alpha;
		return (color & ~IM_COL32_A_MASK) | (static_cast<ImU32>(a) << IM_COL32_A_SHIFT);
	}

	void Fill(const Rect& r, float radius, ImU32 color, ImDrawFlags corners = 0) const {
		draw->AddRectFilled(At(r.x, r.y), At(r.Right(), r.Bottom()), Fade(color), radius * scale, corners);
	}
	void Outline(const Rect& r, float radius, ImU32 color, float thickness = 1.0f) const {
		draw->AddRect(At(r.x, r.y), At(r.Right(), r.Bottom()), Fade(color), radius * scale, 0, std::max(1.0f, thickness * scale));
	}
	void Circle(ImVec2 c, float radius, ImU32 color) const { draw->AddCircleFilled(At(c.x, c.y), radius * scale, Fade(color)); }
	void Line(std::span<const ImVec2> points, ImU32 color, float thickness) const {
		for (const auto& p: points) {
			draw->PathLineTo(At(p.x, p.y));
		}
		draw->PathStroke(Fade(color), 0, thickness * scale);
	}

	// Sizes are em sizes; ImGui's are line heights, a third more with these fonts.
	static constexpr float LINE_HEIGHT = 1.33f;

	[[nodiscard]] float Measure(ImFont* font, float size, std::string_view text) const {
		return font->CalcTextSizeA(size * LINE_HEIGHT * scale, std::numeric_limits<float>::max(), 0.0f, text.data(),
		                           text.data() + text.size()).x / scale;
	}
	// `y` is the middle of the line; the width.
	float Text(ImFont* font, float size, float x, float y, ImU32 color, std::string_view text) const {
		const auto at = At(x, y - size * LINE_HEIGHT * 0.5f);
		draw->AddText(font, size * LINE_HEIGHT * scale, {std::round(at.x), std::round(at.y)}, Fade(color), text.data(),
		              text.data() + text.size());
		return Measure(font, size, text);
	}
	void Right(ImFont* font, float size, float right, float y, ImU32 color, std::string_view text) const {
		Text(font, size, right - Measure(font, size, text), y, color, text);
	}
	void Centered(ImFont* font, float size, ImVec2 c, ImU32 color, std::string_view text) const {
		Text(font, size, c.x - Measure(font, size, text) * 0.5f, c.y, color, text);
	}
	// The text, its end (or its middle: paths) replaced by an ellipsis when it is wider than `width`.
	[[nodiscard]] std::string Fit(ImFont* font, float size, std::string text, float width, bool middle = false) const {
		if (Measure(font, size, text) <= width) {
			return text;
		}
		const auto whole = [&](size_t at) { // never inside a UTF-8 character
			while (at < text.size() && (static_cast<unsigned char>(text[at]) & 0xC0) == 0x80) {
				++at;
			}
			return at;
		};
		for (size_t keep = text.size(); keep-- > 1;) {
			const size_t front = whole(middle ? keep / 3 : keep), back = middle ? whole(text.size() - (keep - keep / 3)) : text.size();
			auto         shorter = text.substr(0, front) + "\xE2\x80\xA6" + text.substr(back);
			if (Measure(font, size, shorter) <= width) {
				return shorter;
			}
		}
		return "\xE2\x80\xA6";
	}
	// Word-wrapped; the y after the last line. Draws nothing with a transparent colour (to measure).
	float Paragraph(ImFont* font, float size, const Rect& r, ImU32 color, std::string_view text, float leading = 20.0f) const {
		float y = r.y + leading * 0.5f;
		for (size_t start = 0; start < text.size() && y < r.Bottom();) {
			size_t end = start;
			for (size_t next = start; next != std::string_view::npos && next < text.size();) {
				next            = text.find(' ', next + 1);
				const auto stop = std::min(next, text.size());
				if (end != start && Measure(font, size, text.substr(start, stop - start)) > r.w) {
					break;
				}
				end = stop;
			}
			if ((color & IM_COL32_A_MASK) != 0) {
				Text(font, size, r.x, y, color, text.substr(start, end - start));
			}
			start = std::min(text.find_first_not_of(' ', end), text.size());
			y += leading;
		}
		return y - leading * 0.5f;
	}
};

// A leaning slab with rounded corners, lighter at its top: the mark of the chosen tab and of the main button.
inline void Slab(const Painter& p, const Rect& r, float lean = 5.0f, float round = 5.0f, float light = 0.0f) {
	const std::array<ImVec2, 4> corner {ImVec2 {r.x + lean, r.y}, ImVec2 {r.Right() + lean, r.y},
	                                    ImVec2 {r.Right() - lean, r.Bottom()}, ImVec2 {r.x - lean, r.Bottom()}};
	const int first = p.draw->VtxBuffer.Size;
	for (size_t i = 0; i < corner.size(); ++i) {
		const auto toward = [&](const ImVec2& other) {
			const ImVec2 d {other.x - corner[i].x, other.y - corner[i].y};
			const float  length = std::hypot(d.x, d.y);
			return p.At(corner[i].x + d.x / length * round, corner[i].y + d.y / length * round);
		};
		p.draw->PathLineTo(toward(corner[(i + 3) % 4]));
		p.draw->PathBezierQuadraticCurveTo(p.At(corner[i].x, corner[i].y), toward(corner[(i + 1) % 4]), 6);
	}
	p.draw->PathFillConvex(IM_COL32_WHITE);
	// The vertices keep their alpha (the soft edge) and get the colour of their height.
	for (auto& vertex: std::span(p.draw->VtxBuffer.Data + first, static_cast<size_t>(p.draw->VtxBuffer.Size - first))) {
		const float t   = std::clamp((vertex.pos.y - p.At(0, r.y).y) / (r.h * p.scale), 0.0f, 1.0f);
		const auto  mix = [&](int shift) {
			const auto a = static_cast<float>((ACCENT_TOP >> shift) & 255), b = static_cast<float>((ACCENT >> shift) & 255);
			const auto c = a + (b - a) * t;
			return static_cast<ImU32>(c + (255.0f - c) * light) << shift;
		};
		const auto soft = static_cast<float>((vertex.col >> IM_COL32_A_SHIFT) & 255) * p.alpha;
		vertex.col      = mix(IM_COL32_R_SHIFT) | mix(IM_COL32_G_SHIFT) | mix(IM_COL32_B_SHIFT) |
		             (static_cast<ImU32>(soft) << IM_COL32_A_SHIFT);
	}
}

// The logo: a small baseball.
inline void Baseball(const Painter& p, ImVec2 c, float radius) {
	p.Circle(c, radius, FG);
	for (const float middle: {0.0f, 3.14159265f}) {
		const ImVec2    seam {c.x - std::cos(middle) * radius * 1.42f, c.y};
		constexpr float SWEEP = 0.70f;
		p.draw->PathArcTo(p.At(seam.x, seam.y), radius * p.scale, middle - SWEEP, middle + SWEEP, 16);
		p.draw->PathStroke(p.Fade(ACCENT), 0, 1.1f * p.scale);
		for (int i = -2; i <= 2; ++i) {
			const float      angle = middle + static_cast<float>(i) * SWEEP * 0.36f;
			const ImVec2     on {std::cos(angle), std::sin(angle)};
			const std::array stitch {ImVec2 {seam.x + on.x * radius * 0.84f, seam.y + on.y * radius * 0.84f},
			                         ImVec2 {seam.x + on.x * radius * 1.16f, seam.y + on.y * radius * 1.16f}};
			p.Line(stitch, ACCENT, 1.1f);
		}
	}
}

// A large baseball lit from its upper left, with laced seams.
inline void BigBaseball(const Painter& p, ImVec2 c, float radius, float turn) {
	const auto mix = [](ImU32 a, ImU32 b, float t) {
		const auto part = [&](int shift) {
			const auto x = static_cast<float>((a >> shift) & 255), y = static_cast<float>((b >> shift) & 255);
			return static_cast<ImU32>(x + (y - x) * t) << shift;
		};
		return part(IM_COL32_R_SHIFT) | part(IM_COL32_G_SHIFT) | part(IM_COL32_B_SHIFT) | IM_COL32_A_MASK;
	};
	// Discs that shrink towards the light, each a little brighter
	constexpr int DISCS = 48;
	for (int i = 0; i < DISCS; ++i) {
		const float t     = static_cast<float>(i) / static_cast<float>(DISCS - 1);
		const float shift = radius * 0.30f * t;
		const float light = std::pow(t, 0.55f);
		p.draw->AddCircleFilled(p.At(c.x - shift, c.y - shift), radius * (1.0f - 0.58f * t) * p.scale,
		                        p.Fade(mix(Hex(0x8fa3c4), Hex(0xfafcff), light)), 128);
	}
	for (const float middle: {turn, turn + 3.14159265f}) {
		const ImVec2    seam {c.x - std::cos(middle) * radius * 1.42f, c.y - std::sin(middle) * radius * 1.42f};
		constexpr float SWEEP = 0.765f; // where the seam meets the ball's edge
		const auto      at    = [&](float angle, float out) {
			return ImVec2 {seam.x + std::cos(angle) * radius * out, seam.y + std::sin(angle) * radius * out};
		};
		p.draw->PathArcTo(p.At(seam.x, seam.y), radius * p.scale, middle - SWEEP, middle + SWEEP, 48);
		p.draw->PathStroke(p.Fade(Hex(0x7f92b4, 150)), 0, 1.6f * p.scale);
		constexpr int STITCHES = 11;
		for (int i = -STITCHES; i <= STITCHES; ++i) { // a V across the seam
			const float      angle = middle + static_cast<float>(i) * 0.060f;
			const std::array lace {at(angle - 0.022f, 0.925f), at(angle + 0.018f, 0.995f), at(angle + 0.018f, 1.005f), at(angle - 0.022f, 1.075f)};
			p.Line(lace, ACCENT, radius * 0.021f);
		}
	}
}

inline void Chevron(const Painter& p, ImVec2 c, float direction, ImU32 color) {
	const std::array points {ImVec2 {c.x - 2.0f * direction, c.y - 5.0f}, ImVec2 {c.x + 3.0f * direction, c.y},
	                         ImVec2 {c.x - 2.0f * direction, c.y + 5.0f}};
	p.Line(points, color, 2.0f);
}

inline void Tick(const Painter& p, ImVec2 c, ImU32 color, float size = 1.0f) {
	const std::array points {ImVec2 {c.x - 4.5f * size, c.y + 0.2f * size}, ImVec2 {c.x - 1.2f * size, c.y + 3.6f * size},
	                         ImVec2 {c.x + 4.8f * size, c.y - 3.6f * size}};
	p.Line(points, color, 2.0f * size);
}

inline void Card(const Painter& p, const Rect& r) {
	p.Fill(r, 10.0f, PANEL);
	p.Outline(r, 10.0f, LINE);
}

// A turning arc, for work without a known end.
inline void Spinner(const Painter& p, ImVec2 c, float radius, float time) {
	const float from = time * 4.5f;
	p.draw->PathArcTo(p.At(c.x, c.y), radius * p.scale, from, from + 4.2f, 24);
	p.draw->PathStroke(p.Fade(ACCENT_TOP), 0, 2.2f * p.scale);
}

// ---- key hints: a cap for a keyboard key, a round button for a controller's (Xbox letters: XInput pads)

inline float CapWidth(const Painter& p, std::string_view key) {
	return key.starts_with("pad:") ? 22.0f : std::max(23.0f, p.Measure(g_fonts.strong, 12.0f, key) + 13.0f);
}

inline float Cap(const Painter& p, float x, float y, std::string_view key) {
	const float width = CapWidth(p, key);
	if (key.starts_with("pad:")) {
		const char  letter = key[4];
		const ImU32 color  = letter == 'A' ? Hex(0x7fd48f) : letter == 'B' ? Hex(0xff8a7a) : letter == 'X' ? Hex(0x8fb8ff) : Hex(0xffd36b);
		p.Circle({x + 11.0f, y}, 10.5f, SURFACE);
		p.Centered(g_fonts.strong, 12.0f, {x + 11.0f, y}, color, key.substr(4));
		return width;
	}
	const Rect cap {x, y - 10.5f, width, 21.0f};
	p.Fill(cap, 5.0f, SURFACE);
	p.Outline(cap, 5.0f, LINE_STRONG);
	p.Centered(g_fonts.strong, 12.0f, cap.Center(), FG, key);
	return width;
}
