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

/** The actions, in order. `say` holds the words shown on the iPhone; `base` is https://pc-name.local:port */
export function actions(base, say) {
  const list = [], KEY_FILE = 'pelican-key.txt';
  const act = (name, p = {}, own = true) => {
    const params = own ? { UUID: id(), ...p } : p;
    list.push({ WFWorkflowActionIdentifier: `is.workflow.actions.${name}`, WFWorkflowActionParameters: params });
    return params.UUID;
  };
  const open = (name, p) => { const g = id(); act(name, { GroupingIdentifier: g, WFControlFlowMode: 0, ...p }, false); return g; };
  const otherwise = (g) => act('conditional', { GroupingIdentifier: g, WFControlFlowMode: 1 }, false);
  const close = (name, g) => act(name, { GroupingIdentifier: g, WFControlFlowMode: 2 });
  // "Match Text", then "If it found anything": an If that compares words itself loses the word when pasted, because
  // what a web page answers isn't typed as text.
  const ifHas = (v, words) => {
    const found = out(act('text.match', { WFMatchTextPattern: words, text: text(v) }), 'Matches');
    return open('conditional', { WFInput: { Type: 'Variable', Variable: ref(found) }, WFCondition: 100 });
  };
  const web = (path, method, header, value, more = {}) =>
    out(act('downloadurl', { WFURL: text(base + path), WFHTTPMethod: method, ShowHeaders: true, WFHTTPHeaders: dictionary([entry(header, value)]), ...more }), 'Contents of URL');

  act('comment', { WFCommentActionText: say.comment }, false);

  // The key this iPhone was given, if it has one.
  const file = out(act('documentpicker.open', { WFGetFilePath: KEY_FILE, WFFileErrorIfNotFound: false }), 'File');
  const kept = out(act('detect.text', { WFInput: ref(file) }), 'Text');
  act('setvariable', { WFVariableName: 'PelicanKey', WFInput: ref(kept) }, false);
  const known = web('/check', 'GET', 'X-Pelican-Key', text(named('PelicanKey')));

  // No key, or the PC removed this iPhone: pair with the code on the PC's screen.
  const pair = ifHas(known, 'PELICAN-OK');
  act('comment', { WFCommentActionText: say.paired }, false);
  otherwise(pair);
  const code = out(act('ask', { WFAskActionPrompt: say.code, WFInputType: 'Text' }), 'Provided Input');
  const answer = web('/pair', 'POST', 'X-Pelican-Code', text(code), { WFHTTPBodyType: 'JSON', WFJSONValues: dictionary([]) });
  const answerText = out(act('gettext', { WFTextActionText: text(answer) }), 'Text');
  const good = ifHas(answerText, 'PK1-');
  act('documentpicker.save', { WFInput: ref(answerText), WFAskWhereToSave: false, WFFileDestinationPath: KEY_FILE, WFSaveFileOverwrite: true });
  act('setvariable', { WFVariableName: 'PelicanKey', WFInput: ref(answerText) }, false);
  otherwise(good);
  act('alert', { WFAlertActionTitle: 'Pelican', WFAlertActionMessage: text(answerText), WFAlertActionCancelButtonShown: false });
  act('exit');
  close('conditional', good);
  close('conditional', pair);

  // Send everything that was shared, one file at a time.
  const each = open('repeat.each', { WFInput: ref({ Type: 'ExtensionInput' }) });
  web('/send', 'POST', 'X-Pelican-Key', text(named('PelicanKey')), { WFHTTPBodyType: 'Form', WFFormValues: dictionary([fileEntry('file', named('Repeat Item'))]) });
  const results = out(close('repeat.each', each), 'Repeat Results');
  const last = out(act('getitemfromlist', { WFInput: ref(results), WFItemSpecifier: 'Last Item' }), 'Item from List');
  act('notification', { WFNotificationActionTitle: 'Pelican', WFNotificationActionBody: text(last) });
  return list;
}

export function pasteCode(base, say) {
  return actions(base, say).map((a) => { let s = ''; for (const b of bplist(a)) s += String.fromCharCode(b); return btoa(s); }).join('\n');
}
