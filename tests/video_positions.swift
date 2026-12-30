import AVFoundation
import Foundation

for name in CommandLine.arguments.dropFirst() {
    let asset = AVURLAsset(url: URL(fileURLWithPath: name))
    guard let track = asset.tracks(withMediaType: .video).first else {
        fputs("No video track: \(name)\n", stderr)
        exit(1)
    }
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA])
    reader.add(output)
    guard reader.startReading() else { exit(1) }
    var positions: [Int] = []
    var opacity: [Int] = []
    var redCounts: [Int] = []
    while let sample = output.copyNextSampleBuffer() {
        guard let pixel = CMSampleBufferGetImageBuffer(sample) else { continue }
        CVPixelBufferLockBaseAddress(pixel, .readOnly)
        let data = CVPixelBufferGetBaseAddress(pixel)!.assumingMemoryBound(to: UInt8.self)
        let width = CVPixelBufferGetWidth(pixel), height = CVPixelBufferGetHeight(pixel)
        let stride = CVPixelBufferGetBytesPerRow(pixel)
        var position = -1, reds = 0
        for rowIndex in 0..<height {
            for colIndex in 0..<width {
                let offset = rowIndex * stride + colIndex * 4
                if data[offset + 2] > 180 && data[offset + 1] < 90 && data[offset] < 90 {
                    reds += 1
                    if rowIndex == 30 && position < 0 { position = colIndex }
                }
            }
        }
        positions.append(position)
        redCounts.append(reds)
        if width > 30 && height > 120 { opacity.append(Int(data[120 * stride + 30 * 4 + 2])) }
        CVPixelBufferUnlockBaseAddress(pixel, .readOnly)
    }
    guard reader.status == .completed else {
        fputs("Video decode failed: \(String(describing: reader.error))\n", stderr)
        exit(1)
    }
    let report: [String: Any] = ["file": name, "frames": positions.count, "redPositions": positions, "opacitySamples": opacity, "redPixelCounts": redCounts]
    let encoded = try JSONSerialization.data(withJSONObject: report, options: [.sortedKeys])
    print(String(data: encoded, encoding: .utf8)!)
}
