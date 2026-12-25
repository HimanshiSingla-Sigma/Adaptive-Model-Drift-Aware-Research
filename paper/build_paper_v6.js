// Builds paper/AMDA_Research_Paper_v6.docx (short paper in simple language) from the experiment results (experiments/results: paper_v2, benefit_gate_v1, real_streams_v1)
// and the figures. Tables are generated from the CSVs, so their numbers cannot drift from the runs.
// Run: NODE_PATH=<dir with docx-js>/node_modules node paper/build_paper_v6.js
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, ImageRun, AlignmentType, WidthType,
  BorderStyle, ShadingType, LevelFormat, Header, Footer, PageNumber, HeadingLevel, TabStopType,
  Math: OMath, MathRun, MathFraction, MathSubScript, MathSuperScript, MathSubSuperScript, MathSum, MathRadical,
  MathRoundBrackets, MathCurlyBrackets, MathIntegral,
} = require("docx");

// ---------------------------------------------------------------- native Word equations (OMML)
const A = (x) => (Array.isArray(x) ? x.flat(Infinity) : [x]).map((e) => (typeof e === "string" ? new MathRun(e) : e));
const sub = (b, s) => new MathSubScript({ children: A(b), subScript: A(s) });
const sup = (b, s) => new MathSuperScript({ children: A(b), superScript: A(s) });
const subsup = (b, s, p) => new MathSubSuperScript({ children: A(b), subScript: A(s), superScript: A(p) });
const frac = (n, d) => new MathFraction({ numerator: A(n), denominator: A(d) });
const sum = (lo, hi, body) => (hi === "" ? [sub("\u2211", lo), " ", ...A(body)] : new MathSum({ children: A(body), subScript: A(lo), superScript: A(hi) }));
const sqrt = (x) => new MathRadical({ children: A(x) });
const rb = (x) => new MathRoundBrackets({ children: A(x) });
const cb = (x) => new MathCurlyBrackets({ children: A(x) });
// No-limit n-ary operators are written as a plain symbol: docx-js emits schema-invalid XML for them
const integral = (body) => [new MathRun("\u222b "), ...A(body)];
let eqNo = 0, eqPrefix = "";

const ROOT = path.resolve(__dirname, "..");
const RES = path.join(ROOT, "experiments/results/paper_v2/analysis");
const FIG = path.join(ROOT, "paper/figures");
const OUT = path.join(ROOT, "paper/AMDA_Research_Paper_v6.docx");
const FONT = "Times New Roman";
const CONTENT_W = 9360; // US Letter, 1-inch margins

// ---------------------------------------------------------------- data
function readCsv(file) {
  const [head, ...rows] = fs.readFileSync(path.join(RES, file), "utf8").trim().split(/\r?\n/);
  const keys = head.split(",");
  return rows.map((r) => Object.fromEntries(r.split(",").map((v, i) => [keys[i], v])));
}
const summary = readCsv("summary.csv");
const comps = readCsv("comparisons.csv");
const recovery = readCsv("recovery.csv");
const sens = readCsv("sensitivity.csv");
const costs = JSON.parse(fs.readFileSync(path.join(ROOT, "experiments/results/costs_v1/costs.json"), "utf8"));
const get = (stream, model, variant) => summary.find((r) => r.stream === stream && r.model === model && r.variant === variant);
const cmp = (stream, model, base) => comps.find((r) => r.stream === stream && r.model === model && r.baseline === base);
const rec = (stream, model, variant) => recovery.find((r) => r.stream === stream && r.model === model && r.variant === variant);
const f3 = (x) => Number(x).toFixed(3);
const f4 = (x) => Number(x).toFixed(4);
const f1 = (x) => Number(x).toFixed(1);
const signed = (x, d = 3) => (Number(x) >= 0 ? "+" : "−") + Math.abs(Number(x)).toFixed(d);

// ---------------------------------------------------------------- text helpers
// Inline maths: x_t, x_{t,k}, x^{lab}, x^(m), x^r -> real subscripts / superscripts. A bare _ or ^ converts only
// after a short symbol (1-2 characters, e.g. R_t, F̂_t, Δ∗_b) and only for 1-3 characters, so identifiers such as
// multi_metric_v1 or n_estimators are left as written.
const SCRIPT = /(_|\^)(\{[^}]*\}|\([^)]*\)|[\p{L}\p{N}′∗]{1,3}(?![\p{L}\p{N}_]))/gu;
function scripted(text, style) {
  const out = [];
  let last = 0, m;
  SCRIPT.lastIndex = 0;
  while ((m = SCRIPT.exec(text))) {
    const before = text.slice(0, m.index);
    const baseTok = (before.match(/[\p{L}\p{N}\p{M}∗*‾̂]+$/u) || [""])[0];
    const prev = before.slice(-1);
    const afterScript = out.length && (out[out.length - 1].__script);
    const braced = m[2].startsWith("{") || m[2].startsWith("(");
    const shortBase = baseTok.length > 0 && [...baseTok].length <= 2;
    if (!(braced || shortBase || prev === ")" || (afterScript && m.index === last))) continue;
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), font: FONT, ...style }));
    const inner = m[2].startsWith("{") ? m[2].slice(1, -1) : m[2];
    const r = new TextRun({ text: inner, font: FONT, ...style, [m[1] === "_" ? "subScript" : "superScript"]: true });
    r.__script = true;
    out.push(r);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), font: FONT, ...style }));
  return out;
}
// Inline markup: *italic*, **bold**
function runs(text, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(...scripted(text.slice(last, m.index), base));
    const t = m[0];
    if (t.startsWith("**")) out.push(...scripted(t.slice(2, -2), { bold: true, ...base }));
    else out.push(...scripted(t.slice(1, -1), { italics: true, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(...scripted(text.slice(last), base));
  return out;
}
// Paragraph flow in journal style: first-line indent and no gap between paragraphs, except the first paragraph after
// a "block" (heading, caption, table, figure, equation, list), which starts flush left. Text that continues a
// sentence after an equation therefore reads as one sentence.
let afterBlock = true;
const block = (x) => { afterBlock = true; return x; };
const P = (text, opts = {}) => {
  const indentFirst = !afterBlock && !opts.noIndent && opts.align === undefined;
  afterBlock = false;
  return new Paragraph({
    children: runs(text, { size: 22 }), alignment: opts.align ?? AlignmentType.JUSTIFIED,
    spacing: { before: 0, after: 60, line: 264 }, indent: indentFirst ? { firstLine: 340 } : opts.indent,
    keepNext: opts.keepNext, widowControl: true,
  });
};
const heading = (level, text, size, opts) => block(new Paragraph({
  heading: level, keepNext: true, keepLines: true, spacing: opts.spacing,
  children: [new TextRun({ text, font: FONT, size, color: "000000", bold: opts.bold, italics: opts.italics })],
}));
const H1 = (text) => heading(HeadingLevel.HEADING_1, text, 26, { bold: true, spacing: { before: 340, after: 140 } });
const H2 = (text) => heading(HeadingLevel.HEADING_2, text, 23, { bold: true, spacing: { before: 240, after: 100 } });
const H3 = (text) => heading(HeadingLevel.HEADING_3, text, 22, { italics: true, spacing: { before: 180, after: 80 } });
// Numbered display equation: centred Word equation, number at the right margin. `label` records the number for
// later references in the text (eq.label).
const eq = {};
const EQ = (parts, label) => {
  eqNo += 1;
  if (label) eq[label] = eqNo;
  return block(new Paragraph({
    children: [new TextRun({ text: "\t", font: FONT }), new OMath({ children: A(parts) }),
      new TextRun({ text: `\t(${eqPrefix}${eqNo})`, font: FONT, size: 22 })],
    tabStops: [{ type: TabStopType.CENTER, position: CONTENT_W / 2 }, { type: TabStopType.RIGHT, position: CONTENT_W }],
    spacing: { before: 120, after: 120 }, keepLines: true,
  }));
};
// Proposition / proof blocks, set off by an indent on both sides
const PROP = (title, text) => block(new Paragraph({ children: [...runs(`**${title}** `, { size: 22 }), ...runs(text, { size: 22, italics: true })],
  alignment: AlignmentType.JUSTIFIED, spacing: { before: 140, after: 60, line: 264 }, indent: { left: 400, right: 400 }, keepNext: true }));
const PROOF = (text) => block(new Paragraph({ children: [...runs("*Proof.* ", { size: 22 }), ...runs(text + "  □", { size: 22 })],
  alignment: AlignmentType.JUSTIFIED, spacing: { after: 160, line: 264 }, indent: { left: 400, right: 400 } }));
const BUL = (text) => block(new Paragraph({ children: runs(text, { size: 22 }), numbering: { reference: "bullets", level: 0 }, spacing: { after: 50, line: 264 }, alignment: AlignmentType.JUSTIFIED }));
const NUM = (text) => block(new Paragraph({ children: runs(text, { size: 22 }), numbering: { reference: "contrib", level: 0 }, spacing: { after: 50, line: 264 }, alignment: AlignmentType.JUSTIFIED }));
// Captions: 9 pt; figure captions below the figure, table captions above the table
const CAP = (text) => block(new Paragraph({ children: runs(text, { size: 18 }), alignment: AlignmentType.JUSTIFIED, spacing: { before: 60, after: 240, line: 240 } }));
const TCAP = (text) => block(new Paragraph({ children: runs(text, { size: 18 }), alignment: AlignmentType.JUSTIFIED, spacing: { before: 220, after: 80, line: 240 }, keepNext: true }));

function figure(file, widthIn, caption) {
  const buf = fs.readFileSync(path.join(file));
  const png = { w: buf.readUInt32BE(16), h: buf.readUInt32BE(20) };
  const w = Math.round(Math.min(widthIn, 6.3) * 96);
  const h = Math.round((w * png.h) / png.w);
  return [
    block(new Paragraph({ children: [new ImageRun({ type: "png", data: buf, transformation: { width: w, height: h },
      altText: { title: caption.slice(0, 60), description: caption, name: path.basename(file) } })],
      alignment: AlignmentType.CENTER, spacing: { before: 200, after: 60 }, keepNext: true })),
    CAP(caption),
  ];
}

// Three-line tables (thick top rule, thin rule under the header, thick bottom rule; no vertical lines).
// opts.group = column index whose repeated values are shown once, with a hairline between groups.
const THICK = { style: BorderStyle.SINGLE, size: 12, color: "000000" };
const THIN = { style: BorderStyle.SINGLE, size: 6, color: "000000" };
const HAIR = { style: BorderStyle.SINGLE, size: 2, color: "A6A6A6" };
const NONE = { style: BorderStyle.NONE, size: 0, color: "FFFFFF" };
function table(header, rows, widths, opts = {}) {
  const total = widths.reduce((a, b) => a + b, 0);
  const g = opts.group;
  const cell = (text, i, { head = false, top = NONE, bottom = NONE } = {}) => new TableCell({
    width: { size: widths[i], type: WidthType.DXA },
    margins: { top: 45, bottom: 45, left: 70, right: 70 },
    borders: { top, left: NONE, bottom, right: NONE },
    // A blank cell still gets a run at the table's size, otherwise its line height falls back to the 11 pt default
    children: [new Paragraph({ children: runs(String(text) === "" ? " " : String(text), { size: opts.size ?? 17, bold: head }),
      run: { size: opts.size ?? 17 }, spacing: { before: 0, after: 0, line: 228 },
      alignment: i === 0 || opts.leftAll ? AlignmentType.LEFT : AlignmentType.CENTER })],
  });
  const body = rows.map((r, ri) => {
    const newGroup = g !== undefined && ri > 0 && r[g] !== rows[ri - 1][g];
    const shown = g !== undefined && ri > 0 && !newGroup ? r.map((c, i) => (i === g ? "" : c)) : r;
    return new TableRow({ cantSplit: true, children: shown.map((c, i) => cell(c, i, {
      top: newGroup ? HAIR : NONE, bottom: ri === rows.length - 1 ? THICK : NONE })) });
  });
  afterBlock = true;
  return [
    new Table({
      width: { size: total, type: WidthType.DXA }, columnWidths: widths, alignment: AlignmentType.CENTER,
      borders: { top: THICK, left: NONE, bottom: THICK, right: NONE, insideHorizontal: NONE, insideVertical: NONE },
      rows: [new TableRow({ tableHeader: true, cantSplit: true, children: header.map((h, i) => cell(h, i, { head: true, top: THICK, bottom: THIN })) }), ...body],
    }),
    new Paragraph({ children: [], spacing: { before: 0, after: 120 } }),
  ];
}

// ---------------------------------------------------------------- tables from results
const NAMES = { A0: "A0 AMDA (full)", A0NG: "A0 without gate", A1: "A1 no REUSE", A2: "A2 no cost", B0: "B0 static",
  B1: "B1 periodic (P = 5)", B2: "B2 drift-triggered", B3: "B3 always update" };

function elec2Table(model) {
  const vs = model === "sgd" ? ["A0", "A0NG", "A1", "A2", "B0", "B1", "B2", "B3"] : ["A0", "A0NG", "A1", "A2", "B0", "B1", "B2"];
  const rows = vs.map((v) => {
    const r = get("ELEC2", model, v);
    return [NAMES[v], `${f4(r.macro_f1_mean)} ± ${f4(r.macro_f1_sd)}`, f4(r.accuracy_mean), f1(r.cost_mean),
      f1(r.retrain_mean), f1(r.update_mean), f1(r.reuse_mean), f1(r.promotions_mean), f1(r.gate_rejections_mean)];
  });
  return table(["Variant", "Macro-F1", "Accuracy", "Cost", "Retrain", "Update", "Reuse", "Promoted", "Rejected"],
    rows, [1900, 1500, 880, 760, 860, 860, 780, 920, 900]);
}

const SC = ["S1_STABLE", "S2_COVARIATE", "S3_PRIOR", "S4_CONCEPT", "S5_RECURRING", "S6_TRANSIENT", "S7_GRADUAL"];
const SCN = { S1_STABLE: "S1 stable", S2_COVARIATE: "S2 covariate", S3_PRIOR: "S3 prior", S4_CONCEPT: "S4 concept",
  S5_RECURRING: "S5 recurring", S6_TRANSIENT: "S6 transient", S7_GRADUAL: "S7 gradual" };
function synthTable(model) {
  const vs = model === "sgd" ? ["A0", "A1", "A2", "B0", "B1", "B2", "B3"] : ["A0", "A1", "A2", "B0", "B1", "B2"];
  const rows = SC.map((s) => [SCN[s], ...vs.map((v) => { const r = get(s, model, v); return `${f3(r.macro_f1_mean)} (${f1(r.cost_mean)})`; })]);
  const w = model === "sgd" ? [1290, 1153, 1153, 1153, 1153, 1153, 1153, 1152] : [1500, 1310, 1310, 1310, 1310, 1310, 1310];
  return table(["Scenario", ...vs], rows, w);
}

function cmpTable() {
  const rows = [];
  const add = (s, m, b) => {
    const c = cmp(s, m, b);
    if (!c) return;
    rows.push([`${s === "ELEC2" ? "ELEC2" : SCN[s]}`, m === "rf" ? "RF" : "SGD", b,
      `${signed(c.delta_f1_A0_minus_baseline, 4)} [${signed(c.ci95_low, 4)}, ${signed(c.ci95_high, 4)}]`,
      signed(c.delta_cost_A0_minus_baseline, 1), `${c.batches_A0_better} / ${c.batches_A0_worse}`]);
  };
  for (const s of ["ELEC2", ...SC]) for (const m of ["rf", "sgd"]) for (const b of (m === "sgd" ? ["B1", "B2", "B3"] : ["B1", "B2"])) add(s, m, b);
  return table(["Stream", "Model", "Baseline", "Δ macro-F1 [95% CI]", "Δ cost", "Batches better / worse"],
    rows, [1700, 900, 1000, 3060, 1000, 1700], { group: 0 });
}

function recTable() {
  const scen = ["S3_PRIOR", "S4_CONCEPT", "S5_RECURRING", "S6_TRANSIENT"];
  const vs = ["A0", "B1", "B2"];
  const rows = [];
  for (const m of ["rf", "sgd"]) for (const s of scen) {
    rows.push([SCN[s], m === "rf" ? "RF" : "SGD", ...vs.map((v) => {
      const r = rec(s, m, v);
      return `${f1(r.recovery_mean)}${Number(r.censored_runs) > 0 ? ` (${r.censored_runs} cens.)` : ""} / ${f3(r.post_drift_f1_mean)}`;
    })]);
  }
  return table(["Scenario", "Model", "A0: batches / post-drift F1", "B1: batches / post-drift F1", "B2: batches / post-drift F1"],
    rows, [1500, 800, 2353, 2353, 2354]);
}

function sensitivityTable() {
  const VN = { A0_RC05: "Relative costs × 0.5", A0_RC2: "Relative costs × 2", A0_L025: "λ = 0.25", A0_L1: "λ = 1.0" };
  const rows = [];
  for (const v of ["A0_RC05", "A0_RC2", "A0_L025", "A0_L1"]) for (const m of ["rf", "sgd"]) {
    const r = sens.find((x) => x.variant === v && x.model === m);
    if (!r) continue;
    rows.push([VN[v], m === "rf" ? "RF" : "SGD", `${signed(r.d_f1_mean, 4)} [${signed(r.d_f1_min, 3)}, ${signed(r.d_f1_max, 3)}]`,
      signed(r.d_cost_mean, 2), `${(100 * Number(r.agree_mean)).toFixed(1)}% (${(100 * Number(r.agree_min)).toFixed(0)}%)`,
      `${r.ranking_flips} / ${r.ranking_comparisons}`]);
  }
  return table(["Assumption changed", "Model", "Δ macro-F1, mean [min, max]", "Δ cost", "Same action: mean (min)", "Ranking flips"],
    rows, [2100, 800, 2360, 1000, 1700, 1400], { group: 0 });
}

const EST = [["rf", "Random Forest"], ["gb", "Gradient Boosting"], ["lr", "Logistic Regression"], ["dt", "Decision Tree"], ["sgd", "SGD"]];
function costTable() {
  const cell = (k, a) => {
    const d = costs.summary[k].detail[a];
    return d ? `${Number(costs.costs[k][a]).toFixed(2)} [${d.cpu_ratio_iqr[0].toFixed(2)}, ${d.cpu_ratio_iqr[1].toFixed(2)}]` : "n/a (not incremental)";
  };
  const rows = EST.map(([k, name]) => [name, (1000 * costs.summary[k].median_cpu_s.RETRAIN).toFixed(1), "1.00", cell(k, "UPDATE"), cell(k, "REUSE")]);
  return table(["Estimator", "RETRAIN time (ms)", "c(RETRAIN)", "c(UPDATE)", "c(REUSE)"], rows, [2200, 1700, 1400, 2030, 2030]);
}
const costCheck = (() => {
  const cvs = Object.values(costs.summary).map((v) => 100 * v.repeatability_median_cv);
  const clock = Math.max(...Object.values(costs.checks.clock_agreement).map((c) => 100 * c.rel_diff));
  const sc = Object.values(costs.checks.scaling);
  const r2 = Math.min(...Object.values(costs.post_hoc_scaling.fits).map((f) => f.r2));
  return { cvMin: Math.min(...cvs).toFixed(1), cvMax: Math.max(...cvs).toFixed(1), knownAnswer: (100 * costs.checks.known_answer.relative_error).toFixed(1),
    clock: clock.toFixed(1), scalingFailed: sc.filter((c) => !c.pass).length, scalingTotal: sc.length, r2Min: (Math.floor(r2 * 1000) / 1000).toFixed(3) };
})();

function ablationTable() {
  const rows = [];
  const add = (s, m, b, label) => {
    const c = cmp(s, m, b); if (!c) return;
    rows.push([s === "ELEC2" ? "ELEC2" : SCN[s], m === "rf" ? "RF" : "SGD", label,
      `${signed(c.delta_f1_A0_minus_baseline, 4)} [${signed(c.ci95_low, 4)}, ${signed(c.ci95_high, 4)}]`, signed(c.delta_cost_A0_minus_baseline, 1)]);
  };
  for (const [s, m] of [["ELEC2", "rf"], ["ELEC2", "sgd"], ["S5_RECURRING", "rf"], ["S6_TRANSIENT", "rf"]]) add(s, m, "A1", "A0 vs A1 (REUSE disabled)");
  for (const [s, m] of [["ELEC2", "rf"], ["S1_STABLE", "rf"], ["S2_COVARIATE", "rf"], ["S3_PRIOR", "rf"], ["S7_GRADUAL", "rf"]]) add(s, m, "A2", "A0 vs A2 (λ = 0)");
  for (const [s, m] of [["ELEC2", "rf"], ["ELEC2", "sgd"], ["S3_PRIOR", "rf"], ["S7_GRADUAL", "rf"], ["S7_GRADUAL", "sgd"]]) add(s, m, "A0NG", "A0 vs A0 without gate");
  return table(["Stream", "Model", "Comparison", "Δ macro-F1 [95% CI]", "Δ cost"], rows, [1600, 800, 2700, 2960, 1300]);
}

// ---------------------------------------------------------------- numbers quoted in the text (from the CSVs)
const E = (v, m = "rf") => get("ELEC2", m, v);
const S = (s, v, m = "rf") => get(s, m, v);
const n = {
  e_a0: f4(E("A0").macro_f1_mean), e_a0ng: f4(E("A0NG").macro_f1_mean), e_b2: f4(E("B2").macro_f1_mean),
  e_b1: f4(E("B1").macro_f1_mean), e_b0: f4(E("B0").macro_f1_mean),
  e_a0_cost: f1(E("A0").cost_mean), e_a0ng_cost: f1(E("A0NG").cost_mean), e_b2_cost: f1(E("B2").cost_mean), e_b1_cost: f1(E("B1").cost_mean),
  e_sgd_a0: f4(E("A0", "sgd").macro_f1_mean), e_sgd_b3: f4(E("B3", "sgd").macro_f1_mean), e_sgd_a0ng: f4(E("A0NG", "sgd").macro_f1_mean),
  e_sgd_a0_cost: f1(E("A0", "sgd").cost_mean), e_sgd_b3_cost: f1(E("B3", "sgd").cost_mean), e_sgd_b2_cost: f1(E("B2", "sgd").cost_mean),
  s4_a0: f3(S("S4_CONCEPT", "A0").macro_f1_mean), s4_b2: f3(S("S4_CONCEPT", "B2").macro_f1_mean), s4_b1: f3(S("S4_CONCEPT", "B1").macro_f1_mean),
  s4_a0_cost: f1(S("S4_CONCEPT", "A0").cost_mean),
  s5_a0: f3(S("S5_RECURRING", "A0").macro_f1_mean), s5_a1: f3(S("S5_RECURRING", "A1").macro_f1_mean), s5_b1: f3(S("S5_RECURRING", "B1").macro_f1_mean),
  s5_b2: f3(S("S5_RECURRING", "B2").macro_f1_mean),
  s1_a0: f3(S("S1_STABLE", "A0").macro_f1_mean), s1_b1: f3(S("S1_STABLE", "B1").macro_f1_mean),
  s7_a0: f3(S("S7_GRADUAL", "A0").macro_f1_mean), s7_b1: f3(S("S7_GRADUAL", "B1").macro_f1_mean),
  s7_sgd_a0: f3(S("S7_GRADUAL", "A0", "sgd").macro_f1_mean), s7_sgd_b3: f3(S("S7_GRADUAL", "B3", "sgd").macro_f1_mean),
  s6_a0: f3(S("S6_TRANSIENT", "A0").macro_f1_mean), s6_b0: f3(S("S6_TRANSIENT", "B0").macro_f1_mean),
  c_e_b2: cmp("ELEC2", "rf", "B2"), c_e_ng: cmp("ELEC2", "rf", "A0NG"), c_s4_b2: cmp("S4_CONCEPT", "rf", "B2"),
  c_s4_b1: cmp("S4_CONCEPT", "rf", "B1"), c_s5_b1: cmp("S5_RECURRING", "rf", "B1"), c_s5_a1: cmp("S5_RECURRING", "rf", "A1"),
  c_e_sgd_b3: cmp("ELEC2", "sgd", "B3"), c_s7_b1: cmp("S7_GRADUAL", "rf", "B1"), c_s6_a1: cmp("S6_TRANSIENT", "rf", "A1"),
  r_s4_a0: f1(rec("S4_CONCEPT", "rf", "A0").recovery_mean), r_s4_b1: f1(rec("S4_CONCEPT", "rf", "B1").recovery_mean),
};
const ci = (c) => `${signed(c.delta_f1_A0_minus_baseline, 4)} (95% CI ${signed(c.ci95_low, 4)} to ${signed(c.ci95_high, 4)})`;
const gateStats = JSON.parse(fs.readFileSync(path.join(__dirname, "gate_stats.json"), "utf8"));

// ---------------------------------------------------------------- revised policy and real streams
const RSD = path.join(ROOT, "experiments/results/real_streams_v1");
const csvAt = (f) => { const [h, ...r] = fs.readFileSync(path.join(RSD, f), "utf8").trim().split(/\r?\n/).map((l) => l.split(",")); return r.map((x) => Object.fromEntries(x.map((v, i) => [h[i], v]))); };
const rsSum = csvAt("summary.csv"), rsPair = csvAt("paired.csv"), rsGate = csvAt("gate_reasons.csv");
const held = JSON.parse(fs.readFileSync(path.join(ROOT, "experiments/results/benefit_gate_v1/heldout_summary.json"), "utf8"));
const REAL = ["ELEC2", "WEATHER", "AIRLINES", "INSECTS_ABRUPT", "INSECTS_GRADUAL", "INSECTS_RECURRING"];
const REALN = ["ELEC2", "Weather", "Airlines", "INSECTS abrupt", "INSECTS gradual", "INSECTS recurring"];
const REV = "AMDA_v1.3";
const RSN = { "AMDA_v1.3": "AMDA-R (revised)", "AMDA_v1.2": "A0 (initial)", B0: "B0 static", B1: "B1 periodic", B2: "B2 drift-triggered",
  B3: "B3 always update", B4: "B4 loss-triggered", B4G: "B4 with revised gate", ADWIN: "ADWIN", DDM: "DDM", EDDM: "EDDM", PH: "Page–Hinkley",
  ARF: "Adaptive Random Forest", HAT: "Hoeffding Adaptive Tree", LB: "Leveraging Bagging" };
const MAINT = (m) => ["AMDA_v1.3", "AMDA_v1.2", "ADWIN", "DDM", "EDDM", "PH", "B0", "B1", "B2", ...(m === "sgd" ? ["B3"] : []), "B4", "B4G"];
const rs = (s, m, v) => { const r = rsSum.find((x) => x.stream === s && x.model === m && x.method === v); if (!r) throw new Error(`no run ${s} ${m} ${v}`); return r; };
const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
const rsMean = (m, v, k, streams = REAL) => mean(streams.map((s) => Number(rs(s, m, v)[k])));
// Average rank of J among the maintenance policies of one learner over the real streams (ties share the mean rank)
const rank = (m, v) => mean(REAL.map((s) => { const x = Number(rs(s, m, v).score); const all = MAINT(m).map((o) => Number(rs(s, m, o).score));
  return 1 + all.filter((y) => y > x).length + (all.filter((y) => y === x).length - 1) / 2; }));
const wins = (m, v, k = "score", om = m) => REAL.filter((s) => Number(rs(s, m, REV)[k]) > Number(rs(s, om, v)[k])).length;
const gateN = (method, streams, key, f = () => true) => rsGate.filter((r) => r.method === method && streams.includes(r.stream) && f(r)).reduce((a, r) => a + Number(r[key]), 0);
const INS = REAL.slice(3);
const g = { all: gateN(REV, INS, "n"), few: gateN(REV, INS, "n", (r) => r.reason === "insufficient_data"),
  scored: gateN(REV, INS, "scored", (r) => r.reason === "insufficient_data"), helped: gateN(REV, INS, "helped", (r) => r.reason === "insufficient_data") };
const pct = (a, b) => ((100 * a) / b).toFixed(0);
const pairOf = (s, m, v) => rsPair.find((r) => r.stream === s && r.model === m && r.versus === v);

function streamTable() {
  return table(["Stream", "Rows", "Features", "Classes", "Initial rows", "Batches × rows"], [
    ["ELEC2 [31]", "45,312", "7", "2", "1,344", "130 × 336"], ["Weather [32]", "18,159", "8", "2", "1,460", "45 × 365"],
    ["Airlines [33]", "539,383", "7", "2", "5,000", "133 × 4,000"], ["INSECTS abrupt [24]", "52,848", "33", "6", "2,000", "101 × 500"],
    ["INSECTS gradual [24]", "24,150", "33", "6", "2,000", "44 × 500"], ["INSECTS recurring [24]", "79,986", "33", "6", "2,000", "155 × 500"],
  ], [2500, 1300, 1200, 1100, 1400, 1860]);
}
function heldTable() {
  const names = [["AMDA|m3_g98|G2", "AMDA-R (recovery and revised gate)"], ["AMDA|off|G2", "A0 with revised gate only"], ["AMDA|m3_g98|G1", "A0 with recovery only"], ["AMDA|off|G1", "A0 (initial)"],
    ["B4|-|G0", "B4 loss-triggered"], ["B1|-|G0", "B1 periodic"], ["B2|-|G0", "B2 drift-triggered"], ["B0|-|G0", "B0 static"]];
  const p = (x) => (x === null ? "–" : `${(100 * x).toFixed(0)}%`);
  return table(["Policy", "Macro-F1", "Cost", "J", "False rejections", "False promotions"], names.map(([k, n]) => { const r = held[k];
    return [n, f4(r.f1), Number(r.cost).toFixed(2), f4(r.score), p(r.false_rejection_rate), p(r.false_promotion_rate)]; }), [3260, 1150, 950, 1100, 1450, 1450]);
}
const fc = (s, m, v) => `${f3(rs(s, m, v).f1)} (${f1(rs(s, m, v).cost)})`;
function mainRealTable() {
  const rows = [];
  for (const m of ["rf", "sgd"]) for (const v of ["AMDA_v1.3", "AMDA_v1.2", "ADWIN", "DDM", "B4"])
    rows.push([m === "rf" ? "RF" : "SGD", RSN[v].replace(" (revised)", "").replace(" (initial)", ""), ...REAL.map((s) => fc(s, m, v)), rank(m, v).toFixed(1)]);
  rows.push(["Online", "ARF", ...REAL.map((s) => f3(rs(s, "online", "ARF").f1)), "–"]);
  return table(["Learner", "Method", ...REALN, "Rank of J"], rows, [760, 1500, 1060, 1010, 1010, 1040, 1040, 1080, 860], { group: 0, size: 15 });
}
function fullRealTable(m) {
  const rows = MAINT(m).map((v) => [RSN[v], ...REAL.map((s) => fc(s, m, v)), f3(rsMean(m, v, "f1"))]);
  if (m === "rf") for (const v of ["ARF", "HAT", "LB"]) rows.push([RSN[v], ...REAL.map((s) => f3(rs(s, "online", v).f1)), f3(rsMean("online", v, "f1"))]);
  return table(["Method", ...REALN, "Mean F1"], rows, [2060, 1080, 1060, 1060, 1080, 1080, 1080, 860], { size: 15 });
}
function rankTable() {
  const rows = [];
  for (const m of ["rf", "sgd"]) for (const v of [...MAINT(m)].sort((a, b) => rank(m, a) - rank(m, b)))
    rows.push([m === "rf" ? "RF" : "SGD", RSN[v], ...REAL.map((s) => f3(rs(s, m, v).score)), rank(m, v).toFixed(1), v === REV ? "–" : `${wins(m, v)} / 6`]);
  return table(["Learner", "Method", ...REALN, "Avg. rank", "AMDA-R higher"], rows, [740, 1880, 820, 820, 820, 900, 900, 980, 660, 840], { group: 0, size: 15 });
}
function synthRealTable() {
  const rows = [];
  for (const m of ["rf", "sgd"]) for (const v of MAINT(m))
    rows.push([m === "rf" ? "RF" : "SGD", RSN[v], ...SC.map((s) => f3(rs(s, m, v).score)), f4(rsMean(m, v, "score", SC))]);
  return table(["Learner", "Method", ...SC.map((s) => SCN[s]), "Mean"], rows, [740, 1880, 830, 830, 830, 830, 850, 870, 830, 870], { group: 0, size: 15 });
}

// ---------------------------------------------------------------- document body
const body = [];
const add = (...xs) => xs.flat().forEach((x) => body.push(x));

// ---------------------------------------------------------------- title block
const T = (text, o = {}) => new TextRun({ text, font: FONT, ...o });
add(new Paragraph({ children: [T("Research Article", { size: 18, smallCaps: true, color: "595959" })], alignment: AlignmentType.LEFT, spacing: { after: 240 },
  border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: "000000", space: 4 } } }));
add(new Paragraph({ children: [T("AMDA: An Adaptive, Drift-Aware MLOps Framework That Chooses When to Skip, Reuse, Update or Retrain a Deployed Model", { bold: true, size: 34 })],
  alignment: AlignmentType.LEFT, spacing: { after: 240, line: 300 } }));
add(new Paragraph({ children: [T("Himanshi Singla", { size: 24 }), T("1,*", { size: 24, superScript: true }), T(", Eklavya Gogia", { size: 24 }), T("1", { size: 24, superScript: true }), T(", Garima Sharma", { size: 24 }), T("1", { size: 24, superScript: true })], spacing: { after: 100 } }));
add(new Paragraph({ children: [T("1", { size: 18, superScript: true }), T("Department of Computer Science, The NorthCap University, Gurgaon, India", { size: 18, italics: true })], spacing: { after: 20 } }));
add(new Paragraph({ children: [T("*", { size: 18, superScript: true }), T("Corresponding author: singlahimanshi2@gmail.com", { size: 18, italics: true })], spacing: { after: 320 } }));

// Abstract and keywords in a ruled, lightly shaded box: a one-cell table (docx-js writes paragraph borders in an
// order Word's schema rejects, table borders are fine)
const BOXLINE = { style: BorderStyle.SINGLE, size: 4, color: "8C8C8C" };
const boxParas = [];
const ABSTRACT = (text) => boxParas.push(new Paragraph({ children: [T("Abstract  ", { bold: true, size: 20 }), ...runs(text, { size: 20 })],
  alignment: AlignmentType.JUSTIFIED, spacing: { after: 100, line: 252 } }));
const KEYWORDS = (text) => {
  boxParas.push(new Paragraph({ children: [T("Keywords  ", { bold: true, size: 20 }), ...runs(text, { size: 20 })], spacing: { line: 252 } }));
  add(new Table({ width: { size: CONTENT_W, type: WidthType.DXA }, columnWidths: [CONTENT_W],
    borders: { top: BOXLINE, left: BOXLINE, bottom: BOXLINE, right: BOXLINE, insideHorizontal: NONE, insideVertical: NONE },
    rows: [new TableRow({ children: [new TableCell({ width: { size: CONTENT_W, type: WidthType.DXA },
      shading: { type: ShadingType.CLEAR, fill: "F4F4F1", color: "auto" }, margins: { top: 160, bottom: 160, left: 200, right: 200 },
      children: boxParas })] })] }));
  add(block(new Paragraph({ children: [], spacing: { after: 200 } })));
};
// ---------------------------------------------------------------- compact tables used only in v4
const VSHORT = { A0: "A0 (initial AMDA)", A0NG: "A0 without gate", A1: "A1 (no REUSE)", A2: "A2 (no cost)", B0: "B0 static", B1: "B1 periodic", B2: "B2 drift-triggered", B3: "B3 always update" };
function elec2Both() {
  const rows = [];
  for (const m of ["rf", "sgd"]) for (const v of ["A0", "A0NG", "A1", "A2", "B0", "B1", "B2", ...(m === "sgd" ? ["B3"] : [])]) {
    const r = get("ELEC2", m, v);
    rows.push([m === "rf" ? "RF" : "SGD", VSHORT[v], `${f4(r.macro_f1_mean)} ± ${f4(r.macro_f1_sd)}`, f4(r.accuracy_mean), f1(r.cost_mean),
      f1(r.retrain_mean), f1(r.update_mean), f1(r.reuse_mean), f1(r.promotions_mean), f1(r.gate_rejections_mean)]);
  }
  return table(["Learner", "Policy", "Macro-F1", "Accuracy", "Cost", "Retrain", "Update", "Reuse", "Promoted", "Rejected"], rows,
    [760, 1760, 1560, 860, 700, 760, 720, 660, 800, 780], { group: 0, size: 15 });
}
function synthBoth() {
  const vs = ["A0", "A1", "A2", "B0", "B1", "B2", "B3"];
  const rows = [];
  for (const m of ["rf", "sgd"]) for (const s of SC) rows.push([m === "rf" ? "RF" : "SGD", SCN[s], ...vs.map((v) => {
    if (m === "rf" && v === "B3") return "–";
    const r = get(s, m, v); return `${f3(r.macro_f1_mean)} (${f1(r.cost_mean)})`; })]);
  return table(["Learner", "Scenario", ...vs], rows, [760, 1180, 1060, 1060, 1060, 1060, 1060, 1060, 1060], { group: 0, size: 15 });
}
// Algorithm box: a ruled one-column table, one paragraph per step
function algorithm(title, lines) {
  const para = (t, o = {}) => new Paragraph({ children: runs(t, { size: 19 }), spacing: { before: 0, after: 30, line: 240 }, ...o });
  afterBlock = true;
  return [
    new Table({ width: { size: CONTENT_W, type: WidthType.DXA }, columnWidths: [CONTENT_W],
      borders: { top: THICK, left: NONE, bottom: THICK, right: NONE, insideHorizontal: THIN, insideVertical: NONE },
      rows: [title, lines].map((x, i) => new TableRow({ cantSplit: true, children: [new TableCell({ width: { size: CONTENT_W, type: WidthType.DXA },
        margins: { top: 60, bottom: 60, left: 80, right: 80 },
        children: i === 0 ? [para(x, { keepNext: true })] : x.map((l, k) => para(`${k + 1}.\t${l}`, { indent: { left: 440, hanging: 440 }, tabStops: [{ type: TabStopType.LEFT, position: 440 }] })) })] })) }),
    new Paragraph({ children: [], spacing: { before: 0, after: 120 } }),
  ];
}

function winTable() {
  const order = [...MAINT("sgd")].filter((v) => v !== REV).sort((a, b) => rank("sgd", a) - rank("sgd", b));
  const cells = (m, v) => {
    if (m === "rf" && v === "B3") return ["–", "–", "–"];
    if (v === REV) return [rank(m, v).toFixed(1), "–", "–"];
    return [rank(m, v).toFixed(1), `${wins(m, v)} of 6`, wins(m, v) >= 4 && rank(m, REV) < rank(m, v) ? "yes" : "no"];
  };
  return table(["Method", "RF: rank", "AMDA-R wins", "Better?", "SGD: rank", "AMDA-R wins", "Better?"],
    [REV, ...order].map((v) => [RSN[v].replace(" (revised)", "").replace(" (initial)", ""), ...cells("rf", v), ...cells("sgd", v)]), [2460, 1100, 1300, 1000, 1100, 1300, 1100]);
}
const reuseC = (k) => Number(costs.costs[k].REUSE).toFixed(2);
function elec2Short() {
  const L = { A0: "A0 (initial AMDA)", A0NG: "A0 without the gate", B0: "B0 static", B1: "B1 periodic", B2: "B2 drift-triggered", B3: "B3 always update" };
  const c = (v, m) => { if (m === "rf" && v === "B3") return ["–", "–"]; const r = get("ELEC2", m, v); return [f4(r.macro_f1_mean), f1(r.cost_mean)]; };
  return table(["Policy", "Random Forest: macro-F1", "Cost", "SGD: macro-F1", "Cost"], Object.keys(L).map((v) => [L[v], ...c(v, "rf"), ...c(v, "sgd")]), [2700, 2300, 1100, 2100, 1100]);
}

ABSTRACT(`Machine-learning models get worse when the data they see changes. Most systems react by retraining, either on a schedule or whenever a drift alarm goes off, without asking whether the change did any harm or whether something cheaper would have worked. We built AMDA, an MLOps platform that picks one of four actions after each batch of data: do nothing (SKIP), bring back an older model (REUSE), update the current one (UPDATE) or train a new one (RETRAIN). It acts only when labelled data shows with 95% confidence that acting is worth its measured cost, and a new model must pass a statistical test, the gate, and be approved by a person. We tested a first version on the ELEC2 stream and seven synthetic scenarios, improved it, and then compared it with 14 alternatives on six real streams. The improved version did better than retraining triggered by ADWIN, DDM or Page–Hinkley. It did not beat a simple rule that retrains after a clear loss, and Adaptive Random Forest was more accurate on at least five of the six streams. Much of the difference came from the gate, which often had too little data to approve a better model.`);
KEYWORDS("concept drift · MLOps · model maintenance · model reuse · data streams · model validation");

add(H1("1. Introduction"));
add(P("A machine-learning model is trained on past data and then used on new data. This works as long as the two look alike, but customers change their habits, prices move and sensors get replaced. When the relation between the inputs and the right answer changes over time, it is called *concept drift* [1]–[3], and a model that nobody looks after slowly gets worse."));
add(P("The usual answer is to retrain. Most production systems do this either at fixed intervals or when a drift detector raises an alarm [4], [5]. Both are easy to set up, but they leave out a lot. Data can change without hurting the model at all, in which case retraining is wasted work. It can also happen that the inputs look the same while the right answers have changed, and an alarm that only watches the inputs will miss this completely [3]. Retraining is also not the only thing one can do. If an old pattern comes back, a model from that time may already fit [6], [7], and some models can simply be updated with a little new data [8], [9]."));
add(P("Another question is what happens after retraining. A new model trained on a small batch may well be worse than the one it replaces, so it should be tested first. If this test is too easy, bad models go live, and if it is too hard, good ones are thrown away. We found very little work that counts how often either of these happens."));
add(P("The two questions belong together. A system that decides well but tests badly will still keep the wrong model, and we will see later that this is exactly what happened to our own first version. For this reason we treat the whole chain as one problem, from noticing a change to putting a new model into use."));
add(P("This paper describes AMDA (Adaptive Model Drift-Aware MLOps), a working platform that we built to handle these decisions. After every batch it chooses between SKIP, REUSE, UPDATE and RETRAIN with a fixed rule, so the same evidence always leads to the same choice. We make four contributions:"));
add(NUM("a decision rule that weighs a measured and statistically safe benefit against the measured cost of each action;"));
add(NUM("a way to reuse older models only when the data matches and the model is really better;"));
add(NUM("a correction that learns from how much earlier actions actually helped;"));
add(NUM("an open comparison with drift detectors, simple rules and online learners, in which we also report where AMDA loses."));
add(P("The results are mixed. AMDA does better than retraining on common drift detectors, but it does not beat a very simple rule that retrains after a clear loss, and a good online learner is more accurate on most streams. We think the reasons for this are as useful as the wins, so we look at them in detail."));
add(P("The paper is organised as follows. Section 2 looks at related work and Section 3 defines the problem. Section 4 explains how AMDA works, Section 5 describes the experiments and Section 6 gives the results. We discuss them in Section 7, list the limitations in Section 8 and conclude in Section 9."));

add(H1("2. Related Work"));
add(P("Concept drift has been studied for a long time. Gama et al. [1] and Lu et al. [2] survey the field, and Webb et al. [3] give exact definitions of the different kinds of drift. Two of their ideas are important for us. One is the difference between a change in the inputs and a change in the correct answers. Only the second always changes what the model should learn. The other is that drift can be sudden, gradual or recurring, and that these cases may need different reactions. The surveys explain the problem and the known methods very well, but they do not tell a running system which action to take when each one has a price."));
add(P("Many detectors work by watching the errors of the model. The Page–Hinkley test [10] reacts when the average error moves away from its past level, and DDM [11] when the error rate rises clearly above its best earlier value. EDDM [12] looks at the distance between two errors, which helps when drift is slow, and ADWIN [13] keeps a window of recent data and drops the old part when the two parts no longer agree. We use all four in our comparison. They need labels, which can be late or expensive, so Komorniczak and Ksieniewicz [14] detect drift without them. DriftVis [15] instead shows the drift to an analyst, who then decides. In all these cases the output is a signal that something has changed. What to do about it is left open."));
add(P("Online learners avoid the question because they keep learning from every row. Examples are the Hoeffding Adaptive Tree [16], Leveraging Bagging [17] and Adaptive Random Forest [18]. Liquid neural networks go in a similar direction and coped well with sudden changes in network traffic [19]. These models can be very accurate. The difficulty is that they change all the time, so there is no fixed version that someone could test, approve or go back to."));
add(P("Closest to our work are studies on when to retrain. Katalay et al. [20] combine several drift tests before they retrain. They mention themselves that false alarms can still cause needless retraining and that better cost models are needed. Shakhovska and Pukach [21] choose between no action, a small update and full retraining, depending on how strong the drift is. This comes nearest to our set of actions, but the choice follows the size of the change and not the loss of the model."));
add(P("Cost is the main topic of two other papers. Mahadevan and Mathioudakis [22] compare the cost of retraining with the cost of keeping an outdated model. Their method was more accurate than drift detectors although it retrained less often. Kanda et al. [23] study periodic and detector-based retraining with probabilistic models. Poray et al. [9] test different update settings in chip production and find that the best one depends on the case. Dasari [8] ran almost 4,000 experiments with limited budgets and delays. When the model did not learn from every row, plain periodic retraining often beat the methods that react to drift. We took this as a warning and compare AMDA with very simple rules too, not only with drift detectors."));
add(P("For recurring drift, Gunasekara et al. [6] review methods that store old knowledge, and Majidi et al. [7] reuse old models when the new data looks similar. This saves a lot of retraining. Similar data alone does not guarantee that an old model is still right, though, because the correct answers may have changed in the meantime. AMDA therefore also checks how well the old model performs on the new labels."));
add(P("Finally, there is work on running models in practice. Sculley et al. [4] show that the model itself is only a small part of a real system and that the rest causes most of the long-term work. Kreuzberger et al. [5] describe the parts and roles of MLOps, such as monitoring, versioning and repeated training. Souza et al. [24] point out that authors use different data and test procedures, which makes published results hard to compare. This is why we run all methods ourselves under the same conditions."));
add(P("Overall, we see three things missing. Decisions are mostly based on how much the data changed and not on how much the model lost. There are usually only two options, to retrain or not. And the last step, replacing the old model by the new one, is rarely tested or studied."));

add(H1("3. Problem Formulation"));
add(P("Data arrives in batches. Batch t has the features X_t and the labels y_t, and the labels become known only after the model has made its predictions. The model in use is the *champion* f_t. Former champions are kept in an archive, and a new model that wants to take over is a *candidate*. After each batch, one of the four actions a_t has to be chosen, and each action has a cost c(a_t), which is zero for SKIP."));
add(P("We measure quality with macro-F1, the average of the F1 scores of all classes, so that rare classes count as much as common ones. The score F1_t of a batch is always taken before the model learns from that batch [25]. To judge accuracy and cost together over T batches we use"));
add(EQ(["J = ", frac("1", "T"), sum("t=1", "T", ["[", sub("F1", "t"), " − 0.05 c", rb(sub("a", "t")), "]"])], "objective"));
add(P("The factor 0.05 means that a full retraining is worth it if it raises macro-F1 by 0.05 on one batch. Since nobody knows future batches, AMDA cannot maximise J directly. It asks a smaller question at every step: based on the data seen so far, is any action worth its cost? If this cannot be shown, it keeps the current model."));
add(P("This rule of doing nothing without evidence is often called *fail-closed*. It protects the system from acting on missing or doubtful data. It is not free of risk, however, because the current model may be the one that is failing. We come back to this point in Section 7."));

add(H1("4. Proposed Methodology"));
add(H2("4.1 Overview"));
add(P("Fig. 1 shows how AMDA works. First, the user uploads data, and the platform cleans it, trains a model and makes it the first champion, provided that it is clearly better than guessing. The default model is a Random Forest [26] from scikit-learn [27], and its settings are chosen by a grid search with five-fold cross-validation. Gradient Boosting, Logistic Regression, a Decision Tree and SGD are also available. The data is split into training, validation and test parts, and all preparation steps, such as filling missing values and scaling, are learned from the training part only. After that, the same loop runs for each new batch. AMDA collects evidence, chooses an action, waits for a person to approve it, carries it out and tests the result."));
add(figure(path.join(FIG, "fig1_amda_workflow_v4.png"), 4.7, "**Fig. 1.** How AMDA works. Part A runs once and creates the first champion. Part B runs for every batch. The figure shows the revised policy of Section 4.5."));
add(H2("4.2 Evidence"));
add(P("The first piece of evidence is how far the new data is from the data the champion was trained on. We use three distances, because each sees something different. The Kolmogorov–Smirnov distance (KS) finds the largest gap between two distributions, the Wasserstein distance (W) tells how far the values have moved, and the Jensen–Shannon distance (JS) [28] compares the two histograms. All of them lie between 0 and 1. We combine them for each feature j and then average over the d features:"));
add(EQ([sub("s", "j"), " = 0.4 ", sub("KS", "j"), " + 0.3 ", sub("W", "j"), " + 0.3 ", sub("JS", "j"), ",       ", sub("D", "t"), " = ", frac("1", "d"), sum("j=1", "d", sub("s", "j"))], "severity"));
add(P("Even without any drift this score is never exactly zero, and it is larger for small samples. We therefore simulate 300 pairs of samples without drift, of about the same size as the real ones, and call the drift moderate or high when D_t is above the 95th or 99th percentile of the simulated scores. The user sees this result, but it never starts a retraining by itself."));
add(P("What counts is whether the model got worse. We compare the macro-F1 on the new batch with F̂_t, the score that the champion reached on test data when it was trained:"));
add(EQ([sub("Δ", "t"), " = ", sub("F̂", "t"), " − ", sub("F1", "t")], "degradation"));
add(P("One batch can be unlucky, so we do not trust this number as it is. We resample the rows of the batch 1,000 times with the bootstrap [29] and take the 5th percentile of the results as a lower bound, LB(Δ_t). We can then be 95% confident that the real loss is at least that large."));
add(P("We also try every former champion on the batch. Its gain G is its macro-F1 minus that of the current champion, again with a lower bound. An old model can be reused only if its own training data is close to the new batch, meaning that the drift score between them stays below the 95% limit, and if its gain is at least 0.01."));
add(P("The two conditions guard against different mistakes. The first makes sure that the old model knows this kind of data. The second makes sure that it gives the right answers today, which similar data alone cannot show."));
add(H2("4.3 Choosing an Action"));
add(P("Each action gets a benefit b. For RETRAIN and UPDATE this is LB(Δ_t), because at best they win back what was lost. For REUSE it is the lower bound of the gain, and for SKIP it is zero. The utility of an action sets this benefit against its cost:"));
add(EQ([sub("U", "t"), rb("a"), " = ", frac([sub("b", "t"), rb("a")], "0.10"), " − 0.5 c", rb("a")], "utility"));
add(P("AMDA takes the action with the highest utility, and if none is above zero, it chooses SKIP. In practice this means that an action needs a benefit of more than 0.05 c(a). A model is retrained only when we are 95% sure that it has lost more than 0.05 macro-F1, while a cheaper action needs less. The factor 0.5 comes from exactly this requirement."));
add(P("A small example shows how this works. Suppose a Random Forest scored 0.85 when it was trained and scores 0.76 on the new batch, so the measured loss is 0.09. If the lower bound of this loss is 0.06, the utility of RETRAIN is 0.06/0.10 − 0.5 = 0.1. This is above zero, so AMDA would suggest retraining. Had the batch been smaller and the lower bound only 0.03, the utility would be −0.2 and AMDA would wait, although the measured loss is the same. If an old model also qualified with a safe gain of 0.05, REUSE would win in both cases, because it costs much less."));
add(P("If two actions have the same utility, the milder one is taken. The rule also has a side effect that we should mention. RETRAIN and UPDATE have the same benefit, so whenever both are possible and the update is cheaper, AMDA always updates."));
add(P("Some actions are not always possible. RETRAIN needs at least 50 labelled rows, UPDATE needs 30 and a model that can learn step by step, and REUSE needs a suitable old model. If the share of missing values in a feature suddenly jumps by 0.40 or more, AMDA assumes that the data is broken and does nothing. Without labels it cannot retrain or update either."));
add(P(`The costs are measured. We ran every action on every batch of two streams and divided its processor time by the time of a retraining. The results surprised us. Reusing a Random Forest costs only ${reuseC("rf")} of a retraining, but for a small linear model (SGD) an update costs 0.76 and a reuse 0.90, because the training itself takes just a few milliseconds and the work around it takes the rest (Table 1). These values depend on the computer and the batch size, so they should be measured again when either changes. The platform does not have to guess them, and neither does the user.`));
add(TCAP("**Table 1.** Measured cost of each action relative to a retraining: median over batches, with the middle half of the values in brackets."));
add(costTable());
add(H2("4.4 Testing the New Model"));
add(P("RETRAIN trains on 80% of the labelled rows in the batch, and UPDATE continues the training of the current model on the same rows. The other 20% are kept for the gate, where candidate and champion are compared on the same rows. A reused model is compared on the whole labelled batch. To pass, the candidate must improve macro-F1 by at least 0.01, and the improvement must stay positive at the lower end of its 95% bootstrap interval:"));
add(EQ(["ΔF ≥ 0.01     and     ", sub("Q", "0.025"), rb(sup("ΔF", "*")), " > 0"], "gate_gain"));
add(P("The first version of the gate also required that accuracy falls by no more than 0.01, and precision and the recall of each class by no more than 0.03. It further needs at least 20 test rows and 5 rows of every class. If the candidate fails, the champion stays. If it passes, it takes over and the old champion goes to the archive."));
add(P("The two conditions on macro-F1 make sure that the gain is large enough to matter and unlikely to be luck. The extra limits were meant to stop a model that is better on average but much worse for one class. That sounded sensible when we designed it. Section 6.2 shows what it led to."));
add(H2("4.5 The Revised Policy, AMDA-R"));
add(P("Our first experiments showed two problems. The policy assumed that retraining always wins back the whole loss, and the gate turned away many models that would have been better. We changed these two points and call the result AMDA-R."));
add(P("AMDA-R now looks back at what earlier actions achieved. Every candidate, even a rejected one, is compared with the old champion on the next batch. If p_i is the benefit we expected from past action i and g_i is the gain it brought, the benefit of the same kind of action is multiplied by"));
add(EQ(["ρ = min", cb(["1, max", cb(["0, ", frac(["0.3 + ", sum("i", "", [sub("w", "i"), " ", sub("g", "i")])], ["0.3 + ", sum("i", "", [sub("w", "i"), " ", sub("p", "i")])])])])], "rho"));
add(P("where the weight w_i shrinks by 2% with every batch, so that old results slowly lose influence. If retraining has brought only half of what was expected, AMDA-R will need about twice the loss before it retrains again. At the beginning there is no history and ρ is 1, so AMDA-R starts out with the same rule as before. Rejected candidates are included on purpose, since otherwise the gate would decide which results the platform learns from."));
add(P("The new gate looks only at macro-F1. It keeps the two conditions above and the minimum number of rows, while the other limits are shown to the approver but no longer block a model. We chose these settings on the first half of ELEC2 and on synthetic data that is not used anywhere else."));
add(H2("4.6 The Platform"));
add(P("AMDA runs as a web application with a FastAPI back end, a React front end and a PostgreSQL database. Separate services measure a batch, make the decision, carry out an approved action and switch the champion. If something is missing or a file cannot be read, the service records a SKIP or an error and never fills in a guessed value. The evidence, the decision, the approval and the test result of every step are stored, so it is possible to find out months later why a certain model was in use. A language model can explain a decision in plain words, and a separate LangGraph [30] workflow lets users look at a single batch more closely. The language model only sees decisions that have already been made and has no way to change them."));

add(H1("5. Experimental Setup"));
add(P("We ran two studies. The first tests the initial policy, called A0, and shows which of its parts matter. The second compares AMDA-R with other methods. They answer five questions:"));
add(BUL("**RQ1:** Is measured loss a better reason to act than drift or a schedule?"));
add(BUL("**RQ2:** Which parts of AMDA make a difference?"));
add(BUL("**RQ3:** Do the results depend on the exact costs?"));
add(BUL("**RQ4:** Is AMDA-R better than A0 on new data?"));
add(BUL("**RQ5:** How does AMDA-R compare with other methods on real streams?"));
add(P("**Data.** The first study uses ELEC2 [31], which has 45,312 records from an Australian electricity market and asks whether the price goes up or down compared with the last 24 hours. We use seven features and leave out the date, because it only counts upwards and would look like drift in every batch. We split the data into 130 weekly batches after four weeks of initial training. It also uses the seven synthetic scenarios in Table 2, where we know exactly what changes and when. The second study adds five real streams (Table 3): Weather [32], Airlines [33] and three INSECTS streams [24], in which sensors record six kinds of insects while the temperature changes suddenly, gradually or in a repeating pattern. Weather asks whether it rained on a given day and Airlines whether a flight was late. The batches have between 336 and 4,000 rows, and some INSECTS batches do not contain all six classes."));
add(TCAP("**Table 2.** Synthetic scenarios, each with 40 batches of 500 rows. The change comes at batch 20 unless stated otherwise."));
add(table(["Scenario", "What changes"], [
  ["S1 stable", "Nothing"],
  ["S2 covariate", "Two inputs shift, but the right answers follow the same rule"],
  ["S3 prior", "One class becomes much more common (80%)"],
  ["S4 concept", "The rule changes from A to B while the inputs stay the same"],
  ["S5 recurring", "Rule A, then B from batch 13, then A again from batch 26"],
  ["S6 transient", "Rule B for batches 20 and 21 only"],
  ["S7 gradual", "The rule moves slowly from A to B over batches 10 to 30"],
], [2200, 7160], { leftAll: true }));
add(TCAP("**Table 3.** Real data streams."));
add(streamTable());
add(P("**Methods.** Table 4 lists what we compare. We use two learners, a Random Forest, which cannot be updated, and an SGD classifier, which can. The detectors and online learners come from the River library [34] with default settings. A detector reads the errors of the model row by row, and if it gives a signal within a batch, the model is retrained on that batch. The online learners also predict a whole batch before they see its labels, so they get no earlier information than AMDA."));
add(TCAP("**Table 4.** Compared methods. Except for A0, AMDA-R and one version of B4, new models go live without a gate."));
add(table(["Method", "What it does"], [
  ["A0, AMDA-R", "The initial and the revised policy"],
  ["A1, A2, A0 without gate", "A0 without REUSE, without costs, and without the gate"],
  ["B0 static", "Never changes the model"],
  ["B1 periodic", "Retrains every five batches"],
  ["B2 drift-triggered", "Retrains when the drift is moderate or high"],
  ["B3 always update", "Updates after every batch (SGD only)"],
  ["B4 loss-triggered", "Retrains when LB(Δ_t) is above 0.05; also tested with the gate of AMDA-R"],
  ["ADWIN, DDM, EDDM, Page–Hinkley", "Retrain when the detector sees more errors"],
  ["Adaptive Random Forest (ARF), Hoeffding Adaptive Tree, Leveraging Bagging", "Online learners that learn from every row"],
], [3700, 5660], { leftAll: true }));
add(P("**Procedure.** Every method first predicts a batch and only then sees its labels, so an action can help from the next batch on. We report the average macro-F1 over all batches and the total cost, where 1 is one retraining. An action counts even if the gate rejects its result, because the work has been done. Online learners have no comparable unit of cost, so we compare them by macro-F1 only. All values are averages over five random seeds, and approval is automatic. When we say that a difference in the first study is significant, its 95% confidence interval (CI) does not contain zero. The first study has 920 runs and the second 1,690. Another 2,465 runs compare AMDA-R with A0 on data that we had not used to design it."));
add(P("For the second study we fixed the rule for a win before running anything. We call AMDA-R better than another method only if its J is higher on at least four of the six real streams and its average rank is better as well. While the runs were going we found and fixed two programming errors in the handling of missing classes. We did this before looking at any score and repeated the affected runs. All experiments call the same decision code as the platform, and the results of every single run are stored in the project repository. We used Python 3.14.7 with scikit-learn 1.9.1 and River 0.27.0 on an Apple M2 computer with 8 GB of memory."));
add(P("We also count two kinds of mistakes of the gate. A false rejection is a model that was turned away although it would have been better than the old one on the next batch. A false promotion is a model that was let through although it was worse there."));

add(H1("6. Results and Analysis"));
add(H2("6.1 RQ1: Loss, Drift or Schedule?"));
add(P("The clearest case is S4, where only the right answers change (Table 5, Fig. 2). Drift-triggered retraining never notices this, because the inputs look normal, and stays at 0.600. A0 sees the loss, retrains about once and reaches 0.828. Periodic retraining recovers too and reaches 0.771, but it needs 5.0 batches instead of 1.2 and costs 8.0 instead of 1.2. When the old rule returns in S5, A0 brings back its first champion and does not need to train again. This gives 0.817, compared with 0.761 for periodic and 0.686 for drift-triggered retraining. Fig. 3 shows this moment."));
add(TCAP("**Table 5.** Synthetic scenarios with the Random Forest: macro-F1, with the total cost in parentheses."));
add(synthTable("rf"));
add(figure(path.join(RES, "fig_s4_concept_rf_timeseries.png"), 5.6, "**Fig. 2.** Scenario S4 with the Random Forest (one seed). The rule changes at batch 20. B0 and B2 lie on top of each other because the drift alarm never goes off."));
add(figure(path.join(RES, "fig_s5_recurring_rf_timeseries.png"), 5.6, "**Fig. 3.** Scenario S5 with the Random Forest (one seed). A0 trains a new model for rule B and goes back to its first champion when rule A returns at batch 26."));
add(P("In the stable stream S1, A0 does nothing, which is right, while periodic retraining replaces a good model by weaker ones and drops from 0.851 to 0.833. In S3, where one class becomes more common, A0 tries to retrain a few times, but the gate stops every candidate. Drift-triggered retraining puts its candidates into use and ends 0.019 lower. In S6 the rule changes for only two batches, and A0 finishes about level with the static model (0.825 against 0.826)."));
add(P("Slow drift (S7) suits A0 less. There, periodic retraining is slightly ahead with the Random Forest, although not significantly, and updating after every batch is better with SGD (0.848 against 0.827)."));
add(P("On ELEC2, all methods that adapt are far better than the static model (Table 6), but A0 is not the best of them. With the Random Forest, drift-triggered retraining scores 0.7340 and A0 0.7261, and A0 also costs more. The difference is small but significant (95% CI −0.0130 to −0.0027). Periodic retraining does about as well as A0 for a quarter of the cost. With SGD, updating after every batch is best (0.7421), while A0 reaches 0.7128 with fewer actions. So on this stream the careful policy pays more and gets less, and the next section shows why."));
add(TCAP("**Table 6.** ELEC2: average macro-F1 and total cost."));
add(elec2Short());
add(H2("6.2 RQ2: Which Parts Matter?"));
add(P("The gate matters most, and on ELEC2 it does harm. Without it, A0 reaches 0.7449 with the Random Forest, which is the best result in Table 6. Over five seeds the gate rejected 246 of 532 retrained models. In 211 of these cases the reason was one of the limits on accuracy, precision or recall. The test had only 68 rows, so one or two extra mistakes can be enough to break such a limit. ELEC2 also changes from week to week, which means that a model trained on the latest week is often the better one for the next week, even when such a small test cannot prove it. Without the gate the cost falls as well, from 108.0 to 93.1, because better models need fewer repairs later. In the synthetic scenarios S3 and S7 the gate made no significant difference."));
add(P("REUSE helps when an old pattern returns. In S5 it adds 0.0058 macro-F1 (95% CI +0.0029 to +0.0088), and in S6 it adds 0.0088. Elsewhere the effect is small or zero. These gains are not large, but reuse saves training time as well. Taking the cost into account mainly prevents useless work: without it, A0 tries to retrain much more often on streams that do not need it, and accuracy does not improve. In S3, for example, this costs 14.4 instead of 2.6 for practically the same macro-F1."));
add(H2("6.3 RQ3: Do the Costs Matter?"));
add(P("We repeated the first study with half and double the costs of UPDATE and REUSE, and with half and double the weight of cost as a whole. With the Random Forest almost nothing changes, and A0 wins or loses the same comparisons in 63 of 64 cases. SGD reacts more, because its actions cost nearly the same as a retraining. Here 9 of 96 comparisons change their winner, mostly where the methods were close anyway. When we double the costs, for example, an update becomes more expensive than a retraining and 17.4% of the SGD decisions change. The main findings about changed rules, returning patterns and stable data hold in all cases."));
add(H2("6.4 RQ4: Is AMDA-R Better than A0?"));
add(P(`On data that we had not used to design it, AMDA-R reaches a J of ${f4(held["AMDA|m3_g98|G2"].score)} compared with ${f4(held["AMDA|off|G1"].score)} for A0, and its cost falls from ${held["AMDA|off|G1"].cost.toFixed(2)} to ${held["AMDA|m3_g98|G2"].cost.toFixed(2)}. Nearly all of the gain comes from ELEC2. The simpler gate is responsible for the higher J, and learning from past actions mainly saves cost. The simpler gate rejects fewer good models, but it also lets more bad ones through (Table 7). It is a trade: we lose fewer useful models and accept a little less protection. In no combination of stream and learner did AMDA-R lose more than 0.001 macro-F1.`));
add(TCAP("**Table 7.** A0 and AMDA-R on data not used to design the revision: averages over 16 combinations of stream and learner. False rejections are the share of better models that were turned away, false promotions the share of worse models that were let through."));
add(heldTable());
add(H2("6.5 RQ5: Comparison on Real Streams"));
add(P("Table 8 shows the results of the main methods. Table 9 applies our rule for a win to every method that maintains a fixed model."));
add(TCAP("**Table 8.** Real streams: macro-F1, with the total cost in parentheses. The last column is the average rank of J among all policies with the same learner (1 is best)."));
add(mainRealTable());
add(TCAP("**Table 9.** AMDA-R against each method on the six real streams: average rank of J (1 is best) and number of streams on which AMDA-R has the higher J. AMDA-R is called better only if it wins on at least four streams and has the better rank."));
add(winTable());
add(P(`AMDA-R beats A0 on all six streams with both learners, by a wide margin on INSECTS and only slightly on the others. It also meets our rule against ADWIN, DDM and Page–Hinkley with both learners. Against EDDM it does so with the Random Forest but not with SGD. ADWIN remains better than AMDA-R on the INSECTS stream with sudden changes, whichever learner is used. The largest gain over A0 is on the recurring INSECTS stream, where the Random Forest improves by ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1, 3)} macro-F1 (95% CI ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1_low, 3)} to ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1_high, 3)}). On ELEC2, Weather and Airlines the intervals contain zero.`));
add(P(`The simple rules are a different story. AMDA-R has the higher J than B4, B2 and B1 on only three of the six streams each, so by our own rule it is not better than any of them. B4, which just retrains after a clear loss, has the best average rank (${rank("rf", "B4").toFixed(1)} with the Random Forest and ${rank("sgd", "B4").toFixed(1)} with SGD, against ${rank("rf", REV).toFixed(1)} and ${rank("sgd", REV).toFixed(1)} for AMDA-R). With SGD, AMDA-R also fails to beat B3 and B4 with the gate. Adaptive Random Forest is more accurate than AMDA-R on five streams when AMDA-R uses the Random Forest and on all six when it uses SGD. Its average macro-F1 is ${f3(rsMean("online", "ARF", "f1"))}, compared with ${f3(rsMean("rf", REV, "f1"))} and ${f3(rsMean("sgd", REV, "f1"))}.`));
add(P(`On the synthetic scenarios AMDA-R has the highest average J of all policies that maintain a fixed model (${f3(rsMean("rf", REV, "score", SC))} with the Random Forest and ${f3(rsMean("sgd", REV, "score", SC))} with SGD). The lead over the next best policy is at most 0.001, though, so we do not see this as a real advantage.`));

add(H1("7. Discussion"));
add(P("The first study supports the idea we started from: it is better to look at what the model lost than at how much the data moved. We should add that this is not special to AMDA. B4 looks at the loss as well, and it does just as well in S4 with the Random Forest. What AMDA adds is the option to reuse an old model, a check that an action is worth its cost, and a record of why each decision was made."));
add(P("Reuse and the cost check help only in some situations, and the numbers show this. The record is different, because it does not appear in any score. Still, in many organisations it is the part that matters most. When a customer or an auditor asks why the model was changed in March, an accurate ensemble that has rewritten itself a thousand times has no answer."));
add(P("The measured costs were a lesson for us as well. We had expected an update to be far cheaper than a retraining, and for small models this was simply wrong. If a model trains in a few milliseconds, it makes little sense to avoid retraining just to save computing time. For large models it does, and there reuse is clearly the cheapest way to recover."));
add(P(`We looked more closely at why AMDA-R falls behind B4 on the INSECTS streams, and the reason is again the gate. AMDA-R produced ${g.all.toLocaleString("en-US")} new models there, and the gate stopped ${g.few} of them (${pct(g.few, g.all)}%) only because there were too few test rows. A batch has 500 rows, so 100 are left for the test, and with six classes one of them often has fewer than the five rows we ask for. In that case the old model stays. This sounds safe, but of the ${g.scored} rejected models that we could check on the next batch, ${g.helped} (${pct(g.helped, g.scored)}%) were better than the model we kept.`));
add(P("We think this is the most useful result of the paper. When there is not enough evidence, keeping the old model feels like the careful choice, but if we already know that this model is failing, it is often the wrong one. A better gate could ask for less proof in that situation, or let both models run side by side on the next batch. We have not changed the gate yet, because testing a change on the same streams would not be a fair test."));
add(P("Our results partly agree with Dasari [8]. On real streams, periodic retraining was hard to beat for us too. In S4, on the other hand, reacting to the loss was clearly better than a schedule, possibly because our labels arrive without delay. Like Mahadevan and Mathioudakis [22], we find that looking at the cost avoids unnecessary retraining, although in our case it did not make the model more accurate. Policies that follow the size of the drift, as in [20] and [21], are represented here by B2. It works well on ELEC2, where the inputs and the right answers change together, and fails when only the answers change. We cannot compare our numbers with those papers directly, since they use other data and models."));
add(P("So when does AMDA make sense? If only accuracy counts and the model may change all the time, an online learner like Adaptive Random Forest is the better choice. If nobody has to approve changes, retraining after a clear loss is simpler and works at least as well. AMDA is meant for cases where the model has to be a fixed version, and where someone must be able to explain, approve and undo every change. Areas like finance or health care come to mind, but we have not tested AMDA there. Anyone who uses it on data with many classes should also give the gate a larger test set than we did."));

add(H1("8. Limitations and Threats to Validity"));
add(P("We used only six real streams, and three of them come from the same project, so they are not fully independent. ELEC2 was also used while designing AMDA-R. Five seeds are few, and small differences should be read with care. On the real streams the seeds only change the model and the split of the data, so they do not tell us how the results would look on other streams. In our tests, labels arrive immediately and every action is approved, which is rarely true in practice. With late labels AMDA would react later, and without labels it could not react at all. People might also reject good suggestions or take days to answer. The platform can recommend an UPDATE but cannot run it yet, so our test program did this part. New models were trained on a single batch with default settings, which keeps the comparison fair but lowers the accuracy of all methods that retrain."));
add(P("Some details of the method could be improved too. Retraining is allowed from 50 labelled rows, but the gate needs 20 test rows, which are a fifth of the batch. With fewer than 100 rows a model can therefore be trained but never accepted. An old model is chosen and tested on the same batch, which makes its gain look slightly better than it is. The weights in the drift score and the limits of the gate are our own choices, and we did not test other values for all of them. We also looked at classification only."));
add(P(`Costs were measured on one computer. One of the checks we had planned also failed, since for 8 of 11 actions the time did not grow in proportion to the batch size. Every action has some fixed work that does not depend on it. The costs do not include the time for collecting the evidence. If we count it, AMDA-R with the Random Forest needs more processor time than Adaptive Random Forest on every real stream (${f1(Math.min(...REAL.map((x) => rs(x, "rf", REV).cpu_seconds)))} to ${f1(Math.max(...REAL.map((x) => rs(x, "rf", REV).cpu_seconds)))} seconds per run, against ${f1(Math.min(...REAL.map((x) => rs(x, "online", "ARF").cpu_seconds)))} to ${f1(Math.max(...REAL.map((x) => rs(x, "online", "ARF").cpu_seconds)))}).`));

add(H1("9. Conclusion and Future Work"));
add(P("We presented AMDA, a platform that decides after every batch whether to keep, reuse, update or retrain a model, based on measured loss and measured cost. It recovers quickly when the right answers change, which drift alarms on the inputs cannot notice, and its revised version did better than three common drift detectors on real streams. It was not better than simply retraining after a clear loss, and a strong online learner was more accurate. On the streams with many classes, a large part of the problem was the gate, which often kept a failing model because it had too little data to judge the new one. AMDA is therefore useful mainly where changes to a model must be explained and approved."));
add(P("The next step is a gate that can still decide when there is little test data, tested on new streams. After that we want to look at late or missing labels, run UPDATE inside the platform, and study how people actually use the approval step."));

add(H1("Declarations"));
const DECL = (label, text) => { afterBlock = true; add(P(`**${label}.** ${text}`)); };
DECL("Funding", "The authors received no funding for this work.");
DECL("Competing interests", "The authors declare no competing interests.");
DECL("Data availability", "ELEC2 and Airlines are available on OpenML (data ids 151 and 1169); Weather and the INSECTS streams are public and are fetched by experiments/real_streams_study.py. The original per-batch results (runs.jsonl), the configuration files and the analysis tables are in the project repository.");
DECL("Code availability", "The platform, the experiment runners and the analysis scripts (folder experiments) are available at https://github.com/HimanshiSingla-Sigma/Adaptive-Model-Drift-Aware-Research.");
DECL("Author contributions", "H. Singla led the work: conceptualisation, methodology, software, data curation, experiments, formal analysis, visualisation and writing of the original draft. E. Gogia contributed to the data collection, the literature survey, and the review and editing of the manuscript. G. Sharma supervised the project and advised on the methodology and the evaluation.");

add(H1("References"));
const refs = [
  "J. Gama, I. Žliobaitė, A. Bifet, M. Pechenizkiy, and A. Bouchachia, “A survey on concept drift adaptation,” ACM Computing Surveys, vol. 46, no. 4, art. 44, 2014.",
  "J. Lu, A. Liu, F. Dong, F. Gu, J. Gama, and G. Zhang, “Learning under concept drift: A review,” IEEE Trans. Knowledge and Data Engineering, vol. 31, no. 12, pp. 2346–2363, 2019.",
  "G. I. Webb, R. Hyde, H. Cao, H. L. Nguyen, and F. Petitjean, “Characterizing concept drift,” Data Mining and Knowledge Discovery, vol. 30, no. 4, pp. 964–994, 2016.",
  "D. Sculley et al., “Hidden technical debt in machine learning systems,” in Advances in Neural Information Processing Systems 28, 2015.",
  "D. Kreuzberger, N. Kühl, and S. Hirschl, “Machine learning operations (MLOps): Overview, definition, and architecture,” IEEE Access, vol. 11, pp. 31866–31879, 2023.",
  "N. Gunasekara et al., “Recurrent concept drifts on data streams,” in Proc. Int. Joint Conf. Artificial Intelligence (IJCAI), 2024.",
  "F. Majidi et al., “An efficient model maintenance approach for MLOps,” Empirical Software Engineering, vol. 31, no. 1, p. 21, 2026.",
  "S. Dasari, “When to retrain: An empirical study of retraining policies for streaming ML under concept drift, budget, and latency constraints,” arXiv preprint arXiv:2608.19488, 2026.",
  "J. Poray et al., “Updating machine learning models in real-world applications: Finding best deployment settings,” in Proc. Int. Conf. Artificial Intelligence, Computer, Data Sciences and Applications (ACDSA). IEEE, 2025.",
  "E. S. Page, “Continuous inspection schemes,” Biometrika, vol. 41, no. 1/2, pp. 100–115, 1954.",
  "J. Gama, P. Medas, G. Castillo, and P. Rodrigues, “Learning with drift detection,” in Advances in Artificial Intelligence (SBIA 2004), LNCS 3171. Springer, 2004, pp. 286–295.",
  "M. Baena-García, J. del Campo-Ávila, R. Fidalgo, A. Bifet, R. Gavaldà, and R. Morales-Bueno, “Early drift detection method,” in Proc. 4th Int. Workshop Knowledge Discovery from Data Streams, 2006.",
  "A. Bifet and R. Gavaldà, “Learning from time-changing data with adaptive windowing,” in Proc. SIAM Int. Conf. Data Mining (SDM), 2007, pp. 443–448.",
  "J. Komorniczak and P. Ksieniewicz, “Unsupervised concept drift detection based on parallel activations of neural network,” in Discovering Drift Phenomena in Evolving Landscapes, LNCS. Cham, Switzerland: Springer, 2025, pp. 111–127.",
  "W. Yang et al., “Diagnosing concept drift with visual analytics,” in Proc. IEEE Conf. Visual Analytics Science and Technology (VAST), 2020.",
  "A. Bifet and R. Gavaldà, “Adaptive learning from evolving data streams,” in Advances in Intelligent Data Analysis VIII (IDA), LNCS 5772. Springer, 2009, pp. 249–260.",
  "A. Bifet, G. Holmes, and B. Pfahringer, “Leveraging bagging for evolving data streams,” in Machine Learning and Knowledge Discovery in Databases (ECML PKDD), LNCS 6321. Springer, 2010, pp. 135–150.",
  "H. M. Gomes et al., “Adaptive random forests for evolving data stream classification,” Machine Learning, vol. 106, no. 9–10, pp. 1469–1495, 2017.",
  "O. Ayoub et al., “Liquid neural network-based adaptive learning vs. incremental learning for link load prediction amid concept drift due to network failures,” arXiv preprint arXiv:2404.05304, 2024.",
  "E. K. Katalay, D. O. Dimandja, and J. F. Masakuna, “A multi-criteria automated MLOps pipeline for cost-effective cloud-based classifier retraining in response to data distribution shifts,” arXiv preprint arXiv:2512.11541, 2025.",
  "K. Shakhovska and P. Pukach, “Severity-aware drift adaptation for cost-efficient model maintenance,” AI, vol. 6, no. 11, p. 279, 2025.",
  "A. Mahadevan and M. Mathioudakis, “Cost-effective retraining of machine learning models,” arXiv preprint arXiv:2310.04216, 2023.",
  "H. Kanda, H. Okamura, and T. Dohi, “A note on optimal retraining strategy for ML systems,” in Proc. 10th Int. Conf. Dependable Systems and Their Applications (DSA). IEEE, 2023.",
  "V. M. A. Souza, D. M. dos Reis, A. G. Maletzke, and G. E. A. P. A. Batista, “Challenges in benchmarking stream learning algorithms with real-world data,” Data Mining and Knowledge Discovery, vol. 34, no. 6, pp. 1805–1858, 2020.",
  "J. Gama, R. Sebastião, and P. P. Rodrigues, “On evaluating stream learning algorithms,” Machine Learning, vol. 90, no. 3, pp. 317–346, 2013.",
  "L. Breiman, “Random forests,” Machine Learning, vol. 45, no. 1, pp. 5–32, 2001.",
  "F. Pedregosa et al., “Scikit-learn: Machine learning in Python,” Journal of Machine Learning Research, vol. 12, pp. 2825–2830, 2011.",
  "J. Lin, “Divergence measures based on the Shannon entropy,” IEEE Trans. Information Theory, vol. 37, no. 1, pp. 145–151, 1991.",
  "B. Efron and R. J. Tibshirani, An Introduction to the Bootstrap. New York, NY, USA: Chapman & Hall, 1993.",
  "LangChain, “LangGraph: Building stateful, multi-actor applications with LLMs as graphs,” software library, https://github.com/langchain-ai/langgraph, 2024.",
  "M. Harries, “SPLICE-2 comparative evaluation: Electricity pricing,” Tech. Rep. UNSW-CSE-TR-9905, University of New South Wales, 1999.",
  "R. Elwell and R. Polikar, “Incremental learning of concept drift in nonstationary environments,” IEEE Trans. Neural Networks, vol. 22, no. 10, pp. 1517–1531, 2011.",
  "J. Vanschoren, J. N. van Rijn, B. Bischl, and L. Torgo, “OpenML: Networked science in machine learning,” SIGKDD Explorations, vol. 15, no. 2, pp. 49–60, 2014.",
  "J. Montiel et al., “River: Machine learning for streaming data in Python,” Journal of Machine Learning Research, vol. 22, no. 110, pp. 1–8, 2021.",
];
refs.forEach((r, i) => body.push(new Paragraph({ children: [T(`[${i + 1}]\t`, { size: 19 }), ...runs(r, { size: 19 })],
  tabStops: [{ type: TabStopType.LEFT, position: 480 }], indent: { left: 480, hanging: 480 }, alignment: AlignmentType.LEFT,
  spacing: { after: 70, line: 240 } })));





// ---------------------------------------------------------------- document
const doc = new Document({
  creator: "Himanshi Singla",
  title: "AMDA: Adaptive Model Drift-Aware MLOps",
  styles: { default: { document: { run: { font: FONT, size: 22 } } } },
  numbering: { config: [
    { reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } }] },
    { reference: "contrib", levels: [{ level: 0, format: LevelFormat.DECIMAL, text: "(%1)", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 600, hanging: 400 } } } }] },
  ] },
  sections: [{
    // First page carries the title block, so it has no running head
    properties: { titlePage: true, page: { size: { width: 12240, height: 15840 }, margin: { top: 1440, bottom: 1300, left: 1440, right: 1440, header: 700, footer: 600 } } },
    headers: {
      default: new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT,
        border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: "8C8C8C", space: 4 } },
        children: [T("H. Singla, E. Gogia, G. Sharma · AMDA: evidence-based model adaptation under drift", { size: 17, italics: true, color: "404040" })] })] }),
      first: new Header({ children: [new Paragraph({ children: [] })] }),
    },
    footers: {
      default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 18 })] })] }),
      first: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT], font: FONT, size: 18 })] })] }),
    },
    children: body,
  }],
});
Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(OUT, buf); console.log(`wrote ${OUT} (${buf.length} bytes)`); });
