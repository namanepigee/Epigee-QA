/** @vitest-environment jsdom */
import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { TestCaseDetailModal } from '../src/components/TestCaseDetailModal';
import { TestCaseEditModal } from '../src/components/TestCaseEditModal';
import { ContractExportModal } from '../src/components/ContractExportModal';
import { api } from '../src/api';
import { TestCaseData } from '../src/types';

vi.mock('../src/api', () => ({
  api: {
    exportContract: vi.fn()
  }
}));

describe('Review Workflow and Contract Export Suites', () => {
  const mockTestCase: TestCaseData = {
    id: 'tc-auth-101',
    stableCode: 'TC-AUTH-101',
    projectId: 'proj-123',
    title: 'Verify MFA step-up when transaction amount > $10,000',
    description: 'Ensure prompt requires hardware token or push notification verification',
    category: 'SECURITY',
    type: 'INTEGRATION',
    priority: 'P0',
    preConditions: ['User has active session with authenticated token'],
    postConditions: ['Session elevated for 10 minutes'],
    assumptions: ['MFA server is reachable via internal VPC'],
    automationReadiness: 'READY',
    status: 'DRAFT',
    tags: ['mfa', 'security', 'compliance'],
    currentVersion: 1,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    steps: [
      {
        stepNumber: 1,
        action: 'Initiate $12,000 domestic wire transfer',
        description: 'Fill in beneficiary details and click submit',
        expectedResult: 'MFA challenge modal appears',
        requiresDiscovery: false,
        timeoutMs: 5000
      },
      {
        stepNumber: 2,
        action: 'Enter valid OTP from authenticator',
        expectedResult: 'Transaction processed and confirmation receipt displayed',
        requiresDiscovery: false,
        timeoutMs: 5000
      }
    ],
    versions: [
      {
        id: 'ver-1',
        testCaseId: 'tc-auth-101',
        versionNumber: 1,
        title: 'Verify MFA step-up when transaction amount > $10,000',
        priority: 'P0',
        type: 'INTEGRATION',
        status: 'DRAFT',
        automationReadiness: 'READY',
        snapshot: {},
        changeSummary: 'Initial AI generation from BRD Section 4.2',
        isApproved: false,
        aiGenerated: true,
        createdAt: new Date().toISOString()
      }
    ],
    requirementMappings: [
      {
        requirement: {
          id: 'req-mfa-01',
          requirementCode: 'REQ-SEC-01',
          summary: 'Multi-Factor Authentication requirement for high-value transactions',
          priority: 'CRITICAL',
          category: 'SECURITY',
          sourceSection: '4.2 Security Controls',
          sourcePage: 14,
          acceptanceCriteria: ['Must block transaction if MFA fails', 'Must log security audit event']
        }
      }
    ]
  };

  it('renders TestCaseDetailModal with action controls, steps, and requirement citations', () => {
    const handleApprove = vi.fn().mockResolvedValue(undefined);
    const handleMarkReviewed = vi.fn().mockResolvedValue(undefined);
    const handleDeprecate = vi.fn().mockResolvedValue(undefined);
    const handleRegenerate = vi.fn().mockResolvedValue(undefined);
    const handleOpenEdit = vi.fn();
    const handleClose = vi.fn();

    render(
      <TestCaseDetailModal
        testCase={mockTestCase}
        onClose={handleClose}
        onApprove={handleApprove}
        onMarkReviewed={handleMarkReviewed}
        onDeprecate={handleDeprecate}
        onRegenerate={handleRegenerate}
        onOpenEdit={handleOpenEdit}
        actionLoading={false}
      />
    );

    // Title and code
    expect(screen.getByText('TC-AUTH-101')).toBeDefined();
    expect(screen.getByText('Verify MFA step-up when transaction amount > $10,000')).toBeDefined();

    // Verify workflow action buttons
    const approveBtn = screen.getByRole('button', { name: /Approve Baseline/i });
    const reviewBtn = screen.getByRole('button', { name: /Mark Reviewed/i });
    const editBtn = screen.getByRole('button', { name: /^Edit$/i });
    const deprecateBtn = screen.getByRole('button', { name: /Deprecate/i });
    const regenerateBtn = screen.getByRole('button', { name: /Re-generate AI/i });

    expect(approveBtn).toBeDefined();
    expect(reviewBtn).toBeDefined();
    expect(editBtn).toBeDefined();
    expect(deprecateBtn).toBeDefined();
    expect(regenerateBtn).toBeDefined();

    // Trigger approve
    fireEvent.click(approveBtn);
    expect(handleApprove).toHaveBeenCalledWith('tc-auth-101');

    // Trigger review
    fireEvent.click(reviewBtn);
    expect(handleMarkReviewed).toHaveBeenCalledWith('tc-auth-101');

    // Trigger edit
    fireEvent.click(editBtn);
    expect(handleOpenEdit).toHaveBeenCalledWith(mockTestCase);
  });

  it('renders TestCaseEditModal and captures updated steps and change summary', () => {
    const handleSave = vi.fn().mockResolvedValue(undefined);
    const handleClose = vi.fn();

    render(
      <TestCaseEditModal
        testCase={mockTestCase}
        onClose={handleClose}
        onSave={handleSave}
        saving={false}
      />
    );

    expect(screen.getByText(/Edit Test Case:.*TC-AUTH-101/i)).toBeDefined();

    // Check change summary input
    const summaryInput = screen.getByPlaceholderText(/e.g. Added validation boundary step per QA Lead feedback/i);
    fireEvent.change(summaryInput, { target: { value: 'Updated step descriptions with explicit locators' } });

    // Submit form
    const saveBtn = screen.getByRole('button', { name: /Save New Revision/i });
    fireEvent.click(saveBtn);

    expect(handleSave).toHaveBeenCalledWith('tc-auth-101', expect.objectContaining({
      changeSummary: 'Updated step descriptions with explicit locators'
    }));
  });

  it('renders ContractExportModal and loads valid TestContractV1 JSON', async () => {
    const mockContract = {
      schema_version: '1.0.0',
      metadata: {
        projectId: 'proj-123',
        projectName: 'Omnichannel Banking Core',
        generatedAt: new Date().toISOString(),
        totalRequirements: 1,
        totalCases: 1
      },
      requirements: [],
      testCases: [mockTestCase]
    };

    vi.mocked(api.exportContract).mockResolvedValue(mockContract);

    const handleClose = vi.fn();

    render(
      <ContractExportModal
        projectId="proj-123"
        projectName="Omnichannel Banking Core"
        onClose={handleClose}
      />
    );

    expect(screen.getByText(/Validated Test Specification Contract/i)).toBeDefined();

    await waitFor(() => {
      expect(screen.getByText(/Schema v1.0.0 Validated/i)).toBeDefined();
      expect(screen.getByRole('button', { name: /Copy JSON/i })).toBeDefined();
      expect(screen.getByRole('button', { name: /Download .json Contract/i })).toBeDefined();
    });
  });
});
