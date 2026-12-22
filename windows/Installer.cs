using System;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Threading;
using Microsoft.Win32;

namespace PelicanApp;

/// <summary>Moves the downloaded file to its place, and asks Windows once for the right to receive.</summary>
public static class Installer
{
    public const string AllowSwitch = "--allow-network", ForgetSwitch = "--forget-network", QuietSwitch = "--quiet", UpdateSwitch = "--update";
    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    static readonly string? testHome = Test("PELICAN_HOME");
    static string RunName => testHome is null ? "Pelican" : "Pelican test";

    /// <summary>A setting only test builds listen to.</summary>
    public static string? Test(string name)
    {
#if DEBUG
        return Environment.GetEnvironmentVariable(name);
#else
        return null;
#endif
    }

    static string LocalAppData => testHome ?? Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
    static string StartMenuLink => Path.Combine(testHome ?? Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Pelican.lnk");
    public static string DataDir => Path.Combine(LocalAppData, "Pelican");
    public static string Exe => Path.Combine(LocalAppData, "Programs", "Pelican", "Pelican.exe");
    static string AllowedMark => Path.Combine(DataDir, "network-allowed");
    public static bool RunningInstalled => string.Equals(Environment.ProcessPath, Exe, StringComparison.OrdinalIgnoreCase);
    public static bool NetworkAllowed => File.Exists(AllowedMark);

    public static void Install()
    {
        using (var quit = new EventWaitHandle(false, EventResetMode.AutoReset, App.QuitSignal))
        using (var running = new Mutex(false, App.RunningName))
        {
            quit.Set();
            bool free;
            try { free = running.WaitOne(TimeSpan.FromSeconds(8)); } catch (AbandonedMutexException) { free = true; }
            if (!free) throw new IOException("Pelican.exe is still open.");
            quit.Reset();
            running.ReleaseMutex();
        }
        bool updating = File.Exists(Exe);
        Directory.CreateDirectory(Path.GetDirectoryName(Exe)!);
        var copy = Exe + ".tmp";
        File.Copy(Environment.ProcessPath!, copy, true);
        // The copy is the same file the user already agreed to open, so drop the "came from the internet" mark.
        File.Delete(copy + ":Zone.Identifier");
        // Windows can hold the old file for a moment after it has closed.
        for (int i = 0; ; i++)
            try { File.Move(copy, Exe, true); break; }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            { if (i == 40) { File.Delete(copy); throw; } Thread.Sleep(250); }
        Shortcut();
        if (!updating) StartsWithWindows = true;   // an update keeps the owner's choice
    }

    public static bool StartsWithWindows
    {
        get { using var run = Registry.CurrentUser.OpenSubKey(RunKey); return run?.GetValue(RunName) is not null; }
        set
        {
            using var run = Registry.CurrentUser.CreateSubKey(RunKey);
            if (value) run.SetValue(RunName, $"\"{Exe}\" {QuietSwitch}"); else run.DeleteValue(RunName, false);
        }
    }

    static void Shortcut()
    {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell")!)!;
        dynamic link = shell.CreateShortcut(StartMenuLink);
        link.TargetPath = Exe;
        link.Save();
    }

    /// <summary>Shows Windows' own administrator prompt. False when it was refused.</summary>
    public static bool AskForNetwork()
    {
        if (NetworkAllowed) return true;
        if (!AsAdministrator(AllowSwitch)) return false;
        Directory.CreateDirectory(DataDir);
        File.WriteAllText(AllowedMark, "");
        return true;
    }

    static bool AsAdministrator(string what)
    {
        if (testHome is not null) return true;
        try
        {
            using var p = Process.Start(new ProcessStartInfo(Exe, what) { UseShellExecute = true, Verb = "runas" })!;
            p.WaitForExit();
            return p.ExitCode == 0;
        }
        catch (Win32Exception e) when (e.NativeErrorCode == 1223) { return false; }
    }

    /// <summary>Takes Pelican off this PC. Received files stay where they are. False, with nothing removed, when Windows' prompt was refused.</summary>
    public static bool Uninstall()
    {
        if (NetworkAllowed && !AsAdministrator(ForgetSwitch)) return false;
        StartsWithWindows = false;
        File.Delete(StartMenuLink);
        if (Directory.Exists(DataDir)) Directory.Delete(DataDir, true);
        // A program can't delete itself, so Windows' command line does it once Pelican has closed.
        var dir = Path.GetDirectoryName(Exe)!;
        Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"), $"/d /c for /l %i in (1,1,15) do (ping -n 3 127.0.0.1 >nul & rmdir /s /q \"{dir}\" 2>nul & if not exist \"{dir}\" exit)") { CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = Environment.SystemDirectory });
        return true;
    }

    public static int ForgetNetwork() => Netsh("delete", "rule", "name=Pelican");

    /// <summary>Runs as administrator: one rule, for this program, this port, and devices on the same network only.</summary>
    public static int AllowNetwork()
    {
        ForgetNetwork();
        return Netsh("add", "rule", "name=Pelican", "dir=in", "action=allow", "program=" + Environment.ProcessPath,
            "protocol=TCP", "localport=" + Receiver.Port, "remoteip=localsubnet", "profile=any");
    }

    static int Netsh(string verb, params string[] rest)
    {
        var info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "netsh.exe")) { CreateNoWindow = true, UseShellExecute = false };
        foreach (var a in new[] { "advfirewall", "firewall", verb }) info.ArgumentList.Add(a);
        foreach (var a in rest) info.ArgumentList.Add(a);
        using var p = Process.Start(info)!;
        p.WaitForExit();
        return p.ExitCode;
    }

    public static void StartInstalled(string how = "") => Process.Start(new ProcessStartInfo(Exe, how) { UseShellExecute = true });
}
