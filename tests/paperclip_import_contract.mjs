/** Exercise the pinned Paperclip import service with in-memory dependencies. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import path from "node:path";
import { promisify } from "node:util";

const DIGESTS = [
  "45f982382a50bf188c1afc7205398c072f1d9e7c605ef0ff8b58abe04343f88e",
  "32ef6b53adf0dd0d36d956811cd050b27c1aecf65311e19683a627bb4761ec86",
  "04ac34271f447d4a3df92621ed485c6d40f550e2af2537459fbc1374bf856509",
  "3f37a1d861f4272bdbc9cae9c272756106f4e354c4496d5ecb90a321a4456fb9",
  "1b0ffb0cbcb0ad7707d84de8bc2f812bce2d699531178c0061e507b11089a9f2",
];
const COMPANY = "synthetic-company";
const BOARD = "synthetic-board";
const ZEUS = { id: "synthetic-zeus", name: "fixture-1", status: "paused", reportsTo: null };
const ADAPTER = "codex_local";

function pinnedText(file, expectedDigest) {
  const bytes = readFileSync(file);
  assert.equal(createHash("sha256").update(bytes).digest("hex"), expectedDigest, "input SHA-256");
  return bytes.toString("utf8");
}

function useFixtureDependencies(source) {
  // Replace only the module boundary. The native implementations under test are unchanged.
  return source
    .replace(/^import\b[\s\S]*?\bfrom\s+"[^"\r\n]+";[ \t]*\r?$/gm, "")
    .replace(/^export (?=function\b)/gm, "");
}

function fixtureLoader(sources, dependencies) {
  const fixtureUrl = "paperclip-test:portability";
  const moduleSource = [
    "export function createService(bindings) {",
    "const { " + Object.keys(dependencies).join(", ") + " } = bindings;",
    ...sources.map(useFixtureDependencies),
    "return companyPortabilityService(Object.freeze({}));",
    "}",
  ].join("\n");
  return registerHooks({
    resolve(specifier, context, nextResolve) {
      assert.notEqual(context.parentURL, fixtureUrl, "upstream fixture must not resolve imports");
      if (specifier === fixtureUrl && context.parentURL === import.meta.url) {
        return { url: fixtureUrl, format: "module-typescript", shortCircuit: true };
      }
      return nextResolve(specifier, context);
    },
    load(url, context, nextLoad) {
      if (url === fixtureUrl) {
        return { source: moduleSource, format: "module-typescript", shortCircuit: true };
      }
      return nextLoad(url, context);
    },
  });
}

function isolation(files, existingAgents = [ZEUS]) {
  const agents = new Map(existingAgents.map((agent) => [agent.id, { ...agent }]));
  const grants = [];
  const memberships = [];
  const instructions = [];
  const creates = [];
  const updates = [];
  const empty = () => Object.freeze({});
  const dependencies = {
    path,
    promisify,
    structuredClone,
    execFile: () => { throw new Error("process execution is unavailable"); },
    process: Object.freeze({ env: Object.freeze({}) }),
    PERMISSION_KEYS: Object.freeze(["tasks:assign"]),
    AGENT_DEFAULT_MAX_CONCURRENT_RUNS: 1,
    unprocessable: (message) => new Error(message),
    notFound: (message) => new Error(message),
    forbidden: (message) => new Error(message),
    getConfiguredSecretProvider: () => "local_encrypted",
    companyService: () => ({
      getById: (id) => {
        assert.equal(id, COMPANY);
        return { id, name: "Synthetic company" };
      },
    }),
    agentService: () => ({
      list: (companyId) => {
        assert.equal(companyId, COMPANY);
        return Array.from(agents.values());
      },
      update: (id, patch) => {
        assert.notEqual(id, ZEUS.id);
        assert(agents.has(id));
        updates.push(id);
        const agent = { ...agents.get(id), ...patch };
        agents.set(id, agent);
        return agent;
      },
    }),
    accessService: () => ({
      ensureMembership: (companyId, kind, id, role, status) => {
        assert.equal(companyId, COMPANY);
        assert(agents.has(id));
        memberships.push({ id, kind, role, status });
      },
      setPrincipalPermission: (companyId, kind, id, key, allowed, by, scope) => {
        assert.equal(companyId, COMPANY);
        assert(agents.has(id));
        grants.push({ id, kind, key, allowed, by, scope });
      },
    }),
    agentInstructionsService: () => ({
      materializeManagedBundle: (agent, bundle) => {
        assert.equal(bundle["AGENTS.md"], "Synthetic instructions for identity review.");
        instructions.push(agent.id);
        return { adapterConfig: agent.adapterConfig };
      },
    }),
    companySkillService: () => ({
      listFull: () => [],
      importPackageFiles: (companyId, bundle) => {
        assert.equal(companyId, COMPANY);
        assert(Object.keys(bundle).every((file) => Object.hasOwn(files, file)));
        assert(Object.keys(bundle).every((file) => !file.startsWith("skills/")));
        return [];
      },
    }),
    projectService: () => ({ list: () => [] }),
    resolveNewAgentRunnerForCompany: (_db, companyId, { adapterType, adapterConfig }) => {
      assert.equal(companyId, COMPANY);
      assert.equal(adapterType, ADAPTER);
      return { adapterType, adapterConfig };
    },
    agentHarnessType: (adapterType) => adapterType,
    agentRunner: () => "legacy",
    findServerAdapter: (adapterType) => adapterType === ADAPTER,
    writePaperclipSkillSyncPreference: (config, skills) => {
      assert.equal(skills.length, 0);
      return config;
    },
    secretService: () => ({
      normalizeAdapterConfigForPersistence: (_company, config) => {
        assert.equal(config.env, undefined);
        return config;
      },
      syncEnvBindingsForTarget: (_company, target, env) => {
        assert.equal(env, undefined);
        assert(agents.has(target.targetId));
      },
    }),
    createAgentLifecycle: () => ({
      requestHire: (companyId, state, { createdByUserId }) => {
        assert.equal(companyId, COMPANY);
        assert.equal(createdByUserId, BOARD);
        const agent = { ...state, id: "synthetic-agent-" + (creates.length + 1) };
        assert(!Array.from(agents.values()).some((row) => row.name === agent.name));
        creates.push(agent);
        agents.set(agent.id, agent);
        return agent;
      },
    }),
    assetService: empty,
    issueService: empty,
    documentService: empty,
    workProductService: empty,
  };
  return { dependencies: Object.freeze(dependencies), agents, grants, memberships, instructions, creates, updates };
}

const requiredFlags = ["--permission", "--disallow-code-generation-from-strings"];
assert(requiredFlags.every((flag) => process.execArgv.includes(flag)), "permission flags required");
assert(process.execArgv.every((arg) => requiredFlags.includes(arg) || arg.startsWith("--allow-fs-read=")),
  "use only required flags and read permissions for the pinned sources, fixtures and test");
for (const permission of ["net", "child", "worker", "fs.write"]) {
  assert.equal(process.permission.has(permission), false);
}
const inputs = process.argv.slice(2);
assert.equal(inputs.length, DIGESTS.length, "supply service, URL-key and path sources, report and preview");
const [serviceSource, urlKeySource, pathSource, reportText, previewText] = inputs.map(
  (file, index) => pinnedText(file, DIGESTS[index]),
);
const report = JSON.parse(reportText);
const catalog = JSON.parse(previewText);
assert.equal(report.apply_allowed, false);
assert.equal(report.required_collision_strategy, "skip");
assert.equal(report.required_pause_automations, true);
assert.equal(report.candidate_sha256, catalog.candidate_sha256);

const input = {
  source: { type: "inline", files: report.portable_files },
  target: { mode: "existing_company", companyId: COMPANY },
  include: { company: false, agents: true, projects: false, issues: false, skills: false },
  collisionStrategy: report.required_collision_strategy,
};
const options = {
  mode: "agent_safe",
  sourceCompanyId: COMPANY,
  pauseAutomations: report.required_pause_automations,
};
const expectedNames = new Set(report.planned_creates);
const count = expectedNames.size;
assert.equal(count, 104);
assert.equal(catalog.agents.length, count + 1);
const lab = isolation(report.portable_files);
const loader = fixtureLoader([urlKeySource, pathSource, serviceSource], lab.dependencies);
const { createService } = await import("paperclip-test:portability");
const service = createService(lab.dependencies);
const firstPreview = await service.previewImport(input, options);
assert.equal(firstPreview.errors.length, 0);
assert.equal(firstPreview.warnings.length, 0);
assert.equal(firstPreview.plan.agentPlans.length, count);
assert.equal(new Set(firstPreview.plan.agentPlans.map((agent) => agent.plannedName)).size, count);
for (const agent of firstPreview.plan.agentPlans) {
  assert.equal(agent.action, "create");
  assert(expectedNames.has(agent.plannedName));
}
assert.equal(lab.creates.length + lab.updates.length + lab.grants.length + lab.memberships.length, 0);
const firstImport = await service.importBundle(input, BOARD, options);
assert.equal(firstImport.warnings.length, 0);
assert.equal(firstImport.agents.length, count);
assert(firstImport.agents.every((row) => row.action === "created"));
assert.equal(lab.creates.length, count);
assert.equal(lab.agents.size, count + 1);
assert.deepEqual(lab.agents.get(ZEUS.id), ZEUS);
assert.equal(lab.instructions.length, count);

const byName = new Map(Array.from(lab.agents.values(), (agent) => [agent.name, agent]));
byName.set("NLE-ZEUS-CEO", lab.agents.get(ZEUS.id));
for (const agent of catalog.agents) {
  if (agent.canonical_id === "NLE-ZEUS-CEO") continue;
  const created = byName.get(agent.canonical_id);
  assert.equal(created.reportsTo, byName.get(agent.reports_to).id);
  assert.equal(created.status, "paused");
  assert.equal(created.pauseReason, "import");
  assert(Number.isFinite(created.pausedAt.getTime()));
  assert.equal(created.runtimeConfig.heartbeat.enabled, false);
  assert.equal(created.budgetMonthlyCents, 0);
  assert.equal(created.adapterType, report.selection.adapter_id);
  assert.equal(created.adapterConfig.model, report.selection.model_id);
}
assert.equal(lab.grants.length, count);
assert.equal(lab.memberships.length, count);
assert.equal(new Set(lab.grants.map(({ id }) => id)).size, count);
assert(lab.grants.every(({ id, key, kind, allowed, by, scope }) =>
  id !== ZEUS.id && key === "tasks:assign" && kind === "agent" && allowed === true &&
  by === BOARD && scope === undefined));
assert.equal(new Set(lab.memberships.map(({ id }) => id)).size, count);
assert(lab.memberships.every(({ id, kind, role, status }) =>
  id !== ZEUS.id && kind === "agent" && role === "member" && status === "active"));

const updateCount = lab.updates.length;
const secondPreview = await service.previewImport(input, options);
assert.equal(secondPreview.errors.length, 0);
assert.equal(secondPreview.plan.agentPlans.length, count);
assert(secondPreview.plan.agentPlans.every((row) => row.action === "skip"));
const secondImport = await service.importBundle(input, BOARD, options);
assert.equal(secondImport.agents.length, count);
assert(secondImport.agents.every((row) => row.action === "skipped"));
assert.equal(lab.creates.length, count);
assert.equal(lab.updates.length, updateCount);
assert.equal(lab.grants.length, count);
assert.equal(lab.memberships.length, count);
assert.equal(lab.instructions.length, count);

const withoutPause = isolation(report.portable_files);
await createService(withoutPause.dependencies).importBundle(
  input, BOARD, { mode: "agent_safe", sourceCompanyId: COMPANY },
);
assert.equal(withoutPause.creates.length, count);
assert(withoutPause.creates.every((row) => row.status === "idle" && row.runtimeConfig.heartbeat.enabled === false));

const withoutZeus = isolation(report.portable_files, []);
const orphanPreview = await createService(withoutZeus.dependencies).previewImport(input, options);
assert.equal(orphanPreview.errors.length, 0);
const missingManagerWarnings = orphanPreview.warnings.filter(
  (warning) => warning.includes("existing manager slug fixture-1"),
);
assert.equal(missingManagerWarnings.length, 10);
assert.equal(withoutZeus.creates.length + withoutZeus.grants.length, 0);
loader.deregister();

console.log(JSON.stringify({
  scope: "SYNTHETIC_SERVICE_CONTRACT",
  preview_creates: firstPreview.plan.agentPlans.length,
  requested_paused: lab.creates.length,
  existing_zeus_preserved: true,
  manager_links_verified: lab.creates.length,
  native_tasks_assign: lab.grants.length,
  active_memberships_requested: lab.memberships.length,
  repeated_skips: secondImport.agents.length,
  new_creates_on_repeat: 0,
  requested_idle_without_pause: withoutPause.creates.length,
  missing_zeus_warnings: missingManagerWarnings.length,
  least_privilege_without_native_grants: "FAIL",
}));
