import React, { useState } from 'react';
import {
  Sparkles,
  ArrowRight,
  CheckCircle2,
  Code2,
  Copy,
  UploadCloud,
  Cpu,
  Sliders,
  ShieldCheck,
  ChevronRight,
  FileCheck,
  FolderPlus,
  Play
} from 'lucide-react';
import { HealthData } from '../types';
import { ThemeToggle } from './ThemeToggle';
import './landing.css';

interface LandingPageProps {
  onStart: () => void;
  health: HealthData | null;
  loadingHealth: boolean;
  onRefreshHealth: () => void;
}

export const LandingPage: React.FC<LandingPageProps> = ({
  onStart,
  health,
  loadingHealth,
  onRefreshHealth
}) => {
  const [activeTab, setActiveTab] = useState<'visual' | 'json'>('visual');
  const [copied, setCopied] = useState<boolean>(false);

  const sampleTestCase = {
    id: "tc-bank-001",
    stableCode: "TC-CORE-001",
    title: "Verify biometric authentication for cross-border fund transfer",
    description: "Validates multi-factor step-up prompt when transfer amount exceeds limit",
    priority: "P1",
    type: "E2E",
    category: "FUNCTIONAL",
    status: "DRAFT",
    tags: ["security", "payments", "mfa"],
    steps: [
      {
        stepNumber: 1,
        action: "Navigate to international fund transfer screen",
        expectedResult: "Transfer form is displayed with currency options",
        timeoutMs: 5000
      },
      {
        stepNumber: 2,
        action: "Enter recipient IBAN and transfer amount of $12,500 USD",
        expectedResult: "Transfer preview displays step-up security alert",
        timeoutMs: 5000
      },
      {
        stepNumber: 3,
        action: "Submit transfer request to trigger verification challenge",
        expectedResult: "Biometric MFA modal challenge is invoked successfully",
        timeoutMs: 5000
      }
    ],
    preConditions: ["User has active authenticated session with KYC Tier 2"],
    postConditions: ["Security audit log event is recorded in compliance ledger"]
  };

  const handleCopySampleJson = () => {
    navigator.clipboard.writeText(JSON.stringify(sampleTestCase, null, 2));
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="landing-page-wrapper">
      {/* Top Marketing Navigation Header */}
      <header className="landing-header">
        <div className="landing-container landing-header-inner">
          <div className="landing-brand">
            <div className="landing-logo-icon">
              <Sparkles size={20} />
            </div>
            <div className="landing-brand-text">
              <span className="landing-brand-name">Piggy QA</span>
              <span className="landing-brand-badge">Epigee QA</span>
            </div>
            <span className="landing-brand-sub">AI-Powered Traceable Test Platform</span>
          </div>

          <div className="landing-nav-links">
            <button type="button" className="landing-nav-item" onClick={onStart}>
              Projects
            </button>
          </div>

          <div className="landing-header-actions">
            {/* Health Badge */}
            <div
              className={`health-pill ${health?.status === 'ok' ? 'online' : 'offline'}`}
              onClick={onRefreshHealth}
              title={health ? `API Online (${health.service} v${health.version})` : 'Connecting...'}
            >
              <span className="health-dot" />
              <span>{loadingHealth ? 'Checking...' : health?.status === 'ok' ? 'API Online' : 'API Offline'}</span>
            </div>

            <ThemeToggle />

            <button
              id="start-workspace-btn"
              type="button"
              className="btn btn-primary landing-cta-btn"
              onClick={onStart}
            >
              <span>Open workspace</span>
              <ArrowRight size={16} />
            </button>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="landing-hero-section">
        <div className="landing-container">
          <div className="landing-hero-content">
            <div className="landing-hero-badge">
              <Sparkles size={14} />
              <span>Next-Generation AI QA Engineering</span>
            </div>

            <h1 className="landing-hero-title">
              Turn Business Requirements into <br />
              <span className="gradient-text">Executable Test Cases</span> & <span className="gradient-text-alt">JSON Contracts</span>
            </h1>

            <p className="landing-hero-description">
              Upload your BRD in PDF, DOCX, or TXT. Epigee AI synthesizes structured, traceable test cases with customizable steps, acceptance criteria mapping, and complete automation-ready JSON export.
            </p>

            <div className="landing-hero-actions">
              <button
                type="button"
                className="btn btn-primary landing-hero-primary-btn"
                onClick={onStart}
              >
                <Play size={18} fill="currentColor" />
                <span>Start Creating Test Cases</span>
                <ArrowRight size={18} />
              </button>

              <button
                type="button"
                className="btn btn-secondary landing-hero-secondary-btn"
                onClick={() => {
                  const el = document.getElementById('interactive-preview');
                  el?.scrollIntoView({ behavior: 'smooth' });
                }}
              >
                <Code2 size={18} />
                <span>View Sample JSON Output</span>
              </button>
            </div>

          </div>

          {/* Interactive Hero Visual Showcase */}
          <div id="interactive-preview" className="landing-preview-card">
            <div className="preview-card-header">
              <div className="preview-header-left">
                <div className="preview-mac-dots">
                  <span className="dot red" />
                  <span className="dot yellow" />
                  <span className="dot green" />
                </div>
                <div className="preview-pipeline-steps">
                  <span className="pipeline-step-pill completed">
                    <FileCheck size={13} /> 1. Upload BRD
                  </span>
                  <ChevronRight size={13} className="separator" />
                  <span className="pipeline-step-pill completed">
                    <Cpu size={13} /> 2. AI Synthesis
                  </span>
                  <ChevronRight size={13} className="separator" />
                  <span className="pipeline-step-pill active">
                    <Code2 size={13} /> 3. Test Cases & JSON
                  </span>
                </div>
              </div>

              <div className="preview-tab-toggles">
                <button
                  type="button"
                  className={`preview-tab-btn ${activeTab === 'visual' ? 'active' : ''}`}
                  onClick={() => setActiveTab('visual')}
                >
                  <Sliders size={14} />
                  <span>Interactive Test View</span>
                </button>
                <button
                  type="button"
                  className={`preview-tab-btn ${activeTab === 'json' ? 'active' : ''}`}
                  onClick={() => setActiveTab('json')}
                >
                  <Code2 size={14} />
                  <span>Standard JSON Spec</span>
                </button>
              </div>
            </div>

            <div className="preview-card-body">
              {activeTab === 'visual' ? (
                <div className="preview-visual-display">
                  <div className="preview-tc-header">
                    <div className="preview-tc-meta">
                      <span className="badge badge-stable-code">TC-CORE-001</span>
                      <span className="badge badge-priority-p1">P1</span>
                      <span className="badge badge-status-draft">DRAFT</span>
                      <span className="badge badge-type-e2e">E2E</span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={onStart}
                    >
                      <Sliders size={14} />
                      <span>Try it with your BRD</span>
                    </button>
                  </div>

                  <h3 className="preview-tc-title">
                    Verify biometric authentication for cross-border fund transfer
                  </h3>
                  <p className="preview-tc-desc">
                    Validates multi-factor step-up prompt when transfer amount exceeds limit
                  </p>

                  <div className="preview-steps-table">
                    <div className="preview-step-row header">
                      <span className="step-num-col">Step</span>
                      <span className="step-action-col">Action</span>
                      <span className="step-result-col">Expected Result</span>
                    </div>
                    {sampleTestCase.steps.map((st) => (
                      <div key={st.stepNumber} className="preview-step-row">
                        <span className="step-num-col badge-step">{st.stepNumber}</span>
                        <span className="step-action-col">{st.action}</span>
                        <span className="step-result-col">{st.expectedResult}</span>
                      </div>
                    ))}
                  </div>

                  <div className="preview-tc-footer">
                    <div className="preview-tags">
                      {sampleTestCase.tags.map((t) => (
                        <span key={t} className="badge badge-tag">#{t}</span>
                      ))}
                    </div>
                    <div className="preview-footnote">
                      <CheckCircle2 size={14} className="text-success" />
                      <span>100% Traceable to BRD Section 4.2</span>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="preview-json-display">
                  <div className="json-toolbar">
                    <span className="json-format-label">TestContractV1 Schema (Standard JSON)</span>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={handleCopySampleJson}
                    >
                      {copied ? <CheckCircle2 size={14} className="text-success" /> : <Copy size={14} />}
                      <span>{copied ? 'Copied JSON!' : 'Copy JSON'}</span>
                    </button>
                  </div>
                  <pre className="json-code-block">
                    <code>{JSON.stringify(sampleTestCase, null, 2)}</code>
                  </pre>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Features Grid */}
      <section className="landing-features-section">
        <div className="landing-container">
          <div className="section-heading text-center">
            <span className="section-eyebrow">Everything You Need</span>
            <h2 className="section-title">Designed for Modern QA & Engineering Teams</h2>
            <p className="section-subtitle">
              Say goodbye to hours of manual test case writing. Transform unstructured business requirements into executable test suites.
            </p>
          </div>

          <div className="features-grid">
            <div className="feature-card">
              <div className="feature-icon-wrapper bg-blue-subtle">
                <UploadCloud size={24} className="text-brand" />
              </div>
              <h3 className="feature-title">Multi-Format Document Ingestion</h3>
              <p className="feature-description">
                Upload business requirements in PDF, Microsoft Word (.docx), or plain text (.txt). Automatically segments chapters, sections, and tables without data loss.
              </p>
              <div className="feature-bullet-list">
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>Magic byte header inspection & validation</span>
                </div>
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>Word count and page extraction metadata</span>
                </div>
              </div>
            </div>

            <div className="feature-card">
              <div className="feature-icon-wrapper bg-emerald-subtle">
                <Cpu size={24} className="text-emerald" />
              </div>
              <h3 className="feature-title">Deterministic AI Test Synthesis</h3>
              <p className="feature-description">
                Advanced AI algorithms extract happy paths, edge cases, security validations, and boundary tests directly from requirements criteria with zero hallucinations.
              </p>
              <div className="feature-bullet-list">
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>Automated P0 - P3 priority classification</span>
                </div>
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>Negative test case and boundary derivation</span>
                </div>
              </div>
            </div>

            <div className="feature-card">
              <div className="feature-icon-wrapper bg-amber-subtle">
                <Sliders size={24} className="text-amber" />
              </div>
              <h3 className="feature-title">Step-by-Step Customizability</h3>
              <p className="feature-description">
                Full control over every generated test case. Edit test titles, descriptions, prerequisites, actions, expected results, and execution timeouts with an intuitive step editor.
              </p>
              <div className="feature-bullet-list">
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>Dynamic step addition, reordering & deletion</span>
                </div>
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>Baseline approval & version history tracking</span>
                </div>
              </div>
            </div>

            <div className="feature-card">
              <div className="feature-icon-wrapper bg-purple-subtle">
                <Code2 size={24} className="text-purple" />
              </div>
              <h3 className="feature-title">Automation-Ready JSON Contracts</h3>
              <p className="feature-description">
                Export clean, strictly typed JSON contracts (TestContractV1) ready for direct ingestion by Playwright, Cypress, Selenium, or CI/CD pipelines.
              </p>
              <div className="feature-bullet-list">
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>1-click JSON clipboard copy and file download</span>
                </div>
                <div className="feature-bullet">
                  <CheckCircle2 size={15} />
                  <span>Strict schema validation against JSON specs</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* How It Works 3-Step Flow */}
      <section className="landing-steps-section">
        <div className="landing-container">
          <div className="section-heading text-center">
            <span className="section-eyebrow">Streamlined Workflow</span>
            <h2 className="section-title">How Piggy QA Works in 3 Simple Steps</h2>
          </div>

          <div className="steps-flow-grid">
            <div className="step-flow-card">
              <div className="step-flow-number">01</div>
              <div className="step-flow-icon">
                <FolderPlus size={24} />
              </div>
              <h3 className="step-flow-title">1. Create Project & Upload BRD</h3>
              <p className="step-flow-desc">
                Name your test project and upload your business requirements specification (.pdf, .docx, or .txt).
              </p>
            </div>

            <div className="step-flow-card">
              <div className="step-flow-number">02</div>
              <div className="step-flow-icon">
                <Cpu size={24} />
              </div>
              <h3 className="step-flow-title">2. One-Click AI Test Generation</h3>
              <p className="step-flow-desc">
                Click Generate to run the AI engine. Receive structured test cases categorized by functional, security, and edge-case criteria.
              </p>
            </div>

            <div className="step-flow-card">
              <div className="step-flow-number">03</div>
              <div className="step-flow-icon">
                <ShieldCheck size={24} />
              </div>
              <h3 className="step-flow-title">3. Customize & Export JSON</h3>
              <p className="step-flow-desc">
                Customize any steps or expectations, approve baselines, and view or download the complete JSON contract for automation.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Bottom CTA Banner */}
      <section className="landing-cta-banner-section">
        <div className="landing-container">
          <div className="landing-cta-banner">
            <div className="cta-banner-content">
              <h2>Ready to Transform Your QA Workflow?</h2>
              <p>
                Start uploading requirements and generating customizable, automated test cases in seconds.
              </p>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-lg landing-banner-btn"
              onClick={onStart}
            >
              <span>Get Started Now</span>
              <ArrowRight size={18} />
            </button>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="landing-footer">
        <div className="landing-container landing-footer-inner">
          <div className="footer-left">
            <span className="footer-brand">Piggy QA</span>
            <span className="footer-sub">by Epigee Enterprise Software</span>
          </div>
          <div className="footer-center">
            <span>Deterministic BRD Analysis &bull; Traceable AI Synthesizer &bull; JSON Contract Generator</span>
          </div>
          <div className="footer-right">
            <span>&copy; {new Date().getFullYear()} Epigee QA Platform. All rights reserved.</span>
          </div>
        </div>
      </footer>
    </div>
  );
};