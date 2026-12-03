#include <afxwin.h>
#include <afxdlgs.h>
#include <afxcmn.h>
#include <shellapi.h>
#include <uxtheme.h>
#include <vssym32.h>
#include <algorithm>
#include <memory>
#include <sstream>
#include <thread>
#include "merger.h"
#include "resource.h"

#pragma comment(linker, "/manifestdependency:\"type='win32' name='Microsoft.Windows.Common-Controls' version='6.0.0.0' processorArchitecture='*' publicKeyToken='6595b64144ccf1df' language='*'\"")

namespace {
using namespace merger;
const UINT StartupMessage = WM_APP + 1, ResultMessage = WM_APP + 2, StatusMessage = WM_APP + 3, ProgressMessage = WM_APP + 4;
using Options = std::vector<std::pair<Text, Text>>;

Text read(CWnd& dialog, int id) {
    CString value;
    dialog.GetDlgItemText(id, value);
    return trim(static_cast<const wchar_t*>(value));
}
Text pathValue(Text value) {
    if (value.size() >= 2 && value.front() == L'"' && value.back() == L'"') return value.substr(1, value.size() - 2);
    return value;
}
CComboBox& combo(CWnd& dialog, int id) { return *static_cast<CComboBox*>(dialog.GetDlgItem(id)); }
void setOptions(CWnd& dialog, int id, const Options& options, const Text& value) {
    auto& box = combo(dialog, id);
    int selected = 0;
    for (size_t index = 0; index < options.size(); ++index) {
        box.AddString(options[index].first.c_str());
        if (options[index].second == value) selected = static_cast<int>(index);
    }
    box.SetCurSel(selected);
}
Text option(CWnd& dialog, int id, const Options& options) {
    int index = combo(dialog, id).GetCurSel();
    return index >= 0 ? options.at(static_cast<size_t>(index)).second : Text{};
}
Options numbers(const Text& original, std::initializer_list<int> values) {
    Options result{{original, L""}};
    for (int n : values) result.push_back({std::to_wstring(n), std::to_wstring(n)});
    return result;
}
int numeric(const Text& value) { return _wtoi(value.c_str()); }

const Options Video = {{L"原始格式", L""}, {L"AV1", L"av1"}, {L"H.264", L"h264"},
    {L"H.265 / HEVC", L"hevc"}, {L"MPEG4", L"mpeg4"}, {L"VP9", L"vp9"}};
const Options Audio = {{L"原始格式", L""}, {L"AAC", L"aac"}, {L"MP3", L"mp3"},
    {L"AC-3", L"ac3"}, {L"ALAC", L"alac"}, {L"Opus", L"opus"}};
const Options Sizes = {{L"原始大小", L""}, {L"1920x1080", L"1920x1080"}, {L"1280x720", L"1280x720"},
    {L"960x540", L"960x540"}, {L"1080x1920", L"1080x1920"}, {L"720x1080", L"720x1080"},
    {L"540x960", L"540x960"}, {L"自定义", L"custom"}};
const Options Rates = {{L"原始帧率", L""}, {L"60", L"60"}, {L"59.94", L"60000/1001"}, {L"50", L"50"},
    {L"30", L"30"}, {L"29.97", L"30000/1001"}, {L"25", L"25"}, {L"24", L"24"},
    {L"23.976", L"24000/1001"}, {L"15", L"15"}, {L"12", L"12"}};
const Options VideoRates = numbers(L"原始码率", {10000, 8000, 6000, 4000, 3000, 2500, 2000, 1500, 1000, 850, 768, 600, 512, 400, 300, 200});
const Options AudioRates = numbers(L"原始比特率", {320, 256, 192, 160, 128, 96, 64, 48, 32});
const Options Samples = numbers(L"原始采样率", {48000, 44100, 32000, 22050, 11025});
const Options Channels = {{L"5.1", L"6"}, {L"双声道", L"2"}, {L"单声道", L"1"}};
Text numberOption(int value) { return value ? std::to_wstring(value) : Text{}; }

class SettingsDialog : public CDialog {
public:
    SettingsDialog(CWnd* owner, const Settings& current) : CDialog(IDD_SETTINGS, owner), result(current) {}
    Settings result;
protected:
    BOOL OnInitDialog() override {
        CDialog::OnInitDialog();
        setOptions(*this, IDC_VIDEO, Video, result.video);
        setOptions(*this, IDC_AUDIO, Audio, result.audio);
        setOptions(*this, IDC_FPS, Rates, result.fps);
        setOptions(*this, IDC_VIDEO_RATE, VideoRates, numberOption(result.videoRate));
        setOptions(*this, IDC_AUDIO_RATE, AudioRates, numberOption(result.audioRate));
        setOptions(*this, IDC_SAMPLE_RATE, Samples, numberOption(result.sampleRate));
        setOptions(*this, IDC_CHANNELS, Channels, std::to_wstring(result.channels));
        Text size;
        if (result.width) {
            size = std::to_wstring(result.width) + L"x" + std::to_wstring(result.height);
            if (std::none_of(Sizes.begin(), Sizes.end(), [&](const std::pair<Text, Text>& item) { return item.second == size; }))
                size = L"custom";
        }
        setOptions(*this, IDC_RESOLUTION, Sizes, size);
        SetDlgItemText(IDC_WIDTH, numberOption(result.width).c_str());
        SetDlgItemText(IDC_HEIGHT, numberOption(result.height).c_str());
        showSize();
        CenterWindow(GetParent());
        GetDlgItem(IDOK)->SetFocus();
        return FALSE;
    }
    BOOL OnCommand(WPARAM command, LPARAM sender) override {
        if (LOWORD(command) == IDC_RESOLUTION && HIWORD(command) == CBN_SELCHANGE) showSize();
        return CDialog::OnCommand(command, sender);
    }
    void OnOK() override {
        const auto size = option(*this, IDC_RESOLUTION, Sizes);
        int width = 0, height = 0;
        if (size == L"custom") {
            BOOL widthOk = FALSE, heightOk = FALSE;
            auto w = GetDlgItemInt(IDC_WIDTH, &widthOk, FALSE), h = GetDlgItemInt(IDC_HEIGHT, &heightOk, FALSE);
            if (!widthOk || !heightOk || !w || !h || w > INT_MAX || h > INT_MAX || w % 2 || h % 2) {
                MessageBox(L"请输入大于零的偶数宽度和高度。", L"分辨率无效", MB_ICONERROR);
                return;
            }
            width = static_cast<int>(w);
            height = static_cast<int>(h);
        } else if (!size.empty()) {
            width = numeric(size);
            height = numeric(size.substr(size.find(L'x') + 1));
        }
        result.width = width;
        result.height = height;
        result.video = option(*this, IDC_VIDEO, Video);
        result.audio = option(*this, IDC_AUDIO, Audio);
        result.fps = option(*this, IDC_FPS, Rates);
        result.videoRate = numeric(option(*this, IDC_VIDEO_RATE, VideoRates));
        result.audioRate = numeric(option(*this, IDC_AUDIO_RATE, AudioRates));
        result.sampleRate = numeric(option(*this, IDC_SAMPLE_RATE, Samples));
        result.channels = numeric(option(*this, IDC_CHANNELS, Channels));
        CDialog::OnOK();
    }
private:
    void showSize() {
        const auto visible = option(*this, IDC_RESOLUTION, Sizes) == L"custom" ? SW_SHOW : SW_HIDE;
        for (int id : {IDC_WIDTH, IDC_HEIGHT, IDC_DIMENSIONS}) GetDlgItem(id)->ShowWindow(visible);
    }
};

struct ToolSet {
    Tools tools{}, versions{};
    HardwareEncoders hardware;
    Text hardwareIssue;
    void inspect(const Cancel& cancel) {
        versions = toolVersions(tools, cancel);
        hardware = detectHardwareEncoders(tools[0], cancel, &hardwareIssue);
    }
    Text hardwareLabel() const { return hardware.empty() ? L"不可用" : L"可用"; }
};

class ToolSetsDialog : public CDialog {
public:
    ToolSetsDialog(CWnd* owner, const std::vector<ToolSet>& choices) : CDialog(IDD_TOOL_SETS, owner), choices_(choices) {}
    int selected = -1;
protected:
    BOOL OnInitDialog() override {
        CDialog::OnInitDialog();
        list_.SubclassDlgItem(IDC_TOOL_SET_LIST, this);
        CClientDC dc(&list_);
        const auto font = list_.GetFont();
        const auto oldFont = font ? dc.SelectObject(font) : nullptr;
        int width = 0;
        for (const auto& choice : choices_) {
            const auto label = L"FFmpeg " + choice.versions[0] + L"    FFprobe " + choice.versions[1] +
                               L"    硬件编码：" + choice.hardwareLabel();
            list_.AddString(label.c_str());
            width = std::max(width, static_cast<int>(dc.GetTextExtent(label.c_str(), static_cast<int>(label.size())).cx));
        }
        if (oldFont) dc.SelectObject(oldFont);
        list_.SetHorizontalExtent(width + 8);
        list_.SetCurSel(0);
        showDetails();
        CenterWindow(GetParent());
        list_.SetFocus();
        return FALSE;
    }
    BOOL OnCommand(WPARAM command, LPARAM sender) override {
        if (LOWORD(command) == IDC_TOOL_SET_LIST && HIWORD(command) == LBN_SELCHANGE) showDetails();
        return CDialog::OnCommand(command, sender);
    }
    void OnOK() override {
        selected = list_.GetCurSel();
        if (selected != LB_ERR) CDialog::OnOK();
    }
private:
    const std::vector<ToolSet>& choices_;
    CListBox list_;

    void showDetails() {
        const auto index = list_.GetCurSel();
        if (index == LB_ERR) return;
        const auto& choice = choices_[index];
        Text details = L"FFmpeg " + choice.versions[0] + L"：" + choice.tools[0] +
            L"\r\nFFprobe " + choice.versions[1] + L"：" + choice.tools[1] +
            L"\r\n硬件编码：" + choice.hardwareLabel();
        for (const auto& codec : choice.hardware) details += L"  " + codec.second;
        if (!choice.hardwareIssue.empty()) details += L"\r\n" + choice.hardwareIssue;
        SetDlgItemText(IDC_TOOL_SET_DETAILS, details.c_str());
    }
};

enum class Task { Startup, Tools, Search, ApplySearch, Analyze, Export };
enum class StatusKind { Normal, Error, Export };
struct Result {
    explicit Result(Task value) : task(value) {}
    Task task;
    bool cancelled = false;
    Text error, output, analysisNotice, previousStatus;
    StatusKind previousStatusKind = StatusKind::Normal;
    MediaInfo media;
    Segments segments;
    ToolSet toolSet;
    Tools originalTools{};
    std::vector<ToolSet> choices;
    std::unique_ptr<Analysis> analysis;
};
using Work = std::function<void(Result&, const Cancel&)>;

class PercentProgress : public CProgressCtrl {
public:
    void value(int tenths) {
        position_ = std::min(1000, std::max(0, tenths));
        SetPos(position_);
        Invalidate(FALSE);
    }
    int value() const { return position_; }
protected:
    afx_msg void OnPaint() {
        if (GetStyle() & PBS_MARQUEE) { Default(); return; }
        CPaintDC dc(this);
        CRect area;
        GetClientRect(&area);
        dc.FillSolidRect(area, GetSysColor(COLOR_BTNFACE));
        CRect track(area);
        if (const auto theme = OpenThemeData(m_hWnd, L"PROGRESS")) {
            const int part = IsThemePartDefined(theme, PP_TRANSPARENTBAR, PBBS_NORMAL) ? PP_TRANSPARENTBAR : PP_BAR;
            DrawThemeBackground(theme, dc.GetSafeHdc(), part, PBBS_NORMAL, &area, nullptr);
            RECT content{};
            if (SUCCEEDED(GetThemeBackgroundContentRect(theme, dc.GetSafeHdc(), part, PBBS_NORMAL, &area, &content)))
                track = content;
            CloseThemeData(theme);
        }
        auto fill = track;
        fill.right = fill.left + track.Width() * position_ / 1000;
        dc.FillSolidRect(fill, GetSysColor(COLOR_HIGHLIGHT));
        CString label;
        label.Format(L"%d.%d %%", position_ / 10, position_ % 10);
        dc.SetBkMode(TRANSPARENT);
        if (const auto font = GetParent()->GetFont()) dc.SelectObject(font);
        const int background = dc.SaveDC();
        dc.ExcludeClipRect(fill);
        dc.SetTextColor(GetSysColor(COLOR_BTNTEXT));
        dc.DrawText(label, area, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
        dc.RestoreDC(background);
        if (!fill.IsRectEmpty()) {
            dc.IntersectClipRect(fill);
            dc.SetTextColor(GetSysColor(COLOR_HIGHLIGHTTEXT));
            dc.DrawText(label, area, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
        }
    }
    DECLARE_MESSAGE_MAP()
private:
    int position_ = 0;
};

BEGIN_MESSAGE_MAP(PercentProgress, CProgressCtrl)
    ON_WM_PAINT()
END_MESSAGE_MAP()

class MainDialog : public CDialog {
public:
    MainDialog() : CDialog(IDD_MAIN) {}
protected:
    BOOL OnInitDialog() override {
        CDialog::OnInitDialog();
        SetWindowText(sizeof(void*) == 8 ? L"M3U8 转 MP4 (C++ 64 位版)" : L"M3U8 转 MP4 (C++ 32 位版)");
        const auto icon = MAKEINTRESOURCE(IDI_APP);
        const auto instance = AfxGetResourceHandle();
        SetIcon(static_cast<HICON>(LoadImageW(instance, icon, IMAGE_ICON,
            GetSystemMetrics(SM_CXICON), GetSystemMetrics(SM_CYICON), LR_SHARED)), TRUE);
        SetIcon(static_cast<HICON>(LoadImageW(instance, icon, IMAGE_ICON,
            GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), LR_SHARED)), FALSE);
        const auto base = environment(L"LOCALAPPDATA");
        if (!base.empty()) settingsFile_ = join(join(base, L"M3U8MergerCpp"), L"settings.ini");
        loadSettings();
        changing_ = true;
        setPath(IDC_FFMPEG, tools_[0]);
        setPath(IDC_FFPROBE, tools_[1]);
        changing_ = false;
        combo(*this, IDC_MODE).AddString(L"原样封装（推荐）");
        combo(*this, IDC_MODE).AddString(L"转码为 H.264 / AAC");
        combo(*this, IDC_MODE).AddString(L"自定义转码参数");
        combo(*this, IDC_MODE).SetCurSel(0);
        auto& presets = combo(*this, IDC_ENCODER_PRESET);
        presets.AddString(L"自动(veryfast)");
        for (const auto& preset : encoderPresets()) presets.AddString(preset.c_str());
        presets.SetCurSel(0);
        CRect modeBounds, buttonBounds;
        GetDlgItem(IDC_MODE)->GetWindowRect(&modeBounds);
        auto settingsButton = GetDlgItem(IDC_SETTINGS);
        settingsButton->GetWindowRect(&buttonBounds);
        ScreenToClient(&modeBounds);
        ScreenToClient(&buttonBounds);
        settingsButton->MoveWindow(buttonBounds.left, modeBounds.top, buttonBounds.Width(), modeBounds.Height());
        // Align the actual pixel edges after dialog-unit rounding.
        auto& programs = combo(*this, IDC_PROGRAM);
        CRect programBounds, browseBounds, dropBounds;
        programs.GetWindowRect(&programBounds);
        GetDlgItem(IDC_BROWSE)->GetWindowRect(&browseBounds);
        if (programBounds.right != browseBounds.right) {
            programs.GetDroppedControlRect(&dropBounds);
            programs.SetWindowPos(nullptr, 0, 0, browseBounds.right - programBounds.left, dropBounds.Height(),
                                  SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
        }
        for (int id : {IDC_STATUS, IDC_WARNING})
            GetDlgItem(id)->ModifyStyle(WS_BORDER | WS_TABSTOP, 0);
        GetDlgItem(IDC_WARNING)->ShowWindow(SW_HIDE);
        DragAcceptFiles();
        progress_.SubclassDlgItem(IDC_PROGRESS, this);
        progress_.SetRange32(0, 1000);
        controls();
        PostMessage(StartupMessage);
        return TRUE;
    }
    BOOL OnCommand(WPARAM command, LPARAM sender) override {
        const int id = LOWORD(command);
        const int notification = HIWORD(command);
        if (notification == EN_KILLFOCUS && (id == IDC_FFMPEG || id == IDC_FFPROBE || id == IDC_OUTPUT)) tail(id);
        if (!changing_ && !busy_ && notification == EN_CHANGE) {
            if (id == IDC_SOURCE) {
                clearAnalysis();
                combo(*this, IDC_MODE).SetCurSel(0);
            }
            if (id == IDC_FFMPEG || id == IDC_FFPROBE) {
                lastToolEdited_ = id == IDC_FFMPEG ? 0 : 1;
                if (enteredTools() != tools_) status(L"按 Enter 应用工具路径，或点击「分析列表」。");
                controls();
            }
        }
        if (!busy_ && notification == CBN_SELCHANGE) {
            if (id == IDC_PROGRAM) showProgramDetails();
            else if (id == IDC_MODE) suggest();
        }
        if (notification == BN_CLICKED) {
            try {
                switch (id) {
                case IDC_BROWSE: browseSource(); return TRUE;
                case IDC_ANALYZE: analyze(); return TRUE;
                case IDC_SETTINGS: editSettings(); return TRUE;
                case IDC_SAVE: browseOutput(); return TRUE;
                case IDC_CHOOSE_FFMPEG: chooseTool(0); return TRUE;
                case IDC_CHOOSE_FFPROBE: chooseTool(1); return TRUE;
                case IDC_SEARCH_TOOLS: search(); return TRUE;
                case IDC_FOLDER: openExport(true); return TRUE;
                case IDC_PLAY: openExport(false); return TRUE;
                case IDC_CLOSE_WINDOW: OnCancel(); return TRUE;
                case IDC_EXPORT: exportVideo(false); return TRUE;
                case IDC_QUICK_EXPORT: exportVideo(true); return TRUE;
                }
            } catch (const Error& error) {
                reportError(L"处理失败", error.message);
                return TRUE;
            }
        }
        return CDialog::OnCommand(command, sender);
    }
    void OnOK() override {
        if (busy_) return;
        auto focused = GetFocus();
        const int id = focused ? focused->GetDlgCtrlID() : 0;
        if (id == IDC_FFMPEG || id == IDC_FFPROBE) applyTools(enteredTools(), id == IDC_FFMPEG ? 0 : 1);
        else if (id == IDC_SOURCE) analyze();
    }
    void OnCancel() override {
        if (!busy_) CDialog::OnCancel();
    }
    afx_msg void OnClose() {
        if (!busy_) {
            OnCancel();
            return;
        }
        if (closing_ || confirmingClose_) return;
        confirmingClose_ = true;
        const auto choice = MessageBox(L"正在运行中，关闭会丢失数据，确定要退出吗？", L"关闭窗口",
                                       MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2);
        confirmingClose_ = false;
        if (choice == IDYES) {
            closing_ = true;
            cancel_ = true;
            status(L"正在停止当前操作并关闭窗口…");
        }
        if (deferredResult_) finish(std::move(deferredResult_));
    }
    afx_msg void OnDropFiles(HDROP drop) {
        Text path;
        const auto count = DragQueryFileW(drop, 0xFFFFFFFF, nullptr, 0);
        if (count == 1 && !busy_ && IsWindowEnabled()) {
            const auto length = DragQueryFileW(drop, 0, nullptr, 0);
            std::vector<wchar_t> buffer(length + 1);
            if (DragQueryFileW(drop, 0, buffer.data(), length + 1)) path = buffer.data();
        }
        DragFinish(drop);
        if (busy_ || !IsWindowEnabled() || count == 0) return;
        if (count != 1) { reportError(L"无法打开播放列表", L"请一次拖入一个播放列表文件。"); return; }
        const auto name = lower(filename(path));
        const auto dot = name.rfind(L'.');
        const auto extension = dot == Text::npos ? Text{} : name.substr(dot);
        if (extension != L".m3u8" && extension != L".m3u") {
            reportError(L"不支持的文件格式", L"请拖入 .m3u8 或 .m3u 播放列表文件。");
        } else if (!isFile(path)) {
            reportError(L"无法打开播放列表", L"请选择存在的播放列表文件。");
        } else {
            selectSource(path);
        }
    }
    afx_msg HBRUSH OnCtlColor(CDC* dc, CWnd* control, UINT type) {
        const auto brush = CDialog::OnCtlColor(dc, control, type);
        const auto id = control->GetDlgCtrlID();
        if (id != IDC_STATUS && id != IDC_WARNING) return brush;
        const auto kind = id == IDC_STATUS ? statusKind_ : StatusKind::Normal;
        dc->SetTextColor(kind == StatusKind::Error ? RGB(192, 0, 0) :
            kind == StatusKind::Export ? RGB(0, 81, 181) : GetSysColor(COLOR_WINDOWTEXT));
        dc->SetBkColor(GetSysColor(COLOR_BTNFACE));
        return GetSysColorBrush(COLOR_BTNFACE);
    }
    afx_msg LRESULT startup(WPARAM, LPARAM) {
        const auto configured = tools_;
        begin(Task::Startup, L"正在检查工具配置…", true, [configured](Result& result, const Cancel& cancel) {
            result.toolSet.tools = startupTools(configured, appDirectory(), cancel);
            result.toolSet.inspect(cancel);
        });
        return 0;
    }
    afx_msg LRESULT showStatus(WPARAM, LPARAM address) {
        const std::unique_ptr<Text> text(reinterpret_cast<Text*>(address));
        if (!cancel_) status(*text, statusKind_);
        return 0;
    }
    afx_msg LRESULT showProgress(WPARAM value, LPARAM) {
        progress_.value(std::max(progress_.value(), static_cast<int>(value)));
        return 0;
    }
    afx_msg LRESULT done(WPARAM, LPARAM address) {
        std::unique_ptr<Result> result(reinterpret_cast<Result*>(address));
        // MessageBox processes posted messages while the close decision is pending.
        if (confirmingClose_) deferredResult_ = std::move(result);
        else finish(std::move(result));
        return 0;
    }
    DECLARE_MESSAGE_MAP()

private:
    void finish(std::unique_ptr<Result> result) {
        worker_.join();
        busy_ = false;
        marquee(false);
        if (closing_) { CDialog::OnCancel(); return; }
        if (result->cancelled) status(L"操作已取消。");
        else if (!result->error.empty()) {
            reportError(L"处理失败", result->error);
        } else if (result->task == Task::Search) {
            progress_.value(1000);
            chooseSearchResult(*result);
        } else if (result->task == Task::Analyze) {
            analysis_ = std::move(result->analysis);
            showPrograms(result->analysisNotice);
            progress_.value(1000);
        } else if (result->task == Task::Export) {
            lastExport_ = result->output;
            status(L"已导出 “" + lastExport_ + L"”，合并了 " + result->segments.describe() + L"，" +
                describeMedia(result->media.duration, result->media.bytes, true, result->media.streams, L"MP4 ", result->media.elapsed),
                StatusKind::Export);
            progress_.value(1000);
        } else {
            const auto& toolSet = result->toolSet;
            if (tools_ != toolSet.tools) clearAnalysis();
            tools_ = toolSet.tools;
            hardware_ = toolSet.hardware;
            if (hardware_.empty()) CheckDlgButton(IDC_HARDWARE, BST_UNCHECKED);
            changing_ = true;
            setPath(IDC_FFMPEG, tools_[0]);
            setPath(IDC_FFPROBE, tools_[1]);
            changing_ = false;
            lastToolEdited_ = -1;
            saveSettings();
            if (result->task == Task::ApplySearch) progress_.value(1000);
            if (readyTools()) {
                const bool hasSource = isFile(pathValue(read(*this, IDC_SOURCE)));
                Text message = L"FFmpeg 和 FFprobe 已就绪。";
                if (!hasSource) message += L"请选择本地 M3U8 播放列表。";
                message += L"\r\nFFmpeg 版本：" + toolSet.versions[0] + L"    FFprobe 版本：" + toolSet.versions[1];
                if (hardware_.empty() && !toolSet.hardwareIssue.empty()) message += L"\r\n" + toolSet.hardwareIssue;
                if (hasSource) analyze(result->task == Task::ApplySearch ? message : Text{});
                else status(message);
            } else {
                status(L"请输入缺少的工具路径，或使用「选择」和「搜索」。");
                if (result->task == Task::Startup) search();
            }
        }
        controls();
    }

    Tools tools_{};
    HardwareEncoders hardware_;
    PercentProgress progress_;
    Text lastDirectory_, settingsFile_, suggested_, lastExport_;
    Settings custom_;
    std::unique_ptr<Analysis> analysis_;
    std::unique_ptr<Result> deferredResult_;
    std::thread worker_;
    Cancel cancel_{false};
    StatusKind statusKind_ = StatusKind::Normal;
    int lastToolEdited_ = -1;
    bool busy_ = false, closing_ = false, changing_ = false, confirmingClose_ = false;

    void loadSettings() {
        if (!isFile(settingsFile_)) return;
        try {
            std::wistringstream input(wide(readFile(settingsFile_)));
            std::getline(input, tools_[0]);
            std::getline(input, tools_[1]);
            std::getline(input, lastDirectory_);
        } catch (const Error&) {}
    }
    void saveSettings() {
        if (settingsFile_.empty()) return;
        const auto directory = parent(settingsFile_);
        CreateDirectoryW(directory.c_str(), nullptr);
        try {
            Scratch temp(directory);
            const auto file = join(temp.path, L"settings.ini");
            writeFile(file, utf8(tools_[0] + L"\n" + tools_[1] + L"\n" + lastDirectory_ + L"\n"));
            MoveFileExW(file.c_str(), settingsFile_.c_str(), MOVEFILE_REPLACE_EXISTING);
        } catch (const Error&) {}
    }
    bool readyTools() const { return isFile(tools_[0]) && isFile(tools_[1]); }
    Tools enteredTools() { return {{pathValue(read(*this, IDC_FFMPEG)), pathValue(read(*this, IDC_FFPROBE))}}; }
    int changedTool(const Tools& values) const {
        return lastToolEdited_ >= 0 && !samePath(values[lastToolEdited_], tools_[lastToolEdited_]) ? lastToolEdited_ : -1;
    }
    void tail(int id) {
        const auto length = static_cast<WPARAM>(GetDlgItem(id)->GetWindowTextLength());
        SendDlgItemMessage(id, EM_SETSEL, length, length);
        SendDlgItemMessage(id, EM_SCROLLCARET);
    }
    void setPath(int id, const Text& path) {
        SetDlgItemText(id, path.c_str());
        tail(id);
    }
    void status(const Text& text, StatusKind kind = StatusKind::Normal) {
        statusKind_ = kind;
        SetDlgItemText(IDC_STATUS, text.c_str());
        GetDlgItem(IDC_STATUS)->Invalidate();
    }
    void reportError(const Text& title, const Text& message) {
        status(message, StatusKind::Error);
        MessageBox(message.c_str(), title.c_str(), MB_ICONERROR);
    }
    void controls() {
        for (int id : {IDC_SOURCE, IDC_BROWSE, IDC_ANALYZE, IDC_MODE, IDC_SETTINGS, IDC_OUTPUT, IDC_SAVE,
                        IDC_FFMPEG, IDC_FFPROBE, IDC_CHOOSE_FFMPEG, IDC_CHOOSE_FFPROBE, IDC_SEARCH_TOOLS})
            GetDlgItem(id)->EnableWindow(!busy_);
        GetDlgItem(IDC_PROGRAM)->EnableWindow(!busy_ && analysis_ != nullptr);
        const bool exportReady = !busy_ && analysis_ && readyTools() && enteredTools() == tools_;
        GetDlgItem(IDC_EXPORT)->EnableWindow(exportReady);
        GetDlgItem(IDC_QUICK_EXPORT)->EnableWindow(exportReady);
        GetDlgItem(IDC_HARDWARE)->EnableWindow(!busy_ && !hardware_.empty() && isFile(tools_[0]) && enteredTools()[0] == tools_[0]);
        GetDlgItem(IDC_ENCODER_PRESET)->EnableWindow(!busy_);
        GetDlgItem(IDC_CLOSE_WINDOW)->EnableWindow(!busy_);
        GetDlgItem(IDC_FOLDER)->EnableWindow(!busy_ && !lastExport_.empty());
        GetDlgItem(IDC_PLAY)->EnableWindow(!busy_ && !lastExport_.empty());
    }
    void marquee(bool enabled) {
        auto bar = GetDlgItem(IDC_PROGRESS);
        if (enabled) {
            bar->ModifyStyle(0, PBS_MARQUEE);
            SendDlgItemMessage(IDC_PROGRESS, PBM_SETMARQUEE, TRUE, 20);
        } else {
            SendDlgItemMessage(IDC_PROGRESS, PBM_SETMARQUEE, FALSE);
            bar->ModifyStyle(PBS_MARQUEE, 0);
        }
        bar->Invalidate(FALSE);
    }
    void begin(Task task, const Text& title, bool animated, const Work& work) {
        if (busy_) return;
        cancel_ = false;
        busy_ = true;
        controls();
        status(title, task == Task::Export ? StatusKind::Export : StatusKind::Normal);
        progress_.value(0);
        marquee(animated);
        worker_ = std::thread([this, task, work] {
            std::unique_ptr<Result> result(new Result(task));
            try { work(*result, cancel_); }
            catch (const Cancelled&) { result->cancelled = true; }
            catch (const Error& error) { result->error = error.message; }
            catch (const std::exception& error) { result->error = wide(error.what()); }
            if (PostMessage(ResultMessage, 0, reinterpret_cast<LPARAM>(result.get()))) result.release();
        });
    }
    void postStatus(const Text& text) {
        std::unique_ptr<Text> value(new Text(text));
        if (PostMessage(StatusMessage, 0, reinterpret_cast<LPARAM>(value.get()))) value.release();
    }
    void showWarning(const Text& text) {
        auto warning = GetDlgItem(IDC_WARNING);
        warning->SetWindowText(text.c_str());
        const bool visible = !text.empty();
        if (((warning->GetStyle() & WS_VISIBLE) != 0) == visible) return;

        CRect bounds;
        warning->GetWindowRect(&bounds);
        const int offset = visible ? bounds.Height() : -bounds.Height();
        if (!visible) warning->ShowWindow(SW_HIDE);

        const auto resizeFlags = SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE;
        GetWindowRect(&bounds);
        SetWindowPos(nullptr, 0, 0, bounds.Width(), bounds.Height() + offset, resizeFlags);
        auto group = GetDlgItem(IDC_PROGRESS_GROUP);
        group->GetWindowRect(&bounds);
        group->SetWindowPos(nullptr, 0, 0, bounds.Width(), bounds.Height() + offset, resizeFlags);
        for (const auto id : {IDC_CLOSE_WINDOW, IDC_PLAY, IDC_EXPORT, IDC_QUICK_EXPORT, IDC_HARDWARE,
                              IDC_ENCODER_PRESET_LABEL, IDC_ENCODER_PRESET}) {
            auto button = GetDlgItem(id);
            button->GetWindowRect(&bounds);
            ScreenToClient(&bounds);
            button->SetWindowPos(nullptr, bounds.left, bounds.top + offset, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
        }
        if (visible) warning->ShowWindow(SW_SHOW);
        Invalidate();
    }
    void clearAnalysis() {
        analysis_.reset();
        progress_.value(0);
        combo(*this, IDC_PROGRAM).ResetContent();
        showWarning({});
        status(L"请选择本地 M3U8 播放列表，或输入路径后点击「分析列表」。");
        controls();
    }
    void browseSource() {
        const auto directory = isDirectory(lastDirectory_) ? lastDirectory_ : appDirectory();
        CFileDialog dialog(TRUE, nullptr, nullptr, OFN_FILEMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY,
            L"HLS 播放列表 (*.m3u8;*.m3u)|*.m3u8;*.m3u|所有文件 (*.*)|*.*||", this);
        dialog.m_ofn.lpstrInitialDir = directory.c_str();
        if (dialog.DoModal() == IDOK) selectSource(static_cast<const wchar_t*>(dialog.GetPathName()));
    }
    void selectSource(const Text& path) {
        lastDirectory_ = parent(path);
        saveSettings();
        setPath(IDC_SOURCE, path);
        analyze();
    }
    void browseOutput() {
        const auto current = pathValue(read(*this, IDC_OUTPUT));
        const auto directory = parent(current);
        const auto name = filename(current);
        CFileDialog dialog(FALSE, L"mp4", name.c_str(), OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY,
            L"MP4 文件 (*.mp4)|*.mp4||", this);
        if (!directory.empty()) dialog.m_ofn.lpstrInitialDir = directory.c_str();
        if (dialog.DoModal() == IDOK) setPath(IDC_OUTPUT, static_cast<const wchar_t*>(dialog.GetPathName()));
    }
    void chooseTool(int index) {
        auto values = enteredTools();
        const auto file = toolName(index) + L".exe";
        const auto filter = file + L"|" + file + L"|可执行文件 (*.exe)|*.exe||";
        const auto dir = !values[index].empty() ? parent(values[index]) :
            !values[1 - index].empty() ? parent(values[1 - index]) : appDirectory();
        CFileDialog dialog(TRUE, L"exe", file.c_str(), OFN_FILEMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY,
                          filter.c_str(), this);
        dialog.m_ofn.lpstrInitialDir = dir.c_str();
        if (dialog.DoModal() == IDOK) {
            values[index] = static_cast<const wchar_t*>(dialog.GetPathName());
            applyTools(values, index);
        }
    }
    void applyTools(const Tools& values, int selected) {
        if (selected < 0) selected = changedTool(values);
        const auto current = tools_;
        begin(Task::Tools, L"正在验证工具路径…", true, [values, current, selected](Result& result, const Cancel& cancel) {
            result.toolSet.tools = validateTools(values, current, cancel, selected);
            result.toolSet.inspect(cancel);
        });
    }
    void search() {
        if (busy_) return;
        if (MessageBox(L"要搜索已安装的 FFmpeg 和 FFprobe 吗？\n将检查 PATH、应用目录和常见安装位置。",
                       L"搜索 FFmpeg 工具", MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON1) != IDYES) return;
        const auto values = enteredTools();
        const auto current = tools_;
        const int selected = changedTool(values);
        const auto previousStatus = read(*this, IDC_STATUS);
        const auto previousKind = statusKind_;
        begin(Task::Search, L"正在搜索 FFmpeg 工具…", true,
            [this, values, current, selected, previousStatus, previousKind](Result& result, const Cancel& cancel) {
            result.originalTools = values;
            result.previousStatus = previousStatus;
            result.previousStatusKind = previousKind;
            auto configured = values;
            if (values != current) {
                try { configured = validateTools(values, current, cancel, selected); }
                catch (const Error&) { /* Search can still recover from invalid manually entered paths. */ }
            }
            const auto pairs = searchToolSets(configured, appDirectory(), cancel,
                [this](const Text& text) { postStatus(text); }, [](double) {});
            for (const auto& pair : pairs) {
                postStatus(L"正在检测候选工具套件的版本和硬件编码支持…");
                ToolSet choice;
                choice.tools = pair;
                choice.inspect(cancel);
                result.choices.push_back(std::move(choice));
            }
        });
    }
    void chooseSearchResult(const Result& result) {
        if (result.choices.empty()) {
            status(L"未找到可运行的 FFmpeg 或 FFprobe。");
            return;
        }
        const auto restore = [&] { status(result.previousStatus, result.previousStatusKind); };
        const auto& original = result.originalTools;
        const bool existing = !original[0].empty() || !original[1].empty();
        if (existing && MessageBox(L"搜索完成。是否要替换当前配置的 FFmpeg / FFprobe 文件？", L"替换媒体工具",
                                  MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2) != IDYES) {
            restore();
            return;
        }
        size_t selected = 0;
        if (result.choices.size() > 1) {
            ToolSetsDialog dialog(this, result.choices);
            if (dialog.DoModal() != IDOK) { restore(); return; }
            selected = static_cast<size_t>(dialog.selected);
        }
        const auto& choice = result.choices[selected];
        auto values = original;
        const Text labels[] = {L"FFmpeg.exe", L"FFprobe.exe"};
        for (size_t i = 0; i < values.size(); ++i) {
            const auto& next = choice.tools[i];
            if (next.empty() || samePath(original[i], next)) continue;
            if (existing) {
                const auto prompt = original[i].empty() ? L"是否要将 " + labels[i] + L" 设置为 “" + next + L"” ？" :
                    L"是否要将 " + labels[i] + L" 由 “" + original[i] + L"” 替换为 “" + next + L"” ？";
                if (MessageBox(prompt.c_str(), L"确认工具路径", MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2) != IDYES)
                    continue;
            }
            values[i] = next;
        }
        if (values == original && values != choice.tools) { restore(); return; }
        begin(Task::ApplySearch, L"正在应用所选工具路径…", true, [values, choice](Result& applied, const Cancel& cancel) {
            if (values == choice.tools) applied.toolSet = choice;
            else {
                applied.toolSet.tools = values;
                applied.toolSet.inspect(cancel);
            }
        });
    }
    void editSettings() {
        SettingsDialog dialog(this, custom_);
        if (dialog.DoModal() == IDOK) {
            custom_ = dialog.result;
            combo(*this, IDC_MODE).SetCurSel(2);
            suggest();
        }
    }
    Text videoCodec() {
        switch (combo(*this, IDC_MODE).GetCurSel()) {
        case 1: return L"h264";
        case 2: return custom_.video;
        default: return {};
        }
    }
    void suggest() {
        const auto current = read(*this, IDC_OUTPUT);
        const auto source = pathValue(read(*this, IDC_SOURCE));
        if (source.empty() || (!current.empty() && current != suggested_)) return;
        auto codec = videoCodec();
        const int index = combo(*this, IDC_PROGRAM).GetCurSel();
        if (analysis_ && index >= 0 && !analysis_->programs[index].hasVideo()) codec.clear();
        suggested_ = join(parent(source), stem(source) + (codec.empty() ? Text{} : L"-" + codec) + L".mp4");
        setPath(IDC_OUTPUT, suggested_);
    }
    void analyze(const Text& toolNotice = {}) {
        const auto source = pathValue(read(*this, IDC_SOURCE));
        if (!isFile(source)) {
            reportError(L"无法分析", L"请选择存在的播放列表文件。");
            return;
        }
        clearAnalysis();
        suggest();
        const auto values = enteredTools();
        if (values != tools_) { applyTools(values, -1); return; }
        if (!readyTools()) { status(L"请先配置 FFmpeg 和 FFprobe。"); return; }
        begin(Task::Analyze, L"正在分析播放列表…", false, [this, source, values, toolNotice](Result& result, const Cancel& cancel) {
            result.analysisNotice = toolNotice;
            result.analysis.reset(new Analysis(source, values, cancel,
                [this](double value) { PostMessage(ProgressMessage, static_cast<WPARAM>(value * 10 + 0.5)); }));
        });
    }
    void showPrograms(const Text& toolNotice) {
        auto& box = combo(*this, IDC_PROGRAM);
        box.ResetContent();
        for (const auto& program : analysis_->programs) {
            Text label = L"节目 " + std::to_wstring(program.id + 1);
            for (const auto& track : program.streams) {
                if (track.kind == L"video") label += L" · " + std::to_wstring(track.width) + L"×" + std::to_wstring(track.height) + L" " + track.codec;
                if (track.kind == L"audio") label += L" · " + track.codec + L" 音频" + (track.language.empty() ? Text{} : L"（" + track.language + L"）");
                if (track.kind == L"subtitle" && (track.codec == L"webvtt" || track.codec == L"mov_text")) label += L" · 文本字幕";
            }
            if (program.bitrate) label += L" · " + std::to_wstring(program.bitrate / 1000) + L" kb/s";
            box.AddString(label.c_str());
        }
        box.SetCurSel(0);
        showWarning(analysis_->warning);
        showProgramDetails(toolNotice);
    }
    void showProgramDetails(const Text& toolNotice = {}) {
        const auto selected = combo(*this, IDC_PROGRAM).GetCurSel();
        if (!analysis_ || selected < 0) return;
        const auto& program = analysis_->programs[selected];
        suggest();
        const auto& segments = program.segments;
        const auto prefix = toolNotice.empty() ? Text{} : toolNotice + L"\r\n";
        status(prefix + L"分析完成，共 " + std::to_wstring(analysis_->programs.size()) + L" 个可选节目。\r\n节目 " +
            std::to_wstring(program.id + 1) + L"：一共 " + segments.describe() + L"，" +
            describeMedia(segments.duration > 0 ? segments.duration : analysis_->duration,
                          segments.bytes, segments.count != 0, program.streams));
    }
    void exportVideo(bool quick) {
        const int index = combo(*this, IDC_PROGRAM).GetCurSel();
        if (!analysis_ || index < 0 || enteredTools() != tools_) return;
        const auto input = pathValue(read(*this, IDC_OUTPUT));
        const auto output = input.empty() ? Text{} : fullPath(input);
        if (output.size() < 4 || lower(output.substr(output.size() - 4)) != L".mp4" ||
            !isDirectory(parent(output)) || isDirectory(output)) {
            reportError(L"无法导出", L"请选择输出目录已存在的 MP4 文件路径。");
            return;
        }
        Collision collision = Collision::Exclusive;
        if (exists(output)) {
            const auto text = output + L"\n\n选「是」覆盖原文件，选「否」使用递增文件名。";
            const auto choice = MessageBox(text.c_str(), L"输出文件已存在", MB_YESNOCANCEL | MB_ICONQUESTION | MB_DEFBUTTON2);
            if (choice == IDCANCEL) return;
            collision = choice == IDYES ? Collision::Replace : Collision::Numbered;
        }
        const int mode = combo(*this, IDC_MODE).GetCurSel();
        Settings settings = mode == 2 ? custom_ : Settings();
        if (mode == 1) {
            settings.video = L"h264";
            settings.audio = L"aac";
            settings.h264AacPreset = true;
        }
        ExportOptions strategy;
        const auto preset = combo(*this, IDC_ENCODER_PRESET).GetCurSel();
        if (preset > 0) strategy.preset = encoderPresets()[preset - 1];
        if (IsDlgButtonChecked(IDC_HARDWARE) == BST_CHECKED) strategy.hardware = hardware_;
        auto analysis = analysis_.get();
        const auto duration = analysis->programs[index].segments.duration;
        begin(Task::Export, quick ? L"正在快速导出 MP4…" : L"正在导出 MP4…", duration <= 0 && analysis->duration <= 0,
            [this, analysis, index, mode, settings, collision, output, strategy, quick](Result& result, const Cancel& cancel) {
                result.segments = analysis->programs[index].segments;
                const auto exportMp4 = quick ? &Analysis::fastExportMp4 : &Analysis::exportMp4;
                result.output = (analysis->*exportMp4)(output, index, mode ? &settings : nullptr, collision, cancel,
                    [this](const Text& text) { postStatus(text); },
                    [this](double value) { PostMessage(ProgressMessage, static_cast<WPARAM>(value * 10 + 0.5)); }, &result.media, strategy);
            });
    }
    void openExport(bool folder) {
        if (lastExport_.empty()) return;
        const auto path = folder ? parent(lastExport_) : lastExport_;
        if (!(folder ? isDirectory(path) : isFile(path)) ||
            reinterpret_cast<INT_PTR>(ShellExecuteW(m_hWnd, L"open", path.c_str(), nullptr, nullptr, SW_SHOWNORMAL)) <= 32)
            reportError(L"无法打开", L"Windows 无法打开所选的输出路径。");
    }
};

BEGIN_MESSAGE_MAP(MainDialog, CDialog)
    ON_WM_CLOSE()
    ON_WM_DROPFILES()
    ON_WM_CTLCOLOR()
    ON_MESSAGE(StartupMessage, &MainDialog::startup)
    ON_MESSAGE(StatusMessage, &MainDialog::showStatus)
    ON_MESSAGE(ProgressMessage, &MainDialog::showProgress)
    ON_MESSAGE(ResultMessage, &MainDialog::done)
END_MESSAGE_MAP()

class Application : public CWinApp {
    int exitCode_ = 1;
    BOOL InitInstance() override {
        INITCOMMONCONTROLSEX common{sizeof(common), ICC_PROGRESS_CLASS | ICC_STANDARD_CLASSES};
        InitCommonControlsEx(&common);
        CWinApp::InitInstance();
        MainDialog main;
        m_pMainWnd = &main;
        exitCode_ = main.DoModal() == -1 ? 1 : 0;
        m_pMainWnd = nullptr;
        return FALSE;
    }
    int ExitInstance() override {
        CWinApp::ExitInstance();
        return exitCode_;
    }
};
Application application;
}
