"""词汇库：模型级热词 + 拼音近似纠错。"""
import json, os
from difflib import SequenceMatcher
from pypinyin import lazy_pinyin

class Glossary:
    def __init__(self, path):
        self.hotwords = []
        self.exact = {}
        if os.path.exists(path):
            d = json.load(open(path))
            self.hotwords = d.get("hotwords", [])
            self.exact = d.get("corrections", {})
        self.terms = [t for t in self.hotwords if len(t) >= 3]
        self.pinyin = {t: "".join(lazy_pinyin(t)) for t in self.terms}

    def correct(self, text):
        if not text:
            return text
        for k, v in self.exact.items():
            text = text.replace(k, v)
        return self._fuzzy(text)

    def _fuzzy(self, text):
        for term in sorted(self.terms, key=len, reverse=True):
            pt = self.pinyin[term]
            L = len(term)
            if L < 3:
                continue
            out = []
            i = 0
            while i < len(text):
                if text.startswith(term, i):
                    out.append(term); i += L; continue
                hit = False
                for w in (L,):
                    if w <= 0 or i + w > len(text):
                        continue
                    cand = text[i:i + w]
                    if cand == term:
                        continue
                    cs = lazy_pinyin(cand)
                    ts = lazy_pinyin(term)
                    if cs[0] != ts[0]:
                        continue
                    pc = "".join(cs)
                    if SequenceMatcher(None, pc, pt).ratio() >= 0.90:
                        out.append(term); i += w; hit = True; break
                if not hit:
                    out.append(text[i]); i += 1
            text = "".join(out)
        return text
