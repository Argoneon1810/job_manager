/**
 * Optional Opt-In keyless public WebSearchProvider plugin for standalone DeepSeek Harness (`ctx.web`).
 * Zero DeepSeek API calls, zero API keys, zero external npm dependencies.
 *
 * [VERIFIED SCOPE, FRAGILITY & RATE-LIMIT NOTICE — READ BEFORE USE]
 * - Verified ONLY with: DeepSeek Harness `0.2.3-alpha.4` + `Qwen 3.8 Flash Next 120B (IQ3-XXS)`
 *   (128K context tuned patch, Windows).
 * - NOT guaranteed to behave identically across all open-weight models, quantizations, or settings.
 * - May break at any time when `dsh` updates its Cordis plugin / `ctx.web.registerSearchProvider`
 *   interface or patch schema, OR when external search engines change their HTML/RSS responses.
 * - Intended ONLY for small ad-hoc company checks (1–3 companies; hard cap: 6 queries/min,
 *   15 queries/session) to avoid home-IP CAPTCHA/blocking spillover. Do NOT use for 10+ company
 *   batch sweeps; use manual URL/file fallback or your own keyed search MCP/provider instead.
 * - Isolated strictly to `dsh` opt-in patches (`insert:`); has ZERO effect on non-`dsh`
 *   environments (Claude Code, Google Antigravity, plain git CLI).
 *
 * Multi-source keyless strategy (Korean-focused company checks):
 *   1. Naver Web (`search.naver.com/search.naver?where=web`): query-specific Korean web results.
 *   2. Google News RSS (`news.google.com/rss/search?hl=ko&gl=KR&ceid=KR:ko`): press/funding news.
 *   3. Bing RSS (`bing.com/search?format=rss`): official/global navigational sites & encyclopedias.
 */

export const name = 'local-public-search';
export const inject = ['web'];
export const PROVIDER_ID = 'local-public-search';

const USER_AGENT =
  'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
const CACHE_MS = 15 * 60 * 1000;
const GAP_MS = 2000;
const MAX_QUERIES_PER_MINUTE = 6;
const MAX_QUERIES_PER_SESSION = 15;
const COOLDOWN_BASE_MS = 60_000;
const COOLDOWN_MAX_MS = 10 * 60_000;

const ENTITIES = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
  '#39': "'",
  '#x27': "'",
  '#x2f': '/',
};

function decodeEntities(text) {
  return String(text || '').replace(/&(#x?[0-9a-f]+|[a-z]+);/gi, (whole, key) => {
    if (key[0] === '#') {
      const code =
        key[1].toLowerCase() === 'x'
          ? parseInt(key.slice(2), 16)
          : parseInt(key.slice(1), 10);
      return Number.isFinite(code) && code > 0 && code < 0x110000
        ? String.fromCodePoint(code)
        : whole;
    }
    return ENTITIES[key.toLowerCase()] ?? whole;
  });
}

function stripTags(text) {
  return decodeEntities(
    String(text || '')
      .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1')
      .replace(/<[^>]*>/g, ' ')
  )
    .replace(/\s+/g, ' ')
    .trim();
}

export function unwrapBingUrl(raw) {
  const value = decodeEntities(String(raw || '')).trim();
  try {
    const u = new URL(value, 'https://www.bing.com/');
    if (/(^|\.)bing\.com$/i.test(u.hostname)) {
      const encoded = u.searchParams.get('u');
      if (encoded && /^a1/.test(encoded)) {
        const b64 = encoded.slice(2).replace(/-/g, '+').replace(/_/g, '/');
        const target = Buffer.from(b64, 'base64').toString('utf8');
        const parsed = new URL(target);
        return /^https?:$/.test(parsed.protocol) ? parsed.href : null;
      }
      const direct = u.searchParams.get('url');
      if (direct && /^https?:\/\//i.test(direct)) return direct;
      return null;
    }
    return /^https?:$/.test(u.protocol) ? u.href : null;
  } catch {
    return null;
  }
}

export function parseRssItems(xml, unwrapFn = null) {
  const out = [];
  const seen = new Set();
  const items = String(xml || '').match(/<item\b[\s\S]*?<\/item>/gi) || [];
  for (const item of items) {
    const titleM = /<title>([\s\S]*?)<\/title>/i.exec(item);
    const linkM = /<link>([\s\S]*?)<\/link>/i.exec(item);
    const descM = /<description>([\s\S]*?)<\/description>/i.exec(item);
    const pubM = /<pubDate>([\s\S]*?)<\/pubDate>/i.exec(item);
    const rawLink = linkM ? stripTags(linkM[1]) : '';
    const url = unwrapFn ? unwrapFn(rawLink) : (/^https?:\/\//i.test(rawLink) ? rawLink : null);
    const title = titleM ? stripTags(titleM[1]) : '';
    if (!url || !title || seen.has(url)) continue;
    seen.add(url);
    const snippet = descM ? stripTags(descM[1]) : '';
    const publishedAt = pubM ? stripTags(pubM[1]) : '';
    out.push({
      url,
      title,
      ...(snippet && snippet !== title ? { snippet: snippet.slice(0, 300) } : {}),
      ...(publishedAt ? { publishedAt } : {}),
    });
  }
  return out;
}

export function parseNaverWebHtml(html) {
  const skipUrlRe =
    /(?:^https?:\/\/(?:dict|help|keep|nid|ader|adcr|search|ssl\.pstatic|static|mkt|section|my|kin\.naver\.com\/search|shopping|map|land|finance\.naver\.com\/search|m\.naver\.com\/shorts|clip\.naver\.com))|(?:naver\.com\/(?:search|help|policy|my))|(?:searchad|ader\.naver|adcr\.naver)/i;
  const dateOnlyRe = /^\d{4}\.\d{2}\.\d{2}\.?$|^(\d+[일주시간분개월년]\s*전)$/;
  const breadcrumbRe = /›|>\s*$/;

  const byUrl = new Map();
  const matches = String(html || '').matchAll(/<a\b[^>]*href="(https?:\/\/[^"]+)"[^>]*>([\s\S]*?)<\/a>/gi);
  for (const m of matches) {
    const url = decodeEntities(m[1]).trim();
    if (skipUrlRe.test(url)) continue;
    if (/^https?:\/\/blog\.naver\.com\/[^/]+\/?$/i.test(url)) continue;
    if (/^https?:\/\/www\.youtube\.com\/?(?:channel\/|@)?$/i.test(url)) continue;

    const text = stripTags(m[2]).replace(/\s*새 창 열림\s*/g, '').trim();
    if (text.length < 6 || dateOnlyRe.test(text)) continue;

    const prev = byUrl.get(url);
    if (!prev) {
      byUrl.set(url, { url, title: text, snippet: '' });
    } else {
      const prevIsCrumb = breadcrumbRe.test(prev.title) || prev.title.length < 10;
      const curIsCrumb = breadcrumbRe.test(text);
      if (prevIsCrumb && !curIsCrumb && text.length <= 120) {
        prev.title = text;
      } else if (text !== prev.title && text.length > prev.snippet.length) {
        if (text.length <= 120 && prev.title.length < text.length && !prev.snippet) {
          prev.snippet = prev.title;
          prev.title = text;
        } else {
          prev.snippet = text.slice(0, 300);
        }
      }
    }
  }
  return [...byUrl.values()].filter((r) => r.title.length >= 6 && !dateOnlyRe.test(r.title));
}

function sleep(ms, signal) {
  if (ms <= 0) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(signal?.reason || new Error('aborted'));
    };
    if (signal?.aborted) return onAbort();
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

export function createLocalPublicSearchProvider(options = {}) {
  const fetchFn = options.fetch || globalThis.fetch;
  const mock = options.mock || null;
  const maxPerMinute = Number(options.maxPerMinute) > 0 ? Number(options.maxPerMinute) : MAX_QUERIES_PER_MINUTE;
  const maxPerSession = Number(options.maxPerSession) > 0 ? Number(options.maxPerSession) : MAX_QUERIES_PER_SESSION;
  const cache = new Map();
  const recentTimestamps = [];
  let sessionCount = 0;
  const state = {
    naver: { lastAt: 0, cooldownUntil: 0, strikes: 0 },
    gnews: { lastAt: 0, cooldownUntil: 0, strikes: 0 },
    bing: { lastAt: 0, cooldownUntil: 0, strikes: 0 },
  };

  function markBlocked(src) {
    const s = state[src];
    s.strikes = Math.min(s.strikes + 1, 5);
    s.cooldownUntil = Date.now() + Math.min(COOLDOWN_BASE_MS * 2 ** (s.strikes - 1), COOLDOWN_MAX_MS);
  }
  function markOk(src) {
    state[src].strikes = 0;
    state[src].cooldownUntil = 0;
  }
  async function pace(src, signal) {
    const wait = state[src].lastAt + GAP_MS - Date.now();
    if (wait > 0) await sleep(wait, signal);
    state[src].lastAt = Date.now();
  }

  async function queryNaver(query, signal) {
    if (Date.now() < state.naver.cooldownUntil) return { status: 'cooldown', sources: [] };
    await pace('naver', signal);
    const url = `https://search.naver.com/search.naver?where=web&query=${encodeURIComponent(query)}`;
    const res = await fetchFn(url, {
      signal,
      headers: { 'user-agent': USER_AGENT, 'accept-language': 'ko-KR,ko;q=0.9,en;q=0.7' },
    });
    const html = await res.text();
    const parsed = parseNaverWebHtml(html);
    if (
      [202, 403, 429, 503].includes(res.status) ||
      (parsed.length === 0 && /자동화된|captcha|비정상적인 접근/i.test(html.slice(0, 30000)))
    ) {
      markBlocked('naver');
      return { status: `blocked:${res.status}`, sources: [] };
    }
    markOk('naver');
    return { status: 'ok', sources: parsed };
  }

  async function queryGoogleNews(query, signal) {
    if (Date.now() < state.gnews.cooldownUntil) return { status: 'cooldown', sources: [] };
    await pace('gnews', signal);
    const url = `https://news.google.com/rss/search?q=${encodeURIComponent(query)}&hl=ko&gl=KR&ceid=KR:ko`;
    const res = await fetchFn(url, {
      signal,
      headers: { 'user-agent': USER_AGENT, 'accept-language': 'ko-KR,ko;q=0.9' },
    });
    const xml = await res.text();
    if ([202, 403, 429, 503].includes(res.status) || !/<rss\b/i.test(xml)) {
      markBlocked('gnews');
      return { status: `blocked:${res.status}`, sources: [] };
    }
    markOk('gnews');
    return { status: 'ok', sources: parseRssItems(xml) };
  }

  async function queryBingRss(query, signal) {
    if (Date.now() < state.bing.cooldownUntil) return { status: 'cooldown', sources: [] };
    await pace('bing', signal);
    const url = `https://www.bing.com/search?format=rss&setlang=ko&cc=KR&q=${encodeURIComponent(query)}`;
    const res = await fetchFn(url, {
      signal,
      headers: { 'user-agent': USER_AGENT, 'accept-language': 'ko-KR,ko;q=0.9' },
    });
    const xml = await res.text();
    if ([202, 403, 429, 503].includes(res.status) || !/<rss\b/i.test(xml)) {
      markBlocked('bing');
      return { status: `blocked:${res.status}`, sources: [] };
    }
    markOk('bing');
    return { status: 'ok', sources: parseRssItems(xml, unwrapBingUrl) };
  }

  return {
    id: PROVIDER_ID,
    title: 'Local Keyless Public Search (Naver Web + Google News RSS + Bing RSS, Experimental)',
    description: {
      en: 'Experimental keyless public search verified only on dsh 0.2.3-alpha.4 + Qwen 3.8 120B. Small ad-hoc checks only (max 6/min, 15/session); may break on dsh or search-engine HTML changes.',
    },
    available() {
      return true;
    },
    async ready() {
      return true;
    },
    async search(request, signal) {
      const q = String(request?.query || '').trim();
      const maxResults = Number(request?.maxResults) > 0 ? Number(request.maxResults) : 10;

      if (mock === 'limited') {
        return {
          content:
            'Public search engines blocked or rate-limited this machine (HTTP 202/429). Do NOT retry or scrape search engines via web_fetch; record this axis as blocked and follow the fallback procedure.',
          sources: [],
          truncated: false,
        };
      }
      if (mock === 'offline') {
        return {
          content:
            'Public search is unreachable (network offline). Do NOT retry or scrape search engines via web_fetch; record this axis as blocked and follow the fallback procedure.',
          sources: [],
          truncated: false,
        };
      }

      const cacheKey = q.toLowerCase();
      const hit = cache.get(cacheKey);
      if (hit && Date.now() - hit.at < CACHE_MS) {
        return {
          ...(hit.content ? { content: hit.content } : {}),
          sources: hit.sources.slice(0, maxResults),
          truncated: hit.sources.length > maxResults,
        };
      }

      if (sessionCount >= maxPerSession) {
        return {
          content: `Local keyless search session cap (${maxPerSession} queries) reached to protect your IP from CAPTCHA/blocking. Do NOT retry or scrape search engines via web_fetch; follow the fallback procedure or use a keyed search MCP for large batches.`,
          sources: [],
          truncated: false,
        };
      }

      const now = Date.now();
      while (recentTimestamps.length > 0 && now - recentTimestamps[0] >= 60_000) {
        recentTimestamps.shift();
      }
      if (recentTimestamps.length >= maxPerMinute) {
        return {
          content: `Local keyless search per-minute cap (${maxPerMinute}/min) reached to protect your IP from CAPTCHA/blocking. Do NOT scrape search engines via web_fetch; wait or follow the fallback procedure.`,
          sources: [],
          truncated: false,
        };
      }
      recentTimestamps.push(now);
      sessionCount++;

      const notes = [];
      const merged = [];
      const seen = new Set();
      const addAll = (rows, cap) => {
        let added = 0;
        for (const row of rows) {
          if (added >= cap) break;
          if (!row?.url || seen.has(row.url)) continue;
          seen.add(row.url);
          merged.push(row);
          added++;
        }
      };

      const runners = [
        ['naver', () => queryNaver(q, signal), 5],
        ['gnews', () => queryGoogleNews(q, signal), 3],
        ['bing', () => queryBingRss(q, signal), 3],
      ];

      for (const [label, fn, cap] of runners) {
        try {
          const r = await fn();
          notes.push(`${label}=${r.status}(${r.sources.length})`);
          addAll(r.sources, cap);
        } catch (e) {
          notes.push(`${label}=err(${e.message})`);
        }
      }

      const allBlocked =
        merged.length === 0 && notes.every((n) => /blocked|cooldown|err/.test(n));
      const content = allBlocked
        ? `All keyless public search backends refused or failed (${notes.join(', ')}). Do NOT retry or scrape search engines via web_fetch; record this axis as blocked and follow the fallback procedure.`
        : undefined;

      if (!allBlocked) {
        cache.set(cacheKey, { at: Date.now(), sources: merged, content });
      }

      return {
        ...(content ? { content } : {}),
        sources: merged.slice(0, maxResults),
        truncated: merged.length > maxResults,
      };
    },
  };
}

export function apply(ctx, config = {}) {
  const provider = createLocalPublicSearchProvider({
    mock: config?.mock || null,
    maxPerMinute: config?.maxPerMinute,
    maxPerSession: config?.maxPerSession,
  });
  ctx.web.registerSearchProvider(provider);
}
