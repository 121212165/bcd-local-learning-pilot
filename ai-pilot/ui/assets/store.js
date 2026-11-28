/* 学习工作台 V6.1 · 本地存储
 * 进度、错题与收藏全部保存在浏览器 localStorage；任何存储异常都不影响页面使用。
 */
(function () {
  var KEY = 'wbl:progress:v1';
  var REVIEW_KEY = 'lwb:reviewed:v1';
  var store = {};

  function blank() {
    return { answers: {}, wrong: {} };
  }

  function read() {
    try {
      var raw = localStorage.getItem(KEY);
      if (!raw) return blank();
      var data = JSON.parse(raw);
      if (!data || typeof data !== 'object') return blank();
      data.answers = data.answers && typeof data.answers === 'object' ? data.answers : {};
      data.wrong = data.wrong && typeof data.wrong === 'object' ? data.wrong : {};
      return data;
    } catch (e) {
      return blank();
    }
  }

  var state = read();

  function save() {
    try {
      localStorage.setItem(KEY, JSON.stringify(state));
    } catch (e) {
      /* 隐私模式或存储已满时静默失败，页面功能不受影响 */
    }
  }

  function subjects() {
    return (window.WB_DATA && window.WB_DATA.subjects) || [];
  }

  function subjectById(id) {
    var list = subjects();
    for (var i = 0; i < list.length; i++) {
      if (list[i].id === id) return list[i];
    }
    return null;
  }

  function questionsOf(subjectId) {
    var all = (window.WB_DATA && window.WB_DATA.questions) || {};
    return all[subjectId] || [];
  }

  function questionById(qid) {
    var list = subjects();
    for (var i = 0; i < list.length; i++) {
      var qs = questionsOf(list[i].id);
      for (var j = 0; j < qs.length; j++) {
        if (qs[j].id === qid) return { subject: list[i].id, question: qs[j] };
      }
    }
    return null;
  }

  function isToday(ts) {
    if (!ts) return false;
    var d = new Date(ts);
    var now = new Date();
    return d.getFullYear() === now.getFullYear() &&
      d.getMonth() === now.getMonth() &&
      d.getDate() === now.getDate();
  }

  /* 提交一道题的作答，返回是否正确 */
  store.answer = function (subjectId, qid, chosen) {
    var found = questionById(qid);
    if (!found) return false;
    var correct = chosen === found.question.answer;
    state.answers[qid] = {
      chosen: chosen,
      correct: correct,
      subject: subjectId,
      ts: Date.now()
    };
    if (correct) {
      delete state.wrong[qid];
    } else {
      var item = state.wrong[qid] || { times: 0 };
      item.times = item.times + 1;
      item.chosen = chosen;
      item.subject = subjectId;
      item.ts = Date.now();
      state.wrong[qid] = item;
    }
    save();
    if (window.WB_SYNC && window.WB_AUTH && window.WB_AUTH.session()) window.WB_SYNC.pushAnswer(subjectId, qid, chosen, correct);
    return correct;
  };

  store.answerOf = function (qid) {
    return state.answers[qid] || null;
  };

  store.master = function (qid) {
    delete state.wrong[qid];
    save();
    if (window.WB_SYNC && window.WB_AUTH && window.WB_AUTH.session()) window.WB_SYNC.pushMaster(qid);
  };

  store.clearWrong = function (subjectId) {
    var cleared = Object.keys(state.wrong).filter(function (qid) {
      return !subjectId || (state.wrong[qid] && state.wrong[qid].subject === subjectId);
    });
    if (!subjectId) {
      state.wrong = {};
    } else {
      Object.keys(state.wrong).forEach(function (qid) {
        var item = state.wrong[qid];
        if (item && item.subject === subjectId) delete state.wrong[qid];
      });
    }
    save();
    if (window.WB_SYNC && window.WB_AUTH && window.WB_AUTH.session()) {
      cleared.forEach(function (qid) { window.WB_SYNC.removeMaster(qid); });
    }
  };

  store.resetAll = function () {
    state = blank();
    save();
  };

  store.progressOf = function (subjectId) {
    var qs = questionsOf(subjectId);
    var done = 0;
    var right = 0;
    qs.forEach(function (q) {
      var a = state.answers[q.id];
      if (a) {
        done++;
        if (a.correct) right++;
      }
    });
    var wrong = 0;
    Object.keys(state.wrong).forEach(function (qid) {
      var item = state.wrong[qid];
      if (item && item.subject === subjectId) wrong++;
    });
    return {
      total: qs.length,
      done: done,
      right: right,
      wrong: wrong,
      percent: qs.length ? Math.round((done / qs.length) * 100) : 0,
      accuracy: done ? Math.round((right / done) * 100) : 0
    };
  };

  store.overall = function () {
    var answered = 0;
    var right = 0;
    var today = 0;
    Object.keys(state.answers).forEach(function (qid) {
      var a = state.answers[qid];
      answered++;
      if (a.correct) right++;
      if (isToday(a.ts)) today++;
    });
    return {
      answered: answered,
      right: right,
      wrong: Object.keys(state.wrong).length,
      today: today,
      accuracy: answered ? Math.round((right / answered) * 100) : 0
    };
  };

  store.lastAnswer = function () {
    var best = null;
    Object.keys(state.answers).forEach(function (qid) {
      var a = state.answers[qid];
      if (!a || !a.ts) return;
      if (!best || a.ts > best.ts) best = { qid: qid, subject: a.subject, ts: a.ts };
    });
    return best;
  };

  store.recentAnswers = function (limit) {
    var rows = [];
    Object.keys(state.answers).forEach(function (qid) {
      var a = state.answers[qid];
      var found = questionById(qid);
      if (!a || !found || !a.ts) return;
      rows.push({
        qid: qid,
        subject: found.subject,
        subjectName: (subjectById(found.subject) || {}).name || found.subject,
        chapter: found.question.chapter,
        stem: found.question.stem,
        correct: Boolean(a.correct),
        ts: a.ts
      });
    });
    rows.sort(function (a, b) { return b.ts - a.ts; });
    return rows.slice(0, limit || 3);
  };

  store.nextQuestionId = function (subjectId) {
    var qs = questionsOf(subjectId);
    for (var i = 0; i < qs.length; i++) {
      if (!state.answers[qs[i].id]) return qs[i].id;
    }
    return qs.length ? qs[0].id : null;
  };

  store.wrongList = function (subjectId) {
    var rows = [];
    Object.keys(state.wrong).forEach(function (qid) {
      var item = state.wrong[qid];
      if (!item) return;
      if (subjectId && item.subject !== subjectId) return;
      var found = questionById(qid);
      if (!found) return;
      rows.push({
        qid: qid,
        subject: found.subject,
        subjectName: (subjectById(found.subject) || {}).name || found.subject,
        question: found.question,
        chosen: item.chosen,
        times: item.times || 1,
        ts: item.ts || 0
      });
    });
    rows.sort(function (a, b) { return b.ts - a.ts; });
    return rows;
  };

  store.reviewGroups = function (subjectId) {
    var rows = store.wrongList(subjectId);
    var groups = [];
    var index = {};
    rows.forEach(function (row) {
      var key = row.subject + '|' + row.question.chapter;
      if (!index[key]) {
        index[key] = {
          subject: row.subject,
          subjectName: row.subjectName,
          chapter: row.question.chapter,
          items: []
        };
        groups.push(index[key]);
      }
      index[key].items.push(row);
    });
    return groups;
  };

  /* 审核状态与版本页共用同一个键，避免两处不同步 */
  store.reviewedMap = function () {
    try {
      var raw = JSON.parse(localStorage.getItem(REVIEW_KEY) || '{}');
      return raw && typeof raw === 'object' ? raw : {};
    } catch (e) {
      return {};
    }
  };

  store.isReviewed = function (versionId) {
    return Boolean(store.reviewedMap()[versionId]);
  };

  store.markReviewed = function (versionId) {
    var map = store.reviewedMap();
    map[versionId] = true;
    try {
      localStorage.setItem(REVIEW_KEY, JSON.stringify(map));
    } catch (e) {
      /* 存储不可用时只影响本次记忆 */
    }
    if (window.WB_SYNC && window.WB_AUTH && window.WB_AUTH.session()) window.WB_SYNC.pushReview(versionId);
    return map;
  };

  store.subjectById = subjectById;
  store.questionsOf = questionsOf;
  store.questionById = questionById;

  window.WB_STORE = store;
})();
