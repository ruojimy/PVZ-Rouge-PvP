using System;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;

class OmenOcr
{
    static async Task<string> Read(OcrEngine engine, string encoded)
    {
        using (var memory = new MemoryStream(Convert.FromBase64String(encoded)))
        using (var stream = memory.AsRandomAccessStream())
        {
            var decoder = await BitmapDecoder.CreateAsync(stream);
            using (var bitmap = await decoder.GetSoftwareBitmapAsync())
                return (await engine.RecognizeAsync(bitmap)).Text;
        }
    }

    static void Main()
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        var engine = OcrEngine.TryCreateFromUserProfileLanguages();
        if (engine == null) throw new InvalidOperationException("Windows OCR unavailable");
        string line;
        while ((line = Console.ReadLine()) != null)
        {
            var words = Array.ConvertAll(line.Split(' '), x => Read(engine, x).GetAwaiter().GetResult());
            Console.WriteLine(String.Join("\t", words));
        }
    }
}
