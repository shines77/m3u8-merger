#include "win.h"
#include <algorithm>
#include <cwctype>
#include <fstream>
#include <iterator>
#include <sstream>

namespace merger {
namespace {
struct Handle {
    HANDLE value = INVALID_HANDLE_VALUE;
    explicit Handle(HANDLE value = INVALID_HANDLE_VALUE) : value(value) {}
    ~Handle() { close(); }
    void close() {
        if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value);
        value = INVALID_HANDLE_VALUE;
    }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
};
Text systemError(const Text& prefix, DWORD code = GetLastError()) {
    return prefix + L"（Windows 错误 " + std::to_wstring(code) + L"）";
}
Text quote(const Text& value) {
    Text result = L"\"";
    size_t slashes = 0;
    for (auto ch : value) {
        if (ch == L'\\') { ++slashes; continue; }
        result.append(ch == L'"' ? 2 * slashes + 1 : slashes, L'\\');
        result += ch;
        slashes = 0;
    }
    result.append(slashes * 2, L'\\');
    return result + L"\"";
}
}
Text wide(const std::string& text) {
    if (text.empty()) return {};
    UINT encoding = CP_UTF8;
    int n = MultiByteToWideChar(encoding, MB_ERR_INVALID_CHARS, text.data(), static_cast<int>(text.size()), nullptr, 0);
    if (!n) {
        encoding = CP_ACP;
        n = MultiByteToWideChar(encoding, 0, text.data(), static_cast<int>(text.size()), nullptr, 0);
    }
    Text result(n, L'\0');
    if (n) MultiByteToWideChar(encoding, 0, text.data(), static_cast<int>(text.size()), &result[0], n);
    return result;
}
std::string utf8(const Text& text) {
    if (text.empty()) return {};
    int n = WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), nullptr, 0, nullptr, nullptr);
    std::string result(n, '\0');
    if (n) WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), &result[0], n, nullptr, nullptr);
    return result;
}
Text trim(const Text& text) {
    auto first = text.find_first_not_of(L" \t\r\n");
    if (first == Text::npos) return {};
    return text.substr(first, text.find_last_not_of(L" \t\r\n") - first + 1);
}
Text lower(Text text) {
    for (auto& ch : text) ch = static_cast<wchar_t>(towlower(ch));
    return text;
}
Text join(const Text& folder, const Text& name) {
    return folder.empty() || folder.back() == L'\\' || folder.back() == L'/' ? folder + name : folder + L"\\" + name;
}
Text parent(const Text& path) {
    const auto at = path.find_last_of(L"\\/");
    if (at == Text::npos) return {};
    return path.substr(0, at == 2 && path[1] == L':' ? 3 : at);
}
Text filename(const Text& path) { return path.substr(path.find_last_of(L"\\/") + 1); }
Text stem(const Text& path) { const auto name = filename(path); return name.substr(0, name.find_last_of(L'.')); }
Text fullPath(const Text& path) {
    const auto n = GetFullPathNameW(path.c_str(), 0, nullptr, nullptr);
    if (!n) throw Error{systemError(L"无法解析路径")};
    Text buffer(n, L'\0');
    const auto length = GetFullPathNameW(path.c_str(), n, &buffer[0], nullptr);
    if (!length || length >= n) throw Error{systemError(L"无法解析路径")};
    buffer.resize(length);
    return buffer;
}
Text fileTarget(const Text& path) {
    Handle file(CreateFileW(path.c_str(), FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                            nullptr, OPEN_EXISTING, 0, nullptr));
    if (file.value == INVALID_HANDLE_VALUE) return path;
    const auto size = GetFinalPathNameByHandleW(file.value, nullptr, 0, FILE_NAME_NORMALIZED);
    if (!size) return path;
    Text target(size, L'\0');
    const auto length = GetFinalPathNameByHandleW(file.value, &target[0], size, FILE_NAME_NORMALIZED);
    if (!length || length >= size) return path;
    target.resize(length);
    return target;
}
Text appDirectory() {
    Text buffer(32768, L'\0');
    const auto length = GetModuleFileNameW(nullptr, &buffer[0], static_cast<DWORD>(buffer.size()));
    return parent(buffer.substr(0, length));
}
Text environment(const wchar_t* name) {
    const auto n = GetEnvironmentVariableW(name, nullptr, 0);
    if (!n) return {};
    Text result(n, L'\0');
    const auto length = GetEnvironmentVariableW(name, &result[0], n);
    return length < n ? result.substr(0, length) : Text{};
}
bool exists(const Text& path) { return GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES; }
bool isDirectory(const Text& path) {
    const auto a = GetFileAttributesW(path.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY) != 0;
}
bool isFile(const Text& path) {
    const auto a = GetFileAttributesW(path.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY) == 0;
}
bool samePath(const Text& left, const Text& right) { return _wcsicmp(left.c_str(), right.c_str()) == 0; }
std::string readFile(const Text& path) {
    std::ifstream file(path.c_str(), std::ios::binary);
    if (!file) throw Error{L"无法读取 " + path};
    return {std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
}
void writeFile(const Text& path, const std::string& contents) {
    std::ofstream file(path.c_str(), std::ios::binary | std::ios::trunc);
    if (!file.write(contents.data(), static_cast<std::streamsize>(contents.size())) || !file.flush())
        throw Error{L"无法写入 " + path};
}
void writeNewFile(const Text& path, const std::string& contents) {
    Handle file(CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_TEMPORARY, nullptr));
    if (file.value == INVALID_HANDLE_VALUE) throw Error{systemError(L"无法独占创建 " + path)};
    DWORD written = 0;
    if (contents.size() > MAXDWORD ||
        !WriteFile(file.value, contents.data(), static_cast<DWORD>(contents.size()), &written, nullptr) || written != contents.size())
        throw Error{L"无法写入 " + path};
}
std::vector<Text> directories(const Text& pattern) {
    std::vector<Text> result;
    WIN32_FIND_DATAW item{};
    auto scan = FindFirstFileW(pattern.c_str(), &item);
    if (scan == INVALID_HANDLE_VALUE) return result;
    do {
        if ((item.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && wcscmp(item.cFileName, L".") && wcscmp(item.cFileName, L".."))
            result.push_back(join(parent(pattern), item.cFileName));
    } while (FindNextFileW(scan, &item));
    FindClose(scan);
    return result;
}
Scratch::Scratch(const Text& base) {
    wchar_t temp[MAX_PATH] = {};
    if (base.empty() && !GetTempPathW(MAX_PATH, temp)) throw Error{systemError(L"无法定位临时目录")};
    static std::atomic<unsigned> serial{0};
    for (int i = 0; i < 100; ++i) {
        path = join(base.empty() ? Text(temp) : base, L".hls-" + std::to_wstring(GetCurrentProcessId())
                    + L"-" + std::to_wstring(GetTickCount64()) + L"-" + std::to_wstring(++serial));
        if (CreateDirectoryW(path.c_str(), nullptr)) return;
        if (GetLastError() != ERROR_ALREADY_EXISTS) break;
    }
    throw Error{systemError(L"无法创建临时目录")};
}
Scratch::~Scratch() {
    WIN32_FIND_DATAW item{};
    auto scan = FindFirstFileW(join(path, L"*").c_str(), &item);
    if (scan != INVALID_HANDLE_VALUE) {
        do {
            if (!(item.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) DeleteFileW(join(path, item.cFileName).c_str());
        } while (FindNextFileW(scan, &item));
        FindClose(scan);
    }
    RemoveDirectoryW(path.c_str());
}
std::string runProcess(const Args& args, const Cancel& cancel, const Line& onLine) {
    if (cancel) throw Cancelled{};
    SECURITY_ATTRIBUTES inheritable{sizeof(SECURITY_ATTRIBUTES), nullptr, TRUE};
    Handle input(CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, &inheritable, OPEN_EXISTING, 0, nullptr));
    Scratch temp;
    const auto errorPath = join(temp.path, L"stderr.txt");
    Handle error(CreateFileW(errorPath.c_str(), GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, &inheritable, CREATE_NEW, FILE_ATTRIBUTE_TEMPORARY, nullptr));
    Handle reader, writer;
    if (!CreatePipe(&reader.value, &writer.value, &inheritable, 0) ||
        !SetHandleInformation(reader.value, HANDLE_FLAG_INHERIT, 0) ||
        input.value == INVALID_HANDLE_VALUE || error.value == INVALID_HANDLE_VALUE)
        throw Error{systemError(L"无法创建 FFmpeg 进程通信句柄")};
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = input.value;
    startup.hStdOutput = writer.value;
    startup.hStdError = error.value;
    PROCESS_INFORMATION info{};
    Text command;
    for (const auto& arg : args) {
        if (!command.empty()) command += L' ';
        command += quote(arg);
    }
    if (!CreateProcessW(args.front().c_str(), &command[0], nullptr, nullptr, TRUE, CREATE_NO_WINDOW, nullptr, nullptr, &startup, &info))
        throw Error{systemError(L"无法启动 " + filename(args.front()))};
    Handle process(info.hProcess), thread(info.hThread);
    writer.close();
    error.close();
    std::string output, pending;
    auto consume = [&](const char* bytes, DWORD count) {
        if (!onLine) { output.append(bytes, count); return; }
        pending.append(bytes, count);
        size_t first = 0, next;
        while ((next = pending.find('\n', first)) != std::string::npos) {
            onLine(pending.substr(first, next - first));
            first = next + 1;
        }
        pending.erase(0, first);
    };
    try {
        for (;;) {
            if (cancel) throw Cancelled{};
            DWORD available = 0, read = 0;
            char buffer[8192];
            if (PeekNamedPipe(reader.value, nullptr, 0, nullptr, &available, nullptr) && available) {
                if (ReadFile(reader.value, buffer, std::min<DWORD>(available, sizeof(buffer)), &read, nullptr) && read)
                    consume(buffer, read);
                continue;
            }
            if (WaitForSingleObject(process.value, 35) == WAIT_OBJECT_0) {
                if (PeekNamedPipe(reader.value, nullptr, 0, nullptr, &available, nullptr) && available) continue;
                break;
            }
        }
    } catch (...) {
        TerminateProcess(process.value, 1);
        WaitForSingleObject(process.value, INFINITE);
        throw;
    }
    if (onLine && !pending.empty()) onLine(pending);
    DWORD exitCode = 0;
    GetExitCodeProcess(process.value, &exitCode);
    std::istringstream inputErrors(readFile(errorPath));
    std::string line, detail;
    while (std::getline(inputErrors, line)) {
        if (line.find("Svt[info]:") == 0 || line.find("Svt[warn]:") == 0) continue;
        if (line.find("[libdav1d @ ") == 0 && line.find("] Frame size limit reduced from ") != std::string::npos) continue;
        if (!line.empty() && line != "\r") detail += line + '\n';
    }
    if (exitCode || !detail.empty()) {
        const auto tail = detail.size() > 6000 ? detail.substr(detail.size() - 6000) : detail;
        throw Error{tail.empty() ? L"媒体工具退出（代码 " + std::to_wstring(exitCode) + L"）" : wide(tail)};
    }
    return output;
}
}
