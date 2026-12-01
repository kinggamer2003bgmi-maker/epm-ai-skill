import { createAuthConnection } from '../../scripts/epm_planning_core/index.js';

// The callback returns private Auth session references, never credentials/headers.
// A domain refresh resolves a new executor so stale identities cannot be reused.
export function createProvider(getSessionReference, transport) {
  return {
    async getConnection(name) {
      const session = await getSessionReference(name);
      return session ? { name, connection: await createAuthConnection({
        environmentRegistry: session.environmentRegistry,
        ...(session.environmentId ? { environmentId: session.environmentId } : {}),
        ...(transport ? { transport } : {})
      }) } : null;
    }
  };
}
