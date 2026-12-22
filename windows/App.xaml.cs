using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media;
using System.Windows.Threading;
using Microsoft.Win32;
using Forms = System.Windows.Forms;

namespace PelicanApp;

public partial class App : Application
{
    static readonly string own = Installer.Test("PELICAN_HOME") is null ? "" : ".Test";
    public static readonly string RunningName = @"Local\Pelican.Running" + own, QuitSignal = @"Local\Pelican.Quit" + own, ShowSignal = @"Local\Pelican.Show" + own;

    public Store Store { get; private set; } = null!;
    public Pairing Pairing { get; } = new();
    public Identity? Identity { get; private set; }
    public string Problem { get; private set; } = "";
    public bool Receiving => receiver is not null;
    public Receiver? receiver;

    Mutex? running; MainWindow? window; Forms.NotifyIcon? tray;
    Forms.ToolStripItem? trayState; System.Drawing.Icon? iconReady, iconOffline;
    readonly SemaphoreSlim door = new(1, 1);   // opening and closing the port never overlap
    readonly List<Received> toAnnounce = new(); DispatcherTimer? announce; Action? onNoteClick;
    string? devDir = null;

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        if (e.Args.Contains(Installer.AllowSwitch)) { Shutdown(Installer.AllowNetwork()); return; }
        if (e.Args.Contains(Installer.ForgetSwitch)) { Shutdown(Installer.ForgetNetwork()); return; }
        if (e.Args.Contains(Installer.UpdateSwitch) && Updater.RunningNew) { Updater.Finish(); Shutdown(); return; }
#if DEBUG
        devDir = Environment.GetEnvironmentVariable("PELICAN_DEV");
        if (devDir is not null) Dev.LogErrors(devDir);
#endif
        ApplyTheme();
        SystemEvents.UserPreferenceChanged += (_, a) => { if (a.Category == UserPreferenceCategory.General) Dispatcher.Invoke(() => ApplyTheme()); };

        if (devDir is null && !Installer.RunningInstalled)
        {
            Store = new Store(Installer.DataDir);
            window = new MainWindow(this, PelicanApp.MainWindow.Mode.Install);
            window.Closed += (_, _) => Shutdown();
            window.Show();
#if DEBUG
            if (Installer.Test("PELICAN_HOME") is { } home) _ = new Dev(this, home).Obey("do-setup");
#endif
            return;
        }
        if (devDir is null)
        {
            running = new Mutex(false, RunningName);
            bool first;
            try { first = running.WaitOne(0); } catch (AbandonedMutexException) { first = true; }
            if (!first) { using var show = new EventWaitHandle(false, EventResetMode.AutoReset, ShowSignal); show.Set(); running.Dispose(); running = null; Shutdown(); return; }
            Listen(ShowSignal, ShowWindow);
            Listen(QuitSignal, Quit);
            _ = Task.Run(Updater.CleanUp);
        }
        Store = new Store(devDir ?? Installer.DataDir);
        MakeTray();
        await StartReceiving();
        if (!e.Args.Contains(Installer.QuietSwitch)) ShowWindow();
#if DEBUG
        if (devDir is not null) await new Dev(this, devDir).Run();
        else if (Installer.Test("PELICAN_HOME") is { } home) await new Dev(this, home).Obey("do");
#endif
    }

    /// <summary>Offline means the port is closed, not just ignored. False when the choice couldn't be saved for the next start.</summary>
    public async Task<bool> SetOffline(bool offline)
    {
        var write = Task.Run(() => Store.SetOffline(offline));
        if (offline) { Pairing.Close(); await StopReceiving(); Problem = ""; }   // the port closes even if saving has to wait
        bool kept = await write;
        if (!offline) await StartReceiving();
        ShowState();
        return kept;
    }

    void ShowState()
    {
        if (tray is not null)
        {
            tray.Icon = Receiving ? iconReady : iconOffline;
            tray.Text = "Pelican : " + L.T(Receiving ? "state.ready" : "state.offline").ToLower();
            trayState!.Text = L.T(Receiving ? "tray.offline" : "tray.ready");
            trayState.Visible = Installer.NetworkAllowed || devDir is not null;
        }
        window?.StateChangedByOwner();
    }

    public async Task StartReceiving()
    {
        await door.WaitAsync();
        try { await OpenDoor(); }
        finally { door.Release(); }
        ShowState();
    }

    async Task OpenDoor()
    {
        if (receiver is not null || Store.Offline || devDir is null && !Installer.NetworkAllowed) return;
        var file = Path.Combine(Store.Dir, "identity.json");
        Identity = Identity.Load(file) ?? await Task.Run(() => Identity.Create(file, Identity.CurrentHost()));
        Problem = Identity.Host == Identity.CurrentHost() ? "" : L.T("status.renamed", Identity.Host);
        var r = new Receiver(Store, Pairing, Identity);
        r.Started += i => Dispatcher.BeginInvoke(() => window?.Incoming(i));
        r.Progress += i => Dispatcher.BeginInvoke(() => window?.Incoming(i));
        r.Finished += (i, done) => Dispatcher.BeginInvoke(() => { window?.Landed(i); if (done is not null) Announce(done); });
        try { await r.Start(devDir is not null || Installer.Test("PELICAN_HOME") is not null); receiver = r; }
        catch (IOException) { Problem = L.T("status.port"); await r.DisposeAsync(); }
    }

    void ShowWindow()
    {
        if (window is null) { window = new MainWindow(this, PelicanApp.MainWindow.Mode.Normal); window.Closed += (_, _) => { window = null; Pairing.Close(); }; window.Show(); }
        if (window.WindowState == WindowState.Minimized) window.WindowState = WindowState.Normal;
        window.Activate();
    }

    void Listen(string name, Action act)
    {
        var signal = new EventWaitHandle(false, EventResetMode.AutoReset, name);
        ThreadPool.RegisterWaitForSingleObject(signal, (_, _) => Dispatcher.BeginInvoke(act), null, Timeout.Infinite, false);
    }

    void MakeTray()
    {
        var menu = new Forms.ContextMenuStrip();
        menu.Items.Add(L.T("tray.open"), null, (_, _) => ShowWindow());
        menu.Items.Add(L.T("openfolder"), null, (_, _) => OpenFolder());
        trayState = menu.Items.Add("", null, async (_, _) => await SetOffline(Receiving));
        menu.Items.Add(new Forms.ToolStripSeparator());
        menu.Items.Add(L.T("tray.quit"), null, (_, _) => Quit());
        tray = new Forms.NotifyIcon { Text = "Pelican", ContextMenuStrip = menu, Visible = devDir is null };
        using (var icon = GetResourceStream(new Uri("pack://application:,,,/assets/pelican.ico")).Stream) iconReady = new System.Drawing.Icon(icon, Forms.SystemInformation.SmallIconSize);
        iconOffline = Faded(iconReady);
        tray.Icon = iconOffline;
        tray.MouseClick += (_, a) => { if (a.Button == Forms.MouseButtons.Left) ShowWindow(); };
        tray.BalloonTipClicked += (_, _) => onNoteClick?.Invoke();
        announce = new DispatcherTimer(TimeSpan.FromSeconds(2.5), DispatcherPriority.Normal, (_, _) => Tell(), Dispatcher) { IsEnabled = false };
    }

    /// <summary>The same pelican in grey, so one look near the clock tells the state.</summary>
    internal static System.Drawing.Icon Faded(System.Drawing.Icon icon)
    {
        using var from = icon.ToBitmap();
        using var to = new System.Drawing.Bitmap(from.Width, from.Height);
        using var how = new System.Drawing.Imaging.ImageAttributes();
        how.SetColorMatrix(new System.Drawing.Imaging.ColorMatrix(new[] { new[] { .18f, .18f, .18f, 0, 0 }, new[] { .35f, .35f, .35f, 0, 0 }, new[] { .07f, .07f, .07f, 0, 0 }, new[] { 0, 0, 0, 1f, 0 }, new[] { .36f, .36f, .36f, 0, 1 } }));
        using (var g = System.Drawing.Graphics.FromImage(to)) g.DrawImage(from, new System.Drawing.Rectangle(0, 0, to.Width, to.Height), 0, 0, from.Width, from.Height, System.Drawing.GraphicsUnit.Pixel, how);
        return System.Drawing.Icon.FromHandle(to.GetHicon());   // made once, kept until Pelican closes
    }

    // Files sent together make one notification, not one each.
    void Announce(Received r) { toAnnounce.Add(r); announce!.Stop(); announce.Start(); }

    void Tell()
    {
        announce!.Stop();
        if (toAnnounce.Count == 0) return;
        var batch = toAnnounce.ToArray(); toAnnounce.Clear();
        onNoteClick = batch.Length == 1 ? () => Files.Open(batch[0].Path) : OpenFolder;
        tray!.ShowBalloonTip(5000, batch.Length == 1 ? batch[0].Name : L.T("note.many", batch.Length), L.T("note.one", batch[^1].Phone), Forms.ToolTipIcon.None);
    }

    public void OpenFolder() { Directory.CreateDirectory(Store.Folder); Files.OpenFolder(Store.Folder); }

    public async Task StopReceiving()
    {
        await door.WaitAsync();
        try
        {
            if (receiver is not { } r) return;
            receiver = null;
            await r.DisposeAsync();
        }
        finally { door.Release(); }
    }

    public async void Quit()
    {
        if (tray is not null) tray.Visible = false;
        await StopReceiving();
        running?.ReleaseMutex();
        Shutdown();
    }

    public void ApplyTheme(bool? force = null)
    {
        bool dark = force ?? Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1) is 0;
        void Set(string key, string light, string night) => Resources[key] = new SolidColorBrush((Color)ColorConverter.ConvertFromString(dark ? night : light));
        Set("Paper", "#EAF1F8", "#0E1A30"); Set("Card", "#FFFFFF", "#182846"); Set("Ink", "#14284B", "#EAF1F8"); Set("Muted", "#4A5F82", "#A3B5D1");
        Set("Line", "#C3D2E3", "#2F4469"); Set("Red", "#C8313A", "#F27A80"); Set("OnRed", "#FFFFFF", "#0E1A30"); Set("Hover", "#DCE7F2", "#24385E");
    }
}

public static class Files
{
    /// <summary>The final \ matters: asked for "Downloads\Pelican", Windows would rather start the Pelican.exe beside it.</summary>
    public static void OpenFolder(string folder) => Shell(Path.TrimEndingDirectorySeparator(folder) + Path.DirectorySeparatorChar);

    // Only documents open straight from a click. Anything that could run is shown in its folder instead.
    static readonly HashSet<string> Safe = new(StringComparer.OrdinalIgnoreCase) { ".jpg", ".jpeg", ".png", ".gif", ".heic", ".heif", ".webp", ".tif", ".tiff", ".bmp", ".dng", ".avif",
        ".mov", ".mp4", ".m4v", ".mp3", ".m4a", ".wav", ".aac", ".flac", ".caf", ".pdf", ".txt", ".csv", ".md", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".rtf", ".epub", ".zip" };

    public static bool Open(string path)
    {
        if (!File.Exists(path)) return false;
        if (Safe.Contains(Path.GetExtension(path))) Shell(path); else Show(path);
        return true;
    }

    public static bool Show(string path)
    {
        if (!File.Exists(path)) return false;
        Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{path}\""));
        return true;
    }

    static void Shell(string path)
    {
        try { Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }); }
        catch (System.ComponentModel.Win32Exception) { Show(path); }
    }
}
