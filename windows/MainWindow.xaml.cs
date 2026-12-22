using System;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.VisualBasic.FileIO;

namespace PelicanApp;

public sealed class FileRow : INotifyPropertyChanged
{
    public string Path = ""; public Incoming? Source;
    public string Name { get; init; } = "";
    public string Detail { get; init; } = "";
    string right = "";
    public string Right { get => right; set { right = value; PropertyChanged?.Invoke(this, new(nameof(Right))); } }
    public Visibility Buttons => Source is null ? Visibility.Visible : Visibility.Collapsed;
    public string OpenText => L.T("open"); public string ShowText => L.T("show"); public string RecycleText => L.T("recycle");
    public event PropertyChangedEventHandler? PropertyChanged;
}

public sealed class PhoneRow
{
    public string Id = "";
    public string Name { get; init; } = "";
    public string Detail { get; init; } = "";
    public string RemoveText => L.T("phone.remove");
}

public partial class MainWindow : Window
{
    public enum Mode { Install, Normal }
    readonly App app; readonly Mode mode;
    readonly ObservableCollection<FileRow> files = new();
    readonly DispatcherTimer tick;
    bool pairing;

    public MainWindow(App app, Mode mode)
    {
        InitializeComponent();
        this.app = app; this.mode = mode;
        AddButton.Content = L.T("phone.add"); FolderButton.Content = L.T("openfolder"); CloseButton.Content = L.T("close");
        ReceivedTitle.Text = L.T("received"); ReceivedEmpty.Text = L.T("received.empty");
        PhonesTitle.Text = L.T("phones"); PhonesEmpty.Text = L.T("phones.empty");
        ScanTitle.Text = L.T("pair.scan"); ScanWhy.Text = L.T("pair.scan.why"); NameLabel.Text = L.T("pair.name"); CodeLabel.Text = L.T("pair.code");
        PhoneName.Text = "iPhone";
        Files.ItemsSource = files;
        tick = new DispatcherTimer(TimeSpan.FromSeconds(1), DispatcherPriority.Normal, (_, _) => ShowCode(), Dispatcher) { IsEnabled = false };
        app.Pairing.Changed += PairingChanged; app.Pairing.Paired += Paired;
        Closed += (_, _) => { app.Pairing.Changed -= PairingChanged; app.Pairing.Paired -= Paired; tick.Stop(); };
        Refresh();
    }

    void PairingChanged() => Dispatcher.BeginInvoke(ShowCode);
    void Paired(string name) => Dispatcher.BeginInvoke(() => { EndPairing(); Status.Text = L.T("pair.done", name); });

    public void Refresh()
    {
        bool setup = mode == Mode.Install || !app.Receiving && app.Problem.Length == 0;
        SetupPanel.Visibility = setup ? Visibility.Visible : Visibility.Collapsed;
        PairPanel.Visibility = !setup && pairing ? Visibility.Visible : Visibility.Collapsed;
        Home.Visibility = !setup && !pairing ? Visibility.Visible : Visibility.Collapsed;
        AddButton.Visibility = app.Receiving && !pairing ? Visibility.Visible : Visibility.Collapsed;
        var net = mode == Mode.Normal ? "setup.net." : "setup.";
        SetupTitle.Text = L.T(net + "title"); SetupText.Text = L.T(net + "text"); SetupButton.Content = L.T(net + "go");

        var phones = app.Store.Phones;
        Status.Text = app.Problem.Length > 0 ? app.Problem : !app.Receiving ? L.T("status.off") : phones.Length == 0 ? L.T("status.nophone") : L.T("status.ready");
        PhoneList.ItemsSource = phones.Select(p => new PhoneRow { Id = p.Id, Name = p.Name, Detail = p.LastUsed is { } t ? L.T("phone.last", L.When(t)) : L.T("phone.never") }).ToList();
        PhonesEmpty.Visibility = phones.Length == 0 ? Visibility.Visible : Visibility.Collapsed;

        var active = files.Where(f => f.Source is not null).ToList();
        files.Clear();
        foreach (var f in active) files.Add(f);
        foreach (var r in app.Store.Received) files.Add(new FileRow { Path = r.Path, Name = r.Name, Detail = $"{r.Phone} · {L.Size(r.Size)}", Right = L.When(r.When) });
        ReceivedEmpty.Visibility = files.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    public void Incoming(Incoming i)
    {
        var row = files.FirstOrDefault(f => f.Source == i);
        if (row is null) { row = new FileRow { Source = i, Name = i.Name, Detail = $"{i.Phone} · {L.T("receiving")}" }; files.Insert(0, row); ReceivedEmpty.Visibility = Visibility.Collapsed; }
        row.Right = i.Total is > 0 ? $"{Math.Min(100, i.Done * 100 / i.Total.Value)} %" : L.Size(i.Done);
    }

    public void Landed(Incoming i)
    {
        if (files.FirstOrDefault(f => f.Source == i) is { } row) files.Remove(row);
        Refresh();
    }

    void AddPhone(object s, RoutedEventArgs e) => BeginPairing();

    public void BeginPairing()
    {
        pairing = true;
        QrImage.Source = Picture(Qr.Encode(app.Identity!.SetupLink()));
        app.Pairing.Open(PhoneName.Text);
        tick.Start();
        Refresh(); ShowCode();
    }

    void ClosePairing(object s, RoutedEventArgs e) { app.Pairing.Close(); EndPairing(); }
    void EndPairing() { pairing = false; tick.Stop(); Refresh(); }
    void NameChanged(object s, TextChangedEventArgs e) => app?.Pairing.Rename(PhoneName.Text);

    void ShowCode()
    {
        if (!pairing) return;
        if (app.Pairing.Current is not { } c) { Code.Text = "— — —"; CodeWhy.Text = L.T("pair.closed"); return; }
        var left = c.Until - DateTime.UtcNow;
        if (left <= TimeSpan.Zero) { app.Pairing.Renew(); return; }
        Code.Text = c.Code[..3] + " " + c.Code[3..];
        CodeWhy.Text = L.T("pair.code.why") + " " + L.T("pair.left", left.ToString(@"m\:ss")) + ".";
    }

    static BitmapSource Picture(bool[,] m)
    {
        const int quiet = 4; int n = m.GetLength(0), side = n + quiet * 2;
        var pixels = new byte[side * side];
        Array.Fill(pixels, (byte)255);
        for (int y = 0; y < n; y++) for (int x = 0; x < n; x++) if (m[x, y]) pixels[(y + quiet) * side + x + quiet] = 0;
        // Eight pixels per square, so the picture stays sharp when Windows scales it.
        const int k = 8; var big = new byte[side * k * side * k];
        for (int y = 0; y < side * k; y++) for (int x = 0; x < side * k; x++) big[y * side * k + x] = pixels[y / k * side + x / k];
        return BitmapSource.Create(side * k, side * k, 96, 96, PixelFormats.Gray8, null, big, side * k);
    }

    async void SetupClicked(object s, RoutedEventArgs e)
    {
        SetupButton.IsEnabled = false; SetupError.Text = "";
        try
        {
            if (mode == Mode.Install)
            {
                await Task.Run(Installer.Install);
                await Task.Run(Installer.AskForNetwork);   // if refused, the installed copy asks again
                Installer.StartInstalled();
                Close();
                return;
            }
            if (await Task.Run(Installer.AskForNetwork)) await app.StartReceiving();
        }
        catch (Exception x) when (x is IOException or UnauthorizedAccessException or Win32Exception or System.Runtime.InteropServices.COMException) { SetupError.Text = L.T("setup.failed", x.Message); }
        finally { SetupButton.IsEnabled = true; }
    }

    static T Row<T>(object sender) => (T)((FrameworkElement)sender).DataContext;
    void OpenFolder(object s, RoutedEventArgs e) => app.OpenFolder();
    void OpenFile(object s, RoutedEventArgs e) { if (!PelicanApp.Files.Open(Row<FileRow>(s).Path)) Status.Text = L.T("missing"); }
    void ShowFile(object s, RoutedEventArgs e) { if (!PelicanApp.Files.Show(Row<FileRow>(s).Path)) Status.Text = L.T("missing"); }

    void RecycleFile(object s, RoutedEventArgs e)
    {
        var path = Row<FileRow>(s).Path;
        try { if (File.Exists(path)) FileSystem.DeleteFile(path, UIOption.OnlyErrorDialogs, RecycleOption.SendToRecycleBin); }
        catch (Exception x) when (x is IOException or OperationCanceledException or UnauthorizedAccessException) { return; }
        app.Store.RemoveReceived(path);
        Refresh();
    }

    void RemovePhone(object s, RoutedEventArgs e)
    {
        var p = Row<PhoneRow>(s);
        if (MessageBox.Show(this, L.T("phone.remove.ask", p.Name), "Pelican", MessageBoxButton.OKCancel, MessageBoxImage.None) != MessageBoxResult.OK) return;
        app.Store.RemovePhone(p.Id);
        Refresh();
    }
}
