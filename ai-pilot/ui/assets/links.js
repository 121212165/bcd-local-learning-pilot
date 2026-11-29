(() => {
  'use strict';
  const rules = [
    [/^(?:www\.)?(?:bilibili\.com|b23\.tv)$/, 'bilibili', 'video', /(?:video\/av|BV)([A-Za-z0-9]+)/i],
    [/^(?:www\.)?(?:youtube\.com|youtu\.be)$/, 'youtube', 'video', /(?:watch\?v=|youtu\.be\/|embed\/)([A-Za-z0-9_-]+)/],
    [/^(?:www\.)?(?:zhihu\.com|zhuanlan\.zhihu\.com)$/, 'zhihu', 'article', /(?:p\/|answer\/|zvideo\/)(\d+)/],
    [/^(?:mp\.weixin\.qq\.com|weixin\.qq\.com)$/, 'wechat', 'article', /(?:\/s\/|\/s\?__biz=)([^/?&]+)/],
    [/^(?:www\.)?dedao\.cn$|^d\.dedao\.cn$|^(?:www\.)?biji\.com$/, 'dedao', 'note', null],
    [/^(?:www\.)?iflyrec\.com$|^(?:www\.)?xfyun\.cn$|^(?:www\.)?voicecloud\.cn$/, 'iflyrec', 'transcript', null],
    [/^tingwu\.aliyun\.com$/, 'tingwu', 'transcript', null],
    [/^(?:tongyi\.aliyun\.com|www\.qianwen\.com|qianwen\.com)$/, 'qwen', 'article', null],
    [/^(?:www\.)?feishu\.cn$/, 'feishu', 'minutes', /\/minutes\/([^/?#]+)/],
    [/^(?:www\.)?meeting\.tencent\.com$/, 'tencent-meeting', 'recording', null],
    [/^(?:www\.)?xiaoyuzhoufm\.com$/, 'xiaoyuzhou', 'podcast', /\/episode\/([^/?#]+)/],
    [/^(?:www\.)?ximalaya\.com$/, 'ximalaya', 'audio', /\/sound\/([^/?#]+)/]
  ];
  function detectLink(value) {
    let url;
    try { url = new URL(/^https?:\/\//i.test(value) ? value : 'https://' + value); } catch (error) { return null; }
    if (!['http:', 'https:'].includes(url.protocol)) return null;
    const host = url.hostname.toLowerCase();
    const pdf = /\.pdf$/i.test(url.pathname);
    const matched = rules.find(([pattern]) => pattern.test(host));
    const id = matched && matched[3] ? (url.pathname + url.search).match(matched[3])?.[1] || null : null;
    const platform = pdf && !matched ? 'pdf' : matched ? matched[1] : 'web';
    const type = pdf && !matched ? 'pdf' : matched ? matched[2] : 'article';
    const exportOnly = ['dedao', 'iflyrec', 'tingwu'].includes(platform);
    return { platform, type, id, label: platform + (id ? ' · ' + id : ''), fetchable: !exportOnly && !pdf, note: exportOnly ? '请导出文本或上传文件' : pdf ? '请下载 PDF 后上传文件' : null, url: url.href };
  }
  window.WB_LINKS = Object.freeze({ detectLink });
})();
