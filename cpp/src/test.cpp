#include "merger.h"
#include <algorithm>
#include <iostream>

using namespace merger;

int wmain(int argc, wchar_t** argv) {
    if (argc != 2) return 2;
    Cancel cancel{false};
    const Status status = [](const Text&) {};
    const Progress progress = [](double) {};
    try {
        const auto testedTools = environment(L"M3U8_TEST_FFMPEG_DIR");
        auto tools = startupTools({}, testedTools.empty() ? appDirectory() : testedTools, cancel);
        if (tools[0].empty() || tools[1].empty()) {
            if (!testedTools.empty()) throw Error{L"指定的测试工具目录未提供可运行的工具。"};
            const auto choices = searchToolSets(tools, appDirectory(), cancel, status, progress);
            if (!choices.empty()) tools = choices.front();
        }
        if (tools[0].empty() || tools[1].empty()) throw Error{L"测试需要 FFmpeg、FFprobe。"};
        Scratch output;
        const auto bytes = describeMedia(34, 9999, true, {});
        const auto kilobytes = describeMedia(83, 10000, true, {});
        const auto kilobyteLimit = describeMedia(1, 1023994, true, {});
        const auto megabytes = describeMedia(3661, 1048576, true, {});
        const auto gigabytes = describeMedia(1, 1073741824, true, {});
        if (bytes.find(L"34 秒，文件大小：9,999 Bytes") == Text::npos ||
            kilobytes.find(L"01:23，文件大小：9.77 KB") == Text::npos ||
            kilobyteLimit.find(L"文件大小：999.99 KB") == Text::npos ||
            megabytes.find(L"01:01:01，文件大小：1.00 MB") == Text::npos ||
            gigabytes.find(L"文件大小：1.00 GB") == Text::npos)
            throw Error{L"媒体时长或文件大小格式不正确。"};
        const auto audioOutput = join(output.path, L"index.mp4");
        writeFile(audioOutput, "original");
        std::vector<double> analysisProgress;
        Analysis first(join(argv[1], L"video-01\\index.m3u8"), tools, cancel,
            [&](double value) { analysisProgress.push_back(value); });
        if (first.programs[0].hasVideo()) throw Error{L"video-01 应只有音频。"};
        if (analysisProgress.size() < 6 || analysisProgress.back() != 100 ||
            !std::is_sorted(analysisProgress.begin(), analysisProgress.end()))
            throw Error{L"分析进度未按阶段递增至 100%。"};
        const auto& firstSegments = first.programs[0].segments;
        if (firstSegments.count != 23 || firstSegments.tsCount != 23 || !firstSegments.bytes || firstSegments.duration < 68)
            throw Error{L"video-01 输入片段统计不正确。"};
        MediaInfo audioDetails;
        const auto numbered = first.exportMp4(audioOutput, 0, nullptr, Collision::Numbered, cancel, status, progress, &audioDetails);
        if (filename(numbered) != L"index-001.mp4" || readFile(audioOutput) != "original")
            throw Error{L"递增另存未保留原文件。"};
        const auto firstInfo = runProcess({tools[1], L"-v", L"error", L"-show_entries", L"stream=codec_name",
                                            L"-of", L"csv=p=0", numbered}, cancel);
        if (firstInfo.find("aac") == std::string::npos) throw Error{L"video-01 输出缺少 AAC。"};
        const auto audioSummary = describeMedia(audioDetails.duration, audioDetails.bytes, true, audioDetails.streams);
        if (audioDetails.bytes != readFile(numbered).size() || audioSummary.find(L"音频格式：AAC") == Text::npos ||
            audioSummary.find(L"视频格式：") != Text::npos || audioSummary.back() != L'。')
            throw Error{L"video-01 输出媒体信息不正确。"};
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", numbered, L"-f", L"null", L"-"}, cancel);
        const auto videoOutput = join(output.path, L"index-h264.mp4");
        Analysis second(join(argv[1], L"video-02\\index.m3u8"), tools, cancel);
        const auto& secondProgram = second.programs[0];
        const auto& secondSegments = secondProgram.segments;
        const auto sourceSummary = describeMedia(secondSegments.duration, secondSegments.bytes, true, secondProgram.streams);
        long long measuredVideoRate = 0;
        for (const auto& track : secondProgram.streams)
            if (track.kind == L"video") measuredVideoRate = track.measuredBitRate;
        if (secondSegments.count != 1 || secondSegments.tsCount != 1 || secondSegments.duration != 4 ||
            sourceSummary.find(L"视频格式：AV1，分辨率：1920×1080，帧率：30，码率：") == Text::npos ||
            measuredVideoRate <= 0 ||
            sourceSummary.find(L" Kbps。\r\n音频格式：AAC") == Text::npos || sourceSummary.back() != L'。')
            throw Error{L"video-02 节目媒体信息不正确。"};
        Settings preset;
        preset.video = L"h264";
        preset.audio = L"aac";
        preset.h264AacPreset = true;
        MediaInfo videoDetails;
        second.exportMp4(videoOutput, 0, &preset, Collision::Exclusive, cancel, status, progress, &videoDetails);
        const auto info = runProcess({tools[1], L"-v", L"error", L"-show_entries",
            L"stream=codec_name,width,height,sample_rate,channels,avg_frame_rate:format=duration", L"-of", L"default", videoOutput}, cancel);
        const char* const presetFields[] = {"codec_name=h264", "codec_name=aac", "width=1920", "height=1080",
                                            "avg_frame_rate=30/1", "sample_rate=48000", "channels=2"};
        for (const auto expected : presetFields) {
            if (info.find(expected) == std::string::npos) {
                Error error{L"video-02 导出参数有误。 " + wide(info)};
                throw error;
            }
        }
        if (videoDetails.duration < 3.9 || videoDetails.duration > 4.2)
            throw Error{L"video-02 导出时长与单片段样例不符。 " + wide(info)};
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", videoOutput, L"-f", L"null", L"-"}, cancel);
        MediaInfo quickDetails;
        const auto quickOutput = join(output.path, L"quick.mp4");
        Text quickRoute;
        const Status rememberRoute = [&](const Text& message) { quickRoute = message; };
        second.fastExportMp4(quickOutput, 0, &preset, Collision::Exclusive, cancel, rememberRoute, progress, &quickDetails);
        const auto quickSummary = describeMedia(quickDetails.duration, quickDetails.bytes, true, quickDetails.streams,
                                               L"MP4 ", quickDetails.elapsed);
        const auto probedDuration = runProcess({tools[1], L"-v", L"error", L"-show_entries", L"format=duration",
                                              L"-of", L"default=nw=1:nk=1", quickOutput}, cancel);
        if (quickDetails.duration <= 0 || quickDetails.duration != std::stod(probedDuration) || quickDetails.elapsed < 0 ||
            quickDetails.bytes != readFile(quickOutput).size() || quickDetails.bytes == secondSegments.bytes ||
            quickSummary.find(L"视频格式：H.264") == Text::npos || quickSummary.find(L"音频格式：AAC") == Text::npos ||
            quickSummary.find(L"，导出用时：") == Text::npos || quickRoute.find(L"HLS") == Text::npos)
            throw Error{L"快速导出或输出文件统计不正确。"};
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", quickOutput, L"-f", L"null", L"-"}, cancel);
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
        second.fastExportMp4(customOutput, 0, &custom, Collision::Exclusive, cancel, status, progress);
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
        const auto tsPlaylist = join(output.path, L"genuine-ts.m3u8");
        runProcess({tools[0], L"-v", L"error", L"-f", L"lavfi", L"-i", L"testsrc2=size=96x64:rate=10",
                    L"-f", L"lavfi", L"-i", L"sine=frequency=500:sample_rate=48000", L"-t", L"3",
                    L"-c:v", L"mpeg2video", L"-g", L"10", L"-c:a", L"aac", L"-f", L"hls", L"-hls_time", L"1",
                    L"-hls_playlist_type", L"vod", L"-hls_segment_filename", join(output.path, L"片段's-%02d.ts"), tsPlaylist}, cancel);
        Analysis ts(tsPlaylist, tools, cancel);
        const auto tsOutput = join(output.path, L"concat.mp4");
        MediaInfo tsDetails;
        ts.fastExportMp4(tsOutput, 0, &preset, Collision::Exclusive, cancel, rememberRoute, progress, &tsDetails);
        if (quickRoute.find(L"TS concat") == Text::npos || tsDetails.duration < 2.9 || tsDetails.duration > 3.2 ||
            tsDetails.streams.size() != 2 || tsDetails.streams[0].codec != L"h264" ||
            tsDetails.streams[1].codec != L"aac" || tsDetails.streams[1].channels != 1)
            throw Error{L"快速导出未正确使用 concat 单独转码视频并保留单声道 AAC。 " + quickRoute};
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", tsOutput, L"-f", L"null", L"-"}, cancel);
        const auto packetHashes = [&](const Text& path, const Text& track) {
            return runProcess({tools[1], L"-v", L"error", L"-select_streams", track, L"-show_packets",
                L"-show_entries", L"packet=data_hash", L"-show_data_hash", L"sha256", L"-of", L"csv=p=0", path}, cancel);
        };
        const auto copiedAudio = join(output.path, L"source-audio.mp4");
        ts.exportMp4(copiedAudio, 0, nullptr, Collision::Exclusive, cancel, status, progress);
        const auto audioHashes = packetHashes(copiedAudio, L"a:0");
        if (audioHashes.empty() || audioHashes != packetHashes(tsOutput, L"a:0"))
            throw Error{L"快速导出转码视频时改变了应直接复制的 AAC 音频包。"};

        const auto h264Source = join(output.path, L"h264-mp2.m3u8");
        runProcess({tools[0], L"-v", L"error", L"-f", L"lavfi", L"-i", L"testsrc2=size=96x64:rate=10",
                    L"-f", L"lavfi", L"-i", L"sine=frequency=500:sample_rate=48000", L"-t", L"3",
                    L"-c:v", L"libx264", L"-g", L"10", L"-c:a", L"mp2", L"-f", L"hls", L"-hls_time", L"1", h264Source}, cancel);
        Analysis h264(h264Source, tools, cancel);
        const auto copiedVideo = join(output.path, L"source-video.mp4");
        h264.exportMp4(copiedVideo, 0, nullptr, Collision::Exclusive, cancel, status, progress);
        const auto newAudio = join(output.path, L"converted-audio.mp4");
        MediaInfo newAudioDetails;
        h264.fastExportMp4(newAudio, 0, &preset, Collision::Exclusive, cancel, status, progress, &newAudioDetails);
        const auto videoHashes = packetHashes(copiedVideo, L"v:0");
        if (videoHashes.empty() || videoHashes != packetHashes(newAudio, L"v:0") ||
            newAudioDetails.streams.size() != 2 || newAudioDetails.streams[1].codec != L"aac")
            throw Error{L"快速导出转码音频时改变了应直接复制的 H.264 视频包。"};
        // Decode on the MP4 time base without rounding fragment boundaries to whole frame intervals.
        runProcess({tools[0], L"-v", L"error", L"-xerror", L"-i", newAudio, L"-fps_mode", L"passthrough",
                    L"-enc_time_base", L"demux", L"-f", L"null", L"-"}, cancel);
        std::cout << (sizeof(void*) == 8 ? "x64" : "x86")
                  << ": AAC remux, numbered output, preset/custom transcode and decode verified.\n"
                  << info << '\n' << customInfo << '\n';
        return 0;
    } catch (const Error& error) {
        std::cerr << utf8(error.message) << '\n';
        return 1;
    }
}
