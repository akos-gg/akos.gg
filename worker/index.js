/* akos.gg Worker: static site from ./dist, plus Agent Wrapped share links.
   /w/<data>      the share page, with og/twitter tags for that card
   /w/<data>.png  1200x630 preview image for LinkedIn, X, Slack */
import { initWasm, Resvg } from "@resvg/resvg-wasm";
import wasm from "@resvg/resvg-wasm/index_bg.wasm";
import display from "./fonts/bricolage-800.ttf";
import mono from "./fonts/plexmono-600.ttf";
import { TYPES, decode, cardTitle, cardRows } from "../public/card.js";

let ready;
const fonts = [new Uint8Array(display), new Uint8Array(mono)];
const x = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

/* the six rows that say the most, in this order */
const PRIORITY = ["Prompts", "Chats", "Word of the year", "Topic of the year", "Peak", "Shipped", "Top tool", "Swear jar",
  "Caught Claude out", "Languages", "Days active", "Typos forgiven"];

function svg(c){
  const [title, , pal] = TYPES[c.p];
  const rows = cardRows(c).sort((a, b) => PRIORITY.indexOf(a[0]) - PRIORITY.indexOf(b[0])).slice(0, 6);
  // ponytail: width estimated from character count (no text measuring in resvg), fine for these short strings
  const fit = (s, px, max) => Math.min(px, Math.floor(max / (String(s).length * 0.56)));
  const cells = rows.map(([k, v], i) => {
    const cx = 90 + (i % 3) * 350, cy = 300 + Math.floor(i / 3) * 120;
    return `<text x="${cx}" y="${cy}" font-family="IBM Plex Mono SemiBold" font-size="19" fill="#eaff5a" letter-spacing="2">${x(k.toUpperCase())}</text>
      <text x="${cx}" y="${cy + 48}" font-family="Bricolage Grotesque 96pt" font-size="${fit(v, 40, 320)}" fill="#fbf8ff">${x(v)}</text>`;
  }).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${pal[0]}"/><stop offset="1" stop-color="${pal[1]}"/></linearGradient></defs>
    <rect width="1200" height="630" fill="url(#g)"/>
    <circle cx="1080" cy="40" r="260" fill="${pal[2]}" opacity=".55"/>
    <rect x="40" y="40" width="1120" height="550" rx="32" fill="#0d0b1a"/>
    <text x="90" y="112" font-family="IBM Plex Mono SemiBold" font-size="22" fill="#fbf8ff" letter-spacing="2">${x(cardTitle(c).toUpperCase())}</text>
    <text x="90" y="200" font-family="Bricolage Grotesque 96pt" font-size="${fit(title, 84, 1000)}" fill="${pal[2]}">${x(title)}</text>
    ${cells}
    <text x="90" y="555" font-family="IBM Plex Mono SemiBold" font-size="20" fill="#fbf8ff" opacity=".7">Get yours → akos.gg/wrapped.txt</text>
  </svg>`;
}

async function png(c){
  ready ??= initWasm(wasm);
  await ready;
  const r = new Resvg(svg(c), {font: {fontBuffers: fonts, loadSystemFonts: false, defaultFontFamily: "Bricolage Grotesque 96pt"}});
  return r.render().asPng();
}

async function page(req, env, data, c){
  const res = await env.ASSETS.fetch(new URL("/w", req.url));
  const url = new URL(`/w/${data}`, req.url).href;
  const desc = cardRows(c).slice(0, 4).map(([k, v]) => `${k}: ${v}`).join(" · ");
  const meta = `<meta property="og:title" content="${x(cardTitle(c))}: ${x(TYPES[c.p][0])}">
<meta property="og:description" content="${x(desc)}. Get yours at akos.gg/wrapped.txt">
<meta property="og:url" content="${x(url)}">
<meta property="og:type" content="website">
<meta property="og:image" content="${x(url)}.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
`;
  const html = (await res.text()).replace(/<meta property="og:[^>]*>\n/g, "").replace("</head>", meta + "</head>");
  return new Response(html, {headers: {"content-type": "text/html; charset=utf-8", "cache-control": "public, max-age=300"}});
}

export default {
  async fetch(req, env, ctx){
    const m = new URL(req.url).pathname.match(/^\/w\/([A-Za-z0-9_-]+)(\.png)?$/);
    const c = m && decode(m[1]);
    if (!m) return env.ASSETS.fetch(req);
    if (!c) return env.ASSETS.fetch(new URL("/w", req.url));
    if (!m[2]) return page(req, env, m[1], c);
    const cache = caches.default, hit = await cache.match(req);
    if (hit) return hit;
    const res = new Response(await png(c), {headers: {"content-type": "image/png", "cache-control": "public, max-age=31536000, immutable"}});
    ctx.waitUntil(cache.put(req, res.clone()));
    return res;
  },
};
