import hashlib
import json
from html.parser import HTMLParser


TASKS = {"整理学习知识点", "生成学习内容", "修改学习内容", "生成复习材料"}
_ALLOWED = set("html head title body main section article h1 h2 h3 h4 p ul ol li strong em b i br table thead tbody tr th td blockquote span".split())
_VOID = {"br"}
TEMPLATES = {
    "learning-html-v1": "只依据提供的合成来源生成完整HTML学习内容。仅输出JSON字段html、suggestion、sourceRefs；引用使用sourceId/start/end/quote，偏移为UTF-16 code units。",
    "learning-html-v2": "只依据提供的合成来源生成安全完整HTML学习内容。仅输出JSON字段html、suggestion、sourceRefs；引用使用sourceId/start/end/quote，偏移为UTF-16 code units。",
}


class ContractError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def classify_task(instruction):
    if not isinstance(instruction, str) or instruction not in TASKS:
        raise ContractError("task_not_allowed")
    return instruction


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def build_request(sample, instruction, template_version="learning-html-v1"):
    task = classify_task(instruction)
    if template_version not in TEMPLATES:
        raise ContractError("template_not_allowed")
    if not isinstance(sample, dict) or sample.get("synthetic") is not True or not isinstance(sample.get("sourceDocs"), list) or not sample["sourceDocs"]:
        raise ContractError("sample_not_synthetic")
    docs = []
    for doc in sample["sourceDocs"]:
        if not isinstance(doc, dict) or doc.get("synthetic") is not True:
            raise ContractError("source_not_synthetic")
        allowed = doc.get("allowedRefRange")
        if not isinstance(allowed, dict) or set(allowed) != {"start", "end"}:
            raise ContractError("invalid_source")
        docs.append({"sourceId": doc["sourceId"], "text": doc["text"], "allowedRefRange": {"start": allowed["start"], "end": allowed["end"]}})
    user = canonical({"instruction": instruction, "sourceDocs": docs})
    return {"provider": "synthetic", "model": "synthetic-learning-v1", "purpose": instruction, "taskType": task, "promptVersion": template_version, "messages": [{"role": "system", "content": TEMPLATES[template_version]}, {"role": "user", "content": user}], "temperature": 0, "contract": {"outputFields": ["html", "suggestion", "sourceRefs"], "maxSuggestionCodepoints": 500, "sourceOffsetEncoding": "UTF-16 code units"}}


class _StrictHTML(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.stack = []
        self.roots = {"html": 0, "head": 0, "body": 0}
        self.doctypes = 0
        self.errors = []
        self.feed(text)
        self.close()

    def handle_decl(self, decl):
        if decl.lower() == "doctype html":
            self.doctypes += 1
        else:
            self.errors.append("declaration")

    def unknown_decl(self, data): self.errors.append("declaration")
    def handle_comment(self, data): self.errors.append("comment")
    def handle_entityref(self, name): self.errors.append("entity")
    def handle_charref(self, name): self.errors.append("entity")
    def handle_pi(self, data): self.errors.append("declaration")

    def handle_starttag(self, tag, attrs):
        if tag not in _ALLOWED or attrs and not (tag == "html" and all(k == "lang" and isinstance(v, str) for k, v in attrs)):
            self.errors.append("tag_or_attribute")
            return
        if tag in self.roots:
            self.roots[tag] += 1
        if tag not in _VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag not in _ALLOWED or (tag == "html" and attrs and not all(k == "lang" and isinstance(v, str) for k, v in attrs)) or (tag != "html" and attrs):
            self.errors.append("tag_or_attribute")

    def handle_endtag(self, tag):
        if tag not in _ALLOWED or tag in _VOID or not self.stack or self.stack[-1] != tag:
            self.errors.append("nesting")
            return
        self.stack.pop()

    def handle_data(self, data):
        if "<" in data or ">" in data:
            self.errors.append("markup_text")


def _u16_slice(text, start, end):
    encoded = text.encode("utf-16-le")
    return encoded[start * 2:end * 2].decode("utf-16-le")


def validate_candidate(candidate, sample):
    if not isinstance(candidate, dict) or set(candidate) != {"html", "suggestion", "sourceRefs"}:
        raise ContractError("candidate_schema")
    html, suggestion, refs = candidate["html"], candidate["suggestion"], candidate["sourceRefs"]
    if not isinstance(html, str) or not isinstance(suggestion, str) or len(suggestion) > 500 or not isinstance(refs, list) or not refs:
        raise ContractError("candidate_schema")
    if len(html.encode("utf-8")) > 256 * 1024:
        raise ContractError("html_too_large")
    parser = _StrictHTML(html)
    if parser.errors or parser.doctypes != 1 or parser.stack or parser.roots != {"html": 1, "head": 1, "body": 1}:
        raise ContractError("html_invalid")
    docs = {d["sourceId"]: d for d in sample.get("sourceDocs", []) if d.get("synthetic") is True}
    for ref in refs:
        if not isinstance(ref, dict) or set(ref) != {"sourceId", "start", "end", "quote"} or not isinstance(ref.get("sourceId"), str) or type(ref.get("start")) is not int or type(ref.get("end")) is not int or not isinstance(ref.get("quote"), str):
            raise ContractError("reference_schema")
        doc = docs.get(ref["sourceId"])
        if doc is None:
            raise ContractError("unknown_source")
        a, b = ref["start"], ref["end"]
        bounds = doc["allowedRefRange"]
        if a < bounds["start"] or b > bounds["end"] or a >= b:
            raise ContractError("ref_out_of_range")
        try:
            quote = _u16_slice(doc["text"], a, b)
        except (UnicodeError, IndexError):
            raise ContractError("invalid_utf16_boundary") from None
        if quote != ref["quote"]:
            raise ContractError("ref_quote_mismatch")
    return candidate
