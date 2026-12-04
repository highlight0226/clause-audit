// push_via_api.mjs -- 通过 GitHub REST API 推送（绕过 git 的 HTTPS 推送）
//
// 为什么需要它：本机 `git push`（github.com:443）会触发网络重置，连浏览器都受影响；
// api.github.com 稳定可用。本脚本用 Git Data API 复现提交，保持本地/远端 SHA 一致。
// 相对 web-render 版增加了「空仓库首次推送」支持：远端没有分支时直接建初始 ref。
//
// 用法：
//   node tools/push_via_api.mjs --probe              # 只检测 API 连通
//   node tools/push_via_api.mjs --dry-run            # 只算差异，不写远端
//   node tools/push_via_api.mjs                      # 推送 HEAD 到 origin/main
//   node tools/push_via_api.mjs --branch dev         # 推到其它分支（不存在则创建）
//   node tools/push_via_api.mjs --tag v1.0.0         # 推送并创建/更新 tag
//   node tools/push_via_api.mjs --force              # 允许非快进
//
// 退出码：0 成功/已是最新；2 网络被重置或推送失败；3 需要 --force；4 用法/凭证问题
//
// 凭证：优先 env GITHUB_TOKEN / GH_TOKEN，否则用 `git credential fill` 取。
// 网络异常立即中止，不改用 git push。

import { execFileSync, spawnSync } from 'node:child_process';

const API = (process.env.GITHUB_API_BASE || 'https://api.github.com').replace(/\/$/, '');
const ARGS = process.argv.slice(2);
const has = (f) => ARGS.includes(f);
const valOf = (f, d = null) => {
  const i = ARGS.indexOf(f);
  if (i < 0) return d;
  const v = ARGS[i + 1];
  if (!v || v.startsWith('--')) fail(4, `缺少 ${f} 的值`);
  return v;
};

const NET_CODES = new Set(['ECONNRESET', 'ECONNREFUSED', 'ETIMEDOUT', 'ENOTFOUND', 'EAI_AGAIN', 'EPIPE', 'UND_ERR_SOCKET']);

function fail(code, msg) { console.error(msg); process.exit(code); }
function git(args, opts = {}) {
  return execFileSync('git', args, { encoding: opts.binary ? 'buffer' : 'utf8', maxBuffer: 64 << 20, ...opts });
}
function getToken() {
  if (process.env.GITHUB_TOKEN) return process.env.GITHUB_TOKEN.trim();
  if (process.env.GH_TOKEN) return process.env.GH_TOKEN.trim();
  try {
    const out = execFileSync('git', ['credential', 'fill'], {
      input: 'protocol=https\nhost=github.com\n\n', encoding: 'utf8', timeout: 30000,
    });
    const m = out.match(/^password=(.*)$/m);
    if (m) return m[1].trim();
  } catch { /* 落到下面 */ }
  return null;
}
function getRepo() {
  const url = git(['remote', 'get-url', 'origin']).trim();
  const m = url.match(/github\.com[:/]([^/]+)\/([^/]+?)(?:\.git)?$/);
  if (!m) fail(4, `无法从 origin 解析仓库：${url}`);
  return `${m[1]}/${m[2]}`;
}

let TOKEN = null;
function api(method, p, body, maxRetry = 3) {
  const curlEnv = { ...process.env };
  for (const k of Object.keys(curlEnv)) {
    if (/^(http|https|all|no)_proxy$/i.test(k)) delete curlEnv[k];   // 直连 api.github.com
  }
  const args = ['-sS', '-m', '90', '-X', method,
    '-H', 'Accept: application/vnd.github+json',
    '-H', 'Content-Type: application/json',
    '-H', 'User-Agent: clause-audit-push',
    '-w', '\n%{http_code}', API + p];
  if (TOKEN) args.push('-H', `Authorization: Bearer ${TOKEN}`);
  let payload = null;
  if (body !== undefined) { args.push('--data-binary', '@-'); payload = JSON.stringify(body); }
  const MAX_RETRY = Math.max(0, maxRetry);
  let last = null;
  for (let attempt = 0; attempt <= MAX_RETRY; attempt++) {
    const r = spawnSync('curl', args, { input: payload, encoding: 'utf8', env: curlEnv, maxBuffer: 32 << 20 });
    if (r.error) { last = { net: true, code: r.error.code || 'SPAWN', message: r.error.message }; }
    else {
      const out = r.stdout || '';
      const cut = out.lastIndexOf('\n');
      const raw = cut < 0 ? '' : out.slice(0, cut);
      const code = cut < 0 ? 0 : Number(out.slice(cut + 1).trim());
      if (r.status === 0 && code) {
        let data = null;
        if (raw.trim()) { try { data = JSON.parse(raw); } catch { data = { raw }; } }
        return { net: false, status: code, data };
      }
      last = { net: true, code: `curl(${r.status})`, message: (r.stderr || '').trim().split('\n')[0] || 'curl failed' };
    }
    if (attempt + 1 < MAX_RETRY) {
      const until = Date.now() + 1000 * (attempt + 1);
      while (Date.now() < until) { /* 同步退避，单次 ≤2s */ }
    }
  }
  return last;
}

async function probe() {
  const r = api('GET', '/rate_limit', undefined, 0);
  if (r.net) return { ok: false, reason: `连接失败（${r.code}）`, detail: r.message };
  if (r.status !== 200) return { ok: false, reason: `HTTP ${r.status}`, detail: JSON.stringify(r.data).slice(0, 200) };
  return { ok: true, remaining: r.data?.rate?.remaining ?? '?' };
}

function metaOf(sha) {
  const raw = git(['cat-file', 'commit', sha], { binary: true });
  const sep = raw.indexOf('\n\n');
  const header = raw.slice(0, sep).toString('utf8');
  const pick = (key) => {
    const m = header.match(new RegExp(`^${key} (.+?) <(.+?)> (\\d+) ([+-]\\d{4})$`, 'm'));
    if (!m) return null;
    const d = new Date(Number(m[3]) * 1000);
    const off = m[4], sign = off[0] === '-' ? -1 : 1;
    const hh = Number(off.slice(1, 3)), mm = Number(off.slice(3, 5));
    const loc = new Date(d.getTime() + sign * (hh * 60 + mm) * 60000);
    const pad = (n) => String(n).padStart(2, '0');
    const iso = `${loc.getUTCFullYear()}-${pad(loc.getUTCMonth() + 1)}-${pad(loc.getUTCDate())}T${pad(loc.getUTCHours())}:${pad(loc.getUTCMinutes())}:${pad(loc.getUTCSeconds())}${off.slice(0, 3)}:${off.slice(3)}`;
    return { name: m[1], email: m[2], date: iso };
  };
  const parents = [...header.matchAll(/^parent ([0-9a-f]{40})$/gm)].map(x => x[1]);
  return { message: raw.slice(sep + 2).toString('utf8'), parents,
    gpgsig: /^gpgsig /m.test(header), author: pick('author'), committer: pick('committer') };
}

async function maybeTag(repo, target) {
  const name = valOf('--tag');
  if (!name || has('--dry-run')) return;
  const r = api('POST', `/repos/${repo}/git/tags`, { tag: name, message: name, object: target, type: 'commit' });
  if (r.net) fail(2, `✗ 建 tag 对象时连接被重置（${r.code}）。`);
  if (r.status !== 200 && r.status !== 201) fail(2, `✗ 建 tag 对象失败：HTTP ${r.status}`);
  const u = api('PATCH', `/repos/${repo}/git/refs/tags/${name}`, { sha: r.data.sha, force: true });
  if (u.net) fail(2, `✗ 更新 tag ref 时连接被重置（${u.code}）。`);
  if (u.status !== 200 && u.status !== 201) {
    const c = api('POST', `/repos/${repo}/git/refs`, { ref: `refs/tags/${name}`, sha: r.data.sha });
    if (c.net) fail(2, `✗ 新建 tag ref 时连接被重置（${c.code}）。`);
    if (c.status === 422 && /already exists/i.test(JSON.stringify(c.data))) return;
    if (c.status !== 200 && c.status !== 201) fail(2, `✗ 新建 tag ref 失败：HTTP ${c.status}`);
  }
  console.log(`✓ tag ${name} → ${target.slice(0, 7)}`);
}

async function main() {
  if (has('--probe')) {
    console.log('探测 api.github.com …');
    const pr = await probe();
    if (!pr.ok) {
      console.error(`✗ API 不可用：${pr.reason}${pr.detail ? ' — ' + pr.detail : ''}`);
      console.error('  判定：网络被重置/不可达。稍后再试，不要改用 git push。');
      process.exit(2);
    }
    console.log(`✓ API 可用（剩余配额 ${pr.remaining}）`);
    return;
  }

  const repo = getRepo();
  const branch = valOf('--branch', 'main');
  const localHead = git(['rev-parse', 'HEAD']).trim();
  const shortHead = localHead.slice(0, 7);
  TOKEN = getToken();
  if (!TOKEN) fail(4, '没有可用凭证：设置 GITHUB_TOKEN，或先让 git credential 存好 token');

  console.log(`仓库 ${repo}  分支 ${branch}  本地 HEAD ${shortHead}`);
  const pr = await probe();
  if (!pr.ok) {
    console.error(`✗ API 不可用：${pr.reason}${pr.detail ? ' — ' + pr.detail : ''}`);
    console.error('  已中止，未做任何写入。稍后再试，不要改用 git push。');
    process.exit(2);
  }
  console.log(`✓ API 可用（剩余配额 ${pr.remaining}）`);

  // 1) 远端 ref：404 视为空仓库，首次推送时直接创建分支
  const refRes = api('GET', `/repos/${repo}/git/ref/heads/${branch}`);
  if (refRes.net) fail(2, `✗ 读取远端 ${branch} 时连接被重置（${refRes.code}）。已中止。`);
  // 空仓库的 ref 查询返回 409 "Git Repository is empty."，不是 404。
  const emptyRepo = refRes.status === 404 ||
    (refRes.status === 409 && /empty/i.test(JSON.stringify(refRes.data || {})));
  if (!emptyRepo && refRes.status !== 200) fail(2, `✗ 读取远端 ${branch} 失败：HTTP ${refRes.status}`);
  let remoteSha = emptyRepo ? null : refRes.data.object.sha;
  let bootstrapped = false;
  if (emptyRepo) {
    console.log('空仓库：Git Data API 写入会 409，先用 Contents API 建立初始分支…');
    const boot = api('PUT', `/repos/${repo}/contents/.gitkeep`,
      { message: 'bootstrap empty repository', content: Buffer.from('').toString('base64'), branch });
    if (boot.net) fail(2, `✗ 引导空仓库时连接被重置（${boot.code}），已中止。`);
    if (boot.status !== 200 && boot.status !== 201) {
      fail(2, `✗ 引导空仓库失败：HTTP ${boot.status} ${JSON.stringify(boot.data).slice(0, 200)}`);
    }
    bootstrapped = true;
    console.log('✓ 初始分支已建立，继续构建提交');
  } else {
    console.log(`远端 ${branch} ${remoteSha.slice(0, 7)}`);
    if (remoteSha === localHead) {
      console.log('✓ 已是最新，无需推送');
      await maybeTag(repo, localHead);
      return;
    }
    try { git(['cat-file', '-e', `${remoteSha}^{commit}`]); }
    catch { fail(4, `✗ 本地没有远端提交 ${remoteSha.slice(0, 7)}：请先 git fetch origin`); }
    let ancestor = false;
    try { git(['merge-base', '--is-ancestor', remoteSha, localHead]); ancestor = true; } catch { ancestor = false; }
    if (!ancestor && !has('--force')) {
      console.error(`✗ 历史分叉：远端 ${remoteSha.slice(0, 7)} 不是本地 ${shortHead} 的祖先。`);
      console.error('  确认覆盖远端时加 --force。已中止。');
      process.exit(3);
    }
    if (!ancestor) console.log('⚠ 非快进：--force 已指定');
  }

  // 2) 待推送提交
  const revRange = emptyRepo ? 'HEAD' : `${remoteSha}..${localHead}`;
  const commits = git(['rev-list', '--reverse', revRange]).trim().split('\n').filter(Boolean);
  console.log(`待推送 ${commits.length} 个提交${has('--dry-run') ? '（dry-run，不写入）' : ''}`);
  if (has('--dry-run')) {
    for (const c of commits) console.log(`  ${c.slice(0, 7)}  ${git(['log', '-1', '--format=%s', c]).trim()}`);
    return;
  }

  // 3) 起点 tree / commit
  let treeSha = null;
  let tipSha = null;
  if (!emptyRepo) {
    const rc = api('GET', `/repos/${repo}/git/commits/${remoteSha}`);
    if (rc.net) fail(2, `✗ 读取远端 commit 时连接被重置（${rc.code}）。`);
    if (rc.status !== 200) fail(2, `✗ 读取远端 commit 失败：HTTP ${rc.status}`);
    treeSha = rc.data.tree.sha;
    tipSha = remoteSha;
  }

  // 4) 逐提交重建
  for (const [idx, c] of commits.entries()) {
    const meta = metaOf(c);
    if (meta.gpgsig) fail(2, `✗ 提交 ${c.slice(0, 7)} 带 GPG 签名，API 无法保留签名与 SHA。`);
    if (meta.parents.length > 1) fail(2, `✗ 提交 ${c.slice(0, 7)} 是 merge commit，API 无法保留多父结构。`);

    const parentLocal = meta.parents[0];
    const baseForDiff = parentLocal && commits.includes(parentLocal) ? parentLocal : (emptyRepo ? null : remoteSha);
    let lines;
    if (baseForDiff) {
      const diff = git(['diff', '--no-renames', '--name-status', baseForDiff, c]).trim();
      lines = diff ? diff.split('\n').map(l => l.split('\t')) : [];
    } else {
      const names = git(['ls-tree', '-r', '--name-only', c]).trim();
      lines = names ? names.split('\n').map(p => ['A', p]) : [];
    }
    const entries = [];
    for (const [st, path] of lines) {
      if (st === 'D') { entries.push({ path, mode: '100644', type: 'blob', sha: null }); continue; }
      const content = git(['show', `${c}:${path}`], { binary: true });
      const mode = git(['ls-tree', c, '--', path]).trim().split(/\s+/)[0] || '100644';
      const r = api('POST', `/repos/${repo}/git/blobs`, { content: content.toString('base64'), encoding: 'base64' });
      if (r.net) fail(2, `✗ 上传 ${path} 时连接被重置（${r.code}）。远端分支未更新。`);
      if (r.status !== 200 && r.status !== 201) fail(2, `✗ 上传 ${path} 失败：HTTP ${r.status}`);
      entries.push({ path, mode, type: 'blob', sha: r.data.sha });
    }
    const trBody = { tree: entries };
    if (treeSha) trBody.base_tree = treeSha;
    const tr = api('POST', `/repos/${repo}/git/trees`, trBody);
    if (tr.net) fail(2, `✗ 建 tree 时连接被重置（${tr.code}）。`);
    if (tr.status !== 200 && tr.status !== 201) fail(2, `✗ 建 tree 失败：HTTP ${tr.status}`);
    treeSha = tr.data.sha;

    const body = { message: meta.message, tree: treeSha, parents: tipSha ? [tipSha] : [] };
    if (meta.author) body.author = meta.author;
    if (meta.committer) body.committer = meta.committer;
    const cr = api('POST', `/repos/${repo}/git/commits`, body);
    if (cr.net) fail(2, `✗ 建 commit 时连接被重置（${cr.code}）。远端分支未更新。`);
    if (cr.status !== 200 && cr.status !== 201) fail(2, `✗ 建 commit 失败：HTTP ${cr.status} ${JSON.stringify(cr.data).slice(0, 300)}`);
    tipSha = cr.data.sha;
    console.log(`  [${idx + 1}/${commits.length}] ${tipSha.slice(0, 7)} ${tipSha === c ? '(SHA 一致)' : '(SHA 不同)'}`);
  }

  // 5) 更新/创建分支 ref
  let upd;
  if (emptyRepo && bootstrapped) {
    // 引导提交已建立 ref，用 force 覆盖为本地根提交（保证 SHA 与本地一致）
    upd = api('PATCH', `/repos/${repo}/git/refs/heads/${branch}`, { sha: tipSha, force: true });
  } else if (emptyRepo) {
    upd = api('POST', `/repos/${repo}/git/refs`, { ref: `refs/heads/${branch}`, sha: tipSha });
  } else {
    upd = api('PATCH', `/repos/${repo}/git/refs/heads/${branch}`, { sha: tipSha, force: has('--force') });
  }
  if (upd.net) fail(2, `✗ 更新 ${branch} 时连接被重置（${upd.code}）。`);
  if (upd.status !== 200 && upd.status !== 201) fail(2, `✗ 更新 ${branch} 失败：HTTP ${upd.status} ${JSON.stringify(upd.data).slice(0, 200)}`);
  console.log(`✓ ${branch} → ${tipSha.slice(0, 7)}`);
  await maybeTag(repo, tipSha);
}

main().catch((e) => {
  const code = e?.cause?.code || e?.cause?.errors?.[0]?.code || e?.code;
  if (NET_CODES.has(code)) fail(2, `✗ 网络被重置（${code}）。已中止，未完成写入。`);
  fail(2, `✗ 失败：${e?.stack || e}`);
});
