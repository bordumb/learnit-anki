import AVFoundation
import XCTest
@testable import learnit_deck

/// The call behind the Transcribe button, run inside the app. It sends the clip to the transcription
/// provider, so it runs only when a clip is named:
/// `TEST_RUNNER_LEARNIT_WALKTHROUGH_CLIP=/path/clip.wav xcodebuild test -only-testing:…`.
/// `TEST_RUNNER_TRANSCRIPTION_VOCABULARY_PATH` turns on the optional vocabulary, as `.env` would.
final class TranscriptionPathTests: XCTestCase {
    func testTheTranscribeActionReturnsDraftTextForTheChosenClip() async throws {
        let environment = ProcessInfo.processInfo.environment
        try XCTSkipUnless(environment["LEARNIT_WALKTHROUGH_CLIP"] != nil, "Name a clip to run the live transcription.")
        let clip = URL(fileURLWithPath: environment["LEARNIT_WALKTHROUGH_CLIP"] ?? "")
        let project = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().path
        let clock = ContinuousClock()
        for repetition in 1...(environment["LEARNIT_WALKTHROUGH_REPETITIONS"].flatMap(Int.init) ?? 1) {
            let started = clock.now
            let draft = try await AppCLI.draftText(project: project, command: "transcribe", input: clip, language: "ja")
            let waited = clock.now - started
            XCTAssertFalse(draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            let record: [String: Any] = [
                "measure": "action_to_draft", "repetition": repetition, "draft": draft,
                "vocabulary": environment["TRANSCRIPTION_VOCABULARY_PATH"] != nil,
                "action_to_draft_ms": Int((Double(waited.components.seconds) * 1000
                                           + Double(waited.components.attoseconds) / 1e15).rounded()),
            ]
            try recordWalkthrough(record)
        }
    }
}

/// Appends one JSON line to the file named by `LEARNIT_WALKTHROUGH_LOG`, and prints it.
func recordWalkthrough(_ record: [String: Any]) throws {
    let line = try JSONSerialization.data(withJSONObject: record, options: [.sortedKeys]) + Data("\n".utf8)
    print("WALKTHROUGH \(String(decoding: line, as: UTF8.self))", terminator: "")
    guard let path = ProcessInfo.processInfo.environment["LEARNIT_WALKTHROUGH_LOG"] else { return }
    if !FileManager.default.fileExists(atPath: path) { FileManager.default.createFile(atPath: path, contents: nil) }
    let handle = try FileHandle(forWritingTo: URL(fileURLWithPath: path))
    defer { try? handle.close() }
    try handle.seekToEnd()
    try handle.write(contentsOf: line)
}

final class AudioClipTests: XCTestCase {
    func testRejectsInvalidRanges() {
        XCTAssertNil(AudioClip(start: -1, end: 3, duration: 10))
        XCTAssertNil(AudioClip(start: 2, end: 2, duration: 10))
        XCTAssertNil(AudioClip(start: 2, end: 11, duration: 10))
        XCTAssertNil(AudioClip(start: .nan, end: 5, duration: 10))
    }

    func testPodcastAndConversationExcerpts() async throws {
        let fixtures = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("data/golden/ja/audio/passages")
        for name in ["ja-gov-online-podcast-pets-qa.mp3", "ingcrowd-japanese-themed-dialogue01-extended.wav"] {
            let input = fixtures.appendingPathComponent(name)
            let measuredDuration = await AudioClip.duration(of: input)
            let duration = try XCTUnwrap(measuredDuration)
            let clip = try XCTUnwrap(AudioClip(start: 12.5, end: 19.3, duration: duration))
            XCTAssertEqual(clip.timestampLabel, "0:12.5–0:19.3")
            let output = try await clip.export(from: input)
            defer { try? FileManager.default.removeItem(at: output) }
            let audio = try AVAudioFile(forReading: output)
            let rate = audio.processingFormat.sampleRate
            XCTAssertEqual(Double(audio.length) / rate, 6.8, accuracy: 2 / rate)
        }
    }
}
