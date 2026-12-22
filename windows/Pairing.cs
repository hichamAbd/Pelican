using System;
using System.Security.Cryptography;
using System.Text;

namespace PelicanApp;

/// <summary>The 6-digit code shown on screen. It works once, for ten minutes, and only while the pairing panel is open.</summary>
public sealed class Pairing
{
    const int TriesPerCode = 5, TriesPerPanel = 20;
    static readonly TimeSpan Life = TimeSpan.FromMinutes(10);
    readonly object gate = new();
    string? code; string name = ""; DateTime until; int tries, total;

    public event Action? Changed;
    public event Action<string>? Paired;

    public (string Code, DateTime Until)? Current { get { lock (gate) return code is null ? null : (code, until); } }

    public void Open(string phoneName) { lock (gate) { total = 0; name = phoneName; NewCode(); } Changed?.Invoke(); }
    public void Rename(string phoneName) { lock (gate) name = phoneName; }
    public void Close() { lock (gate) code = null; Changed?.Invoke(); }
    public void Renew() { lock (gate) { if (code is null) return; NewCode(); } Changed?.Invoke(); }

    void NewCode() { code = RandomNumberGenerator.GetInt32(1_000_000).ToString("D6"); until = DateTime.UtcNow + Life; tries = 0; }

    /// <summary>Returns the phone's new key, or null when the code is wrong, used up, too old or not on screen.</summary>
    public string? Try(string? given, Store store)
    {
        string? key = null; string who = "";
        lock (gate)
        {
            if (code is null || DateTime.UtcNow > until) return null;
            var digits = new string(Array.FindAll((given ?? "").ToCharArray(), char.IsAsciiDigit));
            if (CryptographicOperations.FixedTimeEquals(Encoding.ASCII.GetBytes(digits), Encoding.ASCII.GetBytes(code)))
            {
                who = string.IsNullOrWhiteSpace(name) ? "iPhone" : name.Trim();
                key = store.AddPhone(who);
                code = null;
            }
            else if (++total >= TriesPerPanel) code = null;
            else if (++tries >= TriesPerCode) NewCode();
        }
        Changed?.Invoke();
        if (key is not null) Paired?.Invoke(who);
        return key;
    }
}
