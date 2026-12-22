#if DEBUG
using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace PelicanApp;

/// <summary>Test hooks, absent from the published app. PELICAN_DEV=folder keeps data there and listens on this PC only.</summary>
sealed class Dev
{
    readonly App app; readonly string dir;
    public Dev(App app, string dir) { this.app = app; this.dir = dir; }

    /// <summary>Every error, even handled ones, goes to errors.txt.</summary>
    public static void LogErrors(string dir)
    {
        var one = new object();
        AppDomain.CurrentDomain.FirstChanceException += (_, e) =>
        {
            var text = $"{DateTime.Now:HH:mm:ss.fff} {e.Exception.GetType().Name}: {e.Exception.Message} | {e.Exception.InnerException?.Message}\n    at {string.Join("\n    at ", (e.Exception.StackTrace ?? "").Split("   at ", StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Take(4))}\n";
            lock (one) try { File.AppendAllText(Path.Combine(dir, "errors.txt"), text); } catch (IOException) { }
        };
    }

    public async Task Run()
    {
        var window = app.Windows.OfType<MainWindow>().First();
        if (Environment.GetEnvironmentVariable("PELICAN_SHOTS") is { } shots) { await Shots(window, shots); return; }
        var one = new object();
        void Write() { lock (one) Store.WriteAtomic(Path.Combine(dir, "dev.json"), JsonSerializer.Serialize(new
        {
            link = app.Identity!.SetupLink(), host = app.Identity.Host, code = app.Pairing.Current?.Code, folder = app.Store.Folder,
            root = PemEncoding.WriteString("CERTIFICATE", app.Identity.RootDer), leaf = PemEncoding.WriteString("CERTIFICATE", app.Identity.Current().RawData),
        })); }
        app.Pairing.Changed += Write;
        window.BeginPairing();
        Write();
        while (!File.Exists(Path.Combine(dir, "stop"))) { if (File.Exists(Path.Combine(dir, "pair"))) { File.Delete(Path.Combine(dir, "pair")); window.BeginPairing(); } await Task.Delay(150); }
        app.Quit();
    }

    async Task Shots(MainWindow w, string to)
    {
        Directory.CreateDirectory(to);
        foreach (int size in new[] { 16, 20, 24, 32, 40, 48, 64, 128, 180, 256, 512 })
        {
            var v = new DrawingVisual();
            using (var c = v.RenderOpen()) c.DrawImage((ImageSource)app.Resources["PelicanIcon"], new Rect(0, 0, size, size));
            Save(v, size, size, 96, Path.Combine(to, $"icon-{size}.png"));
        }
        ((FrameworkElement)w.Content).SetResourceReference(System.Windows.Controls.Panel.BackgroundProperty, "Paper");
        foreach (bool dark in new[] { false, true })
        {
            app.ApplyTheme(dark);
            foreach (var view in new[] { "home", "pair" })
            {
                if (view == "pair") w.BeginPairing();
                await Task.Delay(400);
                var root = (FrameworkElement)w.Content; int W = (int)root.ActualWidth, H = (int)root.ActualHeight;
                Save(root, W, H, 144, Path.Combine(to, $"{view}-{(dark ? "dark" : "light")}.png"));
                if (view == "pair") typeof(MainWindow).GetMethod("ClosePairing", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance)!.Invoke(w, new object?[] { null, null });
            }
        }
        app.Quit();
    }

    static void Save(Visual v, int w, int h, double dpi, string file)
    {
        var b = new RenderTargetBitmap((int)(w * dpi / 96), (int)(h * dpi / 96), dpi, dpi, PixelFormats.Pbgra32);
        b.Render(v);
        var png = new PngBitmapEncoder(); png.Frames.Add(BitmapFrame.Create(b));
        using var f = File.Create(file); png.Save(f);
    }
}
#endif
