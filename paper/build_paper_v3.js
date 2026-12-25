// Builds paper/AMDA_Research_Paper_v3.docx from the experiment results (experiments/results: paper_v2, benefit_gate_v1, real_streams_v1)
// and the figures. Tables are generated from the CSVs, so their numbers cannot drift from the runs.
// Run: NODE_PATH=<dir with docx-js>/node_modules node paper/build_paper_v3.js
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
const OUT = path.join(ROOT, "paper/AMDA_Research_Paper_v3.docx");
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
    ["ELEC2 [17]", "45,312", "7", "2", "1,344", "130 × 336"], ["Weather [35]", "18,159", "8", "2", "1,460", "45 × 365"],
    ["Airlines [22]", "539,383", "7", "2", "5,000", "133 × 4,000"], ["INSECTS abrupt [34]", "52,848", "33", "6", "2,000", "101 × 500"],
    ["INSECTS gradual [34]", "24,150", "33", "6", "2,000", "44 × 500"], ["INSECTS recurring [34]", "79,986", "33", "6", "2,000", "155 × 500"],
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
add(new Paragraph({ children: [T("AMDA: Adaptive Model Drift-Aware MLOps for Evidence-Based Machine Learning Model Adaptation", { bold: true, size: 34 })],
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
ABSTRACT(`Deployed machine-learning models lose performance when the data they work with changes. Most maintenance systems only ask one question, whether to retrain, and they usually answer it using just one drift alarm. We introduce AMDA, an MLOps platform that chooses among four actions in a rule-based way: SKIP, REUSE of a former champion, incremental UPDATE or full RETRAIN. The expected benefit of an action comes only from label-based performance, enters a cost-penalised utility through its 95% bootstrap lower bound, and is scaled by the share of the predicted benefit that earlier runs of the same action achieved. Action costs are measured as CPU time relative to a retrain. Every new model must pass a statistical gate and human approval before promotion; a language model can explain a decision but cannot change it. We first study an initial policy on the ELEC2 stream and seven synthetic drift scenarios (920 runs). Under concept drift it recovers in one to two batches and beats drift-triggered retraining by 0.228 macro-F1, but on ELEC2 its promotion gate rejects useful candidates. We then revise the benefit estimate and the gate on development data and compare the frozen revised policy with 14 alternatives on six real streams and the synthetic scenarios (1,690 runs), under rules fixed in advance. By a score that combines macro-F1 and cost, the revised policy is better than its initial version, ADWIN-, DDM- and Page–Hinkley-triggered retraining and a static model with both learners. It is not better than retraining whenever a significant loss is measured, without a gate, and Adaptive Random Forest reaches a higher macro-F1 on at least five of the six streams. On the six-class streams ${pct(g.few, g.all)}% of the candidates were stopped only because the holdout had too few rows of some class, although ${pct(g.helped, g.scored)}% of those would have done better on the next batch. We report these limits together with the gains, and conclude that the design of the promotion gate matters as much as the decision rule.`);
KEYWORDS("concept drift · MLOps · model maintenance · model reuse · adaptive learning · bootstrap · candidate validation · data streams");

// 1 Introduction
add(H1("1. Introduction"));
add(P("When a model works well at launch, it is later tested in a world that keeps changing. Customer habits, prices, sensor settings and seasonal patterns alter the joint distribution of inputs and labels. This change is called concept drift [12]–[14]. In production the result is a practical problem: an organisation must decide, many times and with a limited budget, what to do with the deployed model. Engineering teams now mostly use monitoring and automated retraining pipelines [15], [16], but the decision is often cut down to a single trigger: retrain on a set schedule, or retrain when a drift detector signals."));
add(P("That simple approach loses detail in two ways. First, distribution drift is not always harmful. A covariate shift that keeps P(y|x) the same may cost nothing, while a pure concept change can keep the input distribution the same and escape detection by an input-drift alarm [14]. Second, retraining is only one possible action. If an old pattern returns, a model that was deployed before may already be the best model [6], [7]. A learner that can be updated can be refreshed gradually at a fraction of the cost of full retraining [9], [11]. Many times the right choice is to do nothing and write down why [3], [8]."));
add(P("AMDA (Adaptive Model Drift-Aware MLOps) treats model maintenance as a decision that uses evidence. It offers four actions: RETRAIN, UPDATE, REUSE and SKIP. A deterministic engine takes measured numbers as input and gives a decision that can be audited. The system is built as a working platform that uses FastAPI for the back end, React for the front end, Supabase for data storage and MLflow for tracking. In this system drift monitoring, decisions, human approval, candidate validation and promotion are all clearly logged steps. This paper explains the method and shows a controlled test of the decision policy. Its contributions are:"));
add(NUM("A **four-action adaptation policy** that takes benefit only from label-based evidence. It enters this benefit into a cost-penalised utility through a one-sided 95% bootstrap lower bound. If there is no evidence, or the evidence cannot be resampled, the policy fails closed. The cost of each action is measured per estimator as relative CPU time with a validated method, and the cost weight is derived instead of chosen (Section 4.6)."));
add(NUM("A **calibrated drift-severity score** that mixes Kolmogorov–Smirnov, normalised Wasserstein-1 and Jensen–Shannon distances for each feature. The thresholds are set at the 95th and 99th percentiles of a no-drift reference for the actual data sizes (Section 4.5)."));
add(NUM("**Compatibility-gated REUSE** of former champion models. A model can be reused only if the current data batch is inside the calibrated no-drift distance of that model’s own training data and its measured paired gain is positive. A **multi-metric promotion gate** with guardrails for each class also applies (Sections 4.5–4.7)."));
add(NUM("A **recovery-aware benefit estimate**: the platform measures what each executed adaptation achieved on the next batch and scales the benefit the same action may claim later (Section 4.8)."));
add(NUM("A **prequential evaluation in two studies**: an ablation study on ELEC2 and seven synthetic scenarios, and a comparison with drift detectors, simple retraining rules and online learners on six real streams, with rules fixed before the runs and all wins and losses reported (Sections 5–6). The experiment runners call the platform’s own decision code."));
add(P("Section 2 reviews related work. Section 3 states the problem. Section 4 describes the platform and the decision method. Section 5 presents the experimental design and Section 6 shows the results. Section 7 discusses the findings and their limits, and Sections 8 and 9 conclude."));

// 2 Literature
add(H1("2. Literature Survey"));
add(P("Surveys of concept drift distinguish virtual drift (a change in P(x)) from real drift (a change in P(y|x)), and also list sudden, gradual, incremental and recurring patterns [12]–[14]. Adaptation methods vary from blind periodic retraining to detector-triggered retraining and ensembles. MLOps research places these methods in a production life cycle that contains monitoring, versioning and governed deployment [15], [16]. Table 1 shows the studies most similar to AMDA and the gap each study leaves."));
add(TCAP("**Table 1.** Closely related studies, their contribution and the gap addressed by AMDA."));
const lit = [
  ["Katalay, Dimandja & Masakuna [1], 2025", "Multi-criteria statistical triggers for cost-effective automated classifier retraining in cloud MLOps.", "Retraining is the only response; no reuse, update or explicit no-action decision.", "Four actions chosen by a cost-penalised utility over measured benefit."],
  ["Shakhovska & Pukach [2], 2025", "Severity-aware adaptation using KS, Wasserstein and JS with severity-dependent responses.", "Severity is used as the decision signal; drift is not checked against measured harm.", "Severity is calibrated and reported, but benefit comes only from label-based performance."],
  ["Mahadevan & Mathioudakis (CARA) [3], 2023", "Cost-aware retraining weighing staleness against retraining cost.", "Retrain-or-not decision.", "Cost enters every action’s utility; REUSE and UPDATE are cheaper alternatives."],
  ["Komorniczak & Ksieniewicz (PADD) [4], 2025", "Unsupervised drift detection from neural activations.", "Detection alone does not decide an action; label-free drift cannot show harm.", "Unlabelled drift is recorded and the decision fails closed to SKIP until labels confirm harm."],
  ["Yang et al. (DriftVis) [5], 2020", "Visual analytics for diagnosing drift and its link to accuracy.", "Diagnosis, not an automated policy.", "Structured evidence feeds an automated, auditable decision and a gated promotion."],
  ["Gunasekara et al. [6], 2024", "Survey of recurrent concept drift on data streams.", "Motivates reuse of past knowledge without a deployable compatibility mechanism.", "REUSE requires regime compatibility and a positive paired gain."],
  ["Majidi et al. (SimReuse) [7], 2026", "Similarity-based reuse of past models for recurring distributions.", "Reuse is the focus; other actions are not jointly decided.", "Reuse competes with SKIP, UPDATE and RETRAIN in one utility."],
  ["Kanda, Okamura & Dohi [8], 2023", "Probabilistic comparison of periodic and detector-based retraining.", "Retraining schedules only.", "Periodic and drift-triggered retraining are evaluated as baselines."],
  ["Dasari [9], 2026", "Empirical study of retraining policies under drift, budget and latency.", "No historical reuse; no gated promotion.", "Adds compatibility-gated REUSE and a promotion gate."],
  ["Ayoub et al. [10], 2024", "Liquid neural networks versus incremental learning under drift.", "Compares learners rather than maintenance actions.", "UPDATE is feasible only for update-capable estimators."],
  ["Poray et al. [11], 2025", "Update frequency and data volume for model updates in virtual metrology.", "Evaluates update settings, not action choice.", "UPDATE is one candidate action, chosen only when its utility is highest."],
];
add(table(["Study, year", "Contribution", "Gap", "What AMDA addresses"], lit, [2000, 2560, 2400, 2400], { size: 17, leftAll: true }));
add(P("Two further families are the usual reference points in data-stream research. *Error-rate detectors* watch the errors of the deployed model and signal when they rise: the Page–Hinkley test [29], DDM [27], EDDM [28] and ADWIN [26], which keeps a window of variable length and drops its old part when the two parts differ. *Online learners* adapt inside the model itself: the Hoeffding Adaptive Tree [32], Leveraging Bagging [31] and Adaptive Random Forest [30], which replaces individual trees when their own detector signals. Section 6.8 compares AMDA with both families."));
add(P("Across these studies three gaps appear again: drift size is used as a stand-in for how much benefit an action brings; the action set is mostly just retrain or not; and the move from a trained model to a live model rarely has an explicit, statistically protected check. AMDA fixes all three, treating drift as an input to the decision, not as the decision itself."));

// 3 Problem
add(H1("3. Problem Formulation"));
add(P("Data comes as a sequence of batches B_t = (X_t, y_t), t = 1, …, T, where X_t has n_t rows of d features and y_t has their labels in {1, …, K}, which are only known after the batch has been predicted. At the beginning of batch t the current best model, the *champion*, is a classifier f_t with its training (reference) sample R_t and its holdout macro-F1 F̂_t. The *archive* 𝒜_t has every former champion k with (f_k, R_k, F̂_k). When the labels of batch t are available, a policy π takes the evidence z_t and chooses one action:"));
add(EQ(["a", sub("", "t"), " = π", rb(sub("z", "t")), " ∈ 𝔸 = ", cb("SKIP, REUSE, UPDATE, RETRAIN")], "action"));
add(P("A non-SKIP action creates a candidate model; if the candidate is promoted it becomes f_{t+1}, otherwise f_{t+1} stays as f_t. Each action has a cost c(a) ≥ 0 with c(SKIP) = 0. Performance is measured prequentially, on each batch before its labels are used [18]:"));
add(EQ([sub("F1", "t"), " = MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "preq"));
add(P("An ideal policy would maximise the long-run trade-off"));
add(EQ(["J", rb("π"), " = ", frac("1", "T"), sum("t=1", "T", ["[", sub("F1", "t"), " − η c", rb(sub("a", "t")), "]"])], "objective"));
add(P(`for some rate η > 0 that balances accuracy and cost. Future batches are unknown, so AMDA uses a short-sighted, confidence-bounded version of (${eq.objective}) at each batch (Section 4.6), using only data that has already arrived. Sections 6.2 to 6.6 show both parts of (${eq.objective}) separately; Sections 6.7 and 6.8 also report J with η = λτ = 0.05, the exchange rate that the decision engine itself uses. Table 2 explains the notation.`));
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
add(P("AMDA works in two phases, as shown in Fig. 1. The first phase begins when a user sets up a project, uploads data and chooses a target. The platform then cleans the data and creates a profile of it. It splits the data into training and holdout sets, applies preprocessing that is safe from data leakage on the training set only, and then trains a model. The model is registered as the champion only if it performs better than chance, as confirmed by a bootstrap test."));
add(P("Once registered, the champion model, its preprocessing method, its training reference and its holdout performance metrics are all stored together. This ensures that every future comparison has a fixed point of reference."));
add(P("In the second phase, the adaptation loop, each incoming monitoring batch is evaluated by the current champion model. The result is transformed into evidence: per-feature drift, the calibrated severity of that drift, changes in missingness, label-based performance degradation (with its bootstrap distribution) and the performance of each former champion on the same batch."));
add(P("A deterministic engine takes this evidence and produces a single action. A human reviewer sees the recommendation in a decision center and can approve or reject any action that is not a SKIP. If approved, the action is executed. The new candidate model is only promoted if it passes a multi-metric gate, and the champion swap happens as a single atomic step."));
add(P("Every move is recorded in an audit log. A large language model (Groq) can generate a natural-language explanation of a recorded decision, but no code path allows the model to choose or modify an action."));
add(H2("4.2 Complete AMDA Workflow"));
add(figure(path.join(FIG, "fig1_amda_workflow.png"), 6.2, "**Fig. 1.** End-to-end workflow of AMDA as implemented. A: initial pipeline that produces the first champion. B: per-batch adaptation loop. Benefit enters the utility only through measured, label-based performance; the language model explains but cannot decide."));

add(H2("4.3 Data Preparation in the Initial Pipeline"));
add(H3("4.3.1 Data ingestion"));
add(P("Datasets are uploaded as CSV files or selected from bundled samples. Each file is given a content hash and saved in object storage (Supabase Storage) with a local cache. This setup lets us trace any model back to the exact file it used for training."));
add(H3("4.3.2 Data cleaning and quality validation"));
add(P("During cleaning we delete rows that are exact duplicates or completely empty. We also create a profile for every column, noting its type, how many values are missing and its cardinality. While monitoring, we calculate the change in each feature’s missing share compared to the reference. If this change is 0.40 or higher, a data-quality gate forces the process to SKIP, because learning from corrupted data is unsafe."));
add(H3("4.3.3 Missing values, encoding and scaling"));
add(P("For numeric features we fill missing values with the median from the training data and then standardise them to have zero mean and unit variance. For categorical features we fill missing values with the most frequent category from the training data, encode them ordinally with an explicit code for any unseen categories, and apply min-max scaling. The target variable is label-encoded. We store the class order with the model, because two models can only be compared if they encode classes in the same way. Each transformation is fitted on the training partition only and then applied unchanged to the validation, test and monitoring data."));
add(H3("4.3.4 Data splitting"));
add(P("We split the dataset into training, validation and test sets with proportions of 70%, 10% and 20% respectively. The split is stratified by class when every class has at least two rows, and we use a fixed seed to ensure reproducibility."));

add(H2("4.4 Model Training"));
add(P("The platform trains one model per request from a fixed menu of scikit-learn estimators [23]. The default model is a Random Forest [20]; Gradient Boosting, Logistic Regression and a Decision Tree are also available. An SGD classifier is used when incremental updates are required. Hyperparameters are chosen by a grid search that uses stratified k-fold cross-validation (k = 5 by default) on the training partition only, and the evaluation metric is macro-F1 (see Table 3). In each fold the preprocessing is refitted on that fold’s training rows, so no statistic from the held-out fold is used for imputation, scaling or encoding, and the validation and test partitions are never used for selection. Every grid contains the default setting, and the cross-validated score for the default setting is shown next to the chosen setting. The chosen hyperparameters are saved with the model version and reused by every later RETRAIN, so tuning is performed only once per project and adaptation remains fast. The experiments in Section 5 use the default values, so that all policies are compared with the same learner."));
add(P("The first model of a project becomes champion only if it beats chance (gate bootstrap_chance_v1): the lower bound of a 95% percentile bootstrap interval of the model’s holdout macro-F1 minus the expected macro-F1 of guessing each class with its training frequency must be positive:"));
add(EQ([sub("Q", "0.025"), rb(cb([subsup("MacroF1", "b", "*"), rb("f"), " − ", sub("MacroF1", "chance")])), " > 0,     ", sub("MacroF1", "chance"), " = ", frac("1", "K"), sum("k=1", "K", frac(["2 ", sub("p", "k"), " ", sub("q", "k")], [sub("p", "k"), " + ", sub("q", "k")]))], "firstgate"));
add(P("where p_k and q_k are the holdout and training frequencies of class k. An earlier version compared the model with a predictor that always guessed the majority class. Because that predictor scores far below chance on macro-F1, it allowed models trained on pure noise: in 40 noise datasets, 65% (default hyperparameters) and 68% (tuned) passed, compared with 0% and 2.5% with the chance baseline (experiments/gate_noise_check.py). Clearly learnable data still passed in 95–100% of cases."));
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
add(P("where Q_p is the empirical p-quantile over m = 1, …, M. The severity category is low if D_t < θ₁, moderate if θ₁ ≤ D_t < θ₂ and high if D_t ≥ θ₂. Because D_t is a mean over features while the null is computed for a single feature, the calibration is conservative: averaging reduces the variance of the score under no drift. The KS component is distribution-free under the null; for W and JS the standard normal null is an approximation. Severity describes the distribution only; it never stands in for benefit."));

add(H3("4.5.3 Performance degradation and its uncertainty"));
add(P("With labels, the champion’s performance on the batch is its macro-F1 over the K classes,"));
add(EQ(["MacroF1", rb("y, ŷ"), " = ", frac("1", "K"), sum("k=1", "K", frac(["2", sub("TP", "k")], ["2", sub("TP", "k"), " + ", sub("FP", "k"), " + ", sub("FN", "k")]))], "macrof1"));
add(P("and its degradation is the absolute loss relative to its own holdout baseline:"));
add(EQ([sub("Δ", "t"), " = ", sub("F̂", "t"), " − MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "degradation"));
add(P("Its uncertainty is estimated with the nonparametric bootstrap [19]. Let I_b, b = 1, …, B (B = 1000, seed 42), be index vectors of length n_t drawn uniformly with replacement from {1, …, n_t}. The replicates and the one-sided lower confidence bound at level 1 − α (α = 0.05) are"));
add(EQ([subsup("Δ", "b", "*"), " = ", sub("F̂", "t"), " − MacroF1", rb([sub("y", ["t,", sub("I", "b")]), ", ", sub("ŷ", ["t,", sub("I", "b")])]), ",     ", sub("LB", "1−α"), rb(sub("Δ", "t")), " = ", sub("Q", "α"), rb(cb(subsup("Δ", "b", "*")))], "bootstrap"));
add(P("The replicate distribution is stored as its 101 percentiles, and Q_α is read from them by linear interpolation. Without labels, Δ_t is marked unavailable and no benefit can be claimed."));

add(H3("4.5.4 Historical model compatibility"));
add(P(`Every former champion k ∈ 𝒜_t is archived with its own training reference R_k. Its regime distance to the current batch is the drift score (${eq.severity}) computed against R_k, and its gain is measured on the labelled batch rows:`));
add(EQ([sub("D", "t,k"), " = ", frac("1", "d"), sum("j=1", "d", [sub("s", "j"), rb([sub("R", "k"), ", ", sub("X", "t")])]), ",     ", sub("G", "t,k"), " = MacroF1", rb([sub("y", "t"), ", ", sub("f", "k"), rb(sub("X", "t"))]), " − MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "regime"));
add(P("The gain is resampled with a paired bootstrap, applying the same index vectors I_b to both models, so that LB_{0.95}(G_{t,k}) reflects the uncertainty of the difference rather than of each score separately. The set of eligible former champions is"));
add(EQ([sub("ℰ", "t"), " = ", cb(["k ∈ ", sub("𝒜", "t"), " : schema", rb("k"), " = schema", rb("t"), ",  ", sub("D", "t,k"), " < ", sub("θ", "1"), rb(["|", sub("R", "k"), "|, ", sub("n", "t")]), ",  ", sub("G", "t,k"), " ≥ 0.01"])], "eligible"));
add(P("where schema equality covers the feature list and the class encoding, and every model in ℰ_t must also load and produce predictions."));

add(H2("4.6 AMDA Decision Layer"));
add(P("The engine works as a pure function of the evidence z_t = (D_t, σ_t, Δ^{miss}_t, Δ_t, {Δ^{∗}_b}, {D_{t,k}, G_{t,k}}, n_t^{lab}, K_t): the same evidence always leads to the same action. The engine first checks safety gates, then checks feasibility rules, then calculates a utility and finally applies a deterministic tie-break."));
add(H3("4.6.1 Safety gates and feasibility"));
add(P("If Δ^{miss}_t is greater than or equal to 0.40, the action becomes SKIP (a data-quality block). Otherwise the feasible set is"));
add(EQ([sub("ℱ", "t"), " = ", cb("SKIP"), " ∪ ", cb(["RETRAIN : ", subsup("n", "t", "lab"), " ≥ 50, ", sub("K", "t"), " ≥ 2"]), " ∪ ", cb(["UPDATE : ", sub("f", "t"), " ∈ 𝒰, ", subsup("n", "t", "lab"), " ≥ 30"]), " ∪ ", cb(["REUSE : ", sub("ℰ", "t"), " ≠ ∅"])], "feasible"));
add(P("In this definition n_t^{lab} is the number of labelled rows, K_t is the number of classes present and 𝒰 is the set of update-capable estimators, such as SGD, Passive–Aggressive and multinomial naive Bayes. RETRAIN also needs an available training budget. When labels are missing, or when the bootstrap distribution cannot be calculated, both RETRAIN and UPDATE are taken out of ℱ_t, which means the system fails closed."));
add(H3("4.6.2 Confidence-bounded utility"));
add(P("Benefit is never inferred from drift. For each feasible action it is the one-sided 95% lower confidence bound of a measured quantity:"));
add(EQ([sub("b", "t"), rb("a"), " = ", sub("LB", "0.95"), rb(sub("Δ", "t")), " for a ∈ {RETRAIN, UPDATE};   ", sub("b", "t"), rb("REUSE"), " = ", sub("max", ["k ∈ ", sub("ℰ", "t")]), " ", sub("LB", "0.95"), rb(sub("G", "t,k")), ";   ", sub("b", "t"), rb("SKIP"), " = 0"], "benefit"));
add(P("The utility of an action trades this benefit, scaled by the severe-degradation threshold τ = 0.10, against its cost:"));
add(EQ([sub("U", "t"), rb("a"), " = ", frac([sub("b", "t"), rb("a")], "τ"), " − λ c", rb("a")], "utility"));
add(P("with τ = 0.10 and c(SKIP) = 0; the costs c(a) and the weight λ are measured and derived in Section 4.6.3. The selected action is"));
add(EQ([sub("a", "t"), " = ", sub("arg max", ["a ∈ ", sub("ℱ", "t")]), " ", sub("U", "t"), rb("a"), ",   ties broken in the order SKIP ≺ REUSE ≺ UPDATE ≺ RETRAIN"], "argmax"));
add(P("and a non-SKIP action is returned only if U_t(a_t) > U_t(SKIP) = 0. When REUSE wins, the eligible model with the largest gain lower bound is proposed. The engine also reports, for each action, the bootstrap probability that its benefit exceeds the break-even value"));
add(EQ(["β", rb("a"), " = λ τ ", rb(["c", rb("a"), " − c", rb("SKIP")]), ",     ", sub("Q", "t"), rb("a"), " = ", sup("P", "*"), rb([sup("b", "*"), rb("a"), " > β", rb("a")])], "confidence"));
add(P("which is shown to the approver as the confidence of the recommendation."));

add(H3("4.6.3 Measured adaptation costs"));
add(P("Costs are measured, not assumed. For each estimator the platform can train, the cost of an action equals the CPU time taken to run it from start to finish, compared to RETRAIN on the same batch. RETRAIN fits a candidate on the batch, saves it, predicts the holdout with the candidate and the incumbent, and runs the promotion gate. UPDATE performs the same steps but with an incremental refit. REUSE loads the archived model, predicts the batch with the archived model and with the incumbent, and runs the gate. With T_t(a) the CPU time of action a on batch t,"));
add(EQ(["c", rb("a"), " = ", sub("median", "t"), " ", frac([sub("T", "t"), rb("a")], [sub("T", "t"), rb("RETRAIN")]), ",     c", rb("RETRAIN"), " = 1,   c", rb("SKIP"), " = 0"], "cost"));
add(P("Times were measured using a single thread. One warm-up run was discarded, and each batch was measured three times. Measurements were taken on every batch of ELEC2 (336 rows) and S1 (500 rows) (see Table 4). The weight λ is derived, not chosen. Requiring that RETRAIN be selected only when the champion’s loss exceeds the moderate threshold τ_{moderate} = 0.05 with 95% confidence gives, by Proposition 2 below,"));
add(EQ(["λ = ", frac(sub("τ", "moderate"), [sub("τ", "severe"), " · c", rb("RETRAIN")]), " = ", frac("0.05", "0.10 · 1"), " = 0.5"], "lambda"));
add(TCAP("**Table 4.** Measured relative costs c(a): median over batches, interquartile range in brackets; RETRAIN time is the median CPU time of one retrain."));
add(costTable());
add(P("The measurement was checked against criteria set before measuring. Repeated measurements agree (median coefficient of variation 0.9–4.3%). When a CPU workload is multiplied by four, the measured time differs by 3.3% from four times the single workload. The timer’s own overhead is negligible. Cost ratios obtained from the CPU clock and the wall clock agree within 0.2%. The pre-registered scaling check, which expected time to grow in proportion to batch size, failed for 8 of 11 actions. Every action carries an overhead that does not depend on batch size (the bootstrap of the gate and the saving of the model), which flattens the growth. A model that includes a fixed part plus a part that follows algorithm complexity (n log n for tree training, n otherwise), fitted afterwards to the same measurements, explains the times with R² ≥ 0.984. This overhead explains why UPDATE and REUSE cost almost as much as RETRAIN for estimators that train in milliseconds (Logistic Regression, Decision Tree, SGD), while REUSE costs only a fraction of RETRAIN for the ensembles. Estimators without their own measurement use the most expensive measured cost of each action (UPDATE 0.76, REUSE 0.93). The ratios depend on batch size and hardware, so they are re-measured with the same script when either changes."));

add(H3("4.6.4 Properties"));
add(P(`Two properties come directly from equations (${eq.feasible}) to (${eq.argmax}). They are helpful for checking the system and understanding the experiments.`));
add(PROP("Proposition 1 (fail-closed adaptation).", "If the labels for batch t are not available, or the champion’s degradation cannot be resampled, and there is no eligible former champion, then the action a_t is SKIP."));
add(PROOF(`When labels are missing or resampling is not possible, the actions RETRAIN and UPDATE are removed from the set ℱ_t (see Section 4.6.1). Also, REUSE is not possible because ℰ_t is empty. So ℱ_t contains only SKIP, and from equation (${eq.argmax}) the selected action is SKIP.`));
add(PROP("Proposition 2 (break-even rule).", "Any action a in ℱ_t that is not SKIP can be chosen only if b_t(a) > β(a) = λτc(a). With λ set to 0.5 and τ set to 0.10, the threshold becomes 0.05 c(a) in absolute macro-F1. This means 0.05 for RETRAIN with any estimator, 0.038 for UPDATE of an SGD model, and for REUSE a range from 0.009 (Gradient Boosting) to 0.047 (Decision Tree)."));
add(PROOF(`From (${eq.argmax}) a non-SKIP action must satisfy U_t(a) > U_t(SKIP) = 0. From (${eq.utility}) this means b_t(a)/τ > λc(a), that is, b_t(a) > λτc(a). Substituting λ = 0.5 and τ = 0.10 gives 0.05 c(a).`));
add(P("Proposition 2 makes the policy easy to understand. RETRAIN is only used when there is 95% confidence that the champion has lost more than 0.05 in macro-F1. This matches the moderate degradation threshold τ_{moderate} in the protocol."));
add(P("It also shows that when both RETRAIN and UPDATE are possible, they have the same benefit b_t. Since UPDATE costs less, it always has the higher utility. That is why the initial policy never retrains an SGD champion in Sections 6.2 to 6.6."));
add(P("RETRAIN’s benefit is the whole measured loss of the champion. This is optimistic, because it assumes the retrained model will recover all of it. Section 4.8 replaces this assumption with a measured share. In contrast, REUSE’s benefit is based on gains already seen in the batch. When the costs are close, as for a Decision Tree, RETRAIN can end up scoring higher than REUSE."));

add(H3("4.6.5 Executing RETRAIN, UPDATE, REUSE and SKIP"));
add(P("**RETRAIN** trains a fresh candidate using only the labelled rows from the triggering batch. It holds out a stratified 20% of those rows for the gate. The old regime’s data is not included in this training, because recovering an old regime is the purpose of REUSE."));
add(P("**UPDATE** refits an update-capable champion incrementally on the same 80% of the batch. It keeps the existing preprocessing that was fitted earlier, which allows the model to adapt without losing the structure of the transformation."));
add(P("**REUSE** looks at all eligible former champions and picks the one with the highest gain lower bound. This is the candidate that is expected to perform best based on the available evidence."));
add(P("**SKIP** keeps the champion in place and logs the most specific reason for not changing anything. This reason can be one of several: the stream is stable, virtual drift has been confirmed by labels, the evidence is insufficient, or the evidence is low-confidence. Another possibility is a data-quality block that prevents any update."));
add(P("Staleness and operational risk are not part of the utility function. They are not estimated; instead they are reported as not modelled. This keeps the system transparent and avoids hidden assumptions."));

add(H2("4.7 Candidate Validation, Promotion and Audit"));
add(P("A non-SKIP decision is only a suggestion. On the platform it must be approved by a person. Once approved, the action is carried out. Then the candidate model g is compared with the incumbent model f on the same held-out rows H using a promotion gate. This section describes the initial gate (multi_metric_v1); Section 4.8 describes the revised one. We use paired bootstrap replicates of the macro-F1 difference ΔF^{∗}_b (1,000 bootstrap samples, seed 42). The candidate passes only if all of the following conditions are met:"));
add(EQ(["ΔF = MacroF1", rb("g"), " − MacroF1", rb("f"), " ≥ 0.01,      ", sub("Q", "0.025"), rb(cb(subsup("ΔF", "b", "*"))), " > 0"], "gate_gain"));
add(EQ(["ΔAcc ≥ −0.01,     ", sub("ΔPrec", "macro"), " ≥ −0.03,     ", sub("ΔRec", "k"), " ≥ −0.03  ∀k,     |H| ≥ 20,  ", sub("min", "k"), " ", sub("n", "k"), " ≥ 5"], "gate_guard"));
add(P("The first two conditions together ensure a real improvement: the gain in macro-F1 must be at least 0.01, and the lower 2.5th percentile of the bootstrap distribution must be above zero, which means the improvement is statistically significant at the 95% level. The accuracy must not drop by more than 0.01, the macro precision must not drop by more than 0.03, and the recall of each class must not drop by more than 0.03. The holdout set must have at least 20 rows, with at least 5 samples of every class. If any of these conditions fails, the result is inconclusive and the candidate is not promoted."));
add(P("A REUSE switch is gated on the labelled triggering batch. If the candidate passes all tests, it replaces the champion through an atomic swap. The old champion is archived with its reference, which keeps it available for later reuse. All evidence, decisions, approvals, gate results and lineage are recorded for every batch, which keeps an audit trail."));

add(H2("4.8 Revised Policy: Measured Recovery and Promotion Gate"));
add(P("The first study (Sections 6.2 to 6.6) showed two weaknesses of the initial policy. It assumes that a retrain recovers the whole measured loss, and its gate rejects many candidates that would have done better on the next batch. The revised policy, called AMDA-R in the results, changes these two parts and nothing else. It is the version that the platform now runs."));
add(P("**Measured recovery.** Every executed candidate, promoted or not, is scored on the next labelled batch against the champion it was meant to replace. For the i-th past execution of action a, let p_i be the benefit that was predicted and g_i the macro-F1 gain that was achieved. The share of the predicted benefit that action a may claim is"));
add(EQ([sub("ρ", "t"), rb("a"), " = min", cb(["1, max", cb(["0, ", frac([sub("m", "0"), "τ + ", sum("i", "", [sub("w", "i"), " ", sub("g", "i")])], [sub("m", "0"), "τ + ", sum("i", "", [sub("w", "i"), " ", sub("p", "i")])])])]), ",     ", sub("w", "i"), " = ", sup("γ", ["t − ", sub("t", "i")])], "rho"));
add(P(`where t_i is the batch on which execution i was scored, γ makes old outcomes fade and m_0 is the weight of the starting assumption that everything is recovered. The benefit in (${eq.utility}) becomes ρ_t(a) b_t(a). With no history ρ_t(a) = 1, which is the initial rule. A retrain that has only recovered half of the predicted loss in the past therefore needs twice the measured loss before it is chosen again. Scoring candidates that were not promoted matters, because otherwise the gate would decide which outcomes the estimate sees. Only outcomes whose labels have already arrived are used.`));
add(P(`**Revised gate.** The revised gate judges macro-F1 only. It keeps the two gain conditions of (${eq.gate_gain}) and the data requirement of at least 20 holdout rows and 5 rows per class. The accuracy, precision and recall limits of (${eq.gate_guard}) are still computed and shown to the approver, but no longer block a promotion.`));
add(P("The values m_0 = 3 and γ = 0.98 and the gate were chosen together from 5 benefit settings and 6 gates, using only the first 65 batches of ELEC2 and synthetic seeds that are not used elsewhere (1,440 runs)."));

add(H2("4.9 Orchestration Layer"));
add(P("AMDA separates the decisions from the ordering of steps. The decisions come from the deterministic engine in Section 4.6. Orchestration, on the other hand, only moves evidence between steps, records what happened and asks a language model to explain the outcome. The platform offers three orchestrated paths, described below, and all of them share the same statistical code and the same decision engine."));
add(H3("4.9.1 Operational adaptation loop"));
add(P("The loop that controls deployed models (Fig. 1B) is built from four services that sit behind the REST API and are called one after another by the user interface. The *monitoring service* evaluates a batch against the champion’s recorded reference and saves a monitoring run that includes its drift, severity, missingness and performance evidence. The *decision service* recreates the decision state z_t from that stored run, checks that the run points to the current champion and its reference, and verifies the integrity of the model artefacts; it then calls the engine and records the decision together with a fingerprint of its inputs. The *execution service* carries out an approved action as a tracked job with explicit state transitions and idempotent retries. The *champion life-cycle service* applies the promotion gate of Section 4.7 and performs an atomic champion swap in the database. Each service fails closed: if evidence is missing, if there is a lineage mismatch or if an artefact cannot be read, the service records a SKIP or an error. No service ever supplies a guessed value."));
add(H3("4.9.2 LangGraph analysis workflow"));
add(P("For interactive analysis of a data window, the same steps are put together into a LangGraph [25] state graph. A typed state object holds the inputs (reference and current data, labels, incumbent model, baseline metrics) and collects the output of every node along with an audit trace. Table 5 shows the nine nodes."));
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
add(P("Three conditional edges guide the graph, and each is a simple rule on the state rather than a model output: an invalid window goes directly to node 9; a SKIP decision skips nodes 5 and 6; and node 6 runs only if node 5 created a candidate. This path is meant for explanation and exploration. It runs RETRAIN only, sends no archive of former champions to the engine (so REUSE is never possible in it), and uses a more basic gain check than the platform’s promotion gate, which is used in the operational loop."));
add(H3("4.9.3 Staged AutoML pipeline"));
add(P("The initial pipeline shown in Fig. 1A is built from seven named stages. Each stage runs one tool in a set order and returns a structured log entry. The stages are: data quality (clean_dataset), feature engineering (preprocess_features), data transformation (transform_and_split), model selection (tune_hyperparameters), model training (train_supervised_model), explainability (explain_with_groq) and governance and persistence (persist_to_supabase). The order of these stages is fixed in the code. For each stage the log includes inputs, outputs and timing details, and this information is sent back to the user interface.", { align: AlignmentType.LEFT }));
add(H3("4.9.4 Role of the language model"));
add(P("A language model hosted by Groq receives the recorded evidence and decision: the drift score and category, the top drifting features, the degradation, the candidate result and an XAI summary. The model uses this input to generate a summary for the user. The output is stored as an explanation only. No code path sends this output back into the engine, the routing rules or the gate. If the language model is not available, a deterministic template produces the summary instead. In terms of agent systems, AMDA acts as a *utility-based decision agent* with a human approval step, not an LLM-driven agent. It observes, decides and acts in a loop, but the decision is a deterministic function of measured evidence. This ensures that every action is reproducible and auditable."));
add(H3("4.9.5 Tracking and persistence"));
add(P("All projects, datasets, model versions, reference states, monitoring runs, decisions, executions and promotions are stored in PostgreSQL (Supabase) with row-level security. Runs, parameters, metrics and model artefacts are tracked in MLflow. Models, preprocessors and uploaded datasets are kept in object storage with SHA-256 integrity checks. This setup ensures that every decision can be traced back to the data, model and evidence it was made from."));

// 5 Experiments
add(H1("5. Experimental Setup"));
add(H2("5.1 Datasets"));
add(P("**ELEC2.** The Australian New South Wales electricity market dataset [17], obtained from OpenML (data id 151; MD5 8ca97867d960ae029ae3a9ac2c923d34) [22], has 45,312 half-hourly records. It includes a label that shows whether the price went up (UP, 19,237 rows) or down (DOWN, 26,075 rows) compared to a 24-hour moving average. The dataset has no missing values and no duplicate rows. We use seven features: day, period, nswprice, nswdemand, vicprice, vicdemand and transfer. The date attribute is not used, because it is a monotone time index: it would register as drift in every batch and would not help the model generalise to future periods. The stream stays in chronological order. The first 1,344 rows (four weeks) are used to train the initial champion, and the rest form 130 weekly batches of 336 rows each."));
add(P("**Further real streams.** The second study adds five public streams (Table 6). *Weather* [35] contains daily weather measurements with a rain label. *Airlines*, from OpenML (data id 1169) [22], asks whether a flight is delayed; airline and airport names are replaced by their position in the list given in the file. The three *INSECTS* streams [34] contain optical-sensor readings of flying insects from six classes, recorded while the temperature was changed abruptly, gradually or in a recurring pattern. Rows are used in file order, and an incomplete last batch is dropped. Some INSECTS batches do not contain every class, and the initial window of the gradual stream lacks one class completely."));
add(TCAP("**Table 6.** Real data streams."));
add(streamTable());
add(P("**Synthetic scenarios.** To test performance against known ground truth, we generate seven streams that match the scenarios in the AMDA research protocol (Table 7). Each stream has five features drawn from a standard normal distribution. The label is determined by a linear concept, y = 1[w·x + ε > 0], where ε is drawn from N(0, 0.5²), and there is 5% label noise. Concept B reverses the sign of the first two weights of concept A. Each stream begins with an initial training set of 2,000 rows, followed by 40 batches of 500 rows. The data in each stream depend on the seed used in the run."));
add(TCAP("**Table 7.** Synthetic drift scenarios (40 batches of 500 rows; change at batch 20 unless stated)."));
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
add(P("Evaluation follows a prequential (test-then-train) approach [18]. The deployed model makes a prediction for batch t before its labels are used, and that prediction score is recorded. Only after that are the labels of batch t used to build evidence, make a decision and take an action, so the outcome affects batch t + 1 and all later batches. Approval is assumed for every recommendation, so that the evaluation measures the policy itself and not the behaviour of an operator. Each variant replays the data stream independently, using the same data, the same learner, the same preprocessing and the same random seed. The variants are:"));
add(BUL("**A0 (AMDA, full):** the decision engine from Section 4.6, including the promotion gate from Section 4.7."));
add(BUL("**A1 (no REUSE):** A0 with the archive of former champions hidden from the engine."));
add(BUL("**A2 (no cost):** A0 with λ set to 0."));
add(BUL("**A0 without gate (A0NG):** A0’s decisions, but every candidate is promoted without the gate, to isolate the impact of the gate."));
add(BUL("**Sensitivity variants:** A0 with λ set to 0.25 or 1.0, or with the relative costs of UPDATE and REUSE halved or doubled (Section 6.6)."));
add(BUL("**B0 (static):** never adapts."));
add(BUL("**B1 (periodic):** retrains every five batches."));
add(BUL("**B2 (drift-triggered):** retrains whenever the calibrated severity is moderate or high."));
add(BUL("**B3 (always update):** updates incrementally on every batch (SGD only). The baselines promote their candidates without a gate, as in their original formulations."));
add(P("Two learners are used: the platform’s default Random Forest, for which UPDATE is not feasible, and an SGD classifier, for which UPDATE is executed using partial_fit. The platform decides whether to update but does not yet execute it; in these experiments the runner handles the execution."));
add(H2("5.3 Revised Policy, Drift Detectors and Online Learners"));
add(P("The first study uses the variants above, with A0 as the *initial* policy. The revised policy AMDA-R (Section 4.8) was then tested in two steps. First, it was compared with A0 on data not used to choose it: batches 65 to 129 of ELEC2 and 20 new synthetic seeds (2,465 runs). Second, it was frozen and compared on the six real streams and the seven synthetic scenarios with five new seeds (4001 to 4005; 1,690 runs) against the following methods, in addition to A0 and B0 to B3:"));
add(BUL("**B4 (loss-triggered):** retrains whenever the 95% lower bound of the measured loss exceeds 0.05, and promotes without a gate. **B4 with revised gate** adds only the gate, so the difference between the two shows the effect of the gate."));
add(BUL("**ADWIN, DDM, EDDM and Page–Hinkley:** the detector reads the errors of the deployed model row by row. If it signals inside a batch, the model is retrained on that batch without a gate and the detector is reset."));
add(BUL("**Online learners:** Adaptive Random Forest (ARF), Hoeffding Adaptive Tree and Leveraging Bagging. They train on the same initial rows, predict each batch completely before seeing its labels and then learn from every row of it, so labels reach them at the same time as they reach AMDA."));
add(P("The detectors and online learners come from River 0.27.0 [33] with default settings. The streams, methods, measures and the following decision rule were written down before the runs: AMDA-R is called better than a method for a learner only if its J is higher on at least four of the six real streams and its average rank is better. Nothing was tuned on the new streams. During the runs two programming errors in the handling of absent classes were found; they were corrected before any score was inspected, and all affected runs were repeated."));
add(H2("5.4 Metrics and Statistical Analysis"));
add(P(`The main metric is the mean prequential macro-F1 (${eq.preq}) over the T batches in a run. The cost is the sum of the measured relative costs (Table 4) of the actions taken. Cost is counted even if the candidate was not promoted, so that a cost of one means one retraining of that learner:`));
add(EQ([sup("F", "‾"), " = ", frac("1", "T"), sum("t=1", "T", sub("F1", "t")), ",       C = ", sum("t=1", "T", ["c", rb(sub("a", "t"))])], "metrics"));
add(P("The second study also reports the score J = F̄ − 0.05 C/T, which joins both measures. Online learners have no comparable retraining unit, so they are compared on macro-F1 only. A *false rejection* is a candidate that the gate stopped although it had a higher macro-F1 than the old champion on the next batch; the rate is taken over all candidates that were better there. A *false promotion* is the opposite case, taken over all candidates that were worse. Accuracy is also reported. In a scenario where the first change happens at batch t₀, we calculate the pre-change level and the recovery time as follows:"));
add(EQ([subsup("F", "pre", "‾"), " = ", frac("1", sub("t", "0")), sum("t<" + "t₀", "", sub("F1", "t")), ",     ", sub("τ", "rec"), " = min", cb(["t − ", sub("t", "0"), " : t ≥ ", sub("t", "0"), ",  ", sub("F1", "t"), " ≥ ", subsup("F", "pre", "‾"), " − 0.05,  ", sub("F1", "t+1"), " ≥ ", subsup("F", "pre", "‾"), " − 0.05"])], "recovery"));
add(P("Runs that never meet the condition are censored at the end of the stream. Each configuration is run with the five protocol seeds: 42, 123, 456, 789 and 1024. For A0 and an alternative method V we calculate the per-seed differences d_i = F̄_i(A0) − F̄_i(V) for i = 1, …, n (n = 5), and report their mean with a 95% t-interval:"));
add(EQ([sup("d", "‾"), " ± ", sub("t", "0.975, n−1"), " ", frac(sub("s", "d"), sqrt("n"))], "pairedci"));
add(P("Here s_d is the sample standard deviation of the d_i. As a descriptive check we also count the batches where A0 performs better or worse and report a Wilcoxon signed-rank test [24] on the per-batch differences in the result files. Because consecutive batches are not independent, these p-values are not used for inference."));
add(H2("5.5 Implementation and Reproducibility"));
add(P("The experiment runner (experiments/amda_experiments.py) calls the platform’s own code for drift scores, threshold calibration, bootstrap evidence, the decision engine and the promotion gate. It forces persistence to memory, which ensures that no experiment touches the production database. Table 8 lists the software and hardware. The full matrix of experiment runs (8 streams × 2 learners × 11–12 variants × 5 seeds = 920 runs) took 2,797 seconds on seven worker processes: 2,295 seconds for the Random Forest runs and 502 seconds for the SGD runs. The cost measurement script (experiments/measure_costs.py) took 119 seconds. Each run directory contains a manifest that records the policy and gate configuration, the package versions and the seeds, and the script experiments/analyze_results.py creates the tables and figures from these run files. The revised policy and the real-stream comparison are reproduced by experiments/benefit_gate_study.py and experiments/real_streams_study.py; the latter also downloads the public streams and verifies their checksums."));
add(TCAP("**Table 8.** Software and hardware. Library versions for the experiments are those recorded in the run manifest."));
add(table(["Component", "Software / setting", "Version"], [
  ["Experiments", "Python", "3.14.7"],
  ["", "NumPy \u00b7 pandas", "2.5.4 \u00b7 3.0.6"],
  ["", "scikit-learn \u00b7 SciPy", "1.9.1 \u00b7 1.18.1"],
  ["", "River (detectors and online learners)", "0.27.0"],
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
add(H1("6. Results"));
add(P("Sections 6.2 to 6.6 study the initial policy A0 and its parts. Sections 6.7 and 6.8 evaluate the revised policy AMDA-R."));
add(H2("6.1 Exploratory Data Analysis of ELEC2"));
add(P("The label is moderately imbalanced, with 42.5% of cases marked as UP. The features most correlated with the label are nswprice (Pearson r = 0.379), nswdemand (0.334) and vicdemand (0.234); the feature day is nearly uncorrelated (−0.048) (Fig. 2). The weekly share of UP labels varies widely across the stream (Fig. 3). Therefore ELEC2 shows prior drift in addition to covariate drift and concept drift, and the feature distributions at the end of the stream look very different from those in the training window (Fig. 4)."));
add(figure(path.join(RES, "fig_elec2_correlation.png"), 3.9, "**Fig. 2.** Pearson correlations among the seven ELEC2 features and the binary label (target_up)."));
add(figure(path.join(RES, "fig_elec2_class_share.png"), 5.6, "**Fig. 3.** Weekly share of UP labels in ELEC2; the dashed line is the overall share."));
add(figure(path.join(RES, "fig_elec2_feature_distributions.png"), 6.2, "**Fig. 4.** ELEC2 feature distributions in the four-week training window and the last four weeks of the stream."));
add(H2("6.2 ELEC2"));
add(P("Tables 9 and 10 show the results for ELEC2. Every adaptive policy does much better than the static model (B0), which had a macro-F1 score of 0.5770 with the Random Forest. With the Random Forest, drift-triggered retraining (B2) achieves 0.7340 at a cost of 68.0, while the full AMDA policy (A0) reaches 0.7261 at a cost of 108.0. The difference between A0 and B2 is −0.0079, with a 95% confidence interval from −0.0130 to −0.0027. A0 and periodic retraining (B1, 0.7227) are not statistically different, even though B1 is far cheaper, with a cost of 26.0."));
add(P("The gate ablation helps explain the difference. Using AMDA’s decisions but without the gate (A0NG), the Random Forest achieves 0.7449, the best result among all Random Forest variants, and at a lower cost than A0 (93.1), because promoted models reduce later degradation. The difference between A0 and A0NG is −0.0188, with a 95% confidence interval from −0.0302 to −0.0073. Across the five seeds A0 attempted 532 retrains on ELEC2, and the gate rejected 246 of them. Of these rejections, 211 (85.8%) were guardrail regressions (cases where accuracy, macro precision or per-class recall dropped beyond the allowed tolerance, measured on a 68-row holdout) and 35 were uncertainty rejections. On a fast-moving data stream, a model trained on the most recent week is often better on the next week than the current model, even when a small holdout fails to show this improvement."));
add(P("With the SGD learner, always updating (B3) gives the best result (0.7421, at a cost of 98.8). A0 achieves 0.7128 at a cost of 62.8, choosing to update on most batches but promoting only a few updates through the gate. Without the gate A0 reaches 0.7216. Fig. 5 shows the accuracy–cost positions of all the variants."));
add(TCAP("**Table 9.** ELEC2 with the Random Forest: prequential results over 130 weekly batches. Macro-F1 is the mean \u00b1 SD over 5 seeds; Retrain, Update and Reuse count executed actions per run; Promoted and Rejected count candidates that passed or failed the gate."));
add(elec2Table("rf"));
add(TCAP("**Table 10.** ELEC2 with the SGD learner (UPDATE executed with partial_fit); columns as in Table 9."));
add(elec2Table("sgd"));
add(figure(path.join(RES, "fig_elec2_rf_f1_vs_cost.png"), 4.4, "**Fig. 5.** ELEC2, Random Forest: mean prequential macro-F1 (± SD over seeds) against total adaptation cost. The SGD counterpart is in the result files."));
add(figure(path.join(RES, "fig_elec2_rf_timeseries.png"), 6.2, "**Fig. 6.** ELEC2, Random Forest, seed 42: macro-F1 per batch (four-batch moving mean) and A0’s actions; filled markers were promoted, open markers rejected by the gate."));
add(H2("6.3 Synthetic Scenarios"));
add(P("Tables 11 and 12 show the macro-F1 scores and the cost for each scenario. Three patterns are clear from the results."));
add(P("**First, concept drift is not detected by input-drift alarms.** In S4 the input distribution does not change at all, so B2 never triggers and stays at the static model’s score of 0.600. A0, however, sees the problem in the labels, retrains once and reaches a macro-F1 of 0.828 at a cost of 1.2. The difference between A0 and B2 is +0.2279, with a 95% confidence interval from +0.2167 to +0.2391. Periodic retraining also recovers, but later and at a higher cost of 8.0, giving a score of 0.771; the difference A0 − B1 is +0.0570, with a 95% CI from +0.0514 to +0.0625. Recovery takes 1.2 batches for A0 and 5.0 batches for B1, while B0 and B2 never recover (Table 14, Fig. 7)."));
add(P("**Second, reusing models pays off when the same regimes appear again.** In S5, A0 retrains when concept B shows up and, when concept A returns, reuses the archived champion instead of training again (Fig. 8). This gives A0 a macro-F1 of 0.817; without reuse the score is 0.811, and the difference A0 − A1 is +0.0058, with a 95% CI from +0.0029 to +0.0088. Periodic retraining gives 0.761, so A0 − B1 is +0.0567, with a 95% CI from +0.0494 to +0.0640. Drift-triggered retraining gets 0.686, which is much worse."));
add(P("**Third, there is no adaptation when none is needed.** On stable streams and on streams with covariate shift or prior shift (S1–S3), A0 adapts very rarely and stays level with the static model. For S1, A0 scores 0.851 with no cost, while periodic retraining drops to 0.833, because it replaces a good model with one trained on a single small batch. In S3, A0 tries to retrain a few times, the gate rejects all of these attempts, and A0 keeps the better incumbent. Drift-triggered retraining deploys its candidates and ends up 0.019 macro-F1 below A0."));
add(P("AMDA is not the best in every case. Under gradual drift (S7), periodic retraining is slightly better than A0 with the Random Forest (0.807 vs 0.794); the difference A0 − B1 is −0.0139, with a 95% CI from −0.0322 to +0.0044, which is not statistically significant. With SGD, always updating is better: it reaches 0.848, compared with A0’s 0.827. In S6 there is a two-batch spike: A0 retrains during the spike and then reuses the old model, ending at 0.825, about the same as the static model’s 0.826."));
add(TCAP("**Table 11.** Synthetic scenarios, Random Forest: mean prequential macro-F1 (total cost in parentheses), 5 seeds."));
add(synthTable("rf"));
add(TCAP("**Table 12.** Synthetic scenarios, SGD learner: mean prequential macro-F1 (total cost in parentheses), 5 seeds."));
add(synthTable("sgd"));
add(figure(path.join(RES, "fig_s4_concept_rf_timeseries.png"), 6.2, "**Fig. 7.** S4 (concept drift at batch 20), Random Forest, seed 42. B0 and B2 coincide: the input-drift alarm never fires."));
add(figure(path.join(RES, "fig_s5_recurring_rf_timeseries.png"), 6.2, "**Fig. 8.** S5 (recurring A → B → A), Random Forest, seed 42. A0 retrains for B and reuses its first champion when A returns."));
add(H2("6.4 Paired Comparisons and Recovery"));
add(P("Table 13 shows the paired differences between A0 and the baselines that adapt (B1, B2 and, for SGD, B3) on every stream, and Table 14 shows the recovery times. Positive differences mean A0 is better; the cost column is A0’s cost minus the baseline’s cost."));
add(TCAP("**Table 13.** Paired differences A0 − baseline over 5 seeds (95% t-interval), cost difference, and number of batches (pooled over seeds) on which A0 was better or worse."));
add(cmpTable());
add(TCAP("**Table 14.** Recovery after the first change point: batches to recover (censored runs in parentheses) and mean macro-F1 after the change."));
add(recTable());
add(H2("6.5 Ablations"));
add(P("Table 15 isolates three components. If we remove REUSE (A1), we lose accuracy where the same regimes happen again, as in S5 and S6 with the Random Forest; elsewhere the loss is small or none. If we remove the cost term (A2), the engine tries to retrain many more times on stable and shifted streams; most of those attempts are rejected by the gate, and there is no gain in accuracy. The biggest change comes from dropping the gate (A0NG): removing it helps a lot on ELEC2, does nothing under gradual drift, and hurts under prior shift (S3), where the gate blocks retrains that would have lowered accuracy."));
add(TCAP("**Table 15.** Ablations: A0 minus the ablated variant (positive favours A0)."));
add(ablationTable());
add(figure(path.join(RES, "fig_actions_rf.png"), 5.6, "**Fig. 9.** Share of batches on which A0 chose each action (Random Forest, mean over seeds)."));
add(H2("6.6 Sensitivity to the Cost Assumptions"));
add(P("Table 16 repeats A0 deciding with λ = 0.25 and λ = 1.0, and with the relative costs of UPDATE and REUSE halved and doubled (RETRAIN is the cost unit, so scaling every cost would only repeat the λ runs); costs are always reported with the measured values. For the Random Forest the decisions are stable: halving or doubling the relative costs leaves 99.6% of the batch decisions unchanged, and the ranking of A0 against the adaptive baselines changes in 1 of 64 comparisons. The SGD learner is more sensitive, because its measured UPDATE and REUSE costs are already close to a retrain: doubling them makes UPDATE (1.52) more expensive than RETRAIN, 17.4% of the SGD decisions change, and the ranking changes in 9 of 96 comparisons, mostly where the original differences were small. The conclusions on concept drift, recurring drift and stable streams do not depend on the exact cost values."));
add(TCAP("**Table 16.** Sensitivity of A0 to the cost assumptions: change against A0 with measured costs on the same stream, learner and seed (means over all streams and seeds; Same action = share of batches with an identical decision, worst run in brackets; Ranking flips = comparisons with B1, B2 or B3 whose winner changes)."));
add(sensitivityTable());

add(H2("6.7 Revised Policy on Held-Out Data"));
add(P(`Table 17 compares the revised policy with the initial one on data that was not used to choose it, averaged over the eight streams and both learners. AMDA-R has a higher J (${f4(held["AMDA|m3_g98|G2"].score)} against ${f4(held["AMDA|off|G1"].score)}) at a lower cost (${held["AMDA|m3_g98|G2"].cost.toFixed(2)} against ${held["AMDA|off|G1"].cost.toFixed(2)}), and in no stream and learner does it lose more than 0.001 macro-F1. Nearly all of the gain comes from ELEC2. The two changes have different effects: the revised gate alone reaches the same J, while the measured recovery lowers the cost further without raising J. The revised gate makes fewer false rejections but more false promotions, so it protects less against a worse model than the initial gate does.`));
add(TCAP("**Table 17.** Revised and initial policy on held-out data: means over 16 combinations of stream and learner (ELEC2 batches 65–129 with 5 seeds, seven synthetic scenarios with 20 seeds)."));
add(heldTable());
add(H2("6.8 Comparison on Real Streams"));
add(P("Table 18 compares AMDA-R with the main alternatives on the six real streams. The complete results for all methods, including the synthetic scenarios, are in the Appendix."));
add(TCAP("**Table 18.** Real streams: mean prequential macro-F1 (total cost in parentheses) over 5 seeds. ADWIN and DDM retrain when the detector signals; B4 retrains on a significant measured loss, without a gate. Rank of J is the average rank among all maintenance policies of that learner (11 for RF, 12 for SGD; 1 is best). The seeds differ from those in Tables 9 and 10."));
add(mainRealTable());
add(BUL(`**Against the initial policy**, AMDA-R has the higher J on all six streams with both learners. The gain is large on the INSECTS streams (Random Forest, recurring: ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1, 3)} macro-F1, 95% CI ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1_low, 3)} to ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1_high, 3)}); on ELEC2, Weather and Airlines it is small and the intervals include zero.`));
add(BUL(`**Against drift detectors**, AMDA-R meets the decision rule for ADWIN, DDM and Page–Hinkley with both learners: its J is higher on ${wins("rf", "ADWIN")}, ${wins("rf", "DDM")} and ${wins("rf", "PH")} streams with the Random Forest and on ${wins("sgd", "ADWIN")}, ${wins("sgd", "DDM")} and ${wins("sgd", "PH")} with SGD. For EDDM it meets the rule with the Random Forest (${wins("rf", "EDDM")} streams) but not with SGD (${wins("sgd", "EDDM")}). ADWIN is better than AMDA-R on the abrupt INSECTS stream with both learners.`));
add(BUL(`**Against simple rules without a gate**, AMDA-R does not meet the rule. Its J is higher than that of B4, B2 and B1 on three of the six streams each, with both learners, and B4 has the best average rank (${rank("rf", "B4").toFixed(1)} and ${rank("sgd", "B4").toFixed(1)}, against ${rank("rf", REV).toFixed(1)} and ${rank("sgd", REV).toFixed(1)} for AMDA-R). With SGD, always updating (B3) and B4 with the revised gate are not beaten either.`));
add(BUL(`**Against online learners**, Adaptive Random Forest has a higher macro-F1 than AMDA-R on five of the six streams with the Random Forest and on all six with SGD; its mean is ${f3(rsMean("online", "ARF", "f1"))}, against ${f3(rsMean("rf", REV, "f1"))} and ${f3(rsMean("sgd", REV, "f1"))}.`));
add(BUL(`**On the synthetic scenarios**, AMDA-R has the highest mean J of all maintenance policies with both learners (${f3(rsMean("rf", REV, "score", SC))} and ${f3(rsMean("sgd", REV, "score", SC))}), but its lead over the second-best is at most 0.001 (Table A4).`));

// 7 Discussion
add(H1("7. Discussion"));
add(H2("7.1 Interpretation of Results"));
add(P("The results support the central design choice of AMDA: deciding from measured harm instead of from drift size. When drift and harm are different, as in pure concept drift, prior shift and harmless covariate shift, AMDA works correctly and the drift-triggered baseline does not. This advantage comes from using labels: a simple rule that retrains on a significant measured loss (B4) does as well as AMDA under pure concept drift with the Random Forest, although not with SGD, where AMDA can update instead (Table A4). What the four-action policy adds is reuse, a cost for each action and a recorded reason for every decision. When regimes come back, compatibility-gated REUSE turns a saved model into an almost free recovery. The cost term matters in practice: without it the engine suggests many retrains whose candidates the gate then turns down."));
add(P("Measuring the costs changed the economics for learners that train in milliseconds. For SGD, UPDATE (0.76) and REUSE (0.90) cost almost as much as a retrain, so AMDA adapts less often than under the earlier assumed costs: under gradual drift it gets 0.827 against 0.848 for always updating, at 6.1 instead of 30.4 retrain equivalents. For the ensembles, where reusing a saved model costs only a fraction of a retrain, REUSE is still clearly preferred when a regime returns."));
add(P("The results also show a cost of being cautious. A promotion gate stops a worse model from being promoted, which is its purpose in a governed deployment, but on ELEC2, where each week brings a new regime and the newest data is the best predictor, the initial gate’s limits on a 68-row holdout reject candidates that would have helped. The revised gate removes most of these rejections on ELEC2, at the price of more false promotions."));
add(P(`**Why the gate fails on the INSECTS streams.** On these streams B4 without a gate is clearly better than the same rule with the revised gate, so the gate itself causes the loss. The reason is visible in the gate records. Of the ${g.all.toLocaleString("en-US")} candidates of AMDA-R, ${g.few} (${pct(g.few, g.all)}%) were stopped by the gate’s data requirement, in practice the five holdout rows per class. A batch of 500 rows gives a holdout of only 100 rows, and with six classes of unequal size one class often has fewer than five. The gate then has no evidence and keeps the old model. Of the ${g.scored} such candidates that could be scored on the next batch, ${g.helped} (${pct(g.helped, g.scored)}%) were better there than the model that was kept. Keeping the old model when evidence is missing is therefore not a neutral choice: on a stream that has already changed, it protects a model that is known to be failing. This analysis was made after the comparison. We did not change the gate in response, because the same streams could then no longer test it.`));
add(P(`**When AMDA is a reasonable choice.** If accuracy alone matters and a model may change itself after every row, an online ensemble such as Adaptive Random Forest is the better choice on these streams. If labels arrive in batches and no approval is needed, retraining on a significant measured loss is simpler and at least as good. AMDA is meant for the remaining case: a fixed, versioned model of any type, where each change must be justified, approved, recorded and reversible. In that setting it did better than the common drift detectors on most streams by the score J, but on streams with many classes its gate must be given larger holdouts.`));
add(H2("7.2 Comparison with Existing Studies"));
add(P("Published studies use different data sets, learners, batch definitions and measures, so their reported numbers are not directly comparable with ours. Table 19 therefore compares the policies that those studies represent, evaluated here under one protocol."));
add(TCAP("**Table 19.** Policy families from related work, as evaluated in this study."));
add(table(["Policy family (studies)", "Implemented here as", "Observed behaviour in this study"], [
  ["Periodic retraining [8], [9]", "B1, every 5 batches", "Cheapest adaptive policy on ELEC2 with the Random Forest; loses accuracy and wastes cost on stable streams; slower than A0 on concept drift."],
  ["Drift- or severity-triggered retraining [1], [2], [9]", "B2, calibrated severity ≥ moderate", "Highest macro-F1 among the baselines on ELEC2 with the Random Forest; blind to pure concept drift; deploys harmful retrains under prior shift."],
  ["Error-rate detectors [26]–[29]", "ADWIN, DDM, EDDM, Page–Hinkley", "Lower J than AMDA-R on most real streams (EDDM with SGD excepted); ADWIN is better on abrupt INSECTS drift."],
  ["Online ensembles [30], [31]", "ARF, Leveraging Bagging", "ARF has the highest mean macro-F1 on the real streams; no versioned model or approval step."],
  ["Incremental update [10], [11]", "B3, partial_fit every batch", `Best on ELEC2 and gradual drift with SGD, at higher cost than A0 (ELEC2: ${n.e_sgd_b3_cost} vs ${n.e_sgd_a0_cost}).`],
  ["Similarity-based reuse [6], [7]", "REUSE inside A0 (removed in A1)", "Faster, cheaper recovery when regimes recur; neutral otherwise."],
  ["Cost-aware retraining [3]", "Cost term in A0 (removed in A2)", "Prevents futile retraining attempts at no accuracy cost."],
], [2700, 2300, 4360], { leftAll: true, size: 17 }));
add(H2("7.3 Threats to Validity"));
add(BUL("**Real streams.** Six real streams are used, three of them from one insect-sensor project, so the wins and ranks are not six independent observations. ELEC2 was seen before the policy was revised. The other five were not."));
add(BUL("**Absolute performance.** Models are retrained on a single batch with fixed hyperparameters, and their macro-F1 on most real streams is lower than that of Adaptive Random Forest (Table 18)."));
add(BUL("**Seeds.** Five seeds give wide intervals for small effects, and on the real streams the seed only changes model randomness and the holdout split. The intervals there do not cover the uncertainty from the choice of stream."));
add(BUL("**Immediate labels and automatic approval.** Labels arrive with every batch and every recommendation is approved; label delay and human decisions are not modelled."));
add(BUL("**UPDATE execution.** UPDATE was executed by the experiment runner; the platform decides when to run UPDATE but does not yet execute it."));
add(BUL(`**Costs.** Costs are measured on one machine at the experiment batch sizes; the pre-registered scaling check failed and was explained afterwards by a fixed overhead, and the SGD results depend more on the cost values than the Random Forest results (Section 6.6). The cost of an action does not include computing the evidence. With it, a full AMDA-R run with the Random Forest took between ${f1(Math.min(...REAL.map((x) => rs(x, "rf", REV).cpu_seconds)))} and ${f1(Math.max(...REAL.map((x) => rs(x, "rf", REV).cpu_seconds)))} CPU seconds on the real streams, more than Adaptive Random Forest on every one of them (${f1(Math.min(...REAL.map((x) => rs(x, "online", "ARF").cpu_seconds)))} to ${f1(Math.max(...REAL.map((x) => rs(x, "online", "ARF").cpu_seconds)))}).`));
add(BUL("**Small batches.** RETRAIN is allowed from 50 labelled rows, but the gate needs 20 holdout rows, which are 20% of the batch. With fewer than 100 rows a retrain can therefore be executed but never promoted."));
add(BUL("**REUSE evidence.** A former champion is selected and gated on the same labelled batch, so its measured gain is slightly optimistic."));
add(BUL("**Unmodelled factors.** Staleness, operational risk and adaptation history are not part of the utility function."));
add(BUL("**Tuning.** Cross-validated tuning is part of the platform’s initial training; the experiments use default hyperparameters so that all policies work with the same learner."));

// 8 Conclusion
add(H1("8. Conclusion"));
add(P("AMDA makes model maintenance an explicit, evidence-based decision among SKIP, REUSE, UPDATE and RETRAIN, with benefit taken only from measured performance under a confidence bound and every model change passing a statistical gate. In the first study it recovered from concept and recurring drift within one to two batches, where drift-triggered retraining never recovered or recovered much later, and it avoided needless adaptation on stable and benignly shifted streams. On ELEC2 its first gate rejected useful candidates. A revised policy, which learns from the outcome of earlier adaptations and uses a simpler gate, improved on the first version on all six real streams and was better than ADWIN-, DDM- and Page–Hinkley-triggered retraining."));
add(P("The comparison also sets clear limits. AMDA was not better than simply retraining on a significant measured loss without a gate, and Adaptive Random Forest was more accurate on most streams. The main cause on the six-class streams was a gate that keeps the old model when the holdout is too small to judge the new one. AMDA’s value is therefore not the highest accuracy but governed, explainable maintenance of versioned models, and its gate must be fitted to the number of classes and the batch size."));

// 9 Summary and future scope
add(H1("9. Summary and Future Scope"));
add(H2("9.1 Summary"));
add(P("We designed and implemented a governed adaptation layer for deployed classifiers, defined its evidence and decision rule precisely, and evaluated it against standard policies with an open runner that calls the platform’s own code. Its strengths are correct behaviour when drift and harm diverge, cheap recovery of recurring regimes and better results than retraining on common drift detectors; its weaknesses are a promotion gate that cannot judge candidates on small holdouts with many classes, and lower accuracy than a strong online ensemble."));
add(H2("9.2 Future Scope"));
add(BUL("A gate that can still decide when some classes are rare, for example with class-balanced or larger holdouts or by comparing both models on the next batch, tested on streams that were not used here."));
add(BUL("More independent real-world streams, other learners and regression tasks."));
add(BUL("Delayed and partial labels, with confidence-aware decisions under label scarcity."));
add(BUL("Platform execution of UPDATE for update-capable estimators."));
add(BUL("Costs recalibrated per project from the recorded execution times of past actions, and staleness in the utility."));
add(BUL("An evaluation of decisions taken by human approvers."));

// Declarations
add(H1("Declarations"));
const DECL = (label, text) => { afterBlock = true; add(P(`**${label}.** ${text}`)); };
DECL("Funding", "The authors received no funding for this work.");
DECL("Competing interests", "The authors declare no competing interests.");
DECL("Data availability", "ELEC2 and Airlines are available on OpenML (data ids 151 and 1169); Weather and the INSECTS streams are public and are fetched by experiments/real_streams_study.py. The original per-batch results (runs.jsonl), the configuration files and the analysis tables are in the project repository.");
DECL("Code availability", "The platform, the experiment runners and the analysis scripts (folder experiments) are available at https://github.com/HimanshiSingla-Sigma/Adaptive-Model-Drift-Aware-Research.");
DECL("Author contributions", "H. Singla led the work: conceptualisation, methodology, software, data curation, experiments, formal analysis, visualisation and writing of the original draft. E. Gogia contributed to the data collection, the literature survey, and the review and editing of the manuscript. G. Sharma supervised the project and advised on the methodology and the evaluation.");


add(H1("Appendix: Complete Results of the Real-Stream Study"));
add(P("Tables A1 to A4 give every method of the study described in Section 5.3; all values are means over 5 seeds."));
add(TCAP("**Table A1.** Real streams, Random Forest and online learners: macro-F1 (total cost in parentheses). Online learners have no comparable cost."));
add(fullRealTable("rf"));
add(TCAP("**Table A2.** Real streams, SGD learner: macro-F1 (total cost in parentheses)."));
add(fullRealTable("sgd"));
add(TCAP("**Table A3.** Real streams: score J, average rank over the six streams, and number of streams on which AMDA-R has the higher J."));
add(rankTable());
add(TCAP("**Table A4.** Synthetic scenarios: score J of the maintenance policies."));
add(synthRealTable());

add(H1("References"));
const refs = [
  "E. K. Katalay, D. O. Dimandja, and J. F. Masakuna, “A multi-criteria automated MLOps pipeline for cost-effective cloud-based classifier retraining in response to data distribution shifts,” arXiv preprint arXiv:2512.11541, 2025.",
  "K. Shakhovska and P. Pukach, “Severity-aware drift adaptation for cost-efficient model maintenance,” AI, vol. 6, no. 11, p. 279, 2025.",
  "A. Mahadevan and M. Mathioudakis, “Cost-effective retraining of machine learning models,” arXiv preprint arXiv:2310.04216, 2023.",
  "J. Komorniczak and P. Ksieniewicz, “Unsupervised concept drift detection based on parallel activations of neural network,” in Discovering Drift Phenomena in Evolving Landscapes, LNCS. Cham, Switzerland: Springer, 2025, pp. 111–127.",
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
  "A. Bifet and R. Gavaldà, “Learning from time-changing data with adaptive windowing,” in Proc. SIAM Int. Conf. Data Mining (SDM), 2007, pp. 443–448.",
  "J. Gama, P. Medas, G. Castillo, and P. Rodrigues, “Learning with drift detection,” in Advances in Artificial Intelligence (SBIA 2004), LNCS 3171. Springer, 2004, pp. 286–295.",
  "M. Baena-García, J. del Campo-Ávila, R. Fidalgo, A. Bifet, R. Gavaldà, and R. Morales-Bueno, “Early drift detection method,” in Proc. 4th Int. Workshop Knowledge Discovery from Data Streams, 2006.",
  "E. S. Page, “Continuous inspection schemes,” Biometrika, vol. 41, no. 1/2, pp. 100–115, 1954.",
  "H. M. Gomes et al., “Adaptive random forests for evolving data stream classification,” Machine Learning, vol. 106, no. 9–10, pp. 1469–1495, 2017.",
  "A. Bifet, G. Holmes, and B. Pfahringer, “Leveraging bagging for evolving data streams,” in Machine Learning and Knowledge Discovery in Databases (ECML PKDD), LNCS 6321. Springer, 2010, pp. 135–150.",
  "A. Bifet and R. Gavaldà, “Adaptive learning from evolving data streams,” in Advances in Intelligent Data Analysis VIII (IDA), LNCS 5772. Springer, 2009, pp. 249–260.",
  "J. Montiel et al., “River: Machine learning for streaming data in Python,” Journal of Machine Learning Research, vol. 22, no. 110, pp. 1–8, 2021.",
  "V. M. A. Souza, D. M. dos Reis, A. G. Maletzke, and G. E. A. P. A. Batista, “Challenges in benchmarking stream learning algorithms with real-world data,” Data Mining and Knowledge Discovery, vol. 34, no. 6, pp. 1805–1858, 2020.",
  "R. Elwell and R. Polikar, “Incremental learning of concept drift in nonstationary environments,” IEEE Trans. Neural Networks, vol. 22, no. 10, pp. 1517–1531, 2011.",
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
