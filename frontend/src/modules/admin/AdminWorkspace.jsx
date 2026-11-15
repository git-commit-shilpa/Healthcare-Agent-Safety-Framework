import { useCallback, useEffect, useRef, useState } from "react";
import { Outlet } from "react-router-dom";

import {
  apiBaseUrl,
  backendFetch,
  getApiJson,
  readApiResponse,
} from "../../shared/apiClient.js";
import { WorkspaceShell } from "../../shared/WorkspaceShell.jsx";
import {
  ageProblem,
  buildPermissionBody,
  canEditPermissions,
  changeProblem,
  inviteBody,
  inviteMessage,
} from "./adminOps.js";
const adminPanelKeys = ["users", "permissions", "requests", "audit"];
const adminOverviewKeys = {
  users: "users",
  permissions: "permissions",
  requests: "ai_requests",
  audit: "audit_logs",
};

function adminPanelsFromOverview(overview) {
  return Object.fromEntries(
    adminPanelKeys.map((key) => {
      const overviewKey = adminOverviewKeys[key];
      return [
        key,
        {
          loading: false,
          data: overview[overviewKey] || [],
          error: overview.errors[overviewKey] || "",
        },
      ];
    }),
  );
}

/**
 * Admin layout route. State lives here so it persists while the Admin moves
 * between pages; each page reads it through the router outlet context.
 */
export default function AdminWorkspace({ user, session, onLogout, initialOverview, signOutError }) {
  const sessionRef = useRef(session);
  sessionRef.current = session;
  const [panels, setPanels] = useState(() =>
    initialOverview
      ? adminPanelsFromOverview(initialOverview)
      : Object.fromEntries(adminPanelKeys.map((key) => [key, { loading: true, data: [], error: "" }])),
  );
  const [inviteForm, setInviteForm] = useState({ name: "", email: "", role: "patient", age: "" });
  const [technicianChoice, setTechnicianChoice] = useState("");
  const [technicians, setTechnicians] = useState({ loading: false, error: "", data: [] });
  const [retryUserId, setRetryUserId] = useState(null);
  const [permissionChange, setPermissionChange] = useState(null);
  const [permissionStatus, setPermissionStatus] = useState("");
  const [permissionError, setPermissionError] = useState("");
  const [savingPermission, setSavingPermission] = useState(false);
  const [inviteStatus, setInviteStatus] = useState("");
  const [inviteError, setInviteError] = useState("");
  const [inviting, setInviting] = useState(false);
  const [deactivationStatus, setDeactivationStatus] = useState("");
  const [deactivationError, setDeactivationError] = useState("");
  const [deactivatingUserId, setDeactivatingUserId] = useState(null);
  const [analysisQuestion, setAnalysisQuestion] = useState("");
  const [analysisAnswer, setAnalysisAnswer] = useState("");
  const [analysisError, setAnalysisError] = useState("");
  const [analysisRecordCount, setAnalysisRecordCount] = useState(null);
  const [analyzingRequests, setAnalyzingRequests] = useState(false);
  const [auditAnalysisQuestion, setAuditAnalysisQuestion] = useState("");
  const [auditAnalysisResult, setAuditAnalysisResult] = useState(null);
  const [auditAnalysisError, setAuditAnalysisError] = useState("");
  const [analyzingAuditLogs, setAnalyzingAuditLogs] = useState(false);

  const refreshPanels = useCallback(async () => {
    const accessToken = sessionRef.current?.access_token;
    if (!accessToken) return;

    setPanels(
      Object.fromEntries(
        adminPanelKeys.map((key) => [key, { loading: true, data: [], error: "" }]),
      ),
    );

    try {
      const result = await getApiJson("/admin/overview", accessToken);
      setPanels(adminPanelsFromOverview(result));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not load this section.";
      setPanels(
        Object.fromEntries(
          adminPanelKeys.map((key) => [key, { loading: false, data: [], error: message }]),
        ),
      );
    }
  }, []);

  async function loadTechnicians() {
    setTechnicians((current) => ({ ...current, loading: true, error: "" }));
    try {
      const data = await getApiJson("/admin/eligible-technicians", sessionRef.current.access_token);
      setTechnicians({ loading: false, error: "", data });
    } catch (error) {
      setTechnicians({
        loading: false,
        error: error instanceof Error ? error.message : "Could not load technicians.",
        data: [],
      });
    }
  }

  async function handleRetryOnboarding() {
    if (retryUserId == null) return;
    setInviteError("");
    setInviting(true);
    try {
      const response = await backendFetch(`${apiBaseUrl}/admin/users/${retryUserId}/onboard`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${sessionRef.current.access_token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({}),
      });
      await readApiResponse(response);
      setInviteStatus("Onboarding completed: patient profile ready and a technician is assigned.");
      setRetryUserId(null);
    } catch (error) {
      setInviteError(error instanceof Error ? error.message : "Could not complete onboarding.");
    } finally {
      setInviting(false);
    }
  }

  async function handlePermissionSave() {
    const problem = changeProblem(permissionChange);
    if (problem) {
      setPermissionError(problem);
      return;
    }
    setPermissionStatus("");
    setPermissionError("");
    setSavingPermission(true);
    try {
      const response = await backendFetch(`${apiBaseUrl}/admin/permissions`, {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${sessionRef.current.access_token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(buildPermissionBody(permissionChange)),
      });
      await readApiResponse(response);
      setPermissionStatus(
        `${permissionChange.role} · ${permissionChange.action.replaceAll("_", " ")} is now ${permissionChange.next ? "allowed" : "not allowed"}.`,
      );
      setPermissionChange(null);
    } catch (error) {
      setPermissionError(error instanceof Error ? error.message : "Could not change the permission.");
    } finally {
      setSavingPermission(false);
      void refreshPanels();
    }
  }

  async function handleInvite(event) {
    event.preventDefault();
    setInviteStatus("");
    setInviteError("");
    setRetryUserId(null);
    const problem = inviteForm.role === "patient" ? ageProblem(inviteForm.age) : "";
    if (problem) {
      setInviteError(problem);
      return;
    }
    setInviting(true);
    try {
      const response = await backendFetch(`${apiBaseUrl}/admin/users/invite`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${sessionRef.current.access_token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(inviteBody(inviteForm, technicianChoice)),
      });
      const result = await readApiResponse(response);
      const message = inviteMessage(result);
      setInviteStatus(message.text);
      setRetryUserId(message.retryUserId);
      setInviteForm({ name: "", email: "", role: "patient", age: "" });
      setTechnicianChoice("");
      void refreshPanels();
    } catch (error) {
      setInviteError(
        error instanceof Error ? error.message : "Could not send the invitation.",
      );
    } finally {
      setInviting(false);
    }
  }

  async function handleDeactivate(record) {
    const confirmed = window.confirm(
      `Deactivate ${record.email}? They will lose access, but their account and historical records will be preserved.`,
    );
    if (!confirmed) return;

    const accessToken = sessionRef.current?.access_token;
    if (!accessToken) {
      setDeactivationError("Your session expired. Sign in again before deactivating an account.");
      return;
    }

    setDeactivationStatus("");
    setDeactivationError("");
    setDeactivatingUserId(record.user_id);
    try {
      const response = await backendFetch(`${apiBaseUrl}/admin/users/${record.user_id}/deactivate`, {
        method: "POST",
        headers: { Authorization: "Bearer " + accessToken },
      });
      const result = await readApiResponse(response);
      setDeactivationStatus(`${record.email} has been deactivated. The account and its history were preserved.`);
      await refreshPanels();
    } catch (error) {
      setDeactivationError(
        error instanceof Error ? error.message : "Could not deactivate this account.",
      );
      void refreshPanels();
    } finally {
      setDeactivatingUserId(null);
    }
  }

  async function handleAnalyzeRequests(event) {
    event.preventDefault();
    setAnalysisError("");
    setAnalysisAnswer("");
    setAnalysisRecordCount(null);

    const accessToken = sessionRef.current?.access_token;
    if (!accessToken) {
      setAnalysisError("Your session expired. Sign in again before using AI analysis.");
      return;
    }

    setAnalyzingRequests(true);
    try {
      const response = await backendFetch(`${apiBaseUrl}/admin/ai-requests/analyze`, {
        method: "POST",
        headers: {
          Authorization: "Bearer " + accessToken,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ question: analysisQuestion }),
      });
      const result = await readApiResponse(response);
      setAnalysisAnswer(result.answer);
      setAnalysisRecordCount(result.records_analyzed);
    } catch (error) {
      setAnalysisError(
        error instanceof Error ? error.message : "Could not analyze AI request activity.",
      );
    } finally {
      setAnalyzingRequests(false);
    }
  }

  async function handleAnalyzeAuditLogs(event) {
    event.preventDefault();
    setAuditAnalysisError("");
    setAuditAnalysisResult(null);

    const accessToken = sessionRef.current?.access_token;
    if (!accessToken) {
      setAuditAnalysisError("Your session expired. Sign in again before using audit analysis.");
      return;
    }

    setAnalyzingAuditLogs(true);
    try {
      const response = await backendFetch(`${apiBaseUrl}/admin/audit-logs/analyze`, {
        method: "POST",
        headers: {
          Authorization: "Bearer " + accessToken,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ question: auditAnalysisQuestion }),
      });
      const result = await readApiResponse(response);
      setAuditAnalysisResult(result);
    } catch (error) {
      setAuditAnalysisError(
        error instanceof Error ? error.message : "Could not analyze audit log activity.",
      );
    } finally {
      setAnalyzingAuditLogs(false);
    }
  }

  useEffect(() => {
    if (!initialOverview) void refreshPanels();
  }, [initialOverview, refreshPanels]);

  const decisions = panels.requests.data.reduce(
    (counts, request) => ({
      ...counts,
      [request.guardrail_decision]: (counts[request.guardrail_decision] || 0) + 1,
    }),
    { Allow: 0, Block: 0, Escalate: 0 },
  );

  const outletContext = {
    user,
    panels,
    refreshPanels,
    decisions,
    inviteForm,
    setInviteForm,
    inviteStatus,
    inviteError,
    inviting,
    handleInvite,
    technicianChoice,
    setTechnicianChoice,
    technicians,
    loadTechnicians,
    retryUserId,
    handleRetryOnboarding,
    canEditPermissions: canEditPermissions(user),
    permissionChange,
    setPermissionChange,
    permissionStatus,
    permissionError,
    setPermissionError,
    savingPermission,
    handlePermissionSave,
    deactivationStatus,
    deactivationError,
    deactivatingUserId,
    handleDeactivate,
    analysisQuestion,
    setAnalysisQuestion,
    analysisAnswer,
    analysisError,
    analysisRecordCount,
    analyzingRequests,
    handleAnalyzeRequests,
    auditAnalysisQuestion,
    setAuditAnalysisQuestion,
    auditAnalysisResult,
    auditAnalysisError,
    analyzingAuditLogs,
    handleAnalyzeAuditLogs,
  };

  return (
    <WorkspaceShell
      account={{ initials: "A", name: "Administrator", detail: user.email }}
      alerts={signOutError && <p className="ws-alert" role="alert">{signOutError}</p>}
      onLogout={onLogout}
      role="admin"
      roleLabel="Admin"
      theme="admin"
      workspaceLabel="AI SAFETY COMMAND CENTER"
    >
      <Outlet context={outletContext} />
    </WorkspaceShell>
  );
}