// Builds paper/AMDA_Research_Paper_v4.docx (shorter, simpler version of v3) from the experiment results (experiments/results: paper_v2, benefit_gate_v1, real_streams_v1)
// and the figures. Tables are generated from the CSVs, so their numbers cannot drift from the runs.
// Run: NODE_PATH=<dir with docx-js>/node_modules node paper/build_paper_v4.js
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
const OUT = path.join(ROOT, "paper/AMDA_Research_Paper_v4.docx");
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
const reuseC = (k) => Number(costs.costs[k].REUSE).toFixed(2);

ABSTRACT(`A machine-learning model that works well today can fail tomorrow because the data has changed. Most maintenance systems respond in one way: they retrain when an alarm rings or a fixed time has passed. This ignores two questions, namely whether the change did any harm and whether a cheaper action would be enough. We present AMDA, an MLOps platform that chooses between four actions: SKIP, REUSE of an older model, UPDATE and RETRAIN. AMDA counts a benefit only when labelled data shows it with 95% confidence, and it subtracts the measured cost of the action. A new model goes live only after a statistical check, called the gate, and human approval. We first tested an initial policy on the ELEC2 stream and seven synthetic scenarios (920 runs). When only the concept changed, it beat drift-triggered retraining by 0.228 macro-F1, but on ELEC2 its gate rejected useful models. We then revised the policy and compared it with 14 alternatives on six real streams (1,690 runs), under a rule fixed in advance. The revised policy was better than its first version, a static model and retraining triggered by ADWIN, DDM or Page–Hinkley. It was not better than simple loss-triggered retraining without a gate, and Adaptive Random Forest was more accurate on at least five streams. The main lesson is that the design of the gate matters as much as the decision rule.`);
KEYWORDS("concept drift · MLOps · model maintenance · model reuse · adaptive learning · bootstrap · model validation · data streams");

// ================================================================ 1 Introduction
add(H1("1. Introduction"));
add(P("A machine-learning model learns from past data, but it is used on new data. If the two are alike, the model keeps working. In practice they slowly, or suddenly, become different. Customers change their habits, prices move, sensors are replaced and seasons pass. When the link between the inputs and the correct answer changes over time, we speak of *concept drift* [12]–[14]. A model that nobody maintains then makes more and more mistakes, often without any visible error."));
add(P("Companies therefore watch their models and retrain them. The field that organises this work is called MLOps, short for machine learning operations [15], [16]. Yet the decision itself is usually very simple. The system retrains on a fixed schedule, or it retrains when a drift detector raises an alarm. In both cases there is one trigger and one possible answer."));
add(P("This simple approach has two problems. The first is that *drift is not the same as harm*. The input data can change a lot while the model stays correct, so retraining is a waste. The opposite also happens: the inputs look the same but the correct answers have changed. An alarm that only looks at the inputs cannot see this [14]. The second problem is that *retraining is not the only answer*. If an old situation returns, a model that was used earlier may already be the best one [6], [7]. Some models can be updated with a little new data instead of being trained again [9], [11]. Sometimes the best decision is to do nothing [3], [8]."));
add(P("There is also a third point that is easy to miss. A newly trained model is not always better than the old one, especially when it was trained on a small amount of recent data. Something must check the new model before it replaces the old one. This check can make mistakes too. If it is too loose, bad models go live. If it is too strict, good models are thrown away. Few studies measure how often each mistake happens."));
add(P("In this paper we present AMDA (Adaptive Model Drift-Aware MLOps). AMDA treats model maintenance as a decision that must be supported by evidence. After each batch of data it chooses one of four actions: **SKIP** (keep the current model), **REUSE** (bring back an older model), **UPDATE** (adjust the current model with new data) or **RETRAIN** (train a new model). The choice is made by a fixed rule, so the same evidence always gives the same decision. AMDA is a working platform, not only a simulation: monitoring, decisions, human approval, model checks and promotion are all recorded steps."));
add(P("Our contributions are:"));
add(NUM("**A decision rule with four actions.** The benefit of an action comes only from performance measured on labelled data, and only the part that we can claim with 95% confidence is counted. The cost of each action is measured, not guessed (Sections 4.4 and 4.5)."));
add(NUM("**A drift score with calibrated limits.** The limits show how large the score becomes by chance when there is no drift, for the actual amount of data (Section 4.3)."));
add(NUM("**Safe reuse of older models.** An older model may return only if the current data looks like the data it was trained on and if it is measurably better now (Section 4.3)."));
add(NUM("**Learning from past actions.** The platform checks how much each earlier action really helped and uses this to correct later estimates (Section 4.7)."));
add(NUM("**An open evaluation in two studies.** We report wins and losses against drift detectors, simple retraining rules and online learners on six real streams. The rule for claiming a win was fixed before the runs (Sections 5 and 6)."));
add(P("The results are mixed, and we report them that way. AMDA is better than retraining on common drift detectors. It is not better than a simple rule that retrains whenever the model has clearly become worse, and a strong online learner is more accurate on most streams. We also show why: on streams with many classes, the check before promotion often had too little data to decide, and it then kept a model that was already failing."));
add(P("Section 2 reviews related work and Section 3 defines the problem. Section 4 explains the method, Section 5 the experiments and Section 6 the results. Section 7 discusses what they mean, Section 8 lists the limitations and Section 9 concludes."));

// ================================================================ 2 Related work
add(H1("2. Related Work"));
add(P("We group earlier work by the question it answers: what drift is, how to detect it, how models can adapt by themselves, when to retrain, when to reuse an old model, and how to run all this in production. After each group we state what is still missing."));
add(H2("2.1 Understanding Concept Drift"));
add(P("Gama et al. [12] give a broad survey of learning under drift. They describe drift as a change over time in the relation between the input data and the target, and they group the existing strategies for handling it. Lu et al. [13] review more than 130 publications and divide the field into three parts: detecting drift, understanding it and adapting to it. Webb et al. [14] point out that most descriptions of drift are only qualitative, and they propose formal definitions and measures for its different types."));
add(P("Two ideas from this work matter most for us. First, a change in the inputs, P(x), is different from a change in the correct answers, P(y|x). Only the second one always changes what the model should learn. Second, drift can be sudden, gradual or recurring, and each type may need a different response. These surveys explain the problem well. They do not say how a running system should choose between several possible actions when each one has a cost."));
add(H2("2.2 Detecting Drift"));
add(P("The most common detectors watch the errors of the deployed model. The Page–Hinkley test, based on the work of Page [29], signals when the average error moves away from its past level. DDM [27] signals when the error rate rises clearly above its best earlier value. EDDM [28] looks at the distance between two errors, which helps when drift is slow. ADWIN [26] keeps a window of recent data and drops the old part when the two parts of the window differ. These methods are fast and well tested. However, a detector only says that something has changed. It does not say how much is lost, what to do next, or whether a new model would be better."));
add(P("All of these detectors need the correct labels. Komorniczak and Ksieniewicz [4] argue that labels are often costly, late or missing, and they detect drift without them by using the outputs of an untrained neural network. This solves a real problem, but it has a natural limit: without labels we can see that the data changed, not that the model became worse. Yang et al. [5] take another route. Their tool DriftVis shows the drift and its effect on accuracy to a human analyst. It helps people to understand and correct drift, but it does not decide for them."));
add(H2("2.3 Models That Adapt by Themselves"));
add(P("Online learners do not wait for a decision. They change a little after every new row. The Hoeffding Adaptive Tree [32] places change detectors inside a decision tree and replaces branches that no longer fit. Leveraging Bagging [31] trains a group of models with more randomness and replaces a weak member when change is found. Adaptive Random Forest [30] does the same with the trees of a forest and is a strong standard method for data streams."));
add(P("Other studies compare types of learning. Ayoub et al. [10] predict network traffic after failures. Their liquid neural networks adapt without retraining and do better than incremental learning when the traffic changes strongly. Poray et al. [11] study updates in two cases from semiconductor production. Sliding windows that include older labelled data worked best, but the best exact setting was different in each case."));
add(P("Self-adapting models can be very accurate. Their weakness is control. The model that answers today is not the model that was approved yesterday, so there is no fixed version to test, approve or restore. In areas where each change must be explained, this can be a serious problem."));
add(H2("2.4 Deciding When to Retrain"));
add(P("Several recent papers are close to our work. Katalay et al. [1] combine several statistical tests so that a classifier in the cloud is retrained only when the data has changed enough. The authors note that false alarms can still cause needless retraining, and they name better cost models as future work. Shakhovska and Pukach [2] go one step further. They compute a severity score and use it to choose between doing nothing, a small update and full retraining. This is the nearest idea to our set of actions. The choice, however, depends on how much the data changed and not on how much the model lost, and the current version handles only continuous variables."));
add(P("Mahadevan and Mathioudakis [3] put cost at the centre. Their algorithm, Cara, compares the cost of an outdated model with the cost of retraining. In their tests it was more accurate than drift detectors while retraining less often. The decision has only two options, to retrain or to keep the model. Kanda et al. [8] compare periodic and detector-based retraining with probabilistic models of the maintenance cost, using numerical examples."));
add(P("Dasari [9] presents a large study with 3,933 runs and includes limited budgets and delays. Its main message is important for us: in its tests with a linear online learner that learned after every row, the retraining policy made almost no practical difference. Without such learning the policy mattered a great deal, and plain periodic retraining beat the methods that react to drift under sudden and gradual change. This shows that a new policy must be tested against simple rules and not only against drift detectors. We follow this advice."));
add(H2("2.5 Reusing Older Models"));
add(P("When a situation returns, the old knowledge becomes useful again. Gunasekara et al. [6] survey methods for such recurring drift and show how many of them store earlier models. Majidi et al. [7] bring the idea to MLOps. Their tool SimReuse stores trained models and uses them again for data with a similar distribution, which avoids much retraining on five time-series datasets. In this approach similarity decides which model is used. A similar input distribution does not prove that the old model is still correct, because the correct answers may have changed. AMDA therefore asks for both: similar data, and a gain that is measured on labels."));
add(H2("2.6 Running Models in Production"));
add(P("Sculley et al. [15] show that the model is only a small part of a real machine-learning system and that the rest creates long-term maintenance work. Kreuzberger et al. [16] describe the principles, roles and parts of MLOps, including monitoring, versioning and repeated training. This work tells us which steps a good system should have. It leaves open which statistical evidence should be required before one model replaces another."));
add(P("Testing is a further problem. Souza et al. [34] point out that public real streams with drift are rare and that authors use different data and procedures, so published results are hard to compare. They offer a collection of real streams, some with known changes. We use three of them."));
add(H2("2.7 Research Gaps"));
add(P("Table 1 compares the closest studies with AMDA. Four gaps remain. (1) The size of the drift is often used in place of the harm it causes. (2) Most systems choose only between retraining and not retraining. (3) The step from a trained model to a live model is rarely tested with statistics, and its mistakes are rarely counted. (4) New policies are often not compared with very simple rules. AMDA is designed around the first three gaps, and our second study addresses the fourth."));
add(TCAP("**Table 1.** Closest studies: what drives the decision, which actions are possible, and what differs in AMDA."));
add(table(["Study", "What drives the decision", "Possible actions", "Difference in AMDA"], [
  ["Katalay et al. [1]", "Several drift tests", "Retrain or keep", "Drift alone is never a reason to act"],
  ["Shakhovska & Pukach [2]", "Severity of the drift", "Keep, update, retrain", "Measured loss decides; older models can return"],
  ["Mahadevan & Mathioudakis [3]", "Cost of an old model against cost of retraining", "Retrain or keep", "Four actions, each with its own measured cost"],
  ["Komorniczak & Ksieniewicz [4]", "Drift without labels", "None (detection only)", "Without labels the platform records drift but does not act on it"],
  ["Yang et al. [5]", "A human analyst", "None (visual support)", "The system proposes an action and a person approves it"],
  ["Majidi et al. [7]", "Similarity of the data", "Reuse or retrain", "Reuse also needs a measured gain"],
  ["Kanda et al. [8]", "Schedule or detector", "Retrain or keep", "Both rules are tested as baselines"],
  ["Dasari [9]", "Schedule, error limit or ADWIN", "Retrain or keep", "Adds reuse and a check before promotion"],
], [2250, 2500, 1910, 2700], { size: 17, leftAll: true }));

// ================================================================ 3 Problem
add(H1("3. Problem Formulation"));
add(P("Data arrives in batches B_t = (X_t, y_t), where t = 1, …, T is the batch number. X_t holds n_t rows with d features, and y_t holds the correct labels from K classes. The labels become known only after the model has made its predictions."));
add(P("The model that is live at batch t is called the *champion*, f_t. With it we store its training data, called the reference R_t, and its macro-F1 on test data it has not seen, F̂_t. Models that were champions earlier are kept in an *archive* 𝒜_t together with their own references. A new model that wants to replace the champion is called a *candidate*."));
add(P("When the labels of batch t are known, a policy π looks at the evidence z_t and chooses one action:"));
add(EQ(["a", sub("", "t"), " = π", rb(sub("z", "t")), " ∈ ", cb("SKIP, REUSE, UPDATE, RETRAIN")], "action"));
add(P("Every action except SKIP creates a candidate. If the candidate passes the checks, it becomes the champion for the next batch. If not, the old champion stays. Each action has a cost c(a), and SKIP costs nothing."));
add(P("We measure performance with macro-F1. It computes the F1 score of each class and takes the average, so a rare class counts as much as a common one. The score is always measured *before* the labels are used for learning [18]:"));
add(EQ([sub("F1", "t"), " = MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "preq"));
add(P("A good policy keeps this score high and the cost low. We write both goals as one number:"));
add(EQ(["J", rb("π"), " = ", frac("1", "T"), sum("t=1", "T", ["[", sub("F1", "t"), " − η c", rb(sub("a", "t")), "]"])], "objective"));
add(P(`Here η says how much macro-F1 one unit of cost is worth. We use η = 0.05, which is the same exchange rate that the decision rule uses (Section 4.5). In words, one full retraining is worth 0.05 macro-F1 on one batch. A higher J is better.`));
add(P(`Nobody can maximise (${eq.objective}) directly, because future batches are unknown. AMDA therefore solves a smaller problem at every batch: which action is worth its cost, judging only by the data that has already arrived? This gives three requirements. The decision must use only past and present data. It must take into account that a score measured on a few hundred rows is uncertain. And it must be safe when evidence is missing, which means that AMDA keeps the current model if it cannot show that a change would help. We call this last rule *fail-closed*. Section 7 shows that this safe choice also has a price.`));
add(P("Table 2 lists the symbols that are used most often."));
add(TCAP("**Table 2.** Main symbols."));
add(table(["Symbol", "Meaning"], [
  ["B_t = (X_t, y_t), n_t", "Batch t, its features, labels and number of rows"],
  ["f_t, R_t, F̂_t", "Champion, its reference data and its macro-F1 on unseen test data"],
  ["𝒜_t; f_k, R_k", "Archive of earlier champions; archived model k and its reference"],
  ["s_j, D_t; θ₁, θ₂", "Drift of feature j, drift score of the batch; calibrated limits"],
  ["Δ_t", "Loss of the champion: how far its macro-F1 fell on batch t"],
  ["G_{t,k}", "Gain of archived model k over the champion on batch t"],
  ["LB_{0.95}(·)", "Lower 95% confidence bound from the bootstrap"],
  ["b_t(a), U_t(a), c(a)", "Benefit, utility and cost of action a"],
  ["λ, τ", "Cost weight (0.5) and loss that counts as severe (0.10)"],
  ["ρ_t(a)", "Share of the predicted benefit that action a may claim"],
], [2600, 6760], { leftAll: true }));

// ================================================================ 4 Method
add(H1("4. Proposed Methodology"));
add(H2("4.1 Overview"));
add(P("AMDA works in two phases (Fig. 1). In the first phase the user uploads data and chooses the column to predict. The platform cleans the data, trains a model and stores it as the first champion. In the second phase the same loop runs for every new batch: measure, decide, approve, execute, check and record. Algorithm 1 shows the steps."));
add(figure(path.join(FIG, "fig1_amda_workflow_v4.png"), 6.2, "**Fig. 1.** AMDA from start to end. A: the first phase, which creates the first champion. B: the loop that runs for every batch. The figure shows the revised policy (Section 4.7). Only measured performance can create a benefit; the language model explains decisions but cannot make them."));
add(algorithm("**Algorithm 1.** One round of AMDA for batch t.", [
  "Predict the batch with the champion f_t and record its macro-F1.",
  "Compute the drift score D_t, its severity and the change in missing values.",
  "If the share of missing values of any feature changed by 0.40 or more, return SKIP.",
  "Start with the list of possible actions ℱ = {SKIP}.",
  "If labels are available, measure the loss Δ_t and its bootstrap bound. Add RETRAIN if there are at least 50 labelled rows and two classes. Add UPDATE if the model type supports it and there are at least 30 labelled rows.",
  "For each archived model, measure its distance to the batch and its gain. Add REUSE if at least one model qualifies.",
  "Compute the utility of every action in ℱ and choose the highest. If it is not above zero, return SKIP.",
  "Ask a person for approval, then run the action. This gives a candidate g.",
  "Compare g with f_t in the gate. If g passes, archive f_t and make g the champion.",
  "When the next labels arrive, compare g with f_t again and update the recovery share ρ of this action.",
]));
add(H2("4.2 Data Preparation and the First Model"));
add(P("Uploaded files are stored with a unique fingerprint, so every model can be traced back to its exact data. Duplicate and empty rows are removed. Missing numbers are filled with the median and missing categories with the most frequent value. Numbers are then scaled and categories are turned into codes. All these steps are learned from the training part only and then applied unchanged to all other data, so that no information leaks from the test data. The data is split into 70% training, 10% validation and 20% test."));
add(P("The user can choose between a Random Forest [20] (the default), Gradient Boosting, Logistic Regression, a Decision Tree and an SGD classifier, which is a linear model that can be updated step by step. All come from scikit-learn [23]. The settings of the model, except for SGD, are chosen once by grid search with five-fold cross-validation on the training part (Table A1). Later retraining uses the same settings again, which keeps it fast."));
add(P("The first model becomes champion only if it is clearly better than guessing. Its macro-F1 must be above that of random guessing with the class shares of the training data, with a 95% bootstrap interval that stays above zero. We tested this check on 40 datasets of pure noise: only 0% to 2.5% of the models passed. With an earlier check, which compared the model with always guessing the largest class, 65% to 68% had passed. Appendix A gives the formula."));

add(H2("4.3 Collecting the Evidence"));
add(P("**How much has the data changed?** For every feature we compare the reference data with the new batch using three distances. The Kolmogorov–Smirnov distance (KS) is the largest gap between the two cumulative distributions. The Wasserstein distance (W) tells how far the values have moved. The Jensen–Shannon distance (JS) [21] compares the two histograms. Each lies between 0 and 1. We combine them into one score per feature and take the average over all d features:"));
add(EQ([sub("s", "j"), " = 0.4 ", sub("KS", "j"), " + 0.3 ", sub("W", "j"), " + 0.3 ", sub("JS", "j"), ",       ", sub("D", "t"), " = ", frac("1", "d"), sum("j=1", "d", sub("s", "j"))], "severity"));
add(P("Three distances are used because each sees a different kind of change. The weights are fixed values. They have no influence on the benefit of an action, since drift is never counted as a benefit."));
add(P("**Is this change larger than chance?** Two samples from the same source are never exactly equal, and small samples differ more. A fixed limit would therefore be too strict for small batches and too loose for large ones. AMDA draws 300 pairs of random samples without drift, with about the same sizes as the reference and the batch, and computes the score for each pair. The 95th and 99th percentiles of these scores become the limits:"));
add(EQ([sub("θ", "1"), " = ", sub("Q", "0.95"), rb(cb(sup("s", "(m)"))), ",     ", sub("θ", "2"), " = ", sub("Q", "0.99"), rb(cb(sup("s", "(m)")))], "theta"));
add(P("Drift is called *low* below θ₁, *moderate* between the limits and *high* above θ₂. This label is shown to the user and is used in the check for REUSE. It does not trigger a retraining."));
add(P("**Has the model become worse?** With labels we can answer this directly. The loss of the champion is the difference between its stored test score and its score on the new batch:"));
add(EQ([sub("Δ", "t"), " = ", sub("F̂", "t"), " − MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "degradation"));
add(P("One batch gives only an estimate of this loss. To see how certain it is, we use the *bootstrap* [19]. We draw rows from the batch at random, with repetition, compute the loss again, and repeat this 1,000 times. The 5th percentile of the 1,000 values is the lower bound:"));
add(EQ([sub("LB", "0.95"), rb(sub("Δ", "t")), " = ", sub("Q", "0.05"), rb(cb([subsup("Δ", "1", "*"), ", …, ", subsup("Δ", "1000", "*")]))], "bootstrap"));
add(P("We can then say with 95% confidence that the true loss is at least this large. AMDA uses this careful number instead of the average. A loss that could be bad luck in one batch does not start a retraining."));
add(P("**Would an older model do better?** For every archived model k we compute two numbers: its distance D_{t,k}, which is the drift score between its own reference data and the new batch, and its gain G_{t,k} over the champion:"));
add(EQ([sub("G", "t,k"), " = MacroF1", rb([sub("y", "t"), ", ", sub("f", "k"), rb(sub("X", "t"))]), " − MacroF1", rb([sub("y", "t"), ", ", sub("f", "t"), rb(sub("X", "t"))])], "regime"));
add(P("An older model qualifies for REUSE only if three conditions hold: it uses the same features and classes, its distance is below θ₁, and its gain is at least 0.01. The gain also gets a bootstrap bound. Both models are tested on the same random rows, so that the bound describes the difference between them."));

add(H2("4.4 The Decision Rule"));
add(P("**Which actions are possible?** SKIP is always possible. RETRAIN needs at least 50 labelled rows and two classes. UPDATE needs at least 30 labelled rows and a model type that supports it. REUSE needs a qualified older model. If a feature suddenly has many more or many fewer missing values (a change of 0.40 or more), only SKIP remains, because the data itself may be broken. If there are no labels, RETRAIN and UPDATE are removed as well. We write the set of possible actions as ℱ_t."));
add(P("**What does an action bring?** The benefit is always a lower confidence bound of something that was measured:"));
add(EQ([sub("b", "t"), rb("a"), " = ", sub("LB", "0.95"), rb(sub("Δ", "t")), " for RETRAIN and UPDATE;   ", sub("b", "t"), rb("REUSE"), " = ", sub("max", "k"), " ", sub("LB", "0.95"), rb(sub("G", "t,k")), ";   ", sub("b", "t"), rb("SKIP"), " = 0"], "benefit"));
add(P("RETRAIN and UPDATE can win back at most what was lost, so their benefit is the loss. REUSE has already been tested on the batch, so its benefit is the measured gain. The drift score does not appear here."));
add(P("**Is it worth the cost?** The utility compares benefit and cost, and the action with the highest utility is chosen:"));
add(EQ([sub("U", "t"), rb("a"), " = ", frac([sub("b", "t"), rb("a")], "τ"), " − λ c", rb("a"), ",       ", sub("a", "t"), " = ", sub("arg max", ["a ∈ ", sub("ℱ", "t")]), " ", sub("U", "t"), rb("a")], "utility"));
add(P("The value τ = 0.10 is the loss that we call severe, and λ is the weight of the cost. If two actions are equal, the milder one wins, in the order SKIP, REUSE, UPDATE, RETRAIN. SKIP has a utility of zero, so any other action must be above zero. This leads to a simple rule:"));
add(PROP("Break-even rule.", "An action other than SKIP can be chosen only if its benefit is larger than λτc(a), which is 0.05 c(a) in macro-F1."));
add(P("For RETRAIN the limit is 0.05: AMDA retrains only if it is 95% certain that the champion has lost more than 0.05 macro-F1. For cheaper actions the limit is lower. It is 0.038 for updating an SGD model, and between 0.009 and 0.047 for REUSE, depending on the model type. The rule also shows that UPDATE always wins against RETRAIN if both are possible and UPDATE is cheaper, because their benefit is the same. A second property follows directly: without labels and without a qualified older model, the answer is always SKIP. Appendix A gives the proofs."));

add(H2("4.5 Measuring the Cost"));
add(P("Many systems simply assume that, for example, an update costs half as much as a retraining. We measured it. For each model type we ran every action from start to end on every batch of two streams and recorded the processor time. The cost of an action is its time divided by the time of a retraining on the same batch:"));
add(EQ(["c", rb("a"), " = ", sub("median", "t"), " ", frac([sub("T", "t"), rb("a")], [sub("T", "t"), rb("RETRAIN")]), ",     c", rb("RETRAIN"), " = 1,   c", rb("SKIP"), " = 0"], "cost"));
add(P(`The time includes training or loading the model, predicting, and running the gate. Table 3 shows the results. For large models REUSE is cheap: it costs ${reuseC("rf")} of a retraining for the Random Forest and ${reuseC("gb")} for Gradient Boosting. For small models that train in milliseconds, all actions cost almost the same, because the fixed work around the training takes most of the time.`));
add(TCAP("**Table 3.** Measured cost of each action relative to RETRAIN: median over batches, with the middle half of the values in brackets."));
add(costTable());
add(P("We checked the measurement in several ways. Repeated measurements agreed (typical variation 0.9–4.3%). A task made four times larger took four times as long, with an error of 3.3%. One check failed: we had expected the time to grow in proportion to the batch size, and for 8 of 11 actions it did not. The reason is the fixed work that every action needs. A formula with a fixed part, fitted afterwards, explains the times well (R² ≥ 0.984). The costs therefore depend on the machine and the batch size and should be measured again when these change."));
add(P("The weight λ also follows from a clear requirement: a retraining should be chosen only when the loss is above 0.05, the value that our protocol calls moderate. With τ = 0.10 this gives λ = 0.05 / 0.10 = 0.5."));

add(H2("4.6 Running the Action and Checking the Result"));
add(P("**RETRAIN** trains a new model on 80% of the labelled rows of the batch and keeps 20% for the check. Older data is left out on purpose, because returning to an older situation is the task of REUSE. **UPDATE** continues the training of the current model with the same 80%. **REUSE** loads the older model with the highest lower bound of its gain. **SKIP** changes nothing, but it records the reason, for example “stable”, “drift without harm” or “not enough evidence”."));
add(P("The candidate then has to pass the *gate*. Candidate and champion are tested on the same rows that neither was trained on; for REUSE this is the labelled batch. The initial gate asks for a real improvement:"));
add(EQ(["ΔF = MacroF1", rb("candidate"), " − MacroF1", rb("champion"), " ≥ 0.01     and     ", sub("Q", "0.025"), rb(cb(sup("ΔF", "*"))), " > 0"], "gate_gain"));
add(P("The second part means that the improvement is also positive at the lower end of its 95% bootstrap interval. In addition, accuracy may not fall by more than 0.01, and macro precision and the recall of each class may not fall by more than 0.03. The test needs at least 20 rows and at least 5 rows of every class. If any condition fails, the champion stays. If all hold, the candidate takes over in a single step and the old champion moves to the archive."));

add(H2("4.7 The Revised Policy (AMDA-R)"));
add(P("Our first study (Sections 6.1 to 6.3) showed two weaknesses. The policy assumes that a retraining wins back the whole loss, and the gate rejects many candidates that would have been better on the next batch. We therefore changed these two parts and nothing else. The result is called AMDA-R, and it is the version that the platform now runs."));
add(P("**Learning from past actions.** After every action, the candidate and the old champion are compared again on the next labelled batch, even if the gate stopped the candidate. For the past action number i, let p_i be the predicted benefit and g_i the gain that was really reached. The share of the predicted benefit that action a may claim in future is"));
add(EQ([sub("ρ", "t"), rb("a"), " = min", cb(["1, max", cb(["0, ", frac([sub("m", "0"), "τ + ", sum("i", "", [sub("w", "i"), " ", sub("g", "i")])], [sub("m", "0"), "τ + ", sum("i", "", [sub("w", "i"), " ", sub("p", "i")])])])]), ",     ", sub("w", "i"), " = ", sup("γ", ["t − ", sub("t", "i")])], "rho"));
add(P(`and the benefit b_t(a) in (${eq.utility}) is multiplied by it. The idea is simple. If retraining brought only half of what was promised, the platform needs twice the loss before it retrains again. At the start ρ is 1, which is the initial rule. The weight w_i becomes smaller for an action whose result was measured at an older batch t_i, and m_0 says how strongly the starting value counts.`));
add(P("**A simpler gate.** The revised gate looks only at macro-F1. It keeps both conditions on the improvement and the minimum number of rows. The limits on accuracy, precision and recall are still computed and shown to the person who approves, but they no longer block a candidate."));
add(P("We chose the gate and the values m_0 = 3 and γ = 0.98 from 5 benefit settings and 6 gates in 1,440 runs. These runs used only the first 65 batches of ELEC2 and random seeds that appear nowhere else in this paper."));

add(H2("4.8 The Platform"));
add(P("The method runs in a web platform with a FastAPI back end, a React front end, a PostgreSQL database (Supabase) and MLflow for tracking. Four services handle the loop. The monitoring service measures a batch. The decision service checks the stored evidence and applies the rule. The execution service runs an approved action. The champion service applies the gate and switches the model. If evidence is missing or a file cannot be read, the service records a SKIP or an error; it never fills in a guessed value. Each decision is stored with its evidence, approval and result, so it can be traced later."));
add(P("For a closer look at one data window, the same steps are also available as a LangGraph [25] workflow (Table A2). A language model can write a short explanation of a decision in plain words. It receives the finished decision as input, and no part of the program sends its answer back to the rule or the gate. AMDA is therefore not controlled by a language model."));

// ================================================================ 5 Setup
add(H1("5. Experimental Setup"));
add(H2("5.1 Research Questions"));
add(P("The evaluation is organised around five questions:"));
add(BUL("**RQ1.** Does a decision based on measured loss work better than drift-triggered or periodic retraining?"));
add(BUL("**RQ2.** Which parts of AMDA (reuse, cost, gate) make a difference?"));
add(BUL("**RQ3.** Do the results depend on the exact cost values?"));
add(BUL("**RQ4.** Is the revised policy better than the initial one on data that was not used to design it?"));
add(BUL("**RQ5.** How does the revised policy compare with drift detectors, simple rules and online learners on real streams?"));
add(H2("5.2 Datasets"));
add(P("**ELEC2** [17] is a well-known stream from the electricity market of New South Wales, Australia. The task is to say whether the price goes up or down compared with the average of the last 24 hours. It has 45,312 half-hourly records and no missing values. We use seven features and leave out the date, because it only counts upwards and would look like drift in every batch. The first four weeks train the first champion, and the other 130 weeks are the batches. The share of “up” labels changes a lot from week to week, and the feature distributions at the end differ clearly from those at the start (Figs. A1–A3). This makes ELEC2 a hard and useful test."));
add(P("**Five more real streams** are used in the second study (Table 4). *Weather* [35] has daily measurements and asks whether it rained. *Airlines*, taken like ELEC2 from OpenML [22], asks whether a flight is late. The three *INSECTS* streams [34] contain sensor readings of flying insects from six classes, recorded while the temperature changed suddenly, slowly or in a repeating pattern. Rows are used in their original order, and an incomplete last batch is dropped. Some INSECTS batches do not contain all six classes."));
add(TCAP("**Table 4.** Real data streams."));
add(streamTable());
add(P("**Seven synthetic scenarios** let us test cases where the truth is known (Table 5). Each has five random features. A linear rule, called concept A, sets the label, and 5% of the labels are flipped as noise. In concept B two of the weights change their sign, so the same inputs lead to different answers. Each scenario has 2,000 rows for the first training and 40 batches of 500 rows."));
add(TCAP("**Table 5.** Synthetic scenarios (the change comes at batch 20 unless stated)."));
add(table(["Scenario", "What changes", "What a good policy should do"], [
  ["S1 stable", "Nothing", "Always SKIP"],
  ["S2 covariate", "Two features shift by +1; the concept stays the same", "Notice the shift; act only if performance falls"],
  ["S3 prior", "The share of the positive class becomes 0.80", "Act only if performance falls"],
  ["S4 concept", "Concept A becomes B; the inputs stay the same", "See the loss in the labels and adapt quickly"],
  ["S5 recurring", "A (batches 0–12), B (13–25), A again (26–39)", "Adapt to B, then reuse the model for A"],
  ["S6 transient", "Concept B in batches 20 and 21 only", "Avoid lasting damage and return to A"],
  ["S7 gradual", "Slow change from A to B over batches 10–30", "Follow the change at a reasonable cost"],
], [1700, 4060, 3600], { leftAll: true }));
add(H2("5.3 Compared Methods"));
add(P("Table 6 lists all methods. The first study compares the initial policy A0 with versions of itself that lack one part and with four simple baselines. The second study compares the revised policy AMDA-R with 14 alternatives: A0, the baselines B0 to B4, B4 with our revised gate, four drift detectors and three online learners. The detectors and online learners come from the River library, version 0.27.0 [33], with their default settings."));
add(TCAP("**Table 6.** Compared methods. Unless stated otherwise, new models go live without a gate."));
add(table(["Name", "What it does"], [
  ["A0; AMDA-R", "Initial policy (Sections 4.3–4.6); revised policy (Section 4.7), both with their own gate"],
  ["A1; A2; A0NG", "A0 without REUSE; A0 without cost (λ = 0); A0 without the gate"],
  ["B0 static", "Never changes the model"],
  ["B1 periodic", "Retrains every five batches"],
  ["B2 drift-triggered", "Retrains when the drift score is moderate or high"],
  ["B3 always update", "Updates the model on every batch (SGD only)"],
  ["B4 loss-triggered", "Retrains when the lower 95% bound of the loss is above 0.05"],
  ["B4 with revised gate", "B4, but each new model must pass the gate of AMDA-R"],
  ["ADWIN, DDM, EDDM, Page–Hinkley", "Retrain on the batch in which the detector signals an increase in errors; the detector is then reset"],
  ["ARF, HAT, LB", "Adaptive Random Forest, Hoeffding Adaptive Tree and Leveraging Bagging: learn from every row after its batch has been predicted"],
], [2700, 6660], { leftAll: true }));
add(P("Two learners are used. The Random Forest (RF) is the default of the platform and cannot be updated, so UPDATE is not available for it. The SGD classifier can be updated. The platform decides on updates but does not yet run them, so in the experiments our test program runs them."));
add(H2("5.4 Test Procedure and a Rule Fixed in Advance"));
add(P("Every method sees the batches in their real order. It first predicts a batch and gets its score. Only then does it see the labels and may act, so an action can help only from the next batch on [18]. All methods get the same data, the same default model settings (no grid search) and the same random seeds. In the experiments every proposal is approved automatically, because we want to test the policy and not a person."));
add(P("The work has three steps. **Study 1** tests A0 and its parts on ELEC2 and the synthetic scenarios (920 runs, five seeds). **The held-out test** compares AMDA-R with A0 on the second half of ELEC2, batches 65 to 129, and on 20 new seeds of each synthetic scenario (2,465 runs). **Study 2** freezes AMDA-R and compares it with all alternatives on the six real streams and the synthetic scenarios with five further seeds (1,690 runs)."));
add(P("For Study 2 we wrote down the streams, methods, measures and a decision rule before the runs. *AMDA-R is called better than another method, for a given learner, only if its J is higher on at least four of the six real streams and its average rank is also better.* We did not tune anything on the new streams. During the runs we found two programming errors in the handling of missing classes. We corrected them before looking at any score and repeated all affected runs."));
add(H2("5.5 Measures and Statistics"));
add(P("The main measure is the average macro-F1 over all batches. The cost C is the sum of the measured costs of all actions. An action also counts if the gate stopped the candidate, because the work was done. A cost of 1 therefore equals one retraining. The two are combined as in Section 3:"));
add(EQ([sup("F", "‾"), " = ", frac("1", "T"), sum("t=1", "T", sub("F1", "t")), ",       C = ", sum("t=1", "T", ["c", rb(sub("a", "t"))]), ",       J = ", sup("F", "‾"), " − 0.05 ", frac("C", "T")], "metrics"));
add(P("Online learners have no comparable cost, so we compare them only on macro-F1. *Recovery time* is the number of batches after a change until the score is back within 0.05 of its earlier level for two batches in a row."));
add(P("We also count the mistakes of the gate. A *false rejection* is a stopped candidate that would have been better than the old champion on the next batch. A *false promotion* is an accepted candidate that was worse there. Each rate is a share of all candidates that were really better, or really worse."));
add(P("In Study 1 the differences between A0 and another method are computed seed by seed and reported with a 95% confidence interval (CI) based on the t-distribution. If the interval contains zero, we do not claim a difference. The result files also contain Wilcoxon tests [24] per batch, but we draw no conclusions from them, because neighbouring batches are not independent."));
add(H2("5.6 Reproducibility"));
add(P("The test programs call the same code for drift, bootstrap, decisions and the gate that the platform uses. Every run stores its settings, seeds and software versions. All tables in this paper are created directly from the result files. The experiments ran on an Apple M2 computer with 8 GB of memory; the first study took 2,797 seconds with seven parallel processes. Table A3 lists the software."));

// ================================================================ 6 Results
add(H1("6. Results and Analysis"));
add(P("Sections 6.1 to 6.3 study the initial policy A0. Sections 6.4 and 6.5 study the revised policy AMDA-R."));
add(H2("6.1 RQ1: Is Measured Loss a Better Signal than Drift?"));
add(P("**When only the concept changes, yes, and clearly.** In S4 the inputs stay the same but the correct answers change. The drift alarm of B2 never rings, so B2 stays at the level of the static model (0.600). A0 sees the loss in the labels, retrains about once and reaches 0.828 (Table 7, Fig. 2). The difference is +0.2279 (95% CI +0.2167 to +0.2391). Periodic retraining also recovers, but it needs 5.0 batches instead of 1.2 and costs 8.0 instead of 1.2. Its score is 0.771."));
add(TCAP("**Table 7.** Synthetic scenarios: average macro-F1 over five seeds, with the total cost in parentheses. B3 is possible only with SGD."));
add(synthBoth());
add(figure(path.join(RES, "fig_s4_concept_rf_timeseries.png"), 6.2, "**Fig. 2.** S4, where the concept changes at batch 20 (Random Forest, seed 42). B0 and B2 lie on top of each other, because the drift alarm never rings."));
add(P("**When an old situation returns, reuse helps.** In S5 the data goes from concept A to B and back to A. A0 trains a new model for B. When A returns, it brings back its first champion instead of training again (Fig. 3). It reaches 0.817. Periodic retraining reaches 0.761 and drift-triggered retraining 0.686."));
add(figure(path.join(RES, "fig_s5_recurring_rf_timeseries.png"), 6.2, "**Fig. 3.** S5, where concept A returns at batch 26 (Random Forest, seed 42). A0 trains a model for B and reuses its first champion when A comes back."));
add(P("**When nothing is wrong, A0 stays calm.** On the stable stream S1 it does nothing and scores 0.851. Periodic retraining falls to 0.833, because it replaces a good model with models trained on one small batch. In S3 A0 tries to retrain a few times, but the gate stops every candidate. Drift-triggered retraining puts its candidates live and ends 0.019 below A0."));
add(P("**A0 does not always win.** With slow drift (S7) and the Random Forest, periodic retraining scores 0.807 against 0.794 for A0, although this difference is not significant (−0.0139, 95% CI −0.0322 to +0.0044). With SGD, updating on every batch is better: 0.848 against 0.827. In S6, where the concept changes for only two batches, A0 ends at 0.825, about the same as the static model (0.826)."));
add(P("**On ELEC2 the picture changes.** Every method that adapts is far better than the static model, which scores 0.5770 with the Random Forest (Table 8). But A0 is not the best. It reaches 0.7261 at a cost of 108.0. Drift-triggered retraining reaches 0.7340 at a cost of only 68.0. The difference is small but clear (−0.0079, 95% CI −0.0130 to −0.0027). Periodic retraining scores about the same as A0 (0.7227) at a quarter of the cost (26.0). With SGD, updating on every batch is best (0.7421), while A0 reaches 0.7128 at a lower cost. The next section shows the reason. Fig. A4 shows one run in detail and Fig. A5 the share of each action. Tables A4 and A5 give all paired differences and recovery times."));
add(TCAP("**Table 8.** ELEC2 over 130 weekly batches: average over five seeds (macro-F1 with standard deviation). Retrain, Update and Reuse count the actions per run; Promoted and Rejected count the candidates that passed or failed the gate."));
add(elec2Both());

add(H2("6.2 RQ2: Which Parts of AMDA Matter?"));
add(P("**The gate has the largest effect, in both directions.** On ELEC2 with the Random Forest, A0 without its gate reaches 0.7449. This is the best result of all Random Forest policies, and it even costs less than A0 (93.1 against 108.0), because better models later need fewer repairs. The gate therefore costs A0 0.0188 macro-F1 (95% CI 0.0073 to 0.0302). Fig. 4 shows this trade-off."));
add(figure(path.join(FIG, "fig4_elec2_f1_vs_cost_v4.png"), 4.6, "**Fig. 4.** ELEC2 with the Random Forest: average macro-F1 against total cost. Bars show the standard deviation over seeds. The best place is the upper left corner."));
add(P("The records show what went wrong. Over the five seeds A0 tried 532 retrainings on ELEC2, and the gate stopped 246 of them. In 211 of these cases (85.8%) the reason was one of the limits on accuracy, precision or recall, and in 35 cases the improvement was not certain enough. The test set of the gate had only 68 rows. With so few rows a class can lose 0.03 recall because of one or two mistakes. ELEC2 changes every week, so a model trained on the latest week is often the better one for the next week, even if such a small test cannot prove it."));
add(P("In the synthetic scenarios the gate matters much less. In S3, where retraining does harm, A0 scores slightly higher with the gate (+0.0039), and in S7 slightly lower with the Random Forest (−0.0024). Both intervals contain zero, so we cannot claim an effect in either case."));
add(P("**Reuse helps when situations return.** In S5 A0 scores 0.817 with reuse and 0.811 without it (+0.0058, 95% CI +0.0029 to +0.0088). It also helps in S6. In the other scenarios the effect is small or zero, so reuse rarely does harm."));
add(P("**The cost term saves work.** Without it, A0 tries to retrain far more often on stable and shifted streams. The gate stops most of these candidates, and the accuracy does not improve. Table A6 gives all numbers."));

add(H2("6.3 RQ3: Do the Results Depend on the Cost Values?"));
add(P("We repeated A0 with half and double the weight λ, and with half and double the costs of UPDATE and REUSE (Table A7). With the Random Forest the results are stable. Changing the action costs leaves 99.6% of the decisions the same. Over all four changes, the winner changes in only 1 of 64 comparisons with the baselines."));
add(P("SGD is more sensitive, since its actions already cost almost as much as a retraining. If the costs are doubled, UPDATE becomes more expensive than RETRAIN (1.52), and 17.4% of the decisions change. Over all four changes, the winner changes in 9 of 96 comparisons, mostly where the methods were close anyway. The findings for changed concepts, returning situations and stable streams do not depend on the exact cost values."));

add(H2("6.4 RQ4: Is the Revised Policy Better on New Data?"));
add(P(`Table 9 compares both versions on data that we did not use to design the revision. AMDA-R has a higher J (${f4(held["AMDA|m3_g98|G2"].score)} against ${f4(held["AMDA|off|G1"].score)}) and a lower cost (${held["AMDA|m3_g98|G2"].cost.toFixed(2)} against ${held["AMDA|off|G1"].cost.toFixed(2)}). In no combination of stream and learner does it lose more than 0.001 macro-F1. Almost all of the gain comes from ELEC2.`));
add(TCAP("**Table 9.** Both policies on data that was not used to design the revision: averages over 16 combinations of stream and learner."));
add(heldTable());
add(P("The two changes do different things. The simpler gate alone already gives the same J. Learning from past actions lowers the cost further but does not raise J. The simpler gate also has a price: it stops fewer good models but lets more bad ones through. It therefore protects less than the first gate did."));

add(H2("6.5 RQ5: How Does AMDA-R Compare on Real Streams?"));
add(P("Table 10 shows the most important methods, and Tables A8 to A11 show all of them. We apply the rule from Section 5.4."));
add(TCAP("**Table 10.** Real streams: average macro-F1 over five seeds, with the total cost in parentheses. The last column is the average rank of J among all policies of the same learner (11 for RF, 12 for SGD); 1 is best. ARF is compared only on macro-F1. The seeds differ from those in Table 8."));
add(mainRealTable());
add(P(`**Against the first version: better.** AMDA-R has the higher J on all six streams with both learners. The gain is large on the INSECTS streams. On the recurring one it is ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1, 3)} macro-F1 with the Random Forest (95% CI ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1_low, 3)} to ${signed(pairOf("INSECTS_RECURRING", "rf", "AMDA_v1.2").d_f1_high, 3)}). On ELEC2, Weather and Airlines it is small, and the intervals contain zero.`));
add(P(`**Against drift detectors: mostly better.** The rule is met for ADWIN, DDM and Page–Hinkley with both learners. With the Random Forest AMDA-R wins on ${wins("rf", "ADWIN")}, ${wins("rf", "DDM")} and ${wins("rf", "PH")} streams, and with SGD on ${wins("sgd", "ADWIN")}, ${wins("sgd", "DDM")} and ${wins("sgd", "PH")}. For EDDM it is met with the Random Forest (${wins("rf", "EDDM")} streams) but not with SGD (${wins("sgd", "EDDM")}). ADWIN is better than AMDA-R on the INSECTS stream with sudden changes, with both learners.`));
add(P(`**Against simple rules without a gate: not better.** AMDA-R wins against loss-triggered (B4), drift-triggered (B2) and periodic retraining (B1) on only three of the six streams each, with both learners. B4 has the best average rank of all: ${rank("rf", "B4").toFixed(1)} and ${rank("sgd", "B4").toFixed(1)}, against ${rank("rf", REV).toFixed(1)} and ${rank("sgd", REV).toFixed(1)} for AMDA-R. With SGD, the rule is also not met for updating on every batch (B3) and for B4 with the revised gate.`));
add(P(`**Against online learners: less accurate.** Adaptive Random Forest has a higher macro-F1 on five of the six streams when AMDA-R uses the Random Forest, and on all six when it uses SGD. Its average is ${f3(rsMean("online", "ARF", "f1"))}, against ${f3(rsMean("rf", REV, "f1"))} and ${f3(rsMean("sgd", REV, "f1"))}.`));
add(P(`**On the synthetic scenarios** AMDA-R has the highest average J of all policies with both learners (${f3(rsMean("rf", REV, "score", SC))} and ${f3(rsMean("sgd", REV, "score", SC))}). Its lead over the second-best policy is at most 0.001, so we do not count this as a real advantage.`));

// ================================================================ 7 Discussion
add(H1("7. Discussion"));
add(H2("7.1 What the Results Mean"));
add(P("**Look at the loss, not only at the drift.** The results support our first idea. When drift and harm go apart, a policy that watches the inputs fails: it misses a real problem in S4 and reacts to a harmless change in S3. A policy that watches the loss gets both right. But we must be fair here. This advantage comes from using labels and not from the rest of AMDA. The simple rule B4 also uses the loss, and in S4 it does as well as AMDA with the Random Forest."));
add(P("**What the other parts add.** AMDA adds three things to a simple loss rule. It can bring back an older model, which is a fast and, for large models, cheap way to recover when a situation returns. It weighs each action against its cost, which avoids useless work. And it gives a recorded reason for every decision, including the decision to do nothing. The first two help only in some situations. The third does not appear in any accuracy score, but it is often what an organisation needs when it must explain a change."));
add(P("**Costs are not what one expects.** We had assumed that an update is much cheaper than a retraining. For SGD this was wrong: an update costs 0.76 and a reuse 0.90 of a retraining, because training takes only milliseconds and the work around it does not. For small models it therefore makes little sense to avoid retraining only to save computing time."));
add(H2("7.2 Why the Gate Failed on Streams with Many Classes"));
add(P(`On the INSECTS streams, B4 without a gate is clearly better than the same rule with our revised gate. The gate itself must therefore cause the loss, and its records show how. AMDA-R created ${g.all.toLocaleString("en-US")} candidates on these streams. The gate stopped ${g.few} of them (${pct(g.few, g.all)}%) only because there was too little test data. A batch of 500 rows leaves 100 rows for the test, and with six classes of different size one class often has fewer than the five rows we require.`));
add(P(`The gate then cannot decide, so it keeps the old model. This looks like the safe choice, but it was usually the wrong one. We could check ${g.scored} of these stopped candidates on the next batch, and ${g.helped} of them (${pct(g.helped, g.scored)}%) were better than the model that was kept.`));
add(P("The lesson goes beyond AMDA. *Keeping the old model when evidence is missing is not a neutral decision.* If the data has not changed, it is safe. If the loss of the old model has already been measured, it protects a model that is known to be failing. A good gate should take this into account. For example, it could ask for less proof when the old model is clearly doing badly, or test both models side by side on the next batch."));
add(P("We found this after Study 2 and did not change the gate afterwards. Otherwise we would have tuned the method on the same streams that we used to judge it. A better gate must be tested on new streams."));
add(H2("7.3 Comparison with Earlier Studies"));
add(P("Other papers use different data, models and measures, so we do not compare our numbers with theirs directly. We can compare the ideas, because we ran several of them under the same conditions."));
add(P("Dasari [9] reports that plain periodic retraining is hard to beat when the model does not learn after every row. Our real streams agree with this in part: AMDA-R does not meet our rule against periodic retraining. In our synthetic test with a sudden change of the concept, however, reacting to the loss is better than a schedule. One possible reason is that our labels arrive at once, while that study includes delays. Mahadevan and Mathioudakis [3] find that looking at the cost leads to fewer retrainings than drift detectors. In our tests the cost term also removes useless attempts, without a gain in accuracy."));
add(P("Policies that act on the size of the drift, as in [1] and [2], are represented by B2. It does well on ELEC2, where the inputs and the concept change together, and fails when only the concept changes. The benefit of reusing models, shown by Majidi et al. [7], also appears in our results, but only when a situation really returns."));
add(H2("7.4 When Should AMDA Be Used?"));
add(P("The results lead to simple advice:"));
add(BUL("**If accuracy is all that matters** and the model may change after every row, use an online learner such as Adaptive Random Forest."));
add(BUL("**If labels arrive in batches and nobody has to approve changes**, retrain when a clear loss is measured (B4). It is simpler and at least as good."));
add(BUL("**If the model must be a fixed version** and each change must be justified, approved, recorded and reversible, AMDA is a reasonable choice. Here it did better than the common drift detectors on most streams. With many classes, the test set of the gate must be larger than ours."));
add(P("The method therefore fits best where control matters more than the last few points of accuracy. We expect this in areas such as finance or health care, but we have not tested AMDA there."));

// ================================================================ 8 Limitations
add(H1("8. Limitations and Threats to Validity"));
add(BUL("**Few independent streams.** We use six real streams, and three of them come from the same insect project. The number of wins is therefore weaker evidence than six separate cases would be. ELEC2 was also known to us when we revised the policy; the other five were not."));
add(BUL("**Few seeds.** Five seeds give wide intervals when effects are small. On real streams the seed changes only the model and the data split, so the intervals do not show how much the results would differ on other streams."));
add(BUL("**Labels arrive at once.** In practice labels can be late, incomplete or missing. AMDA depends on them and would then react later or not at all. We did not test this."));
add(BUL("**No real approvals.** Every proposal was accepted automatically. We do not know how people would decide or how much time they would need."));
add(BUL("**Updates run in the test program.** The platform decides on UPDATE but cannot run it yet."));
add(BUL(`**Costs from one machine.** Costs were measured on one computer and for two batch sizes, and one of our planned checks failed (Section 4.5). The cost also leaves out the time to compute the evidence. With it, a full AMDA-R run with the Random Forest took ${f1(Math.min(...REAL.map((x) => rs(x, "rf", REV).cpu_seconds)))} to ${f1(Math.max(...REAL.map((x) => rs(x, "rf", REV).cpu_seconds)))} seconds of processor time on the real streams. This is more than Adaptive Random Forest needed on each of them (${f1(Math.min(...REAL.map((x) => rs(x, "online", "ARF").cpu_seconds)))} to ${f1(Math.max(...REAL.map((x) => rs(x, "online", "ARF").cpu_seconds)))} seconds).`));
add(BUL("**Small batches.** A retraining is allowed from 50 labelled rows, but the gate needs 20 test rows, which are 20% of the batch. With fewer than 100 rows a model can therefore be trained but never accepted."));
add(BUL("**Slightly optimistic reuse.** An older model is chosen and checked on the same batch, so its measured gain is a little too high."));
add(BUL("**Simple training.** New models are trained on one batch with fixed settings. More data or tuning could improve all policies that retrain. Only classification was tested."));
add(BUL("**Fixed values.** The weights of the drift score and the limits of the gate are choices. We tested the effect of the cost values, but not of all other settings."));

// ================================================================ 9 Conclusion
add(H1("9. Conclusion and Future Work"));
add(P("We presented AMDA, a platform that treats model maintenance as a choice between SKIP, REUSE, UPDATE and RETRAIN. It acts only when labelled data shows a loss or a gain with 95% confidence, weighs this against a measured cost, and lets a new model go live only after a statistical check and human approval."));
add(P("Three findings stand out. First, measured loss is a better signal than drift: when only the concept changed, AMDA recovered in one to two batches, while drift-triggered retraining never did. Second, the revised policy improved on the first version on all six real streams and was better than retraining triggered by ADWIN, DDM or Page–Hinkley. Third, there are clear limits. A simple loss-triggered rule without a gate was at least as good, and Adaptive Random Forest was more accurate on most streams. The main weakness was a gate that kept failing models when it had too little data to judge new ones. The value of AMDA is therefore not the highest accuracy, but maintenance that can be explained, approved and reversed."));
add(P("Future work should start with this gate: larger or balanced test sets, or a side-by-side test on the next batch, evaluated on new streams. Other steps are late and incomplete labels, more independent streams, regression tasks, running UPDATE inside the platform, and a study with people who approve the decisions."));

// ================================================================ Declarations
add(H1("Declarations"));
const DECL = (label, text) => { afterBlock = true; add(P(`**${label}.** ${text}`)); };
DECL("Funding", "The authors received no funding for this work.");
DECL("Competing interests", "The authors declare no competing interests.");
DECL("Data availability", "ELEC2 and Airlines are available on OpenML (data ids 151 and 1169); Weather and the INSECTS streams are public and are fetched by experiments/real_streams_study.py. The original per-batch results (runs.jsonl), the configuration files and the analysis tables are in the project repository.");
DECL("Code availability", "The platform, the experiment runners and the analysis scripts (folder experiments) are available at https://github.com/HimanshiSingla-Sigma/Adaptive-Model-Drift-Aware-Research.");
DECL("Author contributions", "H. Singla led the work: conceptualisation, methodology, software, data curation, experiments, formal analysis, visualisation and writing of the original draft. E. Gogia contributed to the data collection, the literature survey, and the review and editing of the manuscript. G. Sharma supervised the project and advised on the methodology and the evaluation.");

// ================================================================ References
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



// ================================================================ Appendices
eqNo = 0; eqPrefix = "A";
add(H1("Appendix A. Details of the Method"));
add(P("**Check for the first model.** With p_k and q_k the shares of class k in the test and training data, the first model is accepted only if"));
add(EQ([sub("Q", "0.025"), rb(cb([subsup("MacroF1", "b", "*"), rb("f"), " − ", sub("MacroF1", "chance")])), " > 0,     ", sub("MacroF1", "chance"), " = ", frac("1", "K"), sum("k=1", "K", frac(["2 ", sub("p", "k"), " ", sub("q", "k")], [sub("p", "k"), " + ", sub("q", "k")]))]));
add(TCAP("**Table A1.** Model types, default settings and values tried in the grid search."));
add(table(["Model", "Defaults", "Search space"], [
  ["Random Forest (default)", "n_estimators = 100, min_samples_leaf = 2", "n_estimators ∈ {100, 200}; max_depth ∈ {None, 10, 20}; min_samples_leaf ∈ {1, 2, 5}"],
  ["Gradient Boosting", "n_estimators = 100, max_depth = 4", "n_estimators ∈ {100, 200}; learning_rate ∈ {0.05, 0.1}; max_depth ∈ {3, 4}"],
  ["Logistic Regression", "C = 1, max_iter = 1000", "C ∈ {0.1, 1, 10}"],
  ["Decision Tree", "max_depth = 8", "max_depth ∈ {4, 8, 12, None}; min_samples_leaf ∈ {1, 5, 10}"],
  ["SGD classifier", "loss = log-loss, α = 10⁻⁴; partial_fit for UPDATE", "not tuned (used for the UPDATE experiments)"],
  ["Preprocessing", "median imputation + standard scaling (numeric); mode imputation + ordinal encoding + min–max scaling (categorical)", "refitted inside every fold"],
], [2000, 3500, 3860], { leftAll: true }));
add(P("**Drift distances.** Let F̂_r and F̂_x be the cumulative distributions of feature j in the reference r and in the batch x. Then"));
add(EQ([sub("KS", "j"), " = ", sub("sup", "z"), " ", "|", sub("F̂", "r"), rb("z"), " − ", sub("F̂", "x"), rb("z"), "|"]));
add(EQ([sub("W", "j"), " = min", cb(["1, ", frac(["1"], ["max", rb("r ∪ x"), " − min", rb("r ∪ x")]), integral(["|", sub("F̂", "r"), rb("z"), " − ", sub("F̂", "x"), rb("z"), "| dz"])])]));
add(EQ([sub("JS", "j"), " = ", sqrt([frac("1", "2"), " KL", rb("p ∥ M"), " + ", frac("1", "2"), " KL", rb("q ∥ M")]), ",   KL", rb("p ∥ M"), " = ", sum("b=1", "10", [sub("p", "b"), " ", sub("log", "2"), " ", frac(sub("p", "b"), sub("M", "b"))])]));
add(P("where p and q are the shares of the two samples in ten bins of equal width and M = (p + q)/2. A small constant (10⁻⁷) is added to every bin count to avoid a division by zero. Categorical features use the same JS distance over their categories, with the constant 10⁻⁴."));
add(P("**Calibration.** The sample sizes are rounded down to the grid {5, 10, 20, 30, 50, 75, 100, 150, 200, 300, 500, 750, 1000, 2000, 5000}, and the 300 pairs are drawn from a standard normal distribution with seed 42. The limits are computed for a single feature, while D_t is an average over features. The average varies less, so the limits are on the careful side. For W and JS the normal distribution is an approximation."));
add(P(`**Proof of the break-even rule.** An action other than SKIP is chosen only if U_t(a) > U_t(SKIP) = 0. By (${eq.utility}) this means b_t(a)/τ > λc(a), or b_t(a) > λτc(a). With λ = 0.5 and τ = 0.10 the limit is 0.05 c(a). □`));
add(P("**Proof of the fail-closed property.** Without labels, or if the loss cannot be resampled, RETRAIN and UPDATE are removed. Without a qualified older model, REUSE is not possible either. Only SKIP remains. □"));
add(P("**Confidence shown to the approver.** For each action the platform reports the share of bootstrap samples in which its benefit b* is above the break-even value:"));
add(EQ([sub("Q", "t"), rb("a"), " = ", sup("P", "*"), rb([sup("b", "*"), rb("a"), " > λ τ c", rb("a")])]));
add(TCAP("**Table A2.** Steps of the LangGraph analysis workflow. This workflow is for explanation only: it can run RETRAIN but not REUSE, and its check is simpler than the gate of the platform."));
add(table(["Node", "What it does"], [
  ["1  validate_data", "Rejects an empty window, non-finite values or fewer than 10 rows"],
  ["2  calculate_drift", "Per-feature KS, W₁, JS and PSI; severity s_j and drift score D_t (Eq. " + eq.severity + ")"],
  ["3  evaluate_performance", "Macro-F1 of the incumbent on the labelled window and its degradation (Eq. " + eq.degradation + ")"],
  ["4  evaluate_policy", "Calibrated thresholds, bootstrap evidence and the decision rule of Section 4.4"],
  ["5  execute_action", "Trains a Random Forest candidate on the first 70% of the window when the decision is RETRAIN"],
  ["6  validate_candidate", "Compares candidate and incumbent on the remaining 30% (macro-F1 gain ≥ 0.01)"],
  ["7  generate_xai", "TreeSHAP attributions, permutation importance and error slices for the incumbent"],
  ["8  groq_explanation", "Natural-language summary of the recorded evidence and decision"],
  ["9  audit_persistence", "Closes the audit trace and marks the run complete"],
], [2700, 6660], { leftAll: true }));
eqPrefix = "B"; eqNo = 0;
add(H1("Appendix B. Setup and Further Results of the First Study"));
add(TCAP("**Table A3.** Software and hardware, as recorded with the runs."));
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
add(P("**Recovery time.** If the first change happens at batch t₀, the earlier level and the recovery time are"));
add(EQ([subsup("F", "pre", "‾"), " = ", frac("1", sub("t", "0")), sum("t<" + "t₀", "", sub("F1", "t")), ",     ", sub("τ", "rec"), " = min", cb(["t − ", sub("t", "0"), " : t ≥ ", sub("t", "0"), ",  ", sub("F1", "t"), " ≥ ", subsup("F", "pre", "‾"), " − 0.05,  ", sub("F1", "t+1"), " ≥ ", subsup("F", "pre", "‾"), " − 0.05"])]));
add(P("Runs that never recover are counted as censored at the end of the stream. **Paired interval.** With d_i the difference for seed i, n = 5 seeds and s_d the standard deviation of the differences, the 95% interval is"));
add(EQ([sup("d", "‾"), " ± ", sub("t", "0.975, n−1"), " ", frac(sub("s", "d"), sqrt("n"))]));
add(P("The seeds of the first study are 42, 123, 456, 789 and 1024, and those of the second study are 4001 to 4005."));
add(figure(path.join(RES, "fig_elec2_correlation.png"), 3.9, "**Fig. A1.** ELEC2: Pearson correlations between the seven features and the label (target_up)."));
add(figure(path.join(RES, "fig_elec2_class_share.png"), 5.6, "**Fig. A2.** ELEC2: share of “up” labels in each week. The dashed line is the overall share."));
add(figure(path.join(RES, "fig_elec2_feature_distributions.png"), 6.2, "**Fig. A3.** ELEC2: feature distributions in the four training weeks and in the last four weeks."));
add(figure(path.join(RES, "fig_elec2_rf_timeseries.png"), 6.2, "**Fig. A4.** ELEC2, Random Forest, seed 42: macro-F1 per batch (moving average over four batches) and the actions of A0. Filled markers were promoted, open markers were rejected by the gate."));
add(figure(path.join(RES, "fig_actions_rf.png"), 5.6, "**Fig. A5.** Share of batches on which A0 chose each action (Random Forest, average over seeds)."));
add(TCAP("**Table A4.** A0 minus baseline over five seeds, with 95% intervals. Positive macro-F1 differences favour A0. The last column counts the batches, over all seeds, on which A0 was better or worse."));
add(cmpTable());
add(TCAP("**Table A5.** Batches needed to recover after the first change (censored runs in parentheses) and average macro-F1 after the change."));
add(recTable());
add(TCAP("**Table A6.** Effect of each part: A0 minus the version without it. Positive values favour A0."));
add(ablationTable());
add(TCAP("**Table A7.** A0 with other cost values, compared with A0 on the same stream, learner and seed (averages over all of them). Same action is the share of batches with the same decision, with the worst run in brackets. Ranking flips counts the comparisons with B1, B2 or B3 in which the winner changes."));
add(sensitivityTable());
add(H1("Appendix C. All Results of the Second Study"));
add(P("All values are averages over five seeds."));
add(TCAP("**Table A8.** Real streams, Random Forest and online learners: macro-F1 (total cost in parentheses). Online learners have no comparable cost."));
add(fullRealTable("rf"));
add(TCAP("**Table A9.** Real streams, SGD: macro-F1 (total cost in parentheses)."));
add(fullRealTable("sgd"));
add(TCAP("**Table A10.** Real streams: score J, average rank over the six streams, and number of streams on which AMDA-R has the higher J."));
add(rankTable());
add(TCAP("**Table A11.** Synthetic scenarios: score J of the policies."));
add(synthRealTable());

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
