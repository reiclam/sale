#!/usr/bin/env python3
"""お買い物AIオピニオン 自動採点スクリプト

判定台帳（opinion/ledger.json）を読み、確認日（check_due）を過ぎた
「auto_price」判定について、確認URL（価格.comの価格推移ページ）から
最新の日別最安価格を取得し、採点ルールv1.0で採点して台帳へ書き戻す。

- 価格を取得できなかった判定は「検証不能」として理由つきで記録する（なかったことにしない）。
- 「manual」判定は採点せず、期限到来を一覧として出力する（手動検証の提醒）。
- 採点済み（status が 採点待ち でない）判定には触らない。

使い方: python3 scripts/score.py [--dry-run]
GitHub Actions から毎日実行される（.github/workflows/score.yml）。
"""
import json, os, re, sys, urllib.request
from datetime import date, datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "opinion", "ledger.json")
JST = timezone(timedelta(hours=9))
DRY = "--dry-run" in sys.argv

PRICE_RE = re.compile(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日[^¥]{0,60}?¥\s*([\d,]+)")
PRDLPRC_RE = re.compile(r"prdlprc:\s*(\d+)")

def fetch_latest_price(url):
    """確認URLから現在の最安価格を返す。(date, price) or None。

    価格.comのページは、現在の最安値をページ内の prdlprc として埋め込んでいるため、
    まずそれを使う（取得日＝価格の日付）。取れない場合は、日別テーブルの
    テキスト形式（YYYY年M月D日 … ¥価格）から最新日を拾う。
    """
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; OpinionScoreBot/1.0; +https://sale.reiclam.com/opinion/)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode("utf-8", errors="ignore")
    m = PRDLPRC_RE.search(raw)
    if m:
        return (datetime.now(JST).date(), int(m.group(1)))
    text = re.sub(r"<[^>]+>", " ", raw)
    text = text.replace("&#165;", "¥").replace("&yen;", "¥")
    best = None
    for y, mo, d, p in PRICE_RE.findall(text):
        dt = date(int(y), int(mo), int(d))
        price = int(p.replace(",", ""))
        if best is None or dt > best[0]:
            best = (dt, price)
    return best

def judge(conclusion, p0, p1):
    """採点ルールv1.0の価格部分。returns (result, note)"""
    if p0 is None or p1 is None:
        return None, None
    pct = (p1 - p0) / p0 * 100
    if conclusion == "買う":
        return ("外れ" if pct <= -5 else "的中"), pct
    if conclusion == "待つ":
        if pct <= -1: return "的中", pct
        if pct >= 1: return "外れ", pct
        return "中立", pct
    # 買わない／条件を変える は価格だけでは決めない（手動検証）
    return None, pct

def main():
    today = datetime.now(JST).date()
    with open(LEDGER) as f:
        ledger = json.load(f)
    changed = False
    manual_due = []
    for e in ledger["judgments"]:
        if e.get("status") != "採点待ち":
            continue
        due = date.fromisoformat(e["check_due"])
        if due > today:
            continue
        if e["check_type"] == "manual":
            manual_due.append(e["id"])
            continue
        # auto_price
        got = None
        try:
            got = fetch_latest_price(e["check_url"])
        except Exception as ex:
            got = None
            err = str(ex)
        else:
            err = None
        now_iso = datetime.now(JST).replace(microsecond=0).isoformat()
        if got is None:
            e["scoring"] = {"checked_at": now_iso, "result": "検証不能",
                            "reason": "確認URLから価格を取得できませんでした" + (f"（{err}）" if err else "")}
            e["status"] = "検証不能"
            changed = True
            print(f"{e['id']}: 検証不能（価格取得失敗）")
            continue
        price_date, price_now = got
        result, pct = judge(e["conclusion"], e["price_at_judgment"], price_now)
        if result is None:
            manual_due.append(e["id"])
            continue
        e["scoring"] = {"checked_at": now_iso, "price_date": price_date.isoformat(),
                        "price_at_judgment": e["price_at_judgment"], "price_at_check": price_now,
                        "diff_yen": price_now - e["price_at_judgment"], "diff_pct": round(pct, 2),
                        "result": result, "source": e["check_url"]}
        e["status"] = result
        changed = True
        print(f"{e['id']}: {result}（{e['price_at_judgment']}円 → {price_now}円, {pct:+.2f}%）")
    if manual_due:
        print("手動検証の期限到来（文章で結果を公開すること）:", ", ".join(manual_due))
    if changed and not DRY:
        ledger["last_scored_at"] = datetime.now(JST).replace(microsecond=0).isoformat()
        with open(LEDGER, "w") as f:
            json.dump(ledger, f, ensure_ascii=False, indent=1)
        print("ledger.json を更新しました")
    elif changed:
        print("[dry-run] 変更は保存しませんでした")
    else:
        print("採点対象の判定はありませんでした")

if __name__ == "__main__":
    main()
