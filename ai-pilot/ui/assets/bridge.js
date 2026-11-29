(function (root) {
  'use strict';
  function questionData(row) {
    var q = row.question || {};
    return {
      subject: row.subjectName || row.subject || '',
      subjectId: row.subject || '',
      stem: q.stem || '',
      questionId: row.qid || q.id || '',
      options: Array.isArray(q.options) ? q.options.slice() : [],
      answer: q.answer,
      explain: q.explain || '',
      chapter: q.chapter || '',
      points: q.points || q.keyPoints || q.chapterPoints || [],
      memoryPreset: '联想记忆'
    };
  }
  function pack(task, rows) {
    return { version: 1, source: 'wrongbook', task: task, preset: '联想记忆', questions: rows.slice(0, 5).map(questionData), truncated: rows.length > 5 };
  }
  function buildExplainPayload(row) { return pack('AI 讲解错题', [row]); }
  function buildGeneratePayload(rows) { return pack('根据错题再出 1 题', rows); }
  function encodeBridge(payload) { return encodeURIComponent(JSON.stringify(payload)); }
  function decodeBridge(value) {
    if (!value) return null;
    var data;
    try {
      data = JSON.parse(value);
    } catch (error) {
      try { data = JSON.parse(decodeURIComponent(value)); } catch (error2) { return null; }
    }
    if (!data || data.version !== 1 || data.source !== 'wrongbook' || !Array.isArray(data.questions)) return null;
    return data;
  }
  root.WB_BRIDGE = { buildExplainPayload: buildExplainPayload, buildGeneratePayload: buildGeneratePayload, encodeBridge: encodeBridge, decodeBridge: decodeBridge };
})(window);
