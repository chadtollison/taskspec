// Taskspec core. One task schema for every team, defined over a shared ontology that can grow.
// Runs in the browser demo and in Node (tests). No dependencies.
// The Python package in /taskspec implements the same rules; /conformance keeps both honest.
(function (root) {
  'use strict';

  const clone = x => JSON.parse(JSON.stringify(x));
  const SNAKE = /^[a-z][a-z0-9_]{1,47}$/;
  const OPS = {
    eq: 'any', neq: 'any', in: 'list', gt: 'num', gte: 'num', lt: 'num', lte: 'num',
    older_than_days: 'date', within_days: 'date', is_null: 'none', not_null: 'none',
  };
  const FORMATS = ['text', 'money', 'date', 'user', 'status', 'percent', 'number'];
  const NUMERIC = ['money', 'number', 'percent'];
  const ALLOWED_TOP = ['id', 'version', 'owner_team', 'title', 'body', 'audience', 'source', 'actions',
    'detail_view', 'grouping', 'ranking', 'resolve_when', 'expire_after_days'];

  // ------------------------------------------------------------- ontology
  function fieldDef(o, entity, f) {
    const e = o.entities[entity];
    return e ? e.fields[f] : undefined;
  }
  function fieldByRole(o, entity, role) {
    const e = o.entities[entity];
    if (!e) return undefined;
    return Object.keys(e.fields).find(k => e.fields[k].role === role);
  }

  // An extension is how the ontology learns: the agent proposes, a human approves, every team gains it.
  function validateExtension(o, ext) {
    const E = [];
    const err = (path, msg) => E.push({ path, msg });
    if (!ext || !Array.isArray(ext.changes) || !ext.changes.length) { err('changes', 'An extension needs at least one change'); return E; }
    if (typeof ext.reason !== 'string' || !ext.reason.trim()) err('reason', 'Say why the ontology needs this');
    const newEntities = {};
    const newActions = {};
    ext.changes.forEach((c, i) => {
      const p = `changes[${i}]`;
      const kinds = Object.keys(c || {});
      if (kinds.length !== 1) { err(p, 'Each change has exactly one of add_entity, add_field, add_action, add_enum_value'); return; }
      const k = kinds[0], v = c[k];
      if (k === 'add_entity') {
        if (!SNAKE.test(v.name || '')) err(p + '.name', 'snake_case name');
        else if (o.entities[v.name] || newEntities[v.name]) err(p + '.name', `"${v.name}" already exists`);
        if (!v.label) err(p + '.label', 'Required');
        const fs = v.fields || {};
        if (!fs.id || fs.id.type !== 'text') err(p + '.fields.id', 'Every entity needs an id field of type text');
        checkFields(fs, p + '.fields', err, o, newEntities);
        if (!Object.values(fs).some(f => f.role === 'label')) err(p + '.fields', 'One field needs role "label" so tasks can name a row');
        newEntities[v.name] = v;
      } else if (k === 'add_field') {
        const ent = o.entities[v.entity] || newEntities[v.entity];
        if (!ent) { err(p + '.entity', `Unknown entity "${v.entity}"`); return; }
        if (!SNAKE.test(v.name || '')) err(p + '.name', 'snake_case name');
        else if (ent.fields[v.name]) err(p + '.name', `${v.entity}.${v.name} already exists`);
        const merged = Object.assign({}, ent.fields, { [v.name]: v.field });
        checkFields({ [v.name]: v.field }, p + '.field', err, o, newEntities, merged);
      } else if (k === 'add_action') {
        if (!SNAKE.test(v.name || '')) err(p + '.name', 'snake_case name');
        else if (o.actions[v.name] || newActions[v.name]) err(p + '.name', `Action "${v.name}" already exists`);
        if (!v.label || v.label.length > 24) err(p + '.label', 'Label under 24 characters');
        if (!['GET', 'POST', 'PATCH', 'DELETE'].includes(v.method)) err(p + '.method', 'GET, POST, PATCH or DELETE');
        if (typeof v.path !== 'string' || !v.path.startsWith('/')) err(p + '.path', 'Path starting with /');
        if (v.applies_to !== '*') {
          if (!Array.isArray(v.applies_to) || !v.applies_to.length) err(p + '.applies_to', '"*" or a list of entities');
          else v.applies_to.forEach(n => { if (!o.entities[n] && !newEntities[n]) err(p + '.applies_to', `Unknown entity "${n}"`); });
        }
        if (v.method === 'DELETE' && !v.destructive) err(p + '.destructive', 'DELETE actions must be marked destructive');
        newActions[v.name] = v;
      } else if (k === 'add_enum_value') {
        const f = fieldDef(o, v.entity, v.field);
        if (!f || f.type !== 'enum') err(p, `${v.entity}.${v.field} is not an enum`);
        else if (f.values.includes(v.value)) err(p + '.value', `"${v.value}" already exists`);
        else if (!SNAKE.test(v.value || '')) err(p + '.value', 'snake_case value');
      } else err(p, `Unknown change "${k}"`);
    });
    return E;
  }
  function checkFields(fs, p, err, o, newEntities, all) {
    const roles = {};
    Object.values(all || fs).forEach(f => { if (f && f.role) roles[f.role] = (roles[f.role] || 0) + 1; });
    Object.entries(fs).forEach(([name, f]) => {
      const q = `${p}.${name}`;
      if (!SNAKE.test(name)) err(q, 'snake_case name');
      if (!f || !o.types.includes(f.type)) { err(q + '.type', `Use one of: ${o.types.join(', ')}`); return; }
      if (f.type === 'enum' && (!Array.isArray(f.values) || f.values.length < 2)) err(q + '.values', 'An enum needs at least 2 values');
      if (f.type === 'ref' && !o.entities[f.to] && !newEntities[f.to]) err(q + '.to', `Unknown entity "${f.to}"`);
      if (f.role !== undefined) {
        if (!o.roles[f.role]) err(q + '.role', `Use one of: ${Object.keys(o.roles).join(', ')}`);
        else if (roles[f.role] > 1) err(q + '.role', `Only one field per entity can have role "${f.role}"`);
        const want = { owner: ['user'], deadline: ['date'], timestamp: ['date'], amount: ['money'], label: ['text'], status: ['enum'] }[f.role];
        if (want && !want.includes(f.type)) err(q + '.role', `Role "${f.role}" needs type ${want.join(' or ')}`);
      }
    });
  }
  function applyExtension(o, ext, meta) {
    const n = clone(o);
    ext.changes.forEach(c => {
      if (c.add_entity) { const v = c.add_entity; n.entities[v.name] = { label: v.label, fields: clone(v.fields), added_in: n.version + 1 }; }
      if (c.add_field) { const v = c.add_field; n.entities[v.entity].fields[v.name] = Object.assign(clone(v.field), { added_in: n.version + 1 }); }
      if (c.add_action) { const v = clone(c.add_action); const name = v.name; delete v.name; n.actions[name] = Object.assign(v, { added_in: n.version + 1 }); }
      if (c.add_enum_value) { const v = c.add_enum_value; n.entities[v.entity].fields[v.field].values.push(v.value); }
    });
    n.version += 1;
    n.changelog = (n.changelog || []).concat([{ version: n.version, note: ext.reason, by: (meta && meta.by) || 'agent, approved by a human' }]);
    return n;
  }

  // ------------------------------------------------------------- spec validation
  function validate(spec, o, others) {
    const E = [];
    const err = (path, msg) => E.push({ path, msg });
    if (!spec || typeof spec !== 'object' || Array.isArray(spec)) { err('', 'Spec must be a JSON object'); return E; }
    Object.keys(spec).forEach(k => { if (!ALLOWED_TOP.includes(k)) err(k, `Unknown key "${k}"`); });

    if (typeof spec.id !== 'string' || !/^[a-z][a-z0-9_]{2,47}$/.test(spec.id)) err('id', 'snake_case, 3 to 48 characters, starting with a letter');
    else if ((others || []).some(x => x.id === spec.id)) err('id', `"${spec.id}" is already registered by another team`);
    if (spec.version !== undefined && !(Number.isInteger(spec.version) && spec.version >= 1)) err('version', 'Positive integer');
    if (typeof spec.owner_team !== 'string' || !spec.owner_team.trim()) err('owner_team', 'Every task needs an owning team for on-call and metrics');

    const src = spec.source;
    let entity = null;
    if (!src || typeof src !== 'object') err('source', 'Required: { entity, where }');
    else {
      if (!o.entities[src.entity]) err('source.entity', `Unknown entity "${src.entity}". The ontology has: ${Object.keys(o.entities).join(', ')}. If it is truly new, propose an extension.`);
      else entity = src.entity;
      if (!Array.isArray(src.where) || !src.where.length) err('source.where', 'Give at least one condition so the task does not match every row');
      else if (entity) src.where.forEach((c, i) => checkCond(c, `source.where[${i}]`));
    }
    function checkCond(c, p) {
      if (!c || typeof c !== 'object') { err(p, 'Condition must be { field, op, value }'); return; }
      const f = fieldDef(o, entity, c.field);
      if (!f) { err(p + '.field', `"${c.field}" is not a field of ${entity}`); return; }
      const kind = OPS[c.op];
      if (!kind) { err(p + '.op', `Unknown op "${c.op}". Use: ${Object.keys(OPS).join(', ')}`); return; }
      if (kind === 'num' && !NUMERIC.includes(f.type)) err(p + '.op', `"${c.op}" needs a numeric field; ${c.field} is ${f.type}`);
      if (kind === 'date' && f.type !== 'date') err(p + '.op', `"${c.op}" needs a date field; ${c.field} is ${f.type}`);
      if (kind === 'none' && 'value' in c) err(p + '.value', `"${c.op}" takes no value`);
      if (kind !== 'none' && !('value' in c)) err(p + '.value', 'Missing value');
      if ((kind === 'num' || kind === 'date') && 'value' in c && typeof c.value !== 'number') err(p + '.value', 'Must be a number');
      if (kind === 'list' && !Array.isArray(c.value)) err(p + '.value', '"in" needs an array');
      if (f.type === 'enum' && (kind === 'any' || kind === 'list') && 'value' in c) {
        [].concat(c.value).forEach(v => { if (!f.values.includes(v)) err(p + '.value', `"${v}" is not a ${c.field} value. Use: ${f.values.join(', ')}`); });
      }
    }

    const a = spec.audience;
    if (!a || typeof a !== 'object') err('audience', 'Required: { roles, scope }');
    else {
      if (!Array.isArray(a.roles) || !a.roles.length) err('audience.roles', 'At least one role');
      else a.roles.forEach((r, i) => { if (!o.roles_for_people.includes(r)) err(`audience.roles[${i}]`, `Unknown role "${r}". Use: ${o.roles_for_people.join(', ')}`); });
      if (!['self', 'org'].includes(a.scope)) err('audience.scope', '"self" (rows that belong to the viewer) or "org" (all rows)');
      if (a.scope === 'self' && entity) {
        const of = a.owner_field || fieldByRole(o, entity, 'owner');
        if (!of) err('audience.owner_field', `${entity} has no owner field in the ontology; name a user field`);
        else if ((fieldDef(o, entity, of) || {}).type !== 'user') err('audience.owner_field', `"${of}" must be a user field of ${entity}`);
      }
    }

    const holes = s => (String(s).match(/\{(\w+)\}/g) || []).map(x => x.slice(1, -1));
    const copy = (s, p, max, extra) => {
      if (typeof s !== 'string' || !s.trim()) { err(p, 'Required'); return; }
      if (s.replace(/\{\w+\}/g, 'xxxxxxxxxx').length > max) err(p, `Keep it under ${max} characters once filled in`);
      if (entity) holes(s).forEach(f => { if (!fieldDef(o, entity, f) && !(extra || []).includes(f)) err(p, `{${f}} is not a field of ${entity}`); });
    };
    copy(spec.title, 'title', 80);
    if (spec.body !== undefined) copy(spec.body, 'body', 160);

    const acts = spec.actions;
    if (!Array.isArray(acts) || !acts.length) err('actions', 'At least one action');
    else {
      if (acts.length > 3) err('actions', 'At most 3 actions keeps the feed scannable');
      const prim = acts.filter(x => x && x.primary).length;
      if (prim !== 1) err('actions', `Exactly one action must be primary (found ${prim})`);
      acts.forEach((x, i) => {
        const p = `actions[${i}]`;
        const def = x && o.actions[x.type];
        if (!def) { err(p + '.type', `Unknown action "${x && x.type}". Standard actions: ${Object.keys(o.actions).join(', ')}`); return; }
        if (entity && def.applies_to !== '*' && !def.applies_to.includes(entity)) err(p + '.type', `"${x.type}" does not apply to ${entity}`);
        if (x.label !== undefined && (typeof x.label !== 'string' || x.label.length > 24)) err(p + '.label', 'Text under 24 characters');
        if (def.destructive && x.confirm !== true) err(p + '.confirm', `"${x.type}" is destructive, so it needs "confirm": true`);
        if (def.destructive && x.primary) err(p + '.primary', 'A destructive action cannot be the primary button');
      });
    }

    const dv = spec.detail_view;
    if (!dv || !Array.isArray(dv.fields) || !dv.fields.length) err('detail_view.fields', 'List 1 to 8 fields');
    else {
      if (dv.fields.length > 8) err('detail_view.fields', 'At most 8 fields');
      dv.fields.forEach((f, i) => {
        const p = `detail_view.fields[${i}]`;
        if (!f || !entity) return;
        if (!fieldDef(o, entity, f.key)) err(p + '.key', `"${f.key}" is not a field of ${entity}`);
        if (f.format !== undefined && !FORMATS.includes(f.format)) err(p + '.format', `Use: ${FORMATS.join(', ')}`);
      });
    }

    const g = spec.grouping;
    if (g !== undefined) {
      if (!g || !Number.isInteger(g.min_items) || g.min_items < 2) err('grouping.min_items', 'Integer, at least 2');
      copy(g && g.title, 'grouping.title', 80, ['count', 'total']);
    }

    const r = spec.ranking;
    if (!r || typeof r !== 'object') err('ranking', 'Required: { category }');
    else {
      if (!o.categories[r.category]) err('ranking.category', `Use one of: ${Object.keys(o.categories).join(', ')}`);
      if (entity) {
        ['due_field', 'age_field'].forEach(k => { if (r[k] !== undefined && (fieldDef(o, entity, r[k]) || {}).type !== 'date') err('ranking.' + k, 'Must be a date field'); });
        if (r.amount_field !== undefined && !NUMERIC.includes((fieldDef(o, entity, r.amount_field) || {}).type)) err('ranking.amount_field', 'Must be a money or number field');
        const eff = effective(spec, o);
        if (!eff.ranking.due_field && !eff.ranking.age_field) err('ranking', `${entity} has no deadline or timestamp in the ontology; set due_field or age_field`);
      }
    }

    if (!Array.isArray(spec.resolve_when) || !spec.resolve_when.length) err('resolve_when', 'Say when the task resolves itself, so it never goes stale');
    else if (entity) spec.resolve_when.forEach((c, i) => checkCond(c, `resolve_when[${i}]`));
    if (spec.expire_after_days !== undefined && !(Number.isInteger(spec.expire_after_days) && spec.expire_after_days >= 1 && spec.expire_after_days <= 90)) err('expire_after_days', 'Integer from 1 to 90');
    return E;
  }

  // Fill in what the ontology already knows, so teams write less and every task ranks the same way.
  function effective(spec, o) {
    const s = clone(spec);
    const ent = s.source && s.source.entity;
    s.ranking = s.ranking || {};
    s.inferred = [];
    const fill = (obj, key, role) => {
      if (obj[key] === undefined) { const f = fieldByRole(o, ent, role); if (f) { obj[key] = f; s.inferred.push(`${key} = ${f} (role ${role})`); } }
    };
    fill(s.ranking, 'due_field', 'deadline');
    if (!s.ranking.due_field) fill(s.ranking, 'age_field', 'timestamp');
    fill(s.ranking, 'amount_field', 'amount');
    if (s.audience && s.audience.scope === 'self') fill(s.audience, 'owner_field', 'owner');
    return s;
  }

  // ------------------------------------------------------------- matching and items
  const DAY = 864e5;
  const days = (a, b) => (Date.parse(a) - Date.parse(b)) / DAY;
  const empty = v => v === null || v === undefined || v === '';
  function test(row, c, now) {
    const v = row[c.field];
    switch (c.op) {
      case 'eq': return v === c.value;
      case 'neq': return v !== c.value;
      case 'in': return c.value.includes(v);
      case 'gt': return v > c.value;
      case 'gte': return v >= c.value;
      case 'lt': return v < c.value;
      case 'lte': return v <= c.value;
      case 'is_null': return empty(v);
      case 'not_null': return !empty(v);
      case 'older_than_days': return !empty(v) && days(now, v) > c.value;
      case 'within_days': return !empty(v) && days(v, now) >= 0 && days(v, now) <= c.value;
    }
    return false;
  }

  function fmt(v, type) {
    if (empty(v)) return '—';
    if (type === 'money') return '$' + Number(v).toLocaleString('en-US', { minimumFractionDigits: v % 1 ? 2 : 0, maximumFractionDigits: 2 });
    if (type === 'percent') return Math.round(v * 100) + '%';
    if (type === 'date') return new Date(v + 'T12:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
    if (type === 'enum' || type === 'status') return String(v).replace(/_/g, ' ');
    return String(v);
  }
  function fill(tpl, row, o, entity, extra) {
    return String(tpl).replace(/\{(\w+)\}/g, (m, k) => {
      if (extra && k in extra) return String(extra[k]);
      const f = fieldDef(o, entity, k);
      return f ? fmt(row[k], f.type) : m;
    });
  }

  function instantiate(spec, o, data, viewer, now) {
    const s = effective(spec, o);
    if (!s.audience.roles.some(r => viewer.roles.includes(r))) return [];
    const ent = s.source.entity;
    let rows = (data[ent] || []).filter(row => s.source.where.every(c => test(row, c, now)));
    rows = rows.filter(row => !s.resolve_when.every(c => test(row, c, now)));
    if (s.audience.scope === 'self') rows = rows.filter(row => row[s.audience.owner_field] === viewer.name);
    if (!rows.length) return [];
    const g = s.grouping;
    if (g && rows.length >= g.min_items) {
      const amt = s.ranking.amount_field;
      const total = amt ? rows.reduce((t, r) => t + (r[amt] || 0), 0) : 0;
      return [{ key: s.id + ':group', spec: s, rows, grouped: true,
        title: fill(g.title, rows[0], o, ent, { count: rows.length, total: fmt(total, 'money') }),
        body: rows.map(r => fill(fieldByRole(o, ent, 'label') ? `{${fieldByRole(o, ent, 'label')}}` : '{id}', r, o, ent)).join(', ') }];
    }
    return rows.map(row => ({ key: s.id + ':' + row.id, spec: s, rows: [row], grouped: false,
      title: fill(s.title, row, o, ent), body: s.body ? fill(s.body, row, o, ent) : '' }));
  }

  // ------------------------------------------------------------- ranking models
  // Every item, from any team and any entity, becomes the same feature vector because the
  // ontology says which field is the deadline, the timestamp and the amount.
  const FEATURES = ['bias', 'category', 'urgency', 'impact', 'volume'];
  function features(item, o, now) {
    const r = item.spec.ranking, rows = item.rows;
    let urgency = 0;
    if (r.due_field) {
      const soonest = Math.min(...rows.map(x => days(x[r.due_field], now)));
      urgency = soonest <= 0 ? 1 : Math.max(0, 1 - soonest / 30);
    } else if (r.age_field) {
      const oldest = Math.max(...rows.map(x => days(now, x[r.age_field])));
      urgency = Math.min(1, Math.max(0, oldest / 30));
    }
    let impact = 0;
    if (r.amount_field) {
      const amt = rows.reduce((t, x) => t + (Number(x[r.amount_field]) || 0), 0);
      impact = Math.min(1, Math.log10(1 + amt) / 5);
    }
    return { bias: 1, category: o.categories[r.category].prior, urgency, impact, volume: Math.min(1, Math.log2(rows.length) / 4) };
  }
  const sigmoid = z => 1 / (1 + Math.exp(-z));
  // A: hand-tuned rules. B: logistic model of "will the viewer complete this?", trained online.
  const BASELINE = { bias: 0, category: 0.35, urgency: 0.4, impact: 0.25, volume: 0 };
  const PRIOR_WEIGHTS = { bias: -2.2, category: 1.6, urgency: 1.9, impact: 1.2, volume: 0.4 };
  // Pass the shipped weights (models/ranker.json) to start from the last offline training run.
  function initModel(w) { return { w: Object.assign({}, w || PRIOR_WEIGHTS), n: 0, history: [] }; }
  function scoreItem(item, x, variant, model) {
    if (variant === 'A') {
      const parts = {}; let s = 0;
      FEATURES.forEach(f => { parts[f] = x[f] * BASELINE[f]; s += parts[f]; });
      return { score: s, parts };
    }
    const parts = {}; let z = 0;
    FEATURES.forEach(f => { parts[f] = x[f] * model.w[f]; z += parts[f]; });
    return { score: sigmoid(z), parts, logit: z };
  }
  function rank(items, o, now, variant, model) {
    return items.map(it => {
      const x = features(it, o, now);
      return Object.assign({}, it, { x }, scoreItem(it, x, variant, model));
    }).sort((a, b) => b.score - a.score || a.title.localeCompare(b.title));
  }
  // One SGD step on log loss. label 1 = completed, 0 = dismissed.
  function learn(model, x, label, lr) {
    const m = clone(model);
    let z = 0; FEATURES.forEach(f => { z += x[f] * m.w[f]; });
    const g = sigmoid(z) - label;
    FEATURES.forEach(f => { m.w[f] -= (lr || 0.6) * g * x[f]; });
    m.n += 1;
    m.history = (m.history || []).concat([{ label, p: sigmoid(z) }]).slice(-50);
    return m;
  }

  // ------------------------------------------------------------- actions
  function actionRequest(item, action, o) {
    const def = o.actions[action.type];
    const row = item.rows[0];
    const path = def.path.replace('{entity}', item.spec.source.entity).replace('{id}', row.id).replace('{task}', item.key);
    const body = { task: item.spec.id, version: item.spec.version || 1, ids: item.rows.map(r => r.id) };
    (def.params || []).forEach(p => { body[p] = action.params && action.params[p] !== undefined ? action.params[p] : null; });
    return { method: def.method, path, body, needs_confirm: !!def.destructive };
  }

  // ------------------------------------------------------------- sample rows for new entities
  function synthRows(o, entity, people, now, n) {
    const e = o.entities[entity];
    const names = ['Lattice', 'Figma', 'Gong', 'Notion', 'Datadog', 'Zendesk', 'Rippling', 'Snowflake'];
    let seed = entity.length * 7919;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    const out = [];
    for (let i = 0; i < (n || 6); i++) {
      const row = {};
      Object.entries(e.fields).forEach(([k, f]) => {
        if (k === 'id') row[k] = `${entity.slice(0, 3)}_${501 + i}`;
        else if (f.type === 'money') row[k] = Math.round(2 + rnd() * 60) * 1000;
        else if (f.type === 'number') row[k] = Math.round(rnd() * 100);
        else if (f.type === 'percent') row[k] = Math.round(rnd() * 100) / 100;
        else if (f.type === 'date') { const d = new Date(Date.parse(now) + Math.round((rnd() * 150 - 40)) * DAY); row[k] = d.toISOString().slice(0, 10); }
        else if (f.type === 'user') row[k] = people[Math.floor(rnd() * people.length)];
        else if (f.type === 'enum') row[k] = i % 4 === 3 ? f.values[f.values.length - 1] : f.values[0];
        else if (f.role === 'label') row[k] = names[i % names.length];
        else row[k] = null;
      });
      out.push(row);
    }
    return out;
  }

  // ------------------------------------------------------------- the contract the model reads
  function contractText(o) {
    const ents = Object.entries(o.entities).map(([k, e]) => `- ${k} (${e.label}): ` + Object.entries(e.fields).map(([f, d]) =>
      `${f}:${d.type}${d.values ? '[' + d.values.join('|') + ']' : ''}${d.to ? '->' + d.to : ''}${d.role ? ' role=' + d.role : ''}`).join(', ')).join('\n');
    const acts = Object.entries(o.actions).map(([k, a]) => `- ${k}: ${a.applies_to === '*' ? 'any entity' : a.applies_to.join(', ')}${a.destructive ? '; destructive: needs "confirm": true and cannot be primary' : ''}${a.params ? '; params: ' + a.params.join(', ') : ''}`).join('\n');
    return `ONTOLOGY v${o.version}
Field roles: ${Object.entries(o.roles).map(([k, v]) => k + ' (' + v + ')').join('; ')}
Entities:
${ents}
Standard actions:
${acts}
People roles: ${o.roles_for_people.join(', ')}
Ranking categories: ${Object.keys(o.categories).join(', ')}

TASK SPEC (one schema for every team)
Keys allowed: ${ALLOWED_TOP.join(', ')}.
- id snake_case unique; version int >= 1; owner_team string.
- title (<80 chars) and optional body (<160) use {field} placeholders from the source entity.
- audience: { roles: [people roles], scope: "self"|"org", owner_field?: user field (defaults to the entity's owner-role field) }.
- source: { entity, where: [condition] }. condition = { field, op, value }. ops: eq, neq, in(array), gt/gte/lt/lte (numeric), older_than_days (date more than N days ago) / within_days (date in the next N days), value = N, is_null/not_null (no value key). Percent values are fractions (0.9 = 90%).
- actions: 1-3 of { type, label?, primary?: true, confirm?: true, params? }; exactly one primary.
- detail_view: { fields: 1-8 of { key, label, format? } } formats: ${FORMATS.join(', ')}.
- grouping?: { min_items >= 2, title using {count} and {total} }.
- ranking: { category, due_field?, age_field?, amount_field? }. Leave the fields out when the ontology roles already say them.
- resolve_when: [condition] meaning "done" when all true. expire_after_days?: 1-90.

ONTOLOGY EXTENSION (only if the request needs a concept the ontology lacks)
{ "reason": string, "changes": [ one-key objects:
  { "add_entity": { name, label, fields: { id: {type:"text"}, ...{ type, values?, to?, role? } } } } (needs a role=label text field),
  { "add_field": { entity, name, field: { type, values?, role? } } },
  { "add_action": { name, label, applies_to: [entities] | "*", method, path, params?, destructive? } },
  { "add_enum_value": { entity, field, value } } ] }`;
  }

  const api = { OPS, FORMATS, FEATURES, BASELINE, fieldDef, fieldByRole, validate, validateExtension, applyExtension, effective,
    test, fmt, instantiate, features, rank, learn, initModel, actionRequest, synthRows, contractText, sigmoid };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Taskspec = api;
})(typeof self !== 'undefined' ? self : this);
