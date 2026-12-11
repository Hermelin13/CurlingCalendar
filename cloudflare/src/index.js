const encoder = new TextEncoder();
const importedSources = new Set(['excel', 'pdf', 'ical']);

const DEFAULT_CUP_STANDINGS_CSV_URL =
  'https://docs.google.com/spreadsheets/d/17rInHjZsT-sP6QSTcK4YhjQqo44TUzMCG7FjMASHjrY/export?format=csv&gid=116203339';
const DEFAULT_DIVISION_STANDINGS_URL =
  'https://vysledky.curling.cz/standings/default?seasonId=6&leagueId=351';


export default {
  async fetch(request, env) {
    try {
      const url = new URL(request.url);
      const origin = request.headers.get('Origin');
      const cors = corsHeaders(origin, env);
      if (!cors.allowed) return json({ error: 'Origin není povolen.' }, 403, cors.headers);
      if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors.headers });

      if (url.pathname === '/api/health' && request.method === 'GET') {
        return json({ ok: true }, 200, cors.headers);
      }
      if (url.pathname === '/api/users' && request.method === 'GET') {
        return listUsers(env, cors.headers);
      }
      if (url.pathname === '/api/login' && request.method === 'POST') {
        return login(request, env, cors.headers);
      }
      if (url.pathname === '/api/me' && request.method === 'GET') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        return json({ user: publicUser(auth.user) }, 200, cors.headers);
      }
      if (url.pathname === '/api/change-pin' && request.method === 'POST') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        return changePin(request, env, auth.user, cors.headers);
      }
      if (url.pathname === '/api/sync' && request.method === 'POST') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        if (!isCaptainUser(auth.user)) return json({ error: 'Ruční synchronizaci může spustit jen Adam.' }, 403, cors.headers);
        return triggerManualSync(env, cors.headers);
      }
      if (url.pathname === '/api/sync/status' && request.method === 'GET') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        if (!isCaptainUser(auth.user)) return json({ error: 'Stav ruční synchronizace může zobrazit jen Adam.' }, 403, cors.headers);
        return getManualSyncStatus(env, cors.headers);
      }
      if (url.pathname === '/api/events' && request.method === 'GET') {
        return listEvents(env, cors.headers);
      }
      if (url.pathname === '/api/events/cancel' && request.method === 'PUT') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        return cancelEvent(request, env, auth.user, cors.headers);
      }
      if (url.pathname === '/api/results' && request.method === 'PUT') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        return saveResult(request, env, auth.user, cors.headers);
      }
      if (url.pathname === '/api/results' && request.method === 'DELETE') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        return deleteResult(url, env, cors.headers);
      }
      if (url.pathname === '/api/stats' && request.method === 'GET') {
        return getStats(env, cors.headers);
      }
      if (url.pathname === '/api/attendance' && request.method === 'GET') {
        return getAttendance(url, env, cors.headers);
      }
      if (url.pathname === '/api/attendance-summary' && request.method === 'GET') {
        return getAttendanceSummary(env, cors.headers);
      }
      if (url.pathname === '/api/attendance' && request.method === 'PUT') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        return saveAttendance(request, env, auth.user, cors.headers);
      }
      if (url.pathname === '/api/trainings' && request.method === 'POST') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        if (!auth.user.can_manage_trainings) return json({ error: 'Nemáš oprávnění přidávat tréninky.' }, 403, cors.headers);
        return addTraining(request, env, auth.user, cors.headers);
      }
      if (url.pathname.startsWith('/api/trainings/') && request.method === 'DELETE') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        if (!auth.user.can_manage_trainings) return json({ error: 'Nemáš oprávnění mazat tréninky.' }, 403, cors.headers);
        const id = decodeURIComponent(url.pathname.slice('/api/trainings/'.length));
        return deleteTraining(id, env, cors.headers);
      }
      if (url.pathname === '/api/isport-sync' && request.method === 'POST') {
        const auth = await requireUser(request, env);
        if (auth.error) return json({ error: auth.error }, auth.status, cors.headers);
        if (!isCaptainUser(auth.user)) return json({ error: 'Synchronizaci iSportu může spustit jen Adam.' }, 403, cors.headers);
        return syncIsportReservations(request, env, auth.user, cors.headers);
      }
      if (url.pathname === '/api/import' && request.method === 'POST') {
        if (!secretBearerMatches(request, env.IMPORT_TOKEN)) return json({ error: 'Neplatný import token.' }, 401, cors.headers);
        return importEvents(request, env, cors.headers);
      }
      if (url.pathname === '/api/import-training-calendar' && request.method === 'POST') {
        if (!secretBearerMatches(request, env.IMPORT_TOKEN)) return json({ error: 'Neplatný import token.' }, 401, cors.headers);
        return importTrainingCalendar(request, env, cors.headers);
      }
      if (url.pathname === '/api/import-results' && request.method === 'POST') {
        if (!secretBearerMatches(request, env.IMPORT_TOKEN)) return json({ error: 'Neplatný import token.' }, 401, cors.headers);
        return importOfficialResults(request, env, cors.headers);
      }
      if (url.pathname === '/api/admin/users' && request.method === 'POST') {
        if (!secretBearerMatches(request, env.ADMIN_TOKEN)) return json({ error: 'Neplatný admin token.' }, 401, cors.headers);
        return upsertUsers(request, env, cors.headers);
      }
      return json({ error: 'Nenalezeno.' }, 404, cors.headers);
    } catch (err) {
      console.error(err);
      return json({ error: 'Interní chyba API.' }, 500);
    }
  }
};

function corsHeaders(origin, env) {
  const allowed = String(env.ALLOWED_ORIGINS || '').split(',').map(s => s.trim()).filter(Boolean);
  const localDev = Boolean(origin) && /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/i.test(origin);
  const ok = !origin || allowed.includes('*') || allowed.includes(origin) || localDev;
  const headers = {
    'Access-Control-Allow-Headers': 'Content-Type, Authorization',
    'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
    'Access-Control-Max-Age': '86400',
    'Vary': 'Origin'
  };
  if (origin && ok) headers['Access-Control-Allow-Origin'] = origin;
  return { allowed: ok, headers };
}

function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...extra }
  });
}

function isCaptainUser(u) {
  return String(u?.id || '').trim().toLowerCase() === 'adam' ||
    String(u?.name || '').trim().toLowerCase() === 'adam';
}

function publicUser(u) {
  return {
    id: u.id,
    name: u.name,
    canManageTrainings: Boolean(u.can_manage_trainings),
    isCaptain: isCaptainUser(u)
  };
}

function db(env) {
  const database = env.DB || env.cb_butchers_calendar;
  if (!database) throw new Error('Chybí D1 binding (DB / cb_butchers_calendar).');
  return database;
}

async function listUsers(env, headers) {
  const { results } = await db(env).prepare('SELECT id, name, can_manage_trainings FROM users WHERE active=1 ORDER BY name').all();
  return json({ users: results.map(publicUser) }, 200, headers);
}

async function login(request, env, headers) {
  const body = await readJson(request);
  const userId = String(body.userId || '').trim();
  const pin = String(body.pin || '');
  if (!userId || !/^\d{4,12}$/.test(pin)) return json({ error: 'Vyber uživatele a zadej PIN.' }, 400, headers);
  const user = await db(env).prepare('SELECT * FROM users WHERE id=? AND active=1').bind(userId).first();
  if (!user) return json({ error: 'Neplatné jméno nebo PIN.' }, 401, headers);
  const hash = await hashPin(pin, user.pin_salt, env.PIN_PEPPER);
  if (!timingSafeEqual(hash, user.pin_hash)) return json({ error: 'Neplatné jméno nebo PIN.' }, 401, headers);
  const token = await signSession({ sub: user.id, exp: Math.floor(Date.now()/1000) + 60*60*24*14 }, env.SESSION_SECRET);
  return json({ token, user: publicUser(user) }, 200, headers);
}

async function changePin(request, env, authUser, headers) {
  const body = await readJson(request);
  const currentPin = String(body.currentPin || '');
  const newPin = String(body.newPin || '');
  if (!/^\d{4,12}$/.test(currentPin) || !/^\d{4,12}$/.test(newPin)) {
    return json({ error: 'PIN musí mít 4 až 12 číslic.' }, 400, headers);
  }
  if (currentPin === newPin) return json({ error: 'Nový PIN musí být jiný než současný.' }, 400, headers);
  const user = await db(env).prepare('SELECT id, pin_salt, pin_hash FROM users WHERE id=? AND active=1').bind(authUser.id).first();
  if (!user) return json({ error: 'Uživatel neexistuje.' }, 404, headers);
  const currentHash = await hashPin(currentPin, user.pin_salt, env.PIN_PEPPER);
  if (!timingSafeEqual(currentHash, user.pin_hash)) return json({ error: 'Současný PIN není správný.' }, 401, headers);
  const salt = crypto.randomUUID();
  const hash = await hashPin(newPin, salt, env.PIN_PEPPER);
  await db(env).prepare('UPDATE users SET pin_salt=?, pin_hash=?, updated_at=CURRENT_TIMESTAMP WHERE id=?').bind(salt, hash, authUser.id).run();
  return json({ ok: true }, 200, headers);
}


function githubConfig(env) {
  const repository = String(env.GITHUB_REPOSITORY || '').trim();
  const token = String(env.GITHUB_TOKEN || '').trim();
  const workflow = String(env.GITHUB_WORKFLOW || 'update-calendar.yml').trim();
  const ref = String(env.GITHUB_REF || 'main').trim();

  if (!repository || !repository.includes('/')) {
    throw new Error('Chybí GITHUB_REPOSITORY ve formátu owner/repository.');
  }
  if (!token) throw new Error('Chybí GITHUB_TOKEN.');

  return { repository, token, workflow, ref };
}

function githubHeaders(token) {
  return {
    'Accept': 'application/vnd.github+json',
    'Authorization': `Bearer ${token}`,
    'X-GitHub-Api-Version': '2026-03-10',
    'User-Agent': 'cb-butchers-calendar'
  };
}

async function githubRequest(env, path, options = {}) {
  const cfg = githubConfig(env);
  const response = await fetch(`https://api.github.com/repos/${cfg.repository}${path}`, {
    ...options,
    headers: { ...githubHeaders(cfg.token), ...(options.headers || {}) }
  });

  if (!response.ok) {
    const body = await response.text().catch(() => '');
    throw new Error(`GitHub API ${response.status}${body ? `: ${body.slice(0, 300)}` : ''}`);
  }

  if (response.status === 204) return null;
  return response.json();
}

function publicWorkflowRun(run) {
  if (!run) return null;
  return {
    id: run.id,
    status: run.status || null,
    conclusion: run.conclusion || null,
    event: run.event || null,
    createdAt: run.created_at || null,
    updatedAt: run.updated_at || null,
    url: run.html_url || null
  };
}

async function latestManualSyncRun(env) {
  const cfg = githubConfig(env);
  const query = new URLSearchParams({
    event: 'workflow_dispatch',
    branch: cfg.ref,
    per_page: '1'
  });
  const data = await githubRequest(
    env,
    `/actions/workflows/${encodeURIComponent(cfg.workflow)}/runs?${query.toString()}`,
    { method: 'GET' }
  );
  return Array.isArray(data?.workflow_runs) ? data.workflow_runs[0] || null : null;
}

async function getManualSyncStatus(env, headers) {
  try {
    const run = await latestManualSyncRun(env);
    return json({ run: publicWorkflowRun(run) }, 200, headers);
  } catch (error) {
    return json({ error: error.message }, 502, headers);
  }
}

async function triggerManualSync(env, headers) {
  try {
    const cfg = githubConfig(env);
    const latest = await latestManualSyncRun(env);
    if (latest && (latest.status === 'queued' || latest.status === 'in_progress' || latest.status === 'waiting' || latest.status === 'pending')) {
      return json({ ok: true, alreadyRunning: true, run: publicWorkflowRun(latest) }, 200, headers);
    }

    const requestedAt = new Date().toISOString();
    await githubRequest(
      env,
      `/actions/workflows/${encodeURIComponent(cfg.workflow)}/dispatches`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ref: cfg.ref })
      }
    );

    return json({ ok: true, requestedAt }, 202, headers);
  } catch (error) {
    return json({ error: error.message }, 502, headers);
  }
}

async function requireUser(request, env) {
  const token = bearerToken(request);
  if (!token) return { error: 'Nejdřív se přihlas.', status: 401 };
  const payload = await verifySession(token, env.SESSION_SECRET);
  if (!payload?.sub) return { error: 'Přihlášení vypršelo. Přihlas se znovu.', status: 401 };
  const user = await db(env).prepare('SELECT id, name, can_manage_trainings, active FROM users WHERE id=?').bind(payload.sub).first();
  if (!user || !user.active) return { error: 'Uživatel není aktivní.', status: 401 };
  return { user };
}

async function listEvents(env, headers) {
  const { results } = await db(env).prepare(`
    SELECT e.id, e.source_type, e.date, e.start_time, e.payload_json,
           e.cancelled, e.cancelled_by, e.cancelled_at,
           r.our_score, r.opponent_score, r.note,
           r.lsd_advantage, r.our_lsd1, r.our_lsd2,
           r.opponent_lsd1, r.opponent_lsd2,
           r.result_source, r.source_url, r.updated_by AS result_updated_by,
           r.updated_at AS result_updated_at
    FROM events e
           LEFT JOIN match_results r ON r.event_id=e.id
    WHERE e.cancelled=0
    ORDER BY e.date, COALESCE(e.start_time, ''), e.id
  `).all();

  // iSport tabulky jsou samostatná doplňková vrstva. Pokud ještě není
  // spuštěná migrace 0005, kalendář dál funguje bez iSport filtrování.
  const isportState = await loadIsportReservationState(env);

  const events = [];
  for (const row of results) {
    let event;
    try { event = JSON.parse(row.payload_json); }
    catch { continue; }

    const source = String(row.source_type || event?.source?.type || '');

    if (isportState) {
      if (source === 'isport' && !isportState.activeEventIds.has(String(row.id))) {
        continue;
      }
      const isConflictCheckedTraining =
        event?.type === 'training' &&
        (source === 'training_sheet' || source === 'manual');

      if (isConflictCheckedTraining && trainingBlockedByIsport(event, isportState)) {
        continue;
      }
    }

    event.cancelled = Boolean(row.cancelled);
    event.cancelledBy = row.cancelled_by || null;
    event.cancelledAt = row.cancelled_at || null;
    if (row.our_score !== null && row.our_score !== undefined &&
        row.opponent_score !== null && row.opponent_score !== undefined) {
      event.result = {
        ourScore: Number(row.our_score),
        opponentScore: Number(row.opponent_score),
        note: row.note || null,
        lsdAdvantage: row.lsd_advantage === null || row.lsd_advantage === undefined
          ? null
          : Boolean(row.lsd_advantage),
        ourLsd1: row.our_lsd1 === null || row.our_lsd1 === undefined ? null : Number(row.our_lsd1),
        ourLsd2: row.our_lsd2 === null || row.our_lsd2 === undefined ? null : Number(row.our_lsd2),
        opponentLsd1: row.opponent_lsd1 === null || row.opponent_lsd1 === undefined ? null : Number(row.opponent_lsd1),
        opponentLsd2: row.opponent_lsd2 === null || row.opponent_lsd2 === undefined ? null : Number(row.opponent_lsd2),
        source: row.result_source || (row.result_updated_by ? 'manual' : null),
        sourceUrl: row.source_url || null,
        updatedAt: row.result_updated_at || null
      };
    }
    events.push(event);
  }

  return json({ events }, 200, headers);
}

async function loadIsportReservationState(env) {
  try {
    const database = db(env);
    const [daysResult, slotsResult, activeResult] = await Promise.all([
      database.prepare('SELECT date, lanes_json, synced_at FROM isport_sync_days').all(),
      database.prepare(`
        SELECT date, lane, start_time, end_time, kind
        FROM isport_reservation_slots
        ORDER BY date, lane, start_time
      `).all(),
      database.prepare(`
        SELECT event_id
        FROM isport_reservation_events
        WHERE active=1
      `).all()
    ]);

    const days = new Map();
    for (const row of daysResult.results || []) {
      let lanes = [];
      try { lanes = JSON.parse(row.lanes_json || '[]'); }
      catch (_) {}
      lanes = Array.isArray(lanes) ? lanes.map(v => String(v)).filter(Boolean) : [];
      days.set(String(row.date), { lanes, syncedAt: row.synced_at || null });
    }

    const slotsByDate = new Map();
    for (const row of slotsResult.results || []) {
      const date = String(row.date || '');
      if (!slotsByDate.has(date)) slotsByDate.set(date, []);
      slotsByDate.get(date).push({
        lane: String(row.lane || ''),
        startTime: String(row.start_time || ''),
        endTime: String(row.end_time || ''),
        kind: String(row.kind || 'busy')
      });
    }

    return {
      days,
      slotsByDate,
      activeEventIds: new Set((activeResult.results || []).map(row => String(row.event_id)))
    };
  } catch (err) {
    console.warn('iSport reservation state není dostupný; pokračuji bez něj.', err);
    return null;
  }
}

function minutesOfDay(value) {
  const match = String(value || '').match(/^(\d{1,2}):(\d{2})$/);
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (!Number.isInteger(hours) || !Number.isInteger(minutes) ||
      hours < 0 || hours > 23 || minutes < 0 || minutes > 59) return null;
  return hours * 60 + minutes;
}

function intervalsOverlap(startA, endA, startB, endB) {
  const a1 = minutesOfDay(startA);
  const a2 = minutesOfDay(endA);
  const b1 = minutesOfDay(startB);
  const b2 = minutesOfDay(endB);
  if ([a1, a2, b1, b2].some(v => v === null)) return false;
  return a1 < b2 && b1 < a2;
}

function normalizeLaneKey(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/\bdraha\b/g, '')
    .replace(/[^a-z0-9]+/g, '')
    .trim();
}

function trainingBlockedByIsport(event, state) {
  const date = String(event?.date || '');
  const day = state.days.get(date);
  if (!day || !day.lanes.length) return false;

  const startTime = String(event?.startTime || '');
  const endTime = String(event?.endTime || '');
  if (minutesOfDay(startTime) === null || minutesOfDay(endTime) === null) return false;

  const foreignBusy = (state.slotsByDate.get(date) || []).filter(slot => slot.kind === 'busy');

  // Pokud má ruční trénink konkrétní dráhu, kontrolujeme právě ji.
  // Jinak stačí jedna volná dráha po celý interval.
  let candidateLanes = day.lanes;
  const requestedRink = normalizeLaneKey(event?.rink);
  if (requestedRink) {
    const matching = day.lanes.filter(lane => normalizeLaneKey(lane) === requestedRink);
    if (matching.length) candidateLanes = matching;
  }

  // Naše vlastní iSport rezervace se jako cizí konflikt nepočítá.
  const hasUsableLane = candidateLanes.some(lane =>
    !foreignBusy.some(slot =>
      slot.lane === lane && intervalsOverlap(startTime, endTime, slot.startTime, slot.endTime)
    )
  );

  return !hasUsableLane;
}



async function cancelEvent(request, env, user, headers) {
  const body = await readJson(request);
  const eventId = String(body?.eventId || '').trim();
  if (!eventId) return json({ error: 'Chybí eventId.' }, 400, headers);

  const event = await db(env).prepare(
    'SELECT id, source_type, payload_json, cancelled FROM events WHERE id=?'
  ).bind(eventId).first();

  if (!event) return json({ error: 'Událost neexistuje.' }, 404, headers);

  let payload = {};
  try {
    payload = JSON.parse(event.payload_json || '{}');
  } catch (_) {}

  const isTraining = String(payload?.type || '').toLowerCase() === 'training';
  const isAllowedTrainingSource =
    event.source_type === 'manual' || event.source_type === 'training_sheet' || event.source_type === 'isport';

  if (!isCaptainUser(user) && !(isTraining && isAllowedTrainingSource)) {
    return json({
      error: 'Ostatní uživatelé mohou rušit jen ruční a automatické tréninky.'
    }, 403, headers);
  }

  if (!event.cancelled) {
    await db(env).prepare(`
      UPDATE events
      SET cancelled=1,
          cancelled_by=?,
          cancelled_at=CURRENT_TIMESTAMP,
          updated_at=CURRENT_TIMESTAMP
      WHERE id=?
    `).bind(user.id, eventId).run();
  }

  return json({ ok: true, eventId, cancelled: true }, 200, headers);
}
async function saveResult(request, env, user, headers) {
  const body = await readJson(request);
  const eventId = String(body.eventId || '').trim();
  const ourScore = Number(body.ourScore);
  const opponentScore = Number(body.opponentScore);
  const note = clean(body.note, 500);

  if (!eventId || !Number.isInteger(ourScore) || !Number.isInteger(opponentScore) ||
      ourScore < 0 || ourScore > 99 || opponentScore < 0 || opponentScore > 99) {
    return json({ error: 'Zadej platný výsledek 0–99 pro oba týmy.' }, 400, headers);
  }

  const row = await db(env).prepare(
    'SELECT payload_json, cancelled FROM events WHERE id=?'
  ).bind(eventId).first();
  if (!row) return json({ error: 'Zápas neexistuje.' }, 404, headers);
  if (row.cancelled) return json({ error: 'Zrušenému zápasu nelze měnit výsledek.' }, 400, headers);

  let event;
  try { event = JSON.parse(row.payload_json); }
  catch { return json({ error: 'Událost má neplatná data.' }, 500, headers); }

  if (event.type !== 'match' && !event.opponent) {
    return json({ error: 'Výsledek lze zadat jen k zápasu.' }, 400, headers);
  }

  await db(env).prepare(`
    INSERT INTO match_results(event_id,our_score,opponent_score,note,updated_by,result_source,source_url,updated_at)
    VALUES(?,?,?,?,?,'manual',NULL,CURRENT_TIMESTAMP)
      ON CONFLICT(event_id) DO UPDATE SET
      our_score=excluded.our_score,
                                 opponent_score=excluded.opponent_score,
                                 note=excluded.note,
                                 updated_by=excluded.updated_by,
                                 result_source='manual',
                                 source_url=NULL,
                                 updated_at=CURRENT_TIMESTAMP
  `).bind(eventId, ourScore, opponentScore, note, user.id).run();

  return json({
    ok: true,
    result: { ourScore, opponentScore, note, source: 'manual' }
  }, 200, headers);
}

async function deleteResult(url, env, headers) {
  const eventId = String(url.searchParams.get('eventId') || '').trim();
  if (!eventId) return json({ error: 'Chybí eventId.' }, 400, headers);
  await db(env).prepare('DELETE FROM match_results WHERE event_id=?').bind(eventId).run();
  return json({ ok: true }, 200, headers);
}


function standingsKey(value) {
  return String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/&amp;/g, 'and')
    .replace(/[^a-z0-9]+/g, '');
}

function parseStandingNumber(value) {
  const match = String(value || '').match(/\d+/);
  if (!match) return null;
  const number = Number(match[0]);
  return Number.isInteger(number) && number > 0 ? number : null;
}

function parseCsvRows(text) {
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;

  for (let i = 0; i < String(text || '').length; i++) {
    const ch = text[i];

    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          quoted = false;
        }
      } else {
        field += ch;
      }
      continue;
    }

    if (ch === '"') {
      quoted = true;
    } else if (ch === ',') {
      row.push(field);
      field = '';
    } else if (ch === '\n') {
      row.push(field.replace(/\r$/, ''));
      rows.push(row);
      row = [];
      field = '';
    } else {
      field += ch;
    }
  }

  row.push(field.replace(/\r$/, ''));
  if (row.length > 1 || row[0]) rows.push(row);
  return rows;
}

function findCupStandingPosition(csvText, teamName) {
  const teamKey = standingsKey(teamName);
  const rows = parseCsvRows(csvText);

  // Brněnský pohár: current sorted standings are in G:H,
  // with the mirrored/source table in M:N.
  const pairs = [[6, 7], [12, 13]];

  for (const [rankIndex, teamIndex] of pairs) {
    for (const row of rows) {
      if (standingsKey(row[teamIndex]) !== teamKey) continue;
      const position = parseStandingNumber(row[rankIndex]);
      if (position) return position;
    }
  }

  return null;
}

function decodeBasicHtml(value) {
  return String(value || '')
    .replace(/<br\s*\/?>/gi, ' ')
    .replace(/<[^>]*>/g, ' ')
    .replace(/&nbsp;|&#160;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&#(\d+);/g, (_, code) => String.fromCharCode(Number(code)))
    .replace(/\s+/g, ' ')
    .trim();
}

function findDivisionStandingPosition(html, teamName) {
  const teamKey = standingsKey(teamName);
  const rowMatches = String(html || '').matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi);

  for (const rowMatch of rowMatches) {
    const rowHtml = rowMatch[1];
    const cells = [...rowHtml.matchAll(/<t[dh]\b[^>]*>([\s\S]*?)<\/t[dh]>/gi)]
      .map(match => decodeBasicHtml(match[1]));

    if (cells.length < 2) continue;

    const teamFound = cells.some(cell => standingsKey(cell) === teamKey);
    if (!teamFound) continue;

    const position = parseStandingNumber(cells[0]);
    if (position) return position;
  }

  return null;
}

async function fetchStandingsText(url) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 6500);

  try {
    const response = await fetch(url, {
      signal: controller.signal,
      headers: {
        'Accept': 'text/html,text/csv,text/plain;q=0.9,*/*;q=0.8'
      }
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    return await response.text();
  } finally {
    clearTimeout(timeout);
  }
}

async function getCompetitionPositions(env, { needCup, needDivision }) {
  const teamName = env.TEAM_NAME || 'CB Butchers';

  const cupPromise = needCup
    ? fetchStandingsText(env.CUP_STANDINGS_CSV_URL || DEFAULT_CUP_STANDINGS_CSV_URL)
        .then(text => findCupStandingPosition(text, teamName))
        .catch(error => {
          console.warn('Brněnský pohár standings unavailable:', error);
          return null;
        })
    : Promise.resolve(null);

  const divisionPromise = needDivision
    ? fetchStandingsText(env.DIVISION_STANDINGS_URL || DEFAULT_DIVISION_STANDINGS_URL)
        .then(text => findDivisionStandingPosition(text, teamName))
        .catch(error => {
          console.warn('Divize standings unavailable:', error);
          return null;
        })
    : Promise.resolve(null);

  const [cup, division] = await Promise.all([cupPromise, divisionPromise]);
  return { cup, division };
}

function standingForCompetition(competition, sourceType, positions) {
  const key = standingsKey(competition);

  if (sourceType === 'excel' || key.includes('brnenskypohar')) {
    return positions.cup;
  }

  if (sourceType === 'pdf' || key.includes('diviz')) {
    return positions.division;
  }

  return null;
}

async function getStats(env, headers) {
  const { results } = await db(env).prepare(`
    SELECT e.id, e.date, e.start_time, e.payload_json,
           r.our_score, r.opponent_score, r.note,
           r.lsd_advantage, r.our_lsd1, r.our_lsd2,
           r.opponent_lsd1, r.opponent_lsd2,
           r.result_source, r.source_url, r.updated_at
    FROM events e
           JOIN match_results r ON r.event_id=e.id
    WHERE e.cancelled=0
    ORDER BY e.date DESC, COALESCE(e.start_time, '') DESC, e.id DESC
  `).all();

  const matches = [];
  const competitions = {};

  let wins = 0, losses = 0, draws = 0, pointsFor = 0, pointsAgainst = 0;
  let lsdKnown = 0, lsdAdvantages = 0;

  for (const row of results) {
    let event;
    try { event = JSON.parse(row.payload_json); }
    catch { continue; }

    const ourScore = Number(row.our_score);
    const opponentScore = Number(row.opponent_score);
    const outcome = ourScore > opponentScore ? 'win' : ourScore < opponentScore ? 'loss' : 'draw';

    if (outcome === 'win') wins++;
    else if (outcome === 'loss') losses++;
    else draws++;

    pointsFor += ourScore;
    pointsAgainst += opponentScore;

    const lsdAdvantage = row.lsd_advantage === null || row.lsd_advantage === undefined
      ? null
      : Boolean(row.lsd_advantage);
    if (lsdAdvantage !== null) {
      lsdKnown++;
      if (lsdAdvantage) lsdAdvantages++;
    }

    const competition = event.competition || sourceStatsLabel(event?.source?.type);
    if (!competitions[competition]) {
      competitions[competition] = {
        competition,
        sourceType: event?.source?.type || null,
        played: 0, wins: 0, losses: 0, draws: 0,
        pointsFor: 0, pointsAgainst: 0,
        lsdKnown: 0, lsdAdvantages: 0
      };
    }
    const c = competitions[competition];
    c.played++;
    c[outcome === 'win' ? 'wins' : outcome === 'loss' ? 'losses' : 'draws']++;
    c.pointsFor += ourScore;
    c.pointsAgainst += opponentScore;
    if (lsdAdvantage !== null) {
      c.lsdKnown++;
      if (lsdAdvantage) c.lsdAdvantages++;
    }

    matches.push({
      id: event.id,
      date: event.date,
      startTime: event.startTime || null,
      opponent: event.opponent || '—',
      competition,
      location: event.location || null,
      ourScore,
      opponentScore,
      outcome,
      note: row.note || null,
      lsdAdvantage,
      ourLsd1: row.our_lsd1 === null || row.our_lsd1 === undefined ? null : Number(row.our_lsd1),
      ourLsd2: row.our_lsd2 === null || row.our_lsd2 === undefined ? null : Number(row.our_lsd2),
      opponentLsd1: row.opponent_lsd1 === null || row.opponent_lsd1 === undefined ? null : Number(row.opponent_lsd1),
      opponentLsd2: row.opponent_lsd2 === null || row.opponent_lsd2 === undefined ? null : Number(row.opponent_lsd2),
      resultSource: row.result_source || null,
      sourceUrl: row.source_url || null
    });
  }

  const played = matches.length;

  const competitionValues = Object.values(competitions);
  const positions = await getCompetitionPositions(env, {
    needCup: competitionValues.some(c =>
      c.sourceType === 'excel' || standingsKey(c.competition).includes('brnenskypohar')
    ),
    needDivision: competitionValues.some(c =>
      c.sourceType === 'pdf' || standingsKey(c.competition).includes('diviz')
    )
  });

  const competitionRows = competitionValues
      .map(c => ({
        ...c,
        position: standingForCompetition(c.competition, c.sourceType, positions),
        difference: c.pointsFor - c.pointsAgainst,
        winPct: c.played ? Math.round((c.wins / c.played) * 1000) / 10 : 0,
        lsdPct: c.lsdKnown ? Math.round((c.lsdAdvantages / c.lsdKnown) * 1000) / 10 : 0
      }))
      .sort((a,b) => b.played - a.played || a.competition.localeCompare(b.competition, 'cs'));

  return json({
    summary: {
      played,
      wins,
      losses,
      draws,
      pointsFor,
      pointsAgainst,
      difference: pointsFor - pointsAgainst,
      winPct: played ? Math.round((wins / played) * 1000) / 10 : 0,
      lsdKnown,
      lsdAdvantages,
      lsdPct: lsdKnown ? Math.round((lsdAdvantages / lsdKnown) * 1000) / 10 : 0
    },
    form: matches.slice(0, 5).map(m => m.outcome),
    competitions: competitionRows,
    matches
  }, 200, headers);
}

function sourceStatsLabel(type) {
  return ({ excel: 'Brněnský pohár', pdf: 'MČR / divize', ical: 'EOS', manual: 'Ruční' })[type] || 'Ostatní';
}

async function getAttendance(url, env, headers) {
  const eventId = url.searchParams.get('eventId');
  if (!eventId) return json({ error: 'Chybí eventId.' }, 400, headers);
  const event = await db(env).prepare('SELECT attendance_enabled FROM events WHERE id=?').bind(eventId).first();
  if (!event) return json({ error: 'Událost neexistuje.' }, 404, headers);
  const { results } = await db(env).prepare(`
    SELECT u.id, u.name, a.status, a.updated_at
    FROM users u
           LEFT JOIN attendance a ON a.user_id=u.id AND a.event_id=?
    WHERE u.active=1
    ORDER BY u.name
  `).bind(eventId).all();
  return json({ attendance: results }, 200, headers);
}

async function getAttendanceSummary(env, headers) {
  const { results } = await db(env).prepare(`
    SELECT e.id AS event_id, u.id AS user_id, u.name, a.status
    FROM events e
           CROSS JOIN users u
           LEFT JOIN attendance a ON a.event_id=e.id AND a.user_id=u.id
    WHERE e.attendance_enabled=1 AND e.cancelled=0 AND u.active=1
    ORDER BY e.date, e.start_time, u.name
  `).all();
  const events = {};
  for (const row of results) {
    if (!events[row.event_id]) events[row.event_id] = [];
    events[row.event_id].push({ id: row.user_id, name: row.name, status: row.status || null });
  }
  return json({ events }, 200, headers);
}

async function saveAttendance(request, env, user, headers) {
  const body = await readJson(request);
  const eventId = String(body.eventId || '').trim();
  const status = String(body.status || '').trim();
  const targetUserId = String(body.userId || user.id || '').trim();

  if (!eventId || !targetUserId || !['yes','maybe','no'].includes(status)) {
    return json({ error: 'Neplatná odpověď.' }, 400, headers);
  }

  if (targetUserId !== String(user.id) && !isCaptainUser(user)) {
    return json({ error: 'Účast jiného hráče může měnit jen Adam.' }, 403, headers);
  }

  const event = await db(env).prepare(
    'SELECT attendance_enabled, cancelled FROM events WHERE id=?'
  ).bind(eventId).first();

  if (!event || !event.attendance_enabled) {
    return json({ error: 'U této události není docházka povolena.' }, 400, headers);
  }
  if (event.cancelled) {
    return json({ error: 'U zrušené události nelze měnit účast.' }, 400, headers);
  }

  const targetUser = await db(env).prepare(
    'SELECT id, active FROM users WHERE id=?'
  ).bind(targetUserId).first();

  if (!targetUser || !targetUser.active) {
    return json({ error: 'Hráč neexistuje nebo není aktivní.' }, 404, headers);
  }

  await db(env).prepare(`
    INSERT INTO attendance(event_id,user_id,status,source,updated_by,updated_at)
    VALUES(?,?,?,'manual',?,CURRENT_TIMESTAMP)
    ON CONFLICT(event_id,user_id) DO UPDATE SET
      status=excluded.status,
      source='manual',
      updated_by=excluded.updated_by,
      updated_at=CURRENT_TIMESTAMP
  `).bind(eventId, targetUserId, status, user.id).run();

  return json({
    ok: true,
    status,
    userId: targetUserId,
    overriddenByCaptain: targetUserId !== String(user.id)
  }, 200, headers);
}

async function addTraining(request, env, user, headers) {
  const body = await readJson(request);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(body.date || '')) || !/^\d{2}:\d{2}$/.test(String(body.startTime || ''))) {
    return json({ error: 'Datum a začátek jsou povinné.' }, 400, headers);
  }
  const id = `manual-${body.date}-${String(body.startTime).replace(':','')}-${crypto.randomUUID().slice(0,8)}`;
  const event = {
    id,
    type: 'training',
    title: String(body.title || 'Trénink').slice(0,120),
    team: env.TEAM_NAME || 'CB BUTchers',
    opponent: null,
    date: body.date,
    startTime: body.startTime,
    endTime: body.endTime || null,
    allDay: false,
    location: clean(body.location, 160),
    rink: clean(body.rink, 30),
    competition: null,
    description: clean(body.description, 1000),
    source: { type: 'manual', name: 'Web', url: null },
    editable: true,
    attendanceEnabled: true,
    createdBy: user.id
  };
  await storeEvent(env, event);
  return json({ event }, 201, headers);
}

async function deleteTraining(id, env, headers) {
  const row = await db(env).prepare('SELECT source_type FROM events WHERE id=?').bind(id).first();
  if (!row) return json({ error: 'Trénink neexistuje.' }, 404, headers);
  if (row.source_type !== 'manual') return json({ error: 'Mazat lze jen ručně přidané tréninky.' }, 400, headers);
  await db(env).batch([
    db(env).prepare('DELETE FROM attendance WHERE event_id=?').bind(id),
    db(env).prepare('DELETE FROM events WHERE id=?').bind(id)
  ]);
  return json({ ok: true }, 200, headers);
}

async function syncIsportReservations(request, env, user, headers) {
  const body = await readJson(request);
  const dates = Array.isArray(body?.dates)
    ? [...new Set(body.dates.map(v => String(v || '').trim()).filter(Boolean))]
    : [];
  const lanes = Array.isArray(body?.lanes)
    ? [...new Set(body.lanes.map(v => clean(v, 40)).filter(Boolean))]
    : [];
  const slots = Array.isArray(body?.slots) ? body.slots : [];

  if (!dates.length || dates.length > 8 || !dates.every(isIsoDate)) {
    return json({ error: 'Očekávám 1–8 platných datumů v dates.' }, 400, headers);
  }
  if (!lanes.length || lanes.length > 10) {
    return json({ error: 'Chybí seznam drah.' }, 400, headers);
  }
  if (slots.length > 2500) {
    return json({ error: 'Snapshot iSportu je příliš velký.' }, 400, headers);
  }

  const dateSet = new Set(dates);
  const laneSet = new Set(lanes);
  const cleanSlotsByKey = new Map();

  for (const raw of slots) {
    const date = String(raw?.date || '').trim();
    const lane = clean(raw?.lane, 40);
    const startTime = normalizeTime(raw?.startTime);
    const endTime = normalizeTime(raw?.endTime);
    const kind = raw?.kind === 'ours' ? 'ours' : 'busy';

    if (!dateSet.has(date) || !lane || !laneSet.has(lane) || !startTime || !endTime) continue;
    const startMin = minutesOfDay(startTime);
    const endMin = minutesOfDay(endTime);
    if (startMin === null || endMin === null || startMin >= endMin) continue;

    const key = `${date}|${lane}|${startTime}|${endTime}`;
    const current = cleanSlotsByKey.get(key);
    // Pokud by se stejná buňka objevila dvakrát, naše rezervace má přednost.
    if (!current || kind === 'ours') {
      cleanSlotsByKey.set(key, { date, lane, startTime, endTime, kind });
    }
  }

  const cleanSlots = [...cleanSlotsByKey.values()];
  const database = db(env);

  // Snapshot je autoritativní pro konkrétní dny: staré sloty těchto dnů nahradíme.
  const deleteSlotStatements = dates.map(date =>
    database.prepare('DELETE FROM isport_reservation_slots WHERE date=?').bind(date)
  );
  for (let i = 0; i < deleteSlotStatements.length; i += 50) {
    await database.batch(deleteSlotStatements.slice(i, i + 50));
  }

  const dayStatements = dates.map(date => database.prepare(`
    INSERT INTO isport_sync_days(date, lanes_json, synced_at)
    VALUES(?,?,CURRENT_TIMESTAMP)
    ON CONFLICT(date) DO UPDATE SET
      lanes_json=excluded.lanes_json,
      synced_at=CURRENT_TIMESTAMP
  `).bind(date, JSON.stringify(lanes)));
  for (let i = 0; i < dayStatements.length; i += 50) {
    await database.batch(dayStatements.slice(i, i + 50));
  }

  const slotStatements = cleanSlots.map(slot => database.prepare(`
    INSERT INTO isport_reservation_slots(date,lane,start_time,end_time,kind,synced_at)
    VALUES(?,?,?,?,?,CURRENT_TIMESTAMP)
    ON CONFLICT(date,lane,start_time,end_time) DO UPDATE SET
      kind=excluded.kind,
      synced_at=CURRENT_TIMESTAMP
  `).bind(slot.date, slot.lane, slot.startTime, slot.endTime, slot.kind));
  for (let i = 0; i < slotStatements.length; i += 50) {
    await database.batch(slotStatements.slice(i, i + 50));
  }

  // Dříve synchronizované iSport tréninky v těchto dnech nejdřív skryjeme.
  // Pokud jsou v aktuálním snapshotu znovu, níže je zase aktivujeme.
  const placeholders = dates.map(() => '?').join(',');
  await database.prepare(`
    UPDATE isport_reservation_events
    SET active=0, last_seen_at=CURRENT_TIMESTAMP
    WHERE event_id IN (
      SELECT id FROM events
      WHERE source_type='isport' AND date IN (${placeholders})
    )
  `).bind(...dates).run();

  const minDate = [...dates].sort()[0];
  const maxDate = [...dates].sort().at(-1);
  const existingResult = await database.prepare(`
    SELECT id, source_type, date, payload_json, cancelled
    FROM events
    WHERE date>=? AND date<=?
  `).bind(minDate, maxDate).all();

  const existingTrainings = [];
  for (const row of existingResult.results || []) {
    let payload;
    try { payload = JSON.parse(row.payload_json || '{}'); }
    catch { continue; }
    if (payload?.type !== 'training') continue;
    existingTrainings.push({
      id: String(row.id),
      sourceType: String(row.source_type || ''),
      date: String(row.date || payload.date || ''),
      startTime: normalizeTime(payload.startTime),
      endTime: normalizeTime(payload.endTime),
      cancelled: Boolean(row.cancelled)
    });
  }

  const ourGroups = new Map();
  for (const slot of cleanSlots) {
    if (slot.kind !== 'ours') continue;
    const key = `${slot.date}|${slot.startTime}|${slot.endTime}`;
    if (!ourGroups.has(key)) {
      ourGroups.set(key, {
        date: slot.date,
        startTime: slot.startTime,
        endTime: slot.endTime,
        lanes: new Set()
      });
    }
    ourGroups.get(key).lanes.add(slot.lane);
  }

  let activated = 0;
  let skippedExisting = 0;
  let skippedCancelled = 0;

  for (const group of ourGroups.values()) {
    const overlapsCancelled = existingTrainings.some(event =>
      event.cancelled &&
      event.date === group.date &&
      event.startTime && event.endTime &&
      intervalsOverlap(group.startTime, group.endTime, event.startTime, event.endTime)
    );
    if (overlapsCancelled) {
      skippedCancelled++;
      continue;
    }

    const alreadyRecorded = existingTrainings.some(event =>
      !event.cancelled &&
      event.sourceType !== 'isport' &&
      event.date === group.date &&
      event.startTime === group.startTime &&
      event.endTime === group.endTime
    );
    if (alreadyRecorded) {
      skippedExisting++;
      continue;
    }

    const eventId = isportEventId(group.date, group.startTime, group.endTime);
    const rink = [...group.lanes]
      .map(lane => lane.replace(/^Dráha\s*/i, '').trim() || lane)
      .sort((a, b) => a.localeCompare(b, 'cs'))
      .join(', ');

    const event = {
      id: eventId,
      type: 'training',
      title: 'Trénink – rezervováno',
      team: env.TEAM_NAME || 'CB BUTchers',
      opponent: null,
      date: group.date,
      startTime: group.startTime,
      endTime: group.endTime,
      allDay: false,
      location: 'Curling Brno',
      rink: rink || null,
      competition: null,
      description: 'Rezervace synchronizovaná z iSportu.',
      source: {
        type: 'isport',
        name: 'Curling Brno – rezervace',
        url: 'https://curlingbrno.isportsystem.cz/'
      },
      editable: false,
      attendanceEnabled: true,
      syncedBy: user.id
    };

    // UPSERT nemění sloupec cancelled, takže ručně zrušený iSport trénink
    // se tímto nikdy neobnoví.
    await eventStatement(env, event).run();
    await database.prepare(`
      INSERT INTO isport_reservation_events(event_id,active,last_seen_at)
      VALUES(?,1,CURRENT_TIMESTAMP)
      ON CONFLICT(event_id) DO UPDATE SET
        active=1,
        last_seen_at=CURRENT_TIMESTAMP
    `).bind(eventId).run();
    activated++;
  }

  return json({
    ok: true,
    dates: dates.length,
    lanes: lanes.length,
    slots: cleanSlots.length,
    ourReservations: ourGroups.size,
    activated,
    skippedExisting,
    skippedCancelled
  }, 200, headers);
}

function isIsoDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ''))) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function normalizeTime(value) {
  const match = String(value || '').trim().match(/^(\d{1,2}):(\d{2})$/);
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59) return null;
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}`;
}

function isportEventId(date, startTime, endTime) {
  return `isport-${date}-${startTime.replace(':','')}-${endTime.replace(':','')}`;
}

async function importEvents(request, env, headers) {
  const body = await readJson(request);
  const events = Array.isArray(body) ? body : body.events;
  if (!Array.isArray(events)) return json({ error: 'Očekávám pole events.' }, 400, headers);

  const cleanEvents = events.filter(
      e => importedSources.has(e?.source?.type) && e.id && e.date
  );

  const database = db(env);

  // DŮLEŽITÉ:
  // Události už před importem nemažeme. attendance.event_id má ON DELETE CASCADE,
  // takže původní DELETE mazal spolu s událostmi i veškerou docházku.
  // Nejdřív provedeme UPSERT stávajících událostí, čímž jejich řádky i docházka zůstanou.
  const { results: existingRows } = await database.prepare(
      "SELECT id FROM events WHERE source_type IN ('excel','pdf','ical') AND cancelled=0"
  ).all();

  for (let i = 0; i < cleanEvents.length; i += 50) {
    await database.batch(
        cleanEvents.slice(i, i + 50).map(e => eventStatement(env, e))
    );
  }

  // Odstraníme pouze události, které už opravdu ve zdrojích nejsou.
  // U těch je smazání docházky očekávané.
  const incomingIds = new Set(cleanEvents.map(e => String(e.id)));
  const staleIds = (existingRows || [])
      .map(row => String(row.id))
      .filter(id => !incomingIds.has(id));

  let removed = 0;
  for (let i = 0; i < staleIds.length; i += 50) {
    const chunk = staleIds.slice(i, i + 50);
    const writes = await database.batch(chunk.map(id => database.prepare(`
      DELETE FROM events WHERE id=? AND NOT EXISTS (
        SELECT 1 FROM match_results WHERE event_id=events.id AND
          (result_source='manual' OR (result_source IS NULL AND updated_by IS NOT NULL))
      )`).bind(id)));
    removed += writes.reduce((sum, r) => sum + Number(r.meta?.changes || 0), 0);
  }

  return json({
    ok: true,
    imported: cleanEvents.length,
    removed
  }, 200, headers);
}

async function importTrainingCalendar(request, env, headers) {
  const body = await readJson(request);
  const events = Array.isArray(body?.events) ? body.events : [];
  const attendance = Array.isArray(body?.attendance) ? body.attendance : [];
  const managedUserIds = Array.isArray(body?.managedUserIds)
    ? [...new Set(body.managedUserIds.map(v => String(v || '').trim()).filter(Boolean))]
    : [];
  const syncFrom = String(body?.syncFrom || '').trim();

  if (!/^\d{4}-\d{2}-\d{2}$/.test(syncFrom)) {
    return json({ error: 'Chybí nebo je neplatné syncFrom.' }, 400, headers);
  }

  if (events.length > 500 || attendance.length > 5000 || managedUserIds.length > 20) {
    return json({ error: 'Import tréninkového kalendáře je příliš velký.' }, 400, headers);
  }
  if (!managedUserIds.length) {
    return json({ error: 'Chybí managedUserIds pro automatickou docházku.' }, 400, headers);
  }

  const cleanEvents = [];
  const incomingIds = new Set();
  for (const event of events) {
    if (!event?.id || !event?.date || event?.source?.type !== 'training_sheet' || event.type !== 'training') {
      return json({ error: 'Neplatná událost v tréninkovém kalendáři.' }, 400, headers);
    }
    const id = String(event.id);
    if (incomingIds.has(id)) return json({ error: `Duplicitní event ID: ${id}` }, 400, headers);
    incomingIds.add(id);
    cleanEvents.push(event);
  }

  const activeUsers = await db(env).prepare(
    'SELECT id FROM users WHERE active=1'
  ).all();
  const activeUserIds = new Set((activeUsers.results || []).map(row => String(row.id)));
  const managed = managedUserIds.filter(id => activeUserIds.has(id));
  if (!managed.length) {
    return json({ error: 'Žádný managedUserId neodpovídá aktivnímu uživateli.' }, 400, headers);
  }

  const cleanAttendance = [];
  const seenAttendance = new Set();
  for (const item of attendance) {
    const eventId = String(item?.eventId || '').trim();
    const userId = String(item?.userId || '').trim();
    const status = String(item?.status || '').trim();
    if (!incomingIds.has(eventId) || !managed.includes(userId) || !['yes','maybe','no'].includes(status)) {
      return json({ error: 'Neplatný řádek automatické docházky.' }, 400, headers);
    }
    const key = `${eventId}|${userId}`;
    if (seenAttendance.has(key)) continue;
    seenAttendance.add(key);
    cleanAttendance.push({ eventId, userId, status });
  }

  const database = db(env);
  // Spravujeme jen dnešní a budoucí automatické tréninky.
  // Historické tréninky a jejich docházka zůstávají zachované.
  const { results: existingRows } = await database.prepare(
    "SELECT id FROM events WHERE source_type='training_sheet' AND date>=? AND cancelled=0"
  ).bind(syncFrom).all();

  // 1) Nejdřív UPSERT eventů, aby případná existující attendance nezmizela kvůli změně payloadu.
  for (let i = 0; i < cleanEvents.length; i += 50) {
    await database.batch(cleanEvents.slice(i, i + 50).map(e => eventStatement(env, e)));
  }

  const { results: cancelledRows } = await database.prepare(
    "SELECT id FROM events WHERE source_type='training_sheet' AND date>=? AND cancelled=1"
  ).bind(syncFrom).all();
  const cancelledIds = new Set((cancelledRows || []).map(row => String(row.id)));
  const activeCleanEvents = cleanEvents.filter(event => !cancelledIds.has(String(event.id)));
  const activeAttendance = cleanAttendance.filter(item => !cancelledIds.has(item.eventId));

  // 2) U hráčů spravovaných Google tabulkou nastavujeme stav autoritativně.
  // Smažeme jejich staré odpovědi na aktuálních auto-trénincích a vložíme nový yes/maybe/no.
  if (activeCleanEvents.length && managed.length) {
    const placeholders = managed.map(() => '?').join(',');
    const deletes = activeCleanEvents.map(event =>
      database.prepare(
        `DELETE FROM attendance
         WHERE event_id=? AND user_id IN (${placeholders}) AND source='training_sheet'`
      ).bind(String(event.id), ...managed)
    );
    for (let i = 0; i < deletes.length; i += 50) {
      await database.batch(deletes.slice(i, i + 50));
    }
  }

  const attendanceStatements = activeAttendance.map(item => database.prepare(`
    INSERT INTO attendance(event_id,user_id,status,source,updated_by,updated_at)
    VALUES(?,?,?,'training_sheet',NULL,CURRENT_TIMESTAMP)
    ON CONFLICT(event_id,user_id) DO UPDATE SET
      status=excluded.status,
      source='training_sheet',
      updated_by=NULL,
      updated_at=CURRENT_TIMESTAMP
    WHERE attendance.source='training_sheet'
  `).bind(item.eventId, item.userId, item.status));

  for (let i = 0; i < attendanceStatements.length; i += 50) {
    await database.batch(attendanceStatements.slice(i, i + 50));
  }

  // 3) Auto-tréninky, které už tabulka negeneruje, odstraníme.
  // Tím se přes ON DELETE CASCADE odstraní i jejich docházka.
  const staleIds = (existingRows || [])
    .map(row => String(row.id))
    .filter(id => !incomingIds.has(id));

  for (let i = 0; i < staleIds.length; i += 50) {
    await database.batch(
      staleIds.slice(i, i + 50).map(id =>
        database.prepare('DELETE FROM events WHERE id=?').bind(id)
      )
    );
  }

  return json({
    ok: true,
    imported: cleanEvents.length,
    attendance: activeAttendance.length,
    removed: staleIds.length,
    skippedCancelled: cancelledIds.size,
    managedUsers: managed.length
  }, 200, headers);
}

async function importOfficialResults(request, env, headers) {
  const body = await readJson(request);
  const results = Array.isArray(body) ? body : body.results;

  if (!Array.isArray(results) || results.length > 200) {
    return json({ error: 'Očekávám pole results (max. 200 položek).' }, 400, headers);
  }

  const database = db(env);
  const statements = [];
  const eventIds = [];
  let skipped = 0;

  for (const item of results) {
    const eventId = String(item?.eventId || '').trim();
    const ourScore = Number(item?.ourScore);
    const opponentScore = Number(item?.opponentScore);

    if (!eventId ||
        !Number.isInteger(ourScore) || !Number.isInteger(opponentScore) ||
        ourScore < 0 || ourScore > 99 ||
        opponentScore < 0 || opponentScore > 99) {
      skipped++;
      continue;
    }

    const eventRow = await database.prepare(
      'SELECT payload_json, cancelled FROM events WHERE id=?'
    ).bind(eventId).first();

    if (!eventRow || eventRow.cancelled) {
      skipped++;
      continue;
    }

    let event;
    try { event = JSON.parse(eventRow.payload_json); }
    catch {
      skipped++;
      continue;
    }

    if (event.type !== 'match' && !event.opponent) {
      skipped++;
      continue;
    }

    const requestedResultSource = String(item?.resultSource || 'official').trim();
    const resultSource =
      requestedResultSource === 'google_sheet' ? 'google_sheet' : 'official';

    const lsdAdvantage =
      item.lsdAdvantage === true ? 1 :
      item.lsdAdvantage === false ? 0 :
      null;

    const numberOrNull = value => {
      if (value === null || value === undefined || value === '') return null;
      const n = Number(value);
      return Number.isFinite(n) ? n : null;
    };

    eventIds.push(eventId);
    statements.push(database.prepare(`
      INSERT INTO match_results(
        event_id, our_score, opponent_score, note, updated_by,
        lsd_advantage, our_lsd1, our_lsd2, opponent_lsd1, opponent_lsd2,
        result_source, source_url, updated_at
      )
      VALUES(?,?,?,NULL,NULL,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
      ON CONFLICT(event_id) DO UPDATE SET
        our_score=excluded.our_score,
        opponent_score=excluded.opponent_score,
        lsd_advantage=CASE
          WHEN excluded.result_source='official' THEN excluded.lsd_advantage
          ELSE match_results.lsd_advantage
        END,
        our_lsd1=CASE
          WHEN excluded.result_source='official' THEN excluded.our_lsd1
          ELSE match_results.our_lsd1
        END,
        our_lsd2=CASE
          WHEN excluded.result_source='official' THEN excluded.our_lsd2
          ELSE match_results.our_lsd2
        END,
        opponent_lsd1=CASE
          WHEN excluded.result_source='official' THEN excluded.opponent_lsd1
          ELSE match_results.opponent_lsd1
        END,
        opponent_lsd2=CASE
          WHEN excluded.result_source='official' THEN excluded.opponent_lsd2
          ELSE match_results.opponent_lsd2
        END,
        result_source=excluded.result_source,
        source_url=excluded.source_url,
        updated_by=NULL,
        updated_at=CURRENT_TIMESTAMP
      WHERE COALESCE(match_results.result_source, '') <> 'manual'
        AND NOT (match_results.result_source IS NULL AND match_results.updated_by IS NOT NULL)
    `).bind(
      eventId,
      ourScore,
      opponentScore,
      lsdAdvantage,
      numberOrNull(item.ourLsd1),
      numberOrNull(item.ourLsd2),
      numberOrNull(item.opponentLsd1),
      numberOrNull(item.opponentLsd2),
      resultSource,
      clean(item.sourceUrl, 500)
    ));
  }

  const acceptedEventIds = [];
  const protectedEventIds = [];
  for (let i = 0; i < statements.length; i += 50) {
    const writes = await database.batch(statements.slice(i, i + 50));
    writes.forEach((result, j) => {
      (Number(result.meta?.changes || 0) > 0 ? acceptedEventIds : protectedEventIds).push(eventIds[i+j]);
    });
  }

  return json({
    ok: true,
    imported: acceptedEventIds.length,
    acceptedEventIds,
    protectedEventIds,
    skipped
  }, 200, headers);
}

async function upsertUsers(request, env, headers) {
  const body = await readJson(request);
  const users = Array.isArray(body) ? body : body.users;
  if (!Array.isArray(users) || users.length < 1 || users.length > 20) return json({ error: 'Očekávám pole users.' }, 400, headers);
  const statements = [];
  for (const u of users) {
    const id = String(u.id || '').trim().toLowerCase();
    const name = String(u.name || '').trim();
    const pin = String(u.pin || '');
    if (!/^[a-z0-9_-]{2,40}$/.test(id) || !name || !/^\d{4,12}$/.test(pin)) return json({ error: `Neplatný uživatel: ${name || id}` }, 400, headers);
    const salt = crypto.randomUUID();
    const hash = await hashPin(pin, salt, env.PIN_PEPPER);
    statements.push(db(env).prepare(`
      INSERT INTO users(id,name,pin_salt,pin_hash,can_manage_trainings,active,updated_at)
      VALUES(?,?,?,?,?,1,CURRENT_TIMESTAMP)
        ON CONFLICT(id) DO UPDATE SET name=excluded.name,pin_salt=excluded.pin_salt,pin_hash=excluded.pin_hash,
                             can_manage_trainings=excluded.can_manage_trainings,active=1,updated_at=CURRENT_TIMESTAMP
    `).bind(id, name, salt, hash, u.canManageTrainings ? 1 : 0));
  }
  await db(env).batch(statements);
  return json({ ok: true, users: users.length }, 200, headers);
}

async function storeEvent(env, event) {
  await eventStatement(env, event).run();
}

function eventStatement(env, e) {
  return db(env).prepare(`
    INSERT INTO events(id,source_type,date,start_time,payload_json,editable,attendance_enabled,updated_at)
    VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
      ON CONFLICT(id) DO UPDATE SET source_type=excluded.source_type,date=excluded.date,start_time=excluded.start_time,
                           payload_json=excluded.payload_json,editable=excluded.editable,attendance_enabled=excluded.attendance_enabled,updated_at=CURRENT_TIMESTAMP
  `).bind(
      String(e.id), String(e?.source?.type || 'manual'), String(e.date), e.startTime || null,
      JSON.stringify(e), e.editable ? 1 : 0, e.attendanceEnabled ? 1 : 0
  );
}

async function readJson(request) {
  try { return await request.json(); }
  catch { throw new Error('Neplatné JSON tělo.'); }
}

function clean(value, max) {
  const v = String(value || '').trim();
  return v ? v.slice(0, max) : null;
}

function bearerToken(request) {
  const h = request.headers.get('Authorization') || '';
  return h.startsWith('Bearer ') ? h.slice(7).trim() : '';
}

function secretBearerMatches(request, secret) {
  const token = bearerToken(request);
  return Boolean(secret && token && timingSafeEqual(token, String(secret)));
}

async function hashPin(pin, salt, pepper) {
  const bytes = await crypto.subtle.digest('SHA-256', encoder.encode(`${salt}:${pin}:${pepper || ''}`));
  return bytesToHex(new Uint8Array(bytes));
}

function timingSafeEqual(a, b) {
  a = String(a || ''); b = String(b || '');
  if (a.length !== b.length) return false;
  let x = 0;
  for (let i=0; i<a.length; i++) x |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return x === 0;
}

function bytesToHex(bytes) { return [...bytes].map(b => b.toString(16).padStart(2,'0')).join(''); }
function base64urlEncode(bytes) {
  let s = ''; for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
}
function base64urlDecode(s) {
  s = s.replace(/-/g,'+').replace(/_/g,'/'); while (s.length % 4) s += '=';
  const bin = atob(s); return Uint8Array.from(bin, c => c.charCodeAt(0));
}
async function hmac(data, secret) {
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret || ''), { name:'HMAC', hash:'SHA-256' }, false, ['sign','verify']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', key, encoder.encode(data)));
}
async function signSession(payload, secret) {
  const body = base64urlEncode(encoder.encode(JSON.stringify(payload)));
  const sig = base64urlEncode(await hmac(body, secret));
  return `${body}.${sig}`;
}
async function verifySession(token, secret) {
  const [body, sig] = String(token).split('.');
  if (!body || !sig) return null;
  const expected = base64urlEncode(await hmac(body, secret));
  if (!timingSafeEqual(sig, expected)) return null;
  try {
    const payload = JSON.parse(new TextDecoder().decode(base64urlDecode(body)));
    if (!payload.exp || payload.exp < Math.floor(Date.now()/1000)) return null;
    return payload;
  } catch { return null; }
}
