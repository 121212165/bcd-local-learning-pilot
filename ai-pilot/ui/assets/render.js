(() => {
  'use strict';
  const tags = new Set('a article aside b blockquote br caption code dd div dl dt em figcaption figure h1 h2 h3 h4 h5 h6 hr i li main ol p section small span strong sub sup table tbody td th thead tr ul'.split(' '));
  const attrs = new Set('alt colspan href rowspan scope title'.split(' '));
  const drop = new Set(['script', 'style', 'iframe', 'object', 'embed', 'form', 'svg', 'math', 'template', 'link', 'meta', 'base']);
  const safeUrl = (value) => /^(mailto:|#)/i.test(value.trim());
  function normalizeModelOutput(raw) {
    let value;
    try { value = typeof raw === 'string' ? JSON.parse(raw) : raw; }
    catch (_) { throw new Error('模型返回格式无法解析，请重试'); }
    if (value && typeof value === 'object' && typeof value.content === 'string' && !value.html) {
      try { value = JSON.parse(value.content); } catch (_) { throw new Error('模型返回格式无法解析，请重试'); }
    }
    if (!value || typeof value !== 'object' || typeof value.html !== 'string' || !value.html.trim() || (value.suggestion != null && typeof value.suggestion !== 'string')) throw new Error('模型未返回有效 HTML 内容，请重试');
    return { html: value.html, suggestion: value.suggestion || '' };
  }
  function sanitizeHtml(html) {
    const parsed = new DOMParser().parseFromString(String(html), 'text/html');
    const walk = (node) => Array.from(node.childNodes).forEach((child) => {
      if (child.nodeType !== Node.ELEMENT_NODE) { if (child.nodeType !== Node.TEXT_NODE) child.remove(); return; }
      const tag = child.localName.toLowerCase();
      if (drop.has(tag)) { child.remove(); return; }
      if (!tags.has(tag)) { child.replaceWith(...Array.from(child.childNodes)); return; }
      Array.from(child.attributes).forEach((attr) => {
        const name = attr.name.toLowerCase();
        if (name.startsWith('on') || name === 'style' || !attrs.has(name) || (name === 'href' && !safeUrl(attr.value))) child.removeAttribute(attr.name);
      });
      walk(child);
    });
    walk(parsed.body);
    return parsed.body.innerHTML;
  }
  function renderToDocument(html) {
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'; font-src \'none\'; connect-src \'none\'; media-src \'none\'; object-src \'none\'; frame-src \'none\'; form-action \'none\'; base-uri \'none\'"><style>*{box-sizing:border-box}html,body{margin:0;max-width:100%;overflow-wrap:anywhere}body{font:16px/1.65 system-ui,sans-serif;padding:16px;color:#20251f}img{max-width:100%;height:auto}table{display:block;max-width:100%;overflow-x:auto;border-collapse:collapse}th,td{border:1px solid #ddd;padding:6px;overflow-wrap:anywhere}pre{white-space:pre-wrap;max-width:100%;overflow-wrap:anywhere}a{color:#365d83}</style></head><body>' + sanitizeHtml(html) + '</body></html>';
  }
  function previewInto(iframe, html) {
    if (!iframe || iframe.tagName !== 'IFRAME') throw new TypeError('需要 iframe 预览目标');
    iframe.setAttribute('sandbox', '');
    iframe.srcdoc = '';
    iframe.srcdoc = renderToDocument(html);
  }
  window.WB_RENDER = Object.freeze({ normalizeModelOutput, sanitizeHtml, renderToDocument, previewInto });
})();
