import React from 'react';

const CLASS: Record<string, string> = {
  BRD: 'doc',
  'User manual': 'doc',
  Screenshot: 'ui',
  'DB schema': 'db',
  'Use case': 'uc'
};

/** Where a test case comes from: one chip per input (BRD, User manual, Screenshot, DB schema, Use case). */
export const SourceChips: React.FC<{ sources?: string[] }> = ({ sources }) => {
  if (!sources || sources.length === 0) return null;
  return (
    <span className="src-chips" aria-label={`Source: ${sources.join(', ')}`}>
      {sources.map((s) => (
        <span key={s} className={`src-chip ${CLASS[s] ?? 'doc'}`}>
          {s}
        </span>
      ))}
    </span>
  );
};
