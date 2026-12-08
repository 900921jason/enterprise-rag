"""Generate the distractor corpus (eval/distractors/<dept>/*.md), deterministically.

With only the 8 gold documents, every department sees ~5 chunks and Recall@5
is trivially ~1.  Real knowledge bases are full of near-duplicates, so this
adds ~100 "hard negatives" that share vocabulary and structure with the gold
documents but describe other tools, systems, quarters and policies:
ETCH-1..12 (not ETCH-7), other part numbers and alarms, other systems' deploy
windows and error codes, other quarters' budgets, other HR rules.  None of
them answers a question in dataset.json, so the gold labels stay valid.

    python -m eval.make_distractors        # rewrites eval/distractors/
"""

import random
import shutil
from pathlib import Path

OUT = Path(__file__).resolve().parent / "distractors"
R = random.Random(20261209)  # fixed seed: the corpus is part of the benchmark

RESERVED_CODES = {"E-4012", "E-5003", "E-7710"}
RESERVED_PN = {"PN-88231", "PN-77410"}
DAYS = ["週一", "週二", "週四", "週五", "週六", "週日"]  # 週三 belongs to the gold MES runbook


def pn() -> str:
    while (p := f"PN-{R.randrange(10000, 99999)}") in RESERVED_PN:
        pass
    return p


def code() -> str:
    while (c := f"E-{R.randrange(1000, 9999)}") in RESERVED_CODES:
        pass
    return c


def para(*sentences: str) -> str:
    return "".join(sentences)


# ---------------------------------------------------------------- engineering
def tool_spec(name: str) -> str:
    kind = R.choice(["乾式蝕刻", "化學氣相沉積（CVD）", "物理氣相沉積（PVD）", "離子佈植", "化學機械研磨（CMP）"])
    gases = R.choice(["CF4 與 O2", "SF6 與 Ar", "NF3 與 He", "SiH4 與 N2O", "Cl2 與 BCl3"])
    alarms = R.sample([a for a in range(1000, 9999) if a != 3301], 3)  # 3301 is the gold ETCH-7 alarm
    return f"""# {name} 機台規格與保養

## 基本規格
{name} 是 12 吋晶圓{kind}機台，腔體數量為 {R.choice([2, 3, 4, 6])} 個，每小時產能（WPH）為 {R.randrange(18, 90)} 片晶圓。主要製程氣體為 {gases}，腔體壓力操作範圍是 {R.randrange(1, 20)} 至 {R.randrange(60, 300)} mTorr。機台安裝於 {R.choice(["Fab 12A", "Fab 12B", "Fab 14"])} 第 {R.randrange(1, 6)} 區。

## 預防保養（PM）
- 每累積 {R.randrange(6, 30) * 100:,} RF 小時必須進行一次腔體清潔。
- 晶圓承載座的更換週期為 {R.choice([6, 9, 18, 24])} 個月，料號為 {pn()}。
- 噴氣頭（shower head）每 {R.randrange(3, 12) * 100} RF 小時檢查一次，孔徑磨耗超過 {R.randrange(5, 15)}% 時更換，料號為 {pn()}。
- 真空幫浦每 {R.choice([3, 4, 12])} 個月保養一次，由廠務課負責。

## 異常處理
{para(f"製程參數偏差超過 ±{R.randrange(2, 10)}% 時，機台會停機並發出 alarm {alarms[0]}。",
      f"冷卻水流量不足時發出 alarm {alarms[1]}，請先確認廠務冷卻水壓力；",
      f"晶圓傳送失敗則為 alarm {alarms[2]}，需由設備工程師檢查機械手臂校正。",
      f"溫度控制器的校正週期是 {R.choice([3, 12, 18])} 個月。")}
"""


def runbook(system: str) -> str:
    day = R.choice(DAYS)
    hour = R.choice(["20:00", "21:00", "23:00", "01:00", "06:00"])
    codes = [code() for _ in range(4)]
    return f"""# {system} 系統部署與故障排除手冊

## 部署時段
{system} 正式環境只能在每{day} {hour} 之後部署，部署前需在變更管理系統建立變更單，並取得{R.choice(["系統負責人", "部門主管", "IT 經理"])}核准。測試環境可隨時部署。

## 部署步驟
1. 在 CI 確認所有測試通過，並產出版本標籤。
2. 以藍綠部署切換 {R.randrange(10, 50)}% 流量觀察 {R.randrange(5, 30)} 分鐘。
3. 監控錯誤率與延遲，若錯誤率超過 {R.choice(["1%", "3%", "5%"])} 或 p95 延遲超過 {R.randrange(3, 20) * 100} ms 即回滾。
4. 全量切換後保留舊版本 {R.choice([24, 48, 72])} 小時以利回滾。

## 常見錯誤代碼
- {codes[0]}：資料庫連線逾時，請檢查 {system} 資料庫主機負載。
- {codes[1]}：訊息佇列堆積超過 {R.randrange(1, 20) * 1000} 筆，需擴充消費者數量。
- {codes[2]}：外部介面認證失敗，通常是憑證過期，請聯絡資安組更新。
- {codes[3]}：設定檔格式錯誤，請比對版本控制中的設定。

回滾由{R.choice(["系統負責人", "值班工程師", "IT 經理"])}決定，並於事後 {R.randrange(1, 5)} 個工作天內完成事後檢討報告。
"""


# ---------------------------------------------------------------- hr
HR_TOPICS = [
    (
        "新人訓練辦法",
        ["新進人員需於到職 {a} 天內完成線上資安課程", "導師制度為期 {b} 個月", "訓練時數每年至少 {c} 小時"],
    ),
    ("員工福利說明", ["每年度福利金為 {a} 千元", "員工旅遊補助每人 {b} 千元", "子女教育補助每學期 {c} 千元"]),
    ("遠距工作規範", ["每週最多可遠距工作 {a} 天", "遠距申請需提前 {b} 個工作天", "遠距期間需於 {c} 分鐘內回覆訊息"]),
    ("招募流程", ["履歷篩選需於 {a} 個工作天內完成", "面試至少 {b} 關", "錄取通知於最終面試後 {c} 天內寄出"]),
    ("績效考核辦法", ["考核每年進行 {a} 次", "自評需於 {b} 個工作天內完成", "考核等第 A 的比例上限為 {c}%"]),
    ("宿舍管理規則", ["宿舍月租為 {a} 百元", "訪客需於 {b} 點前離開", "冷氣電費每度 {c} 元"]),
    ("員工保險說明", ["團體保險壽險額度為 {a} 百萬元", "眷屬加保每人每月 {b} 百元", "理賠申請需於事故後 {c} 天內提出"]),
    ("教育訓練補助", ["外部課程補助上限每年 {a} 萬元", "取得證照獎勵 {b} 千元", "補助後需服務滿 {c} 個月"]),
    ("留職停薪辦法", ["育嬰留停最長 {a} 年", "申請需提前 {b} 天", "復職後 {c} 天內安排原職或相當職務"]),
    ("內部轉調辦法", ["到職滿 {a} 年可申請轉調", "轉調面談需於 {b} 個工作天內安排", "每年轉調次數上限 {c} 次"]),
]


def hr_doc(title: str, rules: list[str]) -> str:
    lines = [f"# {title}", ""]
    for sec in ("適用範圍", "主要規定", "申請方式", "其他事項"):
        lines.append(f"## {sec}")
        for r in R.sample(rules, k=len(rules)):
            lines.append("- " + r.format(a=R.randrange(1, 30), b=R.randrange(1, 15), c=R.randrange(2, 60)) + "。")
        lines.append(f"- 相關表單請至人資系統下載，承辦窗口分機 {R.randrange(6000, 6999)}。")
        lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------- finance
def budget(quarter: str, year: int) -> str:
    rows = "\n".join(
        f"| {d} | {R.randrange(500, 9000):,} 萬 | {R.randrange(70, 110)}% |"
        for d in ["研發", "製造", "業務", "管理", "資訊"]
    )
    return f"""# {year} 年{quarter}預算執行報告

## 摘要
{year} 年{quarter}營運費用執行率為 {R.randrange(80, 105)}%，研發費用占營收比例為 {R.randrange(8, 15)}.{R.randrange(0, 9)}%。{quarter}主要差異來自{R.choice(["原物料漲價", "新廠設備折舊", "匯率波動", "人力擴編"])}。

## 各部門執行狀況
| 部門 | 預算 | 執行率 |
|---|---|---|
{rows}

## 下季重點
- 機房電力合約重新議價，預估每年節省 {R.randrange(100, 900)} 萬元。
- 軟體授權盤點，預估減少 {R.randrange(5, 40)}% 授權費用。
"""


def finance_policy(name: str) -> str:
    lvls = sorted(R.sample(range(1, 300), 3))
    return f"""# {name}

## 核決權限
- 單筆 {lvls[0]} 萬元以下：課長核准。
- 單筆 {lvls[0]} 萬至 {lvls[1]} 萬元：處長核准。
- 單筆 {lvls[1]} 萬至 {lvls[2]} 萬元：副總經理核准。
- 超過 {lvls[2]} 萬元：需提報{R.choice(["採購委員會", "經營會議", "董事會"])}。

## 作業規定
{name.replace("辦法", "")}相關單據需於發生後 {R.randrange(30, 180)} 天內送交財務部，逾期不予受理。供應商付款條件為月結 {R.choice([30, 60, 90])} 天。
資產單價超過 {R.randrange(1, 10)} 萬元且使用年限超過一年者，應列為固定資產並依 {R.choice([3, 5, 8])} 年攤提折舊。
"""


# ---------------------------------------------------------------- public
PUBLIC = [
    "員工餐廳", "停車場", "交通車", "會議室預約", "健身房", "圖書室", "訪客接待", "郵件收發",
    "影印設備", "門禁卡", "員工診所", "哺乳室", "托兒中心", "社團活動", "員工商店", "失物招領",
    "颱風假", "消防演練", "IT 資產借用", "軟體安裝申請",
]  # fmt: skip


def public_doc(topic: str) -> str:
    return f"""# {topic}常見問答

## 開放時間
{topic}的服務時間為週一至週五 {R.randrange(6, 10)}:00 至 {R.randrange(17, 22)}:00，國定假日暫停服務。

## 常見問題
- 問：如何申請？答：請至員工入口網站的「{topic}」頁面填寫申請單，{R.randrange(1, 5)} 個工作天內回覆。
- 問：遺失或損壞怎麼辦？答：請聯絡總務課分機 {R.randrange(2000, 2999)}，補發費用 {R.randrange(1, 9) * 100} 元。
- 問：可以代他人申請嗎？答：{R.choice(["不可以，需本人申請。", "可以，但需附上授權書。", "主管可代為申請。"])}

## 注意事項
請遵守{topic}使用規範，違規者第一次口頭警告，第二次停權 {R.randrange(7, 90)} 天。
"""


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    docs: dict[str, dict[str, str]] = {"engineering": {}, "hr": {}, "finance": {}, "public": {}}
    for n in [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12]:
        docs["engineering"][f"etch-{n}-spec.md"] = tool_spec(f"ETCH-{n}")
    for name in ["CVD-3", "CVD-5", "PVD-2", "IMP-1", "CMP-4"]:
        docs["engineering"][f"{name.lower()}-spec.md"] = tool_spec(name)
    for system in ["WMS", "ERP", "SPC", "EAP", "RMS", "YMS", "APC", "FDC", "PLM"]:
        docs["engineering"][f"{system.lower()}-runbook.md"] = runbook(system)
    for title, rules in HR_TOPICS:
        for v in (1, 2):
            docs["hr"][f"hr-{HR_TOPICS.index((title, rules)) + 1:02d}-v{v}.md"] = hr_doc(
                f"{title}（{2024 + v} 年版）", rules
            )
    for year in (2025, 2026):
        for q in ["第一季", "第二季", "第四季"]:  # 第三季 is the gold q3-budget.md
            docs["finance"][f"budget-{year}-{q}.md"] = budget(q, year)
    for name in ["採購辦法", "固定資產管理辦法", "差旅預支辦法", "交際費管理辦法", "專案費用控管辦法",
                 "研發費用歸屬辦法", "供應商付款辦法", "零用金管理辦法"]:  # fmt: skip
        docs["finance"][f"{name}.md"] = finance_policy(name)
    for topic in PUBLIC:
        docs["public"][f"faq-{topic}.md"] = public_doc(topic)

    total = 0
    for dept, files in docs.items():
        (OUT / dept).mkdir(parents=True, exist_ok=True)
        for fname, body in files.items():
            (OUT / dept / fname).write_text(body)
            total += 1
    print(f"wrote {total} distractor documents to {OUT}")


if __name__ == "__main__":
    main()
