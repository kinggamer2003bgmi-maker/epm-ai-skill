import { hostConnection, listHostConnections, connectionError } from './host-connections.js';

// Only host-owned bindings are visible. No registry, credentials or identity is stored here.
export const listServers = () => listHostConnections();
export function getServer(name) {
  const binding = hostConnection(name);
  if (!binding) throw connectionError('EPM_CONNECTION_UNKNOWN',
    `EPM connection '${name}' is not exposed to this operation process. Check the requested name or provider exposure; do not ask for duplicate setup or credentials.`);
  return { ...binding.metadata };
}
