(() => {
  'use strict';
  const items = [];
  const MAX_TEXT = 100 * 1024;
  const MAX_CONTEXT_BYTES = 200 * 1024;
  const MAX_DOCX_XML = 20 * 1024 * 1024;
  const MAX_XML_OUTPUT = 10 * 1024 * 1024;
  const text = (value) => String(value || '').slice(0, MAX_TEXT);
  const byteTrim = (value, maxBytes) => {
    const encoder = new TextEncoder();
    if (encoder.encode(value).length <= maxBytes) return value;
    let low = 0, high = value.length;
    while (low < high) {
      const mid = (low + high + 1) >> 1;
      if (encoder.encode(value.slice(0, mid)).length <= maxBytes) low = mid;
      else high = mid - 1;
    }
    return value.slice(0, low);
  };
  let pdfjsPromise = null;
  function loadPdfjs() {
    if (window.pdfjsLib) return Promise.resolve(window.pdfjsLib);
    if (!pdfjsPromise) {
      pdfjsPromise = import('../vendor/pdf/pdf.min.js').then((mod) => {
        const lib = mod && typeof mod.getDocument === 'function' ? mod : (mod && mod.default) || window.pdfjsLib;
        if (!lib || typeof lib.getDocument !== 'function') throw new Error('PDF 解析组件不可用');
        lib.GlobalWorkerOptions.workerSrc = '../vendor/pdf/pdf.worker.min.js';
        return lib;
      });
    }
    return pdfjsPromise;
  }
  async function readLimited(stream, maxBytes) {
    const reader = stream.getReader();
    const chunks = [];
    let total = 0;
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        total += value.byteLength;
        if (total > maxBytes) {
          try { await reader.cancel(); } catch (error) { /* 已被取消 */ }
          throw new Error('解压内容超过限制');
        }
        chunks.push(value);
      }
    } finally {
      try { reader.releaseLock(); } catch (error) { /* 已释放 */ }
    }
    const out = new Uint8Array(total);
    let offset = 0;
    chunks.forEach((chunk) => { out.set(chunk, offset); offset += chunk.byteLength; });
    return new TextDecoder().decode(out);
  }
  const xmlText = (xml) => {
    const doc = new DOMParser().parseFromString(xml, 'application/xml');
    if (doc.querySelector('parsererror')) throw new Error('Word 文档无法解析');
    return Array.from(doc.getElementsByTagNameNS('*', 'p')).map((p) => Array.from(p.getElementsByTagNameNS('*', 't')).map((n) => n.textContent).join('')).filter(Boolean).join('\n');
  };
  async function addFile(file) {
    const name = file.name.toLowerCase();
    const ext = name.split('.').pop();
    const limits = { md: 2 * 1024 * 1024, txt: 2 * 1024 * 1024, html: 2 * 1024 * 1024, csv: 2 * 1024 * 1024, json: 2 * 1024 * 1024, docx: 5 * 1024 * 1024, pdf: 10 * 1024 * 1024 };
    if (ext === 'doc') throw new Error('不支持旧版 .doc，请在 Word 中另存为 .docx 或 PDF');
    if (!(ext in limits)) throw new Error('暂不支持此文件格式（支持 md / txt / html / csv / json / docx / pdf）');
    if (file.size > limits[ext]) throw new Error('文件超过大小限制');
    let content;
    if (ext === 'docx') {
      if (typeof DecompressionStream !== 'function') throw new Error('当前浏览器不支持 Word 解压，请另存为 md/html/txt');
      try {
        const zip = new Uint8Array(await file.arrayBuffer());
        const view = new DataView(zip.buffer);
        let entry = -1;
        for (let i = zip.length - 22; i >= Math.max(0, zip.length - 65557); i--) if (view.getUint32(i, true) === 0x06054b50) { entry = i; break; }
        if (entry < 0) throw new Error();
        const count = view.getUint16(entry + 10, true);
        let pos = view.getUint32(entry + 16, true), compressed;
        for (let i = 0; i < count; i++) {
          if (view.getUint32(pos, true) !== 0x02014b50) throw new Error();
          const method = view.getUint16(pos + 10, true), size = view.getUint32(pos + 20, true);
          const nameLen = view.getUint16(pos + 28, true), extra = view.getUint16(pos + 30, true), comment = view.getUint16(pos + 32, true), offset = view.getUint32(pos + 42, true);
          const path = new TextDecoder().decode(zip.slice(pos + 46, pos + 46 + nameLen));
          if (path === 'word/document.xml') {
            if (size > MAX_DOCX_XML) throw new Error();
            const start = offset + 30 + view.getUint16(offset + 26, true) + view.getUint16(offset + 28, true);
            const data = zip.slice(start, start + size);
            compressed = method === 0 ? new TextDecoder().decode(data) : await readLimited(new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw')), MAX_XML_OUTPUT);
            break;
          }
          pos += 46 + nameLen + extra + comment;
        }
        if (!compressed) throw new Error();
        content = xmlText(compressed.slice(0, MAX_TEXT));
      } catch (error) { throw new Error(error && error.message === '解压内容超过限制' ? error.message : 'Word 文档解析失败，请确认文件是 .docx（旧版 .doc 请另存为 .docx）'); }
    } else if (ext === 'pdf') {
      const pdfjs = await loadPdfjs();
      const task = pdfjs.getDocument({ data: new Uint8Array(await file.arrayBuffer()), isEvalSupported: false, enableXfa: false, useWorkerFetch: false });
      const pdf = await task.promise;
      if (pdf.numPages > 100) throw new Error('PDF 超过 100 页限制');
      const pages = [];
      for (let i = 1; i <= pdf.numPages; i++) {
        const pageText = (await (await pdf.getPage(i)).getTextContent()).items.map((v) => v.str).join(' ');
        pages.push(pageText.slice(0, 200000));
      }
      content = pages.join('\n');
    } else {
      const raw = await file.text();
      if (ext === 'html') content = new DOMParser().parseFromString(raw, 'text/html').body.textContent;
      else if (ext === 'json') content = JSON.stringify(JSON.parse(raw), null, 2);
      else content = raw;
    }
    const item = { name: file.name, content: text(content), kind: 'file' };
    items.push(item);
    return item;
  }
  function addText(name, content, meta = {}) { const item = { name, content: text(content), kind: meta.kind || 'link', ...meta }; items.push(item); return item; }
  function remove(index) { items.splice(index, 1); }
  function getContext() {
    const joined = items.map((item) => '\n\n[上下文：' + item.name + ']\n' + item.content).join('');
    return byteTrim(joined, MAX_CONTEXT_BYTES);
  }
  window.WB_INTAKE = Object.freeze({ addFile, addText, remove, getContext, items });
})();
