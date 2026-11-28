/** 不依赖 @playwright/test 的小工具，reporter（主进程）也能放心引用。 */
export const EV_ATTACHMENT = 'evidence-kit';
export const VERSIONS_ATTACHMENT = 'evidence-kit-versions';

export const stripAnsi = (s: string) => s.replace(/\u001b\[[0-9;]*m/g, '');
