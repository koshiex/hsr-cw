// Recognize Russian/English text in a PNG with the macOS Vision framework.
// Usage: ocr IMAGE  ->  one line per text box: "x y w h<TAB>text" in image pixels, top-left origin.
import AppKit
import Vision

guard CommandLine.arguments.count == 2,
      let image = NSImage(contentsOfFile: CommandLine.arguments[1]),
      let cgImage = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    FileHandle.standardError.write("usage: ocr IMAGE\n".data(using: .utf8)!)
    exit(2)
}

let width = Double(cgImage.width)
let height = Double(cgImage.height)
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["ru-RU", "en-US"]
request.usesLanguageCorrection = false

do {
    try VNImageRequestHandler(cgImage: cgImage).perform([request])
} catch {
    FileHandle.standardError.write("ocr failed: \(error)\n".data(using: .utf8)!)
    exit(1)
}

for observation in request.results ?? [] {
    guard let text = observation.topCandidates(1).first?.string else { continue }
    let box = observation.boundingBox
    let x = Int(box.minX * width)
    let y = Int((1 - box.maxY) * height)
    print("\(x) \(y) \(Int(box.width * width)) \(Int(box.height * height))\t\(text)")
}
