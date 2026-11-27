import Foundation
import Vision
import AppKit

guard CommandLine.arguments.count > 1 else {
    exit(1)
}

for argIdx in 1..<CommandLine.arguments.count {
    let imgPath = CommandLine.arguments[argIdx]
    let url = URL(fileURLWithPath: imgPath)
    guard let img = NSImage(contentsOf: url),
          let cgImg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        continue
    }

    let request = VNRecognizeTextRequest { req, err in
        guard let observations = req.results as? [VNRecognizedTextObservation] else { return }
        var lines: [String] = []
        for obs in observations {
            if let top = obs.topCandidates(1).first, top.confidence >= 0.35 {
                lines.append(top.string)
            }
        }
        if CommandLine.arguments.count > 2 {
            print("===FILE:\(imgPath)===")
        }
        print(lines.joined(separator: " | "))
    }
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = true
    request.recognitionLanguages = ["en-US"]

    let handler = VNImageRequestHandler(cgImage: cgImg, options: [:])
    try? handler.perform([request])
}
