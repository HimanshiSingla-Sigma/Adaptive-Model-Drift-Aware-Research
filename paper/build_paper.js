// Builds paper/AMDA_Research_Paper.docx from the experiment results (experiments/results/paper_v2/analysis)
// and the figures. Tables are generated from the CSVs, so their numbers cannot drift from the runs.
// Run: NODE_PATH=<dir with docx-js>/node_modules node paper/build_paper.js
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
let eqNo = 0;

const ROOT = path.resolve(__dirname, "..");
const RES = path.join(ROOT, "experiments/results/paper_v2/analysis");
const FIG = path.join(ROOT, "paper/figures");
const OUT = path.join(ROOT, "paper/AMDA_Research_Paper.docx");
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
      new TextRun({ text: `\t(${eqNo})`, font: FONT, size: 22 })],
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

// ---------------------------------------------------------------- document body
const body = [];
const add = (...xs) => xs.flat().forEach((x) => body.push(x));

// ---------------------------------------------------------------- title block
const T = (text, o = {}) => new TextRun({ text, font: FONT, ...o });
add(new Paragraph({ children: [T("Research Article", { size: 18, smallCaps: true, color: "595959" })], alignment: AlignmentType.LEFT, spacing: { after: 240 },
  border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: "000000", space: 4 } } }));
add(new Paragraph({ children: [T("AMDA: Adaptive Model Drift-Aware Autonomous MLOps for Evidence-Based Machine Learning Model Adaptation", { bold: true, size: 34 })],
  alignment: AlignmentType.LEFT, spacing: { after: 240, line: 300 } }));
add(new Paragraph({ children: [T("Himanshi Singla", { size: 24 }), T("1,*", { size: 24, superScript: true }), T(", Eklavya Gogia", { size: 24 }), T("1", { size: 24, superScript: true })], spacing: { after: 100 } }));
add(new Paragraph({ children: [T("1", { size: 18, superScript: true }), T("[Department], [Institution], [City], [Country]", { size: 18, italics: true })], spacing: { after: 20 } }));
add(new Paragraph({ children: [T("*", { size: 18, superScript: true }), T("Corresponding author: [e-mail address]", { size: 18, italics: true })], spacing: { after: 320 } }));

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
ABSTRACT(`Deployed machine-learning models degrade when the data they serve changes, yet most maintenance policies answer only one question, whether to retrain, and they usually answer it from a single drift alarm. We present AMDA, an MLOps platform whose adaptation decision is an explicit, deterministic choice among four actions: SKIP, REUSE of a former champion, incremental UPDATE, and full RETRAIN. The choice is made from measured evidence. Distribution drift is scored per feature as a weighted combination of Kolmogorov–Smirnov, normalised Wasserstein-1 and Jensen–Shannon distances, with severity thresholds calibrated against a no-drift null for the actual batch sizes. Expected benefit is taken only from label-based performance and enters a cost-penalised utility through its 95% bootstrap lower bound. Every adapted model must pass a paired-bootstrap multi-metric gate before promotion; a language model may explain a decision but cannot change it. We evaluate AMDA prequentially on the ELEC2 electricity stream and on seven synthetic drift scenarios with known ground truth (five seeds, two learners, 920 runs), against static, periodic, drift-triggered and always-update baselines, three ablations and a sensitivity analysis of the cost assumptions. Adaptation costs are measured as the CPU time of each action relative to a retrain, and the cost weight is derived from the degradation thresholds. On concept and recurring drift AMDA recovers within one to two batches; under concept drift it exceeds drift-triggered retraining by ${f3(n.c_s4_b2.delta_f1_A0_minus_baseline)} macro-F1 (Random Forest) at a fraction of the cost of periodic retraining, while on stable, covariate-shift and prior-shift streams it avoids needless adaptation. On ELEC2 the full system trails drift-triggered retraining (${n.e_a0} vs ${n.e_b2}); an ablation shows that the decision policy itself is the strongest Random Forest variant (${n.e_a0ng}) and that the shortfall comes from the promotion gate rejecting candidates on small hold-outs. We report these trade-offs, and the conditions under which each policy wins, as the main findings.`);
KEYWORDS("concept drift · MLOps · model maintenance · model reuse · adaptive learning · bootstrap · candidate validation");

// 1 Introduction
add(H1("1. Introduction"));
add(P("A model that performed well at deployment is evaluated against a world that keeps moving. Customer behaviour, prices, sensor calibration and seasonal regimes change the joint distribution of inputs and labels, a phenomenon studied as concept drift [12]–[14]. In production the consequence is operational: an organisation must decide, repeatedly and under budget, what to do with the deployed model. Engineering practice has converged on monitoring and automated retraining pipelines [15], [16], but the decision itself is still commonly reduced to a trigger: retrain on a schedule, or retrain when a drift detector fires."));
add(P("That reduction loses information in two directions. First, distribution drift is not the same as harm. A covariate shift that leaves P(y|x) unchanged may cost nothing, while a pure concept change can leave the input distribution untouched and go unnoticed by an input-drift alarm [14]. Second, retraining is only one response. When an earlier regime returns, a previously deployed model may already be the best available model [6], [7]; an update-capable learner can be refreshed incrementally at a fraction of the cost of retraining [9], [11]; and often the correct response is to do nothing and record why [3], [8]."));
add(P("AMDA (Adaptive Model Drift-Aware Autonomous MLOps) treats model maintenance as an evidence-based decision with four actions, RETRAIN, UPDATE, REUSE and SKIP, made by a deterministic engine whose inputs are measured quantities and whose output is auditable. It is implemented as a working platform (FastAPI back end, React front end, Supabase persistence, MLflow tracking) in which drift monitoring, decisions, human approval, candidate validation and promotion are first-class, logged steps. This paper describes the method and reports a controlled evaluation of the decision policy. Its contributions are:"));
add(NUM("A **four-action adaptation policy** in which benefit comes only from label-based performance evidence, enters a cost-penalised utility through a one-sided 95% bootstrap lower bound, and fails closed when evidence is missing or not resamplable; the costs are measured per estimator as relative CPU time with a validated procedure, and the cost weight is derived rather than chosen (Section 4.6)."));
add(NUM("A **calibrated drift-severity score** that combines Kolmogorov–Smirnov, normalised Wasserstein-1 and Jensen–Shannon distances per feature, with thresholds set at the 95th and 99th percentiles of a no-drift null for the actual reference and batch sizes (Section 4.5)."));
add(NUM("**Compatibility-gated REUSE** of former champions, eligible only when the current batch lies within the calibrated no-drift distance of that model’s own training reference and its measured paired gain is positive, and a **multi-metric promotion gate** with per-class guardrails (Sections 4.5–4.7)."));
add(NUM("A **prequential evaluation** on ELEC2 and seven synthetic drift scenarios against four baselines and three ablations, including an ablation that isolates the effect of the promotion gate, with every number produced by an open experiment runner that calls the platform’s own decision code (Sections 5–6)."));
add(P("Section 2 reviews related work. Section 3 states the problem. Section 4 describes the platform and the decision method. Section 5 gives the experimental design and Section 6 the results. Section 7 discusses the findings and their limits, and Sections 8 and 9 conclude."));

// 2 Literature
add(H1("2. Literature Survey"));
add(P("Surveys of concept drift distinguish virtual drift (a change in P(x)) from real drift (a change in P(y|x)), and sudden, gradual, incremental and recurring patterns [12]–[14]. Adaptation strategies range from blind periodic retraining to detector-triggered retraining and ensembles. MLOps research frames these strategies as part of a production life cycle that includes monitoring, versioning and governed deployment [15], [16]. Table 1 summarises the recent studies closest to AMDA and the gap each leaves."));
add(TCAP("**Table 1.** Closely related studies, their contribution and the gap addressed by AMDA."));
const lit = [
  ["Katalay, Dimandja & Masakuna [1], 2025", "Multi-criteria statistical triggers for cost-effective automated classifier retraining in cloud MLOps.", "Retraining is the only response; no reuse, update or explicit no-action decision.", "Four actions chosen by a cost-penalised utility over measured benefit."],
  ["Shakhovska & Pukach [2], 2025", "Severity-aware adaptation using KS, Wasserstein and JS with severity-dependent responses.", "Severity is used as the decision signal; drift is not checked against measured harm.", "Severity is calibrated and reported, but benefit comes only from label-based performance."],
  ["Mahadevan & Mathioudakis (CARA) [3], 2023", "Cost-aware retraining weighing staleness against retraining cost.", "Retrain-or-not decision.", "Cost enters every action’s utility; REUSE and UPDATE are cheaper alternatives."],
  ["Komorniczak & Ksieniewicz (PADD) [4], 2024", "Unsupervised drift detection from neural activations.", "Detection alone does not decide an action; label-free drift cannot show harm.", "Unlabelled drift is recorded and the decision fails closed to SKIP until labels confirm harm."],
  ["Yang et al. (DriftVis) [5], 2020", "Visual analytics for diagnosing drift and its link to accuracy.", "Diagnosis, not an automated policy.", "Structured evidence feeds an automated, auditable decision and a gated promotion."],
  ["Gunasekara et al. [6], 2024", "Survey of recurrent concept drift on data streams.", "Motivates reuse of past knowledge without a deployable compatibility mechanism.", "REUSE requires regime compatibility and a positive paired gain."],
  ["Majidi et al. (SimReuse) [7], 2026", "Similarity-based reuse of past models for recurring distributions.", "Reuse is the focus; other actions are not jointly decided.", "Reuse competes with SKIP, UPDATE and RETRAIN in one utility."],
  ["Kanda, Okamura & Dohi [8], 2023", "Probabilistic comparison of periodic and detector-based retraining.", "Retraining schedules only.", "Periodic and drift-triggered retraining are evaluated as baselines."],
  ["Dasari [9], 2026", "Empirical study of retraining policies under drift, budget and latency.", "No historical reuse; no gated promotion.", "Adds compatibility-gated REUSE and a promotion gate."],
  ["Ayoub et al. [10], 2024", "Liquid neural networks versus incremental learning under drift.", "Compares learners rather than maintenance actions.", "UPDATE is feasible only for update-capable estimators."],
  ["Poray et al. [11], 2025", "Update frequency and data volume for model updates in virtual metrology.", "Evaluates update settings, not action choice.", "UPDATE is one candidate action, chosen only when its utility is highest."],
];
add(table(["Study, year", "Contribution", "Gap", "What AMDA addresses"], lit, [2000, 2560, 2400, 2400], { size: 17, leftAll: true }));
add(P("Across these studies three gaps recur: drift magnitude is used as a proxy for the benefit of acting; the action space is mostly retrain-or-not; and the step from a trained candidate to a deployed model is rarely gated by an explicit, statistically guarded comparison. AMDA addresses all three, treating drift as an input to the decision rather than as the decision itself."));

// 3 Problem
add(H1("3. Problem Formulation"));
add(P("Data arrive as a sequence of batches B_t = (X_t, y_t), t = 1, …, T, where X_t contains n_t rows of d features and y_t holds their labels in {1, …, K}, which are revealed only after the batch has been predicted. At the start of batch t the deployed *champion* is a classifier f_t with its training (reference) sample R_t and its holdout macro-F1 F̂_t. The *archive* 𝒜_t holds every former champion k with (f_k, R_k, F̂_k). Once the labels of batch t are available, a policy π maps the evidence z_t to one action:"));
add(EQ(["a", sub("", "t"), " = π", rb(sub("z", "t")), " ∈ 𝔸 = ", cb("SKIP, REUSE, UPDATE, RETRAIN")], "action"));
add(P("A non-SKIP action produces a candidate model; if the candidate is promoted it becomes f_{t+1}, otherwise f_{t+1} = f_t. Each action has a cost c(a) ≥ 0 with c(SKIP) = 0. Predictive performance is measured *prequentially*, on each batch before its labels are used [18]:"));
add(EQ([sub("F1", "t"), " = MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "preq"));
add(P("An ideal policy would maximise the long-run trade-off"));
add(EQ(["J", rb("π"), " = ", frac("1", "T"), sum("t=1", "T", sub("F1", "t")), " − η ", sum("t=1", "T", ["c", rb(sub("a", "t"))])], "objective"));
add(P(`for some rate η > 0 at which accuracy and cost are exchanged. Future batches are unknown, so AMDA optimises a myopic, confidence-bounded surrogate of (${eq.objective}) at every batch (Section 4.6), using only quantities measured on data that has already arrived. Section 6 reports both terms of (${eq.objective}) separately instead of fixing η. Table 2 summarises the notation.`));
add(TCAP("**Table 2.** Notation."));
add(table(["Symbol", "Meaning"], [
  ["B_t = (X_t, y_t), n_t", "Monitoring batch t, its features, labels and size"],
  ["f_t, R_t, F̂_t", "Champion at batch t, its training (reference) sample, its holdout macro-F1"],
  ["𝒜_t; f_k, R_k", "Archive of former champions; archived model k and its reference"],
  ["d, K", "Number of features and of classes"],
  ["s_j, D_t", "Severity of feature j; batch drift score (mean of s_j)"],
  ["θ₁, θ₂", "Calibrated severity thresholds (null 95th / 99th percentiles)"],
  ["Δ_t", "Absolute macro-F1 degradation of the champion on batch t"],
  ["G_{t,k}", "Macro-F1 gain of archived model k over the champion on batch t"],
  ["LB_{1−α}(·)", "One-sided bootstrap lower confidence bound (α = 0.05)"],
  ["U_t(a), c(a), λ, τ", "Utility and cost of action a; cost weight (0.5); severe-degradation scale (0.10)"],
  ["ℱ_t", "Set of feasible actions at batch t"],
], [2600, 6760], { leftAll: true }));

// 4 Method
add(H1("4. Proposed Methodology"));
add(H2("4.1 Methodology Overview"));
add(P("AMDA has two phases (Fig. 1). In the initial pipeline a user creates a project, uploads data and selects a target; the platform cleans and profiles the data, splits it, fits leakage-safe preprocessing on the training partition only, trains a model, and registers it as the first champion only if it beats a majority-class baseline under a bootstrap test. The registered champion, its preprocessing, its training reference and its holdout metrics are stored together, so that every later comparison has a fixed point of reference."));
add(P("In the adaptation loop every monitoring batch is scored by the champion and turned into evidence: per-feature drift and its calibrated severity, missingness change, label-based performance degradation with its bootstrap distribution, and the measured performance of each former champion on the batch. A deterministic engine maps this evidence to one action. A person approves or rejects any non-SKIP recommendation in a decision centre; the approved action is executed; and the resulting candidate is promoted only through a multi-metric gate with an atomic champion swap. Every step is written to an audit log. A large language model (Groq) can produce a natural-language explanation of a recorded decision, but no code path allows it to select or alter an action."));
add(H2("4.2 Complete AMDA Workflow"));
add(figure(path.join(FIG, "fig1_amda_workflow.png"), 6.2, "**Fig. 1.** End-to-end workflow of AMDA as implemented. A: initial pipeline that produces the first champion. B: per-batch adaptation loop. Benefit enters the utility only through measured, label-based performance; the language model explains but cannot decide."));

add(H2("4.3 Data Preparation in the Initial Pipeline"));
add(H3("4.3.1 Data ingestion"));
add(P("Datasets are uploaded as CSV files (or chosen from bundled samples), versioned with a content hash, and stored in object storage (Supabase Storage) with a local cache, so that any model can later be traced to the exact file it was trained on."));
add(H3("4.3.2 Data cleaning and quality validation"));
add(P("The cleaning step removes exact duplicate rows and rows that are entirely empty, and records a profile of each column (type, missing share, cardinality). During monitoring, the absolute change in each feature’s missing share relative to the reference is computed; a change of 0.40 or more triggers a data-quality gate that forces SKIP, because adapting on corrupted data is unsafe."));
add(H3("4.3.3 Missing values, encoding and scaling"));
add(P("Numeric features are imputed with the training median and standardised (zero mean, unit variance). Categorical features are imputed with the training mode, ordinally encoded with an explicit code for unseen categories, and min–max scaled. The target is label-encoded and the class order is stored with the model, because two models can be compared only if they encode classes identically. Every transform is fitted on the training partition only and then applied unchanged to validation, test and monitoring data."));
add(H3("4.3.4 Data splitting"));
add(P("The initial dataset is split into training, validation and test partitions of 70%, 10% and 20%, stratified by class when every class has at least two rows, with a fixed seed."));

add(H2("4.4 Model Training"));
add(P("The platform trains one model per request from a fixed menu of scikit-learn estimators [23]. The default is a Random Forest [20]; Gradient Boosting, Logistic Regression and a Decision Tree are also available, and an SGD classifier is used where incremental updates are required. Hyperparameters are selected by a grid search with stratified k-fold cross-validation (k = 5 by default) on the training partition only, scored by macro-F1 (Table 3). Each fold refits the preprocessing on its own training rows, so no statistic of the held-out fold reaches imputation, scaling or encoding, and the validation and test partitions are never used for selection. Every grid contains the default setting, whose cross-validated score is reported next to the selected one. The selected values are stored with the model version and reused by every later RETRAIN, so tuning runs once per project and adaptation stays fast. The experiments of Section 5 use the default values, so that all policies are compared with the same learner."));
add(P("The first model of a project becomes champion only if it beats chance (gate bootstrap_chance_v1): the lower bound of a 95% percentile bootstrap interval of its holdout macro-F1 minus the expected macro-F1 of guessing each class with its training frequency must be positive,"));
add(EQ([sub("Q", "0.025"), rb(cb([subsup("MacroF1", "b", "*"), rb("f"), " − ", sub("MacroF1", "chance")])), " > 0,     ", sub("MacroF1", "chance"), " = ", frac("1", "K"), sum("k=1", "K", frac(["2 ", sub("p", "k"), " ", sub("q", "k")], [sub("p", "k"), " + ", sub("q", "k")]))], "firstgate"));
add(P("where p_k and q_k are the holdout and training frequencies of class k. An earlier version compared the model with always predicting the majority class. Because that predictor scores far below chance on macro-F1, it admitted models trained on pure noise: in 40 noise datasets, 65% (default hyperparameters) and 68% (tuned) passed, against 0% and 2.5% with the chance baseline (experiments/gate_noise_check.py), while clearly learnable data still passed in 95–100% of cases."));
add(TCAP("**Table 3.** Estimators, default hyperparameters and cross-validation search spaces (seed = run seed)."));
add(table(["Model", "Defaults", "Search space"], [
  ["Random Forest (default)", "n_estimators = 100, min_samples_leaf = 2", "n_estimators ∈ {100, 200}; max_depth ∈ {None, 10, 20}; min_samples_leaf ∈ {1, 2, 5}"],
  ["Gradient Boosting", "n_estimators = 100, max_depth = 4", "n_estimators ∈ {100, 200}; learning_rate ∈ {0.05, 0.1}; max_depth ∈ {3, 4}"],
  ["Logistic Regression", "C = 1, max_iter = 1000", "C ∈ {0.1, 1, 10}"],
  ["Decision Tree", "max_depth = 8", "max_depth ∈ {4, 8, 12, None}; min_samples_leaf ∈ {1, 5, 10}"],
  ["SGD classifier", "loss = log-loss, α = 10⁻⁴; partial_fit for UPDATE", "not tuned (used for the UPDATE experiments)"],
  ["Preprocessing", "median imputation + standard scaling (numeric); mode imputation + ordinal encoding + min–max scaling (categorical)", "refitted inside every fold"],
], [2000, 3500, 3860], { leftAll: true }));

add(H2("4.5 Evidence Construction"));
add(H3("4.5.1 Distribution drift"));
add(P("Let r = (r_1, …, r_m) be the reference values of a numeric feature j (from R_t) and x = (x_1, …, x_n) its values in the current batch, with empirical distribution functions F̂_r and F̂_x. AMDA computes three distances, each bounded in [0, 1]. The two-sample Kolmogorov–Smirnov statistic is"));
add(EQ([sub("KS", "j"), " = ", sub("sup", "z"), " ", "|", sub("F̂", "r"), rb("z"), " − ", sub("F̂", "x"), rb("z"), "|"], "ks"));
add(P("The Wasserstein-1 distance is normalised by the pooled range of the two samples and clipped at 1:"));
add(EQ([sub("W", "j"), " = min", cb(["1, ", frac(["1"], ["max", rb("r ∪ x"), " − min", rb("r ∪ x")]), integral(["|", sub("F̂", "r"), rb("z"), " − ", sub("F̂", "x"), rb("z"), "| dz"])])], "w1"));
add(P("For the Jensen–Shannon distance [21] the pooled range is divided into ten equal-width bins with counts n^r_b and n^x_b. With Laplace smoothing ε = 10⁻⁷ the bin probabilities are p_b = (n^r_b + ε) / Σ_b′ (n^r_b′ + ε), similarly q_b, and M = (p + q)/2. Then"));
add(EQ([sub("JS", "j"), " = ", sqrt([frac("1", "2"), " KL", rb("p ∥ M"), " + ", frac("1", "2"), " KL", rb("q ∥ M")]), ",   KL", rb("p ∥ M"), " = ", sum("b=1", "10", [sub("p", "b"), " ", sub("log", "2"), " ", frac(sub("p", "b"), sub("M", "b"))])], "js"));
add(P("which is the square root of the base-2 divergence and therefore a metric in [0, 1]. Categorical features use the same distance over the union of observed categories (ε = 10⁻⁴). The per-feature severity and the batch drift score are"));
add(EQ([sub("s", "j"), " = 0.4 ", sub("KS", "j"), " + 0.3 ", sub("W", "j"), " + 0.3 ", sub("JS", "j"), ",       ", sub("D", "t"), " = ", frac("1", "d"), sum("j=1", "d", sub("s", "j"))], "severity"));
add(P("so that D_t ∈ [0, 1]. The population stability index is computed and stored for reporting but does not enter D_t. Data quality is summarised by the largest change in a feature’s missing share m_j:"));
add(EQ([subsup("Δ", "t", "miss"), " = ", sub("max", "j"), " ", "|", sub("m", "j"), rb(sub("X", "t")), " − ", sub("m", "j"), rb(sub("R", "t")), "|"], "miss"));

add(H3("4.5.2 Calibrated drift severity"));
add(P("Finite samples produce non-zero distances even without drift, and the size of this noise floor depends on the sample sizes. AMDA therefore calibrates the thresholds for each pair of reference and batch sizes. The sizes are snapped down to the grid {5, 10, 20, 30, 50, 75, 100, 150, 200, 300, 500, 750, 1000, 2000, 5000}, giving ñ_R and ñ_X; M = 300 pairs (r^(m), x^(m)) of ñ_R and ñ_X independent N(0, 1) values are drawn (seed 42); s^(m) is computed for each with the production metric code; and"));
add(EQ([sub("θ", "1"), " = ", sub("Q", "0.95"), rb(cb(sup("s", "(m)"))), ",     ", sub("θ", "2"), " = ", sub("Q", "0.99"), rb(cb(sup("s", "(m)")))], "theta"));
add(P(`where Q_p is the empirical p-quantile over m = 1, …, M. The severity category is low if D_t < θ₁, moderate if θ₁ ≤ D_t < θ₂ and high if D_t ≥ θ₂. Because D_t is a mean over features while the null is computed for a single feature, the calibration is conservative: averaging reduces the variance of the score under no drift. The KS component is distribution-free under the null; for W and JS the standard normal null is an approximation. Severity describes the distribution only; it never stands in for benefit.`));

add(H3("4.5.3 Performance degradation and its uncertainty"));
add(P("With labels, the champion’s performance on the batch is its macro-F1 over the K classes,"));
add(EQ(["MacroF1", rb("y, ŷ"), " = ", frac("1", "K"), sum("k=1", "K", frac(["2", sub("TP", "k")], ["2", sub("TP", "k"), " + ", sub("FP", "k"), " + ", sub("FN", "k")]))], "macrof1"));
add(P("and its degradation is the absolute loss relative to its own holdout baseline:"));
add(EQ([sub("Δ", "t"), " = ", sub("F̂", "t"), " − MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "degradation"));
add(P("Its uncertainty is estimated with the nonparametric bootstrap [19]. Let I_b, b = 1, …, B (B = 1000, seed 42), be index vectors of length n_t drawn uniformly with replacement from {1, …, n_t}. The replicates and the one-sided lower confidence bound at level 1 − α (α = 0.05) are"));
add(EQ([subsup("Δ", "b", "*"), " = ", sub("F̂", "t"), " − MacroF1", rb([sub("y", ["t,", sub("I", "b")]), ", ", sub("ŷ", ["t,", sub("I", "b")])]), ",     ", sub("LB", "1−α"), rb(sub("Δ", "t")), " = ", sub("Q", "α"), rb(cb(subsup("Δ", "b", "*")))], "bootstrap"));
add(P("The replicate distribution is stored as its 101 percentiles, and Q_α is read from them by linear interpolation. Without labels, Δ_t is marked unavailable and no benefit can be claimed."));

add(H3("4.5.4 Historical model compatibility"));
add(P(`Every former champion k ∈ 𝒜_t is archived with its own training reference R_k. Its *regime distance* to the current batch is the drift score (${eq.severity}) computed against R_k, and its gain is measured on the labelled batch rows:`));
add(EQ([sub("D", "t,k"), " = ", frac("1", "d"), sum("j=1", "d", [sub("s", "j"), rb([sub("R", "k"), ", ", sub("X", "t")])]), ",     ", sub("G", "t,k"), " = MacroF1", rb([sub("y", "t"), ", ", sub("f", "k"), rb(sub("X", "t"))]), " − MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "regime"));
add(P("The gain is resampled with a *paired* bootstrap, applying the same index vectors I_b to both models, so that LB_{0.95}(G_{t,k}) reflects the uncertainty of the difference rather than of each score separately. The set of eligible former champions is"));
add(EQ([sub("ℰ", "t"), " = ", cb(["k ∈ ", sub("𝒜", "t"), " : schema", rb("k"), " = schema", rb("t"), ",  ", sub("D", "t,k"), " < ", sub("θ", "1"), rb(["|", sub("R", "k"), "|, ", sub("n", "t")]), ",  ", sub("G", "t,k"), " ≥ 0.01"])], "eligible"));
add(P("where schema equality covers the feature list and the class encoding, and every model in ℰ_t must also load and produce predictions."));

add(H2("4.6 AMDA Decision Layer"));
add(P("The engine is a pure function of the evidence z_t = (D_t, σ_t, Δ^{miss}_t, Δ_t, {Δ^{∗}_b}, {D_{t,k}, G_{t,k}}, n_t^{lab}, K_t): the same evidence always yields the same action. It applies safety gates, then feasibility rules, then a utility, then a deterministic tie-break."));
add(H3("4.6.1 Safety gates and feasibility"));
add(P(`If Δ^{miss}_t ≥ 0.40 the action is SKIP (data-quality block). Otherwise the feasible set is`));
add(EQ([sub("ℱ", "t"), " = ", cb("SKIP"), " ∪ ", cb(["RETRAIN : ", subsup("n", "t", "lab"), " ≥ 50, ", sub("K", "t"), " ≥ 2"]), " ∪ ", cb(["UPDATE : ", sub("f", "t"), " ∈ 𝒰, ", subsup("n", "t", "lab"), " ≥ 30"]), " ∪ ", cb(["REUSE : ", sub("ℰ", "t"), " ≠ ∅"])], "feasible"));
add(P("where n_t^{lab} is the number of labelled rows, K_t the number of classes present, and 𝒰 the set of update-capable estimators (SGD, Passive–Aggressive, multinomial naive Bayes). RETRAIN also requires an available training budget. If labels are missing, or the bootstrap distribution cannot be computed, RETRAIN and UPDATE are removed from ℱ_t (fail closed)."));
add(H3("4.6.2 Confidence-bounded utility"));
add(P("Benefit is never inferred from drift. For each feasible action it is the one-sided 95% lower confidence bound of a measured quantity:"));
add(EQ([sub("b", "t"), rb("a"), " = ", sub("LB", "0.95"), rb(sub("Δ", "t")), " for a ∈ {RETRAIN, UPDATE};   ", sub("b", "t"), rb("REUSE"), " = ", sub("max", ["k ∈ ", sub("ℰ", "t")]), " ", sub("LB", "0.95"), rb(sub("G", "t,k")), ";   ", sub("b", "t"), rb("SKIP"), " = 0"], "benefit"));
add(P("and the utility of an action trades this benefit, scaled by the severe-degradation threshold τ = 0.10, against its cost:"));
add(EQ([sub("U", "t"), rb("a"), " = ", frac([sub("b", "t"), rb("a")], "τ"), " − λ c", rb("a")], "utility"));
add(P("with τ = 0.10 and c(SKIP) = 0; the costs c(a) and the weight λ are measured and derived in Section 4.6.3. The selected action is"));
add(EQ([sub("a", "t"), " = ", sub("arg max", ["a ∈ ", sub("ℱ", "t")]), " ", sub("U", "t"), rb("a"), ",   ties broken in the order SKIP ≺ REUSE ≺ UPDATE ≺ RETRAIN"], "argmax"));
add(P("and a non-SKIP action is returned only if U_t(a_t) > U_t(SKIP) = 0. When REUSE wins, the eligible model with the largest gain lower bound is proposed. The engine also reports, for each action, the bootstrap probability that its benefit exceeds the break-even value"));
add(EQ(["β", rb("a"), " = λ τ ", rb(["c", rb("a"), " − c", rb("SKIP")]), ",     ", sub("Q", "t"), rb("a"), " = ", sup("P", "*"), rb([sup("b", "*"), rb("a"), " > β", rb("a")])], "confidence"));
add(P("which is shown to the approver as the confidence of the recommendation."));
add(H3("4.6.3 Measured adaptation costs"));
add(P("Costs are measured, not assumed. For each estimator the platform can train, the cost of an action is the CPU time of executing it end to end, relative to RETRAIN on the same batch. RETRAIN fits a candidate on the batch, saves it, predicts the holdout with candidate and incumbent and runs the promotion gate; UPDATE does the same with an incremental refit; REUSE loads the archived model, predicts the batch with it and with the incumbent, and runs the gate. With T_t(a) the CPU time of action a on batch t,"));
add(EQ(["c", rb("a"), " = ", sub("median", "t"), " ", frac([sub("T", "t"), rb("a")], [sub("T", "t"), rb("RETRAIN")]), ",     c", rb("RETRAIN"), " = 1,   c", rb("SKIP"), " = 0"], "cost"));
add(P("Times were taken single-threaded, with one warm-up execution discarded and three repetitions per batch, on every batch of ELEC2 (336 rows) and S1 (500 rows) (Table 4). The weight λ is derived rather than chosen. Requiring that RETRAIN be selected only when the champion has lost more than the moderate threshold τ_{moderate} = 0.05 with 95% confidence gives, by Proposition 2 below,"));
add(EQ(["λ = ", frac(sub("τ", "moderate"), [sub("τ", "severe"), " · c", rb("RETRAIN")]), " = ", frac("0.05", "0.10 · 1"), " = 0.5"], "lambda"));
add(TCAP("**Table 4.** Measured relative costs c(a): median over batches, interquartile range in brackets; RETRAIN time is the median CPU time of one retrain."));
add(costTable());
add(P(`The measurement was checked against criteria fixed before measuring. Repeated measurements agree (median coefficient of variation ${costCheck.cvMin}–${costCheck.cvMax}%), a fourfold CPU workload is measured within ${costCheck.knownAnswer}% of four times the single workload, the timer's own overhead is negligible, and cost ratios from the CPU clock and the wall clock agree within ${costCheck.clock}%. The pre-registered scaling check, which expected time to grow in proportion to batch size, failed for ${costCheck.scalingFailed} of ${costCheck.scalingTotal} actions: every action carries a large overhead that does not depend on batch size (the gate's bootstrap and saving the model), which flattens the growth. A model with a fixed part plus a part that follows the algorithm's complexity (n log n for tree training, n otherwise), fitted afterwards to the same measurements, explains the times with R² ≥ ${costCheck.r2Min}. This overhead is why UPDATE and REUSE cost almost as much as RETRAIN for estimators that train in milliseconds (Logistic Regression, Decision Tree, SGD), while REUSE costs a fraction of a retrain for the ensembles. Estimators without their own measurement use the most expensive measured cost of each action (UPDATE 0.76, REUSE 0.93). The ratios depend on batch size and hardware, so they are re-measured with the same script when either changes.`));
add(H3("4.6.4 Properties"));
add(P("Two properties follow directly from (" + eq.feasible + ")–(" + eq.argmax + ") and are useful for audit and for interpreting the experiments."));
add(PROP("Proposition 1 (fail-closed adaptation).", "If the labels of batch t are unavailable, or the degradation of the champion cannot be resampled, and no eligible former champion exists, then a_t = SKIP."));
add(PROOF(`Without labels or resamplable evidence RETRAIN and UPDATE are removed from ℱ_t (Section 4.6.1), and REUSE is infeasible because ℰ_t = ∅. Hence ℱ_t = {SKIP} and (${eq.argmax}) returns SKIP.`));
add(PROP("Proposition 2 (break-even rule).", "An action a ∈ ℱ_t \\ {SKIP} can be selected only if b_t(a) > β(a) = λτc(a). With λ = 0.5 and τ = 0.10 the threshold is 0.05 c(a) in absolute macro-F1: 0.05 for RETRAIN with every estimator, 0.038 for UPDATE of an SGD model, and for REUSE between 0.009 (Gradient Boosting) and 0.047 (Decision Tree)."));
add(PROOF(`By (${eq.argmax}) a non-SKIP action needs U_t(a) > U_t(SKIP) = 0, which by (${eq.utility}) is b_t(a)/τ > λc(a), i.e. b_t(a) > λτc(a). Substituting λ = 0.5 and τ = 0.10 gives 0.05 c(a).`));
add(P(`Proposition 2 makes the policy easy to read: RETRAIN requires 95% confidence that the champion has lost more than 0.05 macro-F1, which coincides with the moderate degradation threshold τ_{moderate} of the protocol. It also implies that when RETRAIN and UPDATE are both feasible they share the same benefit b_t, so UPDATE, the cheaper action, always has the higher utility. This is why the full policy never retrains an SGD champion in Section 6. Finally, RETRAIN’s benefit is the champion’s whole measured loss, an optimistic estimate that assumes the retrained model recovers all of it, while REUSE’s benefit is a gain already realised on the batch; when the two costs are close, as for a Decision Tree, RETRAIN can therefore outscore REUSE.`));
add(H3("4.6.5 Executing RETRAIN, UPDATE, REUSE and SKIP"));
add(P("**RETRAIN** trains a fresh candidate on the labelled rows of the triggering batch, holding out a stratified 20% for the gate; the old regime’s data is not mixed in, because recovering an old regime is the job of REUSE. **UPDATE** refits an update-capable champion incrementally on the same 80% of the batch, keeping its fitted preprocessing. **REUSE** proposes the eligible former champion with the highest gain lower bound. **SKIP** keeps the champion and records the most specific reason: stable stream, virtual drift confirmed by labels, insufficient or low-confidence evidence, or a data-quality block. Staleness and operational risk are not modelled in the utility; they are reported as such rather than estimated."));

add(H2("4.7 Candidate Validation, Promotion and Audit"));
add(P("A non-SKIP decision is a recommendation. In the platform it must be approved by a person, after which the action is executed and the resulting candidate g is compared with the incumbent f on identical held-out rows H by the multi_metric_v1 gate. With paired bootstrap replicates of the macro-F1 difference ΔF^{∗}_b (B = 1000, seed 42), the candidate passes only if all of the following hold:"));
add(EQ(["ΔF = MacroF1", rb("g"), " − MacroF1", rb("f"), " ≥ 0.01,      ", sub("Q", "0.025"), rb(cb(subsup("ΔF", "b", "*"))), " > 0"], "gate_gain"));
add(EQ(["ΔAcc ≥ −0.01,     ", sub("ΔPrec", "macro"), " ≥ −0.03,     ", sub("ΔRec", "k"), " ≥ −0.03  ∀k,     |H| ≥ 20,  ", sub("min", "k"), " ", sub("n", "k"), " ≥ 5"], "gate_guard"));
add(P(`The first condition requires a practically relevant gain, the second a two-sided 95% percentile interval that excludes zero, and (${eq.gate_guard}) guards accuracy, macro precision and every class’s recall, and requires an adequate holdout (otherwise the result is inconclusive and the candidate is not promoted). A REUSE switch is gated on the labelled triggering batch. A passed candidate replaces the champion through an atomic swap that archives the old champion with its reference, keeping it available for later REUSE. Evidence, decision, approval, gate result and lineage are recorded for every batch.`));

add(H2("4.8 Orchestration Layer"));
add(P("AMDA separates *what is decided* from *how the steps are sequenced*. Decisions come from the deterministic engine of Section 4.6; orchestration only moves evidence between steps, records what happened, and asks a language model to explain the result. The platform has three orchestrated paths, described below, and all of them share the same statistical code and the same decision engine."));
add(H3("4.8.1 Operational adaptation loop"));
add(P("The loop that governs deployed models (Fig. 1B) is implemented as four services behind the REST API, invoked in sequence by the user interface. The *monitoring service* scores a batch against the champion’s recorded reference and stores a monitoring run with its drift, severity, missingness and performance evidence. The *decision service* rebuilds the decision state z_t from that stored run, verifies lineage (the run must refer to the current champion and its reference) and the integrity of the model artefacts, calls the engine and stores the decision with a fingerprint of its inputs. The *execution service* runs an approved action as a tracked job with explicit state transitions and idempotent retries. The *champion life-cycle service* applies the promotion gate of Section 4.7 and performs the atomic champion swap in the database. Each service fails closed: missing evidence, a lineage mismatch or an unreadable artefact produces a recorded SKIP or an error, never a guessed value."));
add(H3("4.8.2 LangGraph analysis workflow"));
add(P("For interactive analysis of a data window, the same steps are composed into a LangGraph [25] state graph. A typed state object carries the inputs (reference and current data, labels, incumbent model, baseline metrics) and accumulates the output of every node together with an audit trace. Table 5 lists the nine nodes."));
add(TCAP("**Table 5.** Nodes of the LangGraph analysis workflow, in execution order."));
add(table(["Node", "What it does"], [
  ["1  validate_data", "Rejects an empty window, non-finite values or fewer than 10 rows"],
  ["2  calculate_drift", "Per-feature KS, W₁, JS and PSI; severity s_j and drift score D_t (Eq. " + eq.severity + ")"],
  ["3  evaluate_performance", "Macro-F1 of the incumbent on the labelled window and its degradation (Eq. " + eq.degradation + ")"],
  ["4  evaluate_policy", "Calibrated thresholds, bootstrap evidence and the decision engine of Section 4.6"],
  ["5  execute_action", "Trains a Random Forest candidate on the first 70% of the window when the decision is RETRAIN"],
  ["6  validate_candidate", "Compares candidate and incumbent on the remaining 30% (macro-F1 gain ≥ 0.01)"],
  ["7  generate_xai", "TreeSHAP attributions, permutation importance and error slices for the incumbent"],
  ["8  groq_explanation", "Natural-language summary of the recorded evidence and decision"],
  ["9  audit_persistence", "Closes the audit trace and marks the run complete"],
], [2700, 6660], { leftAll: true }));
add(P("Three conditional edges route the graph, and each is a plain rule on the state rather than a model output: an invalid window goes directly to node 9; a SKIP decision bypasses nodes 5–6; and node 6 runs only if node 5 produced a candidate. This path is intended for explanation and exploration. It executes RETRAIN only, passes no archive of former champions to the engine (so REUSE is never feasible in it), and uses a simpler gain check than the platform’s promotion gate, which is applied in the operational loop."));
add(H3("4.8.3 Staged AutoML pipeline"));
add(P("The initial pipeline of Fig. 1A is implemented as six named stages, each calling one tool in a fixed order and returning a structured log entry: *data quality* (clean_dataset), *feature engineering* (preprocess_features), *data transformation* (transform_and_split), *model training* (train_supervised_model), *explainability* (explain_with_groq) and *governance and persistence* (persist_to_supabase). The order of the stages is fixed in code, and each stage’s log (inputs, outputs and timing) is returned to the user interface.", { align: AlignmentType.LEFT }));
add(H3("4.8.4 Role of the language model"));
add(P("A Groq-hosted language model receives the recorded evidence and decision (drift score and category, top drifting features, degradation, candidate result and XAI summary) and returns a summary for the user. Its output is stored as an explanation only: no code path passes it back into the engine, the routing rules or the gate, and if the model is unavailable a deterministic template produces the summary instead. In the terminology of agent systems, AMDA is therefore a *utility-based decision agent* with a human approval step, not an LLM-driven agent: it observes, decides and acts in a loop, but the decision is a deterministic function of measured evidence, which makes every action reproducible and auditable."));
add(H3("4.8.5 Tracking and persistence"));
add(P("Projects, datasets, model versions, reference states, monitoring runs, decisions, executions and promotions are stored in PostgreSQL (Supabase) under row-level security. Runs, parameters, metrics and model artefacts are tracked in MLflow, and models, preprocessors and uploaded datasets are kept in object storage with SHA-256 integrity checks, so that any decision can be traced to the data, model and evidence it was made from."));

// 5 Experiments
add(H1("5. Experimental Setup"));
add(H2("5.1 Datasets"));
add(P(`**ELEC2.** The Australian New South Wales electricity market dataset [17], obtained from OpenML (data id 151; MD5 8ca97867d960ae029ae3a9ac2c923d34) [22], has 45,312 half-hourly records and a binary label indicating whether the price rose (UP, 19,237 rows) or fell (DOWN, 26,075 rows) relative to a 24-hour moving average. It has no missing values and no duplicate rows. We use seven features: day, period, nswprice, nswdemand, vicprice, vicdemand and transfer. The date attribute is excluded because it is a monotone time index: it would register as drift on every batch and cannot generalise to future periods. The stream is kept in chronological order; the first 1,344 rows (four weeks) train the initial champion, and the remainder forms 130 weekly batches of 336 rows.`));
add(P("**Synthetic scenarios.** To test behaviour against known ground truth we generate seven streams covering the scenarios of the AMDA research protocol (Table 6). Five standard-normal features determine the label through a linear concept y = 1[w·x + ε > 0] with ε ~ N(0, 0.5²) and 5% label noise; concept B flips the sign of the first two weights of concept A. Each stream has an initial training set of 2,000 rows and 40 batches of 500 rows; the data depend on the run seed."));
add(TCAP("**Table 6.** Synthetic drift scenarios (40 batches of 500 rows; change at batch 20 unless stated)."));
add(table(["Scenario", "What changes", "Expected correct behaviour"], [
  ["S1 stable", "Nothing", "SKIP throughout"],
  ["S2 covariate", "Mean of x₁, x₂ shifts by +1; concept unchanged", "Detect the shift; adapt only if performance falls"],
  ["S3 prior", "Positive-class share becomes 0.80", "Adapt only if performance falls"],
  ["S4 concept", "Concept A → B; P(x) unchanged", "Detect harm from labels; adapt quickly"],
  ["S5 recurring", "A (batches 0–12) → B (13–25) → A (26–39)", "Adapt to B, then reuse the model for A"],
  ["S6 transient", "Concept B for batches 20–21 only", "Avoid lasting damage; return to A"],
  ["S7 gradual", "Weights interpolate from A to B over batches 10–30", "Track the change at bounded cost"],
], [1700, 4060, 3600], { leftAll: true }));
add(H2("5.2 Protocol and Variants"));
add(P("Evaluation is prequential (test-then-train) [18]: the deployed model predicts batch t before its labels are used, and that score is recorded; only then are the labels of batch t used to build evidence, decide and execute an action, so the outcome affects batch t + 1 onward. Approval is assumed for every recommendation, so that the evaluation measures the policy rather than an operator. Each variant replays the stream independently with identical data, learner, preprocessing and seed. The variants are:"));
add(BUL("**A0 (AMDA, full):** the decision engine of Section 4.6 with the promotion gate of Section 4.7."));
add(BUL("**A1 (no REUSE):** A0 with the archive of former champions hidden from the engine."));
add(BUL("**A2 (no cost):** A0 with λ = 0."));
add(BUL("**A0 without gate (A0NG):** A0’s decisions, but every candidate is promoted without the gate, to isolate the gate’s effect."));
add(BUL("**Sensitivity variants:** A0 deciding with λ = 0.25 or 1.0, or with the relative costs of UPDATE and REUSE halved or doubled (Section 6.6)."));
add(BUL("**B0 (static):** never adapts.  **B1 (periodic):** retrains every five batches.  **B2 (drift-triggered):** retrains whenever calibrated severity is moderate or high.  **B3 (always update):** updates incrementally on every batch (SGD only). Baselines promote their candidates without a gate, as in their original formulations."));
add(P("Two learners are used: the platform’s default Random Forest, for which UPDATE is infeasible, and an SGD classifier, for which UPDATE is executed with partial_fit. The platform decides UPDATE but does not yet execute it; in these experiments the runner performs it."));
add(H2("5.3 Metrics and Statistical Analysis"));
add(P(`The primary metric is the mean prequential macro-F1 (${eq.preq}) over the T batches of a run, and the cost is the sum of the measured relative costs (Table 4) of the executed actions, counted whether or not the candidate was promoted, so that a cost of 1 equals one retrain of that learner:`));
add(EQ([sup("F", "‾"), " = ", frac("1", "T"), sum("t=1", "T", sub("F1", "t")), ",       C = ", sum("t=1", "T", ["c", rb(sub("a", "t"))])], "metrics"));
add(P("Accuracy is also reported. For a synthetic scenario whose first change occurs at batch t₀, the pre-change level and the recovery time are"));
add(EQ([subsup("F", "pre", "‾"), " = ", frac("1", sub("t", "0")), sum("t<" + "t₀", "", sub("F1", "t")), ",     ", sub("τ", "rec"), " = min", cb(["t − ", sub("t", "0"), " : t ≥ ", sub("t", "0"), ",  ", sub("F1", "t"), " ≥ ", subsup("F", "pre", "‾"), " − 0.05,  ", sub("F1", "t+1"), " ≥ ", subsup("F", "pre", "‾"), " − 0.05"])], "recovery"));
add(P("Runs that never satisfy the condition are censored at the end of the stream. Every configuration is run with the five protocol seeds (42, 123, 456, 789, 1024). For A0 and an alternative V we form the per-seed differences d_i = F̄_i(A0) − F̄_i(V), i = 1, …, n (n = 5), and report their mean with a 95% t-interval:"));
add(EQ([sup("d", "‾"), " ± ", sub("t", "0.975, n−1"), " ", frac(sub("s", "d"), sqrt("n"))], "pairedci"));
add(P("where s_d is the sample standard deviation of the d_i. As a descriptive check we also count the batches on which A0 is better or worse and give a Wilcoxon signed-rank test [24] on per-batch differences in the result files; consecutive batches are not independent, so those p-values are not used for inference."));

add(H2("5.4 Implementation and Reproducibility"));
add(P("The experiment runner (experiments/amda_experiments.py) calls the platform\u2019s own code for drift scores, threshold calibration, bootstrap evidence, the decision engine and the promotion gate, and runs with persistence forced to memory so that no experiment touches the production database. Table 7 lists the software and hardware. The full matrix (8 streams × 2 learners × 11–12 variants × 5 seeds = 920 runs) took 2,797 s on seven worker processes (2,295 s for the Random Forest runs and 502 s for SGD), and the cost measurement (experiments/measure_costs.py) took 119 s. Each run directory stores a manifest with the policy and gate configuration, package versions and seeds; tables and figures are produced from the run files by experiments/analyze_results.py."));
add(TCAP("**Table 7.** Software and hardware. Library versions for the experiments are those recorded in the run manifest."));
add(table(["Component", "Software / setting", "Version"], [
  ["Experiments", "Python", "3.14.7"],
  ["", "NumPy \u00b7 pandas", "2.5.4 \u00b7 3.0.6"],
  ["", "scikit-learn \u00b7 SciPy", "1.9.1 \u00b7 1.18.1"],
  ["Platform", "FastAPI (served by Uvicorn)", "0.144.0 (0.54.0)"],
  ["", "PostgreSQL and object storage (Supabase; supabase-py)", "2.33.0"],
  ["", "MLflow (tracking and model registry)", "3.17.1"],
  ["", "LangGraph (orchestration)", "1.2.16"],
  ["", "SHAP (feature attributions)", "0.54.1"],
  ["", "Groq API, model openai/gpt-oss-120b (langchain-groq)", "1.1.3"],
  ["", "Front end: React with TypeScript", "19 \u00b7 6.0"],
  ["Hardware", "Apple M2, 8 CPU cores, 8 GB RAM; macOS", "27.0.1"],
], [1700, 5460, 2200], { group: 0, leftAll: true }));

// 6 Results
add(H1("6. Results and Discussion"));
add(H2("6.1 Exploratory Data Analysis of ELEC2"));
add(P("The label is moderately imbalanced (42.5% UP). The features most correlated with the label are nswprice (Pearson r = 0.379), nswdemand (0.334) and vicdemand (0.234); day is nearly uncorrelated (−0.048) (Fig. 2). The weekly share of UP labels moves widely over the stream (Fig. 3), so ELEC2 contains prior drift as well as covariate and concept change, and the feature distributions at the end of the stream differ visibly from the training window (Fig. 4)."));
add(figure(path.join(RES, "fig_elec2_correlation.png"), 3.9, "**Fig. 2.** Pearson correlations among the seven ELEC2 features and the binary label (target_up)."));
add(figure(path.join(RES, "fig_elec2_class_share.png"), 5.6, "**Fig. 3.** Weekly share of UP labels in ELEC2; the dashed line is the overall share."));
add(figure(path.join(RES, "fig_elec2_feature_distributions.png"), 6.2, "**Fig. 4.** ELEC2 feature distributions in the four-week training window and the last four weeks of the stream."));

add(H2("6.2 ELEC2"));
add(P(`Tables 8 and 9 give the ELEC2 results. Every adaptive policy improves greatly on the static model (B0, ${n.e_b0} macro-F1 with the Random Forest). With the Random Forest, drift-triggered retraining (B2) reaches ${n.e_b2} at cost ${n.e_b2_cost}, while the full AMDA policy (A0) reaches ${n.e_a0} at cost ${n.e_a0_cost}; the difference A0 − B2 is ${ci(n.c_e_b2)}. A0 and periodic retraining (B1, ${n.e_b1}) are statistically indistinguishable, although B1 is much cheaper (cost ${n.e_b1_cost}).`));
add(P(`The gate ablation explains the gap. With AMDA’s decisions but no gate (A0NG), the Random Forest reaches ${n.e_a0ng}, the best of all Random Forest variants, at a lower cost than A0 (${n.e_a0ng_cost}), because promoted models reduce later degradation. The difference A0 − A0NG is ${ci(n.c_e_ng)}. Across the five seeds A0 attempted ${gateStats.retrain_attempts} retrains on ELEC2 and the gate rejected ${gateStats.rejections}; ${gateStats.guardrail} of these rejections (${gateStats.guardrail_pct}%) were guardrail regressions (a loss in accuracy, macro precision or per-class recall beyond its tolerance, measured on a 68-row holdout) and ${gateStats.uncertainty} were uncertainty rejections. On a fast-moving stream, a model trained on the newest week is usually better on the next week than the incumbent, even when a small holdout cannot demonstrate it.`));
add(P(`With the SGD learner, always updating (B3) is best (${n.e_sgd_b3} at cost ${n.e_sgd_b3_cost}); A0 reaches ${n.e_sgd_a0} at cost ${n.e_sgd_a0_cost}, choosing UPDATE on most batches but promoting few updates through the gate. Without the gate A0 reaches ${n.e_sgd_a0ng}. Fig. 5 shows the accuracy–cost positions of all variants.`));
add(TCAP("**Table 8.** ELEC2 with the Random Forest: prequential results over 130 weekly batches. Macro-F1 is the mean \u00b1 SD over 5 seeds; Retrain, Update and Reuse count executed actions per run; Promoted and Rejected count candidates that passed or failed the gate."));
add(elec2Table("rf"));
add(TCAP("**Table 9.** ELEC2 with the SGD learner (UPDATE executed with partial_fit); columns as in Table 8."));
add(elec2Table("sgd"));
add(figure(path.join(RES, "fig_elec2_rf_f1_vs_cost.png"), 4.4, "**Fig. 5.** ELEC2, Random Forest: mean prequential macro-F1 (± SD over seeds) against total adaptation cost. The SGD counterpart is in the result files."));
add(figure(path.join(RES, "fig_elec2_rf_timeseries.png"), 6.2, "**Fig. 6.** ELEC2, Random Forest, seed 42: macro-F1 per batch (four-batch moving mean) and A0’s actions; filled markers were promoted, open markers rejected by the gate."));

add(H2("6.3 Synthetic Scenarios"));
add(P(`Tables 10 and 11 report macro-F1 and cost for every scenario. Three patterns stand out.`));
add(P(`**Concept drift is invisible to input-drift alarms.** In S4 the input distribution does not change, so B2 never fires and stays at the static model’s ${n.s4_b2}. A0 detects the harm from labels, retrains once, and reaches ${n.s4_a0} at cost ${n.s4_a0_cost}; the difference A0 − B2 is ${ci(n.c_s4_b2)}. Periodic retraining recovers too (${n.s4_b1}) but later and at cost 8.0; A0 − B1 is ${ci(n.c_s4_b1)}. Recovery takes ${n.r_s4_a0} batches for A0 and ${n.r_s4_b1} for B1, while B0 and B2 never recover (Table 13, Fig. 7).`));
add(P(`**Reuse pays off when regimes recur.** In S5, A0 retrains when concept B appears and, when concept A returns, reuses the archived first champion instead of retraining (Fig. 8). It reaches ${n.s5_a0}, against ${n.s5_a1} without REUSE (A0 − A1 ${ci(n.c_s5_a1)}), ${n.s5_b1} for periodic retraining (A0 − B1 ${ci(n.c_s5_b1)}) and ${n.s5_b2} for drift-triggered retraining.`));
add(P(`**No adaptation when none is needed.** On stable, covariate-shift and prior-shift streams (S1–S3), A0 adapts rarely and matches the static model (S1: ${n.s1_a0}, cost 0), while periodic retraining loses accuracy by replacing a good model with one trained on a single smaller batch (S1: ${n.s1_b1}). In S3 A0 attempted a few retrains, all rejected by the gate, and kept the better incumbent; drift-triggered retraining deployed its candidates and ended ${f3(cmp("S3_PRIOR", "rf", "B2").delta_f1_A0_minus_baseline)} macro-F1 below A0.`));
add(P(`AMDA is not best everywhere. Under gradual drift (S7) periodic retraining is slightly better than A0 with the Random Forest (${n.s7_b1} vs ${n.s7_a0}; A0 − B1 ${ci(n.c_s7_b1)}, not significant), and always updating is better with SGD (${n.s7_sgd_b3} vs ${n.s7_sgd_a0}). Under a two-batch transient spike (S6) A0 retrains on the spike and then reuses the old model, ending level with the static model (${n.s6_a0} vs ${n.s6_b0}).`));
add(TCAP("**Table 10.** Synthetic scenarios, Random Forest: mean prequential macro-F1 (total cost in parentheses), 5 seeds."));
add(synthTable("rf"));
add(TCAP("**Table 11.** Synthetic scenarios, SGD learner: mean prequential macro-F1 (total cost in parentheses), 5 seeds."));
add(synthTable("sgd"));
add(figure(path.join(RES, "fig_s4_concept_rf_timeseries.png"), 6.2, "**Fig. 7.** S4 (concept drift at batch 20), Random Forest, seed 42. B0 and B2 coincide: the input-drift alarm never fires."));
add(figure(path.join(RES, "fig_s5_recurring_rf_timeseries.png"), 6.2, "**Fig. 8.** S5 (recurring A → B → A), Random Forest, seed 42. A0 retrains for B and reuses its first champion when A returns."));

add(H2("6.4 Paired Comparisons and Recovery"));
add(P("Table 12 gives the paired differences between A0 and the baselines that adapt (B1, B2 and, for SGD, B3) on every stream, and Table 13 gives recovery times. Positive differences favour A0; the cost column is A0’s cost minus the baseline’s."));
add(TCAP("**Table 12.** Paired differences A0 − baseline over 5 seeds (95% t-interval), cost difference, and number of batches (pooled over seeds) on which A0 was better or worse."));
add(cmpTable());
add(TCAP("**Table 13.** Recovery after the first change point: batches to recover (censored runs in parentheses) and mean macro-F1 after the change."));
add(recTable());

add(H2("6.5 Ablations"));
add(P("Table 14 isolates three components. Removing REUSE (A1) costs accuracy where regimes recur (S5 and S6 with the Random Forest) and has small or no effect elsewhere. Removing the cost term (A2) multiplies the number of retraining attempts on stable and shifted streams, most of which the gate then rejects, at no accuracy gain. Removing the gate (A0NG) is the largest single effect: it helps on ELEC2, is neutral on gradual drift, and hurts under prior shift (S3), where the gate blocks retrains that would have lowered accuracy."));
add(TCAP("**Table 14.** Ablations: A0 minus the ablated variant (positive favours A0)."));
add(ablationTable());
add(figure(path.join(RES, "fig_actions_rf.png"), 5.6, "**Fig. 9.** Share of batches on which A0 chose each action (Random Forest, mean over seeds)."));
add(H2("6.6 Sensitivity to the Cost Assumptions"));
add(P(`Table 15 repeats A0 deciding with λ = 0.25 and 1.0 and with the relative costs of UPDATE and REUSE halved and doubled (RETRAIN is the cost unit, so scaling every cost would only repeat the λ runs); costs are always reported with the measured values. For the Random Forest the decisions are stable: halving or doubling the relative costs leaves ${(100 * Number(sens.find((x) => x.variant === "A0_RC2" && x.model === "rf").agree_mean)).toFixed(1)}% of the batch decisions unchanged, and the ranking of A0 against the adaptive baselines changes in ${sens.filter((x) => x.model === "rf").reduce((a, x) => a + Number(x.ranking_flips), 0)} of ${sens.filter((x) => x.model === "rf").reduce((a, x) => a + Number(x.ranking_comparisons), 0)} comparisons. The SGD learner is more sensitive, because its measured UPDATE and REUSE costs are already close to a retrain: doubling them makes UPDATE (1.52) more expensive than RETRAIN, ${(100 - 100 * Number(sens.find((x) => x.variant === "A0_RC2" && x.model === "sgd").agree_mean)).toFixed(1)}% of its decisions change, and the ranking changes in ${sens.filter((x) => x.model === "sgd").reduce((a, x) => a + Number(x.ranking_flips), 0)} of ${sens.filter((x) => x.model === "sgd").reduce((a, x) => a + Number(x.ranking_comparisons), 0)} comparisons, mostly where the original differences were small. The conclusions on concept drift, recurring drift and stable streams do not depend on the exact cost values.`));
add(TCAP("**Table 15.** Sensitivity of A0 to the cost assumptions: change against A0 with measured costs on the same stream, learner and seed (means over all streams and seeds; Same action = share of batches with an identical decision, worst run in brackets; Ranking flips = comparisons with B1, B2 or B3 whose winner changes)."));
add(sensitivityTable());

// 7 Discussion
add(H1("7. Discussion"));
add(H2("7.1 Interpretation of Results"));
add(P("The results support the central design choice of AMDA, deciding from measured harm rather than from drift magnitude. Where drift and harm diverge, as in pure concept drift, prior shift and benign covariate shift, AMDA behaves correctly and the drift-triggered baseline does not. Where regimes recur, compatibility-gated REUSE turns a stored model into an almost free recovery. The cost term matters in practice: without it the engine proposes many retrains whose candidates the gate then rejects."));
add(P(`Measuring the costs changed the economics for learners that train in milliseconds. For SGD, UPDATE (0.76) and REUSE (0.90) cost almost as much as a retrain, so AMDA adapts less often than under the earlier assumed costs: under gradual drift it reaches ${f3(S("S7_GRADUAL", "A0", "sgd").macro_f1_mean)} against ${f3(S("S7_GRADUAL", "B3", "sgd").macro_f1_mean)} for always updating, at ${f1(S("S7_GRADUAL", "A0", "sgd").cost_mean)} instead of ${f1(S("S7_GRADUAL", "B3", "sgd").cost_mean)} retrain equivalents. For the ensembles, where reusing a stored model costs a fraction of a retrain, REUSE remains clearly preferred when a regime returns.`));
add(P("The results also show a cost of conservatism. The promotion gate protects against promoting a worse model, which is its purpose in a governed deployment, but on ELEC2, where each week brings a new regime and the newest data is the best predictor, the gate’s guardrails on a 68-row holdout reject candidates that would have helped. The decision policy alone (A0NG) is the best Random Forest policy on ELEC2. The appropriate gate is therefore a property of the stream, not a constant: larger holdouts, guardrail tolerances calibrated to the holdout size, or a gate that compares on the next batch would all reduce false rejections."));
add(H2("7.2 Comparison with Existing Studies"));
add(P("Published studies use different datasets, learners, batch definitions and metrics, so their reported numbers are not directly comparable with ours. Table 16 therefore compares the policies that those studies represent, evaluated here under one protocol."));
add(TCAP("**Table 16.** Policy families from related work, as evaluated in this study."));
add(table(["Policy family (studies)", "Implemented here as", "Observed behaviour in this study"], [
  ["Periodic retraining [8], [9]", "B1, every 5 batches", "Cheapest adaptive policy on ELEC2 with the Random Forest; loses accuracy and wastes cost on stable streams; slower than A0 on concept drift."],
  ["Drift- or severity-triggered retraining [1], [2], [9]", "B2, calibrated severity ≥ moderate", "Highest macro-F1 among the baselines on ELEC2 with the Random Forest; blind to pure concept drift; deploys harmful retrains under prior shift."],
  ["Incremental update [10], [11]", "B3, partial_fit every batch", `Best on ELEC2 and gradual drift with SGD, at higher cost than A0 (ELEC2: ${n.e_sgd_b3_cost} vs ${n.e_sgd_a0_cost}).`],
  ["Similarity-based reuse [6], [7]", "REUSE inside A0 (removed in A1)", "Faster, cheaper recovery when regimes recur; neutral otherwise."],
  ["Cost-aware retraining [3]", "Cost term in A0 (removed in A2)", "Prevents futile retraining attempts at no accuracy cost."],
], [2700, 2300, 4360], { leftAll: true, size: 17 }));
add(H2("7.3 Limitations and Threats to Validity"));
add(BUL("**One real dataset.** ELEC2 is a standard benchmark but a single stream; conclusions about real data need confirmation on further datasets."));
add(BUL("**Absolute performance.** Models are retrained on a single batch with fixed hyperparameters, so absolute macro-F1 on ELEC2 is below that of dedicated stream learners. The study compares maintenance policies under one learner, not learners."));
add(BUL("**Seeds.** Five seeds give wide intervals for small effects, and on ELEC2 the seed changes only model randomness and the holdout split, not the stream."));
add(BUL("**Immediate labels and automatic approval.** Labels arrive with every batch and every recommendation is approved; label delay and human decisions are not modelled."));
add(BUL("**UPDATE execution.** UPDATE was executed by the experiment runner; the platform decides UPDATE but does not yet execute it."));
add(BUL("**Costs.** Costs are measured on one machine at the experiment batch sizes; the pre-registered scaling check failed and was explained afterwards by a fixed overhead, and the SGD results depend more on the cost values than the Random Forest results (Section 6.6)."));
add(BUL("**Benefit estimates.** The benefit of RETRAIN assumes the retrained model recovers the whole measured loss, which favours RETRAIN over REUSE when their costs are close."));
add(BUL("**Unmodelled factors.** Staleness, operational risk and adaptation history are not part of the utility."));
add(BUL("**Tuning.** Cross-validated tuning is part of the platform initial training; the experiments use default hyperparameters so that all policies share one learner."));

// 8 Conclusion
add(H1("8. Conclusion"));
add(P(`AMDA makes model maintenance an explicit, evidence-based decision among SKIP, REUSE, UPDATE and RETRAIN, with benefit taken only from measured performance under a confidence bound and every model change passing a statistical gate. In a prequential evaluation with 920 runs, it recovered from concept and recurring drift within one to two batches, where drift-triggered retraining never recovered or recovered much later, and it avoided needless adaptation on stable and benignly shifted streams at a fraction of the cost of periodic retraining. On the real ELEC2 stream, the full system was outperformed by drift-triggered retraining because its promotion gate rejected useful candidates on small holdouts; without the gate, AMDA’s decisions gave the best Random Forest result (${n.e_a0ng}). Calibrating the gate to the stream is therefore as important as the decision rule.`));

// 9 Summary and future scope
add(H1("9. Summary and Future Scope"));
add(H2("9.1 Summary"));
add(P("We designed and implemented a governed adaptation layer for deployed classifiers, defined its evidence and decision rule precisely, and evaluated it against standard policies with an open runner that calls the platform’s own code. Its strengths are correct behaviour when drift and harm diverge, cheap recovery of recurring regimes, and low adaptation cost; its weakness is a promotion gate that is too strict for small holdouts on fast-changing streams."));
add(H2("9.2 Future Scope"));
add(BUL("Gate calibration: guardrail tolerances and holdout sizes derived from the holdout’s sampling error, and comparison on subsequent batches."));
add(BUL("Further real-world streams, other learners and regression tasks, and more seeds."));
add(BUL("Delayed and partial labels, with confidence-aware decisions under label scarcity."));
add(BUL("Platform execution of UPDATE for update-capable estimators."));
add(BUL("Costs recalibrated per project from the recorded execution times of past actions, and staleness in the utility."));
add(BUL("A benefit estimate for RETRAIN that predicts the recoverable share of the loss, and an evaluation of decisions taken by human approvers."));

// Declarations (the items most journals require; bracketed text is for the author to complete)
add(H1("Declarations"));
const DECL = (label, text) => { afterBlock = true; add(P(`**${label}.** ${text}`)); };
DECL("Funding", "[State funding sources, or “The author received no specific funding for this work.”]");
DECL("Competing interests", "[State any competing interests, or “The author declares no competing interests.”]");
DECL("Data availability", "ELEC2 is available from OpenML (data id 151). The raw per-batch results (runs.jsonl), configuration manifests and analysis tables are in the project repository.");
DECL("Code availability", "The platform, the experiment runner (experiments/amda_experiments.py) and the analysis script (experiments/analyze_results.py) are available at https://github.com/HimanshiSingla-Sigma/Adaptive-Model-Drift-Aware-Research.");
DECL("Author contributions", "[Describe each author’s contribution.]");

// References
add(H1("References"));
const refs = [
  "E. K. Katalay, D. O. Dimandja, and J. F. Masakuna, “A multi-criteria automated MLOps pipeline for cost-effective cloud-based classifier retraining in response to data distribution shifts,” arXiv preprint arXiv:2512.11541, 2025.",
  "K. Shakhovska and P. Pukach, “Severity-aware drift adaptation for cost-efficient model maintenance,” AI, vol. 6, no. 11, p. 279, 2025.",
  "A. Mahadevan and M. Mathioudakis, “Cost-effective retraining of machine learning models,” arXiv preprint arXiv:2310.04216, 2023.",
  "J. Komorniczak and P. Ksieniewicz, “Unsupervised concept drift detection based on parallel activations of neural network,” in Int. Workshop Discovering Drift Phenomena in Evolving Landscapes. Cham, Switzerland: Springer Nature, 2024.",
  "W. Yang et al., “Diagnosing concept drift with visual analytics,” in Proc. IEEE Conf. Visual Analytics Science and Technology (VAST), 2020.",
  "N. Gunasekara et al., “Recurrent concept drifts on data streams,” in Proc. Int. Joint Conf. Artificial Intelligence (IJCAI), 2024.",
  "F. Majidi et al., “An efficient model maintenance approach for MLOps,” Empirical Software Engineering, vol. 31, no. 1, p. 21, 2026.",
  "H. Kanda, H. Okamura, and T. Dohi, “A note on optimal retraining strategy for ML systems,” in Proc. 10th Int. Conf. Dependable Systems and Their Applications (DSA). IEEE, 2023.",
  "S. Dasari, “When to retrain: An empirical study of retraining policies for streaming ML under concept drift, budget, and latency constraints,” arXiv preprint arXiv:2608.19488, 2026.",
  "O. Ayoub et al., “Liquid neural network-based adaptive learning vs. incremental learning for link load prediction amid concept drift due to network failures,” arXiv preprint arXiv:2404.05304, 2024.",
  "J. Poray et al., “Updating machine learning models in real-world applications: Finding best deployment settings,” in Proc. Int. Conf. Artificial Intelligence, Computer, Data Sciences and Applications (ACDSA). IEEE, 2025.",
  "J. Gama, I. Žliobaitė, A. Bifet, M. Pechenizkiy, and A. Bouchachia, “A survey on concept drift adaptation,” ACM Computing Surveys, vol. 46, no. 4, art. 44, 2014.",
  "J. Lu, A. Liu, F. Dong, F. Gu, J. Gama, and G. Zhang, “Learning under concept drift: A review,” IEEE Trans. Knowledge and Data Engineering, vol. 31, no. 12, pp. 2346–2363, 2019.",
  "G. I. Webb, R. Hyde, H. Cao, H. L. Nguyen, and F. Petitjean, “Characterizing concept drift,” Data Mining and Knowledge Discovery, vol. 30, no. 4, pp. 964–994, 2016.",
  "D. Sculley et al., “Hidden technical debt in machine learning systems,” in Advances in Neural Information Processing Systems 28, 2015.",
  "D. Kreuzberger, N. Kühl, and S. Hirschl, “Machine learning operations (MLOps): Overview, definition, and architecture,” IEEE Access, vol. 11, pp. 31866–31879, 2023.",
  "M. Harries, “SPLICE-2 comparative evaluation: Electricity pricing,” Tech. Rep. UNSW-CSE-TR-9905, University of New South Wales, 1999.",
  "J. Gama, R. Sebastião, and P. P. Rodrigues, “On evaluating stream learning algorithms,” Machine Learning, vol. 90, no. 3, pp. 317–346, 2013.",
  "B. Efron and R. J. Tibshirani, An Introduction to the Bootstrap. New York, NY, USA: Chapman & Hall, 1993.",
  "L. Breiman, “Random forests,” Machine Learning, vol. 45, no. 1, pp. 5–32, 2001.",
  "J. Lin, “Divergence measures based on the Shannon entropy,” IEEE Trans. Information Theory, vol. 37, no. 1, pp. 145–151, 1991.",
  "J. Vanschoren, J. N. van Rijn, B. Bischl, and L. Torgo, “OpenML: Networked science in machine learning,” SIGKDD Explorations, vol. 15, no. 2, pp. 49–60, 2014.",
  "F. Pedregosa et al., “Scikit-learn: Machine learning in Python,” Journal of Machine Learning Research, vol. 12, pp. 2825–2830, 2011.",
  "F. Wilcoxon, “Individual comparisons by ranking methods,” Biometrics Bulletin, vol. 1, no. 6, pp. 80–83, 1945.",
  "LangChain, “LangGraph: Building stateful, multi-actor applications with LLMs as graphs,” software library, https://github.com/langchain-ai/langgraph, 2024.",
];
refs.forEach((r, i) => body.push(new Paragraph({ children: [T(`[${i + 1}]\t`, { size: 19 }), ...runs(r, { size: 19 })],
  tabStops: [{ type: TabStopType.LEFT, position: 480 }], indent: { left: 480, hanging: 480 }, alignment: AlignmentType.LEFT,
  spacing: { after: 70, line: 240 } })));

// ---------------------------------------------------------------- document
const doc = new Document({
  creator: "Himanshi Singla",
  title: "AMDA: Adaptive Model Drift-Aware Autonomous MLOps",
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
        children: [T("H. Singla, E. Gogia · AMDA: evidence-based model adaptation under drift", { size: 17, italics: true, color: "404040" })] })] }),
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
