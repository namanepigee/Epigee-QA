"""
The data model. Table and column names are EXACTLY the ones the earlier Prisma schema created
(tables in snake_case, columns in camelCase), so an existing database keeps working:
run `python manage.py migrate --fake-initial` once on a database Prisma created.
"""
from __future__ import annotations

import uuid

from django.contrib.postgres.fields import ArrayField
from django.db import models


def new_id() -> str:
    return str(uuid.uuid4())


def _id():
    return models.CharField(primary_key=True, max_length=36, default=new_id, editable=False)


def _fk(to, column: str, related_name: str, *, null: bool = False, on_delete=models.CASCADE):
    return models.ForeignKey(to, db_column=column, related_name=related_name, null=null, blank=null, on_delete=on_delete, db_constraint=True)


def _text_array(column: str):
    return ArrayField(models.TextField(), db_column=column, default=list, blank=True)


class Project(models.Model):
    id = _id()
    name = models.TextField()
    description = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "projects"


class Feature(models.Model):
    id = _id()
    project = _fk(Project, "projectId", "features")
    name = models.TextField()
    description = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "features"
        constraints = [models.UniqueConstraint(fields=["project", "name"], name="features_projectId_name_key")]


class UploadedDocument(models.Model):
    id = _id()
    project = _fk(Project, "projectId", "documents")
    feature = _fk(Feature, "featureId", "documents", null=True)
    version_number = models.IntegerField(db_column="versionNumber", default=1)
    change_note = models.TextField(db_column="changeNote", null=True, blank=True)
    title = models.TextField()
    filename = models.TextField(null=True, blank=True)
    mime_type = models.TextField(db_column="mimeType", null=True, blank=True)
    file_size_bytes = models.IntegerField(db_column="fileSizeBytes", null=True, blank=True)
    checksum = models.TextField(null=True, blank=True)
    raw_content = models.TextField(db_column="rawContent")
    version = models.TextField(default="1.0")
    processing_status = models.TextField(db_column="processingStatus", default="PENDING")
    error_information = models.JSONField(db_column="errorInformation", null=True, blank=True)
    metadata = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "uploaded_documents"
        indexes = [models.Index(fields=["feature", "version_number"], name="uploaded_documents_fid_ver_idx")]


class AnalysisJob(models.Model):
    id = _id()
    project = _fk(Project, "projectId", "analysis_jobs")
    document = _fk(UploadedDocument, "documentId", "analysis_jobs")
    job_type = models.TextField(db_column="jobType", default="FULL_EXTRACTION")
    status = models.TextField(default="PENDING")
    started_at = models.DateTimeField(db_column="startedAt", null=True, blank=True)
    completed_at = models.DateTimeField(db_column="completedAt", null=True, blank=True)
    model_used = models.TextField(db_column="modelUsed", null=True, blank=True)
    token_usage = models.JSONField(db_column="tokenUsage", null=True, blank=True)
    error_information = models.JSONField(db_column="errorInformation", null=True, blank=True)
    metrics = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "analysis_jobs"


class Requirement(models.Model):
    id = _id()
    document = _fk(UploadedDocument, "documentId", "requirements")
    requirement_code = models.TextField(db_column="requirementCode")
    category = models.TextField(default="General")
    summary = models.TextField()
    description = models.TextField(null=True, blank=True)
    acceptance_criteria = _text_array("acceptanceCriteria")
    priority = models.TextField(default="Medium")
    source_section = models.TextField(db_column="sourceSection", null=True, blank=True)
    source_page = models.IntegerField(db_column="sourcePage", null=True, blank=True)
    source_paragraph = models.TextField(db_column="sourceParagraph", null=True, blank=True)
    is_ambiguous = models.BooleanField(db_column="isAmbiguous", default=False)
    ambiguity_notes = models.TextField(db_column="ambiguityNotes", null=True, blank=True)
    assumptions = _text_array("assumptions")
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "requirements"
        constraints = [models.UniqueConstraint(fields=["document", "requirement_code"], name="requirements_documentId_requirementCode_key")]


class TestCase(models.Model):
    __test__ = False  # not a pytest test class

    id = _id()
    stable_code = models.TextField(db_column="stableCode")
    project = _fk(Project, "projectId", "test_cases")
    feature = _fk(Feature, "featureId", "test_cases", null=True, on_delete=models.SET_NULL)
    title = models.TextField()
    description = models.TextField(null=True, blank=True)
    type = models.TextField(default="E2E")
    priority = models.TextField(default="P1")
    pre_conditions = _text_array("preConditions")
    post_conditions = _text_array("postConditions")
    assumptions = _text_array("assumptions")
    expected_result = models.TextField(db_column="expectedResult", null=True, blank=True)
    actual_result = models.TextField(db_column="actualResult", null=True, blank=True)
    status_reasoning = models.TextField(db_column="statusReasoning", null=True, blank=True)
    automation_readiness = models.TextField(db_column="automationReadiness", default="REQUIRES_DISCOVERY")
    status = models.TextField(default="DRAFT")
    tags = _text_array("tags")
    current_version = models.IntegerField(db_column="currentVersion", default=1)
    fingerprint = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "test_cases"
        constraints = [models.UniqueConstraint(fields=["project", "stable_code"], name="test_cases_projectId_stableCode_key")]


class TestCaseRequirementMapping(models.Model):
    __test__ = False

    id = _id()
    test_case = _fk(TestCase, "testCaseId", "requirement_mappings")
    requirement = _fk(Requirement, "requirementId", "test_case_mappings")
    notes = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)

    class Meta:
        db_table = "test_case_requirement_mappings"
        constraints = [models.UniqueConstraint(fields=["test_case", "requirement"], name="tcrm_testCaseId_requirementId_key")]


class TestStep(models.Model):
    __test__ = False

    id = _id()
    test_case = _fk(TestCase, "testCaseId", "steps")
    step_number = models.IntegerField(db_column="stepNumber")
    action = models.TextField()
    description = models.TextField(null=True, blank=True)
    locator = models.JSONField(null=True, blank=True)
    requires_discovery = models.BooleanField(db_column="requiresDiscovery", default=True)
    input_data = models.JSONField(db_column="inputData", null=True, blank=True)
    expected_result = models.TextField(db_column="expectedResult")
    timeout_ms = models.IntegerField(db_column="timeoutMs", default=10000)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "test_steps"
        constraints = [models.UniqueConstraint(fields=["test_case", "step_number"], name="test_steps_testCaseId_stepNumber_key")]


class ExpectedResult(models.Model):
    id = _id()
    test_case = _fk(TestCase, "testCaseId", "assertions")
    step = _fk(TestStep, "stepId", "assertions", null=True, on_delete=models.SET_NULL)
    assertion_type = models.TextField(db_column="assertionType")
    operator = models.TextField(default="EQUALS")
    locator = models.JSONField(null=True, blank=True)
    expected_value = models.TextField(db_column="expectedValue")
    description = models.TextField()
    is_critical = models.BooleanField(db_column="isCritical", default=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)

    class Meta:
        db_table = "expected_results"


class TestData(models.Model):
    __test__ = False

    id = _id()
    test_case = _fk(TestCase, "testCaseId", "test_data")
    key = models.TextField()
    value = models.TextField()
    data_type = models.TextField(db_column="dataType", default="string")
    description = models.TextField(null=True, blank=True)
    is_masked = models.BooleanField(db_column="isMasked", default=False)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)

    class Meta:
        db_table = "test_data"


class TestCaseVersion(models.Model):
    __test__ = False

    id = _id()
    test_case = _fk(TestCase, "testCaseId", "versions")
    version_number = models.IntegerField(db_column="versionNumber")
    title = models.TextField()
    description = models.TextField(null=True, blank=True)
    priority = models.TextField()
    type = models.TextField()
    status = models.TextField()
    automation_readiness = models.TextField(db_column="automationReadiness")
    expected_result = models.TextField(db_column="expectedResult", null=True, blank=True)
    actual_result = models.TextField(db_column="actualResult", null=True, blank=True)
    status_reasoning = models.TextField(db_column="statusReasoning", null=True, blank=True)
    snapshot = models.JSONField()
    change_summary = models.TextField(db_column="changeSummary", null=True, blank=True)
    is_approved = models.BooleanField(db_column="isApproved", default=False)
    approved_at = models.DateTimeField(db_column="approvedAt", null=True, blank=True)
    approved_by = models.TextField(db_column="approvedBy", null=True, blank=True)
    ai_generated = models.BooleanField(db_column="aiGenerated", default=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)

    class Meta:
        db_table = "test_case_versions"
        constraints = [models.UniqueConstraint(fields=["test_case", "version_number"], name="tcv_testCaseId_versionNumber_key")]


class TestRun(models.Model):
    __test__ = False

    id = _id()
    project = _fk(Project, "projectId", "test_runs")
    status = models.TextField(default="PENDING")
    executed_at = models.DateTimeField(db_column="executedAt", null=True, blank=True)
    duration_ms = models.IntegerField(db_column="durationMs", null=True, blank=True)
    results = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)

    class Meta:
        db_table = "test_runs"


# ---------------------------------------------------------------------------------------------------------------------
# Application under test and its locators (added 2026-11-18). Locators are GENERATED by the discovery engine (stage 01)
# and stored here; there is no upload. Passwords are stored AES-256-GCM encrypted (APP_SECRET), never in plain text.
# ---------------------------------------------------------------------------------------------------------------------

class AppConnection(models.Model):
    """Where the application under test runs. One per FEATURE (each feature has its own URL, logins, screens and discovery)."""
    id = _id()
    feature = models.OneToOneField(Feature, db_column="featureId", related_name="app_connection", on_delete=models.CASCADE)
    base_url = models.TextField(db_column="baseUrl", default="", blank=True)
    environment = models.TextField(default="QA")
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "app_connections"


class TestLogin(models.Model):
    """A test account the discovery engine and the generated tests sign in with. password_enc is encrypted."""
    __test__ = False  # not a pytest test class
    id = _id()
    feature = _fk(Feature, "featureId", "test_logins")
    role = models.TextField()
    username = models.TextField()
    password_enc = models.TextField(db_column="passwordEnc", null=True, blank=True)
    position = models.IntegerField(default=0)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "test_logins"
        ordering = ["position", "created_at"]


class DiscoveryRun(models.Model):
    """One run of the discovery engine (whole application or one screen)."""
    id = _id()
    feature = _fk(Feature, "featureId", "discovery_runs")
    scope = models.TextField(default="application")  # application | screen
    start_url = models.TextField(db_column="startUrl")
    screen_name = models.TextField(db_column="screenName", null=True, blank=True)
    status = models.TextField(default="running")  # running | done | error
    engine_status = models.TextField(db_column="engineStatus", null=True, blank=True)  # completed | partial | authentication_required
    pages = models.IntegerField(default=0)
    elements = models.IntegerField(default=0)
    validated = models.IntegerField(default=0)
    inferred = models.IntegerField(default=0)
    skipped_unresolved = models.IntegerField(db_column="skippedUnresolved", default=0)
    notes = _text_array("notes")
    message = models.TextField(null=True, blank=True)
    started_at = models.DateTimeField(db_column="startedAt", auto_now_add=True)
    finished_at = models.DateTimeField(db_column="finishedAt", null=True, blank=True)

    class Meta:
        db_table = "discovery_runs"
        ordering = ["-started_at"]


class LocatorScreen(models.Model):
    """One page (screen) of the application, as discovered."""
    id = _id()
    feature = _fk(Feature, "featureId", "locator_screens")
    name = models.TextField()
    aliases = _text_array("aliases")
    path = models.TextField(default="/")
    page_url = models.TextField(db_column="pageUrl", default="")
    page_type = models.TextField(db_column="pageType", null=True, blank=True)  # e.g. authentication, form, table
    discovery_run = _fk(DiscoveryRun, "discoveryRunId", "screens", null=True, on_delete=models.SET_NULL)
    position = models.IntegerField(default=0)
    created_at = models.DateTimeField(db_column="createdAt", auto_now_add=True)
    updated_at = models.DateTimeField(db_column="updatedAt", auto_now=True)

    class Meta:
        db_table = "locator_screens"
        ordering = ["position", "created_at"]
        constraints = [models.UniqueConstraint(fields=["feature", "path"], name="locator_screens_featureId_path_key")]


class LocatorElement(models.Model):
    """One element of a screen and the locator that finds it. Only proven (validated) or inferred locators are stored."""
    id = _id()
    screen = _fk(LocatorScreen, "screenId", "elements")
    name = models.TextField()
    aliases = _text_array("aliases")
    type = models.TextField(default="other")  # button, link, input, select, checkbox, grid, column, text, tab, other
    strategy = models.TextField()  # role, label, text, placeholder, testid, css
    value = models.TextField(default="", blank=True)
    role = models.TextField(null=True, blank=True)
    params = _text_array("params")
    within = models.JSONField(null=True, blank=True)  # container locator, e.g. {"strategy":"role","role":"dialog","value":"New beneficiary"}
    status = models.TextField(default="validated")  # validated | inferred
    note = models.TextField(null=True, blank=True)  # e.g. "Appears after clicking Add beneficiary."
    position = models.IntegerField(default=0)

    class Meta:
        db_table = "locator_elements"
        ordering = ["position"]
