#!/usr/bin/env python3
"""台帳（opinion/ledger.json）の採点結果を opinion/index.html へ反映する。

自動採点（scripts/score.py）は台帳JSONだけを更新していたため、
採点結果がページ表示に反映されなかった。このスクリプトを
GitHub Actions で score.py の直後に実行し、ページも同じコミットで
更新することで、台帳と表示が食い違わないようにする。

反映先は index.html 内のマーカー:
- data-score="total|scored|hit_rate" の数字と data-score="scored_label|hit_label" の注記
- 各判定カードの <td id="score-OP-xxxx">（答え合わせ欄）
"""
import html
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEDGER = os.path.join(ROOT, "opinion", "ledger.json")
PAGE = os.path.join(ROOT, "opinion", "index.html")


def esc(s):
    return html.escape(str(s), quote=True)


def yen(n):
    return "¥" + format(int(n), ",")


def cell_html(e):
    chk = "価格の自動採点" if e["check_type"] == "auto_price" else "手動検証（結果を文章で公開）"
    price = (f'判定時の確認価格：{yen(e["price_at_judgment"])}' if e.get("price_at_judgment")
             else "判定時の確認価格：価格そのものへの判定ではないため、なし")
    disp = "確認日未到来・途中経過（採点待ち）" if e.get("interim_scoring") else e["status"]
    head = f'確認日：{esc(e["check_due"])}／方法：{chk}／状態：{esc(disp)}<br>{price}'
    s = e.get("scoring")
    if not s:
        it = e.get("interim_scoring")
        if not it:
            return head
        parts = [head, f'<br><strong>途中経過（{esc(it["checked_at"][:10])}時点の確認・未確定）</strong>'
                 f'：この時点では「{esc(it["result"])}」と記録しましたが、確認日がまだ到来していないため確定ではありません。'
                 f'確定は確認日（{esc(e["check_due"])}）に正規の採点で行います。']
        if it.get("verification"):
            parts.append(f'<br>{esc(it["verification"])}')
        if it.get("reason"):
            parts.append(f'<br>{esc(it["reason"])}')
        srcs = it.get("sources") or []
        if srcs:
            links = "／".join(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(t)}</a>'
                               for t, u in srcs)
            parts.append(f'<br>途中確認の出典：{links}')
        return "".join(parts)
    parts = [head, f'<br><strong>答え合わせ結果：{esc(s["result"])}</strong>'
             f'（採点実施：{esc(s["checked_at"][:10])}）']
    if s.get("price_at_check") is not None:
        parts.append(f'<br>確認日の最安価格：{yen(s["price_at_check"])}'
                     f'（判定時{yen(s["price_at_judgment"])}から{s["diff_yen"]:+,}円、{s["diff_pct"]:+.2f}%）')
    if s.get("verification"):
        parts.append(f'<br>{esc(s["verification"])}')
    if s.get("reason"):
        parts.append(f'<br>{esc(s["reason"])}')
    srcs = s.get("sources") or ([["確認URL", s["source"]]] if s.get("source") else [])
    if srcs:
        links = "／".join(f'<a href="{esc(u)}" target="_blank" rel="noopener">{esc(t)}</a>'
                           for t, u in srcs)
        parts.append(f'<br>検証の出典：{links}')
    return "".join(parts)


def main():
    ledger = json.load(open(LEDGER))
    judgments = ledger["judgments"]
    page = open(PAGE).read()

    total = len(judgments)
    scored = [e for e in judgments if e["status"] != "採点待ち"]
    hit = sum(1 for e in scored if e["status"] == "的中")
    miss = sum(1 for e in scored if e["status"] == "外れ")
    neutral = sum(1 for e in scored if e["status"] == "中立")
    unverifiable = sum(1 for e in scored if e["status"] == "検証不能")
    denom = hit + miss
    hit_rate = f"{hit / denom * 100:.1f}%" if denom else "—"
    last = (ledger.get("last_scored_at") or "")[:10]

    values = {
        "total": f"{total}件",
        "scored": f"{len(scored)}件",
        "hit_rate": hit_rate,
        "scored_label": (f"採点済み（的中{hit}件／外れ{miss}件／中立{neutral}件／検証不能{unverifiable}件、"
                         f"最終採点{last}）" + (f"。ほかに確認日未到来・途中経過{total - len(scored)}件" if total > len(scored) else "")
                         if scored else "採点済み"),
        "hit_label": (f"的中率（的中{hit}件／的中+外れ{denom}件。中立・検証不能は分母に入れていません）"
                      if denom else "的中率（採点が始まってから公開します）"),
    }
    for key, val in values.items():
        page, n = re.subn(rf'(data-score="{key}"[^>]*>)[^<]*(</)', rf'\g<1>{esc(val)}\g<2>', page)
        if n == 0:
            print(f"警告: マーカー data-score={key} がページにありません")

    for e in judgments:
        page, n = re.subn(rf'(<td id="score-{e["id"]}">).*?(</td>)',
                          lambda m: m.group(1) + cell_html(e) + m.group(2),
                          page, flags=re.S)
        if n == 0:
            print(f'警告: 判定カード score-{e["id"]} がページにありません')

    open(PAGE, "w").write(page)
    print(f"index.html を台帳に合わせて更新しました（判定{total}件、採点済み{len(scored)}件、"
          f"的中{hit}／外れ{miss}／中立{neutral}／検証不能{unverifiable}）")


if __name__ == "__main__":
    main()
