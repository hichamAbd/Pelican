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
            link = app.Identity!.SetupLink(), host = app.Identity.Host, receiving = app.Receiving, code = app.Pairing.Current?.Code, folder = app.Store.Folder,
            root = PemEncoding.WriteString("CERTIFICATE", app.Identity.RootDer), leaf = PemEncoding.WriteString("CERTIFICATE", app.Identity.Current().RawData),
        })); }
        app.Pairing.Changed += Write;
        window.BeginPairing();
        Write();
        while (!File.Exists(Path.Combine(dir, "stop"))) { if (File.Exists(Path.Combine(dir, "pair"))) { File.Delete(Path.Combine(dir, "pair")); window.BeginPairing(); }
            foreach (var state in new[] { "offline", "ready" }) if (File.Exists(Path.Combine(dir, state))) { await app.SetOffline(state == "offline"); Write(); File.Delete(Path.Combine(dir, state)); }
            await Task.Delay(150); }
        app.Quit();
    }

    /// <summary>Runs the words written in a file, one at a time, as if someone had clicked.</summary>
    public async Task Obey(string name)
    {
        var file = Path.Combine(dir, name);
        void Say(string what) => Store.WriteAtomic(Path.Combine(dir, name + ".said"), JsonSerializer.Serialize(new
        { what, pid = Environment.ProcessId, exe = Environment.ProcessPath, receiving = app.Receiving, folder = app.Store.Folder, startup = Installer.StartsWithWindows,
          update = app.Windows.OfType<MainWindow>().FirstOrDefault()?.UpdateText.Text }));
        Say("ready");
        while (true)
        {
            await Task.Delay(100);
            if (!File.Exists(file)) continue;
            string[] order;
            try { order = File.ReadAllText(file).Split('|'); File.Delete(file); } catch (IOException) { continue; }
            var w = app.Windows.OfType<MainWindow>().First();
            switch (order[0])
            {
                case "setup": await w.SetUp(); break;
                case "openfolder": app.OpenFolder(); break;
                case "folder": w.UseFolder(order[1]); break;
                case "startup-off": Installer.StartsWithWindows = false; break;
                case "offline": case "ready": await app.SetOffline(order[0] == "offline"); break;
                case "update": await w.Update(); break;
                case "uninstall": await w.Uninstall(); return;
                case "quit": app.Quit(); return;
            }
            Say(order[0]);
        }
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
        using (var ico = Application.GetResourceStream(new Uri("pack://application:,,,/assets/pelican.ico")).Stream)
        using (var icon = new System.Drawing.Icon(ico, 32, 32))
        using (var both = new System.Drawing.Bitmap(320, 160))
        {
            // Near the clock: ready and offline, on a light and on a dark taskbar.
            using (var g = System.Drawing.Graphics.FromImage(both))
            {
                g.Clear(System.Drawing.Color.FromArgb(238, 243, 250)); g.FillRectangle(System.Drawing.Brushes.Black, 160, 0, 160, 160);
                foreach (int x in new[] { 0, 160 }) { g.DrawImage(icon.ToBitmap(), x + 12, 48, 64, 64); g.DrawImage(App.Faded(icon).ToBitmap(), x + 84, 48, 64, 64); }
            }
            both.Save(Path.Combine(to, "tray.png"));
        }
        ((FrameworkElement)w.Content).SetResourceReference(System.Windows.Controls.Panel.BackgroundProperty, "Paper");
        foreach (bool dark in new[] { false, true })
        {
            app.ApplyTheme(dark);
            foreach (var view in new[] { "home", "offline", "settings", "pair" })
            {
                await app.SetOffline(view == "offline");
                if (view == "settings") w.OpenSettings(null, null);
                if (view == "pair") w.BeginPairing();
                await Task.Delay(400);
                var root = (FrameworkElement)w.Content; int W = (int)root.ActualWidth, H = (int)root.ActualHeight;
                Save(root, W, H, 144, Path.Combine(to, $"{view}-{(dark ? "dark" : "light")}.png"));
                if (view is "settings" or "pair") typeof(MainWindow).GetMethod(view == "pair" ? "ClosePairing" : "CloseSettings", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance)!.Invoke(w, new object?[] { null, null });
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
