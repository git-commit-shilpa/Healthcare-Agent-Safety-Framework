import { Outlet } from "react-router-dom";

import { WorkspaceShell } from "../../shared/WorkspaceShell.jsx";
import "./physician.css";

/** Physician layout route: shared shell, Physician navigation and the Physician theme. */
export default function PhysicianWorkspace({ user, session, onLogout, signOutError }) {
  const displayName = user.name || user.email;
  const initials = displayName
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();

  const alerts = signOutError ? (
    <p className="ws-alert" role="alert">{signOutError}</p>
  ) : null;

  return (
    <WorkspaceShell
      account={{ initials, name: displayName, detail: user.email }}
      alerts={alerts}
      onLogout={onLogout}
      role="physician"
      roleLabel="Physician"
      theme="physician"
      workspaceLabel="CLINICAL CARE"
    >
      <Outlet context={{ user, session }} />
    </WorkspaceShell>
  );
}
