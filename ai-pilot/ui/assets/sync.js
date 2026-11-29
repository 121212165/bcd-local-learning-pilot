(function () {
  var QUEUE_KEY = 'lwb:sync-queue:v1';
  var MAX_QUEUE = 200;
  function auth() { return window.WB_AUTH && window.WB_AUTH.session ? window.WB_AUTH.session() : null; }
  function queue() { try { var rows = JSON.parse(localStorage.getItem(QUEUE_KEY) || '[]'); return Array.isArray(rows) ? rows : []; } catch (e) { return []; } }
  function readJson(key, fallback) {
    try { var value = JSON.parse(localStorage.getItem(key) || 'null'); return value && typeof value === 'object' ? value : fallback; }
    catch (e) { return fallback; }
  }
  function queueKey(item) {
    if (!item || !item.args) return '';
    if (item.op === 'answer') return 'answer:' + item.args.qid;
    if (item.op === 'master' || item.op === 'removeMaster') return 'master:' + item.args.qid;
    if (item.op === 'review' || item.op === 'version') return item.op + ':' + item.args.version_id;
    return item.op;
  }
  function enqueue(op, args) {
    var items = queue().filter(function (item) { return queueKey(item) !== queueKey({ op: op, args: args }); });
    items.push({ op: op, args: args, queued_at: Date.now() });
    if (items.length > MAX_QUEUE) {
      items.splice(0, items.length - MAX_QUEUE);
      var notice = document.getElementById('syncNotice');
      if (!notice) {
        notice = document.createElement('div'); notice.id = 'syncNotice'; notice.setAttribute('role', 'status');
        notice.style.cssText = 'position:fixed;bottom:16px;left:50%;transform:translateX(-50%);z-index:9999;padding:10px 14px;background:#29372b;color:#fff;border-radius:8px;font-size:13px';
        document.body.appendChild(notice);
      }
      notice.textContent = '同步队列已满，已丢弃最旧记录';
      setTimeout(function () { notice.remove(); }, 3500);
    }
    try { localStorage.setItem(QUEUE_KEY, JSON.stringify(items)); } catch (e) {}
  }
  function cloudRows(table) { return window.WB_CLOUD.get(table, 'select=*').then(function (rows) { return Array.isArray(rows) ? rows : []; }); }
  function syncCall(op, args, replay) {
    if (!auth() || !window.WB_CLOUD) return Promise.resolve(false);
    var jobs = {
      answer: function (a) { return window.WB_CLOUD.upsert('learning_answers', [{ qid:a.qid, subject:a.subject, chosen:a.chosen, correct:a.correct, answered_at:a.answered_at }]); },
      master: function (a) { return window.WB_CLOUD.upsert('learning_masters', [{ qid:a.qid, mastered_at:a.mastered_at }]); },
      review: function (a) { return window.WB_CLOUD.upsert('learning_reviews', [{ version_id:a.version_id, reviewed_at:a.reviewed_at }]); },
      version: function (a) { return window.WB_CLOUD.upsert('learning_versions', [{ version_id:a.version_id, title:a.title, added_at:a.added_at }]); },
      removeMaster: function (a) { return window.WB_CLOUD.remove('learning_masters', 'qid=eq.' + encodeURIComponent(a.qid)); }
    };
    if (!jobs[op]) return Promise.resolve(false);
    return jobs[op](args).then(function () { return true; }, function () { if (!replay) enqueue(op, args); return false; });
  }
  var flushing = false;
  function replayQueue() {
    if (flushing) return Promise.resolve();
    var items = queue();
    if (!items.length || !auth() || !window.WB_CLOUD) return Promise.resolve();
    var first = items[0];
    flushing = true;
    return syncCall(first.op, first.args, true).then(function (ok) {
      flushing = false;
      if (ok) { var latest = queue(); latest.shift(); try { localStorage.setItem(QUEUE_KEY, JSON.stringify(latest)); } catch (e) {} return replayQueue(); }
    }, function () { flushing = false; });
  }
  function mergeRows(local, cloud, key, stamp) {
    cloud.forEach(function (row) {
      var id = row[key], old = local[id], cloudTime = Date.parse(row[stamp]);
      var localTime = Number(old && (old.ts || old) || 0);
      if (!old || cloudTime > localTime) {
        local[id] = key === 'qid' && row.answered_at ? { chosen:row.chosen, correct:row.correct, subject:row.subject, ts:cloudTime } : cloudTime;
      }
    });
  }
  var api = {
    pull: function () {
      if (!auth()) return Promise.resolve(false);
      return replayQueue().then(function () {
        return Promise.all([cloudRows('learning_answers'), cloudRows('learning_masters'), cloudRows('learning_reviews'), cloudRows('learning_versions')]);
      }).then(function (sets) {
        var progress = readJson('wbl:progress:v1', { answers:{}, wrong:{} });
        progress.answers = progress.answers && typeof progress.answers === 'object' ? progress.answers : {};
        progress.wrong = progress.wrong && typeof progress.wrong === 'object' ? progress.wrong : {};
        var answers = {};
        Object.keys(progress.answers).forEach(function (qid) { answers[qid] = progress.answers[qid]; });
        mergeRows(answers, sets[0], 'qid', 'answered_at');
        progress.answers = answers;
        sets[0].forEach(function (r) {
          var current = progress.answers[r.qid];
          if (!current || current.ts !== Date.parse(r.answered_at)) return;
          if (!r.correct) progress.wrong[r.qid] = { chosen:r.chosen, subject:r.subject, ts:Date.parse(r.answered_at), times:1 };
          else delete progress.wrong[r.qid];
        });
        var mastered = readJson('lwb:mastered:v1', {});
        sets[1].forEach(function (r) {
          var previous = Number(mastered[r.qid] || 0), stamp = Date.parse(r.mastered_at);
          if (stamp >= previous) { mastered[r.qid] = stamp; delete progress.wrong[r.qid]; }
        });
        localStorage.setItem('lwb:mastered:v1', JSON.stringify(mastered));
        localStorage.setItem('wbl:progress:v1', JSON.stringify(progress));
        var reviewed = readJson('lwb:reviewed:v1', {});
        sets[2].forEach(function (r) { reviewed[r.version_id] = Math.max(Number(reviewed[r.version_id] || 0), Date.parse(r.reviewed_at)); });
        localStorage.setItem('lwb:reviewed:v1', JSON.stringify(reviewed));
        var localItems = readJson('learning-workbench-items', []);
        if (!Array.isArray(localItems)) localItems = [];
        localItems.forEach(function (item) {
          if (item && !item.stableId && /^\d+$/.test(String(item.version))) item.stableId = String(item.version);
        });
        sets[3].forEach(function (r) {
          var stable = String(r.version_id);
          var existing = null;
          localItems.forEach(function (item) { if (item && item.stableId === stable) existing = item; });
          if (!existing) {
            localItems.push({ stableId:stable, version:stable, title:r.title, source:'cloud', synced:true, addedAt:r.added_at });
          } else if (existing.synced !== true) {
            existing.source = 'cloud'; existing.synced = true;
          }
        });
        localStorage.setItem('learning-workbench-items', JSON.stringify(localItems));
        return sets[3];
      }).then(function (versions) { return versions || false; }).catch(function () { return false; });
    },
    pushAnswer: function (subject, qid, chosen, correct) { return syncCall('answer', { subject:subject, qid:qid, chosen:chosen, correct:correct, answered_at:new Date().toISOString() }); },
    pushMaster: function (qid) { return syncCall('master', { qid:qid, mastered_at:new Date().toISOString() }); },
    pushReview: function (version_id) { return syncCall('review', { version_id:version_id, reviewed_at:new Date().toISOString() }); },
    pushVersion: function (record) { return syncCall('version', { version_id:record.stableId || record.version, title:record.title, added_at:record.addedAt }); },
    removeMaster: function (qid) { return syncCall('removeMaster', { qid:qid }); }
  };
  window.WB_SYNC = api;
})();
