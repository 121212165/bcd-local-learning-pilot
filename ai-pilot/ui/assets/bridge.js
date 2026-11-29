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
  function validQuestion(item) {
    return Boolean(item && typeof item === 'object'
      && typeof item.stem === 'string'
      && Array.isArray(item.options) && item.options.length > 0 && item.options.every(function (option) { return typeof option === 'string'; })
      && Number.isInteger(item.answer) && item.answer >= 0 && item.answer < item.options.length);
  }
  function decodeBridge(value) {
    if (!value) return null;
    var data;
    try {
      data = JSON.parse(value);
    } catch (error) {
      try { data = JSON.parse(decodeURIComponent(value)); } catch (error2) { return null; }
    }
    if (!data || data.version !== 1 || data.source !== 'wrongbook' || !Array.isArray(data.questions)) return null;
    var questions = data.questions.slice(0, 5).filter(validQuestion);
    if (!questions.length) return null;
    return { version: 1, source: 'wrongbook', task: data.task, preset: data.preset, questions: questions, truncated: Boolean(data.truncated) };
  }
  root.WB_BRIDGE = { buildExplainPayload: buildExplainPayload, buildGeneratePayload: buildGeneratePayload, encodeBridge: encodeBridge, decodeBridge: decodeBridge };
})(window);
