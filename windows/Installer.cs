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
    public const string AllowSwitch = "--allow-network", QuietSwitch = "--quiet";
    const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";

    static string LocalAppData => Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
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
        Directory.CreateDirectory(Path.GetDirectoryName(Exe)!);
        File.Copy(Environment.ProcessPath!, Exe, true);
        // The copy is the same file the user already agreed to open, so drop the "came from the internet" mark.
        File.Delete(Exe + ":Zone.Identifier");
        Shortcut();
        using var run = Registry.CurrentUser.CreateSubKey(RunKey);
        run.SetValue("Pelican", $"\"{Exe}\" {QuietSwitch}");
    }

    static void Shortcut()
    {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell")!)!;
        dynamic link = shell.CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Pelican.lnk"));
        link.TargetPath = Exe;
        link.Save();
    }

    /// <summary>Shows Windows' own administrator prompt. False when it was refused.</summary>
    public static bool AskForNetwork()
    {
        try
        {
            using var p = Process.Start(new ProcessStartInfo(Exe, AllowSwitch) { UseShellExecute = true, Verb = "runas" })!;
            p.WaitForExit();
            if (p.ExitCode != 0) return false;
        }
        catch (Win32Exception e) when (e.NativeErrorCode == 1223) { return false; }
        Directory.CreateDirectory(DataDir);
        File.WriteAllText(AllowedMark, "");
        return true;
    }

    /// <summary>Runs as administrator: one rule, for this program, this port, and devices on the same network only.</summary>
    public static int AllowNetwork()
    {
        Netsh("delete", "rule", "name=Pelican");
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

    public static void StartInstalled() => Process.Start(new ProcessStartInfo(Exe) { UseShellExecute = true });
}
