// Compatibility name for the shared Auth-backed connection factory.
// The former getAuthorization adapter is intentionally no longer supported.
export { createAuthConnection as createRestConnection } from './auth_bridge.js';
