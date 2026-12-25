// Writes the "Send with Pelican" Shortcut as text the Paste helper understands:
// one line per action, each the base64 of a binary property list.

const enc = new TextEncoder();

/** Binary property list writer for strings, booleans, whole numbers, arrays and plain objects. */
export function bplist(root) {
  const objects = [];
  const add = (v) => {
    const i = objects.length;
    objects.push(null);
    if (typeof v === 'boolean') objects[i] = { bytes: [v ? 0x09 : 0x08] };
    else if (typeof v === 'number') objects[i] = { bytes: int(v) };
    else if (typeof v === 'string') objects[i] = { bytes: str(v) };
    else if (Array.isArray(v)) objects[i] = { kind: 0xa0, n: v.length, refs: v.map(add) };
    else { const k = Object.keys(v); objects[i] = { kind: 0xd0, n: k.length, refs: [...k.map(add), ...k.map((x) => add(v[x]))] }; }
    return i;
  };
  const be = (n, size) => { const o = []; for (let s = size - 1; s >= 0; s--) o.push(Math.floor(n / 2 ** (8 * s)) & 255); return o; };
  const int = (n) => (n < 256 ? [0x10, n] : n < 65536 ? [0x11, ...be(n, 2)] : [0x12, ...be(n, 4)]);
  const head = (kind, n) => (n < 15 ? [kind | n] : [kind | 15, ...int(n)]);
  const str = (s) => {
    if (/^[\x00-\x7f]*$/.test(s)) return [...head(0x50, s.length), ...enc.encode(s)];
    const o = head(0x60, s.length);
    for (let i = 0; i < s.length; i++) o.push(...be(s.charCodeAt(i), 2));
    return o;
  };
  add(root);
  const refSize = objects.length < 256 ? 1 : 2;
  const out = [...enc.encode('bplist00')], offsets = [];
  for (const o of objects) {
    offsets.push(out.length);
    if (o.bytes) for (const b of o.bytes) out.push(b);
    else { out.push(...head(o.kind, o.n)); for (const r of o.refs) out.push(...be(r, refSize)); }
  }
  const table = out.length, offSize = table < 65536 ? 2 : 4;
  for (const o of offsets) out.push(...be(o, offSize));
  out.push(0, 0, 0, 0, 0, 0, offSize, refSize, ...be(objects.length, 8), ...be(0, 8), ...be(table, 8));
  return Uint8Array.from(out);
}

// The names "Get Type" gives to words and web pages, in English and in French.
const WORDY = '(?i)^((rich |plain )?text|texte|url|lien|link|safari|page|web|article)';

const id = () => crypto.randomUUID().toUpperCase();
const out = (u, name) => ({ Type: 'ActionOutput', OutputUUID: u, OutputName: name });
const named = (name) => ({ Type: 'Variable', VariableName: name });
const ref = (v) => ({ Value: v, WFSerializationType: 'WFTextTokenAttachment' });
const text = (...parts) => {
  let string = ''; const attachmentsByRange = {};
  for (const p of parts) {
    if (typeof p === 'string') string += p;
    else { attachmentsByRange[`{${string.length}, 1}`] = p; string += '\ufffc'; }
  }
  return { Value: { string, attachmentsByRange }, WFSerializationType: 'WFTextTokenString' };
};
const dictionary = (items) => ({ Value: { WFDictionaryFieldValueItems: items }, WFSerializationType: 'WFDictionaryFieldValue' });
const entry = (key, value) => ({ WFItemType: 0, WFKey: text(key), WFValue: value });
const fileEntry = (key, v) => ({ WFItemType: 5, WFKey: text(key), WFValue: { Value: ref(v), WFSerializationType: 'WFTokenAttachmentParameterState' } });

/** The actions, in order. `say` holds the words shown on the iPhone; `base` is https://server:port */
export function actions(base, say, lang) {
  const list = [];
  const act = (name, p = {}, own = true) => {
    const params = own ? { UUID: id(), ...p } : p;
    list.push({ WFWorkflowActionIdentifier: `is.workflow.actions.${name}`, WFWorkflowActionParameters: params });
    return params.UUID;
  };
  const open = (name, p) => { const g = id(); act(name, { GroupingIdentifier: g, WFControlFlowMode: 0, ...p }, false); return g; };
  const otherwise = (g) => act('conditional', { GroupingIdentifier: g, WFControlFlowMode: 1 }, false);
  const close = (name, g) => act(name, { GroupingIdentifier: g, WFControlFlowMode: 2 });
  const item = named('Repeat Item');
  const send = (...fields) => act('downloadurl', {
    WFURL: `${base}/send`, WFHTTPMethod: 'POST', ShowHeaders: true, WFHTTPBodyType: 'Form',
    WFHTTPHeaders: dictionary([entry('X-Pelican', text('1')), entry('X-Pelican-Lang', text(lang))]),
    WFFormValues: dictionary([entry('n', text(named('Repeat Index'))), entry('type', text(kind)), ...fields]),
  });

  act('comment', { WFCommentActionText: say.comment }, false);
  const each = open('repeat.each', { WFInput: ref({ Type: 'ExtensionInput' }) });
  const kind = out(act('getitemtype', { WFInput: ref(item) }), 'Type');

  // A text or a link goes as words, anything else as a file. "Match Text", then "If it found anything":
  // an If that compares words itself loses the word when pasted.
  const wordy = out(act('text.match', { WFMatchTextPattern: WORDY, text: text(kind) }), 'Matches');
  const either = open('conditional', { WFInput: { Type: 'Variable', Variable: ref(wordy) }, WFCondition: 100 });
  const link = out(act('detect.link', { WFInput: ref(item) }), 'URLs');
  const first = out(act('getitemfromlist', { WFInput: ref(link), WFItemSpecifier: 'First Item' }), 'Item from List');
  send(entry('text', text(item)), entry('link', text(first)));
  otherwise(either);
  send(fileEntry('file', item));
  close('conditional', either);

  const results = out(close('repeat.each', each), 'Repeat Results');
  const last = out(act('getitemfromlist', { WFInput: ref(results), WFItemSpecifier: 'Last Item' }), 'Item from List');
  act('notification', { WFNotificationActionTitle: 'Pelican', WFNotificationActionBody: text(last) });
  return list;
}

export function pasteCode(base, say, lang) {
  return actions(base, say, lang).map((a) => { let s = ''; for (const b of bplist(a)) s += String.fromCharCode(b); return btoa(s); }).join('\n');
}
