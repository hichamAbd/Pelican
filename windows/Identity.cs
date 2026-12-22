using System;
using System.Collections.Generic;
using System.Formats.Asn1;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text.Json;

namespace PelicanApp;

/// <summary>
/// The PC's proof of identity. A root certificate signs a handful of server certificates, one after the other in time,
/// then its private key is thrown away: it never touches the disk, so nobody can later use the root the phone trusts
/// to impersonate anything else. iPhones refuse server certificates valid for more than 825 days, hence the series.
/// </summary>
public sealed class Identity
{
    const int LeafDays = 820, LeafStep = 800, LeafCount = 4;

    sealed class Saved
    {
        public string Host { get; set; } = "";
        public string Root { get; set; } = "";
        public List<string> Leaves { get; set; } = new();
    }

    public string Host { get; }
    public byte[] RootDer { get; }
    readonly List<X509Certificate2> leaves;

    Identity(string host, byte[] rootDer, List<X509Certificate2> leaves) { Host = host; RootDer = rootDer; this.leaves = leaves; }

    /// <summary>The name iPhones look for on the Wi-Fi. Windows itself answers to it.</summary>
    public static string CurrentHost() => Dns.GetHostName().Split('.')[0].ToLowerInvariant();

    public X509Certificate2 Current()
    {
        var now = DateTime.Now;
        return leaves.Where(c => c.NotBefore <= now && now < c.NotAfter).OrderByDescending(c => c.NotAfter).FirstOrDefault()
            ?? leaves[^1];
    }

    /// <summary>What the QR code holds. The part after # stays in the phone's browser: it is never sent to the website.</summary>
    public string SetupLink() => $"https://hichamabd.github.io/Pelican/#1.{Host}.{Convert.ToBase64String(RootDer).TrimEnd('=').Replace('+', '-').Replace('/', '_')}";

    public static Identity? Load(string file)
    {
        if (!File.Exists(file)) return null;
        try
        {
            var s = JsonSerializer.Deserialize<Saved>(File.ReadAllText(file))!;
            var leaves = s.Leaves.Select(l => X509CertificateLoader.LoadPkcs12(
                ProtectedData.Unprotect(Convert.FromBase64String(l), null, DataProtectionScope.CurrentUser), null)).ToList();
            return leaves.Count == 0 ? null : new Identity(s.Host, Convert.FromBase64String(s.Root), leaves);
        }
        catch (Exception e) when (e is CryptographicException or JsonException or FormatException) { return null; }
    }

    public static Identity Create(string file, string host)
    {
        var dns = host + ".local";
        var start = DateTimeOffset.UtcNow.AddDays(-1);
        using var rootKey = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        var rootReq = new CertificateRequest("CN=Pelican " + host, rootKey, HashAlgorithmName.SHA256);
        rootReq.CertificateExtensions.Add(new X509BasicConstraintsExtension(true, true, 0, true));
        rootReq.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.KeyCertSign, true));
        rootReq.CertificateExtensions.Add(new X509SubjectKeyIdentifierExtension(rootReq.PublicKey, false));
        rootReq.CertificateExtensions.Add(OnlyFor(dns));
        using var root = rootReq.CreateSelfSigned(start, start.AddDays(LeafStep * (LeafCount - 1) + LeafDays + 2));

        var pfx = new List<byte[]>();
        for (int i = 0; i < LeafCount; i++)
        {
            using var key = ECDsa.Create(ECCurve.NamedCurves.nistP256);
            var req = new CertificateRequest("CN=" + dns, key, HashAlgorithmName.SHA256);
            var san = new SubjectAlternativeNameBuilder();
            san.AddDnsName(dns);
            req.CertificateExtensions.Add(san.Build());
            req.CertificateExtensions.Add(new X509BasicConstraintsExtension(false, false, 0, true));
            req.CertificateExtensions.Add(new X509KeyUsageExtension(X509KeyUsageFlags.DigitalSignature, true));
            req.CertificateExtensions.Add(new X509EnhancedKeyUsageExtension(new OidCollection { new Oid("1.3.6.1.5.5.7.3.1") }, false));
            req.CertificateExtensions.Add(X509AuthorityKeyIdentifierExtension.CreateFromCertificate(root, true, false));
            var from = start.AddDays(i * LeafStep);
            using var signed = req.Create(root, from, from.AddDays(LeafDays), RandomNumberGenerator.GetBytes(16));
            using var withKey = signed.CopyWithPrivateKey(key);
            pfx.Add(withKey.Export(X509ContentType.Pfx));
        }
        var saved = new Saved
        {
            Host = host,
            Root = Convert.ToBase64String(root.RawData),
            Leaves = pfx.Select(p => Convert.ToBase64String(ProtectedData.Protect(p, null, DataProtectionScope.CurrentUser))).ToList(),
        };
        Store.WriteAtomic(file, JsonSerializer.Serialize(saved));
        return Load(file) ?? throw new CryptographicException("The new certificate could not be read back.");
    }

    /// <summary>Name constraints: this root may only vouch for this PC's own name.</summary>
    static X509Extension OnlyFor(string dns)
    {
        var w = new AsnWriter(AsnEncodingRules.DER);
        using (w.PushSequence())
        using (w.PushSequence(new Asn1Tag(TagClass.ContextSpecific, 0)))
        using (w.PushSequence())
            w.WriteCharacterString(UniversalTagNumber.IA5String, dns, new Asn1Tag(TagClass.ContextSpecific, 2));
        return new X509Extension("2.5.29.30", w.Encode(), false);
    }
}
