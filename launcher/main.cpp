// FastballX.exe: the one program a player starts. A window drawn with Dear ImGui and Direct3D 11 in the look of the
// in-game settings menu; the work is done by engine/installer (Python, no window), one command at a time.
//
//   FastballX.exe            the window, or the game at once when the player chose that (Shift: the window anyway)
//   FastballX.exe --menu     the window
//   FastballX.exe --updated  after an update: builds the game again if the new version asks for it
//   FastballX.exe --tour DIR every screen with made-up contents as DIR/n.bmp, no window (the release's check, pictures)
//
// Built by tools/build_launcher.cmd: static C runtime, because Microsoft's is one of the things it checks for.
#include "app.h"

#include "imgui_impl_dx11.h"
#include "imgui_impl_win32.h"

#include <d3d11.h>
#include <dwmapi.h>
#include <shellapi.h>
#include <wrl/client.h>

#include <memory>

using Microsoft::WRL::ComPtr;

extern IMGUI_IMPL_API LRESULT ImGui_ImplWin32_WndProcHandler(HWND, UINT, WPARAM, LPARAM);

namespace {

constexpr float DESIGN_W = 1060.0f, DESIGN_H = 630.0f;

struct Graphics {
	ComPtr<ID3D11Device>           device;
	ComPtr<ID3D11DeviceContext>    context;
	ComPtr<IDXGISwapChain>         chain;
	ComPtr<ID3D11RenderTargetView> target;

	bool Create(HWND window, bool offscreen) {
		DXGI_SWAP_CHAIN_DESC desc {};
		desc.BufferCount       = 2;
		desc.BufferDesc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
		desc.BufferUsage       = DXGI_USAGE_RENDER_TARGET_OUTPUT;
		desc.OutputWindow      = window;
		desc.SampleDesc.Count  = 1;
		desc.Windowed          = TRUE;
		desc.SwapEffect        = DXGI_SWAP_EFFECT_FLIP_DISCARD;
		for (const auto type: {D3D_DRIVER_TYPE_HARDWARE, D3D_DRIVER_TYPE_WARP}) {
			const HRESULT made = offscreen ? D3D11CreateDevice(nullptr, type, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &device, nullptr, &context)
			                               : D3D11CreateDeviceAndSwapChain(nullptr, type, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &desc, &chain,
			                                                               &device, nullptr, &context);
			if (SUCCEEDED(made)) {
				return offscreen || Target();
			}
		}
		return false;
	}
	bool Target() {
		ComPtr<ID3D11Texture2D> buffer;
		return SUCCEEDED(chain->GetBuffer(0, IID_PPV_ARGS(&buffer))) && SUCCEEDED(device->CreateRenderTargetView(buffer.Get(), nullptr, &target));
	}
	void Resize() {
		target.Reset();
		if (SUCCEEDED(chain->ResizeBuffers(0, 0, 0, DXGI_FORMAT_UNKNOWN, 0))) {
			Target();
		}
	}
};

Graphics g_graphics;
bool     g_resized = false;

LRESULT CALLBACK WindowProc(HWND window, UINT message, WPARAM w, LPARAM l) {
	if (ImGui::GetCurrentContext() != nullptr && ImGui_ImplWin32_WndProcHandler(window, message, w, l) != 0) {
		return TRUE;
	}
	switch (message) {
		case WM_SIZE: g_resized = w != SIZE_MINIMIZED; return 0;
		case WM_GETMINMAXINFO: {
			const float scale                                = static_cast<float>(GetDpiForWindow(window)) / 96.0f;
			reinterpret_cast<MINMAXINFO*>(l)->ptMinTrackSize = {static_cast<LONG>(760.0f * scale), static_cast<LONG>(490.0f * scale)};
			return 0;
		}
		case WM_DPICHANGED: {
			const auto* r = reinterpret_cast<const RECT*>(l);
			SetWindowPos(window, nullptr, r->left, r->top, r->right - r->left, r->bottom - r->top, SWP_NOZORDER | SWP_NOACTIVATE);
			return 0;
		}
		case WM_DESTROY: PostQuitMessage(0); return 0;
		default: return DefWindowProcW(window, message, w, l);
	}
}

// Windows 11 paints the title bar in the window's own colour; Windows 10 draws it dark.
void TitleBar(HWND window) {
	const BOOL     dark    = TRUE;
	const COLORREF back    = RGB(0x07, 0x0f, 0x1e), text = RGB(0x9f, 0xb2, 0xd0);
	(void)DwmSetWindowAttribute(window, 20, &dark, sizeof(dark));
	(void)DwmSetWindowAttribute(window, 34, &back, sizeof(back));
	(void)DwmSetWindowAttribute(window, 35, &back, sizeof(back));
	(void)DwmSetWindowAttribute(window, 36, &text, sizeof(text));
}

void LoadFonts() {
	wchar_t folder[MAX_PATH] {};
	GetWindowsDirectoryW(folder, MAX_PATH);
	const auto load = [&](const char* name) {
		ImFontConfig config;
		config.Flags = ImFontFlags_NoLoadError;
		auto& fonts  = *ImGui::GetIO().Fonts;
		auto* font   = fonts.AddFontFromFileTTF((Narrow(folder) + "\\Fonts\\" + name).c_str(), 0.0f, &config);
		return font != nullptr ? font : fonts.Fonts.empty() ? fonts.AddFontDefault() : fonts.Fonts[0];
	};
	g_fonts.regular = load("segoeui.ttf");
	g_fonts.strong  = load("seguisb.ttf");
	g_fonts.italic  = load("segoeuiz.ttf");
}

Painter MakePainter(ImVec2 size) {
	const float scale = std::min(size.x / DESIGN_W, size.y / DESIGN_H);
	return {ImGui::GetBackgroundDrawList(), {std::round((size.x - DESIGN_W * scale) * 0.5f), std::round((size.y - DESIGN_H * scale) * 0.5f)}, scale};
}

void Clear(ID3D11RenderTargetView* target) {
	const float color[4] = {0x07 / 255.0f, 0x0f / 255.0f, 0x1e / 255.0f, 1.0f};
	g_graphics.context->OMSetRenderTargets(1, &target, nullptr);
	g_graphics.context->ClearRenderTargetView(target, color);
}

// Every screen into a file. 0 when all were drawn.
int Tour(const std::filesystem::path& root, const std::filesystem::path& out) {
	constexpr UINT SCALE_NUM = 3, SCALE_DEN = 2, W = 1060 * SCALE_NUM / SCALE_DEN, H = 630 * SCALE_NUM / SCALE_DEN;
	if (!g_graphics.Create(nullptr, true)) {
		return 2;
	}
	std::filesystem::create_directories(out);
	ImGui::CreateContext();
	auto& io       = ImGui::GetIO();
	io.IniFilename = nullptr;
	io.DisplaySize = {static_cast<float>(W), static_cast<float>(H)};
	io.DeltaTime   = 1.0f / 60.0f;
	ImGui_ImplDX11_Init(g_graphics.device.Get(), g_graphics.context.Get());
	LoadFonts();
	D3D11_TEXTURE2D_DESC desc {W, H, 1, 1, DXGI_FORMAT_B8G8R8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET, 0, 0};
	ComPtr<ID3D11Texture2D>        picture, copy;
	ComPtr<ID3D11RenderTargetView> target;
	if (FAILED(g_graphics.device->CreateTexture2D(&desc, nullptr, &picture)) ||
	    FAILED(g_graphics.device->CreateRenderTargetView(picture.Get(), nullptr, &target))) {
		return 3;
	}
	desc.Usage          = D3D11_USAGE_STAGING;
	desc.BindFlags      = 0;
	desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
	if (FAILED(g_graphics.device->CreateTexture2D(&desc, nullptr, &copy))) {
		return 3;
	}
	App app(root, nullptr);
	Ui  ui;
	for (int n = 0; app.Sample(n); ++n) {
		for (int frame = 0; frame < 30; ++frame) { // the switches' knobs reach their place
			io.AddMousePosEvent(-100.0f, -100.0f);
			ImGui_ImplDX11_NewFrame();
			ImGui::NewFrame();
			app.Draw(MakePainter(io.DisplaySize), ui);
			ImGui::Render();
			Clear(target.Get());
			ImGui_ImplDX11_RenderDrawData(ImGui::GetDrawData());
		}
		g_graphics.context->CopyResource(copy.Get(), picture.Get());
		D3D11_MAPPED_SUBRESOURCE map {};
		if (FAILED(g_graphics.context->Map(copy.Get(), 0, D3D11_MAP_READ, 0, &map))) {
			return 4;
		}
		BITMAPFILEHEADER file {0x4d42, sizeof(BITMAPFILEHEADER) + sizeof(BITMAPINFOHEADER) + W * H * 4, 0, 0,
		                       sizeof(BITMAPFILEHEADER) + sizeof(BITMAPINFOHEADER)};
		BITMAPINFOHEADER info {sizeof(BITMAPINFOHEADER), static_cast<LONG>(W), -static_cast<LONG>(H), 1, 32, BI_RGB, 0, 0, 0, 0, 0};
		std::ofstream    bmp(out / (std::to_string(n) + ".bmp"), std::ios::binary);
		bmp.write(reinterpret_cast<const char*>(&file), sizeof(file));
		bmp.write(reinterpret_cast<const char*>(&info), sizeof(info));
		for (UINT y = 0; y < H; ++y) {
			bmp.write(static_cast<const char*>(map.pData) + static_cast<size_t>(y) * map.RowPitch, W * 4);
		}
		g_graphics.context->Unmap(copy.Get(), 0);
		if (!bmp) {
			return 5;
		}
	}
	return 0;
}

} // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int) {
	std::wstring path(32768, L'\0');
	path.resize(GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size())));
	const auto root = std::filesystem::path(path).parent_path();

	int                        count = 0;
	LPWSTR*                    list  = CommandLineToArgvW(GetCommandLineW(), &count);
	std::vector<std::wstring>  arguments(list + 1, list + count);
	LocalFree(list);
	const auto has = [&](const wchar_t* flag) { return std::find(arguments.begin(), arguments.end(), flag) != arguments.end(); };
	if (arguments.size() == 2 && arguments[0] == L"--tour") {
		return Tour(root, arguments[1]);
	}

	// One launcher per folder: a second start brings the first one forward.
	std::wstring name = L"FastballX " + root.wstring();
	std::replace(name.begin(), name.end(), L'\\', L'/');
	const wchar_t* CLASS_NAME = L"FastballXLauncher";
	const HANDLE   only       = CreateMutexW(nullptr, FALSE, name.c_str());
	if (only != nullptr && GetLastError() == ERROR_ALREADY_EXISTS && !has(L"--updated")) {
		if (HWND other = FindWindowW(CLASS_NAME, nullptr); other != nullptr && IsWindowVisible(other) != 0) {
			ShowWindow(other, SW_RESTORE);
			SetForegroundWindow(other);
		}
		return 0;
	}

	SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
	(void)CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
	const WNDCLASSEXW type {sizeof(type), CS_CLASSDC, WindowProc, 0, 0, instance, LoadIconW(instance, MAKEINTRESOURCEW(1)),
	                        LoadCursorW(nullptr, IDC_ARROW), CreateSolidBrush(RGB(0x07, 0x0f, 0x1e)), nullptr, CLASS_NAME, nullptr};
	RegisterClassExW(&type);
	const float scale = static_cast<float>(GetDpiForSystem()) / 96.0f;
	RECT        work {}, frame {0, 0, static_cast<LONG>(DESIGN_W * scale), static_cast<LONG>(DESIGN_H * scale)};
	SystemParametersInfoW(SPI_GETWORKAREA, 0, &work, 0);
	AdjustWindowRectExForDpi(&frame, WS_OVERLAPPEDWINDOW, FALSE, 0, GetDpiForSystem());
	const int width = std::min(frame.right - frame.left, work.right - work.left), height = std::min(frame.bottom - frame.top, work.bottom - work.top);
	const HWND window = CreateWindowExW(0, CLASS_NAME, L"FastballX", WS_OVERLAPPEDWINDOW, work.left + (work.right - work.left - width) / 2,
	                                    work.top + (work.bottom - work.top - height) / 2, width, height, nullptr, nullptr, instance, nullptr);
	TitleBar(window);
	if (window == nullptr || !g_graphics.Create(window, false)) {
		MessageBoxW(nullptr, L"FastballX could not open its window: Direct3D 11 did not start. Install the newest driver for your graphics card.",
		            L"FastballX", MB_OK | MB_ICONERROR);
		return 1;
	}
	ImGui::CreateContext();
	auto& io       = ImGui::GetIO();
	io.IniFilename = nullptr;
	io.ConfigFlags |= ImGuiConfigFlags_NoMouseCursorChange;
	ImGui_ImplWin32_Init(window);
	ImGui_ImplDX11_Init(g_graphics.device.Get(), g_graphics.context.Get());
	LoadFonts();

	auto app = std::make_unique<App>(root, window);
	Ui   ui;
	app->Start(has(L"--menu") || (GetAsyncKeyState(VK_SHIFT) & 0x8000) != 0, has(L"--updated"));
	bool visible = false, running = true;
	while (running) {
		const bool front = GetForegroundWindow() == window, drawn = visible && IsIconic(window) == 0;
		// Moving: every refresh. In front: often enough for a controller. Else: when something happens.
		if (!drawn || !ui.animating) {
			MsgWaitForMultipleObjectsEx(0, nullptr, !drawn ? 1000 : front ? 25 : 250, QS_ALLINPUT, MWMO_INPUTAVAILABLE);
		}
		MSG message;
		while (PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE) != 0) {
			TranslateMessage(&message);
			DispatchMessageW(&message);
			running &= message.message != WM_QUIT;
		}
		app->Pump();
		if (app->quit) {
			break;
		}
		if (app->show != visible && app->show) {
			ShowWindow(window, SW_SHOWNORMAL);
			SetForegroundWindow(window);
			visible = true;
		}
		if (std::exchange(app->minimize, false) && visible) {
			ShowWindow(window, SW_MINIMIZE);
		}
		if (std::exchange(app->restore, false) && visible && IsIconic(window) != 0) {
			ShowWindow(window, SW_RESTORE);
			SetForegroundWindow(window);
		}
		if (!running || !visible || IsIconic(window) != 0) {
			continue;
		}
		if (std::exchange(g_resized, false)) {
			g_graphics.Resize();
		}
		// A controller counts only in front: the game has it otherwise.
		io.ConfigFlags = front ? io.ConfigFlags | ImGuiConfigFlags_NavEnableGamepad : io.ConfigFlags & ~ImGuiConfigFlags_NavEnableGamepad;
		ImGui_ImplDX11_NewFrame();
		ImGui_ImplWin32_NewFrame();
		ImGui::NewFrame();
		// A window without an area would scale every text to 0, where Dear ImGui stops the program.
		if (io.DisplaySize.x > 0.0f && io.DisplaySize.y > 0.0f) {
			app->Draw(MakePainter(io.DisplaySize), ui);
		}
		ImGui::Render();
		Clear(g_graphics.target.Get());
		ImGui_ImplDX11_RenderDrawData(ImGui::GetDrawData());
		g_graphics.chain->Present(1, 0);
	}
	if (app->Commands().Released()) { // the game or the update's file swap goes on; its reader thread still waits
		ExitProcess(0);
	}
	app.reset();
	ExitProcess(0);
}
