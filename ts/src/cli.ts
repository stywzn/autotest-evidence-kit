/**
 * 命令行：只做运行前检查，不打开浏览器（相当于 pytest --collect-only）。转化完一批先跑这个。
 *
 *   npx tsx src/cli.ts --specs ../demo/specs --tests demo --suite ../demo/suites/regression.yaml
 *
 * 有问题：逐条列出，退出码 1。没问题：列出套件里还没转化完的用例，退出码 0。
 */
import { checkAll } from './lint';

function arg(name: string): string | undefined {
  const i = process.argv.indexOf(`--${name}`);
  return i > 0 ? process.argv[i + 1] : undefined;
}

const specsDir = arg('specs') ?? 'specs';
const testDir = arg('tests') ?? 'tests';
const suiteFile = arg('suite');
const result = checkAll({ specsDir, testDir, suiteFile });
if (result.problems.length) {
  console.log(`用例不符合框架约定（${result.problems.length} 条）：\n  ` + result.problems.join('\n  '));
  process.exit(1);
}
console.log('运行前检查通过：原文全部覆盖，监测点和代码一一对应，没有绕过 ev 的写法。');
if (result.pending.length)
  console.log(`未转化 ${result.pending.length} 条：\n  ` + result.pending.map(p => `${p.id}  ${p.stage}`).join('\n  '));
