import { createClientLibrary, createAuthConnection } from '../../scripts/epm_planning_core/index.js';

// sessionRegistry is the generated private reference returned by shared Auth.
export async function explore(connectionName, sessionRegistry, application, transport) {
  const library = await createClientLibrary();
  const connection = await createAuthConnection({ environmentRegistry: sessionRegistry, ...(transport ? { transport } : {}) });
  try {
    library.bindConnection(connectionName, connection);
    return await library.invoke('list_plan_types', { server: connectionName, app: application });
  } finally { library.close(); connection.close(); }
}
