using System;
using System.Collections.Generic;
using System.IO;
using System.Threading;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace PelicanApp;

public sealed class Phone
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Name { get; set; } = "";
    public string KeyHash { get; set; } = "";
    public DateTime Added { get; set; }
    public DateTime? LastUsed { get; set; }
}

public sealed class Received
{
    public string Name { get; set; } = "";
    public string Path { get; set; } = "";
    public string Phone { get; set; } = "";
    public long Size { get; set; }
    public DateTime When { get; set; }
}

/// <summary>Everything Pelican remembers. Phone keys are kept only as hashes: the PC can check a key, not reveal it.</summary>
public sealed class Store
{
    sealed class Data
    {
        public string? Folder { get; set; }
        public bool Offline { get; set; }
        public List<Phone> Phones { get; set; } = new();
        public List<Received> Received { get; set; } = new();
    }

    const int MaxReceived = 200;
    readonly object gate = new();
    readonly string file;
    readonly Data data;
    public string Dir { get; }

    public Store(string dir)
    {
        Dir = dir;
        Directory.CreateDirectory(dir);
        file = Path.Combine(dir, "pelican.json");
        data = Read(file);
    }

    static Data Read(string file)
    {
        if (!File.Exists(file)) return new Data();
        try { return JsonSerializer.Deserialize<Data>(File.ReadAllText(file)) ?? new Data(); }
        catch (JsonException) { File.Copy(file, file + ".damaged", true); return new Data(); }
    }

    public string Folder => data.Folder ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads", "Pelican");
    public void SetFolder(string folder) { lock (gate) { data.Folder = folder; Save(); } }
    /// <summary>The owner's choice, kept until they change it: a restart must never reopen the port by itself.</summary>
    public bool Offline { get { lock (gate) return data.Offline; } }

    /// <summary>False when the choice holds for now but couldn't be written down.</summary>
    public bool SetOffline(bool offline)
    {
        lock (gate)
        {
            data.Offline = offline;
            try { Save(); return true; } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return false; }
        }
    }

    public Phone[] Phones { get { lock (gate) return data.Phones.ToArray(); } }
    public Received[] Received { get { lock (gate) return data.Received.ToArray(); } }

    public string AddPhone(string name)
    {
        var key = "PK1-" + Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)).TrimEnd('=').Replace('+', '-').Replace('/', '_');
        lock (gate)
        {
            var phone = new Phone { Name = name, KeyHash = Hash(key), Added = DateTime.Now };
            data.Phones.Add(phone);
            try { Save(); } catch { data.Phones.Remove(phone); throw; }
        }
        return key;
    }

    /// <summary>Throws when the change can't be kept: a phone must never look removed and come back later.</summary>
    public void RemovePhone(string id)
    {
        lock (gate)
        {
            var before = data.Phones.ToList();
            data.Phones.RemoveAll(p => p.Id == id);
            try { Save(); } catch { data.Phones = before; throw; }
        }
    }

    public Phone? FindPhone(string? key)
    {
        if (string.IsNullOrEmpty(key) || key.Length > 200) return null;
        var hash = Encoding.ASCII.GetBytes(Hash(key));
        Phone? found = null;
        lock (gate)
            foreach (var p in data.Phones)
                if (CryptographicOperations.FixedTimeEquals(hash, Encoding.ASCII.GetBytes(p.KeyHash))) found = p;
        return found;
    }

    public void AddReceived(Received r, Phone phone)
    {
        lock (gate)
        {
            phone.LastUsed = r.When;
            data.Received.Insert(0, r);
            if (data.Received.Count > MaxReceived) data.Received.RemoveRange(MaxReceived, data.Received.Count - MaxReceived);
            SaveList();
        }
    }

    public void RemoveReceived(string path) { lock (gate) { data.Received.RemoveAll(r => r.Path == path); SaveList(); } }

    /// <summary>The list of received files isn't worth failing a transfer: it is saved again with the next change.</summary>
    void SaveList() { try { Save(); } catch (Exception e) when (e is IOException or UnauthorizedAccessException) { } }

    static string Hash(string key) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(key)));
    void Save() => WriteAtomic(file, JsonSerializer.Serialize(data, new JsonSerializerOptions { WriteIndented = true }));

    public static void WriteAtomic(string file, string text)
    {
        var tmp = file + ".new";
        // An antivirus or a backup may hold the file for a moment: wait for it, up to two seconds.
        for (int i = 0; ; i++)
            try { File.WriteAllText(tmp, text); File.Move(tmp, file, true); return; }
            catch (Exception e) when (i < 40 && (e is IOException || e is UnauthorizedAccessException)) { Thread.Sleep(50); }
    }
}
