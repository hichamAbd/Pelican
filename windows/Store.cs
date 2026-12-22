using System;
using System.Collections.Generic;
using System.IO;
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
    public Phone[] Phones { get { lock (gate) return data.Phones.ToArray(); } }
    public Received[] Received { get { lock (gate) return data.Received.ToArray(); } }

    public string AddPhone(string name)
    {
        var key = "PK1-" + Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)).TrimEnd('=').Replace('+', '-').Replace('/', '_');
        lock (gate) { data.Phones.Add(new Phone { Name = name, KeyHash = Hash(key), Added = DateTime.Now }); Save(); }
        return key;
    }

    public void RemovePhone(string id) { lock (gate) { data.Phones.RemoveAll(p => p.Id == id); Save(); } }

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
            Save();
        }
    }

    public void RemoveReceived(string path) { lock (gate) { data.Received.RemoveAll(r => r.Path == path); Save(); } }

    static string Hash(string key) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(key)));
    void Save() => WriteAtomic(file, JsonSerializer.Serialize(data, new JsonSerializerOptions { WriteIndented = true }));

    public static void WriteAtomic(string file, string text)
    {
        var tmp = file + ".new";
        File.WriteAllText(tmp, text);
        File.Move(tmp, file, true);
    }
}
