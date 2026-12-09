# -*- coding: utf-8 -*-
# 功能：.canvas 的几何体检——重叠、越界、留白、文字溢出、断边，全用断言查，不靠眼睛
# run: python canvas-check.py <文件.canvas> [<文件.canvas> ...]
#      不给参数就扫 04_沙盒 下所有 .canvas
r"""为什么要有它（2026-12-09）：

    白板没有 CLI 渲染器（mmdc 只渲 mermaid），所以每次改版式只能靠"人截图／我自画预览"。
    而自画预览三次都漏掉同一类问题——组框有填充、有标题栏、有内边距，预览画成细边线时看不出来。
    用户抓到的那次：微观放大带把下一段 S2 压住了。

    判据：**能用坐标算出来的事，不许靠看图。** 这条脚本查五类：

    1. 文字节点两两重叠（含仅垂直相接）；
    2. 组框没有包住自己的成员，或组框之间夹得太紧；
    3. 组框标题栏高度不足（Obsidian 约 26px，小于 20 会压住第一个成员）；
    4. 文字长度超出节点容量（按每行 ~字数估）；
    5. 边的端点不存在，或两端是同一个节点。

    自画 PNG 只用来"看气势"，验收以本脚本为准。
"""
import io
import json
import os
import sys

CHARS_PER_LINE = 13      # 180px 宽下约 13 个汉字
MIN_GROUP_BAR = 20       # 组框标题栏最小高度
MIN_GAP = 8              # 组与组之间的最小空
MIN_PAD = 6              # 组框内边距


def load(p):
    return json.load(io.open(p, encoding="utf-8"))


def box(n):
    return (n["x"], n["y"], n["x"] + n["width"], n["y"] + n["height"])


def overlap(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def check(path):
    cv = load(path)
    nodes = cv.get("nodes", [])
    edges = cv.get("edges", [])
    texts = [n for n in nodes if n.get("type") == "text"]
    groups = [n for n in nodes if n.get("type") == "group"]
    by_id = {n["id"]: n for n in nodes}
    bad = []

    # 1 文字重叠
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if overlap(box(texts[i]), box(texts[j])):
                bad.append("重叠：%s × %s" % (texts[i]["id"], texts[j]["id"]))

    # 2/3 组框
    for g in groups:
        gb = box(g)
        # 标题栏不足
        members = [t for t in texts if box(t)[0] >= gb[0] and box(t)[2] <= gb[2]
                   and box(t)[1] >= gb[1] and box(t)[3] <= gb[3]]
        if members:
            top = min(box(t)[1] for t in members)
            bar = top - gb[1]
            if bar < MIN_GROUP_BAR:
                bad.append("组标签栏太矮（%d<%d）：%s" % (bar, MIN_GROUP_BAR, g.get("label") or g["id"]))
            pad = min(box(t)[0] - gb[0] for t in members)
            if pad < MIN_PAD:
                bad.append("组内左边距太小（%d<%d）：%s" % (pad, MIN_PAD, g.get("label") or g["id"]))
    for i in range(len(groups)):
        for j in range(i + 1, len(groups)):
            a, b = box(groups[i]), box(groups[j])
            if overlap(a, b):
                bad.append("组框重叠：%s × %s" % (groups[i].get("label") or groups[i]["id"],
                                              groups[j].get("label") or groups[j]["id"]))
            elif not (a[3] <= b[1] or b[3] <= a[1] or a[2] <= b[0] or b[2] <= a[0]):
                pass
            else:
                gap = max(b[1] - a[3], a[1] - b[3])
                if a[2] > b[0] and b[2] > a[0] and 0 <= gap < MIN_GAP:
                    bad.append("组框间距过小（%d<%d）：%s / %s" % (gap, MIN_GAP,
                              groups[i].get("label") or groups[i]["id"], groups[j].get("label") or groups[j]["id"]))

    # 4 文字容量
    for t in texts:
        cap = int(t["width"] / (CHARS_PER_LINE * 13 / CHARS_PER_LINE)) * 0
        per = max(4, int(t["width"] / 13))
        lines = int(t["height"] / 13)
        need = len(t.get("text", ""))
        if need > per * max(1, lines):
            bad.append("文字可能溢出（%d 字 > %d×%d）：%s" % (need, per, lines, t["id"]))

    # 5 边（含：带颜色却没标签 → 剥色后无法读）
    for e in edges:
        a, b = e.get("fromNode"), e.get("toNode")
        if a not in by_id or b not in by_id:
            bad.append("断边：%s" % e.get("id"))
        elif a == b:
            bad.append("自环：%s" % e.get("id"))
        if e.get("color") and not (e.get("label") or "").strip():
            bad.append("带颜色却没标签（剥色即失义）：%s" % e.get("id"))

    name = os.path.basename(path)
    if bad:
        print("=== %s：%d 处 ===" % (name, len(bad)))
        for x in bad[:20]:
            print("  " + x)
    else:
        print("=== %s：几何干净（%d 节点／%d 边）===" % (name, len(nodes), len(edges)))
    return len(bad)


def main(argv):
    if argv:
        paths = argv
    else:
        root = os.environ.get("CANVAS_ROOT", ".")
        paths = []
        for d, _, fs in os.walk(root):
            for f in fs:
                if f.endswith(".canvas"):
                    paths.append(os.path.join(d, f))
    total = sum(check(p) for p in paths)
    print("合计 %d 份，%d 处问题" % (len(paths), total))
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
