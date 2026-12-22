using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Authentication;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Http.Features;
using Microsoft.AspNetCore.Server.Kestrel.Core;
using Microsoft.AspNetCore.WebUtilities;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Net.Http.Headers;
using BadHttpRequestException = Microsoft.AspNetCore.Http.BadHttpRequestException;

namespace PelicanApp;

public sealed class Incoming
{
    public string Name = "", Phone = "";
    public long Done; public long? Total;
}

/// <summary>The only door into the PC: HTTPS, and nothing is written to disk before the phone's key has been checked.</summary>
public sealed class Receiver : IAsyncDisposable
{
#if DEBUG
    // Tests use their own port, so they never meet the Pelican installed on this PC.
    public static readonly int Port = int.TryParse(Environment.GetEnvironmentVariable("PELICAN_PORT"), out var p) ? p : 48620;
#else
    public const int Port = 48620;
#endif
    const string SetupPage = "https://hichamabd.github.io";

    readonly Store store; readonly Pairing pairing; readonly Identity identity;
    readonly object gate = new();
    readonly Dictionary<string, int> batches = new();
    WebApplication? app; int saving;

    public event Action<Incoming>? Started;
    public event Action<Incoming>? Progress;
    public event Action<Incoming, Received?>? Finished;

    public Receiver(Store store, Pairing pairing, Identity identity) { this.store = store; this.pairing = pairing; this.identity = identity; }

    public async Task Start(bool loopbackOnly)
    {
        var b = WebApplication.CreateEmptyBuilder(new WebApplicationOptions { ContentRootPath = AppContext.BaseDirectory });
        b.WebHost.UseKestrelCore().UseKestrelHttpsConfiguration().ConfigureKestrel(k =>
        {
            k.AddServerHeader = false;
            k.Limits.MaxRequestBodySize = null;
            k.Limits.MaxConcurrentConnections = 32;
            k.Limits.MinRequestBodyDataRate = new MinDataRate(100, TimeSpan.FromSeconds(30));
            void Https(ListenOptions o)
            {
                o.Protocols = HttpProtocols.Http1AndHttp2;
                o.UseHttps(h => { h.SslProtocols = SslProtocols.Tls12 | SslProtocols.Tls13; h.ServerCertificateSelector = (_, _) => identity.Current(); });
            }
            if (loopbackOnly) k.ListenLocalhost(Port, Https); else k.ListenAnyIP(Port, Https);
        });
        b.Services.AddRoutingCore();
        app = b.Build();
        app.UseRouting();
        app.MapGet("/hello", Hello);
        app.MapGet("/check", Check);
        app.MapPost("/pair", Pair);
        app.MapPost("/send", Send);
        await app.StartAsync();
    }

    /// <summary>Closes the port at once. A file on its way is cut, and its beginning is deleted before this returns.</summary>
    public async ValueTask DisposeAsync()
    {
        if (app is not null) await app.DisposeAsync();
        for (int i = 0; i < 60 && Volatile.Read(ref saving) > 0; i++) await Task.Delay(50);
    }

    static Task Say(HttpContext c, int status, string text)
    {
        c.Response.StatusCode = status;
        c.Response.ContentType = "text/plain; charset=utf-8";
        c.Response.Headers.CacheControl = "no-store";
        return c.Response.WriteAsync(text);
    }

    // Lets the setup page, and no other site, see that this iPhone now trusts this PC.
    Task Hello(HttpContext c)
    {
        c.Response.Headers.AccessControlAllowOrigin = SetupPage;
        c.Response.Headers.Vary = "Origin";
        return Say(c, 200, "PELICAN");
    }

    Phone? Who(HttpContext c) => store.FindPhone(c.Request.Headers["X-Pelican-Key"].ToString().Trim());

    // The Shortcut asks this once before sending, so it also marks the start of a new batch.
    Task Check(HttpContext c)
    {
        if (Who(c) is not { } phone) return Say(c, 200, "PELICAN-UNPAIRED");
        lock (gate) batches.Remove(phone.Id);
        return Say(c, 200, "PELICAN-OK");
    }

    async Task Pair(HttpContext c)
    {
        var key = pairing.Try(c.Request.Headers["X-Pelican-Code"].ToString(), store);
        if (key is null) { await Task.Delay(700); await Say(c, 403, L.T("phone.badcode")); }
        else await Say(c, 200, key);
    }

    async Task Send(HttpContext c)
    {
        var phone = Who(c);
        if (phone is null) { await Say(c, 401, L.T("phone.unpaired")); return; }
        var saved = new List<Received>();
        try
        {
            var total = c.Request.ContentLength;
            if (MediaTypeHeaderValue.TryParse(c.Request.ContentType, out var type) && type.MediaType.Equals("multipart/form-data", StringComparison.OrdinalIgnoreCase))
            {
                var reader = new MultipartReader(HeaderUtilities.RemoveQuotes(type.Boundary).ToString(), c.Request.Body);
                while (await reader.ReadNextSectionAsync(c.RequestAborted) is { } part)
                {
                    if (!ContentDispositionHeaderValue.TryParse(part.ContentDisposition, out var d)) continue;
                    var name = HeaderUtilities.RemoveQuotes(d.FileNameStar.HasValue ? d.FileNameStar : d.FileName).ToString();
                    if (name.Length == 0) continue;
                    saved.Add(await Save(part.Body, name, phone, total, c.RequestAborted));
                }
            }
            else if (c.Request.Headers["X-Pelican-Name"].ToString() is { Length: > 0 } raw)
                saved.Add(await Save(c.Request.Body, Uri.UnescapeDataString(raw), phone, total, c.RequestAborted));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or OperationCanceledException or BadHttpRequestException)
        {
            if (!c.RequestAborted.IsCancellationRequested) await Say(c, 507, L.T("phone.failed"));
            return;
        }
        if (saved.Count == 0) { await Say(c, 400, L.T("phone.nofile")); return; }
        int count = Count(phone.Id, saved.Count);
        await Say(c, 200, count == 1 ? L.T("phone.landed1", saved[0].Name) : L.T("phone.landedN", count));
    }

    int Count(string id, int more) { lock (gate) return batches[id] = batches.GetValueOrDefault(id) + more; }

    async Task<Received> Save(Stream from, string name, Phone phone, long? total, CancellationToken stop)
    {
        name = FileNames.Clean(name);
        var folder = store.Folder;
        Directory.CreateDirectory(folder);
        var part = Path.Combine(folder, "." + Guid.NewGuid().ToString("N") + ".pelican-part");
        var info = new Incoming { Name = name, Phone = phone.Name, Total = total };
        Received? done = null;
        Interlocked.Increment(ref saving);
        Started?.Invoke(info);
        try
        {
            await using (var to = new FileStream(part, FileMode.CreateNew, FileAccess.Write, FileShare.None, 1 << 17, true))
            {
                var buffer = new byte[1 << 17]; int n; var last = Environment.TickCount64;
                while ((n = await from.ReadAsync(buffer, stop)) > 0)
                {
                    await to.WriteAsync(buffer.AsMemory(0, n), stop);
                    info.Done += n;
                    if (Environment.TickCount64 - last > 120) { last = Environment.TickCount64; Progress?.Invoke(info); }
                }
            }
            string path;
            lock (gate) { path = FileNames.Free(folder, name); File.Move(part, path); }
            done = new Received { Name = Path.GetFileName(path), Path = path, Phone = phone.Name, Size = info.Done, When = DateTime.Now };
            store.AddReceived(done, phone);
            return done;
        }
        finally
        {
            if (done is null) try { File.Delete(part); } catch (IOException) { }
            Interlocked.Decrement(ref saving);
            Finished?.Invoke(info, done);
        }
    }
}

public static class FileNames
{
    static readonly HashSet<string> Reserved = new(new[] { "CON", "PRN", "AUX", "NUL" }
        .Concat(Enumerable.Range(0, 10).SelectMany(i => new[] { "COM" + i, "LPT" + i })), StringComparer.OrdinalIgnoreCase);

    /// <summary>A name from the network becomes a plain file name: no folders, no device names, nothing Windows trips on.</summary>
    public static string Clean(string name)
    {
        name = name.Replace('\\', '/');
        name = name[(name.LastIndexOf('/') + 1)..].Normalize(NormalizationForm.FormC);
        var bad = Path.GetInvalidFileNameChars();
        // Direction-changing characters can make "gpj.exe" read as "exe.jpg".
        name = new string(name.Where(ch => !(ch >= '\u202A' && ch <= '\u202E') && !(ch >= '\u2066' && ch <= '\u2069') && ch != '\u200E' && ch != '\u200F')
            .Select(ch => bad.Contains(ch) || char.IsControl(ch) ? '_' : ch).ToArray()).Trim().TrimEnd('.', ' ');
        var ext = Path.GetExtension(name);
        if (ext.Length > 20) ext = "";
        var stem = name[..^ext.Length].TrimEnd('.', ' ');
        if (stem.Length > 120) stem = stem[..(char.IsHighSurrogate(stem[119]) ? 119 : 120)];
        if (stem.Length == 0) stem = L.T("file.untitled");
        if (Reserved.Contains(stem.Split('.')[0].TrimEnd())) stem = "_" + stem;
        return stem + ext;
    }

    public static string Free(string folder, string name)
    {
        var path = Path.Combine(folder, name);
        for (int i = 2; File.Exists(path) || Directory.Exists(path); i++)
            path = Path.Combine(folder, $"{Path.GetFileNameWithoutExtension(name)} ({i}){Path.GetExtension(name)}");
        return path;
    }
}
