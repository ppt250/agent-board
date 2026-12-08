#!/usr/bin/env python3
"""多 Agent 工作台看板（可交互版）。
数据：ccusage 实测额度 + tasks.json 任务 + git 仓库。提供 /api JSON，前端可筛选/展开/切换/局部刷新。"""
import html, json, os, shutil, subprocess, sys
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
REPOS = {
    "MFG-ONE": os.path.expanduser("~/workspace/mfg-one"),
    "电商准备工具": os.path.expanduser("~/workspace/ecommerce-prep"),
    "Agent 工作台": os.path.expanduser("~/workspace/agent-workbench"),
}
CCUSAGE_BIN = next((p for p in (shutil.which("ccusage"),
                                 os.path.expanduser("~/.local/bin/ccusage"))
                    if p and os.path.exists(p)), "ccusage")
SNAPSHOT_PATH = os.environ.get("AB_SNAPSHOT")  # 快照模式：数据读该 JSON 文件（每次请求现读，git pull 后即生效）
ACCENT = "#0b5563"
ALERT = "#c2410c"
STATUS_COLOR = {
    "进行中": ACCENT, "待集成验收": ALERT, "待 π 拍板": ALERT,
    "已交付": "#3f7d4e", "已设定": "#3f7d4e", "已完成": "#3f7d4e",
}


def run(cmd, timeout=25):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout or ""
    except Exception:
        return ""


def ccusage_daily(source):
    out = run([CCUSAGE_BIN, source, "daily", "--json"], timeout=35)
    try:
        return json.loads(out).get("daily", [])
    except Exception:
        return []


def fmt_tokens(n):
    if n >= 1_000_000:
        return f"{n/1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n/1_000:.0f}K"
    return str(int(n))


def collect():
    if SNAPSHOT_PATH and os.path.exists(SNAPSHOT_PATH):
        try:
            with open(SNAPSHOT_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    today = datetime.now().strftime("%Y-%m-%d")
    week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    usage = {}
    per_day = {}
    for source in ("codex", "antigravity"):
        u = {"today_tok": 0, "today_cost": 0.0, "week_tok": 0, "week_cost": 0.0}
        for r in ccusage_daily(source):
            d = r.get("date", "")
            tok = r.get("totalTokens") or 0
            cost = r.get("costUSD") or r.get("totalCost") or 0.0
            per_day[d] = per_day.get(d, 0) + tok
            if d == today:
                u["today_tok"] += tok; u["today_cost"] += cost
            if d >= week_ago:
                u["week_tok"] += tok; u["week_cost"] += cost
        usage[source] = u
    series30 = []
    for i in range(29, -1, -1):
        d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        series30.append({"label": d[5:], "v": per_day.get(d, 0)})
    out = run(["ps", "aux"])
    procs = {"agy": 0, "codex": 0}
    for line in out.splitlines():
        if "agy --dangerously" in line or "agy -p" in line:
            procs["agy"] += 1
        if "codex" in line and "exec" in line:
            procs["codex"] += 1
    repos = []
    for name, path in REPOS.items():
        if not os.path.isdir(path):
            continue
        head = run(["git", "-C", path, "log", "-1", "--format=%h %s"]).strip()
        dirty = run(["git", "-C", path, "status", "--porcelain"]).strip()
        n = len([l for l in dirty.splitlines() if l]) if dirty else 0
        log = run(["git", "-C", path, "log", "-5", "--format=%h|%ad|%s", "--date=format:%m-%d %H:%M"]).strip()
        commits = []
        for line in log.splitlines():
            if "|" in line:
                h, t, s = line.split("|", 2)
                commits.append({"h": h, "t": t, "s": s})
        repos.append({"name": name, "head": head, "dirty": n, "commits": commits})
    try:
        with open(os.path.join(BASE, "tasks.json"), encoding="utf-8") as f:
            tj = json.load(f)
    except Exception:
        tj = {"tasks": [], "quota_notes": [], "updated": "—"}
    return {
        "now": datetime.now().strftime("%H:%M"),
        "usage": usage, "series30": series30, "procs": procs,
        "repos": repos, "tasks": tj.get("tasks", []),
        "quota_notes": tj.get("quota_notes", []), "updated": tj.get("updated", "—"),
    }


def wave_svg(days):
    mx = max([d["v"] for d in days] + [1])
    W, H, base, top = 640, 168, 132, 26
    n = len(days)
    step = (W - 56) / max(n - 1, 1)
    pts = [(28 + i * step, base - (d["v"] / mx) * (base - top)) for i, d in enumerate(days)]
    d_attr = f"M {pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(n - 1):
        p0 = pts[max(i - 1, 0)]; p1 = pts[i]; p2 = pts[i + 1]; p3 = pts[min(i + 2, n - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d_attr += f" C {c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    area = d_attr + f" L {pts[-1][0]:.1f},{base} L {pts[0][0]:.1f},{base} Z"
    parts = [f'<line x1="16" y1="{base}" x2="{W-8}" y2="{base}" stroke="#e3e8ef"/>']
    parts.append(f'<path class="wavefill" d="{area}" fill="url(#wgrad)"/>')
    parts.append(f'<path class="wavel" d="{d_attr}" fill="none" stroke="{ACCENT}" stroke-width="2.5" stroke-linecap="round"/>')
    label_idx = set(range(0, n, max(1, n // 7))) | {n - 1}
    for i, dd in enumerate(days):
        x, y = pts[i]
        if n <= 8 or i in label_idx:
            col = ACCENT if i == n - 1 else "#ffffff"
            parts.append(f'<circle class="pt" data-i="{i}" cx="{x:.0f}" cy="{y:.0f}" r="4.5" fill="{col}" stroke="{ACCENT}" stroke-width="2"/>')
            parts.append(f'<text x="{x:.0f}" y="{y-11:.0f}" font-size="11.5" font-weight="600" fill="#43536a" text-anchor="middle">{fmt_tokens(dd["v"])}</text>')
            parts.append(f'<text x="{x:.0f}" y="{base+19}" font-size="11" fill="#8a97a3" text-anchor="middle">{dd["label"]}</text>')
    defs = ('<defs><linearGradient id="wgrad" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0%" stop-color="{ACCENT}" stop-opacity=".34"/>'
            f'<stop offset="100%" stop-color="{ACCENT}" stop-opacity=".03"/></linearGradient></defs>')
    return f'<svg id="wavesvg" viewBox="0 0 {W} {H}" width="100%" role="img">{defs}<g class="wavebob">{"".join(parts)}</g></svg>'


CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,system-ui,"PingFang SC","Microsoft YaHei",sans-serif;background:#eef1f5;color:#131c28;-webkit-font-smoothing:antialiased}
.wrap{max-width:880px;margin:0 auto;padding:22px 16px 34px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;position:relative}
h1{font-size:26px;margin:0 0 5px;letter-spacing:-.01em}
.subtitle{color:#71808e;font-size:13px}
.pill{display:flex;align-items:center;gap:9px;background:#fff;border:1px solid #dde4ec;border-radius:999px;padding:8px 8px 8px 14px;font-size:12.5px;color:#43536a;box-shadow:0 1px 2px rgba(19,28,40,.04)}
.dot{width:7px;height:7px;border-radius:50%;background:#0b5563}
.btn{background:#fff;border:1px solid #dde4ec;border-radius:999px;padding:5px 12px;font-size:12.5px;color:#131c28;cursor:pointer;transition:transform .3s cubic-bezier(.28,.11,.32,1),background .3s}
.btn:hover{background:#f2f6f8}.btn:active{transform:scale(.96)}
.btn.spin{opacity:.55;pointer-events:none}
.strip{display:grid;grid-template-columns:repeat(6,1fr);background:#fff;border:1px solid #e1e7ee;border-radius:14px;margin-top:18px;overflow:hidden}
.kpi{padding:14px 16px;border-left:1px solid #edf1f5}
.kpi:first-child{border-left:none}
.klabel{font-size:12.5px;color:#71808e}
.kbig{font-size:27px;font-weight:650;margin:5px 0 3px;font-variant-numeric:tabular-nums}
.ksub{font-size:12px;color:#93a1af}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}
.card{background:#fff;border:1px solid #e1e7ee;border-radius:14px;padding:16px 18px}
.card h3{font-size:15px;margin:0}
.card .csub{font-size:12px;color:#93a1af}
.chead{display:flex;justify-content:space-between;align-items:center;gap:8px}
.seg{display:flex;background:#eef1f5;border-radius:999px;padding:3px;gap:2px}
.seg button{border:none;background:transparent;font-size:12px;padding:4px 11px;border-radius:999px;color:#5b6b76;cursor:pointer;transition:all .35s cubic-bezier(.28,.11,.32,1)}
.seg button.on{background:#fff;color:#131c28;font-weight:600;box-shadow:0 1px 3px rgba(19,28,40,.12)}
.qbig{font-size:30px;font-weight:650;color:#0b5563;font-variant-numeric:tabular-nums;margin:8px 0 2px}
.qrow{display:flex;justify-content:space-between;font-size:13px;color:#5b6b76;padding-top:8px;margin-top:8px;border-top:1px solid #f0f3f6}
.qrow b{color:#131c28;font-variant-numeric:tabular-nums}
.full{margin-top:14px}
.fnote{font-size:12px;color:#71808e;line-height:1.6;margin-top:7px}
.fnote b{color:#43536a}
.chips{display:flex;gap:7px;flex-wrap:wrap}
.chip{border:1px solid #dde4ec;background:#fff;font-size:12.5px;padding:5px 13px;border-radius:999px;color:#43536a;cursor:pointer;transition:all .35s cubic-bezier(.28,.11,.32,1)}
.chip.on{background:#0b5563;border-color:#0b5563;color:#fff;font-weight:600}
.trow{display:flex;gap:16px;padding:13px 0;border-top:1px solid #f0f3f6;cursor:pointer;transition:opacity .4s,transform .4s}
.trow:first-of-type{border-top:none}
.trow.hide{display:none}
.tmain{flex:1;min-width:0}
.ttop{display:flex;justify-content:space-between;gap:8px}
.tproj{font-size:12px;color:#0b5563;font-weight:600}
.tstatus{font-size:12px;font-weight:600}
.ttitle{font-size:15px;font-weight:600;margin:3px 0 4px}
.tnote{font-size:12.5px;color:#5b6b76;line-height:1.55}
.tagent{font-size:11.5px;color:#93a1af;margin-top:3px}
.tdetail{max-height:0;overflow:hidden;transition:max-height .6s cubic-bezier(.28,.11,.32,1),opacity .5s;opacity:0}
.trow.open .tdetail{max-height:180px;opacity:1}
.tdetail .inner{margin-top:9px;background:#f6f8fa;border:1px solid #edf1f5;border-radius:10px;padding:10px 12px;font-size:12.5px;color:#43536a;line-height:1.65}
.tbar{width:170px;flex:none;padding-top:24px}
.bar{height:7px;background:#e8edf1;border-radius:99px;overflow:hidden;position:relative}
.bar i{display:block;height:100%;border-radius:99px;transition:width 1.5s cubic-bezier(.28,.11,.32,1);position:relative;overflow:hidden}
.bar i::after{content:"";position:absolute;inset:0;background:linear-gradient(115deg,transparent 30%,rgba(255,255,255,.5) 50%,transparent 70%);transform:translateX(-110%);animation:flow 2.6s ease-in-out infinite}
@keyframes flow{55%,100%{transform:translateX(110%)}}
.tpct{font-size:12px;color:#71808e;text-align:right;margin-top:5px;font-variant-numeric:tabular-nums}
.chev{color:#b6c2cc;font-size:12px;transition:transform .45s cubic-bezier(.28,.11,.32,1);display:inline-block;margin-left:5px}
.trow.open .chev{transform:rotate(90deg)}
.rrow{padding:9px 0;border-top:1px solid #f0f3f6;cursor:pointer}
.rrow:first-of-type{border-top:none}
.rline{display:flex;justify-content:space-between;gap:10px;font-size:13px}
.rname{font-weight:600}
.rmeta{color:#93a1af;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rcommits{max-height:0;overflow:hidden;transition:max-height .6s cubic-bezier(.28,.11,.32,1),opacity .5s;opacity:0}
.rrow.open .rcommits{max-height:240px;opacity:1}
.rcommits .c{display:flex;gap:9px;font-size:12px;color:#5b6b76;padding:5px 0 0;font-variant-numeric:tabular-nums}
.rcommits .c b{color:#0b5563;font-weight:600;flex:none}
.rcommits .c span{flex:none;color:#93a1af}
.wavebob{animation:bob 5.5s ease-in-out infinite}
@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-3.5px)}}
.wavel{stroke-dasharray:1400;stroke-dashoffset:1400}
.rv.in .wavel{animation:draw 2.2s cubic-bezier(.4,0,.2,1) forwards .15s}
@keyframes draw{to{stroke-dashoffset:0}}
.wavefill{opacity:0;transition:opacity 1.1s ease .8s}
.rv.in .wavefill{opacity:1}
.pt{cursor:pointer}
.pt:hover{r:6.5}
#tip{position:fixed;z-index:60;background:#131c28;color:#fff;font-size:12px;padding:6px 10px;border-radius:8px;pointer-events:none;opacity:0;transition:opacity .25s;transform:translate(-50%,-130%)}
.rv{opacity:0;transform:translateY(28px) scale(.985);transition:opacity .95s cubic-bezier(.28,.11,.32,1),transform .95s cubic-bezier(.28,.11,.32,1)}
.rv.in{opacity:1;transform:none}
@media (hover:hover){.card{transition:transform .55s cubic-bezier(.28,.11,.32,1),box-shadow .55s cubic-bezier(.28,.11,.32,1)}.card:hover{transform:translateY(-3px);box-shadow:0 14px 34px -18px rgba(19,28,40,.25)}}
.stickybar{opacity:0;pointer-events:none;position:fixed;top:0;left:0;right:0;z-index:50;background:rgba(238,241,245,.8);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid rgba(225,231,238,.9);transform:translateY(-105%);transition:transform .55s cubic-bezier(.28,.11,.32,1),opacity .4s}
.stickybar.show{opacity:1;pointer-events:auto;transform:none}
.stickybar .in{display:flex;justify-content:space-between;align-items:center;max-width:880px;margin:0 auto;padding:9px 16px;font-size:13px}
.stickybar span{color:#71808e;font-size:12px}
.hero-waves{position:absolute;left:0;right:0;bottom:-24px;height:52px;overflow:hidden;pointer-events:none}
.hero-waves svg{position:absolute;bottom:0;width:200%;height:52px;animation:slide 9s linear infinite}
.hero-waves svg.back{animation-duration:15s;opacity:.5;animation-direction:reverse}
@keyframes slide{from{transform:translateX(0)}to{transform:translateX(-50%)}}
footer{color:#93a1af;font-size:12px;margin-top:16px;line-height:1.6}
.toast{position:fixed;left:50%;bottom:26px;transform:translate(-50%,20px);background:#131c28;color:#fff;font-size:13px;padding:9px 16px;border-radius:999px;opacity:0;pointer-events:none;transition:all .5s cubic-bezier(.28,.11,.32,1);z-index:70}
.toast.show{opacity:1;transform:translate(-50%,0)}
@media (max-width:720px){.strip{grid-template-columns:repeat(2,1fr)}.kpi{border-top:1px solid #edf1f5}.grid{grid-template-columns:1fr}.trow{flex-direction:column;gap:6px}.tbar{width:100%;padding-top:2px}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}.rv{opacity:1;transform:none}.wavel{stroke-dashoffset:0}.wavefill{opacity:1}}
"""

JS = r"""
<script>
(function(){
  var D = JSON.parse(document.getElementById("data").textContent);
  var ease = function(t){ return 1 - Math.pow(1 - t, 4); };
  function fmtTok(n){ if(n>=1e6) return (n/1e6).toFixed(1)+"M"; if(n>=1e3) return Math.round(n/1e3)+"K"; return ""+Math.round(n); }
  function countUp(el, target, kind){
    var t0 = null, dur = 1300;
    function step(ts){ if(!t0) t0 = ts; var p = Math.min((ts-t0)/dur, 1), v = target*ease(p);
      el.textContent = kind==="tok" ? fmtTok(v) : ""+Math.round(v);
      if(p<1) requestAnimationFrame(step); }
    requestAnimationFrame(step);
  }
  // 滚动显现 + 数字/进度条动画
  document.querySelectorAll(".bar i").forEach(function(b){ b.setAttribute("data-w", b.style.width); b.style.width = "0%"; });
  var io = new IntersectionObserver(function(es){
    es.forEach(function(e){ if(!e.isIntersecting) return; var el = e.target; el.classList.add("in");
      el.querySelectorAll("[data-count]").forEach(function(c){ countUp(c, parseFloat(c.getAttribute("data-count")), c.getAttribute("data-kind")); });
      el.querySelectorAll(".bar i").forEach(function(b){ b.style.width = b.getAttribute("data-w"); });
      io.unobserve(el); });
  }, {threshold: .15});
  document.querySelectorAll(".rv").forEach(function(el){ io.observe(el); });

  // 任务筛选
  var chips = document.querySelectorAll(".chip");
  chips.forEach(function(ch){ ch.addEventListener("click", function(){
    chips.forEach(function(c){ c.classList.remove("on"); }); ch.classList.add("on");
    var f = ch.getAttribute("data-f");
    document.querySelectorAll(".trow").forEach(function(r){
      var s = r.getAttribute("data-status");
      var show = f==="all" || s===f || (f==="doing" && (s==="进行中"||s==="待集成验收"));
      r.classList.toggle("hide", !show);
    });
  });});
  // 任务展开
  document.querySelectorAll(".trow").forEach(function(r){ r.addEventListener("click", function(){ r.classList.toggle("open"); }); });
  // 仓库展开
  document.querySelectorAll(".rrow").forEach(function(r){ r.addEventListener("click", function(){ r.classList.toggle("open"); }); });

  // 额度卡 今日/近7天 切换
  document.querySelectorAll(".seg").forEach(function(seg){
    var card = seg.closest(".card"), big = card.querySelector(".qbig"), sub = card.querySelector(".qsub2");
    seg.querySelectorAll("button").forEach(function(b){ b.addEventListener("click", function(){
      seg.querySelectorAll("button").forEach(function(x){ x.classList.remove("on"); }); b.classList.add("on");
      var v = parseFloat(b.getAttribute("data-v")), c = b.getAttribute("data-c");
      countUp(big, v, "tok"); sub.textContent = b.getAttribute("data-l") + " · 等值 " + c;
    });});
  });

  // 趋势图 7/30 天切换（前端按同一份数据重绘为简化柱形提示：改走刷新接口取图）
  var rangeSeg = document.getElementById("rangeseg");
  if(rangeSeg){ rangeSeg.querySelectorAll("button").forEach(function(b){ b.addEventListener("click", function(){
    rangeSeg.querySelectorAll("button").forEach(function(x){ x.classList.remove("on"); }); b.classList.add("on");
    refresh(b.getAttribute("data-r"));
  });});}

  // 趋势点提示
  var tip = document.getElementById("tip");
  function bindPts(){
    document.querySelectorAll("#wavesvg .pt").forEach(function(p){
      p.addEventListener("click", function(ev){
        var i = parseInt(p.getAttribute("data-i")), days = window.__days || [];
        var d = days[i]; if(!d) return;
        tip.textContent = d.label + " · " + fmtTok(d.v) + " tokens";
        tip.style.left = ev.clientX + "px"; tip.style.top = ev.clientY + "px"; tip.style.opacity = 1;
        setTimeout(function(){ tip.style.opacity = 0; }, 1800);
      });
    });
  }
  window.__days = D.series30.slice(-7); bindPts();

  // 局部刷新（不整页重载）
  var rbtn = document.getElementById("rbtn"), toast = document.getElementById("toast");
  function toastMsg(m){ toast.textContent = m; toast.classList.add("show"); setTimeout(function(){ toast.classList.remove("show"); }, 2200); }
  function refresh(range){
    rbtn.classList.add("spin"); rbtn.textContent = "刷新中…";
    fetch("/api" + (range ? ("?range=" + range) : "")).then(function(r){ return r.json(); }).then(function(nd){
      D = nd;
      document.getElementById("dtime").textContent = nd.now;
      document.getElementById("sbtime").textContent = "数据截至 " + nd.now;
      document.getElementById("chartwrap").innerHTML = nd.chart;
      window.__days = range === "30" ? nd.series30 : nd.series30.slice(-7);
      bindPts();
      var card = document.getElementById("chartcard"); card.classList.add("in");
      card.querySelectorAll(".wavel").forEach(function(w){ w.style.animation = "none"; void w.offsetWidth; w.style.animation = ""; });
      rbtn.classList.remove("spin"); rbtn.textContent = "立即刷新";
      toastMsg("数据已更新 · " + nd.now);
    }).catch(function(){ rbtn.classList.remove("spin"); rbtn.textContent = "立即刷新"; toastMsg("刷新失败，稍后再试"); });
  }
  rbtn.addEventListener("click", function(){ refresh(document.querySelector("#rangeseg button.on") ? document.querySelector("#rangeseg button.on").getAttribute("data-r") : "7"); });
  setInterval(function(){ refresh(document.querySelector("#rangeseg button.on") ? document.querySelector("#rangeseg button.on").getAttribute("data-r") : "7"); }, 60000);

  // 粘性顶栏 + 页眉视差
  var sb = document.getElementById("sb"), hw = document.getElementById("hw"), ticking = false;
  window.addEventListener("scroll", function(){
    if(ticking) return; ticking = true;
    requestAnimationFrame(function(){ var y = window.scrollY || 0;
      sb.classList.toggle("show", y > 150);
      if(hw && y < 300){ hw.style.transform = "translateY(" + (y*.16) + "px)"; hw.style.opacity = Math.max(1 - y/340, 0.25); }
      ticking = false; });
  }, {passive: true});
})();
</script>
"""


def render(range_days=7):
    data = collect()
    cx, ag = data["usage"]["codex"], data["usage"]["antigravity"]
    tasks = data["tasks"]
    procs = data["procs"]
    running = procs["agy"] + procs["codex"]
    done = len([t for t in tasks if t.get("status") in ("已交付", "已完成", "已设定")])
    tt_tok = cx["today_tok"] + ag["today_tok"]
    tt_cost = cx["today_cost"] + ag["today_cost"]
    tw = cx["week_tok"] + ag["week_tok"]
    days = data["series30"][-range_days:]

    def kpi(label, big, sub, alert=False, raw=None, kind=None):
        color = ALERT if alert else "#131c28"
        attrs = f' data-count="{raw}" data-kind="{kind}"' if raw is not None else ""
        return (f'<div class="kpi"><div class="klabel">{label}</div>'
                f'<div class="kbig" style="color:{color}"{attrs}>{big}</div>'
                f'<div class="ksub">{sub}</div></div>')

    kpis = "".join([
        kpi("今日总消耗", fmt_tokens(tt_tok), f"tokens · 等值 ${tt_cost:.2f}", raw=int(tt_tok), kind="tok"),
        kpi("Codex 今日", fmt_tokens(cx["today_tok"]), f"近 7 天 {fmt_tokens(cx['week_tok'])}", raw=int(cx["today_tok"]), kind="tok"),
        kpi("agy 今日", fmt_tokens(ag["today_tok"]), f"近 7 天 {fmt_tokens(ag['week_tok'])}", raw=int(ag["today_tok"]), kind="tok"),
        kpi("近 7 天总消耗", fmt_tokens(tw), "两 agent 合计", raw=int(tw), kind="tok"),
        kpi("任务完成", f"{done}/{len(tasks)}", "已交付或已设定"),
        kpi("agent 在跑", str(running), "0 表示当前空闲", alert=running == 0, raw=int(running), kind="int"),
    ])

    def qcard(title, sub, u):
        return f"""
        <section class="card rv"><div class="chead"><h3>{title}</h3>
          <div class="seg"><button class="on" data-v="{int(u['today_tok'])}" data-c="${u['today_cost']:.2f}" data-l="今日 tokens">今日</button><button data-v="{int(u['week_tok'])}" data-c="${u['week_cost']:.2f}" data-l="近 7 天 tokens">近 7 天</button></div></div>
          <div class="qbig" data-count="{int(u['today_tok'])}" data-kind="tok">{fmt_tokens(u['today_tok'])}</div>
          <div class="qsub2" style="font-size:12px;color:#93a1af">今日 tokens · 等值 ${u['today_cost']:.2f}</div>
          <div class="qrow"><span>{sub}</span><b>近 7 天 {fmt_tokens(u['week_tok'])} · ${u['week_cost']:.2f}</b></div></section>"""

    notes = "".join(
        f'<div class="fnote"><b>{html.escape(n["pool"])}</b>：{html.escape(n["text"])}</div>'
        for n in data.get("quota_notes", []))

    rows = ""
    for t in tasks:
        color = STATUS_COLOR.get(t["status"], "#5b6b76")
        p = int(t.get("progress", 0))
        rows += f"""
        <div class="trow" data-status="{html.escape(t['status'])}">
          <div class="tmain">
            <div class="ttop"><span class="tproj">{html.escape(t['project'])}</span>
            <span class="tstatus" style="color:{color}">{html.escape(t['status'])}<span class="chev">›</span></span></div>
            <div class="ttitle">{html.escape(t['title'])}</div>
            <div class="tnote">{html.escape(t.get('note',''))}</div>
            <div class="tdetail"><div class="inner">负责：{html.escape(t.get('agent',''))}<br>进度：{p}% · 状态：{html.escape(t['status'])}<br>{html.escape(t.get('note',''))}</div></div>
          </div>
          <div class="tbar"><div class="bar"><i style="width:{p}%;background:{color}"></i></div><div class="tpct">{p}%</div></div>
        </div>"""

    repos = ""
    for r in data["repos"]:
        commits = "".join(
            f'<div class="c"><b>{html.escape(c["h"])}</b><span>{html.escape(c["t"])}</span>{html.escape(c["s"])}</div>'
            for c in r["commits"])
        repos += f"""
        <div class="rrow"><div class="rline"><span class="rname">{html.escape(r['name'])}<span class="chev">›</span></span>
        <span class="rmeta">{html.escape(r['head'])} · 未提交 {r['dirty']} 处</span></div>
        <div class="rcommits">{commits}</div></div>"""

    wave1 = ('<svg viewBox="0 0 2400 56" preserveAspectRatio="none"><path d="M0,38 Q300,60 600,38 T1200,38 T1800,38 T2400,38 L2400,56 L0,56 Z" fill="#0b5563" opacity=".13"/></svg>')
    wave2 = ('<svg class="back" viewBox="0 0 2400 56" preserveAspectRatio="none"><path d="M0,30 Q300,55 600,30 T1200,30 T1800,30 T2400,30 L2400,56 L0,56 Z" fill="#0b5563" opacity=".08"/></svg>')
    chart = wave_svg(days)
    data_json = json.dumps({**data, "chart": chart}, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent 工作台</title><style>{CSS}</style></head><body>
<div class="wrap">
<div class="stickybar" id="sb"><div class="in"><b>Agent 工作台</b><span id="sbtime">数据截至 {data['now']}</span></div></div>
<header>
  <div class="hwrap" id="hw"><h1>Agent 工作台</h1><div class="subtitle">额度与任务 · 点按卡片可展开 · 筛选、切换与刷新都是活的</div></div>
  <div class="pill"><span class="dot"></span>数据截至 <span id="dtime">{data['now']}</span> · 60 秒自动刷新 <button class="btn" id="rbtn">立即刷新</button></div>
  <div class="hero-waves">{wave2}{wave1}</div>
</header>
<section class="strip rv">{kpis}</section>
<div class="grid">
  {qcard("Codex", "ChatGPT Plus 池", cx)}
  {qcard("agy", "Antigravity（Gemini 等）", ag)}
</div>
<section class="card full rv" id="chartcard"><div class="chead"><h3>消耗趋势</h3>
  <div class="seg" id="rangeseg"><button class="{'on' if range_days==7 else ''}" data-r="7">近 7 天</button><button class="{'on' if range_days==30 else ''}" data-r="30">近 30 天</button></div></div>
  <div id="chartwrap">{chart}</div>{notes}</section>
<section class="card full rv"><div class="chead"><h3>任务</h3>
  <div class="chips"><button class="chip on" data-f="all">全部</button><button class="chip" data-f="doing">进行中</button><button class="chip" data-f="待 π 拍板">待我拍板</button><button class="chip" data-f="已交付">已交付</button></div></div>
  {rows}</section>
<section class="card full rv"><div class="chead"><h3>仓库</h3><span class="csub">点按看最近提交</span></div>{repos}</section>
<footer>任务状态更新于 {html.escape(str(data.get('updated','—')))}，由 Agent 在派活/交付时维护。额度由 ccusage 实时统计，金额为等值估算；agy 两池剩余 % 只能在其面板查看，看板不造数。</footer>
</div>
<div id="tip"></div><div class="toast" id="toast"></div>
<script type="application/json" id="data">{data_json}</script>
{JS}
</body></html>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api"):
            rng = 30 if "range=30" in self.path else 7
            data = collect()
            data["chart"] = wave_svg(data["series30"][-rng:])
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path not in ("/", "/index.html"):
            self.send_response(404); self.end_headers(); return
        body = render().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    if "--snapshot-out" in sys.argv:
        out_path = sys.argv[sys.argv.index("--snapshot-out") + 1]
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(collect(), f, ensure_ascii=False)
        print(f"snapshot written: {out_path}")
        sys.exit(0)
    port = int(os.environ.get("AB_PORT", "8790"))
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
