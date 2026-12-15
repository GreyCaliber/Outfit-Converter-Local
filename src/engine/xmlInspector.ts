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

function getAttr(attrs: string, name: string): string {
  const m = attrs.match(new RegExp(`\\b${name}\\s*=\\s*"([^"]*)"`, 'i'));
  return m ? m[1] : '';
}

function getTagText(block: string, tag: string): string {
  const m = block.match(new RegExp(`<${tag}[^>]*>([\\s\\S]*?)</${tag}>`, 'i'));
  return m ? m[1].trim() : '';
}

export function inspectBodySlideXml(xmlText: string): {
  kind: 'osp' | 'preset' | 'unknown';
  sliderSets: ParsedSliderSet[];
  presets: ParsedPreset[];
} {
  const trimmed = (xmlText || '').trim();
  if (!trimmed) {
    return { kind: 'unknown', sliderSets: [], presets: [] };
  }

  const sliderSets: ParsedSliderSet[] = [];
  const ssetRe = /<SliderSet\b([^>]*)>([\s\S]*?)<\/SliderSet>/gi;
  let m: RegExpExecArray | null;
  while ((m = ssetRe.exec(trimmed)) !== null) {
    const attrs = m[1];
    const body = m[2];
    const name = getAttr(attrs, 'name') || 'Unnamed SliderSet';
    const dataFolder = getTagText(body, 'DataFolder');
    const sourceFile = getTagText(body, 'SourceFile');
    const outputFile = getTagText(body, 'OutputFile');

    const shapes: ParsedSliderSet['shapes'] = [];
    const shapeRe = /<Shape\b([^>]*)>([\s\S]*?)<\/Shape>/gi;
    let sm: RegExpExecArray | null;
    while ((sm = shapeRe.exec(body)) !== null) {
      const target = getAttr(sm[1], 'target');
      const meshName = sm[2].trim();
      shapes.push({
        target,
        meshName,
        isBody: isBodyPartName(target, meshName),
      });
    }

    const sliders: ParsedSliderSet['sliders'] = [];
    const slRe = /<Slider\b([^>]*?)(?:\/>|>([\s\S]*?)<\/Slider>)/gi;
    let slm: RegExpExecArray | null;
    while ((slm = slRe.exec(body)) !== null) {
      const sAttrs = slm[1];
      const sBody = slm[2] || '';
      const sName = getAttr(sAttrs, 'name');
      if (!sName) continue;
      const invert = getAttr(sAttrs, 'invert').toLowerCase() === 'true';
      const hidden = getAttr(sAttrs, 'hidden').toLowerCase() === 'true';
      const zap = getAttr(sAttrs, 'zap').toLowerCase() === 'true';

      const dataRefs: Array<{ target: string; osdRef: string }> = [];
      const dataRe = /<Data\b([^>]*)>([\s\S]*?)<\/Data>/gi;
      let dm: RegExpExecArray | null;
      while ((dm = dataRe.exec(sBody)) !== null) {
        dataRefs.push({
          target: getAttr(dm[1], 'target'),
          osdRef: dm[2].trim(),
        });
      }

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
  const presetRe = /<Preset\b([^>]*)>([\s\S]*?)<\/Preset>/gi;
  while ((m = presetRe.exec(trimmed)) !== null) {
    const attrs = m[1];
    const body = m[2];
    const name = getAttr(attrs, 'name') || 'Unnamed Preset';
    const setName = getAttr(attrs, 'set');
    const sliders: ParsedPreset['sliders'] = [];
    const setSlRe = /<SetSlider\b([^>]*?)\/?>/gi;
    let pm: RegExpExecArray | null;
    while ((pm = setSlRe.exec(body)) !== null) {
      const pAttrs = pm[1];
      const sName = getAttr(pAttrs, 'name');
      if (!sName) continue;
      const size = getAttr(pAttrs, 'size') || 'big';
      const val = Number.parseFloat(getAttr(pAttrs, 'value') || '0');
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
