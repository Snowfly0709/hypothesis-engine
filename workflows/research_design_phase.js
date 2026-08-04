export const meta = {
  name: 'research-design-phase',
  description: 'Autonomous Stage-0 -> design-gate pipeline for ONE study: topic -> hypothesis gate -> design gate, ending at a frozen, gate-passed pre-registration + reproduced disjointness. The multi-hour batch is released separately by the coordinator.',
  whenToUse: 'Start a NEW population-health study from a mandate. Fully isolated per study (reads ONLY args + its own workspace; never another study or a prior workflow transcript).',
  phases: [
    { title: 'Stage-0 topic' },
    { title: 'Hypothesis gate' },
    { title: 'Design gate' },
    { title: 'Integrity' },
  ],
}

// ============================================================================
// ISOLATION: this template reads ONLY `args` (the mandate) + its own workspace.
// Each new topic = a fresh Workflow({name:'research-design-phase', args:{mandate,...}}).
// No cross-study context ever enters. (Zifeng's requirement.)
// ============================================================================
const M = args || {}
const WS = M.workspace            // e.g. '/path/to/studies/study_xxx'
const MANDATE = M.mandate         // the research mandate text (topic, population, lever, endpoint, predecessors to beat)
if (!WS || !MANDATE) throw new Error('args must include {workspace, mandate}')
const RUN = `cd ${WS} && bash run_env_qwen36.sh && ../.venv/bin/python`

// ---- structured-return schemas (keeps agent context small + validated) ----
const GATE_SCHEMA = { type:'object', required:['tally','aggregate','issues'], properties:{
  tally:{type:'object'}, aggregate:{enum:['PASS','REVISE','FAIL']},
  issues:{type:'array', items:{type:'object', required:['reviewer','verdict','points'], properties:{
    reviewer:{type:'number'}, verdict:{enum:['PASS','REVISE','FAIL']},
    points:{type:'array', items:{type:'string'}} }}} } }         // points = VERBATIM blocking_issues
const RECUR_SCHEMA = { type:'object', required:['fundamental','summary'], properties:{
  fundamental:{type:'boolean'}, recurs_across_rounds:{type:'boolean'},
  near_unanimous:{type:'boolean'}, summary:{type:'string'} } }

// ============================================================================
// GATE LOOP — DECISION 1 (fully autonomous): deterministic vote rule + <=3-round cap
//             decide; NO per-round human approval.
// DECISION 2 (auto-recurrence-detector): a recurrence judge HARD-STOPS the loop and
//             ESCALATES to the coordinator when the SAME substantive objection recurs
//             across rounds OR goes near-unanimous -> that is FUNDAMENTAL (roll back /
//             reframe), never advance-at-cap over it.
// vote rule: FAIL>=2 -> FAIL ; PASS>=5 -> PASS ; else REVISE.
// ============================================================================
async function runGate(gate, phaseTitle, buildOrFixPrompt) {
  const history = []
  for (let round = 1; round <= 3; round++) {
    const prior = history.at(-1)?.issues ?? 'none (first build)'
    // build (r1) or apply fixes (r2-3): fresh short-context agent, reads only WS files
    await agent(`${buildOrFixPrompt}\nWorkspace: ${WS}. Round ${round}. Address these prior blocking issues verbatim: ${JSON.stringify(prior)}. Keep drift-guard batch==pre-reg. Commit.`,
      { label:`${gate}:build:r${round}`, phase:phaseTitle })
    // run the gpt-5.6 panel, parse the verdict JSON, return VERBATIM reviewer points
    const res = await agent(`In ${WS} run the ${gate} gate panel: \`${RUN} run_panel.py ${gate} <the ${gate} payload json> gate_${gate}_round${round}.json\`. Then READ that JSON and return the tally + each REVISE/FAIL reviewer's blocking_issues QUOTED VERBATIM (never summarize — the coordinator cross-checks the JSON).`,
      { label:`${gate}:panel:r${round}`, phase:phaseTitle, schema:GATE_SCHEMA })
    if (!res) throw new Error(`${gate} panel died round ${round}`)
    history.push(res)
    const t = res.tally
    if ((t.PASS ?? 0) >= 5) return { gate, verdict:'PASS', round, history }
    // recurrence detector (>= round 2)
    if (round >= 2) {
      const r = await agent(`Recurrence judge for the ${gate} gate. Decide if the SAME substantive objection recurs across rounds, or goes near-unanimous this round (>= half the panel on one dimension/point). If so it is FUNDAMENTAL -> roll back / reframe, NOT a residual to advance over. Rounds so far: ${JSON.stringify(history)}.`,
        { label:`${gate}:recurrence:r${round}`, phase:phaseTitle, schema:RECUR_SCHEMA })
      if (r?.fundamental) return { gate, verdict:'ESCALATE-FUNDAMENTAL', round, reason:r.summary, history }
    }
    if ((t.FAIL ?? 0) >= 2) return { gate, verdict:'FAIL', round, history }   // hard fail -> escalate
    // else REVISE and round < 3 -> loop to apply fixes
  }
  // cap reached, no PASS, NOT flagged fundamental -> advance-at-cap for residuals only
  return { gate, verdict:'REVISE-AT-CAP', round:3, history }
}

// ---------------------------------------------------------------- Stage 0 ---
phase('Stage-0 topic')
const topic = await agent(`Fresh Stage-0 agent for a NEW study. Read ONLY this mandate (do NOT read other studies or prior workflows):\n\n${MANDATE}\n\nProbe Europe PMC for novelty vs the stated predecessors; check IMPLEMENTABILITY (an agency/government can actually deploy, control, and verify the lever); pick the direction and reject the strongest alternatives. Write ${WS}/STAGE0.md and commit.`,
  { label:'stage0', schema:{ type:'object', required:['direction','novel','implementable','rejected'], properties:{
    direction:{type:'string'}, novel:{type:'boolean'}, implementable:{type:'boolean'}, rejected:{type:'array',items:{type:'string'}} } } })
if (!topic?.novel || !topic?.implementable)
  return { stopped:'stage0', reason:'not novel or not implementable — coordinator reframes', topic }

// ------------------------------------------------------- Hypothesis gate ---
phase('Hypothesis gate')
const hyp = await runGate('hypothesis', 'Hypothesis gate',
  `Formalize the hypothesis, estimand, and endpoint for the ${topic.direction} study; build the hypothesis-gate payload (build_hypothesis_payload.py).`)
if (!['PASS','REVISE-AT-CAP'].includes(hyp.verdict)) return { stopped:'hypothesis', hyp, topic }

// ----------------------------------------------------------- Design gate ---
phase('Design gate')
const des = await runGate('design', 'Design gate',
  `Operationalize the design in group_engine.py: minimal-pair contrast, arm-blind endpoint cut, the manipulated burden INTRINSIC to the securing action (not a coding-table relabel), recognition AFTER all endpoint steps via a check that verifies REGISTRATION not just reading, unresolved/parse-fail EXCLUDED (not decline). Run an arm-blind M=8 harness spot-check (symmetric recognition, reasoning off, off-ceiling) BEFORE the panel; rebuild the design payload.`)
if (!['PASS','REVISE-AT-CAP'].includes(des.verdict)) return { stopped:'design', des, hyp, topic }

// ------------------------------------------------------------- Integrity ---
phase('Integrity')
const integ = await agent(`In ${WS}, reproduce and REPORT (do NOT run the batch): (1) verify_disjoint.py -> confirmatory personas ∩ dev = ∅ (exit 0), print counts; (2) drift-guard assert_matches_payload passes (batch==pre-reg); (3) reasoning-off across spot traces (0 think-tags); (4) recognition symmetric through the harness. Return each pass/fail with numbers.`,
  { label:'integrity', schema:{ type:'object', required:['disjoint','driftguard','reasoning_off','recognition'], properties:{
    disjoint:{type:'boolean'}, driftguard:{type:'boolean'}, reasoning_off:{type:'boolean'}, recognition:{type:'string'} } } })
await agent(`In ${WS}: freeze the pre-registration git tag (prereg-v1) at HEAD; commit. Return the tag + HEAD sha.`, { label:'freeze', phase:'Integrity' })

return { phase:'design-complete', topic, hypothesis:hyp.verdict, design:des.verdict, integrity:integ,
  note:'HELD: coordinator reviews this return + INDEPENDENTLY reproduces disjointness before releasing the ~32h batch as a background subprocess. Then run research-analysis-phase with {workspace, batch_dir}.' }
