import type { GenerateResult } from './types';

/** One plain-language line describing what a generation run did. */
export function describeGeneration(r: GenerateResult): string {
  const s = r.summary;
  if (s?.mode === 'incremental') {
    if (s.newCases.count === 0 && s.retired.length === 0 && s.review.length === 0) {
      return `Nothing new to test. All ${s.unchangedCases} existing test cases still apply.`;
    }
    const parts = [`${s.newCases.count} new test case${s.newCases.count === 1 ? '' : 's'}`];
    if (s.retired.length) parts.push(`${s.retired.length} retired`);
    if (s.review.length) parts.push(`${s.review.length} to review`);
    parts.push(`${s.unchangedCases} unchanged`);
    return `Compared with v${s.comparedWithVersion}: ${parts.join(', ')}.`;
  }
  return `${r.testCasesGenerated} test cases generated from ${r.requirementsCreated} requirements.`;
}

/** Generation errors from the AI provider are labelled so it is clear the model failed, not the app. */
export function generationError(err: unknown): string {
  const msg = err instanceof Error ? err.message : 'Something went wrong';
  const code = (err as { code?: string } | null)?.code ?? '';
  return code.startsWith('LLM_') || /rate limit|provider|model/i.test(msg) ? `LLM failed: ${msg}` : msg;
}
