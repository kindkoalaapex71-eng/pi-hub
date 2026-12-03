// Coco's bubble: when it offers a page, which pages count, and the sign-in try limit (extension/decide.js).
// Run from pi-hub/:  node tests/bubble_decide_test.js      (prints "ok N checks" or throws)
"use strict";
const assert = require("assert");
const D = require("../extension/decide.js");
let n = 0;
const ok = (v, m) => { assert.ok(v, m); n++; };
const eq = (a, b, m) => { assert.deepStrictEqual(a, b, m); n++; };

const DAY = 86400000, t0 = Date.UTC(2026, 11, 1, 15);

eq(D.pageKey("https://wcpss.instructure.com/courses/12?x=1#a"), "https://wcpss.instructure.com/courses/12");
eq(D.pageKey("http://example.com/"), "", "plain http never counts");
eq(D.pageKey("https://accounts.google.com/signin/v2"), "", "sign-in pages never count");
eq(D.pageKey("https://mail.google.com/mail/u/0"), "", "mail never counts");
eq(D.pageKey("https://127.0.0.1:8811/"), "");

// Four visits on one day: not yet. A visit on a second day: offer.
const key = D.pageKey("https://wcpss.instructure.com/");
let v = {};
for (let i = 0; i < 4; i++) v = D.noteVisit(v, key, t0 + i * 2 * 60000);
ok(!D.shouldOffer(v, key, {}, t0 + DAY / 4), "one day isn't enough");
v = D.noteVisit(v, key, t0 + DAY);
ok(D.shouldOffer(v, key, {}, t0 + DAY), "4+ visits on 2 days");
// Reloading within a minute isn't a visit.
let r = {};
for (let i = 0; i < 10; i++) r = D.noteVisit(r, "https://x.com/a", t0 + i * 1000);
eq(r["https://x.com/a"].n, 1);
// Not now, never, and connected all quiet it.
ok(!D.shouldOffer(v, key, { later: { [key]: t0 + DAY } }, t0 + DAY * 2), "not now waits 3 days");
ok(D.shouldOffer(v, key, { later: { [key]: t0 } }, t0 + DAY * 3.5), "...then asks again");
ok(!D.shouldOffer(v, key, { never: { [key]: true } }, t0 + DAY));
ok(!D.shouldOffer(v, key, { connected: { [key]: 1 } }, t0 + DAY));

// At most 2 sign-in tries in 3 minutes, so a wrong password can't lock the account.
let tries = {};
ok(D.fillAllowed(tries, "wakeid.wcpss.net", t0));
tries = D.noteFill(tries, "wakeid.wcpss.net", t0);
tries = D.noteFill(tries, "wakeid.wcpss.net", t0 + 1000);
ok(!D.fillAllowed(tries, "wakeid.wcpss.net", t0 + 2000));
ok(D.fillAllowed(tries, "wakeid.wcpss.net", t0 + 4 * 60000));
ok(D.fillAllowed(tries, "other.example.com", t0 + 2000));

// Offer to remember a sign-in only right after a page you asked to keep you signed in.
ok(D.offerSignin({ host: "wcpss.instructure.com", at: t0 }, { "wcpss.instructure.com": true }, t0 + 5000));
ok(!D.offerSignin({ host: "wcpss.instructure.com", at: t0 }, {}, t0 + 5000));
ok(!D.offerSignin({ host: "wcpss.instructure.com", at: t0 }, { "wcpss.instructure.com": true }, t0 + 10 * 60000));
ok(!D.offerSignin(null, { x: true }, t0));

eq(D.guessKind("https://wcpss.instructure.com/courses/1"), "school");
eq(D.guessKind("https://pubmed.ncbi.nlm.nih.gov/1"), "research");
eq(D.guessKind("https://github.com/x"), "general");
ok(D.canvasRoot("https://wcpss.instructure.com/"));
ok(D.canvasRoot("https://wcpss.instructure.com/courses"));
ok(!D.canvasRoot("https://wcpss.instructure.com/courses/5/assignments"));
ok(D.isSignInUrl("https://wakeid.wcpss.net/idp/profile/SAML2"));

console.log("ok " + n + " checks");
