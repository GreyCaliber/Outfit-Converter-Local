import { classifySlider, isBodyPartName } from './config.ts';

export interface ParsedSliderSet {
  name: string;
  dataFolder: string;
  sourceFile: string;
  outputFile: string;
  shapes: Array<{
    target: string;
    meshName: string;
    isBody: boolean;
  }>;
  sliders: Array<{
    name: string;
    invert: boolean;
    hidden: boolean;
    zap: boolean;
    classification: ReturnType<typeof classifySlider>;
    dataRefs: Array<{ target: string; osdRef: string }>;
  }>;
  summary: {
    totalSliders: number;
    ignoredCount: number;
    upgradeCount: number;
    copyOnlyCount: number;
  };
}

export interface ParsedPreset {
  name: string;
  setName: string;
  sliders: Array<{
    name: string;
    size: string;
    value: number;
    weight: number;
    classification: ReturnType<typeof classifySlider>;
  }>;
}

interface XmlElementSlice {
  attrs: string;
  body: string;
}

function decodeXmlEntities(text: string): string {
  return text
    .replaceAll('&lt;', '<')
    .replaceAll('&gt;', '>')
    .replaceAll('&quot;', '"')
    .replaceAll('&apos;', "'")
    .replaceAll('&amp;', '&');
}

function stripXmlComments(xml: string): string {
  let out = '';
  let cursor = 0;
  while (cursor < xml.length) {
    const start = xml.indexOf('<!--', cursor);
    if (start === -1) {
      out += xml.slice(cursor);
      break;
    }
    out += xml.slice(cursor, start);
    const end = xml.indexOf('-->', start + 4);
    if (end === -1) break;
    cursor = end + 3;
  }
  return out;
}

function isTagBoundary(ch: string | undefined): boolean {
  return ch === undefined || ch === ' ' || ch === '\t' || ch === '\r' || ch === '\n' || ch === '/' || ch === '>';
}

function extractElements(xml: string, tagName: string): XmlElementSlice[] {
  const results: XmlElementSlice[] = [];
  const lower = xml.toLowerCase();
  const openToken = `<${tagName.toLowerCase()}`;
  const closeToken = `</${tagName.toLowerCase()}>`;
  let cursor = 0;

  while (cursor < xml.length) {
    const start = lower.indexOf(openToken, cursor);
    if (start === -1) break;
    const afterName = start + openToken.length;
    if (!isTagBoundary(xml[afterName])) {
      cursor = afterName;
      continue;
    }
    const openEnd = xml.indexOf('>', afterName);
    if (openEnd === -1) break;

    const rawHeader = xml.slice(afterName, openEnd);
    if (rawHeader.trimEnd().endsWith('/')) {
      const attrs = rawHeader.trimEnd().slice(0, -1);
      results.push({ attrs, body: '' });
      cursor = openEnd + 1;
      continue;
    }

    const closeIdx = lower.indexOf(closeToken, openEnd + 1);
    if (closeIdx === -1) {
      // Unclosed tag: treat as self-contained empty element rather than backtracking.
      results.push({ attrs: rawHeader, body: '' });
      cursor = openEnd + 1;
      continue;
    }

    results.push({
      attrs: rawHeader,
      body: xml.slice(openEnd + 1, closeIdx),
    });
    cursor = closeIdx + closeToken.length;
  }
  return results;
}

function getAttr(attrs: string, name: string): string {
  const target = name.toLowerCase();
  let i = 0;
  const len = attrs.length;

  while (i < len) {
    while (i < len && /\s/.test(attrs[i])) i += 1;
    const nameStart = i;
    while (i < len && /[A-Za-z0-9_:\-.]/.test(attrs[i])) i += 1;
    const attrName = attrs.slice(nameStart, i).toLowerCase();
    if (!attrName) {
      i += 1;
      continue;
    }
    while (i < len && /\s/.test(attrs[i])) i += 1;
    if (attrs[i] !== '=') continue;
    i += 1;
    while (i < len && /\s/.test(attrs[i])) i += 1;
    const quote = attrs[i];
    if (quote !== '"' && quote !== "'") continue;
    i += 1;
    const valStart = i;
    const valEnd = attrs.indexOf(quote, valStart);
    if (valEnd === -1) break;
    const val = attrs.slice(valStart, valEnd);
    i = valEnd + 1;
    if (attrName === target) {
      return decodeXmlEntities(val);
    }
  }
  return '';
}

function getTagText(block: string, tag: string): string {
  const el = extractElements(block, tag)[0];
  return el ? decodeXmlEntities(el.body.trim()) : '';
}

export function inspectBodySlideXml(xmlText: string): {
  kind: 'osp' | 'preset' | 'unknown';
  sliderSets: ParsedSliderSet[];
  presets: ParsedPreset[];
} {
  const trimmed = stripXmlComments((xmlText || '').trim());
  if (!trimmed) {
    return { kind: 'unknown', sliderSets: [], presets: [] };
  }

  const sliderSets: ParsedSliderSet[] = [];
  for (const ssetEl of extractElements(trimmed, 'SliderSet')) {
    const name = getAttr(ssetEl.attrs, 'name') || 'Unnamed SliderSet';
    const dataFolder = getTagText(ssetEl.body, 'DataFolder');
    const sourceFile = getTagText(ssetEl.body, 'SourceFile');
    const outputFile = getTagText(ssetEl.body, 'OutputFile');

    const shapes: ParsedSliderSet['shapes'] = extractElements(ssetEl.body, 'Shape').map((sh) => {
      const target = getAttr(sh.attrs, 'target');
      const meshName = decodeXmlEntities(sh.body.trim());
      return {
        target,
        meshName,
        isBody: isBodyPartName(target, meshName),
      };
    });

    const sliders: ParsedSliderSet['sliders'] = [];
    for (const sl of extractElements(ssetEl.body, 'Slider')) {
      const sName = getAttr(sl.attrs, 'name');
      if (!sName) continue;
      const invert = getAttr(sl.attrs, 'invert').toLowerCase() === 'true';
      const hidden = getAttr(sl.attrs, 'hidden').toLowerCase() === 'true';
      const zap = getAttr(sl.attrs, 'zap').toLowerCase() === 'true';
      const dataRefs = extractElements(sl.body, 'Data').map((dm) => ({
        target: getAttr(dm.attrs, 'target'),
        osdRef: decodeXmlEntities(dm.body.trim()),
      }));

      sliders.push({
        name: sName,
        invert,
        hidden,
        zap,
        classification: classifySlider(sName),
        dataRefs,
      });
    }

    sliderSets.push({
      name,
      dataFolder,
      sourceFile,
      outputFile,
      shapes,
      sliders,
      summary: {
        totalSliders: sliders.length,
        ignoredCount: sliders.filter((s) => s.classification.action === 'ignore').length,
        upgradeCount: sliders.filter((s) => s.classification.action === 'upgrade_existing').length,
        copyOnlyCount: sliders.filter((s) => s.classification.action === 'copy_existing_only').length,
      },
    });
  }

  const presets: ParsedPreset[] = [];
  for (const presetEl of extractElements(trimmed, 'Preset')) {
    const name = getAttr(presetEl.attrs, 'name') || 'Unnamed Preset';
    const setName = getAttr(presetEl.attrs, 'set');
    const sliders: ParsedPreset['sliders'] = [];
    for (const setSl of extractElements(presetEl.body, 'SetSlider')) {
      const sName = getAttr(setSl.attrs, 'name');
      if (!sName) continue;
      const size = getAttr(setSl.attrs, 'size') || 'big';
      const val = Number.parseFloat(getAttr(setSl.attrs, 'value') || '0');
      sliders.push({
        name: sName,
        size,
        value: Number.isFinite(val) ? val : 0,
        weight: Number.isFinite(val) ? val / 100.0 : 0,
        classification: classifySlider(sName),
      });
    }
    presets.push({ name, setName, sliders });
  }

  const kind = sliderSets.length > 0 ? 'osp' : presets.length > 0 ? 'preset' : 'unknown';
  return { kind, sliderSets, presets };
}
