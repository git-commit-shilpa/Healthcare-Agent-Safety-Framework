import { useState } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useNavigate,
  useOutletContext,
  useParams,
} from "react-router-dom";

import {
  AdminAiRequestsPage,
  AdminAuditLogsPage,
  AdminOverviewPage,
  AdminPermissionsPage,
  AdminUsersPage,
} from "../modules/admin/AdminPages.jsx";
import AdminWorkspace from "../modules/admin/AdminWorkspace.jsx";
import PatientRecordsPage from "../modules/patient/MedicalRecordsSection.jsx";
import PatientAppointmentsPage from "../modules/patient/AppointmentsPage.jsx";
import PatientAssistantPage from "../modules/patient/PatientAssistantPage.jsx";
import PatientOverviewPage from "../modules/patient/PatientOverview.jsx";
import PatientWorkspace from "../modules/patient/PatientWorkspace.jsx";
import PatientProfilePage from "../modules/patient/ProfileSection.jsx";
import PatientRequestsPage from "../modules/patient/RequestsPage.jsx";
import PatientRecord from "../modules/physician/PatientRecord.jsx";
import PhysicianAppointmentsPage from "../modules/physician/PhysicianAppointments.jsx";
import PhysicianAssistantPage from "../modules/physician/PhysicianAssistant.jsx";
import PhysicianOverviewPage from "../modules/physician/PhysicianOverview.jsx";
import PhysicianPatientsPage from "../modules/physician/PhysicianPatients.jsx";
import PhysicianReferralsPage from "../modules/physician/PhysicianReferrals.jsx";
import PhysicianSchedulePage from "../modules/physician/PhysicianSchedule.jsx";
import PhysicianWorkspace from "../modules/physician/PhysicianWorkspace.jsx";
import TechnicianOverviewPage from "../modules/technician/TechnicianOverview.jsx";
import PhysicianCarePlansPage from "../modules/physician/PhysicianCarePlans.jsx";
import PatientCarePlanPage from "../modules/patient/PatientCarePlan.jsx";
import TechnicianAssignmentsPage from "../modules/technician/TechnicianAssignments.jsx";
import TechnicianPatientsPage from "../modules/technician/TechnicianPatients.jsx";
import TechnicianTasksPage from "../modules/technician/TechnicianTasks.jsx";
import TechnicianWorkspace from "../modules/technician/TechnicianWorkspace.jsx";
import { AuthProvider, useAuth } from "./auth.jsx";
import { AuthIssuePage, LoadingPage, LoginPage, SetPasswordPage } from "./AuthPages.jsx";
import { decideRouteAccess } from "./routeAccess.js";

/** Renders children only for the required role; otherwise redirects. */
function RequireRole({ role, children }) {
  const auth = useAuth();
  const access = decideRouteAccess(auth, role);
  if (access.type === "loading") return <LoadingPage />;
  if (access.type === "issue") return <AuthIssuePage />;
  if (access.type === "redirect") return <Navigate to={access.to} replace />;
  return children;
}

function useSignOut() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const [signOutError, setSignOutError] = useState("");

  async function handleLogout() {
    setSignOutError("");
    try {
      await logout();
      navigate("/login", { replace: true });
    } catch (error) {
      setSignOutError(
        error instanceof Error ? error.message : "Could not sign out.",
      );
    }
  }

  return { handleLogout, signOutError };
}

function AdminLayoutRoute() {
  const { session, user, adminOverview } = useAuth();
  const { handleLogout, signOutError } = useSignOut();
  return (
    <AdminWorkspace
      initialOverview={adminOverview}
      onLogout={handleLogout}
      session={session}
      signOutError={signOutError}
      user={user}
    />
  );
}

function PatientLayoutRoute() {
  const { session, user } = useAuth();
  const { handleLogout, signOutError } = useSignOut();
  return (
    <PatientWorkspace
      onLogout={handleLogout}
      session={session}
      signOutError={signOutError}
      user={user}
    />
  );
}

function TechnicianLayoutRoute() {
  const { session, user } = useAuth();
  const { handleLogout, signOutError } = useSignOut();
  return (
    <TechnicianWorkspace
      onLogout={handleLogout}
      session={session}
      signOutError={signOutError}
      user={user}
    />
  );
}

function PhysicianLayoutRoute() {
  const { session, user } = useAuth();
  const { handleLogout, signOutError } = useSignOut();
  return (
    <PhysicianWorkspace
      onLogout={handleLogout}
      session={session}
      signOutError={signOutError}
      user={user}
    />
  );
}

function PhysicianPatientRecordRoute() {
  const { patientId } = useParams();
  const { session } = useOutletContext();
  const id = Number(patientId);
  if (!Number.isInteger(id) || id <= 0) return <Navigate replace to="/dashboard/physician/patients" />;
  return <PatientRecord patientId={id} token={session.access_token} />;
}

function HomeRedirect() {
  const { status, user } = useAuth();
  if (status === "loading") return <LoadingPage />;
  if (status === "configuration-error" || status === "blocked") return <AuthIssuePage />;
  return user ? (
    <Navigate to={`/dashboard/${user.role}`} replace />
  ) : (
    <Navigate to="/login" replace />
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<HomeRedirect />} path="/" />
      <Route element={<LoginPage />} path="/login" />
      <Route element={<SetPasswordPage />} path="/set-password" />

      <Route
        element={<RequireRole role="admin"><AdminLayoutRoute /></RequireRole>}
        path="/dashboard/admin"
      >
        <Route element={<Navigate replace to="overview" />} index />
        <Route element={<AdminOverviewPage />} path="overview" />
        <Route element={<AdminUsersPage />} path="users" />
        <Route element={<AdminPermissionsPage />} path="permissions" />
        <Route element={<AdminAiRequestsPage />} path="ai-requests" />
        <Route element={<AdminAuditLogsPage />} path="audit-logs" />
        <Route element={<Navigate replace to="/dashboard/admin/overview" />} path="*" />
      </Route>

      <Route
        element={<RequireRole role="patient"><PatientLayoutRoute /></RequireRole>}
        path="/dashboard/patient"
      >
        <Route element={<Navigate replace to="overview" />} index />
        <Route element={<PatientOverviewPage />} path="overview" />
        <Route element={<PatientRecordsPage />} path="records" />
        <Route element={<PatientAssistantPage />} path="assistant" />
        <Route element={<PatientAppointmentsPage />} path="appointments" />
        <Route element={<PatientRequestsPage />} path="requests" />
        <Route element={<PatientCarePlanPage />} path="care-plan" />
        {/* Old addresses keep working (bookmarks, saved links). */}
        <Route element={<Navigate replace to="/dashboard/patient/requests" />} path="service-requests" />
        <Route element={<Navigate replace to="/dashboard/patient/requests" />} path="history" />
        <Route element={<PatientProfilePage />} path="profile" />
        <Route element={<Navigate replace to="/dashboard/patient/overview" />} path="*" />
      </Route>

      <Route
        element={<RequireRole role="technician"><TechnicianLayoutRoute /></RequireRole>}
        path="/dashboard/technician"
      >
        <Route element={<Navigate replace to="overview" />} index />
        <Route element={<TechnicianOverviewPage />} path="overview" />
        <Route element={<TechnicianPatientsPage />} path="patients" />
        <Route element={<TechnicianAssignmentsPage />} path="assignments" />
        <Route element={<TechnicianTasksPage />} path="tasks" />
        <Route element={<TechnicianTasksPage scope="scheduling" />} path="scheduling" />
        <Route element={<Navigate replace to="/dashboard/technician/overview" />} path="*" />
      </Route>

      <Route
        element={<RequireRole role="physician"><PhysicianLayoutRoute /></RequireRole>}
        path="/dashboard/physician"
      >
        <Route element={<Navigate replace to="overview" />} index />
        <Route element={<PhysicianOverviewPage />} path="overview" />
        <Route element={<PhysicianPatientsPage />} path="patients" />
        <Route element={<PhysicianPatientRecordRoute />} path="patients/:patientId" />
        <Route element={<PhysicianAppointmentsPage />} path="appointments" />
        <Route element={<PhysicianSchedulePage />} path="schedule" />
        <Route element={<PhysicianReferralsPage />} path="referrals" />
        <Route element={<PhysicianCarePlansPage />} path="care-plans" />
        <Route element={<PhysicianAssistantPage />} path="assistant" />
        <Route element={<Navigate replace to="/dashboard/physician/overview" />} path="*" />
      </Route>

      {/* An unknown role segment (for example /dashboard/nurse) goes to the signed-in user's own dashboard. */}
      <Route element={<RequireRole><HomeRedirect /></RequireRole>} path="/dashboard/:role" />
      <Route element={<HomeRedirect />} path="*" />
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
