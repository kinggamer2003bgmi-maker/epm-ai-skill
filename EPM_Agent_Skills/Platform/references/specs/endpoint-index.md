# Planning REST endpoint index

Generated from the checked-in release/26.11 OpenAPIDefinitions contracts.
Read the linked YAML operation and referenced schemas before execution.
Keys identify contracts, not Planning data-exploration library operations.

## PBCS Applications API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-applications-api:GET:/applications` | [GET `/HyperionPlanning/rest/v3/applications`](epm-pbcs-applications-api.yaml#/paths/~1applications/get) | List applications |
| `epm-pbcs-applications-api:GET:/applications/{appname}` | [GET `/HyperionPlanning/rest/v3/applications/{appname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}/get) | Get application |
| `epm-pbcs-applications-api:DELETE:/applications/{appname}` | [DELETE `/HyperionPlanning/rest/v3/applications/{appname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}/delete) | Delete application |
| `epm-pbcs-applications-api:POST:/applications/{appname}` | [POST `/HyperionPlanning/rest/v3/applications/{appname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}/post) | Update application metadata |
| `epm-pbcs-applications-api:POST:/applications/{appname}/formdefinitions` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/formdefinitions`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1formdefinitions/post) | Create form definition |
| `epm-pbcs-applications-api:GET:/applications/{appname}/formdefinitions/{idorname}` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/formdefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1formdefinitions~1{idorname}/get) | Get form definition |
| `epm-pbcs-applications-api:PATCH:/applications/{appname}/formdefinitions/{idorname}` | [PATCH `/HyperionPlanning/rest/v3/applications/{appname}/formdefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1formdefinitions~1{idorname}/patch) | Update form definition |
| `epm-pbcs-applications-api:PUT:/applications/{appname}/formdefinitions/{idorname}` | [PUT `/HyperionPlanning/rest/v3/applications/{appname}/formdefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1formdefinitions~1{idorname}/put) | Replace form definition |
| `epm-pbcs-applications-api:DELETE:/applications/{appname}/formdefinitions/{idorname}` | [DELETE `/HyperionPlanning/rest/v3/applications/{appname}/formdefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1formdefinitions~1{idorname}/delete) | Delete form definition |
| `epm-pbcs-applications-api:GET:/applications/{appname}/forms/{idorname}/data` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/forms/{idorname}/data`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1forms~1{idorname}~1data/get) | Export form data |
| `epm-pbcs-applications-api:POST:/applications/{application}/forms/{idorname}/exportdata` | [POST `/HyperionPlanning/rest/v3/applications/{application}/forms/{idorname}/exportdata`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{application}~1forms~1{idorname}~1exportdata/post) | Export form data and run form load rules |
| `epm-pbcs-applications-api:POST:/applications/{application}/forms/{idorname}/importdata` | [POST `/HyperionPlanning/rest/v3/applications/{application}/forms/{idorname}/importdata`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{application}~1forms~1{idorname}~1importdata/post) | Import form data and run form save activities |
| `epm-pbcs-applications-api:GET:/applications/{appname}/objects` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/objects`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1objects/get) | Query application objects |
| `epm-pbcs-applications-api:POST:/applications/{appname}/dashboarddefinitions` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/dashboarddefinitions`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboarddefinitions/post) | Create Dashboard definition |
| `epm-pbcs-applications-api:GET:/applications/{appname}/dashboarddefinitions/{idorname}` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/dashboarddefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboarddefinitions~1{idorname}/get) | Get Dashboard definition |
| `epm-pbcs-applications-api:PATCH:/applications/{appname}/dashboarddefinitions/{idorname}` | [PATCH `/HyperionPlanning/rest/v3/applications/{appname}/dashboarddefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboarddefinitions~1{idorname}/patch) | Update Dashboard definition |
| `epm-pbcs-applications-api:PUT:/applications/{appname}/dashboarddefinitions/{idorname}` | [PUT `/HyperionPlanning/rest/v3/applications/{appname}/dashboarddefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboarddefinitions~1{idorname}/put) | Replace Dashboard definition |
| `epm-pbcs-applications-api:DELETE:/applications/{appname}/dashboarddefinitions/{idorname}` | [DELETE `/HyperionPlanning/rest/v3/applications/{appname}/dashboarddefinitions/{idorname}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboarddefinitions~1{idorname}/delete) | Delete Dashboard definition |
| `epm-pbcs-applications-api:POST:/applications/{appname}/dashboards/{idorname}/exportdata` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/dashboards/{idorname}/exportdata`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboards~1{idorname}~1exportdata/post) | Export Dashboard component data |
| `epm-pbcs-applications-api:POST:/applications/{appname}/dashboards/{idorname}/importdata` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/dashboards/{idorname}/importdata`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboards~1{idorname}~1importdata/post) | Import Dashboard component data |
| `epm-pbcs-applications-api:PATCH:/applications/{appname}/dashboarddefinitions/{idorname}/components/{componentkey}` | [PATCH `/HyperionPlanning/rest/v3/applications/{appname}/dashboarddefinitions/{idorname}/components/{componentkey}`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{appname}~1dashboarddefinitions~1{idorname}~1components~1{componentkey}/patch) | Update Dashboard component |
| `epm-pbcs-applications-api:GET:/applications/{application}/summary` | [GET `/HyperionPlanning/rest/v3/applications/{application}/summary`](epm-pbcs-applications-api.yaml#/paths/~1applications~1{application}~1summary/get) | Get an application summary |

## Oracle EPM PBCS Business Concepts API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-business-concepts-api:GET:/applications/{application}/businessconcepts` | [GET `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts/get) | List Business Concepts. |
| `epm-pbcs-business-concepts-api:POST:/applications/{application}/businessconcepts` | [POST `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts/post) | Create a Business Concept. |
| `epm-pbcs-business-concepts-api:POST:/applications/{application}/businessconcepts/action/search` | [POST `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/action/search`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1action~1search/post) | Search Business Concepts. |
| `epm-pbcs-business-concepts-api:POST:/applications/{application}/businessconcepts/action/resolve` | [POST `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/action/resolve`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1action~1resolve/post) | Resolve Business Concepts from user language. |
| `epm-pbcs-business-concepts-api:POST:/applications/{application}/businessconcepts/action/coverage` | [POST `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/action/coverage`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1action~1coverage/post) | Audit Business Concept coverage. |
| `epm-pbcs-business-concepts-api:POST:/applications/{application}/businessconcepts/action/discover` | [POST `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/action/discover`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1action~1discover/post) | Discover objects and members related to Business Concepts. |
| `epm-pbcs-business-concepts-api:GET:/applications/{application}/businessconceptassociations` | [GET `/HyperionPlanning/rest/v3/applications/{application}/businessconceptassociations`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconceptassociations/get) | Query Business Concept associations. |
| `epm-pbcs-business-concepts-api:GET:/applications/{application}/businessconcepts/{conceptIdOrCode}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/{conceptIdOrCode}`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1{conceptIdOrCode}/get) | Get a Business Concept. |
| `epm-pbcs-business-concepts-api:PUT:/applications/{application}/businessconcepts/{conceptIdOrCode}` | [PUT `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/{conceptIdOrCode}`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1{conceptIdOrCode}/put) | Update a Business Concept. |
| `epm-pbcs-business-concepts-api:POST:/applications/{application}/businessconcepts/{conceptIdOrCode}` | [POST `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/{conceptIdOrCode}`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1{conceptIdOrCode}/post) | Partially update a Business Concept. |
| `epm-pbcs-business-concepts-api:DELETE:/applications/{application}/businessconcepts/{conceptIdOrCode}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}/businessconcepts/{conceptIdOrCode}`](epm-pbcs-business-concepts-api.yaml#/paths/~1applications~1{application}~1businessconcepts~1{conceptIdOrCode}/delete) | Delete a Business Concept. |

## PBCS Calculation Manager Artifacts API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-calcmgr-artifacts-api:GET:/applications/{application}/calcmanager/rules` | [GET `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules/get) | List Calculation Manager rule packages |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rules` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules/post) | Create a Calculation Manager rule package |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rules/validate` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules/validate`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules~1validate/post) | Validate a rule package payload |
| `epm-pbcs-calcmgr-artifacts-api:GET:/applications/{application}/calcmanager/rules/{idorname}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules/{idorname}`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules~1{idorname}/get) | Retrieve a Calculation Manager rule package |
| `epm-pbcs-calcmgr-artifacts-api:PUT:/applications/{application}/calcmanager/rules/{idorname}` | [PUT `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules/{idorname}`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules~1{idorname}/put) | Replace a Calculation Manager rule package |
| `epm-pbcs-calcmgr-artifacts-api:DELETE:/applications/{application}/calcmanager/rules/{idorname}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules/{idorname}`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules~1{idorname}/delete) | Delete a Calculation Manager rule |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rules/{idorname}/validate` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules/{idorname}/validate`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules~1{idorname}~1validate/post) | Validate an existing rule package by id or name |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rules/{idorname}/deploy` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rules/{idorname}/deploy`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rules~1{idorname}~1deploy/post) | Deploy an existing rule package to Planning |
| `epm-pbcs-calcmgr-artifacts-api:GET:/applications/{application}/calcmanager/rulesets` | [GET `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets/get) | List Calculation Manager ruleset packages |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rulesets` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets/post) | Create a Calculation Manager ruleset package |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rulesets/validate` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets/validate`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets~1validate/post) | Validate a ruleset package payload |
| `epm-pbcs-calcmgr-artifacts-api:GET:/applications/{application}/calcmanager/rulesets/{idorname}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets/{idorname}`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets~1{idorname}/get) | Retrieve a Calculation Manager ruleset package |
| `epm-pbcs-calcmgr-artifacts-api:PUT:/applications/{application}/calcmanager/rulesets/{idorname}` | [PUT `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets/{idorname}`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets~1{idorname}/put) | Replace a Calculation Manager ruleset package |
| `epm-pbcs-calcmgr-artifacts-api:DELETE:/applications/{application}/calcmanager/rulesets/{idorname}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets/{idorname}`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets~1{idorname}/delete) | Delete a Calculation Manager ruleset |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rulesets/{idorname}/validate` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets/{idorname}/validate`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets~1{idorname}~1validate/post) | Validate an existing ruleset package by id or name |
| `epm-pbcs-calcmgr-artifacts-api:POST:/applications/{application}/calcmanager/rulesets/{idorname}/deploy` | [POST `/HyperionPlanning/rest/v3/applications/{application}/calcmanager/rulesets/{idorname}/deploy`](epm-pbcs-calcmgr-artifacts-api.yaml#/paths/~1applications~1{application}~1calcmanager~1rulesets~1{idorname}~1deploy/post) | Deploy an existing ruleset package to Planning |

## Oracle EPM PBCS - Create Application

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-createapplication-api:POST:/applications` | [POST `/HyperionPlanning/rest/v3/applications`](epm-pbcs-createapplication-api.yaml#/paths/~1applications/post) | Create a Planning application |

## Oracle EPM PBCS - Delete Application

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-deleteapplication-api:DELETE:/applications/{application}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}`](epm-pbcs-deleteapplication-api.yaml#/paths/~1applications~1{application}/delete) | Delete the specified Planning application |

## Oracle EPM PBCS Dimension Member Hierarchy API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-dimension-api:GET:/applications/{appname}/plantypes/{plantype}/dimensions/{dimname}` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/dimensions/{dimname}`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1dimensions~1{dimname}/get) | Get a dimension and its immediate child members |
| `epm-pbcs-dimension-api:POST:/applications/{appname}/plantypes/{plantype}/dimensions/{dimname}/members/batch` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/dimensions/{dimname}/members/batch`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1dimensions~1{dimname}~1members~1batch/post) | Create, update, reposition, or delete members in a batch |
| `epm-pbcs-dimension-api:POST:/applications/{appname}/plantypes/{plantype}/dimensions/{dimname}/memberselectionmembers` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/dimensions/{dimname}/memberselectionmembers`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1dimensions~1{dimname}~1memberselectionmembers/post) | Evaluate member selection members |
| `epm-pbcs-dimension-api:PATCH:/applications/{appname}/plantypes/{plantype}/dimensions/{id}` | [PATCH `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/dimensions/{id}`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1dimensions~1{id}/patch) | Update a dimension for an application plan type |
| `epm-pbcs-dimension-api:POST:/applications/{appname}/dimensions` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/dimensions`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1dimensions/post) | Create a dimension at the application level |
| `epm-pbcs-dimension-api:PATCH:/applications/{appname}/dimensions/{id}` | [PATCH `/HyperionPlanning/rest/v3/applications/{appname}/dimensions/{id}`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1dimensions~1{id}/patch) | Update a dimension at the application level |
| `epm-pbcs-dimension-api:POST:/applications/{appname}/dimensions/{dimname}/members` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/dimensions/{dimname}/members`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1dimensions~1{dimname}~1members/post) | Create a dynamic child member in a dimension |
| `epm-pbcs-dimension-api:GET:/applications/{appname}/dimensions/{dimname}/members/{membername}` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/dimensions/{dimname}/members/{membername}`](epm-pbcs-dimension-api.yaml#/paths/~1applications~1{appname}~1dimensions~1{dimname}~1members~1{membername}/get) | Get a member within a dimension |

## Oracle EPM PBCS Dimensions API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-dimensions-api:GET:/applications/{appname}/plantypes/{plantype}/dimensions` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/dimensions`](epm-pbcs-dimensions-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1dimensions/get) | List dimensions for an application plan type |
| `epm-pbcs-dimensions-api:POST:/applications/{appname}/plantypes/{plantype}/dimensions` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/dimensions`](epm-pbcs-dimensions-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1dimensions/post) | Create a dimension for an application plan type |
| `epm-pbcs-dimensions-api:POST:/applications/{appname}/dimensions` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/dimensions`](epm-pbcs-dimensions-api.yaml#/paths/~1applications~1{appname}~1dimensions/post) | Create a dimension at the application level |
| `epm-pbcs-dimensions-api:POST:/applications/{appname}/members/action/search` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/members/action/search`](epm-pbcs-dimensions-api.yaml#/paths/~1applications~1{appname}~1members~1action~1search/post) | Search secured members across dimensions |

## Oracle EPM PBCS Insights API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-insights-api:POST:/applications/{application}/insights` | [POST `/HyperionPlanning/rest/v3/applications/{application}/insights`](epm-pbcs-insights-api.yaml#/paths/~1applications~1{application}~1insights/post) | Get insights for a Planning cube data slice |
| `epm-pbcs-insights-api:GET:/applications/{application}/insights/{insightId}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/insights/{insightId}`](epm-pbcs-insights-api.yaml#/paths/~1applications~1{application}~1insights~1{insightId}/get) | Get Insight details |
| `epm-pbcs-insights-api:POST:/applications/{application}/insights/{insightId}/action/analyze` | [POST `/HyperionPlanning/rest/v3/applications/{application}/insights/{insightId}/action/analyze`](epm-pbcs-insights-api.yaml#/paths/~1applications~1{application}~1insights~1{insightId}~1action~1analyze/post) | Execute Insight Analysis |
| `epm-pbcs-insights-api:POST:/applications/{application}/insights/summary` | [POST `/HyperionPlanning/rest/v3/applications/{application}/insights/summary`](epm-pbcs-insights-api.yaml#/paths/~1applications~1{application}~1insights~1summary/post) | Get an insight summary |

## Oracle EPM PBCS IPM Calendar API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-ipm-calendar-api:POST:/applications/{application}/ipm/calendars` | [POST `/HyperionPlanning/rest/v3/applications/{application}/ipm/calendars`](epm-pbcs-ipm-calendar-api.yaml#/paths/~1applications~1{application}~1ipm~1calendars/post) | Create an IPM calendar |
| `epm-pbcs-ipm-calendar-api:GET:/applications/{application}/ipm/calendars/{calendarUuid}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/ipm/calendars/{calendarUuid}`](epm-pbcs-ipm-calendar-api.yaml#/paths/~1applications~1{application}~1ipm~1calendars~1{calendarUuid}/get) | Get an IPM calendar by UUID |

## Oracle EPM PBCS Jobs API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-jobs-api:POST:/applications/{application}/jobs` | [POST `/HyperionPlanning/rest/v3/applications/{application}/jobs`](epm-pbcs-jobs-api.yaml#/paths/~1applications~1{application}~1jobs/post) | Execute an asynchronous Planning job |
| `epm-pbcs-jobs-api:GET:/applications/{application}/jobdefinitions` | [GET `/HyperionPlanning/rest/v3/applications/{application}/jobdefinitions`](epm-pbcs-jobs-api.yaml#/paths/~1applications~1{application}~1jobdefinitions/get) | List available job definitions |
| `epm-pbcs-jobs-api:GET:/applications/{application}/jobs/{jobIdentifier}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/jobs/{jobIdentifier}`](epm-pbcs-jobs-api.yaml#/paths/~1applications~1{application}~1jobs~1{jobIdentifier}/get) | Get job execution status |
| `epm-pbcs-jobs-api:GET:/applications/{application}/jobs/{jobIdentifier}/details` | [GET `/HyperionPlanning/rest/v3/applications/{application}/jobs/{jobIdentifier}/details`](epm-pbcs-jobs-api.yaml#/paths/~1applications~1{application}~1jobs~1{jobIdentifier}~1details/get) | Get job execution details |
| `epm-pbcs-jobs-api:GET:/applications/{application}/jobs/{jobIdentifier}/childjobs/{childJobIdentifier}/details` | [GET `/HyperionPlanning/rest/v3/applications/{application}/jobs/{jobIdentifier}/childjobs/{childJobIdentifier}/details`](epm-pbcs-jobs-api.yaml#/paths/~1applications~1{application}~1jobs~1{jobIdentifier}~1childjobs~1{childJobIdentifier}~1details/get) | Get child-job execution details |

## Oracle EPM PBCS Objects API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-objects-api:GET:/applications/{application}/objects/{id}/businessconceptassociations` | [GET `/HyperionPlanning/rest/v3/applications/{application}/objects/{id}/businessconceptassociations`](epm-pbcs-objects-api.yaml#/paths/~1applications~1{application}~1objects~1{id}~1businessconceptassociations/get) | List object Business Concept associations. |
| `epm-pbcs-objects-api:PUT:/applications/{application}/objects/{id}/businessconceptassociations` | [PUT `/HyperionPlanning/rest/v3/applications/{application}/objects/{id}/businessconceptassociations`](epm-pbcs-objects-api.yaml#/paths/~1applications~1{application}~1objects~1{id}~1businessconceptassociations/put) | Replace object Business Concept associations. |
| `epm-pbcs-objects-api:POST:/applications/{application}/objects/{id}/businessconceptassociations` | [POST `/HyperionPlanning/rest/v3/applications/{application}/objects/{id}/businessconceptassociations`](epm-pbcs-objects-api.yaml#/paths/~1applications~1{application}~1objects~1{id}~1businessconceptassociations/post) | Add or update object Business Concept associations. |
| `epm-pbcs-objects-api:POST:/applications/{application}/objects/{id}/businessconceptassociations/action/delete` | [POST `/HyperionPlanning/rest/v3/applications/{application}/objects/{id}/businessconceptassociations/action/delete`](epm-pbcs-objects-api.yaml#/paths/~1applications~1{application}~1objects~1{id}~1businessconceptassociations~1action~1delete/post) | Delete object Business Concept associations. |
| `epm-pbcs-objects-api:GET:/applications/{application}/objects` | [GET `/HyperionPlanning/rest/v3/applications/{application}/objects`](epm-pbcs-objects-api.yaml#/paths/~1applications~1{application}~1objects/get) | Search objects. |

## Oracle EPM PBCS Planning Units API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-planning-units-api:POST:/applications/{application}/planningunits` | [POST `/HyperionPlanning/rest/v3/applications/{application}/planningunits`](epm-pbcs-planning-units-api.yaml#/paths/~1applications~1{application}~1planningunits/post) | List planning units |
| `epm-pbcs-planning-units-api:GET:/applications/{application}/planningunit/{puIdentifier}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/planningunit/{puIdentifier}`](epm-pbcs-planning-units-api.yaml#/paths/~1applications~1{application}~1planningunit~1{puIdentifier}/get) | Get a planning unit |
| `epm-pbcs-planning-units-api:GET:/applications/{application}/planningunits/{puIdentifier}/historyandannotations` | [GET `/HyperionPlanning/rest/v3/applications/{application}/planningunits/{puIdentifier}/historyandannotations`](epm-pbcs-planning-units-api.yaml#/paths/~1applications~1{application}~1planningunits~1{puIdentifier}~1historyandannotations/get) | Get planning-unit history and annotations |
| `epm-pbcs-planning-units-api:GET:/applications/{application}/planningunits/{puIdentifier}/promotionpath` | [GET `/HyperionPlanning/rest/v3/applications/{application}/planningunits/{puIdentifier}/promotionpath`](epm-pbcs-planning-units-api.yaml#/paths/~1applications~1{application}~1planningunits~1{puIdentifier}~1promotionpath/get) | Get a planning-unit promotion path |
| `epm-pbcs-planning-units-api:POST:/applications/{application}/planningunits/{puhIdentifier}/actions` | [POST `/HyperionPlanning/rest/v3/applications/{application}/planningunits/{puhIdentifier}/actions`](epm-pbcs-planning-units-api.yaml#/paths/~1applications~1{application}~1planningunits~1{puhIdentifier}~1actions/post) | Apply an approval action |
| `epm-pbcs-planning-units-api:POST:/applications/{application}/planningunits/{puhIdentifier}/availableactions` | [POST `/HyperionPlanning/rest/v3/applications/{application}/planningunits/{puhIdentifier}/availableactions`](epm-pbcs-planning-units-api.yaml#/paths/~1applications~1{application}~1planningunits~1{puhIdentifier}~1availableactions/post) | Get available approval actions |

## Oracle EPM PBCS Plan Types API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-plantypes-api:GET:/applications/{appname}/plantypes` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/plantypes`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{appname}~1plantypes/get) | Get plan types for the specified application |
| `epm-pbcs-plantypes-api:POST:/applications/{appname}/plantypes` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{appname}~1plantypes/post) | Create a plan type in the specified application |
| `epm-pbcs-plantypes-api:GET:/applications/{appname}/plantypes/{plantype}` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}/get) | Get a single plan type |
| `epm-pbcs-plantypes-api:POST:/applications/{appname}/plantypes/{plantype}/exportdata` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/exportdata`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1exportdata/post) | Export ad hoc data slice |
| `epm-pbcs-plantypes-api:POST:/applications/{appname}/plantypes/{plantype}/exportdataslice` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/exportdataslice`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1exportdataslice/post) | Export a data slice |
| `epm-pbcs-plantypes-api:POST:/applications/{appname}/plantypes/{plantype}/importdataslice` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/importdataslice`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1importdataslice/post) | Import a data slice |
| `epm-pbcs-plantypes-api:POST:/applications/{appname}/plantypes/{plantype}/exportmdxdata` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/plantypes/{plantype}/exportmdxdata`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{appname}~1plantypes~1{plantype}~1exportmdxdata/post) | Export custom MDX query data |
| `epm-pbcs-plantypes-api:POST:/applications/{application}/plantypes/{plantype}/cleardataslice` | [POST `/HyperionPlanning/rest/v3/applications/{application}/plantypes/{plantype}/cleardataslice`](epm-pbcs-plantypes-api.yaml#/paths/~1applications~1{application}~1plantypes~1{plantype}~1cleardataslice/post) | Clear a data slice |

## Oracle EPM PBCS Semantic Foundation API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-semantic-foundation-api:POST:/applications/{application}/semanticfoundation/pov` | [POST `/HyperionPlanning/rest/v3/applications/{application}/semanticfoundation/pov`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticfoundation~1pov/post) | Resolve an evidence-backed semantic point of view. |
| `epm-pbcs-semantic-foundation-api:GET:/applications/{application}/semanticfoundation/context` | [GET `/HyperionPlanning/rest/v3/applications/{application}/semanticfoundation/context`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticfoundation~1context/get) | Retrieve live Semantic Foundation context. |
| `epm-pbcs-semantic-foundation-api:POST:/applications/{application}/semanticfoundation/forms/action/findbyslices` | [POST `/HyperionPlanning/rest/v3/applications/{application}/semanticfoundation/forms/action/findbyslices`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticfoundation~1forms~1action~1findbyslices/post) | Find readable forms that contain correlated member slices. |
| `epm-pbcs-semantic-foundation-api:GET:/applications/{application}/semanticcontextintersections` | [GET `/HyperionPlanning/rest/v3/applications/{application}/semanticcontextintersections`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticcontextintersections/get) | List Semantic Context Intersections. |
| `epm-pbcs-semantic-foundation-api:POST:/applications/{application}/semanticcontextintersections` | [POST `/HyperionPlanning/rest/v3/applications/{application}/semanticcontextintersections`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticcontextintersections/post) | Create a Semantic Context Intersection. |
| `epm-pbcs-semantic-foundation-api:GET:/applications/{application}/semanticcontextintersections/{intersectionId}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/semanticcontextintersections/{intersectionId}`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticcontextintersections~1{intersectionId}/get) | Get a Semantic Context Intersection. |
| `epm-pbcs-semantic-foundation-api:PUT:/applications/{application}/semanticcontextintersections/{intersectionId}` | [PUT `/HyperionPlanning/rest/v3/applications/{application}/semanticcontextintersections/{intersectionId}`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticcontextintersections~1{intersectionId}/put) | Replace a Semantic Context Intersection. |
| `epm-pbcs-semantic-foundation-api:DELETE:/applications/{application}/semanticcontextintersections/{intersectionId}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}/semanticcontextintersections/{intersectionId}`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticcontextintersections~1{intersectionId}/delete) | Delete a Semantic Context Intersection. |
| `epm-pbcs-semantic-foundation-api:POST:/applications/{application}/semanticfoundation/workbooks/action/export` | [POST `/HyperionPlanning/rest/v3/applications/{application}/semanticfoundation/workbooks/action/export`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticfoundation~1workbooks~1action~1export/post) | Export governed semantic metadata to a Planning Outbox workbook. |
| `epm-pbcs-semantic-foundation-api:POST:/applications/{application}/semanticfoundation/workbooks/action/import` | [POST `/HyperionPlanning/rest/v3/applications/{application}/semanticfoundation/workbooks/action/import`](epm-pbcs-semantic-foundation-api.yaml#/paths/~1applications~1{application}~1semanticfoundation~1workbooks~1action~1import/post) | Validate or import governed semantic metadata from a Planning Inbox workbook. |

## Oracle EPM PBCS Service Connections API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-service-connections-api:GET:/v2/applications/{application}/connections` | [GET `/HyperionPlanning/rest/epm/v2/applications/{application}/connections`](epm-pbcs-service-connections-api.yaml#/paths/~1v2~1applications~1{application}~1connections/get) | Retrieve all service connections |
| `epm-pbcs-service-connections-api:POST:/v2/applications/{application}/connections` | [POST `/HyperionPlanning/rest/epm/v2/applications/{application}/connections`](epm-pbcs-service-connections-api.yaml#/paths/~1v2~1applications~1{application}~1connections/post) | Create a service connection |
| `epm-pbcs-service-connections-api:GET:/v2/applications/{application}/connections/{connectionRef}` | [GET `/HyperionPlanning/rest/epm/v2/applications/{application}/connections/{connectionRef}`](epm-pbcs-service-connections-api.yaml#/paths/~1v2~1applications~1{application}~1connections~1{connectionRef}/get) | Retrieve a service connection |
| `epm-pbcs-service-connections-api:PUT:/v2/applications/{application}/connections/{connectionRef}` | [PUT `/HyperionPlanning/rest/epm/v2/applications/{application}/connections/{connectionRef}`](epm-pbcs-service-connections-api.yaml#/paths/~1v2~1applications~1{application}~1connections~1{connectionRef}/put) | Update a service connection |
| `epm-pbcs-service-connections-api:DELETE:/v2/applications/{application}/connections/{connectionRef}` | [DELETE `/HyperionPlanning/rest/epm/v2/applications/{application}/connections/{connectionRef}`](epm-pbcs-service-connections-api.yaml#/paths/~1v2~1applications~1{application}~1connections~1{connectionRef}/delete) | Delete a service connection |

## Oracle EPM PBCS Signals API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-signals-api:POST:/applications/{application}/signals/definitions` | [POST `/HyperionPlanning/rest/v3/applications/{application}/signals/definitions`](epm-pbcs-signals-api.yaml#/paths/~1applications~1{application}~1signals~1definitions/post) | Create a Signal Job Definition |
| `epm-pbcs-signals-api:GET:/applications/{application}/signals/types` | [GET `/HyperionPlanning/rest/v3/applications/{application}/signals/types`](epm-pbcs-signals-api.yaml#/paths/~1applications~1{application}~1signals~1types/get) | List Signal types |
| `epm-pbcs-signals-api:POST:/applications/{application}/signals` | [POST `/HyperionPlanning/rest/v3/applications/{application}/signals`](epm-pbcs-signals-api.yaml#/paths/~1applications~1{application}~1signals/post) | List Signals |
| `epm-pbcs-signals-api:GET:/applications/{application}/signals/{signalId}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/signals/{signalId}`](epm-pbcs-signals-api.yaml#/paths/~1applications~1{application}~1signals~1{signalId}/get) | Get Signal Detail |
| `epm-pbcs-signals-api:POST:/applications/{application}/signals/{signalId}/action/updatestatus` | [POST `/HyperionPlanning/rest/v3/applications/{application}/signals/{signalId}/action/updatestatus`](epm-pbcs-signals-api.yaml#/paths/~1applications~1{application}~1signals~1{signalId}~1action~1updatestatus/post) | Update Signal status |

## Oracle EPM PBCS Substitution Variables API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-substitution-variables-api:GET:/applications/{application}/substitutionvariables` | [GET `/HyperionPlanning/rest/v3/applications/{application}/substitutionvariables`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1substitutionvariables/get) | List application substitution variables |
| `epm-pbcs-substitution-variables-api:POST:/applications/{application}/substitutionvariables` | [POST `/HyperionPlanning/rest/v3/applications/{application}/substitutionvariables`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1substitutionvariables/post) | Create or update application substitution variables |
| `epm-pbcs-substitution-variables-api:GET:/applications/{application}/substitutionvariables/{name}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/substitutionvariables/{name}`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1substitutionvariables~1{name}/get) | Get a application substitution variable |
| `epm-pbcs-substitution-variables-api:DELETE:/applications/{application}/substitutionvariables/{name}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}/substitutionvariables/{name}`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1substitutionvariables~1{name}/delete) | Delete a application substitution variable |
| `epm-pbcs-substitution-variables-api:GET:/applications/{application}/plantypes/{plantype}/substitutionvariables` | [GET `/HyperionPlanning/rest/v3/applications/{application}/plantypes/{plantype}/substitutionvariables`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1plantypes~1{plantype}~1substitutionvariables/get) | List cube substitution variables |
| `epm-pbcs-substitution-variables-api:POST:/applications/{application}/plantypes/{plantype}/substitutionvariables` | [POST `/HyperionPlanning/rest/v3/applications/{application}/plantypes/{plantype}/substitutionvariables`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1plantypes~1{plantype}~1substitutionvariables/post) | Create or update cube substitution variables |
| `epm-pbcs-substitution-variables-api:GET:/applications/{application}/plantypes/{plantype}/substitutionvariables/{name}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/plantypes/{plantype}/substitutionvariables/{name}`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1plantypes~1{plantype}~1substitutionvariables~1{name}/get) | Get a cube substitution variable |
| `epm-pbcs-substitution-variables-api:DELETE:/applications/{application}/plantypes/{plantype}/substitutionvariables/{name}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}/plantypes/{plantype}/substitutionvariables/{name}`](epm-pbcs-substitution-variables-api.yaml#/paths/~1applications~1{application}~1plantypes~1{plantype}~1substitutionvariables~1{name}/delete) | Delete a cube substitution variable |

## Oracle EPM PBCS - User Preferences

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-user-preferences-api:GET:/applications/{appname}/me/preferences` | [GET `/HyperionPlanning/rest/v3/applications/{appname}/me/preferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{appname}~1me~1preferences/get) | Get user preferences for the current user |
| `epm-pbcs-user-preferences-api:POST:/applications/{appname}/me/preferences` | [POST `/HyperionPlanning/rest/v3/applications/{appname}/me/preferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{appname}~1me~1preferences/post) | Save user preferences for the current user |
| `epm-pbcs-user-preferences-api:GET:/applications/{application}/userpreferences` | [GET `/HyperionPlanning/rest/v3/applications/{application}/userpreferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{application}~1userpreferences/get) | Get effective user formatting preferences |
| `epm-pbcs-user-preferences-api:GET:/applications/{application}/me/stickypreferences` | [GET `/HyperionPlanning/rest/v3/applications/{application}/me/stickypreferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{application}~1me~1stickypreferences/get) | Get current user sticky preferences |
| `epm-pbcs-user-preferences-api:POST:/applications/{application}/me/stickypreferences` | [POST `/HyperionPlanning/rest/v3/applications/{application}/me/stickypreferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{application}~1me~1stickypreferences/post) | Update current user sticky preferences |
| `epm-pbcs-user-preferences-api:GET:/applications/{application}/users/{username}/stickypreferences` | [GET `/HyperionPlanning/rest/v3/applications/{application}/users/{username}/stickypreferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{application}~1users~1{username}~1stickypreferences/get) | Get named user sticky preferences |
| `epm-pbcs-user-preferences-api:POST:/applications/{application}/users/{username}/stickypreferences` | [POST `/HyperionPlanning/rest/v3/applications/{application}/users/{username}/stickypreferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{application}~1users~1{username}~1stickypreferences/post) | Update named user sticky preferences |
| `epm-pbcs-user-preferences-api:GET:/applications/{application}/users/{username}/preferences` | [GET `/HyperionPlanning/rest/v3/applications/{application}/users/{username}/preferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{application}~1users~1{username}~1preferences/get) | Get a named user's preferences |
| `epm-pbcs-user-preferences-api:POST:/applications/{application}/users/{username}/preferences` | [POST `/HyperionPlanning/rest/v3/applications/{application}/users/{username}/preferences`](epm-pbcs-user-preferences-api.yaml#/paths/~1applications~1{application}~1users~1{username}~1preferences/post) | Update a named user's preferences |

## Oracle EPM PBCS User Variable Definitions API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-user-variable-definitions-api:GET:/rest/v3/applications/{application}/uservariables` | [GET `/HyperionPlanning/rest/v3/applications/{application}/uservariables`](epm-pbcs-user-variable-definitions-api.yaml#/paths/~1rest~1v3~1applications~1{application}~1uservariables/get) | Get user variable definitions |
| `epm-pbcs-user-variable-definitions-api:POST:/rest/v3/applications/{application}/uservariables` | [POST `/HyperionPlanning/rest/v3/applications/{application}/uservariables`](epm-pbcs-user-variable-definitions-api.yaml#/paths/~1rest~1v3~1applications~1{application}~1uservariables/post) | Create or update user variable definitions |
| `epm-pbcs-user-variable-definitions-api:GET:/rest/v3/applications/{application}/uservariables/{id}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/uservariables/{id}`](epm-pbcs-user-variable-definitions-api.yaml#/paths/~1rest~1v3~1applications~1{application}~1uservariables~1{id}/get) | Get a user variable definition by id |
| `epm-pbcs-user-variable-definitions-api:DELETE:/rest/v3/applications/{application}/uservariables/{id}` | [DELETE `/HyperionPlanning/rest/v3/applications/{application}/uservariables/{id}`](epm-pbcs-user-variable-definitions-api.yaml#/paths/~1rest~1v3~1applications~1{application}~1uservariables~1{id}/delete) | Delete a user variable definition by id |

## Oracle EPM PBCS User Variable Values API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-user-variable-values-api:GET:/applications/{application}/uservariablevalues` | [GET `/HyperionPlanning/rest/v3/applications/{application}/uservariablevalues`](epm-pbcs-user-variable-values-api.yaml#/paths/~1applications~1{application}~1uservariablevalues/get) | List user variable values |
| `epm-pbcs-user-variable-values-api:POST:/applications/{application}/uservariablevalues` | [POST `/HyperionPlanning/rest/v3/applications/{application}/uservariablevalues`](epm-pbcs-user-variable-values-api.yaml#/paths/~1applications~1{application}~1uservariablevalues/post) | Update user variable values |
| `epm-pbcs-user-variable-values-api:GET:/applications/{application}/uservariablevalues/{variableName}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/uservariablevalues/{variableName}`](epm-pbcs-user-variable-values-api.yaml#/paths/~1applications~1{application}~1uservariablevalues~1{variableName}/get) | Get values for a user variable |

## Oracle EPM PBCS Users and POV API

| Key | Method and full path | Summary |
| --- | --- | --- |
| `epm-pbcs-users-api:GET:/applications/{application}/me` | [GET `/HyperionPlanning/rest/v3/applications/{application}/me`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1me/get) | Get current user profile |
| `epm-pbcs-users-api:GET:/applications/{application}/me/pov` | [GET `/HyperionPlanning/rest/v3/applications/{application}/me/pov`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1me~1pov/get) | Retrieve current user POV |
| `epm-pbcs-users-api:POST:/applications/{application}/me/pov` | [POST `/HyperionPlanning/rest/v3/applications/{application}/me/pov`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1me~1pov/post) | Merge current user POV |
| `epm-pbcs-users-api:PUT:/applications/{application}/me/pov` | [PUT `/HyperionPlanning/rest/v3/applications/{application}/me/pov`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1me~1pov/put) | Replace current user POV |
| `epm-pbcs-users-api:GET:/applications/{application}/users/{username}` | [GET `/HyperionPlanning/rest/v3/applications/{application}/users/{username}`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1users~1{username}/get) | Get a named user profile |
| `epm-pbcs-users-api:GET:/applications/{application}/users/{username}/pov` | [GET `/HyperionPlanning/rest/v3/applications/{application}/users/{username}/pov`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1users~1{username}~1pov/get) | Retrieve named user POV |
| `epm-pbcs-users-api:POST:/applications/{application}/users/{username}/pov` | [POST `/HyperionPlanning/rest/v3/applications/{application}/users/{username}/pov`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1users~1{username}~1pov/post) | Merge named user POV |
| `epm-pbcs-users-api:PUT:/applications/{application}/users/{username}/pov` | [PUT `/HyperionPlanning/rest/v3/applications/{application}/users/{username}/pov`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1users~1{username}~1pov/put) | Replace named user POV |
| `epm-pbcs-users-api:GET:/applications/{application}/users/{userId}/photo` | [GET `/HyperionPlanning/rest/v3/applications/{application}/users/{userId}/photo`](epm-pbcs-users-api.yaml#/paths/~1applications~1{application}~1users~1{userId}~1photo/get) | Get a planning-unit owner photo |

