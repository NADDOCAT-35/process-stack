# -*- coding: utf-8 -*-
# 功能：把「三层同板」的 .canvas 按 Excalidraw 的度量重新排版（不是搬坐标），出 .excalidraw
# run: python excalidraw-layout.py <x.canvas> [-o 输出路径.excalidraw]
r"""为什么不直接搬 canvas 坐标（2026-12-09）：

    canvas 的节点是固定宽高、文字自动截断；Excalidraw 的文字是**流式**的，框窄了会挤、框短了会裁。
    用户放大的反馈：「要么太拥挤要么没写完」「微观应该像 python 那样缩进」。

    所以这份脚本**只从 canvas 取拓扑与标签**（谁连着谁、谁属于哪段），坐标全部按 Excalidraw 的
    度量重算：

      · 节点宽 = 字数 × 字宽 + 内边距（够放下整句，不截断）
      · 行高按最长节点；段与段之间留 46
      · **微观带缩进 96 px**（像 python 的 tab），并在左侧画一条缩进引导线
      · 段分区矩形透明、先画（Excalidraw 没有 group 类型，后画的不透明矩形会盖住内容）

    产出仍是纯 JSON，交给 Obsidian 打开／导出；本脚本不负责渲染（headless 的文字度量不可信）。
"""
import io
import json
import os
import re
import sys

FONT = 16          # Excalidraw 字号
CHW = 17           # 一个汉字的近似宽（fontSize 16 + 少许容差）
PAD = 44           # 左右内边距合计
LINE_H = 26        # 行高
MINW, MAXW = 210, 560
ROW_GAP = 46
BAND_INDENT = 96

# 样式（与 进程栈分析规范 §4.4 一致）
ZONE = {"stroke": "#ced4da", "fill": "transparent", "sw": 1}
FRAME = {"stroke": "#1971c2", "fill": "#a5d8ff", "sw": 2}
BAND_HEAD = {"stroke": "#6741d9", "fill": "#d0bfff", "sw": 2}
BAND_NODE = {"stroke": "#2f9e44", "fill": "#b2f2bb", "sw": 2}
EDGE_COLOR = {"入栈": "#868e96", "接": "#adb5bd", "弹": "#e8590c", "同一段": "#6741d9", "轮间": "#2f9e44"}
FONT_FAMILY = 2


def text_w(t, maxw=MAXW):
    w = len(t) * CHW + PAD
    return max(MINW, min(maxw, w))


def lines_needed(t, w):
    per = max(4, int((w - PAD) / CHW))
    return max(1, (len(t) + per - 1) // per)


def rect(x, y, w, h, style, label, fs=FONT):
    return {"type": "rectangle", "x": x, "y": y, "width": w, "height": h,
            "label": {"text": label, "fontSize": fs, "fontFamily": FONT_FAMILY},
            "backgroundColor": style["fill"], "fillStyle": "solid",
            "strokeColor": style["stroke"], "strokeWidth": style["sw"],
            "roughness": 0, "roundness": {"type": 3}}


def arrow(x1, y1, x2, y2, label="", kind="入栈"):
    return {"type": "arrow", "x": x1, "y": y1,
            "points": [[0, 0], [x2 - x1, 0], [x2 - x1, y2 - y1], [0, y2 - y1]] if False else
                      [[0, 0], [x2 - x1, y2 - y1]],
            "strokeColor": EDGE_COLOR[kind], "strokeWidth": 2 if kind == "弹" else 1,
            "roughness": 0, "strokeStyle": "dashed" if kind == "同一段" else "solid",
            "endArrowhead": "arrow",
            **({"label": {"text": label, "fontSize": 14, "fontFamily": FONT_FAMILY}} if label else {})}


def build(cv):
    nodes = cv["nodes"]
    edges = cv["edges"]
    # 分组：段行 / 微观带
    seg_order = []
    rows = {}
    bands = []          # [(header_text, [node ids])]
    id2txt = {}
    for n in nodes:
        if n.get("type") == "group":
            continue
        t = n.get("text", "")
        id2txt[n["id"]] = t
        m = re.match(r"(S\d)F", t)
        if m:
            s = m.group(1)
            if s not in rows:
                rows[s] = []
                seg_order.append(s)
            rows[s].append(n["id"])
        elif t.startswith("微观"):
            bands.append([t, []])
    # 轮节点归属：按画布 y 找"最近的上方微观标题"（节点数组顺序不可靠）
    hdr = []
    for n in nodes:
        if n.get("type") == "text" and (n.get("text") or "").startswith("微观"):
            hdr.append((n["y"], (n.get("text") or "")))
    for n in nodes:
        if n.get("type") == "text" and re.match(r"R\d+", n.get("text") or ""):
            above = [h for h in hdr if h[0] < n["y"]]
            if not above:
                continue
            h = max(above, key=lambda x: x[0])[1]
            for b in bands:
                if b[0] == h:
                    b[1].append(n["id"])
                    break
    seg_order.sort(key=lambda s: int(s[1:]))
    # 帧按 F 号、轮按 R 号排序（canvas 里的数组顺序不保证是时间顺序）
    for s in rows:
        rows[s].sort(key=lambda i: int(re.match(r"S\dF(\d+)", id2txt[i]).group(1)))
    for b in bands:
        b[1].sort(key=lambda i: int(re.match(r"R(\d+)", id2txt[i]).group(1)))
    # 需要段与带的对应：按 canvas 里的 y 坐标顺序判断（带跟在哪段后面）
    # 带跟在哪段后面：直接从标题里读「打开 Sx…」，别靠画布坐标猜
    band_after = []
    for h, ids in bands:
        mm = re.search(r"S(\d)", h)
        band_after.append("S" + mm.group(1) if mm else (seg_order[0] if seg_order else "S1"))
    # 带按所属段排序，保证 ①②③ 与段序一致
    pairs = sorted(zip(band_after, bands), key=lambda x: int(x[0][1:]))
    band_after = [x[0] for x in pairs]
    bands = [x[1] for x in pairs]

    sk = []
    box = {}
    order = []          # 逐块的绘制计划
    for s in seg_order:
        order.append(("seg", s))
        for i, b in enumerate(band_after):
            if b == s:
                order.append(("band", i))

    y = 0
    # 1) 先写段分区（透明、最底层）——尺寸按下面帧的排布预算
    layout = []
    frame_w = {}
    for s in seg_order:
        ws = []
        for nid in rows[s]:
            t = id2txt[nid]
            w = text_w(t)
            ws.append(w)
        frame_w[s] = ws
        wsum = sum(ws) + 34 * (len(ws) - 1)
        layout.append((s, wsum))

    y = 0
    seg_y = {}
    for kind, key in order:
        if kind == "seg":
            s = key
            ws = frame_w[s]
            h = max(110, LINE_H * 2 + 56)
            x = 0
            sk.append(rect(-26, y - 34, sum(ws) + 34 * (len(ws) - 1) + 52, h + 62, ZONE, ""))
            sk[-1]["label"] = {"text": "", "fontSize": 14, "fontFamily": FONT_FAMILY}
            seg_y[s] = (y, h)
            for nid, w in zip(rows[s], ws):
                sk.append(rect(x, y, w, h, FRAME, id2txt[nid]))
                box[nid] = (x, y, w, h)
                x += w + 34
            # 帧之间：入栈箭头
            for a, b in zip(rows[s], rows[s][1:]):
                ax, ay, aw, ah = box[a]
                bx, by, bw, bh = box[b]
                sk.append(arrow(ax + aw, ay + ah / 2, bx, by + bh / 2, "", "入栈"))
            y += h + ROW_GAP
        else:
            hi, ids = bands[key]
            # 缩进：像 python 的 tab
            head_w = text_w(hi, 460)
            sk.append(rect(BAND_INDENT, y, head_w, 62, BAND_HEAD, hi, fs=16))
            y2 = y + 62 + 22
            x = BAND_INDENT
            for nid in ids:
                t = id2txt[nid]
                w = text_w(t, 260)
                h = max(96, LINE_H * 2 + 40)
                sk.append(rect(x, y2, w, h, BAND_NODE, t))
                box[nid] = (x, y2, w, h)
                x += w + 26
            for a, b in zip(ids, ids[1:]):
                ax, ay, aw, ah = box[a]
                bx, by, bw, bh = box[b]
                lab = ""
                for e in edges:
                    if e.get("fromNode") == a and e.get("toNode") == b:
                        lab = (e.get("label") or "").strip()
                sk.append(arrow(ax + aw, ay + ah / 2, bx, by + bh / 2, lab, "轮间"))
            # 跨层线：段分区左边 → 带标题左边
            sx, sy, sw_, sh = -26, seg_y[band_after[key]][0] - 34, 1, 1
            hx, hy = BAND_INDENT, y
            sk.append(arrow(sx, sy + 40, hx, hy + 30, "同一段", "同一段"))
            y = y2 + max(box[n][3] for n in ids) + ROW_GAP + 30
    # 2) 帧之间的「接」「弹」：从 canvas 边里取，画在帧内另一条线上
    for e in edges:
        a, b = e.get("fromNode"), e.get("toNode")
        if a not in box or b not in box:
            continue
        lab = (e.get("label") or "").strip()
        if lab not in ("接", "弹"):
            continue
        ax, ay, aw, ah = box[a]
        bx, by, bw, bh = box[b]
        if lab == "弹":     # 从上方绕，避开入栈线
            sk.append(arrow(ax + aw / 2, ay, bx + bw / 2, by, "弹", "弹"))
        else:
            sk.append(arrow(ax + aw, ay + ah * 0.72, bx, by + bh * 0.72, "接", "接"))
    # 3) 图例：一行一条「真的线」＋ 文字（不是拿破折号冒充）
    LEG = [("入栈（帧的顺序）", "#868e96", "solid", 2),
           ("接（账上接住）", "#adb5bd", "solid", 1),
           ("弹（栈回收 LIFO）", "#e8590c", "solid", 2),
           ("同一段（跨层）", "#6741d9", "dashed", 1),
           ("帧内轮间（追问/驳回/…）", "#2f9e44", "solid", 1)]
    LX, LY = 0, y + 30
    sk.append({"type": "text", "x": LX, "y": LY, "text": "图例", "fontSize": 18,
               "fontFamily": FONT_FAMILY, "textAlign": "left"})
    for i, (lab, col, style, wdt) in enumerate(LEG):
        ry = LY + 40 + i * 34
        sk.append({"type": "arrow", "x": LX, "y": ry, "points": [[0, 0], [72, 0]],
                   "strokeColor": col, "strokeWidth": wdt, "strokeStyle": style,
                   "roughness": 0, "endArrowhead": None})
        sk.append({"type": "text", "x": LX + 90, "y": ry - 11, "text": lab, "fontSize": 14,
                   "fontFamily": FONT_FAMILY, "textAlign": "left"})
    return sk


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    src = argv[0]
    out = argv[argv.index("-o") + 1] if "-o" in argv else os.path.splitext(src)[0] + "-排版.excalidraw"
    sk = build(json.load(io.open(src, encoding="utf-8")))
    els = sk
    doc = {"type": "excalidraw", "version": 2, "source": "wolfs/excalidraw-layout.py",
           "elements": els, "appState": {"gridSize": None, "viewBackgroundColor": "#ffffff"}, "files": {}}
    io.open(out, "w", encoding="utf-8", newline="\n").write(json.dumps(doc, ensure_ascii=False, indent=1))
    skel = os.path.splitext(out)[0] + "-骨架.json"
    io.open(skel, "w", encoding="utf-8", newline="\n").write(json.dumps(els, ensure_ascii=False))
    print("写出 %s（%d 元素）" % (out, len(els)))
    print("骨架 %s（交给 convertToExcalidrawElements 才会有文字）" % skel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
