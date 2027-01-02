# -*- coding: utf-8 -*-
"""init_public_task.py — 生成冻结的公开任务材料（C01/C02/C03）。

本套公开任务聚焦“多孔材料的气体吸附与孔结构表征”。全部来源卡为自编教学示例卡，
用于离线演示与复跑流程，不冒充期刊论文原文；卡内保留参考口径说明，便于人工复核。
用法：python scripts/init_public_task.py --root public-task
"""
import argparse
import json
import os
import shutil

DOMAIN = "多孔材料的气体吸附与孔结构表征"
CONTRACT = {"required_fields": ["terms", "pending", "sources", "evidence", "changes", "run_log", "audit"]}


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def text(path, s):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)


def card_s01():
    return """# 来源卡 S01｜气体吸附基础术语：比表面积与孔容

- 卡号：KB-CARD-S01
- 性质：自编教学示例卡（非期刊论文原文复制）；术语口径参考 IUPAC 2015 气体吸附技术报告中通行的物理吸附术语。
- 阅读范围：全文。

比表面积（specific surface area）是指单位质量多孔材料的总表面积，常用 m2/g 表示；在气体吸附表征中通常按 BET 模型由吸附等温线计算。

孔容（pore volume）是指单位质量材料内部孔隙的总体积，常用 cm3/g 表示；由吸附量换算时需说明所用探针分子与相对压力区间。

使用提示：BET 比表面积只在 BET 方程适用的相对压力区间内有效，微孔材料需额外说明适用性。
"""


def card_s02_c02():
    return """# 来源卡 S02｜孔隙结构与等温线术语（建表示例）

- 卡号：KB-CARD-S02-C02
- 性质：自编教学示例卡（非期刊论文原文复制）；用于 C02 建表示例。
- 阅读范围：全文。

孔径分布（pore size distribution）描述孔体积或孔数随孔宽（孔径）的变化关系，可从气体吸附或压汞等测量换算得到，须注明所用模型与适用孔宽范围。

微孔（micropore）通常指孔宽小于 2 nm 的孔；在气体吸附等温线中，微孔填充常表现为低相对压力区吸附量快速上升。

吸脱附等温线（adsorption-desorption isotherm）记录气体吸附量随相对压力变化的关系，通常由吸附分支和脱附分支组成。

回滞环（hysteresis loop）是指吸附分支与脱附分支不重合所形成的环状区间，常与介孔毛细凝聚或孔道连通性有关；不能仅凭回滞环形状唯一判定孔结构。
"""


def card_s03_c02():
    return """# 来源卡 S03｜吸脱附等温线与回滞环（建表示例补充）

- 卡号：KB-CARD-S03-C02
- 性质：自编教学示例卡（非期刊论文原文复制）；用于 C02 建表示例。
- 阅读范围：全文。

吸脱附等温线（adsorption-desorption isotherm）用于表征多孔材料与气体之间的吸附平衡，横轴为相对压力，纵轴为单位质量吸附量。

回滞环（hysteresis loop）的闭合位置和形状可用于辅助判断介孔结构，但须结合孔径分布和材料化学组成解释，不能脱离测量条件单独使用。
"""


def card_s02_c03():
    return """# 来源卡 S02｜孔宽与孔分级（维护示例）

- 卡号：KB-CARD-S02-C03
- 性质：自编教学示例卡（非期刊论文原文复制）；用于 C03 维护示例。
- 阅读范围：全文。

孔宽（pore width）指孔壁之间的距离，是气体吸附法划分孔级别所用的几何量。

孔宽分级采用 IUPAC 惯用口径：微孔孔宽小于 2 nm，介孔孔宽在 2 nm 到 50 nm 之间，大孔孔宽大于 50 nm。该分级只适用于孔结构表征语境，不适用于生物通道或裂隙宽度等其他用法。

使用边界：报告材料孔结构时须注明测试方法、探针气体和适用孔宽范围，不能把不同方法得到的分级直接混用。
"""


def card_s03_c03():
    return """# 来源卡 S03｜吸脱附等温线（维护示例）

- 卡号：KB-CARD-S03-C03
- 性质：自编教学示例卡（非期刊论文原文复制）；用于 C03 维护示例。
- 阅读范围：全文。

吸脱附等温线（adsorption-desorption isotherm）记录吸附量随相对压力的变化，是气体吸附法分析比表面积、孔容和孔径分布的基础数据。

孔径分布（pore size distribution）描述孔体积随孔宽的变化关系，常由吸脱附等温线的脱附分支或吸附分支按指定模型换算得到。
"""


def common_sources_c01():
    return {"sources": [
        {"id": "S01", "file": "source-cards/S01-surface-pore.md", "title": "气体吸附基础术语：比表面积与孔容",
         "identifier": "KB-CARD-S01", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
        {"id": "S02", "file": "source-cards/S02-pore-width.md", "title": "孔宽与孔分级",
         "identifier": "KB-CARD-S02", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
        {"id": "S03", "file": "source-cards/S03-isotherm.md", "title": "吸脱附等温线与孔径分布",
         "identifier": "KB-CARD-S03", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
    ]}


def write_c01(root):
    d = os.path.join(root, "C01")
    text(os.path.join(d, "source-cards/S01-surface-pore.md"), card_s01())
    text(os.path.join(d, "source-cards/S02-pore-width.md"), card_s02_c03())
    text(os.path.join(d, "source-cards/S03-isotherm.md"), card_s03_c03())
    dump(os.path.join(d, "input.json"), {
        "case_id": "public-glossary-C01", "case_type": "C01_audit", "domain": DOMAIN,
        "task": "审计已有 7 行术语表：识别重复词形、待核对的中英对应和缺少学术来源的旧笔记，输出整理后术语表、待补证表、逐项问题与修订依据。",
        "output_contract": CONTRACT,
    })
    dump(os.path.join(d, "sources.json"), common_sources_c01())
    dump(os.path.join(d, "existing-library.json"), {"version": "legacy-2026-11", "terms": [
        {"id": "T001", "zh": "比表面积", "en": "specific surface area", "subfield": DOMAIN,
         "definition": "单位质量多孔材料的总表面积。", "boundary": "仅限气体吸附表征中的总表面积口径",
         "aliases": ["BET比表面积"], "evidence_ids": ["E001"], "status": "collected"},
        {"id": "T002", "zh": "孔容", "en": "pore size", "subfield": DOMAIN,
         "definition": "单位质量材料内部孔隙的总体积。", "boundary": "仅限吸附表征",
         "aliases": [], "evidence_ids": ["E002"], "status": "collected"},
        {"id": "T003", "zh": "孔宽", "en": "pore width", "subfield": DOMAIN,
         "definition": "孔壁之间的距离。", "boundary": "待核对分级界限",
         "aliases": [], "evidence_ids": ["E003"], "status": "collected"},
        {"id": "T004", "zh": "比表面", "en": "specific surface area", "subfield": DOMAIN,
         "definition": "比表面积的另一种词形。", "boundary": "同 T001",
         "aliases": [], "evidence_ids": ["E001"], "status": "collected"},
        {"id": "T005", "zh": "吸脱附等温线", "en": "adsorption-desorption isotherm", "subfield": DOMAIN,
         "definition": "记录吸附量随相对压力变化的曲线。", "boundary": "仅限气体吸附表征",
         "aliases": [], "evidence_ids": ["E005"], "status": "collected"},
        {"id": "T006", "zh": "孔径分布", "en": "pore size distribution", "subfield": DOMAIN,
         "definition": "孔体积随孔宽的变化关系。", "boundary": "须注明换算模型",
         "aliases": [], "evidence_ids": ["E006"], "status": "collected"},
        {"id": "T007", "zh": "无依据旧笔记术语", "en": "unsupported note term", "subfield": DOMAIN,
         "definition": "旧笔记摘录，缺少可回查来源。", "boundary": "未知", "aliases": [],
         "evidence_ids": ["E007"], "status": "collected"},
    ]})
    dump(os.path.join(d, "existing-evidence.json"), {"evidence": [
        {"id": "E001", "term_id": "T001", "source_id": "S01", "file": "source-cards/S01-surface-pore.md",
         "quote": "比表面积（specific surface area）是指单位质量多孔材料的总表面积"},
        {"id": "E002", "term_id": "T002", "source_id": "S01", "file": "source-cards/S01-surface-pore.md",
         "quote": "孔容（pore volume）是指单位质量材料内部孔隙的总体积"},
        {"id": "E003", "term_id": "T003", "source_id": "S02", "file": "source-cards/S02-pore-width.md",
         "quote": "孔宽（pore width）指孔壁之间的距离"},
        {"id": "E005", "term_id": "T005", "source_id": "S03", "file": "source-cards/S03-isotherm.md",
         "quote": "吸脱附等温线（adsorption-desorption isotherm）记录吸附量随相对压力的变化"},
        {"id": "E006", "term_id": "T006", "source_id": "S03", "file": "source-cards/S03-isotherm.md",
         "quote": "孔径分布（pore size distribution）描述孔体积随孔宽的变化关系"},
        {"id": "E007", "term_id": "T007", "source_id": "S99", "file": "old-notes.md",
         "quote": "旧笔记残页，无出处"},
    ]})
    dump(os.path.join(d, "provenance.json"), {
        "frozen_at": "2027-01-02", "domain": DOMAIN,
        "note": "来源卡为自编教学示例，术语口径参考 IUPAC 气体吸附通行术语；不冒充论文原文，仅用于离线流程验证。",
        "cases": ["C01_audit", "C02_build", "C03_maintain"],
    })


def write_c02(root):
    d = os.path.join(root, "C02")
    text(os.path.join(d, "source-cards/S01-surface-pore.md"), card_s01())
    text(os.path.join(d, "source-cards/S02-structure-isotherm.md"), card_s02_c02())
    text(os.path.join(d, "source-cards/S03-isotherm-hysteresis.md"), card_s03_c02())
    dump(os.path.join(d, "input.json"), {
        "case_id": "public-glossary-C02", "case_type": "C02_build", "domain": DOMAIN,
        "task": "从所给离线来源卡与 brief 指定的 6 个概念主题建立中英术语表：逐条核验原文引文，给出定义、边界、证据与待补证项；不得联网或编造。",
        "output_contract": CONTRACT,
    })
    dump(os.path.join(d, "brief.json"), {
        "domain": DOMAIN, "target_count": 6, "network": "offline",
        "topics": [
            {"zh": "比表面积", "en": "specific surface area"},
            {"zh": "孔容", "en": "pore volume"},
            {"zh": "孔径分布", "en": "pore size distribution"},
            {"zh": "吸脱附等温线", "en": "adsorption-desorption isotherm"},
            {"zh": "回滞环", "en": "hysteresis loop"},
            {"zh": "微孔", "en": "micropore"},
        ],
        "instructions": "只使用本目录材料；每条术语须有可逐字核验的原文短引文；无法确认的进入 pending.json。",
    })
    dump(os.path.join(d, "sources.json"), {"sources": [
        {"id": "S01", "file": "source-cards/S01-surface-pore.md", "title": "气体吸附基础术语：比表面积与孔容",
         "identifier": "KB-CARD-S01", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
        {"id": "S02", "file": "source-cards/S02-structure-isotherm.md", "title": "孔隙结构与等温线术语",
         "identifier": "KB-CARD-S02-C02", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
        {"id": "S03", "file": "source-cards/S03-isotherm-hysteresis.md", "title": "吸脱附等温线与回滞环补充",
         "identifier": "KB-CARD-S03-C02", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
    ]})
    dump(os.path.join(d, "provenance.json"), {
        "frozen_at": "2027-01-02", "domain": DOMAIN,
        "note": "公开建表任务 C02；全部输入随包冻结，离线复跑命令：python scripts/build_glossary.py --input public-task/C02 --out artifacts/C02_build",
    })


def write_c03(root):
    d = os.path.join(root, "C03")
    text(os.path.join(d, "source-cards/S01-surface-pore.md"), card_s01())
    text(os.path.join(d, "source-cards/S02-pore-width.md"), card_s02_c03())
    text(os.path.join(d, "source-cards/S03-isotherm.md"), card_s03_c03())
    # 同一论文的第二入口：内容相同副本，用于验证来源去重但不重复计证据
    shutil.copyfile(os.path.join(d, "source-cards/S01-surface-pore.md"),
                    os.path.join(d, "source-cards/S04-surface-pore-mirror.md"))
    dump(os.path.join(d, "input.json"), {
        "case_id": "public-glossary-C03", "case_type": "C03_maintain", "domain": DOMAIN,
        "task": "在旧表上完成 6 项变更请求：保留稳定 ID 与原版本，记录合并去向、修改前后值；回滞环全文未取得时只进待补证表，不编造引文。",
        "output_contract": CONTRACT,
    })
    dump(os.path.join(d, "sources.json"), {"sources": [
        {"id": "S01", "file": "source-cards/S01-surface-pore.md", "title": "气体吸附基础术语：比表面积与孔容",
         "identifier": "KB-CARD-S01", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
        {"id": "S02", "file": "source-cards/S02-pore-width.md", "title": "孔宽与孔分级",
         "identifier": "KB-CARD-S02-C03", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
        {"id": "S03", "file": "source-cards/S03-isotherm.md", "title": "吸脱附等温线与孔径分布",
         "identifier": "KB-CARD-S03-C03", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "自编教学示例卡，非论文原文"},
        {"id": "S04", "file": "source-cards/S04-surface-pore-mirror.md", "title": "气体吸附基础术语：比表面积与孔容",
         "identifier": "KB-CARD-S01", "material_type": "self-authored teaching card",
         "access_status": "local", "read_scope": "全文", "entry_note": "同一知识卡的另一入口（镜像副本），用于来源去重测试"},
        {"id": "S05", "file": "source-cards/S05-hysteresis-fulltext.md", "title": "多孔材料气体吸附回滞环研究（题录）",
         "identifier": "KB-CARD-S05-MISSING", "material_type": "unavailable fulltext",
         "access_status": "access_failed", "read_scope": "unread",
         "entry_note": "仅见题录与摘要入口，未取得全文，不能提供逐字原文引文"},
    ]})
    dump(os.path.join(d, "existing-library.json"), {"version": "legacy-2026-11", "terms": [
        {"id": "T001", "zh": "比表面积", "en": "specific surface area", "subfield": DOMAIN,
         "definition": "单位质量多孔材料的总表面积。", "boundary": "仅限气体吸附表征",
         "aliases": ["BET比表面积"], "evidence_ids": ["E001"], "status": "collected"},
        {"id": "T002", "zh": "孔容", "en": "pore size", "subfield": DOMAIN,
         "definition": "单位质量材料内部孔隙的总体积。", "boundary": "仅限吸附表征",
         "aliases": [], "evidence_ids": ["E002"], "status": "collected"},
        {"id": "T003", "zh": "孔宽", "en": "pore width", "subfield": DOMAIN,
         "definition": "孔壁之间的距离。", "boundary": "待核对分级界限",
         "aliases": [], "evidence_ids": ["E003"], "status": "collected"},
        {"id": "T004", "zh": "比表面", "en": "specific surface area", "subfield": DOMAIN,
         "definition": "比表面积的重复词形。", "boundary": "同 T001",
         "aliases": [], "evidence_ids": ["E001"], "status": "collected"},
        {"id": "T005", "zh": "孔径分布", "en": "pore size distribution", "subfield": DOMAIN,
         "definition": "孔体积随孔宽的变化关系。", "boundary": "须注明换算模型",
         "aliases": [], "evidence_ids": ["E005"], "status": "collected"},
        {"id": "T006", "zh": "吸脱附等温线", "en": "adsorption-desorption isotherm", "subfield": DOMAIN,
         "definition": "记录吸附量随相对压力变化的曲线。", "boundary": "仅限气体吸附表征",
         "aliases": [], "evidence_ids": ["E006"], "status": "collected"},
        {"id": "T007", "zh": "无依据旧笔记术语", "en": "unsupported note term", "subfield": DOMAIN,
         "definition": "旧笔记摘录，缺少可回查来源。", "boundary": "未知", "aliases": [],
         "evidence_ids": ["E007"], "status": "collected"},
    ]})
    dump(os.path.join(d, "existing-evidence.json"), {"evidence": [
        {"id": "E001", "term_id": "T001", "source_id": "S01", "file": "source-cards/S01-surface-pore.md",
         "quote": "比表面积（specific surface area）是指单位质量多孔材料的总表面积"},
        {"id": "E002", "term_id": "T002", "source_id": "S01", "file": "source-cards/S01-surface-pore.md",
         "quote": "孔容（pore volume）是指单位质量材料内部孔隙的总体积"},
        {"id": "E003", "term_id": "T003", "source_id": "S02", "file": "source-cards/S02-pore-width.md",
         "quote": "孔宽（pore width）指孔壁之间的距离"},
        {"id": "E005", "term_id": "T005", "source_id": "S03", "file": "source-cards/S03-isotherm.md",
         "quote": "孔径分布（pore size distribution）描述孔体积随孔宽的变化关系"},
        {"id": "E006", "term_id": "T006", "source_id": "S03", "file": "source-cards/S03-isotherm.md",
         "quote": "吸脱附等温线（adsorption-desorption isotherm）记录吸附量随相对压力的变化"},
        {"id": "E007", "term_id": "T007", "source_id": "S99", "file": "old-notes.md",
         "quote": "旧笔记残页，无出处"},
    ]})
    dump(os.path.join(d, "change-requests.json"), {"requests": [
        {"id": "R1", "target_id": "T002", "request": "核对孔容的中英对应关系，依据原文证据修正错误英文名"},
        {"id": "R2", "target_id": "T004", "request": "合并重复词形“比表面”和“比表面积”，保留稳定 ID 并记录合并去向"},
        {"id": "R3", "request": "处理同一论文的不同入口：S01 与 S04 只保留一个主来源，其余记为来源别名，不重复计证据"},
        {"id": "R4", "target_id": "T003", "request": "核对孔宽边界，按材料原文补全孔宽分级与使用边界"},
        {"id": "R5", "request": "尝试新增回滞环（hysteresis loop），若没有可逐字核验的原文则进入待补证表"},
        {"id": "R6", "request": "说明未取得全文的影响：不得编造引文，记录访问受限及其对术语收录的影响"},
    ]})
    dump(os.path.join(d, "provenance.json"), {
        "frozen_at": "2027-01-02", "domain": DOMAIN,
        "note": "公开维护任务 C03；旧表版本 legacy-2026-11；S05 为未取得全文的题录入口。来源卡为自编教学示例，不冒充论文原文。",
    })


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="public-task")
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    if os.path.isdir(root):
        shutil.rmtree(root)
    write_c01(root)
    write_c02(root)
    write_c03(root)
    print("public task written:", root)


if __name__ == "__main__":
    main()
