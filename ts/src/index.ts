/** evidence-kit 的 TypeScript 版：给 @playwright/test 用。 */
export { Evidence, GOOD_HIGHLIGHTS, fileName, type EvidenceRecord, type Want } from './evidence';
export { test, addVersions, type EvidenceOptions } from './fixtures';
export { checkAll, assertClean, scanFile, RuleError, type CheckResult } from './lint';
export { checkProjects } from './setup';
export { stripAnsi } from './util';
export { caseIdOf, loadSpecs, loadSuite, numbered, specsAt, suiteGrep, type CaseSpec, type Checkpoint, type Specs } from './spec';
