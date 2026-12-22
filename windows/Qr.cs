using System;
using System.Collections.Generic;
using System.Text;

namespace PelicanApp;

/// <summary>A small QR code writer: byte mode, lowest error correction, which suits a clean screen.</summary>
public static class Qr
{
    static readonly int[] EccPerBlock = { -1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30 };
    static readonly int[] Blocks = { -1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25 };

    static int RawModules(int v)
    {
        int r = (16 * v + 128) * v + 64;
        if (v >= 2) { int a = v / 7 + 2; r -= (25 * a - 10) * a - 55; if (v >= 7) r -= 36; }
        return r;
    }

    static int DataBytes(int v) => RawModules(v) / 8 - EccPerBlock[v] * Blocks[v];

    public static bool[,] Encode(string text)
    {
        var bytes = Encoding.UTF8.GetBytes(text);
        int v = 1;
        while (v <= 40 && 4 + (v < 10 ? 8 : 16) + bytes.Length * 8 > DataBytes(v) * 8) v++;
        if (v > 40) throw new ArgumentException("Too much text for a QR code.");

        var bits = new List<bool>();
        void Put(int value, int count) { for (int i = count - 1; i >= 0; i--) bits.Add((value >> i & 1) != 0); }
        Put(4, 4); Put(bytes.Length, v < 10 ? 8 : 16);
        foreach (var b in bytes) Put(b, 8);
        int capacity = DataBytes(v) * 8;
        Put(0, Math.Min(4, capacity - bits.Count));
        Put(0, (8 - bits.Count % 8) % 8);
        for (int pad = 0xEC; bits.Count < capacity; pad ^= 0xEC ^ 0x11) Put(pad, 8);
        var data = new byte[bits.Count / 8];
        for (int i = 0; i < bits.Count; i++) if (bits[i]) data[i >> 3] |= (byte)(1 << (7 - (i & 7)));

        return Draw(v, Interleave(data, v));
    }

    static byte[] Interleave(byte[] data, int v)
    {
        int blocks = Blocks[v], ecc = EccPerBlock[v], raw = RawModules(v) / 8;
        int shortBlocks = blocks - raw % blocks, shortLen = raw / blocks;
        var divisor = Divisor(ecc);
        var all = new List<byte[]>();
        for (int i = 0, k = 0; i < blocks; i++)
        {
            int len = shortLen - ecc + (i < shortBlocks ? 0 : 1);
            var dat = data[k..(k + len)]; k += len;
            var block = new byte[shortLen + 1];
            dat.CopyTo(block, 0);
            Remainder(dat, divisor).CopyTo(block, block.Length - ecc);
            all.Add(block);
        }
        var result = new List<byte>(raw);
        for (int i = 0; i <= shortLen; i++)
            for (int j = 0; j < blocks; j++)
                if (i != shortLen - ecc || j >= shortBlocks) result.Add(all[j][i]);
        return result.ToArray();
    }

    static byte Mul(byte x, byte y)
    {
        int z = 0;
        for (int i = 7; i >= 0; i--) { z = z << 1 ^ (z >> 7) * 0x11D; z ^= (y >> i & 1) * x; }
        return (byte)z;
    }

    static byte[] Divisor(int degree)
    {
        var r = new byte[degree]; r[degree - 1] = 1; byte root = 1;
        for (int i = 0; i < degree; i++, root = Mul(root, 2))
            for (int j = 0; j < degree; j++) { r[j] = Mul(r[j], root); if (j + 1 < degree) r[j] ^= r[j + 1]; }
        return r;
    }

    static byte[] Remainder(byte[] data, byte[] divisor)
    {
        var r = new byte[divisor.Length];
        foreach (var b in data)
        {
            byte f = (byte)(b ^ r[0]);
            Array.Copy(r, 1, r, 0, r.Length - 1); r[^1] = 0;
            for (int i = 0; i < r.Length; i++) r[i] ^= Mul(divisor[i], f);
        }
        return r;
    }

    static bool[,] Draw(int v, byte[] words)
    {
        int size = v * 4 + 17;
        var m = new bool[size, size]; var fixedCell = new bool[size, size];   // [x, y]
        void Set(int x, int y, bool dark) { if (x >= 0 && y >= 0 && x < size && y < size) { m[x, y] = dark; fixedCell[x, y] = true; } }
        void Finder(int cx, int cy)
        {
            for (int dy = -4; dy <= 4; dy++) for (int dx = -4; dx <= 4; dx++)
            { int d = Math.Max(Math.Abs(dx), Math.Abs(dy)); Set(cx + dx, cy + dy, d != 2 && d != 4); }
        }
        for (int i = 0; i < size; i++) { Set(6, i, i % 2 == 0); Set(i, 6, i % 2 == 0); }
        Finder(3, 3); Finder(size - 4, 3); Finder(3, size - 4);
        if (v >= 2)
        {
            int n = v / 7 + 2, step = v == 32 ? 26 : (v * 4 + n * 2 + 1) / (n * 2 - 2) * 2;
            var pos = new int[n]; pos[0] = 6;
            for (int i = n - 1, p = size - 7; i >= 1; i--, p -= step) pos[i] = p;
            for (int i = 0; i < n; i++) for (int j = 0; j < n; j++)
            {
                if (i == 0 && j == 0 || i == 0 && j == n - 1 || i == n - 1 && j == 0) continue;
                for (int dy = -2; dy <= 2; dy++) for (int dx = -2; dx <= 2; dx++)
                    Set(pos[i] + dx, pos[j] + dy, Math.Max(Math.Abs(dx), Math.Abs(dy)) != 1);
            }
        }
        if (v >= 7)
        {
            int rem = v; for (int i = 0; i < 12; i++) rem = rem << 1 ^ (rem >> 11) * 0x1F25;
            int b = v << 12 | rem;
            for (int i = 0; i < 18; i++) { bool on = (b >> i & 1) != 0; int p = size - 11 + i % 3, q = i / 3; Set(p, q, on); Set(q, p, on); }
        }
        void Format(int mask)
        {
            int d = 1 << 3 | mask, rem = d;
            for (int i = 0; i < 10; i++) rem = rem << 1 ^ (rem >> 9) * 0x537;
            int b = (d << 10 | rem) ^ 0x5412;
            bool Bit(int i) => (b >> i & 1) != 0;
            for (int i = 0; i <= 5; i++) Set(8, i, Bit(i));
            Set(8, 7, Bit(6)); Set(8, 8, Bit(7)); Set(7, 8, Bit(8));
            for (int i = 9; i < 15; i++) Set(14 - i, 8, Bit(i));
            for (int i = 0; i < 8; i++) Set(size - 1 - i, 8, Bit(i));
            for (int i = 8; i < 15; i++) Set(8, size - 15 + i, Bit(i));
            Set(8, size - 8, true);
        }
        Format(0);
        int k = 0;
        for (int right = size - 1; right >= 1; right -= 2)
        {
            if (right == 6) right = 5;
            for (int vert = 0; vert < size; vert++) for (int j = 0; j < 2; j++)
            {
                int x = right - j, y = (right + 1 & 2) == 0 ? size - 1 - vert : vert;
                if (!fixedCell[x, y] && k < words.Length * 8) { m[x, y] = (words[k >> 3] >> (7 - (k & 7)) & 1) != 0; k++; }
            }
        }
        static bool Flip(int mask, int x, int y) => mask switch
        {
            0 => (x + y) % 2 == 0, 1 => y % 2 == 0, 2 => x % 3 == 0, 3 => (x + y) % 3 == 0,
            4 => (x / 3 + y / 2) % 2 == 0, 5 => x * y % 2 + x * y % 3 == 0,
            6 => (x * y % 2 + x * y % 3) % 2 == 0, _ => ((x + y) % 2 + x * y % 3) % 2 == 0,
        };
        void Mask(int mask) { for (int y = 0; y < size; y++) for (int x = 0; x < size; x++) if (!fixedCell[x, y] && Flip(mask, x, y)) m[x, y] ^= true; }
        int best = 0, low = int.MaxValue;
        for (int i = 0; i < 8; i++) { Mask(i); Format(i); int p = Penalty(m, size); if (p < low) { low = p; best = i; } Mask(i); }
        Mask(best); Format(best);
        return m;
    }

    static int Penalty(bool[,] m, int size)
    {
        int score = 0, dark = 0;
        for (int a = 0; a < size; a++)
            for (int dir = 0; dir < 2; dir++)
            {
                int run = 0, last = 0; bool prev = false;
                for (int b = 0; b < size; b++)
                {
                    bool c = dir == 0 ? m[b, a] : m[a, b];
                    if (b > 0 && c == prev) { if (++run == 5) score += 3; else if (run > 5) score++; } else run = 1;
                    prev = c;
                    // Eleven squares in a row that look like a corner mark confuse cameras: avoid them.
                    last = (last << 1 | (c ? 1 : 0)) & 0x7FF;
                    if (b >= 10 && last is (0b10111010000 or 0b00001011101)) score += 40;
                }
            }
        for (int y = 0; y < size; y++) for (int x = 0; x < size; x++)
        {
            if (m[x, y]) dark++;
            if (x + 1 < size && y + 1 < size && m[x, y] == m[x + 1, y] && m[x, y] == m[x, y + 1] && m[x, y] == m[x + 1, y + 1]) score += 3;
        }
        return score + (int)(Math.Abs(dark * 20.0 / (size * size) - 10)) * 10;
    }
}
