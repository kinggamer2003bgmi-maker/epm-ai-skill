import { safeTimings, safeAuthentication } from './timings.js';

const messages = Object.freeze({
  EPM_FORM_SELECTION_CONFLICT: 'The same member occurs in both Form filters and overrides. Remove that conflict before exporting.',
  EPM_ARGUMENT_INVALID: 'Invalid operation arguments. Review the discovered operation schema.',
  EPM_CLIENT_BUSY: 'The client is busy. Wait for active operations before retrying.',
  EPM_CLIENT_CLOSED: 'The client session is closed.',
  EPM_CONNECTION_UNKNOWN: 'The requested connection is not exposed to this process. Check the name or host provider exposure; do not register it again.',
  EPM_CONNECTION_INVALID: 'The connection requires an Auth-created executor bound to this Planning catalog and HTTPS target.',
  EPM_PROVIDER_UNAVAILABLE: 'The host provider is unavailable or returned an invalid binding. Restore provider exposure; do not register the connection again.',
  EPM_IDENTITY_CHANGED: 'The host identity or operation context changed. Refresh the affected context before continuing.',
  EPM_OPERATION_UNKNOWN: 'Unknown EPM operation. Use operation discovery to select a supported operation.',
  EPM_OPERATION_DENIED: 'The host policy denied this operation. Check the configured operation permissions; do not bypass the denial.',
  EPM_OPERATION_UNAVAILABLE: 'The host reports that the requested operation is unavailable on this target.',
  EPM_OPERATION_FAILED: 'EPM operation failed. Review the operation arguments, required context and host diagnostics.',
  EPM_PLANNING_HTTP_ERROR: 'Planning rejected the request. Use the HTTP status and host diagnostics for investigation.',
  EPM_REQUEST_FAILED: 'The authenticated request failed or returned an invalid response; redirects are blocked. Check host transport diagnostics without replaying uncertain exports or writes.',
  EPM_AUTH_EXCHANGE_UNCERTAIN: 'Auth token exchange has an uncertain outcome. Follow Auth recovery; no business operation was automatically retried.',
  EPM_CREDENTIAL_UNAVAILABLE: 'The shared Auth session is unavailable. Follow Auth recovery without replaying uncertain operations.',
  EPM_NETWORK_FAILED: 'The host transport could not reach Planning. Check execution permissions and network access without replaying uncertain exports or writes.',
  EPM_REDIRECT_BLOCKED: 'The host response violated the redirect boundary; redirects are blocked. Check host transport diagnostics without replaying the request.',
  EPM_REQUEST_CANCELLED: 'The request was cancelled. Do not automatically replay uncertain exports or writes.',
  EPM_REQUEST_TIMEOUT: 'The request timed out. Do not automatically replay uncertain exports or writes.',
  EPM_RESPONSE_INVALID: 'Planning returned an invalid response for this operation.',
  EPM_RESPONSE_LIMIT: 'The response exceeds the byte budget. Request a smaller scope.',
  EPM_EXPORT_BOUNDS: 'The ad hoc grid is invalid or exceeds its bounds. Supply complete literal axes within the requested row and column limits.',
  EPM_OUTPUT_EXISTS: 'The requested output already exists. Select a different output or explicitly authorize replacement.',
  EPM_OUTPUT_LIMIT: 'Output exceeds the byte budget. Request a smaller scope.',
  EPM_OUTPUT_UNSAFE: 'The requested output location does not meet the output confinement requirements.',
  EPM_RESOURCE_LIMIT: 'The operation exceeded the client resource budget.',
  EPM_WRITE_REVIEW_FAILED: 'The host review control failed; no Planning mutation was sent.',
  EPM_WRITE_UNVERIFIED: 'The write may have completed but verification failed. Do not replay it.',
  EPM_RUNTIME_UNSUPPORTED: 'Required JavaScript runtime capabilities are unavailable. Use local installation diagnostics.',
  EPM_STARTUP_FAILED: 'The client could not start. Review local installation diagnostics.'
});

// Unknown codes and arbitrary exception properties are never part of the public contract.
export function publicFailure(error, fallback = 'EPM_OPERATION_FAILED') {
  const code = Object.hasOwn(messages, error?.code) ? error.code : fallback;
  const requestKind = ['FORM_EXPORT', 'DASHBOARD_EXPORT'].includes(error?.requestKind) ? error.requestKind : undefined;
  const timings = safeTimings(error?.timings);
  const authentication = safeAuthentication(error?.authentication);
  return { code, message: messages[code] || messages.EPM_OPERATION_FAILED,
    ...(typeof error?.authenticationRequestSent === 'boolean' ? { authenticationRequestSent: error.authenticationRequestSent } : {}),
    ...(error?.authenticationOutcome === 'uncertain' ? { authenticationOutcome: 'uncertain' } : {}),
    ...(typeof error?.requestSent === 'boolean' ? { requestSent: error.requestSent } : {}),
    ...(timings ? { timings } : {}),
    ...(authentication ? { authentication } : {}),
    ...(requestKind ? { requestKind, recovery: { automaticRetry: false,
      classification: error.httpStatus === 401 ? 'AUTHENTICATION_REJECTED'
        : error.httpStatus === 400 ? 'REJECTION_CAUSE_UNDETERMINED' : 'EXPORT_FAILED',
      action: error.httpStatus === 401 ? 'CHECK_SHARED_AUTH'
        : error.httpStatus === 400 ? 'CHECK_PUBLIC_REQUEST_CONTRACT' : 'REVIEW_HOST_DIAGNOSTICS' } } : {}),
    ...(Number.isInteger(error?.httpStatus) && error.httpStatus >= 200 && error.httpStatus <= 599
      ? { httpStatus: error.httpStatus } : {}) };
}

export const publicMessage = error => publicFailure(error).message;

export function publicException(error) {
  const failure = publicFailure(error);
  const result = Object.assign(new Error(failure.message), failure);
  delete result.stack;
  return result;
}

// Artifact exports can succeed at HTTP level while carrying component/rule failures.
export function artifactDiagnostics(value) {
  if (Array.isArray(value)) return value.map(artifactDiagnostics);
  if (!value || typeof value !== 'object') return value;
  const result = {};
  for (const [key, item] of Object.entries(value)) {
    if (key === 'error') {
      result[key] = { ...publicFailure(item),
        ...(Array.isArray(item?.callbackFailures) ? { callbackFailures: item.callbackFailures.map(callbackFailure) } : {}) };
    } else if (['callbackFailures', 'dashboardRuleFailures'].includes(key) && Array.isArray(item)) {
      result[key] = item.map(callbackFailure);
    } else if (key === 'status' && item && typeof item === 'object' && Object.hasOwn(item, 'state')) {
      const state = ['SUCCESS', 'PARTIAL_SUCCESS', 'FAILED', 'UNSUPPORTED'].includes(item.state) ? item.state : 'FAILED';
      result[key] = { ...(Number.isInteger(item.code) ? { code: item.code } : {}), state,
        ...(item.message !== undefined ? { message: state === 'SUCCESS' ? 'Planning operation completed.' : 'Planning reported an unavailable or failed result. Review host diagnostics.' } : {}) };
    } else if (key === 'components' && Array.isArray(item)) result[key] = item.map(artifactDiagnostics);
    else if (key === 'data' && item && typeof item === 'object' && !Array.isArray(item)) result[key] = artifactDiagnostics(item);
    else Object.defineProperty(result, key, { value: item, enumerable: true, writable: true, configurable: true });
  }
  return result;
}

function callbackFailure(value) {
  return { ...Object.fromEntries(['callback', 'name', 'type', 'jobId'].filter(key =>
    typeof value?.[key] === 'string' || Number.isInteger(value?.[key])).map(key => [key, value[key]])),
    status: 'FAILED', message: 'A configured Planning rule or ruleset failed. Review host diagnostics.',
    ...(Array.isArray(value?.children) ? { children: value.children.map(callbackFailure) } : {}) };
}
