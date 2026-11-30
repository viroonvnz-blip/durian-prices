"""แยกหน้า durian-daily (HTML) เป็นโครงสร้าง: ทุกตาราง + การ์ดราคาตลาด (ไม่ตีความตัวเลข)"""
import re
from html.parser import HTMLParser

VOID = {"br", "img", "meta", "link", "input", "hr", "source", "wbr", "col"}


class Node:
    __slots__ = ("tag", "attrs", "kids", "parent")

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.kids, self.parent = tag, dict(attrs), [], parent

    def cls(self):
        return self.attrs.get("class") or ""

    def text(self):
        out = []
        for k in self.kids:
            if isinstance(k, str):
                out.append(k)
            elif k.tag == "br":
                out.append(" ")
            elif k.tag not in ("script", "style"):
                out.append(k.text())
        return re.sub(r"\s+", " ", "".join(out)).strip()

    def find_all(self, pred):
        for k in self.kids:
            if isinstance(k, Node):
                if pred(k):
                    yield k
                yield from k.find_all(pred)


class _B(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = Node("root", {}, None)

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_endtag(self, tag):
        c = self.cur
        while c is not None and c.tag != tag:
            c = c.parent
        if c is not None and c.parent is not None:
            self.cur = c.parent

    def handle_data(self, d):
        self.cur.kids.append(d)


def dom(html):
    b = _B()
    b.feed(html)
    return b.root


def _table(t):
    head, rows = [], []
    for tr in t.find_all(lambda n: n.tag == "tr"):
        cells = [c for c in tr.kids if isinstance(c, Node) and c.tag in ("th", "td")]
        vals = [c.text() for c in cells]
        if cells and all(c.tag == "th" for c in cells) and not rows and not head:
            head = vals
        elif vals:
            rows.append(vals)
    return head, rows


def _title(h3):
    s = h3.text() if h3 is not None else ""
    return re.sub(r"^(原报告其他表|原表)\s*\d+\s*", "", s).strip()


def parse(html):
    root = dom(html)
    out = {"tables": [], "entries": [], "sections": []}
    for sec in root.find_all(lambda n: n.tag == "section"):
        h2 = next(sec.find_all(lambda n: n.tag == "h2"), None)
        name = h2.text() if h2 is not None else ""
        if not name or name == "榴莲日报历史记录":
            continue
        sub = next(sec.find_all(lambda n: "sub" in n.cls().split()), None)
        out["sections"].append({"section": name, "sub": sub.text() if sub is not None else ""})
        # การ์ดราคาตลาด: section.market-country > details.market-group > .market-entry
        if "market-country" in sec.cls():
            for g in sec.find_all(lambda n: "market-group" in n.cls().split()):
                summ = next(g.find_all(lambda n: n.tag == "summary"), None)
                mk = next(summ.find_all(lambda n: n.tag == "strong"), None) if summ else None
                for e in g.find_all(lambda n: n.cls() == "market-entry"):
                    sp = next(e.find_all(lambda n: "market-entry-spec" in n.cls()), None)
                    pr = next(e.find_all(lambda n: "market-entry-price" in n.cls()), None)
                    b = next(pr.find_all(lambda n: n.tag == "b"), None) if pr else None
                    sm = [x.text() for x in pr.find_all(lambda n: n.tag == "small")] if pr else []
                    out["entries"].append({"variety": name, "market": mk.text() if mk else "",
                                           "spec": sp.text() if sp else "", "price": b.text() if b else "",
                                           "note": " / ".join(sm)})
            continue
        # ตาราง: h3 ล่าสุด = ชื่อตาราง, <p> ระหว่าง h3 กับตาราง = คำอธิบาย (มักมีหัวข้อย่อย เช่น "5.1 广州江南")
        last_h3, intro = None, []

        def walk(n):
            nonlocal last_h3, intro
            for k in n.kids:
                if not isinstance(k, Node):
                    continue
                if k.tag == "h3":
                    last_h3, intro = k, []
                elif k.tag == "p":
                    intro.append(k.text())
                elif k.tag == "table":
                    head, rows = _table(k)
                    # tno นับต่อเนื่องทั้งหน้า (ไม่เริ่มใหม่ทุก section) เพื่อให้ table_id ไม่ซ้ำ
                    out["tables"].append({"section": name, "tno": len(out["tables"]) + 1, "title": _title(last_h3),
                                          "intro": " ".join(intro), "head": head, "rows": rows})
                    intro = []
                    continue
                else:
                    walk(k)
        walk(sec)
    return out


if __name__ == "__main__":
    import sys, json
    sys.stdout.reconfigure(encoding="utf-8")
    p = parse(open(sys.argv[1], encoding="utf-8").read())
    print(json.dumps(p, ensure_ascii=False, indent=1)[:4000])
