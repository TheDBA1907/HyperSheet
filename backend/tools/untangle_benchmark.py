"""Untangle Data ölçümü: gerçek Excel dosyalarına bilerek hata koyar, kaçını bulduğunu sayar.

Kullanım (backend klasöründe):  python tools/untangle_benchmark.py KLASOR [--limit 50] [--seed 11] [--per-file 3]
Dosyalar değiştirilmez; bozulan kopyalar geçici klasöre yazılır.
"""
from __future__ import annotations

import argparse
import random
import re
import sys
import tempfile
import warnings
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import load_workbook  # noqa: E402

from app.services import excel_xray, formula_scan  # noqa: E402

ADDRESS = re.compile(r"(?<![A-Za-z$!:])([A-Z]{1,2})(\d+)(?![\d(])")


def position(keys, r, c) -> str:
    """orta: iki yanında aynı formül · uç: yalnızca bir yanında · tekil: hiç yok"""
    k, best = keys[(r, c)], "tekil"
    for dr, dc in ((1, 0), (0, 1)):
        same = (keys.get((r - dr, c - dc)) == k) + (keys.get((r + dr, c + dc)) == k)
        if same == 2:
            return "orta"
        if same:
            best = "uç"
    return best


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--per-file", type=int, default=3)
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    total, planted, found = Counter(), Counter(), Counter()
    with tempfile.TemporaryDirectory() as tmp:
        for path in sorted(args.folder.glob("*.xlsx")):
            if total["dosya"] >= args.limit:
                break
            if path.stat().st_size > 1_500_000:
                total["atlanan: büyük"] += 1
                continue
            try:
                wb = load_workbook(path)
            except Exception:
                total["atlanan: açılamadı"] += 1
                continue
            spots, keys = [], {}
            for ws in wb.worksheets:
                ws._images, ws._charts = [], []
                keys[ws.title] = {}
                for (r, c), v in formula_scan.read_cells(ws).items():
                    text = formula_scan.formula_text(v)
                    if text:
                        keys[ws.title][(r, c)] = excel_xray.parse_formula(text, r, c)[0]
                        if isinstance(v, str) and "#REF!" not in v:
                            spots.append((ws.title, r, c))
            if len(spots) < 20:
                total["atlanan: 20'den az formül"] += 1
                continue
            total["dosya"] += 1
            rnd = random.Random(f"{args.seed}:{path.name}")
            try:
                x = excel_xray.to_dict(excel_xray.analyze(str(path)))
            except Exception as error:
                total["çöken"] += 1
                print(f"ÇÖKTÜ {path.name}: {error!r}")
                continue
            total["formül"] += x["formulas"]
            total["karşılaştırılan"] += x["compared"]
            total["uyarı"] += len(x["issues"])
            before = {(i["sheet"], i["cell"]) for i in x["issues"]}
            for n, (sheet, r, c) in enumerate(rnd.sample(spots, min(args.per_file, len(spots)))):
                cell = wb[sheet].cell(r, c)
                if (sheet, cell.coordinate) in before:
                    continue
                keep, kind, refs = cell.value, "elle rakam", list(ADDRESS.finditer(cell.value))
                new = 123.45
                if n % 3 == 1 and refs:
                    m = rnd.choice(refs)
                    kind, new = "kayık adres", f"{keep[:m.start(2)]}{int(m.group(2)) + 1}{keep[m.end(2):]}"
                where = position(keys[sheet], r, c)
                cell.value = new
                copy = Path(tmp) / "t.xlsx"
                try:
                    wb.save(copy)
                    y = excel_xray.to_dict(excel_xray.analyze(str(copy)))
                except Exception as error:
                    total["ölçülemeyen hata"] += 1
                    print(f"ÖLÇÜLEMEDİ {path.name}: {error!r}")
                    continue
                finally:
                    cell.value = keep
                hit = any(i["sheet"] == sheet and i["cell"] == cell.coordinate for i in y["issues"])
                for key in ("TOPLAM", kind, f"konum: {where}"):
                    planted[key] += 1
                    found[key] += hit
    for k, v in total.items():
        print(f"{k:28} {v}")
    print("\nYerleştirilen hatalardan bulunan")
    for k in sorted(planted, key=lambda k: (k != "TOPLAM", k)):
        print(f"{k:28} {found[k]}/{planted[k]}  %{100 * found[k] / planted[k]:.0f}")


if __name__ == "__main__":
    main()
