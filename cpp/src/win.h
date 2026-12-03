#pragma once
#include <windows.h>
#include <atomic>
#include <functional>
#include <string>
#include <vector>

namespace merger {
using Text = std::wstring;
using Args = std::vector<Text>;
using Cancel = std::atomic_bool;
using Line = std::function<void(const std::string&)>;
struct Error { Text message; };
struct Cancelled {};
Text wide(const std::string&);
std::string utf8(const Text&);
Text trim(const Text&);
Text lower(Text);
Text join(const Text&, const Text&);
Text parent(const Text&);
Text filename(const Text&);
Text stem(const Text&);
Text fullPath(const Text&);
Text fileTarget(const Text&);
Text appDirectory();
Text environment(const wchar_t*);
bool isFile(const Text&);
bool isDirectory(const Text&);
bool exists(const Text&);
bool samePath(const Text&, const Text&);
std::string readFile(const Text&);
void writeFile(const Text&, const std::string&);
void writeNewFile(const Text&, const std::string&);
std::vector<Text> directories(const Text&);
class Scratch {
public:
    explicit Scratch(const Text& base = {});
    ~Scratch();
    Scratch(const Scratch&) = delete;
    Scratch& operator=(const Scratch&) = delete;
    Text path;
};
std::string runProcess(const Args&, const Cancel&, const Line& onLine = {});
}
