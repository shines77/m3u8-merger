#pragma once
#include "win.h"
#include <array>
#include <map>
#include <set>

namespace merger {
using Tools = std::array<Text, 2>;
using Status = std::function<void(const Text&)>;
using Progress = std::function<void(double)>;
using HardwareEncoders = std::map<Text, Text>;
const Args& encoderPresets();
HardwareEncoders detectHardwareEncoders(const Text& ffmpeg, const Cancel&, Text* issue = nullptr);
Text toolName(size_t index);
Tools toolVersions(const Tools&, const Cancel&);
Tools validateTools(const Tools& entered, const Tools& saved, const Cancel&, int selected = -1);
Tools startupTools(const Tools& configured, const Text& folder, const Cancel&);
std::vector<Tools> searchToolSets(Tools configured, const Text& folder, const Cancel&, const Status&, const Progress&);

struct Stream {
    int index = 0, width = 0, height = 0, channels = 0, sampleRate = 0;
    long long bitRate = 0, measuredBitRate = 0;
    double frameRate = 0;
    Text codec, kind, language, channelLayout;
};
struct Segments {
    size_t count = 0, tsCount = 0;
    unsigned long long bytes = 0;
    double duration = 0;
    void addPlaylist(const Segments&);
    Text describe() const;
};
struct MediaInfo {
    std::vector<Stream> streams;
    double duration = 0, elapsed = -1;
    unsigned long long bytes = 0;
};
Text describeMedia(double duration, unsigned long long bytes, bool knownSize, const std::vector<Stream>&,
                   const Text& prefix = {}, double elapsed = -1);
struct Program {
    int id = 0, bitrate = 0;
    std::vector<Stream> streams;
    Segments segments;
    bool hasVideo() const;
};
struct Settings {
    Text video, audio, fps;
    int width = 0, height = 0, videoRate = 0, audioRate = 0, sampleRate = 0, channels = 2;
    bool h264AacPreset = false;
};
enum class Collision { Exclusive, Replace, Numbered };
struct ExportOptions {
    Text preset;
    HardwareEncoders hardware;
};

class Analysis {
public:
    Analysis(const Text& source, const Tools&, const Cancel&, const Progress& = {});
    Text exportMp4(const Text& output, size_t program, const Settings*, Collision, const Cancel&, const Status&,
                   const Progress&, MediaInfo* details = nullptr, const ExportOptions& = {});
    Text fastExportMp4(const Text& output, size_t program, const Settings*, Collision, const Cancel&, const Status&,
                       const Progress&, MediaInfo* details = nullptr, const ExportOptions& = {});
    std::vector<Program> programs;
    Text warning;
    double duration = 0;
private:
    Scratch scratch_;
    Tools tools_;
    Text prepared_;
    Args ffmpegInput_, probeInput_;
    std::set<Text> resources_;
    bool discontinuous_ = false, measured_ = false;
    std::map<int, long long> rates_;
    std::set<Text> encoders_;
    std::map<int, long long> measureRates(const Cancel&, const Args& input, double limit = 0);
    Args trackOptions(const std::vector<Stream>&, const Settings*, const Cancel&, const Status&, const ExportOptions&, bool quick);
    Text writeMp4(const Text&, size_t, const Settings*, Collision, const Cancel&, const Status&, const Progress&,
                  MediaInfo*, const ExportOptions&, bool quick, const Text& concat = {});
};
}
