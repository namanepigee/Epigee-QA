import React, { useState, useEffect } from 'react';
import { X, Download, Copy, Check, ShieldCheck, AlertTriangle } from 'lucide-react';
import { api } from '../api';

interface ContractExportModalProps {
  projectId: string;
  projectName: string;
  featureId?: string;
  documentId?: string;
  onClose: () => void;
}

export const ContractExportModal: React.FC<ContractExportModalProps> = ({
  projectId,
  projectName,
  featureId,
  documentId,
  onClose
}) => {
  const [contractJson, setContractJson] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<boolean>(false);

  useEffect(() => {
    let active = true;
    const fetchContract = async () => {
      setLoading(true);
      setError(null);
      try {
        const data = await api.exportContract(projectId, { featureId, documentId });
        if (active) {
          setContractJson(JSON.stringify(data, null, 2));
        }
      } catch (err: unknown) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to export test contract');
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchContract();
    return () => {
      active = false;
    };
  }, [projectId, featureId, documentId]);

  // Handle ESC key press
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  const handleCopy = () => {
    if (!contractJson) return;
    navigator.clipboard.writeText(contractJson);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleDownload = () => {
    if (!contractJson) return;
    const filename = `epigee-contract-${projectName.toLowerCase().replace(/[^a-z0-9]/g, '-')}-v1.json`;
    const blob = new Blob([contractJson], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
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
      <div className="modal-container" style={{ maxWidth: '920px' }}>
        {/* Header */}
        <div className="modal-header">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginBottom: '0.25rem' }}>
              <ShieldCheck size={18} color="var(--status-approved-text)" />
              <h3 style={{ fontSize: '1.2rem', fontWeight: 800, margin: 0, color: 'var(--text-main)' }}>
                Validated Test Specification Contract
              </h3>
            </div>
            <p style={{ color: 'var(--text-muted)', fontSize: '0.8rem', margin: 0 }}>
              Immutable v1 JSON contract for project &ldquo;{projectName}&rdquo; ready for consumption by automated runners.
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="btn-secondary"
            style={{ padding: '0.35rem', borderRadius: '6px' }}
            title="Close dialog (Esc)"
          >
            <X size={16} />
          </button>
        </div>

        {/* Modal Body */}
        <div className="modal-body">
          {error && (
            <div
              style={{
                marginBottom: '1rem',
                backgroundColor: 'var(--status-deprecated-bg)',
                color: 'var(--status-deprecated-text)',
                padding: '0.75rem 1rem',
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

          {loading ? (
            <div style={{ padding: '3rem', textAlign: 'center', color: 'var(--text-dim)' }}>
              <div className="animate-spin" style={{ display: 'inline-block', marginBottom: '0.75rem' }}>
                ⏳
              </div>
              <p style={{ fontSize: '0.875rem' }}>Synthesizing validated contract specification...</p>
            </div>
          ) : (
            <div>
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginBottom: '0.6rem',
                  fontSize: '0.8rem'
                }}
              >
                <span className="badge-status APPROVED" style={{ fontSize: '0.7rem' }}>
                  ✓ Schema v1.0.0 Validated
                </span>
                <span style={{ color: 'var(--text-dim)', fontSize: '0.75rem' }}>
                  Conforms to <code>testcase.v1.json</code>
                </span>
              </div>

              <pre
                style={{
                  background: 'var(--bg-subtle)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 'var(--radius-md)',
                  padding: '1.25rem',
                  color: 'var(--text-main)',
                  fontFamily: 'var(--font-mono)',
                  fontSize: '0.8rem',
                  lineHeight: 1.5,
                  maxHeight: '440px',
                  overflowY: 'auto',
                  overflowX: 'auto',
                  whiteSpace: 'pre'
                }}
              >
                <code>{contractJson}</code>
              </pre>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="modal-footer" style={{ justifyContent: 'space-between' }}>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
            Target Executor: <code>Automation Engine (Python Playwright)</code>
          </div>

          <div style={{ display: 'flex', gap: '0.6rem' }}>
            <button
              type="button"
              className="btn-secondary"
              onClick={handleCopy}
              disabled={loading || !contractJson}
            >
              {copied ? <Check size={14} color="var(--status-approved-text)" /> : <Copy size={14} />}
              {copied ? 'Copied to Clipboard' : 'Copy JSON'}
            </button>

            <button
              type="button"
              className="btn-primary"
              onClick={handleDownload}
              disabled={loading || !contractJson}
            >
              <Download size={14} />
              Download .json Contract
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
