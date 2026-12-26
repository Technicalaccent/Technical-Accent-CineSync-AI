using System;
using System.Collections.Generic;
using Windows.Graphics.Imaging;
using Windows.Media.FaceAnalysis;
using Windows.Storage.Streams;

// Stateless local Windows face detection. No images are written to disk.
class FaceProxy {
    static void Main() {
        var init = FaceDetector.CreateAsync(); while (init.Status == Windows.Foundation.AsyncStatus.Started) System.Threading.Thread.Sleep(2); var detector = init.GetResults();
        string line;
        while ((line = Console.ReadLine()) != null) {
            var parts = line.Split(' ');
            using (var data = new DataWriter()) {
                data.WriteBytes(Convert.FromBase64String(parts[2]));
                using (var image = SoftwareBitmap.CreateCopyFromBuffer(data.DetachBuffer(),
                    BitmapPixelFormat.Gray8, int.Parse(parts[0]), int.Parse(parts[1]))) {
                    var op = detector.DetectFacesAsync(image); while (op.Status == Windows.Foundation.AsyncStatus.Started) System.Threading.Thread.Sleep(2); var result = op.GetResults();
                    var boxes = new List<string>();
                    foreach (var item in result) {
                        var b = item.FaceBox;
                        boxes.Add(String.Join(",", b.X, b.Y, b.Width, b.Height));
                    }
                    Console.WriteLine("OK " + String.Join(";", boxes));
                }
            }
        }
    }
}

