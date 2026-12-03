#include "merger.h"
#include <shlwapi.h>
#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cwctype>
#include <fstream>
#include <iomanip>
#include <locale>
#include <random>
#include <regex>
#include <sstream>

namespace merger {
namespace {
bool starts(const Text& text, const Text& prefix) { return text.compare(0, prefix.size(), prefix) == 0; }
void check(const Cancel& cancel) { if (cancel) throw Cancelled{}; }
void append(Args& target, const Args& more) { target.insert(target.end(), more.begin(), more.end()); }
Text pathText(Text value) {
    value = trim(value);
    if (value.size() >= 2 && value.front() == L'"' && value.back() == L'"') value = value.substr(1, value.size() - 2);
    return value;
}
Text readToolVersion(size_t index, const Text& path, const Cancel& cancel) {
    std::istringstream output(runProcess({path, L"-version"}, cancel));
    std::string name, label, version;
    if (!(output >> name >> label >> version) || name != utf8(toolName(index)) || label != "version")
        throw Error{L"无法验证 " + path};
    return wide(version);
}
Text validateTool(size_t index, const Text& input, const Cancel& cancel) {
    if (input.empty()) throw Error{L"请指定 " + toolName(index) + L".exe"};
    const auto path = fullPath(pathText(input));
    if (!isFile(path) || !samePath(filename(path), toolName(index) + L".exe"))
        throw Error{L"请选择有效的 " + toolName(index) + L".exe 文件。"};
    readToolVersion(index, path, cancel);
    return path;
}
Text tryTool(size_t index, const Text& path, const Cancel& cancel) {
    if (path.empty()) return {};
    try { return validateTool(index, path, cancel); }
    catch (const Error&) { return {}; }
}
bool complete(const Tools& tools) { return !tools[0].empty() && !tools[1].empty(); }

typedef std::map<Text, Text> Values;
const std::wregex attributePattern(L"(?:^|,)([A-Z0-9-]+)=(\"[^\"]*\"|[^,]*)");
const std::wregex variablePattern(L"\\{\\$([A-Za-z0-9_-]+)\\}");
Values attributes(const Text& text) {
    Values result;
    for (std::wsregex_iterator it(text.begin(), text.end(), attributePattern), end; it != end; ++it)
        result[(*it)[1].str()] = pathText((*it)[2].str());
    return result;
}
Text decodeUri(const Text& text) {
    auto input = utf8(text);
    std::string output;
    for (size_t i = 0; i < input.size(); ++i) {
        if (input[i] == '%' && i + 2 < input.size() && isxdigit(static_cast<unsigned char>(input[i + 1]))
            && isxdigit(static_cast<unsigned char>(input[i + 2]))) {
            output += static_cast<char>(strtol(input.substr(i + 1, 2).c_str(), nullptr, 16));
            i += 2;
        } else output += input[i];
    }
    return wide(output);
}
Values queryParams(const Text& uri) {
    Values result;
    const auto query = uri.find(L'?');
    if (query == Text::npos) return result;
    std::wistringstream fields(uri.substr(query + 1, uri.find(L'#', query) - query - 1));
    Text field;
    while (std::getline(fields, field, L'&')) {
        auto eq = field.find(L'=');
        if (eq != Text::npos) result.emplace(decodeUri(field.substr(0, eq)), decodeUri(field.substr(eq + 1)));
    }
    return result;
}
Text uriFile(const Text& uri, const Text& folder) {
    Text path = uri;
    if (starts(lower(path), L"file://localhost/")) path = path.substr(17);
    else if (starts(lower(path), L"file:///")) path = path.substr(8);
    else if (starts(lower(path), L"file:/") && !starts(lower(path), L"file://")) path = path.substr(6);
    const auto colon = path.find(L':');
    const bool drive = colon == 1 && path.size() >= 3 && iswalpha(path[0]) && (path[2] == L'/' || path[2] == L'\\');
    if ((colon != Text::npos && !drive) ||
        starts(path, L"//") || starts(path, L"\\\\"))
        throw Error{L"仅支持本地资源。 " + uri};
    for (const auto& option : {path, path.substr(0, path.find_first_of(L"?#"))}) {
        for (const auto& name : {decodeUri(option), option}) {
            if (name.empty() || name.find_first_of(Text{L'\r', L'\n', L'\0'}) != Text::npos ||
                starts(name, L"//") || starts(name, L"\\\\")) continue;
            const auto absolute = fullPath(PathIsRelativeW(name.c_str()) ? join(folder, name) : name);
            if (isFile(absolute)) return absolute;
        }
    }
    throw Error{L"找不到播放列表引用的本地文件。 " + uri};
}
Text substitute(const Text& input, const Values& variables) {
    Text result;
    size_t first = 0;
    for (std::wsregex_iterator it(input.begin(), input.end(), variablePattern), end; it != end; ++it) {
        result += input.substr(first, it->position() - first);
        auto found = variables.find((*it)[1].str());
        if (found == variables.end()) throw Error{L"播放列表中存在未定义的变量。 " + it->str()};
        result += found->second;
        first = it->position() + it->length();
    }
    return result + input.substr(first);
}
Text slashPath(Text path) {
    std::replace(path.begin(), path.end(), L'\\', L'/');
    return path;
}
unsigned long long fileSize(const Text& path) {
    WIN32_FILE_ATTRIBUTE_DATA info{};
    if (!GetFileAttributesExW(path.c_str(), GetFileExInfoStandard, &info))
        throw Error{L"无法读取文件大小。 " + path};
    return (static_cast<unsigned long long>(info.nFileSizeHigh) << 32) | info.nFileSizeLow;
}
double positiveDuration(const Text& value) {
    const auto duration = wcstod(value.c_str(), nullptr);
    return std::isfinite(duration) && duration > 0 ? duration : 0;
}
Text previewPath(const Text& path) { return path + L".preview.m3u8"; }
Text samplePath(const Text& path) { return path + L".sample.m3u8"; }

struct RateWindow { double start, length; };

std::vector<RateWindow> rateWindows(double duration) {
    const auto count = static_cast<int>(std::min(12.0, std::max(3.0, std::ceil(duration / 120))));
    const double edge = std::min(60.0, duration / 3);
    const double middle = (duration - 2 * edge) / (count - 2);
    std::mt19937 random(std::random_device{}());
    std::vector<RateWindow> windows;
    for (int index = 0; index < count; ++index) {
        const double from = index == 0 ? 0 : edge + (index - 1) * middle;
        const double to = index == 0 ? edge : (index == count - 1 ? duration : from + middle);
        const double length = std::uniform_real_distribution<double>(15, 20)(random);
        windows.push_back({std::uniform_real_distribution<double>(from, std::max(from, to - length))(random), length});
    }
    return windows;
}

Text replaceSublists(Text content, const std::set<Text>& sublists, Text (*target)(const Text&)) {
    for (const auto& child : sublists) {
        const auto reference = slashPath(child);
        const auto replacement = slashPath(target(child));
        size_t at = 0;
        while ((at = content.find(reference, at)) != Text::npos) {
            content.replace(at, reference.size(), replacement);
            at += replacement.size();
        }
    }
    return content;
}

// Use whole segments around the sampled position. Seeking on the original
// packet timeline can return no packets when TS timestamps reset.
Text sampleMedia(const Text& content, double start, double length) {
    std::wistringstream source(content);
    Text line, header, pending, activeTags, pendingTags, segments;
    unsigned long long sequence = 0, discontinuities = 0, nextByte = 0;
    unsigned pendingDiscontinuities = 0;
    double clock = 0, segmentDuration = 0, included = 0;
    while (std::getline(source, line)) {
        if (line.empty() || line == L"#EXT-X-ENDLIST") continue;
        if (line.front() != L'#') {
            if (segments.empty() && clock + segmentDuration <= start) {
                ++sequence;
                discontinuities += pendingDiscontinuities;
                activeTags += pendingTags;
            } else {
                if (!segments.empty() && (included >= length || included + segmentDuration > 20)) break;
                segments += pending + line + L'\n';
                included += segmentDuration;
            }
            clock += segmentDuration;
            segmentDuration = 0;
            pendingDiscontinuities = 0;
            pending.clear();
            pendingTags.clear();
            continue;
        }
        const auto colon = line.find(L':');
        const auto tag = line.substr(0, colon);
        const auto value = colon == Text::npos ? Text{} : line.substr(colon + 1);
        if (tag == L"#EXTM3U" || tag == L"#EXT-X-VERSION" || tag == L"#EXT-X-TARGETDURATION" ||
            tag == L"#EXT-X-PLAYLIST-TYPE" || tag == L"#EXT-X-INDEPENDENT-SEGMENTS") {
            header += line + L'\n';
            continue;
        }
        if (tag == L"#EXT-X-MEDIA-SEQUENCE") { sequence = _wcstoui64(value.c_str(), nullptr, 10); continue; }
        if (tag == L"#EXT-X-DISCONTINUITY-SEQUENCE") { discontinuities = _wcstoui64(value.c_str(), nullptr, 10); continue; }
        if (tag == L"#EXTINF") segmentDuration = positiveDuration(value);
        if (tag == L"#EXT-X-DISCONTINUITY") ++pendingDiscontinuities;
        if (tag == L"#EXT-X-KEY" || tag == L"#EXT-X-MAP") pendingTags += line + L'\n';
        if (tag == L"#EXT-X-BYTERANGE") {
            const auto at = value.find(L'@');
            const auto offset = at == Text::npos ? nextByte : _wcstoui64(value.c_str() + at + 1, nullptr, 10);
            nextByte = offset + _wcstoui64(value.c_str(), nullptr, 10);
            if (at == Text::npos) line += L"@" + std::to_wstring(offset);
        }
        pending += line + L'\n';
    }
    return header + L"#EXT-X-MEDIA-SEQUENCE:" + std::to_wstring(sequence) +
        L"\n#EXT-X-DISCONTINUITY-SEQUENCE:" + std::to_wstring(discontinuities) +
        L"\n" + activeTags + segments + L"#EXT-X-ENDLIST\n";
}

class Playlist {
public:
    Playlist(const Text& scratch, std::set<Text>& resources, const Cancel& cancel)
        : scratch_(scratch), resources_(resources), cancel_(cancel) {}
    Text prepare(const Text& source, const Values& inherited = {}, const Text& uri = {}) {
        check(cancel_);
        if (!ancestors_.insert(lower(source)).second || ancestors_.size() > 64)
            throw Error{L"播放列表存在循环引用或嵌套过深。"};
        resources_.insert(lower(source));
        const auto output = join(scratch_, std::to_wstring(next_++) + L".m3u8");
        auto data = readFile(source);
        if (data.compare(0, 3, "\xef\xbb\xbf") == 0) data.erase(0, 3);
        std::wistringstream input(wide(data));
        Text line;
        if (!std::getline(input, line) || trim(line) != L"#EXTM3U")
            throw Error{L"缺少 #EXTM3U 播放列表头。 " + source};
        Text result = L"#EXTM3U\n";
        size_t previewEnd = result.size();
        std::set<Text> sublists;
        Values variables;
        const auto query = queryParams(uri);
        Segments media;
        std::vector<std::pair<Text, Values>> variants;
        std::map<std::pair<Text, Text>, Args> renditions;
        Values groups;
        double segmentDuration = 0;
        unsigned long long byteRange = 0;
        bool master = false, variant = false, closed = false;
        auto resolve = [&](const Text& uriRef, bool sublist) -> Text {
            auto path = uriFile(uriRef, parent(source));
            if (sublist) {
                const auto prepared = prepare(path, variables, uriRef);
                sublists.insert(prepared);
                return prepared;
            }
            resources_.insert(lower(path));
            return path;
        };
        while (std::getline(input, line)) {
            check(cancel_);
            line = trim(line);
            if (line.empty()) continue;
            if (line.front() != L'#') {
                const auto path = resolve(substitute(line, variables), variant);
                result += slashPath(path) + L'\n';
                if (variant) {
                    variants.emplace_back(path, groups);
                } else {
                    ++media.count;
                    if (!byteRange && filename(path).size() >= 3 &&
                        lower(path.substr(path.size() - 3)) == L".ts") ++media.tsCount;
                    media.bytes += byteRange ? byteRange : fileSize(path);
                    media.duration += segmentDuration;
                    if (media.count <= 3) previewEnd = result.size();
                    segmentDuration = 0;
                    byteRange = 0;
                }
                variant = false;
                continue;
            }
            if (!starts(line, L"#EXT")) continue;
            auto colon = line.find(L':');
            const auto tag = line.substr(0, colon);
            auto value = colon == Text::npos ? Text{} : line.substr(colon + 1);
            if (tag == L"#EXT-X-DEFINE") {
                auto a = attributes(value);
                if (a.count(L"NAME") && a.count(L"VALUE")) variables[a[L"NAME"]] = substitute(a[L"VALUE"], variables);
                else if (inherited.count(a[L"IMPORT"])) variables[a[L"IMPORT"]] = inherited.at(a[L"IMPORT"]);
                else if (query.count(a[L"QUERYPARAM"])) variables[a[L"QUERYPARAM"]] = query.at(a[L"QUERYPARAM"]);
                else throw Error{L"无法解析 HLS 播放列表变量。 " + source};
                continue;
            }
            if (tag == L"#EXT-X-GAP" || tag == L"#EXT-X-SKIP")
                throw Error{L"播放列表存在缺失片段或仅包含增量更新。 " + source};
            if (tag == L"#EXT-X-PART") partial = true;
            static const std::set<Text> ignored = {L"#EXT-X-PART", L"#EXT-X-PART-INF", L"#EXT-X-SERVER-CONTROL",
                L"#EXT-X-PRELOAD-HINT", L"#EXT-X-RENDITION-REPORT", L"#EXT-X-CONTENT-STEERING",
                L"#EXT-X-SESSION-DATA", L"#EXT-X-I-FRAME-STREAM-INF", L"#EXT-X-IMAGE-STREAM-INF"};
            if (ignored.count(tag)) continue;
            if (tag == L"#EXT-X-STREAM-INF") master = variant = true;
            if (tag == L"#EXT-X-ENDLIST") closed = true;
            if (tag == L"#EXT-X-DISCONTINUITY") discontinuous = true;
            value = substitute(value, variables);
            if (tag == L"#EXTINF") segmentDuration = positiveDuration(value);
            else if (tag == L"#EXT-X-BYTERANGE") byteRange = std::max(0LL, _wtoi64(value.c_str()));
            else if (tag == L"#EXT-X-STREAM-INF") groups = attributes(value);
            if (tag == L"#EXT-X-KEY" || tag == L"#EXT-X-SESSION-KEY") {
                auto a = attributes(value);
                const auto method = a[L"METHOD"];
                if ((method != L"NONE" && method != L"AES-128" && method != L"SAMPLE-AES") ||
                    (a.count(L"KEYFORMAT") && a[L"KEYFORMAT"] != L"identity"))
                    throw Error{L"不支持此加密方式或 DRM。 " + method};
                if (method != L"NONE" && a[L"URI"].empty()) throw Error{L"播放列表缺少本地密钥 URI。"};
                if (tag == L"#EXT-X-SESSION-KEY") continue;
            }
            if (tag == L"#EXT-X-MEDIA" || tag == L"#EXT-X-MAP" || tag == L"#EXT-X-KEY") {
                std::wsmatch attribute;
                for (std::wsregex_iterator it(value.begin(), value.end(), attributePattern), end; it != end; ++it) {
                    if ((*it)[1].str() == L"URI") { attribute = *it; break; }
                }
                if (!attribute.empty()) {
                    auto uriValue = resolve(pathText(attribute[2].str()), tag == L"#EXT-X-MEDIA");
                    if (tag == L"#EXT-X-MEDIA") {
                        auto fields = attributes(value);
                        renditions[{fields[L"TYPE"], fields[L"GROUP-ID"]}].push_back(uriValue);
                    }
                    value.replace(attribute.position(2), attribute.length(2), L"\"" + slashPath(uriValue) + L"\"");
                }
            }
            result += tag + (colon == Text::npos ? Text{} : L":" + value) + L'\n';
        }
        if (variant || (!master && !media.count)) throw Error{L"列表没有可导出的完整片段或变体。 " + source};
        if (!master && !closed) {
            result += L"#EXT-X-ENDLIST\n";
            snapshot = true;
        }
        writeFile(output, utf8(result));
        if (master) {
            masters_[output] = sublists;
            writeFile(previewPath(output), utf8(replaceSublists(result, sublists, previewPath)));
        } else {
            writeFile(previewPath(output), utf8(result.substr(0, previewEnd) + L"#EXT-X-ENDLIST\n"));
        }
        media_[output] = media;
        for (auto& item : variants) {
            std::set<Text> paths{item.first};
            for (const auto type : {L"AUDIO", L"VIDEO"}) {
                const auto found = renditions.find({type, item.second[type]});
                if (found != renditions.end()) paths.insert(found->second.begin(), found->second.end());
            }
            variants_[output].push_back(std::move(paths));
        }
        ancestors_.erase(lower(source));
        return output;
    }
    void prepareSample(const Text& root, const RateWindow& window, double duration) const {
        check(cancel_);
        const auto content = wide(readFile(root));
        const auto master = masters_.find(root);
        if (master != masters_.end()) {
            for (const auto& child : master->second) prepareSample(child, window, duration);
            writeFile(samplePath(root), utf8(replaceSublists(content, master->second, samplePath)));
        } else {
            const auto available = std::max(0.0, media_.at(root).duration - window.length);
            const auto start = window.start * available / (duration - window.length);
            writeFile(samplePath(root), utf8(sampleMedia(content, start, window.length)));
        }
    }
    Segments programSegments(const Text& root, int index) const {
        const auto variants = variants_.find(root);
        if (variants == variants_.end()) return media_.at(root);
        Segments result;
        if (index >= 0 && static_cast<size_t>(index) < variants->second.size())
            for (const auto& path : variants->second[index]) result.addPlaylist(media_.at(path));
        return result;
    }
    bool snapshot = false, partial = false, discontinuous = false;
private:
    const Text& scratch_;
    std::set<Text>& resources_;
    const Cancel& cancel_;
    std::set<Text> ancestors_;
    std::map<Text, Segments> media_;
    std::map<Text, std::vector<std::set<Text>>> variants_;
    std::map<Text, std::set<Text>> masters_;
    unsigned next_ = 0;
};

Args inputOptions(const Text& tool, const Text& source, const Cancel& cancel) {
    const auto help = runProcess({tool, L"-hide_banner", L"-loglevel", L"error", L"-h", L"demuxer=hls"}, cancel);
    Args result = {L"-protocol_whitelist", L"file,crypto", L"-allowed_extensions", L"ALL"};
    if (help.find("-allowed_segment_extensions") != std::string::npos)
        append(result, {L"-allowed_segment_extensions", L"ALL"});
    if (help.find("-extension_picky") != std::string::npos) append(result, {L"-extension_picky", L"0"});
    append(result, {L"-f", L"hls", L"-i", source});
    return result;
}
int number(const Text& text) { return static_cast<int>(wcstol(text.c_str(), nullptr, 10)); }
double parseFrameRate(const Text& value) {
    const auto slash = value.find(L'/');
    const auto denominator = slash == Text::npos ? 1 : positiveDuration(value.substr(slash + 1));
    return denominator > 0 ? positiveDuration(value) / denominator : 0;
}
const Text streamFields =
    L"stream=index,codec_name,codec_type,width,height,bit_rate,sample_rate,channels,channel_layout,avg_frame_rate,r_frame_rate";
void parseProbe(const std::string& raw, std::vector<Program>& programs, double& duration, std::vector<Stream>* streams = nullptr) {
    std::wistringstream data(wide(raw));
    Text line;
    Program program;
    Stream track;
    bool inProgram = false, inStream = false;
    double averageRate = 0;
    std::map<int, Text> languages;
    while (std::getline(data, line)) {
        line = trim(line);
        if (line == L"[PROGRAM]") { program = Program(); inProgram = true; continue; }
        if (line == L"[/PROGRAM]") {
            if (std::any_of(program.streams.begin(), program.streams.end(), [](const Stream& stream) {
                return stream.kind == L"video" || stream.kind == L"audio";
            })) programs.push_back(program);
            inProgram = false;
            continue;
        }
        if (line == L"[STREAM]") { track = Stream(); averageRate = 0; inStream = true; continue; }
        if (line == L"[/STREAM]") {
            if (averageRate > 0) track.frameRate = averageRate;
            if (inProgram) program.streams.push_back(track);
            else {
                if (!track.language.empty()) languages[track.index] = track.language;
                if (streams) streams->push_back(track);
            }
            inStream = false;
            continue;
        }
        auto pos = line.find(L'=');
        if (pos == Text::npos) continue;
        const auto key = line.substr(0, pos), value = line.substr(pos + 1);
        if (inStream) {
            if (key == L"index") track.index = number(value);
            else if (key == L"codec_type") track.kind = value;
            else if (key == L"codec_name") track.codec = value;
            else if (key == L"width") track.width = number(value);
            else if (key == L"height") track.height = number(value);
            else if (key == L"channels") track.channels = number(value);
            else if (key == L"channel_layout") track.channelLayout = value;
            else if (key == L"sample_rate") track.sampleRate = number(value);
            else if (key == L"bit_rate") track.bitRate = _wtoi64(value.c_str());
            else if (key == L"avg_frame_rate") averageRate = parseFrameRate(value);
            else if (key == L"r_frame_rate") track.frameRate = parseFrameRate(value);
            else if (key == L"TAG:language") track.language = value;
        } else if (inProgram) {
            if (key == L"program_id") program.id = number(value);
            if (key == L"TAG:variant_bitrate") program.bitrate = number(value);
        } else if (key == L"duration") duration = positiveDuration(value);
    }
    for (auto& item : programs) for (auto& stream : item.streams)
        if (stream.language.empty()) stream.language = languages[stream.index];
    auto quality = [](const Program& item) -> std::pair<long long, int> {
        long long area = 0;
        for (const auto& stream : item.streams) area = std::max(area, 1LL * stream.width * stream.height);
        return std::make_pair(area, item.bitrate);
    };
    std::stable_sort(programs.begin(), programs.end(), [&](const Program& a, const Program& b) { return quality(a) > quality(b); });
}
Text numberedPath(const Text& path, unsigned index) {
    const auto name = filename(path);
    const auto ext = name.find_last_of(L'.');
    std::wostringstream result;
    result << name.substr(0, ext) << L'-' << std::setw(3) << std::setfill(L'0') << index << name.substr(ext);
    return join(parent(path), result.str());
}

Text concatManifest(const Text& prepared, const Cancel& cancel) {
    static const std::set<Text> metadata{L"#EXTM3U", L"#EXT-X-VERSION", L"#EXT-X-TARGETDURATION", L"#EXT-X-MEDIA-SEQUENCE",
        L"#EXT-X-PLAYLIST-TYPE", L"#EXT-X-INDEPENDENT-SEGMENTS", L"#EXT-X-ALLOW-CACHE", L"#EXT-X-ENDLIST"};
    std::wistringstream input(wide(readFile(prepared)));
    std::wostringstream manifest;
    manifest.imbue(std::locale::classic());
    manifest << L"ffconcat version 1.0\n" << std::fixed << std::setprecision(6);
    Text line;
    double duration = 0;
    bool found = false;
    while (std::getline(input, line)) {
        check(cancel);
        if (line.empty()) continue;
        if (line.front() == L'#') {
            const auto colon = line.find(L':');
            const auto tag = line.substr(0, colon);
            if (tag == L"#EXTINF" && colon != Text::npos) duration = positiveDuration(line.substr(colon + 1));
            else if (!metadata.count(tag)) return {};
            continue;
        }
        if (duration <= 0 || line.size() < 4 || lower(line.substr(line.size() - 3)) != L".ts") return {};
        manifest << L"file 'file:";
        for (const auto ch : line) {
            if (ch == L'\'') manifest << L"'\\''";
            else manifest << ch;
        }
        manifest << L"'\nduration " << duration << L'\n';
        duration = 0;
        found = true;
    }
    return found ? manifest.str() : Text{};
}

std::set<Text> listEncoders(const Text& ffmpeg, const Cancel& cancel) {
    std::set<Text> encoders;
    std::wistringstream list(wide(runProcess({ffmpeg, L"-hide_banner", L"-loglevel", L"error", L"-encoders"}, cancel)));
    Text row;
    while (std::getline(list, row)) {
        std::wistringstream fields(row);
        Text flags, name;
        if (fields >> flags >> name && flags.size() == 6 && (flags.front() == L'V' || flags.front() == L'A'))
            encoders.insert(name);
    }
    return encoders;
}

void applyPreset(Args& options, const Text& encoder, const Text& selector, const Text& preset) {
    if (preset.empty()) return;
    const auto& presets = encoderPresets();
    const auto index = static_cast<size_t>(std::find(presets.begin(), presets.end(), preset) - presets.begin());
    if (index == presets.size()) throw Error{L"不支持此编码预设。"};
    const Text nvenc[] = {L"p1", L"p2", L"p3", L"p4", L"p5"};
    const Text amf[] = {L"speed", L"speed", L"balanced", L"balanced", L"quality"};
    if (encoder.find(L"_nvenc") != Text::npos) append(options, {L"-preset" + selector, nvenc[index]});
    else if (encoder.find(L"_qsv") != Text::npos) append(options, {L"-preset" + selector, index == 0 ? L"veryfast" : preset});
    else if (encoder.find(L"_amf") != Text::npos) append(options, {L"-quality" + selector, amf[index]});
    else if (encoder == L"libx264" || encoder == L"libx265") append(options, {L"-preset" + selector, preset});
    else if (encoder == L"libsvtav1") append(options, {L"-preset" + selector, std::to_wstring(12 - index)});
    else if (encoder == L"libaom-av1") append(options, {L"-cpu-used" + selector, std::to_wstring(8 - index / 2)});
}
}

const Args& encoderPresets() {
    static const Args presets{L"ultrafast", L"veryfast", L"fast", L"medium", L"slow"};
    return presets;
}

HardwareEncoders detectHardwareEncoders(const Text& ffmpeg, const Cancel& cancel, Text* issue) {
    HardwareEncoders hardware;
    if (ffmpeg.empty()) return hardware;
    std::set<Text> encoders;
    try { encoders = listEncoders(ffmpeg, cancel); }
    catch (const Error&) { return hardware; }
    for (const Text codec : {L"h264", L"hevc", L"av1", L"vp9"}) {
        for (const Text suffix : {L"_nvenc", L"_qsv", L"_amf"}) {
            const auto encoder = codec + suffix;
            if (!encoders.count(encoder)) continue;
            try {
                runProcess({ffmpeg, L"-hide_banner", L"-v", L"error", L"-xerror", L"-nostdin", L"-f", L"lavfi",
                    L"-i", L"color=size=640x360:rate=30,format=nv12", L"-frames:v", L"1", L"-c:v", encoder,
                    L"-b:v", L"2M", L"-f", L"null", L"-"}, cancel);
                hardware.emplace(codec, encoder);
                break;
            } catch (const Error& error) {
                if (issue && encoder == L"h264_nvenc") {
                    std::wsmatch version;
                    const std::wregex requirement(L"minimum required Nvidia driver for nvenc is ([0-9.]+)", std::regex::icase);
                    if (std::regex_search(error.message, version, requirement))
                        *issue = L"当前 FFmpeg 的 NVENC 需要 NVIDIA 驱动 " + version[1].str() +
                                 L" 或更新版本，可选择兼容当前驱动的 FFmpeg。";
                }
            }
        }
    }
    return hardware;
}

Text toolName(size_t index) { return index ? L"ffprobe" : L"ffmpeg"; }
Tools toolVersions(const Tools& tools, const Cancel& cancel) {
    Tools versions{};
    for (size_t i = 0; i < tools.size(); ++i) {
        if (tools[i].empty()) continue;
        try { versions[i] = readToolVersion(i, tools[i], cancel); }
        catch (const Error&) { versions[i] = L"未知"; }
    }
    return versions;
}
Tools validateTools(const Tools& entered, const Tools& saved, const Cancel& cancel, int selected) {
    Tools result{};
    const auto enteredPath = [&](size_t index) {
        const auto path = pathText(entered[index]);
        return path.empty() ? Text{} : fullPath(path);
    };
    if (selected < 0) {
        for (size_t i = 0; i < entered.size(); ++i) {
            const auto path = enteredPath(i);
            if (!path.empty() && !samePath(path, saved[i])) { selected = static_cast<int>(i); break; }
        }
    }
    Text rejectedSibling;
    if (selected >= 0) {
        const auto path = enteredPath(selected);
        if (!path.empty()) {
            result[selected] = validateTool(selected, path, cancel);
            const auto other = static_cast<size_t>(1 - selected);
            const auto sibling = join(parent(result[selected]), toolName(other) + L".exe");
            result[other] = tryTool(other, sibling, cancel);
            if (!result[other].empty()) return result;
            rejectedSibling = sibling;
        }
    }
    for (size_t i = 0; i < result.size(); ++i) {
        if (static_cast<int>(i) == selected) continue;
        const auto path = enteredPath(i);
        if (path.empty() || samePath(path, rejectedSibling)) continue;
        if (samePath(path, saved[i])) {
            if (isFile(path)) result[i] = path;
        } else result[i] = validateTool(i, path, cancel);
    }
    return result;
}
Tools startupTools(const Tools& configured, const Text& folder, const Cancel& cancel) {
    Tools result{};
    for (size_t i = 0; i < result.size(); ++i) {
        result[i] = tryTool(i, configured[i], cancel);
        if (result[i].empty()) result[i] = tryTool(i, join(folder, toolName(i) + L".exe"), cancel);
    }
    return result;
}
std::vector<Tools> searchToolSets(Tools configured, const Text& folder, const Cancel& cancel, const Status& status,
                                  const Progress& progress) {
    for (size_t i = 0; i < configured.size(); ++i) configured[i] = tryTool(i, configured[i], cancel);
    Args candidates;
    auto add = [&](const Text& value) { if (!value.empty()) candidates.push_back(value); };
    for (const auto& path : configured) if (!path.empty()) add(parent(path));
    add(folder);
    for (const auto& bundled : directories(join(folder, L"ffmpeg*"))) add(bundled);
    Text candidate;
    std::wistringstream path(environment(L"PATH"));
    while (std::getline(path, candidate, L';')) add(pathText(candidate));
    const auto local = environment(L"LOCALAPPDATA");
    const auto scoop = environment(L"SCOOP");
    const auto winGet = join(local, L"Microsoft\\WinGet");
    add(join(winGet, L"Links"));
    for (const auto& package : directories(join(winGet, L"Packages\\*ffmpeg*")))
        for (const auto& version : directories(join(package, L"*"))) add(version);
    if (!local.empty()) for (const auto& location : directories(join(local, L"ffmpeg*"))) add(location);
    for (const auto& base : {environment(L"ProgramFiles"), environment(L"ProgramW6432"), environment(L"ProgramFiles(x86)")}) {
        if (base.empty()) continue;
        for (const auto& location : directories(join(base, L"*ffmpeg*"))) add(location);
        for (const auto& package : directories(join(base, L"WinGet\\Packages\\*ffmpeg*")))
            for (const auto& version : directories(join(package, L"*"))) add(version);
        const auto managedWinGet = join(base, L"Microsoft\\WinGet");
        add(join(managedWinGet, L"Links"));
        for (const auto& package : directories(join(managedWinGet, L"Packages\\*ffmpeg*")))
            for (const auto& version : directories(join(package, L"*"))) add(version);
    }
    auto scoopRoot = scoop.empty() ? join(environment(L"USERPROFILE"), L"scoop") : scoop;
    for (const auto& package : directories(join(scoopRoot, L"apps\\ffmpeg*"))) add(join(package, L"current"));
    auto choco = environment(L"ChocolateyInstall");
    if (choco.empty()) choco = join(environment(L"ProgramData"), L"chocolatey");
    for (const auto& package : directories(join(choco, L"lib\\ffmpeg*")))
        for (const auto& version : directories(join(package, L"tools\\*"))) add(version);
    add(join(environment(L"SystemDrive") + L"\\", L"ffmpeg"));
    std::set<Text> visited;
    Args locations;
    for (const auto& candidate : candidates) {
        check(cancel);
        if (PathIsRelativeW(candidate.c_str())) continue;
        for (const auto& directory : {candidate, join(candidate, L"bin")}) {
            if (!isDirectory(directory)) continue;
            const auto path = fullPath(directory);
            if (visited.insert(lower(path)).second) locations.push_back(path);
        }
    }
    auto fallback = configured;
    std::vector<Tools> pairs;
    std::set<Tools> targets;
    for (size_t i = 0; i < locations.size(); ++i) {
        check(cancel);
        const auto& location = locations[i];
        status(L"正在搜索 FFmpeg / FFprobe（" + std::to_wstring(i + 1) + L"/" + std::to_wstring(locations.size()) + L"）");
        progress(100.0 * (i + 1) / locations.size());
        Tools pair{};
        for (size_t tool = 0; tool < configured.size(); ++tool) {
            const auto path = join(location, toolName(tool) + L".exe");
            pair[tool] = samePath(configured[tool], path) ? configured[tool] : tryTool(tool, path, cancel);
            if (fallback[tool].empty()) fallback[tool] = pair[tool];
        }
        if (complete(pair)) {
            const Tools key{{lower(fileTarget(pair[0])), lower(fileTarget(pair[1]))}};
            if (targets.insert(key).second) pairs.push_back(std::move(pair));
        }
    }
    if (pairs.empty() && (!fallback[0].empty() || !fallback[1].empty())) pairs.push_back(std::move(fallback));
    return pairs;
}

bool Program::hasVideo() const {
    return std::any_of(streams.begin(), streams.end(), [](const Stream& track) { return track.kind == L"video"; });
}
void Segments::addPlaylist(const Segments& other) {
    count += other.count;
    tsCount += other.tsCount;
    bytes += other.bytes;
    duration = std::max(duration, other.duration);
}
Text Segments::describe() const {
    if (!count) return L"数量未知的媒体片段";
    return std::to_wstring(count) + (count == tsCount ? L" 个 ts 文件" : L" 个媒体片段");
}
namespace {
Text durationText(double duration) {
    if (duration <= 0) return L"未知";
    const auto seconds = static_cast<long long>(std::round(duration));
    const auto hours = seconds / 3600, minutes = seconds / 60 % 60;
    if (!hours && !minutes) return std::to_wstring(seconds) + L" 秒";
    std::wostringstream text;
    text << std::setfill(L'0');
    if (hours) text << std::setw(2) << hours << L':';
    text << std::setw(2) << minutes << L':' << std::setw(2) << seconds % 60;
    return text.str();
}
Text sizeText(unsigned long long bytes) {
    if (bytes < 10000) {
        auto digits = std::to_wstring(bytes);
        if (digits.size() == 4) digits.insert(1, L",");
        return digits + L" Bytes";
    }
    const wchar_t* units[] = {L"KB", L"MB", L"GB", L"TB", L"PB"};
    unsigned long long scale = 1024;
    for (size_t index = 0; ; ++index, scale *= 1024) {
        const auto hundredths = (bytes / scale) * 100 + ((bytes % scale) * 100 + scale / 2) / scale;
        if (hundredths < 100000 || index == 4) {
            std::wostringstream text;
            text << hundredths / 100 << L'.' << std::setfill(L'0') << std::setw(2) << hundredths % 100
                 << L' ' << units[index];
            return text.str();
        }
    }
}
Text unitValue(long long value, const Text& unit) {
    return value > 0 ? std::to_wstring(value) + unit : L"未知";
}
Text frameRateText(double rate) {
    if (rate <= 0) return L"未知";
    std::wostringstream text;
    text.imbue(std::locale::classic());
    text << std::fixed << std::setprecision(3) << rate;
    auto value = text.str();
    value.erase(value.find_last_not_of(L'0') + 1);
    if (value.back() == L'.') value.pop_back();
    return value;
}
Text channelText(const Stream& stream) {
    if (stream.channels == 1) return L"单声道";
    if (stream.channels == 2) return L"双声道";
    if (stream.channels == 6 && starts(stream.channelLayout, L"5.1")) return L"5.1";
    return unitValue(stream.channels, L" 声道");
}
}
Text describeMedia(double duration, unsigned long long bytes, bool knownSize, const std::vector<Stream>& streams,
                   const Text& prefix, double elapsed) {
    auto summary = prefix + L"视频总时长：" + durationText(duration) + L"，文件大小：" +
        (knownSize ? sizeText(bytes) : L"未知");
    if (elapsed >= 0) summary += L"，导出用时：" + (elapsed == 0 ? L"0 秒" : durationText(elapsed));
    summary += L"。";
    Text videoDetails, audioDetails;
    for (const auto& stream : streams) {
        const bool video = stream.kind == L"video";
        if (!video && stream.kind != L"audio") continue;
        auto codec = stream.codec.empty() ? Text(L"未知") : stream.codec;
        std::transform(codec.begin(), codec.end(), codec.begin(), [](wchar_t ch) { return static_cast<wchar_t>(towupper(ch)); });
        if (codec == L"H264") codec = L"H.264";
        if (codec == L"HEVC") codec = L"H.265 / HEVC";
        const auto rate = stream.measuredBitRate > 0 ? stream.measuredBitRate : stream.bitRate;
        const auto bitrate = unitValue(rate > 0 ? std::max(1LL, (rate + 500) / 1000) : 0, L" Kbps");
        auto& details = video ? videoDetails : audioDetails;
        details += L"\r\n";
        if (video) {
            const auto resolution = stream.width > 0 && stream.height > 0 ?
                std::to_wstring(stream.width) + L"×" + std::to_wstring(stream.height) : L"未知";
            details += L"视频格式：" + codec + L"，分辨率：" + resolution + L"，帧率：" +
                frameRateText(stream.frameRate) + L"，码率：" + bitrate + L"。";
        } else {
            details += L"音频格式：" + codec + L"，声道：" + channelText(stream) +
                L"，采样率：" + unitValue(stream.sampleRate, L" Hz") + L"，比特率：" + bitrate + L"。";
        }
    }
    return summary + videoDetails + audioDetails;
}

Analysis::Analysis(const Text& source, const Tools& tools, const Cancel& cancel, const Progress& progress) : tools_(tools) {
    Playlist playlist(scratch_.path, resources_, cancel);
    const auto prepared = playlist.prepare(fullPath(source));
    prepared_ = prepared;
    if (progress) progress(20);
    probeInput_ = inputOptions(tools_[1], prepared, cancel);
    auto previewInput = probeInput_;
    previewInput.back() = previewPath(prepared);
    double probeDuration = 0;
    auto probePrograms = [&](const Args& input) {
        Args command{tools_[1], L"-v", L"error"};
        append(command, input);
        append(command, {L"-show_entries",
            L"program=program_id:program_tags=variant_bitrate:" + streamFields + L":stream_tags=language:format=duration",
            L"-of", L"default"});
        parseProbe(runProcess(command, cancel), programs, probeDuration);
    };
    try { probePrograms(previewInput); }
    catch (const Error&) { /* Retry uncommon inputs whose opening segments are insufficient. */ }
    bool previewReady = !programs.empty();
    for (const auto& program : programs) for (const auto& track : program.streams) {
        if ((track.kind == L"video" && (track.codec.empty() || !track.width || !track.height)) ||
            (track.kind == L"audio" && (track.codec.empty() || !track.sampleRate || !track.channels)))
            previewReady = false;
    }
    if (!previewReady) {
        programs.clear();
        probePrograms(probeInput_);
    }
    if (programs.empty()) throw Error{L"播放列表中没有可导出的音轨或视频。"};
    for (auto& program : programs) {
        program.segments = playlist.programSegments(prepared, program.id);
        duration = std::max(duration, program.segments.duration);
    }
    if (!duration && !previewReady) duration = probeDuration;
    if (progress) progress(40);
    std::map<int, long long> rates;
    if (duration > 0 && duration <= 60.000001) {
        try {
            rates = rates_ = measureRates(cancel, probeInput_);
            measured_ = true;
        }
        catch (const Error&) { /* Retain probe-reported rates if the scan fails. */ }
    } else if (duration > 60) {
        const auto windows = rateWindows(duration);
        auto sampleInput = probeInput_;
        sampleInput.back() = samplePath(prepared);
        std::map<int, std::pair<double, size_t>> totals;
        size_t sampledCount = 0;
        for (const auto& window : windows) {
            try {
                playlist.prepareSample(prepared, window, duration);
                for (const auto& rate : measureRates(cancel, sampleInput, window.length)) {
                    totals[rate.first].first += rate.second;
                    ++totals[rate.first].second;
                }
            } catch (const Error&) { /* An incomplete set falls back to the probe-reported rate. */ }
            ++sampledCount;
            if (progress) progress(40 + 55.0 * sampledCount / windows.size());
        }
        for (const auto& total : totals)
            if (total.second.second == windows.size())
                rates[total.first] = static_cast<long long>(std::round(total.second.first / windows.size()));
    }
    for (auto& program : programs) for (auto& track : program.streams) {
        const auto rate = rates.find(track.index);
        if (rate != rates.end()) track.measuredBitRate = rate->second;
    }
    discontinuous_ = playlist.discontinuous;
    if (playlist.snapshot) warning += L"播放列表尚未结束，导出当前本地快照。 ";
    if (playlist.partial) warning += L"低延迟 HLS 仅导出完整片段。";
    if (progress) progress(100);
}

std::map<int, long long> Analysis::measureRates(const Cancel& cancel, const Args& input, double limit) {
    const bool sampled = limit > 0;
    struct PacketStats {
        long long bytes = 0;
        double duration = 0, first = 0, last = 0;
        size_t timestamps = 0;
        bool untimed = false;
    };
    std::map<int, PacketStats> stats;
    std::map<int, double> programTime;
    for (const auto& program : programs) for (const auto& track : program.streams)
        programTime[track.index] = std::max(programTime[track.index], program.segments.duration);
    Args command{tools_[1], L"-v", L"error"};
    if (sampled) {
        std::wostringstream interval;
        interval.imbue(std::locale::classic());
        interval << L"%+" << limit;
        append(command, {L"-read_intervals", interval.str()});
    }
    append(command, input);
    append(command, {L"-show_packets", L"-show_entries", L"packet=stream_index,duration_time,dts_time,size", L"-of", L"compact=p=0"});
    Scratch output;
    const auto path = join(output.path, L"packets.txt");
    // Avoid throttling FFprobe on the GUI process's polled stdout pipe.
    append(command, {L"-o", path});
    runProcess(command, cancel);
    std::ifstream listing(path.c_str(), std::ios::binary);
    if (!listing) throw Error{L"无法读取 FFprobe 的码率统计。"};
    std::string line;
    while (std::getline(listing, line)) {
        check(cancel);
        std::string field;
        std::istringstream parts(line);
        int id = -1;
        long long bytes = 0;
        double seconds = 0;
        double timestamp = 0;
        bool hasTimestamp = false;
        while (std::getline(parts, field, '|')) {
            if (field.compare(0, 13, "stream_index=") == 0) id = atoi(field.c_str() + 13);
            if (field.compare(0, 5, "size=") == 0) bytes = _atoi64(field.c_str() + 5);
            if (field.compare(0, 14, "duration_time=") == 0) seconds = atof(field.c_str() + 14);
            if (sampled && field.compare(0, 9, "dts_time=") == 0) {
                const auto start = field.c_str() + 9;
                char* end = nullptr;
                timestamp = strtod(start, &end);
                hasTimestamp = end != start && std::isfinite(timestamp);
            }
        }
        if (id < 0 || bytes <= 0) continue;
        auto& track = stats[id];
        track.bytes += bytes;
        track.duration += std::max(0.0, seconds);
        track.untimed = track.untimed || seconds <= 0;
        if (hasTimestamp) {
            track.first = track.timestamps ? std::min(track.first, timestamp) : timestamp;
            track.last = track.timestamps ? std::max(track.last, timestamp) : timestamp;
            ++track.timestamps;
        }
    }
    std::map<int, long long> rates;
    for (const auto& item : stats) {
        const auto& track = item.second;
        double seconds = track.duration;
        if (track.untimed) {
            if (sampled) {
                seconds = track.timestamps > 1 ?
                    (track.last - track.first) * track.timestamps / (track.timestamps - 1) : 0;
            } else {
                const auto fallback = programTime[item.first] > 0 ? programTime[item.first] : duration;
                if (fallback > 0) seconds = fallback;
            }
        }
        if (seconds > 0) rates[item.first] = static_cast<long long>(std::round(track.bytes * 8.0 / seconds));
    }
    return rates;
}

Args Analysis::trackOptions(const std::vector<Stream>& streams, const Settings* requested, const Cancel& cancel,
                            const Status& status, const ExportOptions& strategy, bool quick) {
    Args options;
    std::map<Text, int> indexes;
    static const std::map<Text, Args> candidates = {
        {L"av1", {L"libsvtav1", L"libaom-av1", L"librav1e"}}, {L"h264", {L"libx264", L"libopenh264", L"h264_mf"}},
        {L"hevc", {L"libx265", L"hevc_mf"}}, {L"vp9", {L"libvpx-vp9"}}, {L"vp8", {L"libvpx"}},
        {L"mp3", {L"libmp3lame", L"libshine"}}, {L"opus", {L"libopus", L"opus"}}, {L"vorbis", {L"libvorbis", L"vorbis"}}
    };
    const Settings original;
    const auto& settings = requested ? *requested : original;
    for (const auto& stream : streams) {
        const bool video = stream.kind == L"video";
        if (!video && stream.kind != L"audio") continue;
        const auto selector = Text(video ? L":v:" : L":a:") + std::to_wstring(indexes[stream.kind]++);
        const auto& selectedCodec = video ? settings.video : settings.audio;
        const auto codec = selectedCodec.empty() ? stream.codec : selectedCodec;
        const auto rate = video ? settings.videoRate : settings.audioRate;
        const bool unchanged = !rate && (video ? settings.width == 0 && settings.fps.empty() :
                                                !settings.sampleRate && settings.channels == stream.channels);
        if (!requested || (codec == stream.codec && (unchanged || (quick && settings.h264AacPreset)))) {
            if (quick) append(options, {L"-c" + selector, L"copy"});
            continue;
        }
        if (encoders_.empty()) encoders_ = listEncoders(tools_[0], cancel);
        const auto available = candidates.count(codec) ? candidates.at(codec) : Args{codec};
        const auto software = std::find_if(available.begin(), available.end(), [&](const Text& name) { return encoders_.count(name) != 0; });
        const auto hardware = video ? strategy.hardware.find(codec) : strategy.hardware.end();
        const bool accelerated = hardware != strategy.hardware.end();
        if (!accelerated && software == available.end()) throw Error{L"当前 FFmpeg 缺少编码器。 " + codec};
        const auto& encoder = accelerated ? hardware->second : *software;
        append(options, {L"-c" + selector, encoder});
        if (codec != L"alac" && codec != L"flac") {
            long long bitrate = rate * 1000LL;
            if (!bitrate && quick) {
                bitrate = stream.measuredBitRate > 0 ? stream.measuredBitRate : stream.bitRate;
            } else if (!bitrate) {
                if (!measured_) {
                    status(L"正在测量原始音视频码率…");
                    rates_ = measureRates(cancel, probeInput_);
                    measured_ = true;
                }
                bitrate = rates_.count(stream.index) ? rates_.at(stream.index) : stream.bitRate;
                if (!bitrate) throw Error{L"无法测量原始码率，请指定目标码率。"};
            }
            if (bitrate > 0) append(options, {L"-b" + selector, std::to_wstring(bitrate)});
        }
        if (video) {
            append(options, {L"-fps_mode" + selector, settings.fps.empty() ? L"passthrough" : L"cfr"});
            if (!settings.fps.empty()) append(options, {L"-r" + selector, settings.fps});
            if (settings.width && settings.height) {
                auto w = std::to_wstring(settings.width), h = std::to_wstring(settings.height);
                append(options, {L"-filter" + selector,
                    L"scale=w='max(2,trunc(min(" + w + L"," + h + L"*dar)/2)*2)':h='max(2,trunc(min(" +
                    h + L"," + w + L"/dar)/2)*2)',setsar=1,pad=" + w + L":" + h + L":(ow-iw)/2:(oh-ih)/2"});
            }
            const auto preset = strategy.preset.empty() && quick ? Text(L"veryfast") : strategy.preset;
            if (!preset.empty()) applyPreset(options, encoder, selector, preset);
            else if (encoder == L"libx264") append(options, {L"-preset" + selector, L"fast"});
            else if (encoder == L"libsvtav1") append(options, {L"-preset" + selector, L"8"});
            else if (encoder == L"libaom-av1") append(options, {L"-cpu-used" + selector, L"6"});
            if (encoder == L"libx265") append(options, {L"-x265-params" + selector, L"log-level=0"});
            if (accelerated) append(options, {L"-pix_fmt" + selector, L"nv12"});
            else if (codec == L"h264" || codec == L"av1" || codec == L"hevc" || codec == L"mpeg4" || codec == L"vp9")
                append(options, {L"-pix_fmt" + selector, L"yuv420p"});
        } else {
            const auto sampleRate = settings.sampleRate ? settings.sampleRate : stream.sampleRate;
            append(options, {L"-ch_layout" + selector, settings.channels == 6 ? L"5.1" : settings.channels == 1 ? L"mono" : L"stereo"});
            if (sampleRate) append(options, {L"-ar" + selector, std::to_wstring(sampleRate)});
        }
    }
    return options;
}

Text Analysis::exportMp4(const Text& output, size_t program, const Settings* settings, Collision collision,
                         const Cancel& cancel, const Status& status, const Progress& progress, MediaInfo* details,
                         const ExportOptions& strategy) {
    return writeMp4(output, program, settings, collision, cancel, status, progress, details, strategy, false);
}

Text Analysis::fastExportMp4(const Text& output, size_t program, const Settings* settings, Collision collision,
                             const Cancel& cancel, const Status& status, const Progress& progress, MediaInfo* details,
                             const ExportOptions& strategy) {
    const auto manifest = programs.size() == 1 ? concatManifest(prepared_, cancel) : Text{};
    return writeMp4(output, program, settings, collision, cancel, status, progress, details, strategy, true, manifest);
}

Text Analysis::writeMp4(const Text& output, size_t program, const Settings* settings, Collision collision,
                         const Cancel& cancel, const Status& status, const Progress& progress, MediaInfo* details,
                         const ExportOptions& strategy, bool quick, const Text& concat) {
    const auto started = std::chrono::steady_clock::now();
    const auto destination = fullPath(output);
    if (collision != Collision::Numbered && resources_.count(lower(destination))) throw Error{L"输出路径是输入文件。"};
    if (collision == Collision::Exclusive && exists(destination)) throw Error{L"输出文件已存在。"};
    std::vector<Stream> streams;
    for (const auto& track : programs.at(program).streams)
        if (track.kind == L"video" || track.kind == L"audio" ||
            (track.kind == L"subtitle" && (track.codec == L"webvtt" || track.codec == L"mov_text")))
            streams.push_back(track);
    const bool compatiblePreset = settings && settings->h264AacPreset && programs.at(program).hasVideo() &&
        std::any_of(streams.begin(), streams.end(), [](const Stream& track) { return track.kind == L"audio"; }) &&
        std::all_of(streams.begin(), streams.end(), [](const Stream& track) {
            return track.kind == L"video" ? track.codec == L"h264" : track.kind != L"audio" || track.codec == L"aac";
        });
    const auto options = trackOptions(streams, compatiblePreset ? nullptr : settings, cancel, status, strategy, quick);
    Scratch temporary(parent(destination));
    const auto file = join(temporary.path, L"export.mp4");
    const auto segmentDuration = programs.at(program).segments.duration;
    const auto expectedDuration = segmentDuration > 0 ? segmentDuration : duration;
    auto render = [&](const Args& input, bool joining) {
        Args command{tools_[0], L"-hide_banner", L"-loglevel", L"error", L"-nostdin", L"-y", L"-progress", L"pipe:1", L"-nostats"};
        if (joining || !discontinuous_) command.push_back(L"-xerror");
        append(command, input);
        std::map<Text, int> indexes;
        for (const auto& track : streams) {
            const auto selector = joining ? track.kind.substr(0, 1) + L":" + std::to_wstring(indexes[track.kind]++) :
                                           std::to_wstring(track.index);
            append(command, {L"-map", L"0:" + selector});
        }
        if (!quick) append(command, {L"-c", L"copy"});
        append(command, {L"-c:s", L"mov_text"});
        append(command, options);
        append(command, {L"-movflags", L"+faststart", file});
        runProcess(command, cancel, [&](const std::string& line) {
            if (expectedDuration > 0 && line.compare(0, 12, "out_time_us=") == 0)
                progress(std::max(0.0, std::min(99.9, _atoi64(line.c_str() + 12) * 0.0001 / expectedDuration)));
        });
        if (!isFile(file) || !fileSize(file)) throw Error{L"未生成有效 MP4。"};
    };
    bool joined = false;
    if (!concat.empty()) {
        const auto list = join(temporary.path, L"exprt_ts_list.txt");
        status(L"正在快速导出 MP4（TS concat）…");
        try {
            writeNewFile(list, utf8(concat));
            render({L"-protocol_whitelist", L"file", L"-f", L"concat", L"-safe", L"0", L"-i", list}, true);
            joined = true;
        } catch (const Error&) { status(L"TS 拼接未通过，正在使用 HLS 播放列表重试…"); }
    }
    if (!joined) {
        if (concat.empty()) status(quick ? L"正在快速导出 MP4（HLS）…" : L"正在导出 MP4…");
        if (ffmpegInput_.empty()) ffmpegInput_ = inputOptions(tools_[0], prepared_, cancel);
        render(ffmpegInput_, false);
    }
    if (details) {
        *details = MediaInfo();
        details->bytes = fileSize(file);
        try {
            std::vector<Program> unused;
            const auto probe = runProcess({tools_[1], L"-v", L"error", L"-show_entries", streamFields + L":format=duration",
                                          L"-of", L"default", file}, cancel);
            parseProbe(probe, unused, details->duration, &details->streams);
        } catch (const Error&) { /* A metadata failure does not discard the completed export. */ }
    }
    for (unsigned index = 1; ; ++index) {
        check(cancel);
        const auto path = collision == Collision::Numbered ? numberedPath(destination, index) : destination;
        if (collision == Collision::Numbered && exists(path)) continue;
        if (MoveFileExW(file.c_str(), path.c_str(), collision == Collision::Replace ? MOVEFILE_REPLACE_EXISTING : 0)) {
            if (details) {
                try { details->bytes = fileSize(path); }
                catch (const Error&) { /* Retain the measured size of the same file before publication. */ }
                details->elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count();
            }
            return path;
        }
        const auto error = GetLastError();
        if (collision != Collision::Numbered || (error != ERROR_ALREADY_EXISTS && error != ERROR_FILE_EXISTS))
            throw Error{L"无法保存输出文件（Windows 错误 " + std::to_wstring(error) + L"）。"};
    }
}
}
