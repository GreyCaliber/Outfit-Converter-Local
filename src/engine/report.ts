export interface ClusterFinding {
  base_label?: string;
  label?: string;
  finding_id?: string;
  max_depth?: number;
  p99_depth?: number;
  size?: number;
  bbox?: number[][];
  rest_center?: number[];
}

export interface PoseRecord {
  pose_key: string;
  pen_confirmed?: number;
  pen_suspect?: number;
  pen_tris?: number;
  pen_max?: number;
  pen_overhang?: number;
  body_poke?: number;
  spike_verts?: number;
  spike_max_dev?: number;
  fold_tris?: number;
  crush?: number;
  smear?: number;
  n_contact?: number;
  tris_count?: number;
  worst_edge_stretch?: number;
  stretch_edges?: number;
  clusters?: ClusterFinding[];
}

export interface ShapeRecord {
  key: string;
  mod?: string;
  osp?: string;
  sliderset?: string;
  shape?: string;
  pose_key?: string;
  mesh_hash?: string;
  delta_hash?: string;
  pen_confirmed?: number;
  pen_suspect?: number;
  pen_tris?: number;
  pen_max?: number;
  pen_overhang?: number;
  body_poke?: number;
  spike_verts?: number;
  spike_max_dev?: number;
  fold_tris?: number;
  crush?: number;
  smear?: number;
  n_contact?: number;
  tris_count?: number;
  worst_edge_stretch?: number;
  stretch_edges?: number;
  area_contact?: number;
  clusters?: ClusterFinding[];
  per_pose?: PoseRecord[];
  sweep?: Record<
    string,
    {
      diagnostic?: boolean;
      first_fail_t?: Record<string, number | null>;
    }
  >;
}

export interface BenchRunData {
  extra?: {
    ignored_shapes?: string[];
    mode?: string;
    run_id?: string;
  };
  fingerprint?: Record<string, unknown>;
  records: ShapeRecord[];
}

export const DEFAULT_TEMP_PRESETS = new Set(['DevourmentBelly', 'BVore', 'HyperBVore']);
export const DIAGNOSTIC_SWEEP_BASES = new Set(['WG1.2Only', 'PlusXLOnly']);
export const DEFAULT_TEMP_CAPS: Record<string, [number, number]> = {
  BVore: [5.0, 13.0],
  HyperBVore: [5.0, 14.0],
  DevourmentBelly: [20.0, 29.0],
  _default: [20.0, 29.0],
};
export const TEMP_EDGE_PROXY_CAP = 20.0;

export function smearPct(rec: Partial<ShapeRecord | PoseRecord>): number {
  const tris = Math.max(Number(rec.tris_count || 0), 1);
  return rec.tris_count ? (100.0 * Number(rec.smear || 0)) / tris : 0.0;
}

export function confPct(rec: Partial<ShapeRecord | PoseRecord>): number {
  const nc = Number(rec.n_contact || 0);
  if (nc <= 0) return 0.0;
  return (100.0 * Number(rec.pen_confirmed || 0)) / nc;
}

export function shortLabel(rec: ShapeRecord, extraCount = 0): string {
  let sset = rec.sliderset || '';
  const shape = rec.shape || '';
  const pose = rec.pose_key || '';
  for (const prefix of ['Bikini Replacer (TEWOBA) - ', 'Bikini Replacer - ', 'BWY 3BA - clothes ']) {
    if (sset.startsWith(prefix)) {
      sset = sset.slice(prefix.length);
      break;
    }
  }
  if (sset.endsWith(' (3BA)')) {
    sset = sset.slice(0, -6);
  }
  let base = sset && shape ? `${sset} / ${shape}` : rec.key || shape || sset || '?';
  if (extraCount > 0) base = `${base} (+${extraCount})`;
  if (pose) base = `${base} [${pose}]`;
  return base;
}

export function sortSeverityScore(rec: ShapeRecord): number {
  const penPct = confPct(rec);
  const sPct = smearPct(rec);
  const spk = Number(rec.spike_verts || 0);
  const spkDev = Number(rec.spike_max_dev || 0);
  const poke = Number(rec.body_poke || 0);
  const folds = Number(rec.fold_tris || 0);
  return (
    Number(rec.pen_confirmed || 0) +
    0.25 * poke +
    15.0 * Number(rec.pen_max || 0) +
    10.0 * penPct +
    40.0 * spk +
    12.0 * folds +
    15.0 * spkDev +
    8.0 * Number(rec.crush || 0) +
    6.0 * sPct
  );
}

export function groupIdenticalRecords(records: ShapeRecord[]): Array<{ rep: ShapeRecord; aliases: string[] }> {
  const groups = new Map<string, ShapeRecord[]>();
  const sorted = [...records].sort((a, b) => String(a.key || '').localeCompare(String(b.key || '')));
  for (const rec of sorted) {
    const gk =
      rec.mesh_hash && rec.delta_hash ? `md|${rec.mesh_hash}|${rec.delta_hash}` : `key|${rec.key || ''}`;
    const arr = groups.get(gk);
    if (arr) arr.push(rec);
    else groups.set(gk, [rec]);
  }
  return Array.from(groups.values()).map((items) => ({
    rep: items[0],
    aliases: items.map((r) => r.key || ''),
  }));
}

export function judgeClipLabel(s1: {
  pen_confirmed: number;
  pen_tris: number;
  body_poke: number;
  pen_max: number;
  n_contact: number;
}): 'clean' | 'minor' | 'clipping' {
  const pct = s1.n_contact > 0 ? (100.0 * s1.pen_confirmed) / s1.n_contact : 0.0;
  if (s1.pen_confirmed <= 2 && s1.pen_tris <= 2 && s1.body_poke < 10 && s1.pen_max <= 0.1) {
    return 'clean';
  }
  if (s1.body_poke >= 40) return 'clipping';
  if ((s1.pen_confirmed === 0 && s1.pen_tris === 0 && s1.body_poke >= 10) || pct <= 1.5 || s1.pen_max <= 0.35) {
    return 'minor';
  }
  return 'clipping';
}

export function judgeDistortLabel(s1: {
  spike_verts: number;
  fold_tris: number;
  tris_count: number;
  worst_edge_stretch: number;
  stretch_edges: number;
  crush: number;
  smear: number;
}): 'clean' | 'minor' | 'spiky' {
  const smearP = s1.tris_count > 0 ? (100.0 * s1.smear) / s1.tris_count : 0.0;
  const foldP = s1.tris_count > 0 ? (100.0 * s1.fold_tris) / s1.tris_count : 0.0;
  if (
    s1.spike_verts > 0 ||
    foldP >= 5.0 ||
    (s1.worst_edge_stretch >= 8.0 && s1.stretch_edges > 0) ||
    smearP >= 30.0
  ) {
    return 'spiky';
  }
  if (foldP >= 1.5 || s1.crush >= 15 || smearP >= 12.0 || s1.stretch_edges >= 2) {
    return 'minor';
  }
  return 'clean';
}

export interface PoseCompareResult {
  pose_key: string;
  status: 'BETTER' | 'WORSE' | 'MIXED' | 'DRIFT' | 'SAME';
  improved: boolean;
  regressed: boolean;
  drift: boolean;
  is_temp: boolean;
  ca: number;
  cb: number;
  da: number;
  db: number;
  sa: number;
  sb: number;
  cra: number;
  crb: number;
  pka: number;
  pkb: number;
  fla: number;
  flb: number;
  ea: number;
  eb: number;
}

export function classifyPoseChange(
  poseA: PoseRecord,
  poseB: PoseRecord,
  isTemp = false,
  nContactA = 0,
  nContactB = 0,
): PoseCompareResult {
  const ca = Number(poseA.pen_confirmed || 0);
  const cb = Number(poseB.pen_confirmed || 0);
  const ta = Number(poseA.pen_tris || 0);
  const tb = Number(poseB.pen_tris || 0);
  const da = Number(poseA.pen_max || 0);
  const db = Number(poseB.pen_max || 0);
  const cra = Number(poseA.crush || 0);
  const crb = Number(poseB.crush || 0);
  const hasSpikes = poseA.spike_verts !== undefined && poseB.spike_verts !== undefined;
  const sa = Number(poseA.spike_verts || 0);
  const sb = Number(poseB.spike_verts || 0);
  const ea = Number(poseA.worst_edge_stretch || 0);
  const eb = Number(poseB.worst_edge_stretch || 0);
  const pka = Number(poseA.body_poke || 0);
  const pkb = Number(poseB.body_poke || 0);
  const fla = Number(poseA.fold_tris || 0);
  const flb = Number(poseB.fold_tris || 0);

  let regressed = false;
  let improved = false;
  let drift = false;

  if (hasSpikes) {
    if (sb > sa) regressed = true;
    else if (sb < sa) improved = true;
  }

  if (isTemp) {
    const base = String(poseB.pose_key || poseA.pose_key || '').split('@')[0];
    const [capD, capPct] = DEFAULT_TEMP_CAPS[base] || DEFAULT_TEMP_CAPS._default;
    const ncA = Number(poseA.n_contact || nContactA || 0);
    const ncB = Number(poseB.n_contact || nContactB || 0);
    const pctA = ncA > 0 ? (100.0 * ca) / ncA : 0.0;
    const pctB = ncB > 0 ? (100.0 * cb) / ncB : 0.0;

    if (!hasSpikes && eb > TEMP_EDGE_PROXY_CAP && eb > ea + 0.5) regressed = true;
    const overA = da > capD || (ncA > 0 && pctA > capPct);
    const overB = db > capD || (ncB > 0 && pctB > capPct);
    if (overB) {
      if (!overA) regressed = true;
      else {
        const ratchetC = Math.max(3, 0.1 * ca);
        if (cb - ca > ratchetC || db - da > 0.5) regressed = true;
      }
    } else if (overA && !overB) {
      improved = true;
    }
    if (cb !== ca || tb !== ta || Math.abs(db - da) > 1e-4 || sb !== sa) drift = true;
  } else {
    const sigC = Math.max(3.0, 0.05 * ca);
    const sigT = Math.max(3.0, 0.05 * ta);
    const sigCr = Math.max(2.0, 0.1 * cra);
    if (cb - ca >= sigC || tb - ta >= sigT || db - da >= 0.25 || crb - cra >= sigCr) regressed = true;
    if (ca - cb >= sigC || ta - tb >= sigT || da - db >= 0.25 || cra - crb >= sigCr) improved = true;
    if (cb !== ca || tb !== ta || Math.abs(db - da) > 1e-4 || crb !== cra || sb !== sa) drift = true;

    if (poseA.body_poke !== undefined && poseB.body_poke !== undefined) {
      const sigPk = Math.max(5.0, 0.05 * pka);
      if (pkb - pka >= sigPk) regressed = true;
      else if (pka - pkb >= sigPk) improved = true;
      if (pkb !== pka) drift = true;
    }
    if (poseA.pen_overhang !== undefined && poseB.pen_overhang !== undefined) {
      const oha = Number(poseA.pen_overhang || 0);
      const ohb = Number(poseB.pen_overhang || 0);
      const sigOh = Math.max(5.0, 0.1 * oha);
      if (ohb - oha >= sigOh) regressed = true;
      else if (oha - ohb >= sigOh) improved = true;
      if (ohb !== oha) drift = true;
    }
    if (poseA.fold_tris !== undefined && poseB.fold_tris !== undefined) {
      const sigFl = Math.max(2.0, 0.1 * fla);
      if (flb - fla >= sigFl) regressed = true;
      else if (fla - flb >= sigFl) improved = true;
      if (flb !== fla) drift = true;
    }
    if (poseA.worst_edge_stretch !== undefined && poseB.worst_edge_stretch !== undefined) {
      if (eb >= 6.0 && eb - ea >= 1.0) regressed = true;
      else if (ea >= 6.0 && ea - eb >= 1.0) improved = true;
      if (Math.abs(eb - ea) >= 1.0) drift = true;
    }
  }

  let status: PoseCompareResult['status'] = 'SAME';
  if (regressed && improved) status = 'MIXED';
  else if (regressed) status = 'WORSE';
  else if (improved) status = 'BETTER';
  else if (drift) status = 'DRIFT';

  return {
    pose_key: poseB.pose_key || poseA.pose_key || '',
    status,
    improved,
    regressed,
    drift,
    is_temp: isTemp,
    ca,
    cb,
    da,
    db,
    sa,
    sb,
    cra,
    crb,
    pka,
    pkb,
    fla,
    flb,
    ea,
    eb,
  };
}

export function compareRunsV2(runA: BenchRunData, runB: BenchRunData) {
  const grpA = groupIdenticalRecords(runA.records || []);
  const grpB = groupIdenticalRecords(runB.records || []);
  const mapA = new Map(grpA.map((g) => [g.rep.key, g]));
  const mapB = new Map(grpB.map((g) => [g.rep.key, g]));

  const keys = Array.from(new Set([...mapA.keys(), ...mapB.keys()])).sort();
  const rows: Array<{
    key: string;
    label: string;
    status: 'BETTER' | 'WORSE' | 'MIXED' | 'DRIFT' | 'SAME' | 'MISSING' | 'NEW';
    worstPose?: PoseCompareResult;
    poseCount: number;
    regressions: number;
  }> = [];

  const counts = {
    grouped: keys.length,
    better: 0,
    same: 0,
    drift: 0,
    mixed: 0,
    worse: 0,
    missing: 0,
    newShapes: 0,
    regressions: 0,
  };

  let totConfA = 0;
  let totConfB = 0;
  let totSpkA = 0;
  let totSpkB = 0;
  let totPokeA = 0;
  let totPokeB = 0;
  let totFoldA = 0;
  let totFoldB = 0;
  let totCrushA = 0;
  let totCrushB = 0;
  const confDeltas: number[] = [];

  for (const key of keys) {
    const ga = mapA.get(key);
    const gb = mapB.get(key);
    if (!ga && gb) {
      counts.newShapes += 1;
      rows.push({ key, label: shortLabel(gb.rep, gb.aliases.length - 1), status: 'NEW', poseCount: 0, regressions: 0 });
      continue;
    }
    if (ga && !gb) {
      counts.missing += 1;
      counts.regressions += 1;
      rows.push({ key, label: shortLabel(ga.rep, ga.aliases.length - 1), status: 'MISSING', poseCount: 0, regressions: 1 });
      continue;
    }
    if (!ga || !gb) continue;
    const ra = ga.rep;
    const rb = gb.rep;
    totConfA += Number(ra.pen_confirmed || 0);
    totConfB += Number(rb.pen_confirmed || 0);
    totSpkA += Number(ra.spike_verts || 0);
    totSpkB += Number(rb.spike_verts || 0);
    totPokeA += Number(ra.body_poke || 0);
    totPokeB += Number(rb.body_poke || 0);
    totFoldA += Number(ra.fold_tris || 0);
    totFoldB += Number(rb.fold_tris || 0);
    totCrushA += Number(ra.crush || 0);
    totCrushB += Number(rb.crush || 0);
    confDeltas.push(Number(rb.pen_confirmed || 0) - Number(ra.pen_confirmed || 0));

    const posesA = new Map((ra.per_pose || []).map((p) => [p.pose_key, p]));
    const posesB = new Map((rb.per_pose || []).map((p) => [p.pose_key, p]));
    const commonPoses = Array.from(posesA.keys()).filter((pk) => posesB.has(pk));

    const results: PoseCompareResult[] = [];
    for (const pk of commonPoses) {
      const base = pk.split('@')[0];
      const isDiag = DIAGNOSTIC_SWEEP_BASES.has(base);
      const isTemp = DEFAULT_TEMP_PRESETS.has(base);
      const res = classifyPoseChange(
        posesA.get(pk)!,
        posesB.get(pk)!,
        isTemp,
        ra.n_contact || 0,
        rb.n_contact || 0,
      );
      if (isDiag) {
        res.regressed = false;
        res.improved = false;
        if (res.status === 'WORSE' || res.status === 'MIXED' || res.status === 'BETTER') {
          res.status = 'DRIFT';
        }
      }
      results.push(res);
    }

    const regCount = results.filter((r) => r.regressed).length;
    const impCount = results.filter((r) => r.improved).length;
    const driftCount = results.filter((r) => r.drift).length;

    let sweepReg = false;
    let sweepImp = false;
    const sweepA = ra.sweep || {};
    const sweepB = rb.sweep || {};
    for (const bname of Object.keys(sweepA)) {
      if (!sweepB[bname] || sweepB[bname].diagnostic || DIAGNOSTIC_SWEEP_BASES.has(bname)) continue;
      const fa = sweepA[bname].first_fail_t || {};
      const fb = sweepB[bname].first_fail_t || {};
      for (const cls of ['Conf', 'body_poke', 'Spk', 'Crsh', 'stretch']) {
        const ea = fa[cls] === null || fa[cls] === undefined ? 2.0 : Number(fa[cls]);
        const eb = fb[cls] === null || fb[cls] === undefined ? 2.0 : Number(fb[cls]);
        if (eb < ea - 1e-6) sweepReg = true;
        else if (eb > ea + 1e-6) sweepImp = true;
      }
    }

    let status: 'BETTER' | 'WORSE' | 'MIXED' | 'DRIFT' | 'SAME' = 'SAME';
    if ((regCount > 0 || sweepReg) && (impCount > 0 || sweepImp)) status = 'MIXED';
    else if (regCount > 0 || sweepReg) status = 'WORSE';
    else if (impCount > 0 || sweepImp) status = 'BETTER';
    else if (driftCount > 0) status = 'DRIFT';

    if (status === 'BETTER') counts.better += 1;
    else if (status === 'SAME') counts.same += 1;
    else if (status === 'DRIFT') counts.drift += 1;
    else if (status === 'MIXED') counts.mixed += 1;
    else if (status === 'WORSE') counts.worse += 1;
    if (regCount > 0 || sweepReg) counts.regressions += 1;

    const worstPose =
      results.find((r) => r.regressed) || results.find((r) => r.improved) || results[0];

    rows.push({
      key,
      label: shortLabel(rb, gb.aliases.length - 1),
      status,
      worstPose,
      poseCount: results.length,
      regressions: regCount,
    });
  }

  confDeltas.sort((a, b) => a - b);
  const mid = Math.floor(confDeltas.length / 2);
  const medianConfDelta =
    confDeltas.length === 0
      ? 0
      : confDeltas.length % 2 === 1
        ? confDeltas[mid]
        : (confDeltas[mid - 1] + confDeltas[mid]) / 2;

  return {
    counts,
    totals: {
      conf_a: totConfA,
      conf_b: totConfB,
      spikes_a: totSpkA,
      spikes_b: totSpkB,
      poke_a: totPokeA,
      poke_b: totPokeB,
      fold_a: totFoldA,
      fold_b: totFoldB,
      crush_a: totCrushA,
      crush_b: totCrushB,
      median_conf_delta: medianConfDelta,
    },
    fingerprint_a: runA.fingerprint || null,
    fingerprint_b: runB.fingerprint || null,
    rows,
  };
}
