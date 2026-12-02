#include "merger.h"
#include <iostream>

using namespace merger;

int wmain(int argc, wchar_t** argv) {
    static_assert(sizeof(void*) == 4, "Win32 build required");
    if (argc != 2) return 2;
    Cancel cancel{false};
    const Status status = [](const Text&) {};
    const Progress progress = [](double) {};
    try {
        const auto testedTools = environment(L"M3U8_TEST_FFMPEG_DIR");
        auto tools = startupTools({}, testedTools.empty() ? appDirectory() : testedTools, cancel);
        if (tools[0].empty() || tools[1].empty()) {
            if (!testedTools.empty()) throw Error{L"指定的测试工具目录未提供可运行的工具。"};
            tools = searchTools(tools, appDirectory(), cancel, status, progress);
        }
        if (tools[0].empty() || tools[1].empty()) throw Error{L"测试需要 FFmpeg、FFprobe。"};
        Scratch output;
        const auto audioOutput = join(output.path, L"index.mp4");
        writeFile(audioOutput, "original");
        Analysis first(join(argv[1], L"video-01\\index.m3u8"), tools, cancel);
        if (first.programs[0].hasVideo()) throw Error{L"video-01 应只有音频。"};
        const auto numbered = first.exportMp4(audioOutput, 0, nullptr, Collision::Numbered, cancel, status, progress);
        if (filename(numbered) != L"index-001.mp4" || readFile(audioOutput) != "original")
            throw Error{L"递增另存未保留原文件。"};
        const auto firstInfo = runProcess({tools[1], L"-v", L"error", L"-show_entries", L"stream=codec_name",
                                            L"-of", L"csv=p=0", numbered}, cancel);
        if (firstInfo.find("aac") == std::string::npos) throw Error{L"video-01 输出缺少 AAC。"};
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", numbered, L"-f", L"null", L"-"}, cancel);
        const auto videoOutput = join(output.path, L"index-h264.mp4");
        Analysis second(join(argv[1], L"video-02\\index.m3u8"), tools, cancel);
        Settings preset;
        preset.video = L"h264";
        preset.audio = L"aac";
        second.exportMp4(videoOutput, 0, &preset, Collision::Exclusive, cancel, status, progress);
        const auto info = runProcess({tools[1], L"-v", L"error", L"-show_entries",
            L"stream=codec_name,width,height,sample_rate,channels,avg_frame_rate:format=duration", L"-of", L"default", videoOutput}, cancel);
        const char* const presetFields[] = {"codec_name=h264", "codec_name=aac", "width=1920", "height=1080",
                                            "avg_frame_rate=30/1", "sample_rate=48000", "channels=2", "duration=44."};
        for (const auto expected : presetFields) {
            if (info.find(expected) == std::string::npos) {
                Error error{L"video-02 导出参数有误。 " + wide(info)};
                throw error;
            }
        }
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", videoOutput, L"-f", L"null", L"-"}, cancel);
        Settings custom;
        custom.video = L"mpeg4";
        custom.width = 240;
        custom.height = 320;
        custom.fps = L"24000/1001";
        custom.videoRate = 850;
        custom.audio = L"mp3";
        custom.sampleRate = 44100;
        custom.audioRate = 96;
        custom.channels = 1;
        const auto customOutput = join(output.path, L"index-mpeg4.mp4");
        second.exportMp4(customOutput, 0, &custom, Collision::Exclusive, cancel, status, progress);
        const auto customInfo = runProcess({tools[1], L"-v", L"error", L"-show_entries",
            L"stream=codec_name,width,height,sample_rate,channels,avg_frame_rate", L"-of", L"default", customOutput}, cancel);
        const char* const customFields[] = {"codec_name=mpeg4", "codec_name=mp3", "width=240", "height=320",
                                             "avg_frame_rate=24000/1001", "sample_rate=44100", "channels=1"};
        for (const auto expected : customFields) {
            if (customInfo.find(expected) == std::string::npos) {
                Error error{L"自定义转码参数有误。 " + wide(customInfo)};
                throw error;
            }
        }
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", customOutput, L"-f", L"null", L"-"}, cancel);
        std::cout << "Win32: AAC remux, numbered output, preset/custom transcode and decode verified.\n"
                  << info << '\n' << customInfo << '\n';
        return 0;
    } catch (const Error& error) {
        std::cerr << utf8(error.message) << '\n';
        return 1;
    }
}
