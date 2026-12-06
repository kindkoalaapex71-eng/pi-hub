/* Kind Koala UI language (UiLang): generative UI for the office chat, dashboards, Pi Hub and CocoClicky.
 *
 * A model answers with a short line-by-line script (`root = Card([...])`) that may only use the components in an
 * allow-list; this file parses it, checks it, and draws it with plain DOM calls. Ideas from OpenUI (MIT,
 * github.com/thesysdev/openui); the code is our own and has no dependencies, no framework and no network calls.
 *
 * Safety: model text only ever reaches the page through textContent, createTextNode or setAttribute on attributes we
 * choose. There is no innerHTML anywhere in this file. Links and images take http(s) or internal "#/" addresses only
 * (data:image for pictures). Unknown components are dropped and listed in errors(); the rest still renders.
 *
 * API (stable; the Pi Hub and CocoClicky rely on it):
 *   UiLang.parse(text)                       -> {statements, root, errors}
 *   UiLang.validate(text, library?, opts?)   -> errors[]   opts: {streaming, dataQueries: [names]}
 *   UiLang.render(container, text, opts)     -> {update(text, streaming), destroy(), errors(), refresh(), state()}
 *        opts: {library, onAction(action), streaming, data(name, params) -> value|Promise, state, note}
 *        action: {type: "assistant", text} | {type: "open", href} | {type: "form", name, values, text}
 *   UiLang.promptFor(library?, {style: "chat"|"dashboard"|"compact", dataQueries}) -> string
 *   UiLang.defaultLibrary, UiLang.defineLibrary(components), UiLang.isUiLang(text), UiLang.safeUrl(url, kind)
 * The component specs come from kindkoala/uilang_spec.json (copied below; `python -m kindkoala.uilang sync-js`).
 */
(function (global, factory) {
  var api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (global) global.UiLang = api;
})(typeof window !== "undefined" ? window : (typeof globalThis !== "undefined" ? globalThis : this), function () {
  "use strict";

  var SPEC = /*SPEC-BEGIN*/{"name":"Kind Koala UI language","version":1,"about":"Single source of truth for the generative-UI allow-list. uilang.py reads this file; web/uilang.js carries a copy between its SPEC-BEGIN/SPEC-END markers (python -m kindkoala.uilang sync-js rewrites it; a test fails if they differ). Ideas from OpenUI (MIT, thesysdev/openui); the code is our own.","components":[{"name":"Stack","description":"Lays children out in a column (default) or a row.","props":[{"name":"children","type":"nodes","required":true},{"name":"direction","type":"enum","values":["vertical","horizontal"]},{"name":"gap","type":"enum","values":["none","small","medium","large"]}]},{"name":"Card","description":"A bordered panel around related content.","props":[{"name":"children","type":"nodes","required":true},{"name":"variant","type":"enum","values":["default","subtle","accent"]}]},{"name":"CardHeader","description":"Title line for a Card.","props":[{"name":"title","type":"string","required":true},{"name":"subtitle","type":"string"}]},{"name":"Section","description":"A titled group of content.","props":[{"name":"title","type":"string","required":true},{"name":"children","type":"nodes","required":true}]},{"name":"Tabs","description":"Tabbed panels; give it TabItem children.","props":[{"name":"items","type":"nodes","required":true}]},{"name":"TabItem","description":"One tab of Tabs.","props":[{"name":"label","type":"string","required":true},{"name":"children","type":"nodes","required":true}]},{"name":"Accordion","description":"Collapsible sections; give it AccordionItem children.","props":[{"name":"items","type":"nodes","required":true}]},{"name":"AccordionItem","description":"One collapsible section of Accordion.","props":[{"name":"title","type":"string","required":true},{"name":"children","type":"nodes","required":true},{"name":"open","type":"boolean"}]},{"name":"Steps","description":"Numbered steps; items are strings or {title, text} objects.","props":[{"name":"items","type":"array","required":true}]},{"name":"Separator","description":"A horizontal rule.","props":[]},{"name":"TextContent","description":"Plain text at a given size.","props":[{"name":"text","type":"string","required":true},{"name":"size","type":"enum","values":["small","default","large","title"]}]},{"name":"Markdown","description":"Short markdown: **bold**, *italic*, `code`, [link](https://...), - lists, 1. lists.","props":[{"name":"text","type":"string","required":true}]},{"name":"Table","description":"A data table. rows are arrays (in column order) or objects keyed by Col key.","props":[{"name":"columns","type":"nodes","required":true},{"name":"rows","type":"array","required":true},{"name":"caption","type":"string"}]},{"name":"Col","description":"A Table column. type formats the cells.","props":[{"name":"label","type":"string","required":true},{"name":"key","type":"string"},{"name":"type","type":"enum","values":["text","number","date","link","tag"]}]},{"name":"Series","description":"One named data series for a chart.","props":[{"name":"name","type":"string","required":true},{"name":"values","type":"array","required":true}]},{"name":"BarChart","description":"Bar chart: labels on the x axis, one bar per series.","props":[{"name":"title","type":"string","required":true},{"name":"labels","type":"array","required":true},{"name":"series","type":"array","required":true},{"name":"stacked","type":"boolean"}]},{"name":"LineChart","description":"Line chart over labels, one line per series.","props":[{"name":"title","type":"string","required":true},{"name":"labels","type":"array","required":true},{"name":"series","type":"array","required":true}]},{"name":"AreaChart","description":"Filled line chart over labels.","props":[{"name":"title","type":"string","required":true},{"name":"labels","type":"array","required":true},{"name":"series","type":"array","required":true}]},{"name":"PieChart","description":"Pie chart of parts of a whole.","props":[{"name":"title","type":"string","required":true},{"name":"labels","type":"array","required":true},{"name":"values","type":"array","required":true},{"name":"donut","type":"boolean"}]},{"name":"RadarChart","description":"Radar chart comparing series across labels.","props":[{"name":"title","type":"string","required":true},{"name":"labels","type":"array","required":true},{"name":"series","type":"array","required":true}]},{"name":"ScatterChart","description":"Scatter plot; series values are [x, y] pairs.","props":[{"name":"title","type":"string","required":true},{"name":"series","type":"array","required":true},{"name":"xLabel","type":"string"},{"name":"yLabel","type":"string"}]},{"name":"Callout","description":"A highlighted note.","props":[{"name":"variant","type":"enum","values":["info","warning","success","error"],"required":true},{"name":"title","type":"string","required":true},{"name":"text","type":"string"}]},{"name":"Tag","description":"A small label chip.","props":[{"name":"text","type":"string","required":true},{"name":"variant","type":"enum","values":["neutral","info","success","warning","error"]}]},{"name":"TagBlock","description":"A row of tags; items are strings or Tag.","props":[{"name":"items","type":"nodes","required":true}]},{"name":"ListBlock","description":"A list; items are strings or {title, text} objects.","props":[{"name":"items","type":"array","required":true},{"name":"ordered","type":"boolean"}]},{"name":"Progress","description":"A progress bar.","props":[{"name":"value","type":"number","required":true},{"name":"max","type":"number"},{"name":"label","type":"string"}]},{"name":"Stat","description":"One headline number with a label and optional change.","props":[{"name":"label","type":"string","required":true},{"name":"value","type":"any","required":true},{"name":"delta","type":"string"},{"name":"hint","type":"string"}]},{"name":"KPI","description":"Same as Stat.","props":[{"name":"label","type":"string","required":true},{"name":"value","type":"any","required":true},{"name":"delta","type":"string"},{"name":"hint","type":"string"}]},{"name":"Image","description":"An image from an https:// address.","props":[{"name":"src","type":"url","required":true},{"name":"alt","type":"string","required":true},{"name":"caption","type":"string"}]},{"name":"FollowUps","description":"Suggested next questions; tapping one sends it as Hari's next message.","props":[{"name":"items","type":"array","required":true}]},{"name":"Button","description":"A button that runs an action.","props":[{"name":"label","type":"string","required":true},{"name":"action","type":"action","required":true},{"name":"variant","type":"enum","values":["primary","secondary"]}]},{"name":"Buttons","description":"A row of Button.","props":[{"name":"items","type":"nodes","required":true}]},{"name":"Form","description":"Asks Hari for structured input. On submit the values come back to you as a message; nothing else happens.","props":[{"name":"name","type":"string","required":true},{"name":"children","type":"nodes","required":true},{"name":"submitLabel","type":"string"}]},{"name":"FormControl","description":"Wraps one field with a hint line.","props":[{"name":"child","type":"node","required":true},{"name":"hint","type":"string"}]},{"name":"Input","description":"One-line text field. type: text, email, number, tel.","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"type","type":"enum","values":["text","email","number","tel"]},{"name":"placeholder","type":"string"},{"name":"rules","type":"object"},{"name":"value","type":"any"}]},{"name":"TextArea","description":"Multi-line text field.","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"placeholder","type":"string"},{"name":"rules","type":"object"},{"name":"value","type":"string"}]},{"name":"Select","description":"Dropdown; options are strings or {label, value}.","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"options","type":"array","required":true},{"name":"rules","type":"object"},{"name":"value","type":"any"}]},{"name":"CheckBoxGroup","description":"Pick any number of options.","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"options","type":"array","required":true},{"name":"rules","type":"object"}]},{"name":"RadioGroup","description":"Pick exactly one option.","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"options","type":"array","required":true},{"name":"rules","type":"object"},{"name":"value","type":"any"}]},{"name":"Switch","description":"An on/off toggle.","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"value","type":"boolean"}]},{"name":"Slider","description":"A number picked on a range.","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"min","type":"number","required":true},{"name":"max","type":"number","required":true},{"name":"step","type":"number"},{"name":"value","type":"number"}]},{"name":"DatePicker","description":"A date field (YYYY-MM-DD).","props":[{"name":"name","type":"string","required":true},{"name":"label","type":"string","required":true},{"name":"rules","type":"object"},{"name":"value","type":"string"}]}],"prompt":{"intro":["UI LANGUAGE: you can answer with a small live interface instead of text. Write a script in the Kind Koala UI language; the app draws it as the lines arrive. Only the components listed below exist."],"syntax":["- One statement per line: name = Expression. The first line is always root = ... (the entry point).","- Expressions: \"strings\" (double quotes, \\n for a new line), numbers, true, false, null, [arrays], {objects: like, this: 1}, references to other names, and Component(arg, arg) calls.","- Arguments are positional, in the order listed. Leave optional ones off the end, or pass null to skip one.","- A name may be used before the line that defines it (forward reference); define every name you use.","- Plain script only: no code fences, no comments, no prose before or after."],"actions":["- @ToAssistant(\"text\"): sends that text to you as Hari's next message. Use it in Button.","- @Open(\"#/route\"): opens an office page, e.g. @Open(\"#/approvals\"). Office routes only, never outside links.","- Form submits come back to you as a message \"Form <name> submitted: {...}\". You then act on it only through your normal replies and delegate list; every approval gate still applies."],"data":["DATA QUERIES (read-only office records; never invent numbers):","- d = @Data(\"query_name\", {param: value}) returns {labels, series, columns, rows, total}. Use d.labels and d.series in charts, d.columns and d.rows in Table, d.total in Stat.","- $name reads the current value of a filter control (Select, DatePicker, Slider, Switch or Input placed outside any Form, with that name); changing it re-runs the query without asking you."],"rules":["- Use only the components and actions listed here. Anything else is dropped.","- Never put student names or health details in a script. Counts and blind case IDs (CASE-2026-01) only.","- Never invent figures. Use only numbers from the records you were given.","- Keep it small: usually under 25 lines."],"styles":{"chat":["WHEN TO USE IT: answer with a UI script only when a table, chart, form, list of steps or card clearly helps (comparing numbers, a status summary, collecting several details). Otherwise answer in plain text as usual. Never mix prose and script in one reply: if you use UI, the reply field is the script alone, starting with root =, and any words go in TextContent or Markdown inside it.","Add FollowUps with 2-3 short next questions when they help."],"dashboard":["You are building a saved dashboard view. Every number must come from @Data queries, never typed in. Return the whole script, starting with root =."],"compact":["The screen is small: prefer one Card with Stat, a short ListBlock or one small chart."]},"examples":{"chat":["root = Card([head, table, more])","head = CardHeader(\"Outreach this week\", \"from the outreach log\")","table = Table([Col(\"Day\"), Col(\"Sent\", null, \"number\"), Col(\"Replies\", null, \"number\")], [[\"Mon\", 12, 1], [\"Tue\", 9, 0]])","more = FollowUps([\"Who replied?\", \"Draft follow-ups\"])"],"dashboard":["root = Stack([agent, chart, total])","agent = Select(\"agent\", \"Agent\", [\"all\", \"outreach\", \"cardruns\"], null, \"all\")","d = @Data(\"outreach_by_week\", {weeks: 8, metric: \"replies\", agent: $agent})","chart = BarChart(\"Replies per week\", d.labels, d.series)","total = Stat(\"Replies in range\", d.total)"],"compact":["root = Card([CardHeader(\"Today\"), Stat(\"Tasks done\", 4)])"]}}}/*SPEC-END*/;

  var CODES = ["unknown-component", "missing-required", "null-required", "type-mismatch", "excess-args",
    "incomplete", "unresolved", "orphaned", "missing-root"];
  var ACTIONS = { ToAssistant: 1, Open: 1, Data: 2 };
  var SVGNS = "http://www.w3.org/2000/svg";

  // ------------------------------------------------------------------ helpers
  function isObj(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  function str(v) { return v === null || v === undefined ? "" : (typeof v === "object" ? JSON.stringify(v) : String(v)); }

  function safeUrl(u, kind) {
    if (typeof u !== "string") return null;
    var t = u.replace(/[\u0000- \u007f-\u009f]/g, "");
    if (/^https?:\/\/[^\s]/i.test(t)) return t;
    if (/^#\//.test(t)) return t;
    if (kind === "image" && /^data:image\/(png|gif|jpe?g|webp);base64,[a-z0-9+\/=]+$/i.test(t)) return t;
    return null;
  }

  function isUiLang(text) {
    if (typeof text !== "string") return false;
    var lines = text.replace(/\r\n?/g, "\n").split("\n").map(function (l) { return l.trim(); })
      .filter(function (l) { return l && !/^```/.test(l); });
    if (!lines.length || !/^[A-Za-z_]\w*\s*=(?!=)/.test(lines[0])) return false;
    return lines.some(function (l) { return /^root\s*=(?!=)/.test(l); });
  }

  // ------------------------------------------------------------------ parser
  // A statement is `name = Expression`. It may run over several lines while brackets or a string are open; a line that
  // starts with `name =` always starts a new statement.
  function scanOpen(s) {
    var depth = 0, q = null, esc = false;
    for (var i = 0; i < s.length; i++) {
      var c = s[i];
      if (q) {
        if (esc) esc = false; else if (c === "\\") esc = true; else if (c === q) q = null;
        continue;
      }
      if (c === '"' || c === "'") q = c;
      else if (c === "(" || c === "[" || c === "{") depth++;
      else if (c === ")" || c === "]" || c === "}") depth--;
    }
    return depth > 0 || q !== null;
  }

  function splitStatements(text) {
    var lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
    var out = [], buf = null, start = 0;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i], tr = line.trim();
      if (buf === null) {
        if (!tr || /^```/.test(tr) || /^\/\//.test(tr)) continue;
        buf = line; start = i + 1;
      } else if (/^[A-Za-z_]\w*\s*=(?!=)/.test(tr)) {
        out.push({ src: buf, line: start, complete: false });
        buf = line; start = i + 1;
      } else {
        if (/^```/.test(tr)) continue;
        buf += "\n" + line;
      }
      if (!scanOpen(buf)) { out.push({ src: buf, line: start, complete: true }); buf = null; }
    }
    if (buf !== null) out.push({ src: buf, line: start, complete: false });
    return out;
  }

  function ParseError(msg, eof) { this.message = msg; this.eof = !!eof; }

  function parseExpression(src) {
    var i = 0, n = src.length;
    function ws() { while (i < n && /\s/.test(src[i])) i++; }
    function fail(msg) { throw new ParseError(msg, i >= n); }
    function ident() {
      var m = /^[A-Za-z_]\w*/.exec(src.slice(i));
      if (!m) fail("expected a name");
      i += m[0].length;
      return m[0];
    }
    function string() {
      var q = src[i++], out = "";
      while (i < n) {
        var c = src[i++];
        if (c === q) return { k: "str", v: out };
        if (c === "\\") {
          if (i >= n) break;
          var e = src[i++];
          if (e === "n") out += "\n"; else if (e === "t") out += "\t"; else if (e === "r") out += "\r";
          else if (e === "u" && /^[0-9a-fA-F]{4}/.test(src.slice(i, i + 4))) { out += String.fromCharCode(parseInt(src.slice(i, i + 4), 16)); i += 4; }
          else out += e;
        } else out += c;
      }
      throw new ParseError("unterminated string", true);
    }
    function list(close) {
      var items = [];
      ws();
      if (src[i] === close) { i++; return items; }
      for (;;) {
        items.push(expr());
        ws();
        if (i >= n) fail("missing " + close);
        if (src[i] === ",") { i++; ws(); if (src[i] === close) { i++; return items; } continue; }
        if (src[i] === close) { i++; return items; }
        fail("expected , or " + close);
      }
    }
    function expr() {
      ws();
      if (i >= n) fail("expected a value");
      var c = src[i];
      if (c === '"' || c === "'") return string();
      if (c === "[") { i++; return { k: "arr", items: list("]") }; }
      if (c === "{") {
        i++;
        var entries = [];
        ws();
        if (src[i] === "}") { i++; return { k: "obj", entries: entries }; }
        for (;;) {
          ws();
          var key;
          if (src[i] === '"' || src[i] === "'") key = string().v; else key = ident();
          ws();
          if (src[i] !== ":") fail("expected :");
          i++;
          entries.push([key, expr()]);
          ws();
          if (i >= n) fail("missing }");
          if (src[i] === ",") { i++; ws(); if (src[i] === "}") { i++; break; } continue; }
          if (src[i] === "}") { i++; break; }
          fail("expected , or }");
        }
        return { k: "obj", entries: entries };
      }
      if (c === "@") {
        i++;
        var an = ident();
        ws();
        if (src[i] !== "(") fail("expected ( after @" + an);
        i++;
        return { k: "action", name: an, args: list(")") };
      }
      if (c === "$") { i++; return { k: "state", name: ident() }; }
      var num = /^-?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?/.exec(src.slice(i));
      if (num) { i += num[0].length; return { k: "num", v: Number(num[0]) }; }
      var name = ident();
      if (name === "true" || name === "false") return { k: "bool", v: name === "true" };
      if (name === "null") return { k: "null" };
      var save = i;
      ws();
      if (src[i] === "(") { i++; return { k: "call", name: name, args: list(")") }; }
      i = save;
      var path = [];
      while (src[i] === ".") { i++; path.push(ident()); }
      return { k: "ref", name: name, path: path };
    }
    var e = expr();
    ws();
    if (i < n) fail("unexpected text after the value");
    return e;
  }

  function parse(text) {
    var statements = {}, order = [], errors = [];
    splitStatements(text).forEach(function (s) {
      var m = /^\s*([A-Za-z_]\w*)\s*=(?!=)\s*([\s\S]*)$/.exec(s.src);
      if (!m) {
        errors.push({ code: "incomplete", message: "not a statement: " + s.src.trim().slice(0, 60), line: s.line, id: null, last: !s.complete });
        return;
      }
      try {
        var e = parseExpression(m[2]);
        if (!statements[m[1]]) order.push(m[1]);
        statements[m[1]] = { id: m[1], expr: e, line: s.line, src: s.src };
      } catch (err) {
        if (!(err instanceof ParseError)) throw err;
        errors.push({ code: "incomplete", message: m[1] + ": " + err.message, line: s.line, id: m[1], last: !s.complete || err.eof });
      }
    });
    return { statements: statements, order: order, root: statements.root ? statements.root.expr : null, errors: errors };
  }

  // ------------------------------------------------------------------ library
  function defineLibrary(components) {
    var byName = {};
    var list = (components || []).map(function (c) {
      var d = { name: c.name, description: c.description || "", props: (c.props || []).map(function (p) {
        return { name: p.name, type: p.type || "any", required: !!p.required, values: p.values || null };
      }), render: c.render || null };
      byName[d.name] = d;
      return d;
    });
    return { components: list, byName: byName };
  }

  // ------------------------------------------------------------------ validator
  function kindOf(expr, stmts, seen) {
    if (!expr) return "unknown";
    switch (expr.k) {
      case "str": return "string";
      case "num": return "number";
      case "bool": return "boolean";
      case "null": return "null";
      case "arr": return "array";
      case "obj": return "object";
      case "call": return "component";
      case "action": return expr.name === "Data" ? "unknown" : "action";
      case "ref":
        if (expr.path.length || !stmts[expr.name]) return "unknown";
        seen = seen || {};
        if (seen[expr.name]) return "unknown";
        seen[expr.name] = true;
        return kindOf(stmts[expr.name].expr, stmts, seen);
      default: return "unknown";
    }
  }
  function literal(expr, stmts) {
    var seen = {};
    while (expr && expr.k === "ref" && !expr.path.length && stmts[expr.name] && !seen[expr.name]) { seen[expr.name] = 1; expr = stmts[expr.name].expr; }
    return expr;
  }

  function typeOk(p, expr, stmts) {
    var k = kindOf(expr, stmts);
    if (k === "unknown" || p.type === "any") return true;
    var lit = literal(expr, stmts);
    switch (p.type) {
      case "string": return k === "string" || k === "number";
      case "number": return k === "number" || (k === "string" && lit.v.trim() !== "" && !isNaN(Number(lit.v)));
      case "boolean": return k === "boolean";
      case "enum": return k === "string" && (!p.values || p.values.indexOf(lit.v) >= 0);
      case "array": return k === "array";
      case "object": return k === "object";
      case "node": return k === "component" || k === "string" || k === "number";
      case "nodes":
        if (k === "component" || k === "string") return true;
        if (k !== "array") return false;
        return lit.items.every(function (it) { var ik = kindOf(it, stmts); return ik === "component" || ik === "string" || ik === "number" || ik === "unknown" || ik === "null"; });
      case "action": return k === "action" || k === "string";
      case "url": return k === "string" && !!safeUrl(lit.v, "image");
      default: return true;
    }
  }

  function analyze(text, library, opts) {
    library = library || defaultLibrary;
    opts = opts || {};
    var streaming = !!opts.streaming;
    var p = parse(text);
    var stmts = p.statements;
    var errors = [];
    p.errors.forEach(function (e) {
      if (!(streaming && e.last)) errors.push({ code: e.code, message: e.message, line: e.line, id: e.id });
    });
    var reached = {}, done = {}, bad = {};
    function err(code, message, st) { errors.push({ code: code, message: message, line: st ? st.line : null, id: st ? st.id : null }); }
    function walk(expr, st, stack) {
      if (!expr) return;
      switch (expr.k) {
        case "arr": expr.items.forEach(function (x) { walk(x, st, stack); }); return;
        case "obj": expr.entries.forEach(function (x) { walk(x[1], st, stack); }); return;
        case "ref":
          if (!stmts[expr.name]) { if (!streaming) err("unresolved", "'" + expr.name + "' is used but never defined", st); return; }
          if (stack.indexOf(expr.name) >= 0) { err("unresolved", "'" + expr.name + "' refers to itself", st); return; }
          visit(expr.name, stack);
          return;
        case "action": {
          var want = ACTIONS[expr.name];
          if (!want) { err("unknown-component", "unknown action @" + expr.name, st); return; }
          if (!expr.args.length) { err("missing-required", "@" + expr.name + " needs an argument", st); return; }
          if (expr.args.length > want) err("excess-args", "@" + expr.name + " takes " + want + " argument(s)", st);
          expr.args.forEach(function (x) { walk(x, st, stack); });
          var a0 = literal(expr.args[0], stmts), k0 = kindOf(expr.args[0], stmts);
          if (k0 === "null") err("null-required", "@" + expr.name + " needs a value", st);
          else if (k0 !== "unknown" && k0 !== "string" && !(expr.name === "ToAssistant" && k0 === "number")) err("type-mismatch", "@" + expr.name + " takes a string", st);
          else if (expr.name === "Open" && k0 === "string" && !/^#\//.test(a0.v)) err("type-mismatch", "@Open only opens office routes like \"#/approvals\"", st);
          else if (expr.name === "Data" && k0 === "string" && Array.isArray(opts.dataQueries) && opts.dataQueries.indexOf(a0.v) < 0)
            err("unknown-component", "unknown data query \"" + a0.v + "\"", st);
          if (expr.name === "Data" && expr.args[1]) { var k1 = kindOf(expr.args[1], stmts); if (k1 !== "object" && k1 !== "unknown" && k1 !== "null") err("type-mismatch", "@Data parameters must be an {object}", st); }
          return;
        }
        case "call": {
          var def = library.byName[expr.name];
          expr.args.forEach(function (x) { walk(x, st, stack); });
          if (!def) { err("unknown-component", "unknown component " + expr.name + " (dropped)", st); bad[st.id] = 1; return; }
          if (expr.args.length > def.props.length) err("excess-args", expr.name + " takes " + def.props.length + " argument(s), got " + expr.args.length, st);
          def.props.forEach(function (pr, idx) {
            var a = expr.args[idx];
            if (a === undefined) { if (pr.required) err("missing-required", expr.name + " needs " + pr.name, st); return; }
            var k = kindOf(a, stmts);
            if (k === "null") { if (pr.required) err("null-required", expr.name + "." + pr.name + " cannot be null", st); return; }
            if (!typeOk(pr, a, stmts)) err("type-mismatch", expr.name + "." + pr.name + " should be " + (pr.type === "enum" ? "one of " + pr.values.join("/") : pr.type), st);
          });
          return;
        }
        default: return;
      }
    }
    function visit(id, stack) {
      reached[id] = true;
      if (done[id]) return;
      done[id] = true;
      walk(stmts[id].expr, stmts[id], stack.concat([id]));
    }
    if (stmts.root) visit("root", []);
    else if (!streaming) err("missing-root", "no root = ... line", null);
    if (!streaming) p.order.forEach(function (id) { if (!reached[id]) err("orphaned", "'" + id + "' is defined but never used from root", stmts[id]); });
    return { parsed: p, errors: errors };
  }

  function validate(text, library, opts) { return analyze(text, library, opts).errors; }

  // ------------------------------------------------------------------ prompt
  function typeText(p) { return p.type === "enum" && p.values ? p.values.map(function (v) { return '"' + v + '"'; }).join("|") : p.type; }
  function signature(c) {
    return c.name + "(" + c.props.map(function (p) { return p.name + (p.required ? "" : "?") + ": " + typeText(p); }).join(", ") + ")";
  }
  function promptFor(library, options) {
    library = library || defaultLibrary;
    options = options || {};
    var style = options.style || "chat", P = SPEC.prompt, L = [];
    L.push.apply(L, P.intro); L.push("");
    L.push("SYNTAX:"); L.push.apply(L, P.syntax); L.push("");
    L.push("COMPONENTS (positional arguments in this order; ? marks optional):");
    library.components.forEach(function (c) { L.push("- " + signature(c) + (c.description ? ": " + c.description : "")); });
    L.push(""); L.push("ACTIONS:"); L.push.apply(L, P.actions);
    var qs = options.dataQueries || [];
    if (qs.length) {
      L.push(""); L.push.apply(L, P.data);
      qs.forEach(function (q) {
        var ps = (q.params || []).map(function (x) { return x.name + ": " + x.type + (x["default"] !== undefined && x["default"] !== null ? " = " + JSON.stringify(x["default"]) : ""); });
        L.push("- @Data(\"" + q.name + "\")" + (ps.length ? " params {" + ps.join(", ") + "}" : "") + ": " + q.description);
      });
    }
    L.push(""); L.push("RULES:"); L.push.apply(L, P.rules);
    var st = P.styles[style] || [];
    if (st.length) { L.push(""); L.push.apply(L, st); }
    L.push(""); L.push("EXAMPLE:"); L.push.apply(L, P.examples[style] || P.examples.chat);
    return L.join("\n");
  }

  // ------------------------------------------------------------------ evaluation
  var DROP = { dropped: true };
  function emptyFrame(extra) { var f = { labels: [], series: [], columns: [], rows: [], total: null }; for (var k in extra) f[k] = extra[k]; return f; }

  function Evaluator(parsed, library, env) {
    var stmts = parsed.statements, memo = {}, active = {};
    function getPath(v, path) {
      for (var i = 0; i < path.length; i++) {
        if (v === null || v === undefined || typeof v !== "object") return undefined;
        v = Object.prototype.hasOwnProperty.call(v, path[i]) ? v[path[i]] : undefined;
      }
      return v;
    }
    function stmt(id) {
      if (Object.prototype.hasOwnProperty.call(memo, id)) return memo[id];
      if (!stmts[id] || active[id]) return undefined;
      active[id] = true;
      var counter = { n: 0 };
      var v = ev(stmts[id].expr, id, counter);
      active[id] = false;
      memo[id] = v;
      return v;
    }
    function ev(e, sid, counter) {
      switch (e.k) {
        case "str": case "num": case "bool": return e.v;
        case "null": return null;
        case "arr": return e.items.map(function (x) { return ev(x, sid, counter); }).filter(function (x) { return x !== DROP; });
        case "obj": { var o = {}; e.entries.forEach(function (x) { o[x[0]] = ev(x[1], sid, counter); }); return o; }
        case "ref": return getPath(stmt(e.name), e.path);
        case "state": return env.state.vars[e.name];
        case "action": {
          var args = e.args.map(function (x) { return ev(x, sid, counter); });
          if (e.name === "Data") return env.data(str(args[0]), isObj(args[1]) ? args[1] : {});
          if (e.name === "ToAssistant") return args[0] === undefined || args[0] === null ? DROP : { __a: "assistant", text: str(args[0]) };
          if (e.name === "Open") { var h = typeof args[0] === "string" && /^#\//.test(args[0]) ? safeUrl(args[0]) : null; return h ? { __a: "open", href: h } : DROP; }
          return DROP;
        }
        case "call": {
          var key = sid + "." + (counter.n++);
          var def = library.byName[e.name];
          var args2 = e.args.map(function (x) { return ev(x, sid, counter); });
          if (!def) return DROP;
          var props = {};
          for (var i = 0; i < def.props.length; i++) {
            var pr = def.props[i], v = args2[i];
            if (v === DROP) v = undefined;
            if (pr.type === "url" && v !== undefined && v !== null) v = safeUrl(str(v), "image") || undefined;
            if (pr.type === "enum" && v !== undefined && v !== null && pr.values && pr.values.indexOf(v) < 0) v = undefined;
            if ((v === undefined || v === null) && pr.required) return DROP;
            props[pr.name] = v;
          }
          return { __c: e.name, props: props, key: key };
        }
        default: return undefined;
      }
    }
    return { root: function () { return stmts.root ? stmt("root") : undefined; } };
  }

  // ------------------------------------------------------------------ DOM building
  function Builder(doc, inst) {
    var actions = [];
    function append(el, kids) {
      for (var i = 0; i < kids.length; i++) {
        var k = kids[i];
        if (k === null || k === undefined || k === false) continue;
        if (Array.isArray(k)) { append(el, k); continue; }
        if (typeof k === "string" || typeof k === "number") el.appendChild(doc.createTextNode(String(k)));
        else el.appendChild(k);
      }
      return el;
    }
    function setAttrs(el, attrs) {
      for (var a in attrs) {
        if (!Object.prototype.hasOwnProperty.call(attrs, a)) continue;
        var v = attrs[a];
        if (v === null || v === undefined || v === false) continue;
        if (/^on/i.test(a)) continue;                       // never an inline handler
        if ((a === "href" || a === "src") && !safeUrl(String(v), a === "src" ? "image" : "")) continue;
        el.setAttribute(a === "className" ? "class" : a, v === true ? "" : String(v));
      }
      return el;
    }
    function h(tag, attrs) { return append(setAttrs(doc.createElement(tag), attrs || {}), Array.prototype.slice.call(arguments, 2)); }
    function svg(tag, attrs) { return append(setAttrs(doc.createElementNS(SVGNS, tag), attrs || {}), Array.prototype.slice.call(arguments, 2)); }
    var ctx = {
      h: h, svg: svg, doc: doc, state: inst.state, safeUrl: safeUrl, fmt: fmtNum, str: str, inForm: false, uid: inst.uid,
      action: function (a) {
        if (typeof a === "string" || typeof a === "number") a = { __a: "assistant", text: String(a) };
        if (!a || !a.__a) return null;
        actions.push(a);
        return String(actions.length - 1);
      },
      ui: function (key, dflt) { return Object.prototype.hasOwnProperty.call(inst.state.ui, key) ? inst.state.ui[key] : dflt; },
      child: function (v) { return node(v); },
      children: function (v) {
        if (v === null || v === undefined) return [];
        return (Array.isArray(v) ? v : [v]).map(node).filter(Boolean);
      },
      id: function (key, name) { return inst.uid + "-" + String(key).replace(/[^\w-]/g, "_") + (name ? "-" + String(name).replace(/[^\w-]/g, "_") : ""); }
    };
    function node(v) {
      if (v === null || v === undefined || v === DROP) return null;
      if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") return h("p", { className: "uil-text" }, String(v));
      if (Array.isArray(v)) return h("div", { className: "uil-stack uil-gap-medium" }, v.map(node));
      if (!v.__c) return null;
      var def = inst.library.byName[v.__c];
      if (!def || !def.render) return null;
      try {
        var saved = ctx.key;
        ctx.key = v.key;
        var out = def.render(v.props, ctx);
        ctx.key = saved;
        return out || null;
      } catch (e) {
        inst.renderErrors.push({ code: "type-mismatch", message: v.__c + " could not be drawn: " + (e && e.message), line: null, id: null });
        return null;
      }
    }
    return { node: node, h: h, ctx: ctx, actions: actions };
  }

  function fmtNum(v) {
    if (typeof v === "string" && v.trim() !== "" && !isNaN(Number(v))) v = Number(v);
    if (typeof v !== "number" || !isFinite(v)) return str(v);
    var r = Math.abs(v) >= 100 || v === Math.round(v) ? Math.round(v) : Math.round(v * 100) / 100;
    try { return r.toLocaleString("en-US"); } catch (e) { return String(r); }
  }

  // Patch `oldN` to look like `newN`, keeping every DOM node whose content didn't change (no flicker, focus and typed
  // values survive). Attributes the user changes by hand (open on <details>) are left alone.
  function patch(parent, oldN, newN) {
    if (!oldN) { parent.appendChild(newN); return newN; }
    if (!newN) { parent.removeChild(oldN); return null; }
    if (oldN.nodeType !== newN.nodeType || (oldN.nodeType === 1 && (oldN.tagName !== newN.tagName || oldN.namespaceURI !== newN.namespaceURI))) {
      parent.replaceChild(newN, oldN);
      return newN;
    }
    if (oldN.nodeType !== 1) { if (oldN.nodeValue !== newN.nodeValue) oldN.nodeValue = newN.nodeValue; return oldN; }
    var i, a, have = {};
    var na = newN.attributes;
    for (i = 0; i < na.length; i++) {
      a = na[i]; have[a.name] = 1;
      if (a.name === "open") continue;
      if (oldN.getAttribute(a.name) !== a.value) oldN.setAttribute(a.name, a.value);
    }
    var oa = Array.prototype.slice.call(oldN.attributes);
    for (i = 0; i < oa.length; i++) if (!have[oa[i].name] && oa[i].name !== "open") oldN.removeAttribute(oa[i].name);
    var nk = Array.prototype.slice.call(newN.childNodes);
    for (i = 0; i < nk.length; i++) patch(oldN, oldN.childNodes[i], nk[i]);
    while (oldN.childNodes.length > nk.length) oldN.removeChild(oldN.childNodes[oldN.childNodes.length - 1]);
    return oldN;
  }

  // ------------------------------------------------------------------ render
  var instances = 0;
  function render(container, text, opts) {
    opts = opts || {};
    var doc = container.ownerDocument || (typeof document !== "undefined" ? document : null);
    var inst = {
      library: opts.library || defaultLibrary, text: String(text || ""), streaming: !!opts.streaming, uid: "uil" + (++instances),
      state: opts.state || {}, data: {}, gen: 0, errors: [], renderErrors: [], actions: [], destroyed: false
    };
    inst.state.vars = inst.state.vars || {}; inst.state.forms = inst.state.forms || {}; inst.state.ui = inst.state.ui || {};
    var host = doc.createElement("div");
    host.setAttribute("class", "uil");
    container.appendChild(host);

    function getData(name, params) {
      var key = name + " " + JSON.stringify(params);
      var e = inst.data[key];
      if (e && e.gen === inst.gen) return e.value;
      if (typeof opts.data !== "function") return emptyFrame({ error: "no data source here" });
      if (!e) e = inst.data[key] = { value: emptyFrame({ loading: true }), gen: -1 };
      if (e.pendingGen === inst.gen) return e.value;
      e.pendingGen = inst.gen;
      var gen = inst.gen, r;
      try { r = opts.data(name, params); } catch (x) { r = { error: String(x && x.message || x) }; }
      var settle = function (v) {
        e.value = isObj(v) ? emptyFrame(v) : emptyFrame({ error: "bad data" });
        e.gen = gen;
        if (!inst.destroyed && !inst.drawing) draw();
      };
      if (r && typeof r.then === "function") r.then(settle, function (x) { settle({ error: String(x && x.message || x) }); });
      else { e.value = isObj(r) ? emptyFrame(r) : emptyFrame({ error: "bad data" }); e.gen = gen; }
      return e.value;
    }

    function seedFilters(parsed) {
      // A field outside any Form is a filter: its starting value comes from its value argument.
      Object.keys(parsed.statements).forEach(function (id) {
        (function scan(e) {
          if (!e) return;
          if (e.k === "arr") e.items.forEach(scan);
          else if (e.k === "obj") e.entries.forEach(function (x) { scan(x[1]); });
          else if (e.k === "action") e.args.forEach(scan);
          else if (e.k === "call") {
            var def = inst.library.byName[e.name];
            if (def && FIELD_KINDS[e.name] && e.args[0] && e.args[0].k === "str") {
              var vi = -1;
              def.props.forEach(function (p, i) { if (p.name === "value") vi = i; });
              var nm = e.args[0].v, a = vi >= 0 ? e.args[vi] : null;
              if (!Object.prototype.hasOwnProperty.call(inst.state.vars, nm)) {
                if (a && (a.k === "str" || a.k === "num" || a.k === "bool")) inst.state.vars[nm] = a.v;
                else if (e.name === "Select" && e.args[2] && e.args[2].k === "arr" && e.args[2].items[0]) {
                  var f = e.args[2].items[0];
                  if (f.k === "str" || f.k === "num") inst.state.vars[nm] = f.v;
                  else if (f.k === "obj") f.entries.forEach(function (x) { if (x[0] === "value" && (x[1].k === "str" || x[1].k === "num")) inst.state.vars[nm] = x[1].v; });
                }
              }
            }
            e.args.forEach(scan);
          }
        })(parsed.statements[id].expr);
      });
    }

    function draw() {
      inst.drawing = true;
      try {
        var an = analyze(inst.text, inst.library, { streaming: inst.streaming, dataQueries: opts.dataQueries });
        inst.renderErrors = [];
        seedFilters(an.parsed);
        var evaluator = Evaluator(an.parsed, inst.library, { state: inst.state, data: getData });
        var b = Builder(doc, inst);
        var body = b.h("div", { className: "uil-body" + (inst.streaming ? " uil-streaming" : ""), "aria-busy": inst.streaming ? "true" : null });
        var rootNode = b.node(evaluator.root());
        if (rootNode) body.appendChild(rootNode);
        inst.actions = b.actions;
        inst.errors = an.errors.concat(inst.renderErrors);
        var shown = inst.errors.filter(function (e) { return e.code !== "orphaned"; });
        if (!inst.streaming && shown.length && opts.note !== false)
          body.appendChild(b.h("p", { className: "uil-note", role: "note" }, "Some of this answer couldn't be shown."));
        patch(host, host.firstChild, body);
      } finally { inst.drawing = false; }
    }

    // ---- events (delegated, so patched nodes never carry stale handlers)
    function up(el, attr) {
      while (el && el !== host) { if (el.getAttribute && el.getAttribute(attr) !== null) return el; el = el.parentNode; }
      return null;
    }
    function fire(action) {
      var handled = typeof opts.onAction === "function" ? opts.onAction(action) : undefined;
      if (handled === undefined && action.type === "open" && typeof window !== "undefined" && window.location) window.location.hash = action.href.slice(1);
    }
    function onClick(ev) {
      var t = up(ev.target, "data-uil-tab");
      if (t) {
        var parts = t.getAttribute("data-uil-tab").split("|");
        inst.state.ui[parts[0]] = Number(parts[1]);
        draw();
        var again = findAttr(host, "id", t.getAttribute("id"));
        if (again && again.focus) again.focus();
        return;
      }
      var b = up(ev.target, "data-uil-act");
      if (!b || b.disabled) return;
      var a = inst.actions[Number(b.getAttribute("data-uil-act"))];
      if (!a) return;
      if (ev.preventDefault) ev.preventDefault();
      if (a.__a === "assistant") fire({ type: "assistant", text: a.text });
      else if (a.__a === "open") fire({ type: "open", href: a.href });
    }
    function onKey(ev) {
      var t = up(ev.target, "data-uil-tab");
      if (!t) return;
      var parts = t.getAttribute("data-uil-tab").split("|"), n = Number(t.getAttribute("data-uil-count")), i = Number(parts[1]);
      var to = ev.key === "ArrowRight" ? (i + 1) % n : ev.key === "ArrowLeft" ? (i + n - 1) % n : ev.key === "Home" ? 0 : ev.key === "End" ? n - 1 : -1;
      if (to < 0) return;
      if (ev.preventDefault) ev.preventDefault();
      inst.state.ui[parts[0]] = to;
      draw();
      var nt = findAttr(host, "data-uil-tab", parts[0] + "|" + to);
      if (nt && nt.focus) nt.focus();
    }
    function onChange(ev) {
      var t = ev.target;
      if (!t || !t.getAttribute) return;
      var out = t.getAttribute("data-uil-out");
      if (out) { var o = findAttr(host, "id", out); if (o) o.textContent = String(t.value); }
      var v = t.getAttribute("data-uil-var");
      if (v !== null) {
        if (ev.type === "input" && t.getAttribute("type") !== "range") return;   // text filters re-query on change, sliders live
        inst.state.vars[v] = readControl(t);
        draw();
        return;
      }
      var f = up(t, "data-uil-form");
      if (f) {
        var fname = f.getAttribute("data-uil-form"), fst = inst.state.forms[fname] || {};
        if (!fst.submitted) { fst.dirty = true; inst.state.forms[fname] = fst; f.setAttribute("data-uil-dirty", ""); }
        var errId = t.getAttribute("aria-describedby");
        var eEl = errId ? findAttr(host, "id", errId) : null;
        if (eEl && eEl.textContent) { eEl.textContent = ""; t.removeAttribute("aria-invalid"); }
      }
    }
    function onSubmit(ev) {
      var f = up(ev.target, "data-uil-form");
      if (!f) return;
      if (ev.preventDefault) ev.preventDefault();
      var name = f.getAttribute("data-uil-form");
      if (inst.state.forms[name] && inst.state.forms[name].submitted) return;
      var res = collectForm(f, host);
      if (!res.ok) {
        var first = res.firstBad;
        if (first && first.focus) first.focus();
        return;
      }
      inst.state.forms[name] = { submitted: true, values: res.values };
      draw();
      fire({ type: "form", name: name, values: res.values, text: "Form " + name + " submitted: " + JSON.stringify(res.values) });
    }
    host.addEventListener("click", onClick);
    host.addEventListener("keydown", onKey);
    host.addEventListener("change", onChange);
    host.addEventListener("input", onChange);
    host.addEventListener("submit", onSubmit);

    draw();
    return {
      update: function (t, streaming) { if (inst.destroyed) return; inst.text = String(t || ""); inst.streaming = !!streaming; draw(); },
      destroy: function () {
        inst.destroyed = true;
        host.removeEventListener("click", onClick); host.removeEventListener("keydown", onKey);
        host.removeEventListener("change", onChange); host.removeEventListener("input", onChange);
        host.removeEventListener("submit", onSubmit);
        if (host.parentNode) host.parentNode.removeChild(host);
      },
      errors: function () { return inst.errors.slice(); },
      refresh: function () { if (!inst.destroyed) { inst.gen++; draw(); } },
      state: function () { return inst.state; },
      element: host
    };
  }

  function findAttr(rootEl, attr, value) {
    var kids = rootEl.childNodes || [];
    for (var i = 0; i < kids.length; i++) {
      var k = kids[i];
      if (k.nodeType !== 1) continue;
      if (k.getAttribute(attr) === value) return k;
      var r = findAttr(k, attr, value);
      if (r) return r;
    }
    return null;
  }
  function eachEl(rootEl, fn) {
    var kids = rootEl.childNodes || [];
    for (var i = 0; i < kids.length; i++) if (kids[i].nodeType === 1) { fn(kids[i]); eachEl(kids[i], fn); }
  }

  function readControl(el) {
    var kind = el.getAttribute("data-uil-kind");
    if (kind === "switch") return !!el.checked;
    if (kind === "slider" || kind === "number") return el.value === "" ? "" : Number(el.value);
    return el.value;
  }

  var EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  function checkRules(rules, v, label) {
    if (!isObj(rules)) return "";
    var empty = v === "" || v === null || v === undefined || v === false || (Array.isArray(v) && !v.length);
    if (rules.required && empty) return label + " is required.";
    if (empty) return "";
    if (rules.email && !EMAIL.test(String(v))) return label + " must be an email address.";
    var num = typeof v === "number" ? v : (typeof v === "string" && v.trim() !== "" && !isNaN(Number(v)) ? Number(v) : null);
    if (rules.min !== undefined && rules.min !== null) {
      if (num !== null && typeof rules.min === "number" && num < rules.min) return label + " must be at least " + rules.min + ".";
      if (typeof rules.min === "string" && String(v) < rules.min) return label + " must be on or after " + rules.min + ".";
    }
    if (rules.max !== undefined && rules.max !== null) {
      if (num !== null && typeof rules.max === "number" && num > rules.max) return label + " must be at most " + rules.max + ".";
      if (typeof rules.max === "string" && String(v) > rules.max) return label + " must be on or before " + rules.max + ".";
    }
    var len = Array.isArray(v) ? v.length : String(v).length;
    if (typeof rules.minLength === "number" && len < rules.minLength) return label + " needs at least " + rules.minLength + (Array.isArray(v) ? " choices." : " characters.");
    if (typeof rules.maxLength === "number" && len > rules.maxLength) return label + " allows at most " + rules.maxLength + (Array.isArray(v) ? " choices." : " characters.");
    return "";
  }

  function collectForm(form, host) {
    var values = {}, groups = {}, ok = true, firstBad = null;
    eachEl(form, function (el) {
      var kind = el.getAttribute("data-uil-kind"), name = el.getAttribute("data-uil-name");
      if (!kind || !name || el.getAttribute("data-uil-var") !== null) return;
      if (!groups[name]) groups[name] = { els: [], kind: kind };
      groups[name].els.push(el);
    });
    Object.keys(groups).forEach(function (name) {
      var g = groups[name], el0 = g.els[0], v;
      if (g.kind === "checkbox") v = g.els.filter(function (e) { return e.checked; }).map(function (e) { return e.value; });
      else if (g.kind === "radio") { v = ""; g.els.forEach(function (e) { if (e.checked) v = e.value; }); }
      else v = readControl(el0);
      values[name] = v;
      var rules = null;
      try { rules = JSON.parse(el0.getAttribute("data-uil-rules") || "null"); } catch (e) { rules = null; }
      var msg = checkRules(rules, v, el0.getAttribute("data-uil-label") || name);
      var errEl = findAttr(host, "id", el0.getAttribute("data-uil-err") || "");
      if (errEl) errEl.textContent = msg;
      g.els.forEach(function (e) { if (msg) e.setAttribute("aria-invalid", "true"); else e.removeAttribute("aria-invalid"); });
      if (msg) { ok = false; if (!firstBad) firstBad = el0; }
    });
    return { ok: ok, values: values, firstBad: firstBad };
  }

  // ------------------------------------------------------------------ markdown-lite (DOM only)
  function inline(ctx, text) {
    var out = [], re = /(\*\*([^*]+)\*\*)|(`([^`]+)`)|(\[([^\]]+)\]\(([^)\s]+)\))|(\*([^*]+)\*)|(_([^_]+)_)/g, last = 0, m;
    text = String(text);
    while ((m = re.exec(text))) {
      if (m.index > last) out.push(text.slice(last, m.index));
      if (m[1]) out.push(ctx.h("strong", null, m[2]));
      else if (m[3]) out.push(ctx.h("code", null, m[4]));
      else if (m[5]) {
        var href = safeUrl(m[7]);
        out.push(href ? ctx.h("a", { href: href, target: /^#/.test(href) ? null : "_blank", rel: /^#/.test(href) ? null : "noopener noreferrer" }, m[6]) : m[6]);
      } else if (m[8]) out.push(ctx.h("em", null, m[9]));
      else if (m[10]) out.push(ctx.h("em", null, m[11]));
      last = re.lastIndex;
    }
    if (last < text.length) out.push(text.slice(last));
    return out;
  }
  function markdown(ctx, text) {
    var blocks = [], list = null, para = [];
    function flushPara() { if (para.length) { blocks.push(ctx.h("p", null, inline(ctx, para.join(" ")))); para = []; } }
    String(text || "").replace(/\r\n?/g, "\n").split("\n").forEach(function (line) {
      var t = line.trim(), m;
      if ((m = /^[-*]\s+(.*)$/.exec(t)) || (m = /^\d+[.)]\s+(.*)$/.exec(t))) {
        flushPara();
        var ordered = /^\d/.test(t);
        if (!list || list.ordered !== ordered) { list = { ordered: ordered, el: ctx.h(ordered ? "ol" : "ul") }; blocks.push(list.el); }
        list.el.appendChild(ctx.h("li", null, inline(ctx, m[1])));
        return;
      }
      list = null;
      if (!t) { flushPara(); return; }
      if ((m = /^#{1,6}\s+(.*)$/.exec(t))) { flushPara(); blocks.push(ctx.h("p", { className: "uil-md-h" }, ctx.h("strong", null, inline(ctx, m[1])))); return; }
      para.push(t);
    });
    flushPara();
    return ctx.h("div", { className: "uil-md" }, blocks);
  }

  // ------------------------------------------------------------------ charts (hand-written SVG)
  function numArr(a) { return (Array.isArray(a) ? a : []).map(function (x) { var n = Number(x); return isFinite(n) ? n : 0; }); }
  function seriesOf(v) {
    return (Array.isArray(v) ? v : []).map(function (s, i) {
      if (s && s.__c === "Series") return { name: str(s.props.name), values: s.props.values || [] };
      if (isObj(s)) return { name: str(s.name !== undefined ? s.name : "Series " + (i + 1)), values: Array.isArray(s.values) ? s.values : [] };
      return null;
    }).filter(Boolean);
  }
  function niceMax(m) {
    if (m <= 0) return 1;
    var p = Math.pow(10, Math.floor(Math.log(m) / Math.LN10)), f = m / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
  }
  function short(s, n) { s = str(s); return s.length > n ? s.slice(0, n - 1) + "…" : s; }
  function legend(ctx, names) {
    if (names.length < 2) return null;
    return ctx.h("ul", { className: "uil-legend", "aria-hidden": "true" }, names.map(function (nm, i) {
      return ctx.h("li", null, ctx.h("span", { className: "uil-swatch uil-bg" + (i % 6) }), nm);
    }));
  }
  function dataTable(ctx, title, head, rows) {
    return ctx.h("table", { className: "uil-sr" }, ctx.h("caption", null, title + " (data)"),
      ctx.h("thead", null, ctx.h("tr", null, head.map(function (x) { return ctx.h("th", { scope: "col" }, str(x)); }))),
      ctx.h("tbody", null, rows.map(function (r) { return ctx.h("tr", null, r.map(function (c, i) { return ctx.h(i ? "td" : "th", i ? null : { scope: "row" }, i ? fmtNum(c) : str(c)); })); })));
  }
  function chartFrame(ctx, title, svgEl, leg, table, empty) {
    return ctx.h("figure", { className: "uil-chart" }, ctx.h("figcaption", null, title),
      empty ? ctx.h("p", { className: "uil-muted" }, "No data yet.") : [svgEl, leg, table]);
  }
  var W = 600, H = 240, ML = 46, MR = 12, MT = 12, MB = 36;
  function axes(ctx, max, n, labels, kids) {
    var pw = W - ML - MR, ph = H - MT - MB;
    for (var t = 0; t <= 4; t++) {
      var y = MT + ph - (ph * t) / 4;
      kids.push(ctx.svg("line", { x1: ML, x2: W - MR, y1: y, y2: y, className: "uil-grid" }));
      kids.push(ctx.svg("text", { x: ML - 6, y: y + 4, "text-anchor": "end", className: "uil-tick" }, fmtNum((max * t) / 4)));
    }
    var every = Math.max(1, Math.ceil(n / 10));
    labels.forEach(function (lb, i) {
      if (i % every) return;
      var x = n === 1 ? ML + pw / 2 : labels.xs ? labels.xs[i] : ML + (pw * (i + 0.5)) / n;
      kids.push(ctx.svg("text", { x: x, y: H - MB + 16, "text-anchor": "middle", className: "uil-tick" }, short(lb, 12)));
    });
  }
  function barChart(p, ctx) {
    var labels = (p.labels || []).map(str), ss = seriesOf(p.series), n = labels.length;
    var title = str(p.title), table = dataTable(ctx, title, ["Series"].concat(labels), ss.map(function (s) { return [s.name].concat(numArr(s.values)); }));
    if (!n || !ss.length) return chartFrame(ctx, title, null, null, null, true);
    var max = 0;
    labels.forEach(function (_, i) {
      if (p.stacked) max = Math.max(max, ss.reduce(function (a, s) { return a + Math.max(0, numArr(s.values)[i] || 0); }, 0));
      else ss.forEach(function (s) { max = Math.max(max, numArr(s.values)[i] || 0); });
    });
    max = niceMax(max);
    var pw = W - ML - MR, ph = H - MT - MB, gw = pw / n, kids = [];
    axes(ctx, max, n, labels, kids);
    labels.forEach(function (_, i) {
      var base = MT + ph, x0 = ML + gw * i + gw * 0.1;
      ss.forEach(function (s, j) {
        var v = Math.max(0, numArr(s.values)[i] || 0), hgt = (ph * v) / max;
        var bw = p.stacked ? gw * 0.8 : (gw * 0.8) / ss.length, x = p.stacked ? x0 : x0 + bw * j;
        kids.push(ctx.svg("rect", { x: x, y: base - hgt, width: Math.max(1, bw - 2), height: hgt, className: "uil-fill" + (j % 6) },
          ctx.svg("title", null, s.name + ", " + labels[i] + ": " + fmtNum(v))));
        if (p.stacked) base -= hgt;
      });
    });
    var el = ctx.svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": title + ". Bar chart; the data is in the table that follows.", preserveAspectRatio: "xMidYMid meet" }, kids);
    return chartFrame(ctx, title, el, legend(ctx, ss.map(function (s) { return s.name; })), table);
  }
  function lineChart(p, ctx, area) {
    var labels = (p.labels || []).map(str), ss = seriesOf(p.series), n = labels.length;
    var title = str(p.title), table = dataTable(ctx, title, ["Series"].concat(labels), ss.map(function (s) { return [s.name].concat(numArr(s.values)); }));
    if (!n || !ss.length) return chartFrame(ctx, title, null, null, null, true);
    var max = 0;
    ss.forEach(function (s) { numArr(s.values).forEach(function (v) { max = Math.max(max, v); }); });
    max = niceMax(max);
    var pw = W - ML - MR, ph = H - MT - MB, kids = [];
    var xs = labels.map(function (_, i) { return n === 1 ? ML + pw / 2 : ML + (pw * i) / (n - 1); });
    labels.xs = xs;
    axes(ctx, max, n, labels, kids);
    ss.forEach(function (s, j) {
      var vals = numArr(s.values).slice(0, n);
      var pts = vals.map(function (v, i) { return xs[i].toFixed(1) + " " + (MT + ph - (ph * Math.max(0, v)) / max).toFixed(1); });
      if (!pts.length) return;
      if (area) kids.push(ctx.svg("path", { d: "M" + xs[0].toFixed(1) + " " + (MT + ph) + " L" + pts.join(" L") + " L" + xs[pts.length - 1].toFixed(1) + " " + (MT + ph) + " Z", className: "uil-area uil-fill" + (j % 6) }));
      kids.push(ctx.svg("path", { d: "M" + pts.join(" L"), className: "uil-line uil-stroke" + (j % 6) }));
      vals.forEach(function (v, i) {
        kids.push(ctx.svg("circle", { cx: xs[i].toFixed(1), cy: (MT + ph - (ph * Math.max(0, v)) / max).toFixed(1), r: 3, className: "uil-fill" + (j % 6) },
          ctx.svg("title", null, s.name + ", " + labels[i] + ": " + fmtNum(v))));
      });
    });
    var el = ctx.svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": title + ". " + (area ? "Area" : "Line") + " chart; the data is in the table that follows." }, kids);
    return chartFrame(ctx, title, el, legend(ctx, ss.map(function (s) { return s.name; })), table);
  }
  function pieChart(p, ctx) {
    var labels = (p.labels || []).map(str), vals = numArr(p.values).map(function (v) { return Math.max(0, v); }), title = str(p.title);
    var total = vals.reduce(function (a, b) { return a + b; }, 0);
    var table = dataTable(ctx, title, ["Part", "Value"], labels.map(function (l, i) { return [l, vals[i] || 0]; }));
    if (!labels.length || !total) return chartFrame(ctx, title, null, null, null, true);
    var cx = 120, cy = 120, r = 100, ri = p.donut ? 55 : 0, a0 = -Math.PI / 2, kids = [];
    function pt(a, rad) { return (cx + rad * Math.cos(a)).toFixed(2) + " " + (cy + rad * Math.sin(a)).toFixed(2); }
    labels.forEach(function (lb, i) {
      var v = vals[i] || 0;
      if (!v) return;
      var a1 = a0 + (2 * Math.PI * v) / total, big = a1 - a0 > Math.PI ? 1 : 0, d;
      if (v === total) {
        d = "M" + pt(a0, r) + " A" + r + " " + r + " 0 1 1 " + pt(a0 + Math.PI, r) + " A" + r + " " + r + " 0 1 1 " + pt(a0, r) + " Z";
        if (ri) d += " M" + pt(a0, ri) + " A" + ri + " " + ri + " 0 1 0 " + pt(a0 + Math.PI, ri) + " A" + ri + " " + ri + " 0 1 0 " + pt(a0, ri) + " Z";
      } else if (ri) d = "M" + pt(a0, r) + " A" + r + " " + r + " 0 " + big + " 1 " + pt(a1, r) + " L" + pt(a1, ri) + " A" + ri + " " + ri + " 0 " + big + " 0 " + pt(a0, ri) + " Z";
      else d = "M" + cx + " " + cy + " L" + pt(a0, r) + " A" + r + " " + r + " 0 " + big + " 1 " + pt(a1, r) + " Z";
      kids.push(ctx.svg("path", { d: d, className: "uil-fill" + (i % 6) + " uil-slice", "fill-rule": "evenodd" },
        ctx.svg("title", null, lb + ": " + fmtNum(v) + " (" + Math.round((100 * v) / total) + "%)")));
      a0 = a1;
    });
    var el = ctx.svg("svg", { viewBox: "0 0 240 240", role: "img", className: "uil-pie", "aria-label": title + ". Pie chart; the data is in the table that follows." }, kids);
    var leg = ctx.h("ul", { className: "uil-legend", "aria-hidden": "true" }, labels.map(function (lb, i) {
      return ctx.h("li", null, ctx.h("span", { className: "uil-swatch uil-bg" + (i % 6) }), lb + " " + fmtNum(vals[i] || 0));
    }));
    return chartFrame(ctx, title, el, leg, table);
  }
  function radarChart(p, ctx) {
    var labels = (p.labels || []).map(str), ss = seriesOf(p.series), n = labels.length, title = str(p.title);
    var table = dataTable(ctx, title, ["Series"].concat(labels), ss.map(function (s) { return [s.name].concat(numArr(s.values)); }));
    if (n < 3 || !ss.length) return chartFrame(ctx, title, null, null, null, true);
    var max = 0;
    ss.forEach(function (s) { numArr(s.values).forEach(function (v) { max = Math.max(max, v); }); });
    max = niceMax(max);
    var cx = 150, cy = 130, r = 95, kids = [];
    function at(i, f) { var a = -Math.PI / 2 + (2 * Math.PI * i) / n; return [cx + r * f * Math.cos(a), cy + r * f * Math.sin(a)]; }
    [0.25, 0.5, 0.75, 1].forEach(function (f) {
      kids.push(ctx.svg("polygon", { points: labels.map(function (_, i) { return at(i, f).map(function (x) { return x.toFixed(1); }).join(","); }).join(" "), className: "uil-grid uil-nofill" }));
    });
    labels.forEach(function (lb, i) {
      var e = at(i, 1), t = at(i, 1.15);
      kids.push(ctx.svg("line", { x1: cx, y1: cy, x2: e[0].toFixed(1), y2: e[1].toFixed(1), className: "uil-grid" }));
      kids.push(ctx.svg("text", { x: t[0].toFixed(1), y: (t[1] + 4).toFixed(1), "text-anchor": "middle", className: "uil-tick" }, short(lb, 12)));
    });
    ss.forEach(function (s, j) {
      var v = numArr(s.values);
      kids.push(ctx.svg("polygon", { points: labels.map(function (_, i) { return at(i, Math.max(0, v[i] || 0) / max).map(function (x) { return x.toFixed(1); }).join(","); }).join(" "),
        className: "uil-area uil-fill" + (j % 6) + " uil-stroke" + (j % 6) }, ctx.svg("title", null, s.name)));
    });
    var el = ctx.svg("svg", { viewBox: "0 0 300 260", role: "img", "aria-label": title + ". Radar chart; the data is in the table that follows." }, kids);
    return chartFrame(ctx, title, el, legend(ctx, ss.map(function (s) { return s.name; })), table);
  }
  function scatterChart(p, ctx) {
    var ss = seriesOf(p.series), title = str(p.title), pts = [];
    ss.forEach(function (s, j) { (s.values || []).forEach(function (xy) { if (Array.isArray(xy) && xy.length >= 2 && isFinite(Number(xy[0])) && isFinite(Number(xy[1]))) pts.push([Number(xy[0]), Number(xy[1]), j, s.name]); }); });
    var table = dataTable(ctx, title, ["Series", str(p.xLabel || "x"), str(p.yLabel || "y")], pts.map(function (q) { return [q[3], q[0], q[1]]; }));
    if (!pts.length) return chartFrame(ctx, title, null, null, null, true);
    var xmin = Math.min.apply(null, pts.map(function (q) { return q[0]; })), xmax = Math.max.apply(null, pts.map(function (q) { return q[0]; }));
    var ymax = niceMax(Math.max.apply(null, pts.map(function (q) { return q[1]; })));
    if (xmax === xmin) { xmax += 1; xmin -= 1; }
    var pw = W - ML - MR, ph = H - MT - MB, kids = [];
    var ticks = [0, 1, 2, 3, 4].map(function (t) { return xmin + ((xmax - xmin) * t) / 4; });
    ticks.xs = ticks.map(function (_, t) { return ML + (pw * t) / 4; });
    if (p.xLabel || p.yLabel) kids.push(ctx.svg("text", { x: W - MR, y: H - 4, "text-anchor": "end", className: "uil-tick" }, str(p.xLabel || "") + (p.yLabel ? " / " + str(p.yLabel) : "")));
    axes(ctx, ymax, 0, [], kids);   // y grid only; the x axis is numeric
    ticks.forEach(function (tv, t) { kids.push(ctx.svg("text", { x: ticks.xs[t], y: H - MB + 16, "text-anchor": "middle", className: "uil-tick" }, fmtNum(tv))); });
    pts.forEach(function (q) {
      kids.push(ctx.svg("circle", { cx: (ML + (pw * (q[0] - xmin)) / (xmax - xmin)).toFixed(1), cy: (MT + ph - (ph * Math.max(0, q[1])) / ymax).toFixed(1), r: 4, className: "uil-fill" + (q[2] % 6) },
        ctx.svg("title", null, q[3] + ": " + fmtNum(q[0]) + ", " + fmtNum(q[1]))));
    });
    var el = ctx.svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": title + ". Scatter chart; the data is in the table that follows." }, kids);
    return chartFrame(ctx, title, el, legend(ctx, ss.map(function (s) { return s.name; })), table);
  }

  // ------------------------------------------------------------------ fields
  var FIELD_KINDS = { Input: 1, TextArea: 1, Select: 1, CheckBoxGroup: 1, RadioGroup: 1, Switch: 1, Slider: 1, DatePicker: 1 };
  function optionsOf(v) {
    return (Array.isArray(v) ? v : []).map(function (o) {
      if (isObj(o)) return { label: str(o.label !== undefined ? o.label : o.value), value: str(o.value !== undefined ? o.value : o.label) };
      return { label: str(o), value: str(o) };
    });
  }
  function field(kindName, p, ctx) {
    var name = str(p.name), label = str(p.label), id = ctx.id(ctx.key, name), errId = id + "-err";
    var filter = !ctx.inForm, rules = isObj(p.rules) ? p.rules : null;
    var cur = filter && Object.prototype.hasOwnProperty.call(ctx.state.vars, name) ? ctx.state.vars[name] : p.value;
    var common = function (kind, extra) {
      var a = { id: extra && extra.id || id, name: id, "data-uil-kind": kind, "data-uil-name": name, "data-uil-label": label,
        "data-uil-err": errId, "aria-describedby": errId, "data-uil-rules": rules ? JSON.stringify(rules) : null,
        "data-uil-var": filter ? name : null, required: rules && rules.required ? true : null };
      for (var k in extra || {}) if (k !== "id") a[k] = extra[k];
      return a;
    };
    var err = ctx.h("span", { id: errId, className: "uil-err", "aria-live": "polite" });
    var control;
    switch (kindName) {
      case "Input": {
        var t = p.type || "text";
        control = ctx.h("input", common(t === "number" ? "number" : "text", { type: t, value: cur === undefined || cur === null ? null : str(cur), placeholder: p.placeholder ? str(p.placeholder) : null,
          min: rules && rules.min !== undefined ? str(rules.min) : null, max: rules && rules.max !== undefined ? str(rules.max) : null, autocomplete: t === "email" ? "email" : null }));
        break;
      }
      case "TextArea":
        control = ctx.h("textarea", common("textarea", { rows: 3, placeholder: p.placeholder ? str(p.placeholder) : null }), cur === undefined || cur === null ? "" : str(cur));
        break;
      case "DatePicker":
        control = ctx.h("input", common("date", { type: "date", value: cur ? str(cur) : null,
          min: rules && typeof rules.min === "string" ? rules.min : null, max: rules && typeof rules.max === "string" ? rules.max : null }));
        break;
      case "Select":
        control = ctx.h("select", common("select"), optionsOf(p.options).map(function (o) {
          return ctx.h("option", { value: o.value, selected: cur !== undefined && cur !== null && str(cur) === o.value ? true : null }, o.label);
        }));
        break;
      case "Switch":
        control = ctx.h("input", common("switch", { type: "checkbox", role: "switch", checked: cur ? true : null }));
        return ctx.h("div", { className: "uil-field uil-switch" }, ctx.h("label", { "for": id }, control, " ", label), err);
      case "Slider": {
        var outId = id + "-out", v = cur === undefined || cur === null ? Number(p.min) : Number(cur);
        control = ctx.h("input", common("slider", { type: "range", min: str(p.min), max: str(p.max), step: p.step ? str(p.step) : null, value: str(v), "data-uil-out": outId }));
        return ctx.h("div", { className: "uil-field" }, ctx.h("label", { "for": id }, label, " ", ctx.h("output", { id: outId, "for": id }, str(v))), control, err);
      }
      case "CheckBoxGroup":
      case "RadioGroup": {
        var radio = kindName === "RadioGroup";
        var opts = optionsOf(p.options);
        return ctx.h("fieldset", { className: "uil-field uil-group", "aria-describedby": errId },
          ctx.h("legend", null, label),
          opts.map(function (o, i) {
            var oid = id + "-" + i;
            var on = radio ? cur !== undefined && cur !== null && str(cur) === o.value : Array.isArray(cur) && cur.map(str).indexOf(o.value) >= 0;
            return ctx.h("label", { className: "uil-opt", "for": oid }, ctx.h("input", common(radio ? "radio" : "checkbox", { id: oid, type: radio ? "radio" : "checkbox", value: o.value, checked: on ? true : null })), " ", o.label);
          }), err);
      }
    }
    return ctx.h("div", { className: "uil-field" }, ctx.h("label", { "for": id }, label), control, err);
  }

  // ------------------------------------------------------------------ the default components
  function rowsOf(p) { return Array.isArray(p.rows) ? p.rows : []; }
  function colsOf(v) {
    return (Array.isArray(v) ? v : [v]).map(function (c) {
      if (c && c.__c === "Col") return { label: str(c.props.label), key: c.props.key ? str(c.props.key) : str(c.props.label), type: c.props.type || "text" };
      if (isObj(c) && !c.__c) return { label: str(c.label !== undefined ? c.label : c.key), key: str(c.key !== undefined ? c.key : c.label), type: c.type || "text" };
      if (typeof c === "string") return { label: c, key: c, type: "text" };
      return null;
    }).filter(Boolean);
  }
  function cell(ctx, col, v) {
    if (v === null || v === undefined || v === "") return ctx.h("td", { className: col.type === "number" ? "uil-num" : null }, "—");
    switch (col.type) {
      case "number": return ctx.h("td", { className: "uil-num" }, fmtNum(v));
      case "date": { var s = str(v); return ctx.h("td", null, /^\d{4}-\d{2}-\d{2}/.test(s) ? s.slice(0, 10) : s); }
      case "tag": return ctx.h("td", null, ctx.h("span", { className: "uil-tag" }, str(v)));
      case "link": {
        var label = isObj(v) ? str(v.label || v.text || v.href || v.url) : str(v), href = safeUrl(isObj(v) ? str(v.href || v.url) : str(v));
        return ctx.h("td", null, href ? ctx.h("a", { href: href, target: /^#/.test(href) ? null : "_blank", rel: /^#/.test(href) ? null : "noopener noreferrer" }, label) : label);
      }
      default: return ctx.h("td", null, str(v));
    }
  }
  function itemTitle(ctx, it) {
    if (isObj(it) && !it.__c) return [ctx.h("strong", null, str(it.title !== undefined ? it.title : it.label)), it.text !== undefined ? ctx.h("span", { className: "uil-muted" }, " " + str(it.text)) : null];
    if (it && it.__c) return ctx.child(it);
    return str(it);
  }

  var RENDERERS = {
    Stack: function (p, c) { return c.h("div", { className: "uil-stack uil-" + (p.direction === "horizontal" ? "row" : "col") + " uil-gap-" + (p.gap || "medium") }, c.children(p.children)); },
    Card: function (p, c) { return c.h("section", { className: "uil-card uil-card-" + (p.variant || "default") }, c.children(p.children)); },
    CardHeader: function (p, c) { return c.h("header", { className: "uil-card-head" }, c.h("h3", null, str(p.title)), p.subtitle ? c.h("p", { className: "uil-muted" }, str(p.subtitle)) : null); },
    Section: function (p, c) { var hid = c.id(c.key, "h"); return c.h("section", { className: "uil-section", "aria-labelledby": hid }, c.h("h3", { id: hid }, str(p.title)), c.children(p.children)); },
    Tabs: function (p, c) {
      var items = (Array.isArray(p.items) ? p.items : [p.items]).filter(function (x) { return x && x.__c; });
      if (!items.length) return null;
      var key = c.key, sel = Math.min(Number(c.ui(key, 0)) || 0, items.length - 1);
      var tabs = [], panels = [];
      items.forEach(function (it, i) {
        var tid = c.id(key, "tab" + i), pid = c.id(key, "panel" + i);
        var label = it.__c === "TabItem" ? str(it.props.label) : "Tab " + (i + 1);
        tabs.push(c.h("button", { type: "button", role: "tab", id: tid, "aria-controls": pid, "aria-selected": i === sel ? "true" : "false",
          tabindex: i === sel ? "0" : "-1", className: "uil-tab", "data-uil-tab": key + "|" + i, "data-uil-count": String(items.length) }, label));
        panels.push(c.h("div", { role: "tabpanel", id: pid, "aria-labelledby": tid, hidden: i === sel ? null : true, className: "uil-tabpanel" },
          it.__c === "TabItem" ? c.children(it.props.children) : c.child(it)));
      });
      return c.h("div", { className: "uil-tabs" }, c.h("div", { role: "tablist", className: "uil-tablist" }, tabs), panels);
    },
    TabItem: function (p, c) { return c.h("section", { className: "uil-section" }, c.h("h3", null, str(p.label)), c.children(p.children)); },
    Accordion: function (p, c) { return c.h("div", { className: "uil-accordion" }, c.children(p.items)); },
    AccordionItem: function (p, c) { return c.h("details", { className: "uil-acc-item", open: p.open ? true : null }, c.h("summary", null, str(p.title)), c.h("div", { className: "uil-acc-body" }, c.children(p.children))); },
    Steps: function (p, c) { return c.h("ol", { className: "uil-steps" }, (p.items || []).map(function (it) { return c.h("li", null, itemTitle(c, it)); })); },
    Separator: function (p, c) { return c.h("hr", { className: "uil-sep" }); },
    TextContent: function (p, c) {
      var size = p.size || "default";
      return size === "title" ? c.h("h3", { className: "uil-title" }, str(p.text)) : c.h("p", { className: "uil-text uil-text-" + size }, str(p.text));
    },
    Markdown: function (p, c) { return markdown(c, p.text); },
    Table: function (p, c) {
      var cols = colsOf(p.columns), rows = rowsOf(p);
      if (!cols.length) return null;
      var cap = p.caption ? str(p.caption) : null;
      return c.h("div", { className: "uil-table-wrap", role: "region", tabindex: "0", "aria-label": cap || "Table" },
        c.h("table", { className: "uil-table" }, cap ? c.h("caption", null, cap) : null,
          c.h("thead", null, c.h("tr", null, cols.map(function (col) { return c.h("th", { scope: "col", className: col.type === "number" ? "uil-num" : null }, col.label); }))),
          c.h("tbody", null, rows.length ? rows.map(function (r) {
            return c.h("tr", null, cols.map(function (col, i) { return cell(c, col, Array.isArray(r) ? r[i] : isObj(r) ? r[col.key] : (i ? null : r)); }));
          }) : c.h("tr", null, c.h("td", { colspan: String(cols.length), className: "uil-muted" }, "No rows.")))));
    },
    Col: function () { return null; },
    Series: function () { return null; },
    BarChart: barChart,
    LineChart: function (p, c) { return lineChart(p, c, false); },
    AreaChart: function (p, c) { return lineChart(p, c, true); },
    PieChart: pieChart,
    RadarChart: radarChart,
    ScatterChart: scatterChart,
    Callout: function (p, c) {
      return c.h("div", { className: "uil-callout uil-" + (p.variant || "info"), role: "note" },
        c.h("strong", null, str(p.title)), p.text ? c.h("p", null, str(p.text)) : null);
    },
    Tag: function (p, c) { return c.h("span", { className: "uil-tag uil-tag-" + (p.variant || "neutral") }, str(p.text)); },
    TagBlock: function (p, c) {
      return c.h("div", { className: "uil-tagblock" }, (Array.isArray(p.items) ? p.items : [p.items]).map(function (t) {
        return t && t.__c ? c.child(t) : c.h("span", { className: "uil-tag uil-tag-neutral" }, str(t));
      }));
    },
    ListBlock: function (p, c) { return c.h(p.ordered ? "ol" : "ul", { className: "uil-list" }, (p.items || []).map(function (it) { return c.h("li", null, itemTitle(c, it)); })); },
    Progress: function (p, c) {
      var max = Number(p.max) > 0 ? Number(p.max) : 100, v = Math.max(0, Math.min(max, Number(p.value) || 0)), id = c.id(c.key, "p");
      return c.h("div", { className: "uil-progress" }, c.h("label", { "for": id }, p.label ? str(p.label) + " " : "", c.h("span", { className: "uil-muted" }, fmtNum(v) + " / " + fmtNum(max))),
        c.h("progress", { id: id, value: String(v), max: String(max) }, fmtNum(v) + " / " + fmtNum(max)));
    },
    Stat: stat, KPI: stat,
    Image: function (p, c) {
      var src = safeUrl(str(p.src), "image");
      if (!src) return null;
      return c.h("figure", { className: "uil-image" }, c.h("img", { src: src, alt: str(p.alt), loading: "lazy", referrerpolicy: "no-referrer" }), p.caption ? c.h("figcaption", null, str(p.caption)) : null);
    },
    FollowUps: function (p, c) {
      var items = (p.items || []).filter(function (x) { return x !== null && x !== undefined && (typeof x !== "object" || (x.__a)); });
      if (!items.length) return null;
      return c.h("div", { className: "uil-followups", role: "group", "aria-label": "Suggested follow-ups" }, items.map(function (x) {
        var label = typeof x === "object" ? x.text || x.href : str(x);
        return c.h("button", { type: "button", className: "uil-chip", "data-uil-act": c.action(x) }, label);
      }));
    },
    Button: function (p, c) {
      var id = c.action(p.action);
      return c.h("button", { type: "button", className: "uil-btn uil-btn-" + (p.variant || "secondary"), "data-uil-act": id, disabled: id === null ? true : null }, str(p.label));
    },
    Buttons: function (p, c) { return c.h("div", { className: "uil-buttons" }, c.children(p.items)); },
    Form: function (p, c) {
      var name = str(p.name), st = c.state.forms[name], sent = !!(st && st.submitted);
      var was = c.inForm;
      c.inForm = true;
      var kids = c.children(p.children);
      c.inForm = was;
      return c.h("form", { className: "uil-form", "data-uil-form": name, novalidate: true, "aria-label": name.replace(/_/g, " "),
        "data-uil-dirty": st && st.dirty && !sent ? true : null },
        c.h("fieldset", { disabled: sent ? true : null, className: "uil-fieldset" }, kids,
          c.h("div", { className: "uil-form-actions" }, c.h("button", { type: "submit", className: "uil-btn uil-btn-primary" }, sent ? "Sent" : str(p.submitLabel || "Send")))),
        sent ? c.h("p", { className: "uil-muted", role: "status" }, "Sent to Coco. She'll take it from here; anything that needs your OK still asks first.") : null);
    },
    FormControl: function (p, c) { return c.h("div", { className: "uil-formcontrol" }, c.child(p.child), p.hint ? c.h("p", { className: "uil-hint" }, str(p.hint)) : null); }
  };
  Object.keys(FIELD_KINDS).forEach(function (k) { RENDERERS[k] = function (p, c) { return field(k, p, c); }; });
  function stat(p, c) {
    var d = p.delta ? str(p.delta) : "";
    return c.h("div", { className: "uil-stat" }, c.h("div", { className: "uil-stat-v" }, typeof p.value === "number" || (typeof p.value === "string" && p.value.trim() !== "" && !isNaN(Number(p.value))) ? fmtNum(p.value) : str(p.value)),
      c.h("div", { className: "uil-stat-l" }, str(p.label)),
      d ? c.h("div", { className: "uil-delta " + (/^\s*-/.test(d) ? "uil-down" : /^\s*\+/.test(d) ? "uil-up" : "") }, d) : null,
      p.hint ? c.h("div", { className: "uil-hint" }, str(p.hint)) : null);
  }

  var defaultLibrary = defineLibrary((SPEC ? SPEC.components : []).map(function (c) {
    return { name: c.name, description: c.description, props: c.props, render: RENDERERS[c.name] };
  }));

  return {
    parse: function (text) { var p = parse(text); return { statements: p.statements, root: p.root, errors: p.errors.map(function (e) { return { code: e.code, message: e.message, line: e.line, id: e.id }; }) }; },
    validate: validate,
    render: render,
    promptFor: promptFor,
    defaultLibrary: defaultLibrary,
    defineLibrary: defineLibrary,
    isUiLang: isUiLang,
    safeUrl: safeUrl,
    CODES: CODES,
    SPEC: SPEC,
    version: 1
  };
});
