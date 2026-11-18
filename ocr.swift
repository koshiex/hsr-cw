// Recognize Russian/English text in a PNG with the macOS Vision framework.
// Usage: ocr [--confidence] IMAGE. Default output stays "x y w h<TAB>text" in image pixels.
import AppKit
import CoreML
import Darwin
import Vision

let arguments = Array(CommandLine.arguments.dropFirst())
let scored = arguments.first == "--confidence"
guard arguments.count == (scored ? 2 : 1), let path = arguments.last,
      let image = NSImage(contentsOfFile: path),
      let cgImage = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    FileHandle.standardError.write("usage: ocr [--confidence] IMAGE\n".data(using: .utf8)!)
    exit(2)
}

let width = Double(cgImage.width)
let height = Double(cgImage.height)
func recognize(cpu: Bool) throws -> [VNRecognizedTextObservation] {
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["ru-RU", "en-US"]
    request.usesLanguageCorrection = false
    if cpu {
        if #available(macOS 14, *) {
            for (stage, devices) in try request.supportedComputeStageDevices {
                for case let .cpu(device) in devices {
                    request.setComputeDevice(.cpu(device), for: stage)
                    break
                }
            }
        } else {
            request.usesCPUOnly = true
        }
    }
    try VNImageRequestHandler(cgImage: cgImage).perform([request])
    return request.results ?? []
}

let observations: [VNRecognizedTextObservation]
let cpu = ProcessInfo.processInfo.environment["HSR_OCR_CPU"] == "1"
alarm(45)  // release the engine even if the CLI waiting for this helper is terminated
do {
    do {
        observations = try recognize(cpu: cpu)
    } catch where !cpu {
        FileHandle.standardError.write(Data("HSR_OCR_CPU_FALLBACK\n".utf8))
        observations = try recognize(cpu: true)
    }
} catch {
    FileHandle.standardError.write("ocr failed: \(error)\n".data(using: .utf8)!)
    exit(1)
}

for observation in observations {
    guard let candidate = observation.topCandidates(1).first else { continue }
    let box = observation.boundingBox
    let x = Int(box.minX * width)
    let y = Int((1 - box.maxY) * height)
    let score = scored ? " \(candidate.confidence)" : ""
    print("\(x) \(y) \(Int(box.width * width)) \(Int(box.height * height))\(score)\t\(candidate.string)")
}
