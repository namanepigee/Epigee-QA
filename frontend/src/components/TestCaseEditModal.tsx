import React, { useState, useEffect } from 'react';
import { X, Plus, Trash2, AlertTriangle, Save } from 'lucide-react';
import { TestCaseData, TestStepData } from '../types';

interface TestCaseEditModalProps {
  testCase: TestCaseData | null;
  onClose: () => void;
  onSave: (id: string, payload: Partial<TestCaseData> & { changeSummary: string }) => Promise<void>;
  saving: boolean;
}

export const TestCaseEditModal: React.FC<TestCaseEditModalProps> = ({
  testCase,
  onClose,
  onSave,
  saving
}) => {
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [priority, setPriority] = useState('P1');
  const [type, setType] = useState('E2E');
  const [expectedResult, setExpectedResult] = useState('');
  const [actualResult, setActualResult] = useState('');
  const [statusReasoning, setStatusReasoning] = useState('');
  const [changeSummary, setChangeSummary] = useState('');
  const [steps, setSteps] = useState<TestStepData[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (testCase) {
      setTitle(testCase.title);
      setDescription(testCase.description || '');
      setPriority(testCase.priority);
      setType(testCase.type);
      setExpectedResult(testCase.expectedResult || '');
      setActualResult(testCase.actualResult || 'Pending execution');
      setStatusReasoning(testCase.statusReasoning || 'Ready for test execution baseline');
      setChangeSummary('');
      setSteps(
        testCase.steps.map((s, idx) => ({
          stepNumber: idx + 1,
          action: s.action,
          description: s.description || '',
          requiresDiscovery: s.requiresDiscovery !== false,
          expectedResult: s.expectedResult,
          timeoutMs: s.timeoutMs || 10000,
          locator: s.locator || null
        }))
      );
    }
  }, [testCase]);

  // Close on Escape key press
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  if (!testCase) return null;

  const handleAddStep = () => {
    setSteps((prev) => [
      ...prev,
      {
        stepNumber: prev.length + 1,
        action: 'click',
        description: '',
        requiresDiscovery: true,
        expectedResult: 'Expected outcome achieved',
        timeoutMs: 10000,
        locator: { strategy: 'unresolved_discovery', value: 'target_element' }
      }
    ]);
  };

  const handleRemoveStep = (index: number) => {
    if (steps.length <= 1) {
      setError('A test case must retain at least 1 step.');
      return;
    }
    setSteps((prev) =>
      prev
        .filter((_, idx) => idx !== index)
        .map((s, idx) => ({ ...s, stepNumber: idx + 1 }))
    );
  };

  const handleStepChange = (index: number, field: keyof TestStepData, value: unknown) => {
    setSteps((prev) =>
      prev.map((s, idx) => (idx === index ? { ...s, [field]: value } : s))
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Title is required.');
      return;
    }
    if (steps.length === 0) {
      setError('Test case must contain at least 1 step.');
      return;
    }
    if (!changeSummary.trim()) {
      setError('Please provide a reason / summary for this revision.');
      return;
    }

    try {
      await onSave(testCase.id, {
        title: title.trim(),
        description: description.trim() || undefined,
        priority,
        type,
        expectedResult: expectedResult.trim(),
        actualResult: actualResult.trim(),
        statusReasoning: statusReasoning.trim(),
        steps,
        changeSummary: changeSummary.trim()
      });
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Failed to save edits');
    }
  };

  return (
    <div
      className="modal-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
    >
      <div className="modal-container" style={{ maxWidth: '840px' }}>
        {/* Header */}
        <div className="modal-header">
          <div>
            <h3 style={{ fontSize: '1.2rem', fontWeight: 800, margin: 0, color: 'var(--text-main)' }}>
              Edit Test Case: {testCase.stableCode}
            </h3>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: '0.2rem 0 0' }}>
              Saving edits will increment version to <strong>v{testCase.currentVersion + 1}</strong> and archive previous version in history.
            </p>
          </div>
          <button type="button" onClick={onClose} className="btn-secondary" style={{ padding: '0.35rem', borderRadius: '6px' }}>
            <X size={16} />
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', flex: 1, overflow: 'hidden' }}>
          <div className="modal-body">
            {error && (
              <div
                style={{
                  marginBottom: '1.25rem',
                  backgroundColor: 'var(--status-deprecated-bg)',
                  color: 'var(--status-deprecated-text)',
                  padding: '0.65rem 0.9rem',
                  borderRadius: 'var(--radius-sm)',
                  fontSize: '0.825rem',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '0.5rem',
                  border: '1px solid var(--status-deprecated-border)'
                }}
              >
                <AlertTriangle size={16} />
                <span>{error}</span>
              </div>
            )}

            {/* Title & Priority Grid */}
            <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr 1fr', gap: '1rem', marginBottom: '1.25rem' }}>
              <div>
                <label className="input-label">Test Case Title *</label>
                <input
                  type="text"
                  className="text-input"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  required
                />
              </div>

              <div>
                <label className="input-label">Priority</label>
                <select
                  className="select-input"
                  value={priority}
                  onChange={(e) => setPriority(e.target.value)}
                >
                  <option value="P0">P0 - Blocker</option>
                  <option value="P1">P1 - Critical</option>
                  <option value="P2">P2 - Major</option>
                  <option value="P3">P3 - Minor</option>
                </select>
              </div>

              <div>
                <label className="input-label">Execution Type</label>
                <select
                  className="select-input"
                  value={type}
                  onChange={(e) => setType(e.target.value)}
                >
                  <option value="E2E">E2E</option>
                  <option value="INTEGRATION">Integration</option>
                  <option value="API">API</option>
                  <option value="UNIT">Unit</option>
                  <option value="UI">UI</option>
                </select>
              </div>
            </div>

            {/* Description */}
            <div style={{ marginBottom: '1.25rem' }}>
              <label className="input-label">Description / Pre conditions Summary</label>
              <textarea
                className="textarea-input"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Detailed validation intent..."
              />
            </div>

            {/* QA Execution Columns: Expected Result, Actual Result, Status Reasoning */}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem', marginBottom: '1.25rem' }}>
              <div>
                <label className="input-label" style={{ color: 'var(--status-approved-text)', fontWeight: 700 }}>
                  Expected Result (Standard QA) *
                </label>
                <textarea
                  className="textarea-input"
                  rows={2}
                  value={expectedResult}
                  onChange={(e) => setExpectedResult(e.target.value)}
                  placeholder="Expected system behavior upon step completion..."
                  style={{ borderColor: 'var(--status-approved-border)' }}
                />
              </div>

              <div>
                <label className="input-label" style={{ color: 'var(--brand-600)', fontWeight: 700 }}>
                  Actual Result (Execution Outcome)
                </label>
                <textarea
                  className="textarea-input"
                  rows={2}
                  value={actualResult}
                  onChange={(e) => setActualResult(e.target.value)}
                  placeholder="e.g. Pending execution, or pass/fail observations..."
                  style={{ borderColor: 'var(--brand-200)' }}
                />
              </div>
            </div>

            <div style={{ marginBottom: '1.25rem' }}>
              <label className="input-label" style={{ color: 'var(--status-reviewed-text)', fontWeight: 700 }}>
                Status Reasoning (if fail or hold)
              </label>
              <input
                type="text"
                className="text-input"
                value={statusReasoning}
                onChange={(e) => setStatusReasoning(e.target.value)}
                placeholder="e.g. Ready for baseline execution / Blocked on UI element / Bug #104"
                style={{ borderColor: 'var(--status-reviewed-border)' }}
              />
            </div>

            {/* Ordered Steps Editor */}
            <div style={{ marginBottom: '1.5rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
                <label className="input-label" style={{ margin: 0 }}>
                  Test Execution Steps ({steps.length})
                </label>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={handleAddStep}
                  style={{ fontSize: '0.75rem', padding: '0.3rem 0.65rem' }}
                >
                  <Plus size={13} /> Add Step
                </button>
              </div>

              <div style={{ display: 'grid', gap: '0.75rem' }}>
                {steps.map((st, idx) => (
                  <div
                    key={idx}
                    style={{
                      background: 'var(--bg-subtle)',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: 'var(--radius-md)',
                      padding: '0.85rem 1rem'
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
                      <span style={{ fontWeight: 700, fontSize: '0.8rem', color: 'var(--brand-700)' }}>
                        Step #{st.stepNumber}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleRemoveStep(idx)}
                        style={{ background: 'none', border: 'none', color: 'var(--status-deprecated-text)', cursor: 'pointer', padding: '0.2rem' }}
                        title="Delete step"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>

                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem', marginBottom: '0.5rem' }}>
                      <div>
                        <input
                          type="text"
                          className="text-input"
                          placeholder="Action (e.g. click, enterText, navigate)..."
                          value={st.action}
                          onChange={(e) => handleStepChange(idx, 'action', e.target.value)}
                          required
                        />
                      </div>
                      <div>
                        <input
                          type="text"
                          className="text-input"
                          placeholder="Expected Result..."
                          value={st.expectedResult}
                          onChange={(e) => handleStepChange(idx, 'expectedResult', e.target.value)}
                          required
                        />
                      </div>
                    </div>

                    <input
                      type="text"
                      className="text-input"
                      placeholder="Step details or instructions..."
                      value={st.description || ''}
                      onChange={(e) => handleStepChange(idx, 'description', e.target.value)}
                    />
                  </div>
                ))}
              </div>
            </div>

            {/* Mandatory Change Summary */}
            <div style={{ background: 'var(--bg-subtle)', padding: '1rem', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-subtle)' }}>
              <label className="input-label" style={{ color: 'var(--brand-700)' }}>
                Reason for Revision / Change Summary *
              </label>
              <input
                type="text"
                className="text-input"
                placeholder="e.g. Added validation boundary step per QA Lead feedback"
                value={changeSummary}
                onChange={(e) => setChangeSummary(e.target.value)}
                required
              />
              <span style={{ fontSize: '0.725rem', color: 'var(--text-muted)', marginTop: '0.25rem', display: 'block' }}>
                Mandatory for version traceability and audit governance.
              </span>
            </div>
          </div>

          {/* Modal Footer */}
          <div className="modal-footer">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={saving}>
              <Save size={15} />
              {saving ? 'Saving Revision...' : 'Save New Revision'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
