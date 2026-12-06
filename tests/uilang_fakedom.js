// A tiny fake DOM for testing web/uilang.js under node (no jsdom here). Only what the library uses, plus helpers.
// innerHTML / outerHTML / insertAdjacentHTML throw: the tests prove the library never takes that route.
"use strict";

class Node {
  constructor(doc, type) { this.ownerDocument = doc; this.nodeType = type; this.parentNode = null; this.childNodes = []; this._listeners = {}; }
  get firstChild() { return this.childNodes[0] || null; }
  get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
  _detach(n) { if (n.parentNode) { const p = n.parentNode; p.childNodes.splice(p.childNodes.indexOf(n), 1); n.parentNode = null; } }
  appendChild(n) { this._detach(n); n.parentNode = this; this.childNodes.push(n); return n; }
  append(...ns) { ns.forEach((n) => this.appendChild(typeof n === "string" ? this.ownerDocument.createTextNode(n) : n)); }
  insertBefore(n, ref) {
    if (!ref) return this.appendChild(n);
    this._detach(n); n.parentNode = this; this.childNodes.splice(this.childNodes.indexOf(ref), 0, n); return n;
  }
  removeChild(n) { const i = this.childNodes.indexOf(n); if (i < 0) throw new Error("not a child"); this.childNodes.splice(i, 1); n.parentNode = null; return n; }
  replaceChild(n, old) { const i = this.childNodes.indexOf(old); if (i < 0) throw new Error("not a child"); this._detach(n); this.childNodes[i] = n; n.parentNode = this; old.parentNode = null; return old; }
  get textContent() { return this.nodeType === 3 ? this.nodeValue : this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(v) { if (this.nodeType === 3) { this.nodeValue = String(v); return; } this.childNodes.forEach((c) => (c.parentNode = null)); this.childNodes = []; if (v !== "") this.appendChild(this.ownerDocument.createTextNode(String(v))); }
  addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); }
  removeEventListener(t, fn) { this._listeners[t] = (this._listeners[t] || []).filter((f) => f !== fn); }
  dispatchEvent(ev) {
    ev.target = ev.target || this;
    for (let n = this; n; n = n.parentNode) { (n._listeners[ev.type] || []).slice().forEach((fn) => fn(ev)); if (ev._stop) break; }
    return !ev.defaultPrevented;
  }
}

class Text extends Node { constructor(doc, v) { super(doc, 3); this.nodeValue = String(v); } }

class Element extends Node {
  constructor(doc, tag, ns) {
    super(doc, 1);
    this.namespaceURI = ns || "http://www.w3.org/1999/xhtml";
    this.tagName = ns && ns !== "http://www.w3.org/1999/xhtml" ? tag : tag.toUpperCase();
    this._attrs = [];
  }
  get attributes() { return this._attrs.map((a) => ({ name: a.name, value: a.value })); }
  setAttribute(n, v) {
    n = String(n).toLowerCase() === n ? n : n;   // keep case (SVG viewBox)
    const a = this._attrs.find((x) => x.name === n);
    if (a) a.value = String(v); else this._attrs.push({ name: n, value: String(v) });
  }
  getAttribute(n) { const a = this._attrs.find((x) => x.name === n); return a ? a.value : null; }
  hasAttribute(n) { return this.getAttribute(n) !== null; }
  removeAttribute(n) { this._attrs = this._attrs.filter((x) => x.name !== n); }
  get id() { return this.getAttribute("id") || ""; }
  get disabled() {
    if (this.hasAttribute("disabled")) return true;
    for (let p = this.parentNode; p && p.nodeType === 1; p = p.parentNode) if (p.tagName === "FIELDSET" && p.hasAttribute("disabled")) return true;
    return false;
  }
  get value() {
    if (this._value !== undefined) return this._value;
    if (this.tagName === "SELECT") {
      const opts = []; walk(this, (e) => { if (e.tagName === "OPTION") opts.push(e); });
      const sel = opts.find((o) => o.hasAttribute("selected")) || opts[0];
      return sel ? (sel.getAttribute("value") !== null ? sel.getAttribute("value") : sel.textContent) : "";
    }
    if (this.tagName === "TEXTAREA") return this.textContent;
    const v = this.getAttribute("value");
    return v === null ? (this.getAttribute("type") === "checkbox" || this.getAttribute("type") === "radio" ? "on" : "") : v;
  }
  set value(v) { this._value = String(v); }
  get checked() { return this._checked !== undefined ? this._checked : this.hasAttribute("checked"); }
  set checked(v) { this._checked = !!v; }
  focus() { this.ownerDocument.activeElement = this; }
  get innerHTML() { throw new Error("innerHTML read is not allowed in tests"); }
  set innerHTML(_) { throw new Error("innerHTML write is not allowed"); }
  get outerHTML() { throw new Error("outerHTML is not allowed"); }
  insertAdjacentHTML() { throw new Error("insertAdjacentHTML is not allowed"); }
}

class Document {
  constructor() { this.activeElement = null; this.body = new Element(this, "body"); }
  createElement(t) { return new Element(this, t); }
  createElementNS(ns, t) { return new Element(this, t, ns); }
  createTextNode(v) { return new Text(this, v); }
}

function walk(n, fn) { (n.childNodes || []).forEach((c) => { if (c.nodeType === 1) { fn(c); walk(c, fn); } }); }
function all(root, pred) { const out = []; walk(root, (e) => { if (pred(e)) out.push(e); }); return out; }
function byTag(root, tag) { return all(root, (e) => e.tagName.toUpperCase() === tag.toUpperCase()); }
function byAttr(root, name, value) { return all(root, (e) => e.getAttribute(name) !== null && (value === undefined || e.getAttribute(name) === value)); }
function event(type, extra) {
  return Object.assign({ type, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() { this._stop = true; } }, extra || {});
}
function fire(el, type, extra) { const ev = event(type, extra); ev.target = el; el.dispatchEvent(ev); return ev; }

// A readable serialisation for assertions (attribute values are escaped the way a browser would print them).
function html(n) {
  if (n.nodeType === 3) return n.nodeValue.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const tag = n.tagName.toLowerCase();
  const attrs = n._attrs.map((a) => ` ${a.name}="${a.value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;")}"`).join("");
  return `<${tag}${attrs}>${n.childNodes.map(html).join("")}</${tag}>`;
}

module.exports = { Document, walk, all, byTag, byAttr, event, fire, html };
