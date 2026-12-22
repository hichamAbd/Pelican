using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading.Tasks;

namespace PelicanApp;

/// <summary>Looks for a newer Pelican on its own GitHub page, only when the owner asks.</summary>
public static class Updater
{
    public sealed record Release(int Number, string Notes, string Url, string Sha256);

    static readonly string Api = Installer.Test("PELICAN_API") ?? "https://api.github.com/repos/hichamAbd/Pelican/releases/latest";
    static readonly string Source = Installer.Test("PELICAN_API") is null ? "https://github.com/hichamAbd/Pelican/releases/download/" : "http://127.0.0.1:";
    const long MaxSize = 400L << 20;

    public static int Current => typeof(Updater).Assembly.GetName().Version!.Build;
    static string NewExe => Path.Combine(Path.GetDirectoryName(Installer.Exe)!, "Pelican-new.exe");
    public static bool RunningNew => string.Equals(Environment.ProcessPath, NewExe, StringComparison.OrdinalIgnoreCase);

    static HttpClient Web(TimeSpan limit)
    {
        var web = new HttpClient { Timeout = limit };
        web.DefaultRequestHeaders.UserAgent.ParseAdd("Pelican");   // GitHub refuses requests that don't say what they are
        return web;
    }

    /// <summary>The newer release, or null when this is the latest one.</summary>
    public static async Task<Release?> Look()
    {
        using var web = Web(TimeSpan.FromSeconds(15));
        using var json = JsonDocument.Parse(await web.GetStringAsync(Api));
        var root = json.RootElement;
        int number = int.Parse(root.GetProperty("tag_name").GetString()!.TrimStart('v'));
        if (number <= Current) return null;
        var file = root.GetProperty("assets").EnumerateArray().First(a => a.GetProperty("name").GetString() == "Pelican.exe");
        var url = file.GetProperty("browser_download_url").GetString() ?? "";
        var digest = file.GetProperty("digest").GetString() ?? "";
        if (!url.StartsWith(Source, StringComparison.Ordinal) || !digest.StartsWith("sha256:", StringComparison.Ordinal)) throw new InvalidDataException("Unexpected release.");
        // The notes start with one line per language: "EN: …" and "FR: …".
        var mark = L.French ? "FR: " : "EN: ";
        var notes = (root.GetProperty("body").GetString() ?? "").Split('\n').Select(l => l.Trim()).FirstOrDefault(l => l.StartsWith(mark, StringComparison.Ordinal))?[mark.Length..] ?? "";
        return new Release(number, notes, url, digest["sha256:".Length..]);
    }

    /// <summary>Downloads the release, and keeps it only if it is exactly the file GitHub announced.</summary>
    public static async Task Download(Release r, IProgress<int> percent)
    {
        using var web = Web(TimeSpan.FromMinutes(20));
        using var limit = new System.Threading.CancellationTokenSource(web.Timeout);
        using var answer = await web.GetAsync(r.Url, HttpCompletionOption.ResponseHeadersRead, limit.Token);
        answer.EnsureSuccessStatusCode();
        long total = answer.Content.Headers.ContentLength ?? 0, done = 0;
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        try
        {
            await using (var from = await answer.Content.ReadAsStreamAsync(limit.Token))
            await using (var to = new FileStream(NewExe, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 17, true))
            {
                var buffer = new byte[1 << 17]; int n;
                while ((n = await from.ReadAsync(buffer, limit.Token)) > 0)
                {
                    if ((done += n) > MaxSize) throw new InvalidDataException("Too big.");
                    hash.AppendData(buffer, 0, n);
                    await to.WriteAsync(buffer.AsMemory(0, n));
                    if (total > 0) percent.Report((int)(done * 100 / total));
                }
            }
            if (!string.Equals(Convert.ToHexString(hash.GetHashAndReset()), r.Sha256, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("Not the announced file.");
        }
        catch { File.Delete(NewExe); throw; }
    }

    /// <summary>
    /// The new version puts itself in place once this one has closed. Swapping the file under a running Pelican would break it:
    /// a single-file program keeps loading its parts from its own file.
    /// </summary>
    public static void Launch() => Process.Start(new ProcessStartInfo(NewExe, Installer.UpdateSwitch) { UseShellExecute = true });

    /// <summary>Runs in the new version. If it can't take its place, the old one simply starts again.</summary>
    public static void Finish()
    {
        try { Installer.Install(); }
        catch (Exception) { }   // whatever went wrong, the owner still needs a running Pelican
        Installer.StartInstalled();
    }

    public static async Task CleanUp()
    {
        for (int i = 0; i < 20 && File.Exists(NewExe); i++)
            try { File.Delete(NewExe); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { await Task.Delay(500); }
    }
}
