// prepare_release.mjs -- 发版准备：把 tag 版本号写进前端与 README，并生成一个提交。
//
// tag 是版本的唯一真相源：前端 APP_VERSION 与 README 版本表不再手改，
// 由本脚本从 --tag 自动写入，保证「tag 版本 = 页脚版本 = README 版本」。
//
// 用法：
//   node tools/prepare_release.mjs --tag v1.4.0 --desc "本次主要内容"
//   node tools/prepare_release.mjs --tag v1.4.0 --desc "..." --dry-run
//
// 做完会提示跑：node tools/push_via_api.mjs --tag v1.4.0
//
// 约束：
//   - tag 必须形如 vX.Y.Z 且大于当前最新 tag（按数字比较）
//   - 工作区必须干净，避免把无关改动卷进发版提交
//   - --desc 必填，写进 README 版本表新行

import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const ARGS = process.argv.slice(2);
const has = (f) => ARGS.includes(f);
const valOf = (f) => {
  const i = ARGS.indexOf(f);
  if (i < 0 || !ARGS[i + 1] || ARGS[i + 1].startsWith('--')) return null;
  return ARGS[i + 1];
};
const fail = (msg) => { console.error('✗ ' + msg); process.exit(1); };
const git = (args) => execFileSync('git', args, { encoding: 'utf8' }).trim();

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const WEB = resolve(ROOT, 'web/index.html');
const README = resolve(ROOT, 'README.md');

function cmp(a, b) {
  const pa = a.split('.').map(Number), pb = b.split('.').map(Number);
  for (let i = 0; i < 3; i++) if (pa[i] !== pb[i]) return pa[i] - pb[i];
  return 0;
}

function main() {
  const tag = valOf('--tag');
  const desc = valOf('--desc');
  if (!tag) fail('缺少 --tag，例：--tag v1.4.0');
  const m = /^v(\d+)\.(\d+)\.(\d+)$/.exec(tag);
  if (!m) fail('tag 必须形如 vX.Y.Z，收到：' + tag);
  const ver = m[1] + '.' + m[2] + '.' + m[3];
  if (!desc) fail('缺少 --desc（写进 README 版本表的说明）');

  if (git(['status', '--porcelain'])) fail('工作区不干净，请先提交或暂存现有改动');

  const tags = git(['tag', '-l', 'v*']).split('\n').filter((x) => /^v\d+\.\d+\.\d+$/.test(x));
  const max = tags.reduce((a, t) => (cmp(t.slice(1), a.slice(1)) > 0 ? t : a), tags[0] || 'v0.0.0');
  if (cmp(ver, max.slice(1)) <= 0) fail(`新版本 ${ver} 不高于当前最高 tag ${max}`);

  const web = readFileSync(WEB, 'utf8');
  if (!web.includes("const APP_VERSION='")) fail('web/index.html 里找不到 APP_VERSION 常量');
  const webNew = web.replace(/const APP_VERSION='[^']*'/, `const APP_VERSION='${ver}'`);

  const readme = readFileSync(README, 'utf8');
  if (!readme.includes('当前版本 **v')) fail('README.md 里找不到「当前版本 **vX.Y.Z**」');
  let readmeNew = readme.replace(/当前版本 \*\*v\d+\.\d+\.\d+\*\*/, `当前版本 **${tag}**`);
  // 版本表锚点必须带表头：README 前面还有其他 |---|---| 表格（如「情况/处理」），
  // 只匹配分隔线会把版本行插错表。用完整表头定位。
  const anchor = '| 版本 | 主要内容 |\n|---|---|\n';
  if (!readmeNew.includes(anchor)) fail('README.md 里找不到版本表表头（| 版本 | 主要内容 |）');
  readmeNew = readmeNew.replace(anchor, anchor + `| ${tag} | ${desc} |\n`);

  const changed = webNew !== web || readmeNew !== readme;
  if (!changed) fail('没有实际改动，检查 APP_VERSION / README 是否已是 ' + tag);

  if (has('--dry-run')) {
    console.log(`[dry-run] ${tag} → APP_VERSION=${ver}，README 版本表新增一行`);
    console.log('  ' + webNew.split('\n').find((l) => l.includes('APP_VERSION=' )));
    console.log('  | ' + tag + ' | ' + desc + ' |');
    return;
  }

  writeFileSync(WEB, webNew, 'utf8');
  writeFileSync(README, readmeNew, 'utf8');
  git(['add', 'web/index.html', 'README.md']);
  git(['commit', '-m', `Release ${tag}`]);
  const head = git(['rev-parse', '--short', 'HEAD']);
  console.log(`✓ ${tag} 版本号已写入（APP_VERSION=${ver}，README 版本表 +1 行）`);
  console.log(`✓ 已提交 ${head}  Release ${tag}`);
  console.log(`下一步：node tools/push_via_api.mjs --tag ${tag}`);
}

main();
