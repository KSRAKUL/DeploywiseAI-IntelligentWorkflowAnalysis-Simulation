import { Stage, StageType, WhatIfOperation } from "../types";

/**
 * Plans the smallest set of changes that satisfies the workflow rules (R01-R10).
 *
 * A gate only counts when it is an ancestor of the production deploy, so every gate is wired
 * in front of the first later-phase stage instead of merely being added to the workflow.
 */

type GateType =
  | "unit_test"
  | "dependency_check"
  | "security_scan"
  | "staging_deploy"
  | "staging_validation"
  | "approval"
  | "rollback_plan"
  | "monitoring_check";

// Order in which gates must run before production. Tests share the first position.
const GATE_RANK: Partial<Record<StageType, number>> = {
  unit_test: 1,
  integration_test: 1,
  dependency_check: 2,
  security_scan: 3,
  staging_deploy: 4,
  staging_validation: 5,
  approval: 6,
  rollback_plan: 7,
  deploy_production: 8,
};

const GATE_TEMPLATES: Record<GateType, { id: string; name: string; owner: string }> = {
  unit_test: { id: "automated_tests", name: "Automated Tests", owner: "qa-team" },
  dependency_check: { id: "dependency_check", name: "Dependency Check", owner: "security-team" },
  security_scan: { id: "security_scan", name: "Security Scan", owner: "security-team" },
  staging_deploy: { id: "staging_deploy", name: "Deploy to Staging", owner: "platform-team" },
  staging_validation: { id: "staging_validation", name: "Staging Validation", owner: "qa-team" },
  approval: { id: "release_approval", name: "Release Approval", owner: "release-manager" },
  rollback_plan: { id: "rollback_plan", name: "Rollback Plan", owner: "sre-team" },
  monitoring_check: { id: "post_deploy_health_check", name: "Post-Deploy Health Check", owner: "sre-team" },
};

const DEFAULT_OWNER = "platform-team";
const TEST_TYPES: StageType[] = ["unit_test", "integration_test"];

interface RemediationOptions {
  dependenciesChanged?: boolean;
  /** Restrict the plan to these gates. By default every rule is addressed. */
  only?: GateType[];
}

const cloneStages = (stages: Stage[]): Stage[] =>
  stages.map((s) => ({ ...s, depends_on: [...s.depends_on] }));

function ancestorsOf(stages: Stage[], id: string): Set<string> {
  const byId = new Map(stages.map((s) => [s.id, s]));
  const seen = new Set<string>();
  const queue = [...(byId.get(id)?.depends_on ?? [])];
  while (queue.length > 0) {
    const current = queue.pop()!;
    if (seen.has(current) || !byId.has(current)) continue;
    seen.add(current);
    queue.push(...byId.get(current)!.depends_on);
  }
  return seen;
}

const isDescendant = (stages: Stage[], id: string, of: string) => ancestorsOf(stages, id).has(of);

function newStage(stages: Stage[], type: GateType, dependsOn: string[]): Stage {
  const template = GATE_TEMPLATES[type];
  let id = template.id;
  for (let n = 2; stages.some((s) => s.id === id); n += 1) id = `${template.id}_${n}`;
  return { id, name: template.name, type, owner: template.owner, depends_on: dependsOn };
}

/** Put a stage of the given type in front of the earliest later-phase stage leading to prod. */
function insertBeforeProduction(stages: Stage[], prod: Stage, type: GateType, reuse?: Stage) {
  const rank = GATE_RANK[type]!;
  const upstream = ancestorsOf(stages, prod.id);
  const later = stages.filter(
    (s) => s.id === prod.id || (upstream.has(s.id) && (GATE_RANK[s.type] ?? 0) > rank)
  );
  const targets = later.filter((s) => !later.some((o) => o.id !== s.id && isDescendant(stages, s.id, o.id)));
  const dependsOn = [...new Set(targets.flatMap((t) => t.depends_on))];

  let gate = reuse;
  if (gate) {
    gate.depends_on = dependsOn.filter((d) => d !== gate!.id);
  } else {
    gate = newStage(stages, type, dependsOn);
    stages.push(gate);
  }
  for (const target of targets) target.depends_on = [gate.id];
}

export function remediateStages(original: Stage[], options: RemediationOptions = {}): Stage[] {
  const stages = cloneStages(original);
  const wants = (type: GateType) => !options.only || options.only.includes(type);

  if (!options.only) {
    for (const stage of stages) {
      if (!stage.owner?.trim()) stage.owner = DEFAULT_OWNER;
      if (TEST_TYPES.includes(stage.type) && (stage.continue_on_failure || stage.skippable)) {
        stage.continue_on_failure = false;
        stage.skippable = false;
      }
    }
  }

  const productionIds = stages.filter((s) => s.type === "deploy_production").map((s) => s.id);
  for (const prodId of productionIds) {
    const prod = stages.find((s) => s.id === prodId)!;

    // R06: an approval that runs after the deployment moves in front of it
    if (wants("approval")) {
      const late = stages.filter((s) => s.type === "approval" && isDescendant(stages, s.id, prodId));
      for (const approval of late) {
        for (const child of stages.filter((s) => s.depends_on.includes(approval.id))) {
          child.depends_on = [
            ...new Set([...child.depends_on.filter((d) => d !== approval.id), ...approval.depends_on]),
          ];
        }
        approval.depends_on = [];
        insertBeforeProduction(stages, prod, "approval", approval);
      }
    }

    const isGuardedBy = (types: StageType[]) => {
      const upstream = ancestorsOf(stages, prodId);
      return stages.some((s) => upstream.has(s.id) && types.includes(s.type));
    };

    const required: [GateType, StageType[]][] = [
      ["unit_test", TEST_TYPES],
      ["dependency_check", ["dependency_check"]],
      ["security_scan", ["security_scan"]],
      ["staging_deploy", ["staging_deploy"]],
      ["staging_validation", ["staging_validation"]],
      ["approval", ["approval"]],
      ["rollback_plan", ["rollback_plan"]],
    ];
    for (const [type, satisfiedBy] of required) {
      if (!wants(type)) continue;
      if (type === "dependency_check" && !options.only && !options.dependenciesChanged) continue;
      if (isGuardedBy(satisfiedBy)) continue;
      // Prefer a stage that already exists but guards nothing over adding a duplicate
      const unused = stages.find(
        (s) =>
          satisfiedBy.includes(s.type) &&
          !productionIds.some((id) => isDescendant(stages, id, s.id) || isDescendant(stages, s.id, id))
      );
      insertBeforeProduction(stages, prod, type, unused);
    }

    // R10: validation is only meaningful after the staging deployment it verifies
    if (wants("staging_validation")) {
      const upstream = ancestorsOf(stages, prodId);
      const deploys = stages.filter((s) => upstream.has(s.id) && s.type === "staging_deploy");
      const validations = stages.filter((s) => upstream.has(s.id) && s.type === "staging_validation");
      for (const validation of validations) {
        if (deploys.some((d) => isDescendant(stages, validation.id, d.id))) continue;
        const deploy = deploys.find((d) => !isDescendant(stages, d.id, validation.id));
        if (deploy) {
          validation.depends_on.push(deploy.id);
        } else if (deploys.length > 0) {
          // Deploy currently waits for the validation: swap the two
          const first = deploys[0];
          first.depends_on = [
            ...new Set([...first.depends_on.filter((d) => d !== validation.id), ...validation.depends_on]),
          ];
          for (const child of stages.filter((s) => s.depends_on.includes(first.id))) {
            child.depends_on = child.depends_on.map((d) => (d === first.id ? validation.id : d));
          }
          validation.depends_on = [first.id];
        }
      }
    }

    // R07: monitoring runs after the deployment
    if (
      wants("monitoring_check") &&
      !stages.some((s) => s.type === "monitoring_check" && isDescendant(stages, s.id, prodId))
    ) {
      stages.push(newStage(stages, "monitoring_check", [prodId]));
    }
  }

  return stages;
}

/** Describe the difference between two stage lists as What-If operations. */
export function diffStages(before: Stage[], after: Stage[]): WhatIfOperation[] {
  const previous = new Map(before.map((s) => [s.id, s]));
  const remaining = new Set(after.map((s) => s.id));
  const operations: WhatIfOperation[] = [];

  for (const stage of before) {
    if (!remaining.has(stage.id)) operations.push({ operation: "remove_stage", stage_id: stage.id });
  }
  for (const stage of after) {
    const old = previous.get(stage.id);
    if (!old) {
      operations.push({ operation: "add_stage", stage });
      continue;
    }
    const updates: Record<string, unknown> = {};
    for (const key of Object.keys(stage) as (keyof Stage)[]) {
      if (JSON.stringify(stage[key]) !== JSON.stringify(old[key])) updates[key] = stage[key];
    }
    if (Object.keys(updates).length > 0) {
      operations.push({ operation: "update_stage", stage_id: stage.id, updates });
    }
  }
  return operations;
}

/** Apply queued operations locally, mirroring the backend simulation. */
export function applyOperations(original: Stage[], operations: WhatIfOperation[]): Stage[] {
  let stages = cloneStages(original);
  for (const op of operations) {
    if (op.operation === "add_stage" && op.stage && !stages.some((s) => s.id === op.stage!.id)) {
      stages.push(...cloneStages([op.stage]));
    } else if (op.operation === "remove_stage") {
      stages = stages
        .filter((s) => s.id !== op.stage_id)
        .map((s) => ({ ...s, depends_on: s.depends_on.filter((d) => d !== op.stage_id) }));
    } else if (op.operation === "update_stage") {
      stages = stages.map((s) => (s.id === op.stage_id ? { ...s, ...op.updates } : s));
    }
  }
  return stages;
}
