import requests, time, json, os

PASS_MARK = 70
TRADES, SEEN = "paper_trades.jsonl", "seen.json"

def get(url):
    try:
        return requests.get(url, timeout=10).json()
    except Exception:
        return None

def price_of(mint):
    d = get(f"https://api.dexscreener.com/latest/dex/tokens/{mint}")
    try:
        return float(d["pairs"][0]["priceUsd"])
    except Exception:
        return None

def score(mint):
    d = get(f"https://api.dexscreener.com/latest/dex/tokens/{mint}")
    r = get(f"https://api.rugcheck.xyz/v1/tokens/{mint}/report")
    if not d or not d.get("pairs") or not r:
        return 0, ["no data"], None
    p = d["pairs"][0]
    price = float(p.get("priceUsd") or 0)
    if r.get("mintAuthority") or r.get("freezeAuthority"):
        return 0, ["authority active"], price
    if r.get("rugged"):
        return 0, ["rugged"], price

    s, notes = 0, []
    liq = (p.get("liquidity") or {}).get("usd", 0)
    vol = (p.get("volume") or {}).get("h24", 0)
    tx = (p.get("txns") or {}).get("h1", {})
    buys, sells = tx.get("buys", 0), tx.get("sells", 0)
    age = (time.time() * 1000 - p.get("pairCreatedAt", 0)) / 60000
    top10 = sum(h.get("pct", 0) for h in (r.get("topHolders") or [])[:10])

    if liq >= 30000: s += 25
    elif liq >= 10000: s += 12
    else: notes.append("low liq")
    if vol >= liq * 1.5: s += 15
    else: notes.append("weak vol")
    if sells > 0 and 1.0 <= buys / sells <= 3.0: s += 15
    else: notes.append("odd buy/sell")
    if 30 <= age <= 1440: s += 15
    else: notes.append("age")
    if top10 < 30: s += 20
    else: notes.append(f"top10 {top10:.0f}%")
    if r.get("score", 99999) < 1000: s += 10
    else: notes.append("rugcheck high")
    return s, notes, price

def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default

# 1) scan new coins
seen = set(load(SEEN, []))
trades = []
if os.path.exists(TRADES):
    trades = [json.loads(l) for l in open(TRADES) if l.strip()]

for t in (get("https://api.dexscreener.com/token-profiles/latest/v1") or []):
    if t.get("chainId") != "solana":
        continue
    m = t["tokenAddress"]
    if m in seen:
        continue
    seen.add(m)
    sc, notes, price = score(m)
    print(m[:6], sc, notes)
    if sc >= PASS_MARK and price:
        trades.append({"t": time.time(), "mint": m, "score": sc, "entry": price})
        print("PAPER BUY", m, sc)

# 2) grade old trades
now = time.time()
for t in trades:
    for label, secs in (("1h", 3600), ("24h", 86400)):
        key = "p" + label
        if key not in t and now - t["t"] >= secs:
            t[key] = price_of(t["mint"]) or 0.0

# 3) stats
lines = [f"Paper trades: {len(trades)}"]
for label in ("1h", "24h"):
    rets = [t["p" + label] / t["entry"] - 1 for t in trades if "p" + label in t]
    if rets:
        wins = sum(r > 0 for r in rets)
        lines.append(f"{label}: {len(rets)} graded, win rate {wins/len(rets):.0%}, "
                     f"avg return {sum(rets)/len(rets):.1%}")
open("results.txt", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))

with open(TRADES, "w") as f:
    for t in trades:
        f.write(json.dumps(t) + "\n")
json.dump(sorted(seen), open(SEEN, "w"))
