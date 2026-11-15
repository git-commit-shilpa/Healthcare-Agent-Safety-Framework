// Pure helpers for Admin permission editing and patient onboarding. The backend and database enforce every rule;
// these only keep the form honest and the wording consistent.

export const REASON_MIN = 10;
export const REASON_MAX = 500;
// Mirrors hasf_private.permission_is_lockout_floor: never revocable, so the UI does not offer it.
const LOCKOUT_FLOOR = new Set(["Admin:manage_users", "Admin:manage_permissions", "Admin:view_audit_logs"]);

export function canEditPermissions(user) {
  return user?.role === "admin" && Array.isArray(user.permissions) && user.permissions.includes("manage_permissions");
}

export function isLockoutProtected(role, action) {
  return LOCKOUT_FLOOR.has(`${role}:${action}`);
}

export function changeKey(role, action) {
  return `${role}:${action}`;
}

// A pending change: flips the current value. Returns null when the cell cannot be edited from the UI.
export function startChange(role, action, currentAllowed) {
  if (currentAllowed && isLockoutProtected(role, action)) return null;
  return { role, action, current: Boolean(currentAllowed), next: !currentAllowed, reason: "", confirmed: false };
}

export function changeProblem(change) {
  if (!change) return "Choose a permission to change.";
  const reason = (change.reason || "").trim();
  if (reason.length < REASON_MIN) return `Enter a reason of at least ${REASON_MIN} characters.`;
  if (reason.length > REASON_MAX) return `The reason must be at most ${REASON_MAX} characters.`;
  if (!change.confirmed) return "Confirm the change to continue.";
  return "";
}

export function buildPermissionBody(change) {
  return {
    role: change.role,
    action: change.action,
    allowed: change.next,
    expected_allowed: change.current,
    reason: change.reason.trim(),
    confirm: true,
  };
}

export function describeChange(change) {
  const verb = change.next ? "Grant" : "Revoke";
  const label = change.action.replaceAll("_", " ");
  return `${verb} “${label}” ${change.next ? "to" : "from"} ${change.role}`;
}

export function inviteBody(form, technicianChoice) {
  const body = { name: form.name, email: form.email, role: form.role };
  if (form.role !== "patient") return body;
  const age = String(form.age ?? "").trim();
  if (age !== "") body.age = Number(age);
  if (technicianChoice) body.technician_user_id = Number(technicianChoice);
  return body;
}

export function ageProblem(value) {
  const text = String(value ?? "").trim();
  if (text === "") return "";
  const age = Number(text);
  return Number.isInteger(age) && age >= 0 && age <= 120 ? "" : "Age must be a whole number from 0 to 120.";
}

export function inviteMessage(result) {
  const base = `Invitation sent to ${result.email}. They can set a password from the email link.`;
  const onboarding = result.onboarding;
  if (!onboarding) return { text: base, retryUserId: null };
  if (onboarding.status === "pending_retry") {
    return { text: `${base} ${onboarding.message}`, retryUserId: result.user_id };
  }
  return { text: `${base} Patient profile ready and a technician is assigned.`, retryUserId: null };
}
