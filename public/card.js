/* Agent Wrapped share card, shared by /w (browser) and the Worker (preview image).
   Card data comes from the link, so anyone can craft it: decode() checks every field.
   cardTitle/cardRows mirror template.html in akos-gg/agent-wrapped; keep them in step. */
export const TYPES = {
  conductor:["The Conductor","You don't write code anymore. You run an orchestra of agents.",["#2b3bff","#ff8fd6","#eaff5a"]],
  shipper:["The Shipper","Talk is cheap. You merged.",["#ff5a4e","#eaff5a","#3dffc0"]],
  detective:["The Detective","\"It works\" was never enough. You needed to know why.",["#3a0f4f","#3dffc0","#ff8fd6"]],
  night_owl:["The Night Owl","Your best ideas show up after everyone else logs off.",["#120a3a","#2b3bff","#ff8fd6"]],
  early_bird:["The Early Bird","Coffee, prompt, ship. All before standup.",["#ffb347","#ff5a4e","#eaff5a"]],
  novelist:["The Novelist","Your prompts have chapters.",["#3a0f4f","#ff5a4e","#ffd6a5"]],
  speedrunner:["The Speedrunner","\"yes\". \"go\". \"ship it\".",["#00c2ff","#3dffc0","#eaff5a"]],
  diplomat:["The Diplomat","Please and thank you, every time.",["#ff8fd6","#ffd6a5","#3dffc0"]],
  explorer:["The Explorer","Always somewhere new. Your agent has seen things.",["#0f7b6c","#3dffc0","#eaff5a"]],
  weekend_warrior:["The Weekend Warrior","Saturdays are for side projects.",["#ff5a4e","#2b3bff","#eaff5a"]],
};
const int = (n, max) => Number.isInteger(n) && n >= 0 && n <= max ? n : 0;
const txt = (s, max) => String(s ?? "").replace(/[^\p{L}\p{N} .,'’&+#-]/gu, "").slice(0, max);

export function decode(b64){
  try {
    if (!b64 || b64.length > 600) return null;
    const b = atob(b64.replace(/-/g, "+").replace(/_/g, "/"));
    const c = JSON.parse(new TextDecoder().decode(Uint8Array.from(b, ch => ch.charCodeAt(0))));
    return {n:txt(c.n, 20), p:TYPES[c.p] ? c.p : "explorer", u:c.u === "c" ? "c" : "p", y:int(c.y, 2100) || new Date().getFullYear(),
      c:int(c.c, 1e7), s:c.s ? 1 : 0, w:txt(c.w, 24), d:int(c.d, 366), h:int(c.h, 23), wd:int(c.wd, 6), t:txt(c.t, 24),
      m:int(c.m, 1e6), l:(Array.isArray(c.l) ? c.l : []).slice(0, 3).map(x => txt(x, 16)).filter(Boolean),
      j:int(c.j, 1e6), k:int(c.k, 1e7), r:int(c.r, 1e6), ty:int(c.ty, 1e4)};
  } catch { return null; }
}
export function cardTitle(c){ return `${c.n ? c.n + "'s" : "My"} ${c.u === "c" ? "Claude" : "agent"} wrapped ${c.y}`; }
export function cardRows(c){
  const f = n => Number(n).toLocaleString("en-US"), h12 = h => (h%12||12)+(h<12?" a.m.":" p.m."), DY = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"];
  const r = [[c.u === "c" ? "Chats" : "Prompts", f(c.c) + (c.s ? "+" : "")], [c.u === "c" ? "Topic of the year" : "Word of the year", `"${c.w}"`],
    ["Peak", `${DY[c.wd]}s, ${h12(c.h)}`], ["Days active", f(c.d)]];
  if (c.t) r.push(["Top tool", c.t]);
  if (c.u === "c") { r.push(["Caught Claude out", f(c.m) + " times"]); if ((c.l||[]).length) r.push(["Languages", c.l.join(", ")]); }
  else { r.push(["Swear jar", "€" + f(c.j)], ["Typos forgiven", f(c.ty) + (c.ty >= 12 ? "+" : "")], ["Shipped", `${f(c.k)} commits · ${f(c.r)} PRs`]); }
  return r;
}
