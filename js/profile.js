// Turns the certificate from the QR code into the profile an iPhone can install.

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');

/** Reads #1.<pc name>.<certificate>; null when the page was opened without a valid code. */
export function readLink(hash) {
  const m = /^#1\.([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)\.([A-Za-z0-9_-]{200,2000})$/.exec(hash);
  if (!m) return null;
  try {
    const raw = atob(m[2].replace(/-/g, '+').replace(/_/g, '/'));
    const der = Uint8Array.from(raw, (c) => c.charCodeAt(0));
    return der[0] === 0x30 ? { host: m[1], der } : null;
  } catch { return null; }
}

export async function profile({ host, der }, words) {
  // The same certificate always gives the same identifiers, so installing twice replaces instead of piling up.
  const h = hex(await crypto.subtle.digest('SHA-256', der));
  const uuid = (i) => `${h.slice(i, i + 8)}-${h.slice(i + 8, i + 12)}-4${h.slice(i + 13, i + 16)}-a${h.slice(i + 17, i + 20)}-${h.slice(i + 20, i + 32)}`.toUpperCase();
  const b64 = btoa(String.fromCharCode(...der)).replace(/.{64}/g, '$&\n');
  const safe = (s) => s.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
  return `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>PayloadContent</key><array><dict>
<key>PayloadCertificateFileName</key><string>pelican.cer</string>
<key>PayloadContent</key><data>
${b64}
</data>
<key>PayloadDisplayName</key><string>Pelican ${host}</string>
<key>PayloadIdentifier</key><string>io.github.hichamabd.pelican.${host}.root</string>
<key>PayloadType</key><string>com.apple.security.root</string>
<key>PayloadUUID</key><string>${uuid(0)}</string>
<key>PayloadVersion</key><integer>1</integer>
</dict></array>
<key>PayloadDescription</key><string>${safe(words.about)}</string>
<key>PayloadDisplayName</key><string>Pelican (${host})</string>
<key>PayloadIdentifier</key><string>io.github.hichamabd.pelican.${host}</string>
<key>PayloadRemovalDisallowed</key><false/>
<key>PayloadType</key><string>Configuration</string>
<key>PayloadUUID</key><string>${uuid(32)}</string>
<key>PayloadVersion</key><integer>1</integer>
</dict></plist>
`;
}
