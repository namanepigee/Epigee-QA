import React from 'react';
import { CheckCircle2, AlertTriangle, Info, X } from 'lucide-react';

export interface ToastMessage {
  id: string;
  type: 'success' | 'error' | 'info' | 'warning';
  message: string;
}

interface ToastProps {
  toasts: ToastMessage[];
  onDismiss: (id: string) => void;
}

export const Toast: React.FC<ToastProps> = ({ toasts, onDismiss }) => {
  if (toasts.length === 0) return null;

  return (
    <div className="toast-container" aria-live="polite">
      {toasts.map((toast) => {
        const isSuccess = toast.type === 'success';
        const isError = toast.type === 'error';
        const isWarning = toast.type === 'warning';

        return (
          <div
            key={toast.id}
            className={`toast ${toast.type}`}
            role="status"
          >
            {isSuccess && <CheckCircle2 size={18} color="var(--status-approved-text)" style={{ flexShrink: 0 }} />}
            {isError && <AlertTriangle size={18} color="var(--status-deprecated-text)" style={{ flexShrink: 0 }} />}
            {isWarning && <AlertTriangle size={18} color="var(--status-reviewed-text)" style={{ flexShrink: 0 }} />}
            {!isSuccess && !isError && !isWarning && <Info size={18} color="var(--brand-600)" style={{ flexShrink: 0 }} />}

            <div style={{ flex: 1, wordBreak: 'break-word', fontSize: '0.825rem' }}>{toast.message}</div>

            <button
              type="button"
              onClick={() => onDismiss(toast.id)}
              style={{
                background: 'transparent',
                border: 'none',
                color: 'var(--text-dim)',
                cursor: 'pointer',
                padding: '2px',
                display: 'flex',
                alignItems: 'center'
              }}
              title="Dismiss notification"
            >
              <X size={14} />
            </button>
          </div>
        );
      })}
    </div>
  );
};

export const ToastContainer = Toast;
