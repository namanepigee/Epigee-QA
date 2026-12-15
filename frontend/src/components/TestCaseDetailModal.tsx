import React, { useState, useEffect } from 'react';
import { SourceChips } from './SourceChips';
import {
  X,
  CheckCircle2,
  ShieldCheck,
  Sparkles
} from 'lucide-react';
import { TestCaseData } from '../types';

interface TestCaseDetailModalProps {
  testCase: TestCaseData | null;
  onClose: () => void;
  onApprove: (id: string) => Promise<void>;
  onMarkReviewed: (id: string) => Promise<void>;
  onDeprecate: (id: string) => Promise<void>;
  onRegenerate: (id: string) => Promise<void>;
  onOpenEdit: (tc: TestCaseData) => void;
  actionLoading: boolean;
}

export const TestCaseDetailModal: React.FC<TestCaseDetailModalProps> = ({
  testCase,
  onClose,
  onApprove,
  onMarkReviewed,
  onDeprecate,
  onRegenerate,
  onOpenEdit,
  actionLoading
}) => {
  const [activeTab, setActiveTab] = useState<'steps' | 'data' | 'preconditions' | 'requirements' | 'history'>('steps');

  // Close on Escape key press
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  if (!testCase) return null;

  const isApproved = testCase.status === 'APPROVED';
  const isReviewed = testCase.status === 'REVIEWED';

  const steps = testCase.steps || [];
  const testData = testCase.testData || [];
  const versions = testCase.versions || [];
  const reqMappings = testCase.requirementMappings || [];

  return (
    <div
      className="modal-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-testcase-title"
    >
      <div className="modal-container" style={{ maxWidth: '860px' }}>
        {/* Modal Header */}
        <div className="modal-header">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.35rem' }}>
              <span className="code-pill" style={{ color: 'var(--brand-700)', fontWeight: 800, fontSize: '0.9rem' }}>
                {testCase.stableCode}
              </span>
              <span className="code-pill" style={{ color: 'var(--text-secondary)' }}>
                {testCase.tags?.[1] || testCase.type || 'E2E'}
              </span>
              <span className={`badge-priority ${testCase.priority}`}>
                {testCase.priority}
              </span>
              <span className={`badge-status ${testCase.status}`}>
                {testCase.status}
              </span>
              <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>v{testCase.currentVersion}</span>
              <SourceChips sources={testCase.sources} />
            </div>

            <h3 id="modal-testcase-title" style={{ fontSize: '1.25rem', fontWeight: 800, margin: 0, color: 'var(--text-main)' }}>
              {testCase.title}
            </h3>
            {testCase.description && (
              <p style={{ fontSize: '0.825rem', color: 'var(--text-muted)', margin: '0.25rem 0 0' }}>
                {testCase.description}
              </p>
            )}
          </div>

          <button
            type="button"
            onClick={onClose}
            className="btn-secondary"
            style={{ padding: '0.35rem', borderRadius: '6px' }}
            title="Close dialog (Esc)"
            aria-label="Close modal"
          >
            <X size={16} />
          </button>
        </div>

        {/* Review Workflow Action Bar */}
        <div
          style={{
            padding: '0.75rem 1.75rem',
            background: 'var(--bg-subtle)',
            borderBottom: '1px solid var(--border-subtle)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '0.75rem'
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
            <ShieldCheck size={16} color="var(--brand-600)" />
            <span><strong>Review State:</strong></span>
            {isApproved && <span style={{ color: 'var(--status-approved-text)', fontWeight: 600 }}>Approved baseline locked. Changes require a new version.</span>}
            {isReviewed && <span style={{ color: 'var(--status-reviewed-text)', fontWeight: 600 }}>Peer reviewed. Ready for QA Lead sign-off.</span>}
            {!isApproved && !isReviewed && <span style={{ color: 'var(--brand-700)', fontWeight: 600 }}>AI draft proposal. Awaiting QA review.</span>}
          </div>

          <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => onOpenEdit(testCase)}
              disabled={actionLoading}
              style={{ fontSize: '0.75rem', padding: '0.35rem 0.75rem' }}
            >
              Edit
            </button>

            {!isReviewed && !isApproved && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => onMarkReviewed(testCase.id)}
                disabled={actionLoading}
                style={{ fontSize: '0.75rem', padding: '0.35rem 0.75rem', borderColor: 'var(--status-reviewed-border)', color: 'var(--status-reviewed-text)', backgroundColor: 'var(--status-reviewed-bg)' }}
              >
                Mark Reviewed
              </button>
            )}

            {!isApproved && (
              <button
                type="button"
                className="btn-primary"
                onClick={() => onApprove(testCase.id)}
                disabled={actionLoading}
                style={{ fontSize: '0.75rem', padding: '0.35rem 0.85rem', backgroundColor: 'var(--status-approved-text)', borderColor: 'var(--status-approved-text)' }}
              >
                <CheckCircle2 size={13} />
                Approve Baseline
              </button>
            )}

            <button
              type="button"
              className="btn-secondary"
              onClick={() => onRegenerate(testCase.id)}
              disabled={actionLoading}
              style={{ fontSize: '0.75rem', padding: '0.35rem 0.75rem', color: 'var(--ld-purple)' }}
              title={isApproved ? 'Generates candidate draft without overwriting approved baseline' : 'Re-synthesizes steps'}
            >
              <Sparkles size={13} />
              Re-generate AI
            </button>

            {testCase.status !== 'DEPRECATED' && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => onDeprecate(testCase.id)}
                disabled={actionLoading}
                style={{ fontSize: '0.75rem', padding: '0.35rem 0.65rem', color: 'var(--status-deprecated-text)', borderColor: 'var(--status-deprecated-border)' }}
              >
                Deprecate
              </button>
            )}
          </div>
        </div>

        {/* Standard QA Execution Bar (7-Column Format) */}
        <div style={{ padding: '0.85rem 1.75rem', background: 'var(--bg-subtle)', borderBottom: '1px solid var(--border-subtle)', display: 'grid', gridTemplateColumns: '1.2fr 1.2fr 1fr', gap: '0.85rem' }}>
          <div style={{ background: 'var(--status-approved-bg)', border: '1px solid var(--status-approved-border)', borderRadius: '6px', padding: '0.55rem 0.75rem' }}>
            <div style={{ fontSize: '0.7rem', fontWeight: 800, color: 'var(--status-approved-text)', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: '0.2rem' }}>
              Expected Result
            </div>
            <div style={{ fontSize: '0.8rem', color: 'var(--status-approved-text)', lineHeight: 1.35 }}>
              {testCase.expectedResult || (steps.length > 0 ? steps[steps.length - 1].expectedResult : 'Verified per specification')}
            </div>
          </div>

          <div style={{ background: 'var(--brand-50)', border: '1px solid var(--brand-200)', borderRadius: '6px', padding: '0.55rem 0.75rem' }}>
            <div style={{ fontSize: '0.7rem', fontWeight: 800, color: 'var(--brand-700)', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: '0.2rem' }}>
              Actual Result
            </div>
            <div style={{ fontSize: '0.8rem', color: 'var(--brand-700)', lineHeight: 1.35 }}>
              {testCase.actualResult || 'Pending execution'}
            </div>
          </div>

          <div style={{ background: 'var(--status-reviewed-bg)', border: '1px solid var(--status-reviewed-border)', borderRadius: '6px', padding: '0.55rem 0.75rem' }}>
            <div style={{ fontSize: '0.7rem', fontWeight: 800, color: 'var(--status-reviewed-text)', textTransform: 'uppercase', letterSpacing: '0.04em', marginBottom: '0.2rem' }}>
              Status Reasoning (if fail/hold)
            </div>
            <div style={{ fontSize: '0.8rem', color: 'var(--status-reviewed-text)', lineHeight: 1.35 }}>
              {testCase.statusReasoning || 'Ready for baseline execution'}
            </div>
          </div>
        </div>

        {/* Modal Navigation Tabs */}
        <div style={{ padding: '0.5rem 1.75rem 0', display: 'flex', gap: '0.35rem', borderBottom: '1px solid var(--border-subtle)', background: 'var(--bg-surface)', flexWrap: 'wrap' }}>
          <button
            type="button"
            className={`tab-btn ${activeTab === 'steps' ? 'active' : ''}`}
            onClick={() => setActiveTab('steps')}
          >
            Ordered Steps ({steps.length})
          </button>
          <button
            type="button"
            className={`tab-btn ${activeTab === 'data' ? 'active' : ''}`}
            onClick={() => setActiveTab('data')}
          >
            Test Data ({testData.length})
          </button>
          <button
            type="button"
            className={`tab-btn ${activeTab === 'preconditions' ? 'active' : ''}`}
            onClick={() => setActiveTab('preconditions')}
          >
            Conditions & Readiness
          </button>
          <button
            type="button"
            className={`tab-btn ${activeTab === 'requirements' ? 'active' : ''}`}
            onClick={() => setActiveTab('requirements')}
          >
            BRD Traceability ({reqMappings.length})
          </button>
          <button
            type="button"
            className={`tab-btn ${activeTab === 'history' ? 'active' : ''}`}
            onClick={() => setActiveTab('history')}
          >
            Revisions ({versions.length})
          </button>
        </div>

        {/* Modal Body */}
        <div className="modal-body">
          {/* Tab 1: Ordered Steps */}
          {activeTab === 'steps' && (
            <div style={{ display: 'grid', gap: '0.75rem' }}>
              {steps.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', padding: '2rem', textAlign: 'center' }}>
                  No discrete test steps defined. Click &ldquo;Edit&rdquo; to add step instructions.
                </div>
              ) : (
                steps.map((st) => (
                  <div
                    key={st.stepNumber}
                    style={{
                      background: 'var(--bg-subtle)',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: 'var(--radius-md)',
                      padding: '0.85rem 1rem'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.35rem' }}>
                      <span style={{ fontWeight: 700, fontSize: '0.85rem', color: 'var(--brand-700)' }}>
                        Step {st.stepNumber}: {st.action}
                      </span>
                      {st.timeoutMs && (
                        <span style={{ fontSize: '0.7rem', color: 'var(--text-dim)' }}>
                          {st.timeoutMs}ms
                        </span>
                      )}
                    </div>
                    {st.description && (
                      <p style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: '0.4rem' }}>
                        {st.description}
                      </p>
                    )}
                    <div style={{ fontSize: '0.8rem', color: 'var(--status-approved-text)', background: 'var(--status-approved-bg)', padding: '0.35rem 0.65rem', borderRadius: '4px', border: '1px solid var(--status-approved-border)' }}>
                      <strong>Expected Result:</strong> {st.expectedResult}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* Tab 2: Test Data */}
          {activeTab === 'data' && (
            <div style={{ display: 'grid', gap: '0.6rem' }}>
              {testData.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', padding: '2rem', textAlign: 'center' }}>
                  No parameterized test datasets configured.
                </div>
              ) : (
                testData.map((td, idx) => (
                  <div
                    key={idx}
                    style={{
                      background: 'var(--bg-subtle)',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: 'var(--radius-md)',
                      padding: '0.75rem 1rem',
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center'
                    }}
                  >
                    <div>
                      <strong style={{ color: 'var(--text-main)', fontSize: '0.85rem' }}>{td.key}</strong>
                      {td.description && (
                        <span style={{ color: 'var(--text-dim)', fontSize: '0.75rem', marginLeft: '0.5rem' }}>
                          ({td.description})
                        </span>
                      )}
                    </div>
                    <div>
                      <code className="code-pill">{td.value}</code>
                      {td.isMasked && (
                        <span style={{ fontSize: '0.65rem', color: 'var(--text-muted)', marginLeft: '0.4rem' }}>
                          Masked
                        </span>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* Tab 3: Preconditions */}
          {activeTab === 'preconditions' && (
            <div style={{ display: 'grid', gap: '1rem' }}>
              <div>
                <h4 style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--text-secondary)', marginBottom: '0.4rem' }}>
                  Preconditions
                </h4>
                {testCase.preConditions && testCase.preConditions.length > 0 ? (
                  <ul style={{ paddingLeft: '1.25rem', fontSize: '0.825rem', color: 'var(--text-secondary)' }}>
                    {testCase.preConditions.map((pc, idx) => (
                      <li key={idx} style={{ marginBottom: '0.2rem' }}>{pc}</li>
                    ))}
                  </ul>
                ) : (
                  <p style={{ fontSize: '0.8rem', color: 'var(--text-dim)' }}>None defined</p>
                )}
              </div>

              <div>
                <h4 style={{ fontSize: '0.85rem', fontWeight: 700, color: 'var(--text-secondary)', marginBottom: '0.4rem' }}>
                  Postconditions
                </h4>
                {testCase.postConditions && testCase.postConditions.length > 0 ? (
                  <ul style={{ paddingLeft: '1.25rem', fontSize: '0.825rem', color: 'var(--text-secondary)' }}>
                    {testCase.postConditions.map((pc, idx) => (
                      <li key={idx} style={{ marginBottom: '0.2rem' }}>{pc}</li>
                    ))}
                  </ul>
                ) : (
                  <p style={{ fontSize: '0.8rem', color: 'var(--text-dim)' }}>None defined</p>
                )}
              </div>
            </div>
          )}

          {/* Tab 4: BRD Requirements Traceability */}
          {activeTab === 'requirements' && (
            <div style={{ display: 'grid', gap: '0.75rem' }}>
              {reqMappings.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', padding: '2rem', textAlign: 'center' }}>
                  No requirement mappings linked to this test case.
                </div>
              ) : (
                reqMappings.map((m, idx) => {
                  const req = m.requirement;
                  return (
                    <div
                      key={idx}
                      style={{
                        background: 'var(--bg-subtle)',
                        border: '1px solid var(--border-subtle)',
                        borderRadius: 'var(--radius-md)',
                        padding: '0.9rem 1.1rem'
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.3rem' }}>
                        <span className="code-pill" style={{ color: 'var(--brand-700)', fontWeight: 800 }}>
                          {req.requirementCode}
                        </span>
                        <span className="badge-priority P1">
                          {req.priority || 'NORMAL'}
                        </span>
                      </div>
                      <p style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-main)', marginBottom: '0.35rem' }}>
                        {req.summary}
                      </p>
                      {req.sourceSection && (
                        <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                          <strong>Source Section:</strong> {req.sourceSection}
                          {req.sourcePage ? ` (Page ${req.sourcePage})` : ''}
                        </div>
                      )}
                      {req.acceptanceCriteria && req.acceptanceCriteria.length > 0 && (
                        <div style={{ marginTop: '0.4rem', fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                          <strong>Acceptance Criteria:</strong>
                          <ul style={{ paddingLeft: '1.25rem', marginTop: '0.2rem' }}>
                            {req.acceptanceCriteria.map((c, cIdx) => (
                              <li key={cIdx}>{c}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}

          {/* Tab 5: Version History */}
          {activeTab === 'history' && (
            <div style={{ display: 'grid', gap: '0.65rem' }}>
              {versions.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', padding: '2rem', textAlign: 'center' }}>
                  No previous revision history recorded.
                </div>
              ) : (
                versions.map((ver) => (
                  <div
                    key={ver.id}
                    style={{
                      background: 'var(--bg-subtle)',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: 'var(--radius-md)',
                      padding: '0.85rem 1rem'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.25rem' }}>
                      <span style={{ fontWeight: 700, fontSize: '0.85rem', color: 'var(--text-main)' }}>
                        Version {ver.versionNumber} {ver.isApproved && '★ Approved Baseline'}
                      </span>
                      <span style={{ fontSize: '0.7rem', color: 'var(--text-dim)' }}>
                        {new Date(ver.createdAt).toLocaleString()}
                      </span>
                    </div>
                    <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', margin: 0 }}>
                      {ver.changeSummary || 'Baseline revision captured.'}
                    </p>
                  </div>
                ))
              )}
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="modal-footer">
          <button type="button" className="btn-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
