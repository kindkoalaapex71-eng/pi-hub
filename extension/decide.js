// Research Hub Relay 0.5.0 - the small decisions behind Coco's bubble, kept apart so they can be tested without Chrome.
// Loaded by background.js (importScripts) and by tests/fake_bubble_ext.js (require).

(function (root) {
  "use strict";
  const DAY = 86400000;
  const MAX_PAGES = 400;          // pages remembered for "you visit this a lot"
  const OFFER_VISITS = 4;          // visits in the last 2 weeks...
  const OFFER_DAYS = 2;            // ...on at least this many different days
  const OFFER_AGAIN = 3 * DAY;     // after "Not now", wait this long before asking again
  const FILL_WINDOW = 3 * 60000;   // sign-in tries are counted over this long
  const FILL_MAX = 2;              // most sign-in tries in that window, so a wrong password can't lock the account
  const SIGNIN_WORDS = ["/login", "/signin", "/sign-in", "/sso", "/saml", "/oauth", "/authorize", "/auth/", "accounts.google.com", "login.microsoftonline.com", "servicelogin", "/idp/", "launchpad.classlink.com"];
  const SKIP_HOSTS = [/^127\.0\.0\.1$/, /^localhost$/, /^www\.google\.[a-z.]+$/, /^mail\.google\.com$/, /^chrome\.google\.com$/, /^chromewebstore\.google\.com$/, /^newtab$/];

  function hostOf(url) { try { return new URL(url).hostname.toLowerCase(); } catch (e) { return ""; } }

  function isSignInUrl(url) {
    const u = String(url || "").toLowerCase();
    return SIGNIN_WORDS.some((w) => u.includes(w));
  }

  // The page a visit counts towards: site and path, no query or #. "" = never counted or offered.
  function pageKey(url) {
    let u;
    try { u = new URL(url); } catch (e) { return ""; }
    if (u.protocol !== "https:") return "";
    if (SKIP_HOSTS.some((r) => r.test(u.hostname))) return "";
    if (isSignInUrl(url)) return "";
    return u.origin + (u.pathname.replace(/\/+$/, "") || "");
  }

  function dayOf(now) { return Math.floor(now / DAY); }

  function noteVisit(visits, key, now) {
    visits = visits || {};
    if (!key) return visits;
    const v = visits[key] || { days: [], n: 0, last: 0 };
    const cut = dayOf(now) - 14;
    v.days = v.days.filter((d) => d > cut);
    if (!v.days.includes(dayOf(now))) v.days.push(dayOf(now));
    if (now - v.last > 60000) v.n = (v.last && now - v.last > 14 * DAY ? 0 : v.n) + 1;   // a reload within a minute isn't another visit
    v.last = now;
    visits[key] = v;
    const keys = Object.keys(visits);
    if (keys.length > MAX_PAGES) keys.sort((a, b) => visits[a].last - visits[b].last).slice(0, keys.length - MAX_PAGES).forEach((k) => delete visits[k]);
    return visits;
  }

  // prefs: {connected: {key: time}, never: {key: true}, later: {key: time}}
  function shouldOffer(visits, key, prefs, now) {
    if (!key) return false;
    prefs = prefs || {};
    if ((prefs.connected || {})[key] || (prefs.never || {})[key]) return false;
    if (now - ((prefs.later || {})[key] || 0) < OFFER_AGAIN) return false;
    const v = (visits || {})[key];
    return !!v && v.n >= OFFER_VISITS && v.days.length >= OFFER_DAYS;
  }

  // tries: {host: [times]} -> may it fill this sign-in now?
  function fillAllowed(tries, host, now) {
    return ((tries || {})[host] || []).filter((t) => now - t < FILL_WINDOW).length < FILL_MAX;
  }

  function noteFill(tries, host, now) {
    tries = tries || {};
    tries[host] = ((tries[host] || []).filter((t) => now - t < FILL_WINDOW)).concat([now]);
    return tries;
  }

  // Should a sign-in page offer "save this so I can keep you signed in"? Only when this tab was just on a page you
  // connected with "keep me signed in" on (it sent you here to sign in), or you asked from the popup.
  function offerSignin(cameFrom, keepHosts, now) {
    return !!cameFrom && now - cameFrom.at < 3 * 60000 && !!(keepHosts || {})[cameFrom.host];
  }

  // A sensible first guess at what a page is for: school sites lean "class".
  function guessKind(url) {
    const h = hostOf(url);
    if (/\.instructure\.com$|^classroom\.google\.com$|\.wcpss\.net$|^docs\.google\.com$/.test(h)) return "school";
    if (/scholar\.google|pubmed|ncbi\.nlm\.nih\.gov|arxiv\.org|jstor\.org|researchgate\.net|sciencedirect\.com|nature\.com/.test(h)) return "research";
    return "general";
  }

  // Canvas home (or the dashboard): offer "All my classes".
  function canvasRoot(url) {
    try { const u = new URL(url); return /\.instructure\.com$/.test(u.hostname) && /^\/?$|^\/(courses)?\/?$/.test(u.pathname); } catch (e) { return false; }
  }

  const api = { hostOf, isSignInUrl, pageKey, noteVisit, shouldOffer, fillAllowed, noteFill, offerSignin, guessKind, canvasRoot, OFFER_VISITS, OFFER_DAYS, FILL_MAX };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.Decide = api;
})(typeof self !== "undefined" ? self : this);
