export const meta = {
  name: 'research-analysis-phase',
  description: 'Autonomous post-batch pipeline for ONE study: analysis -> STRICT produce gate -> IMRaD deliverable. Runs AFTER the confirmatory batch completes.',
  whenToUse: 'After a study\'s confirmatory batch has finished on disk. Reads ONLY the study workspace + its batch results — never another study.',
  phases: [ { title:'Analysis' }, { title:'Produce gate' }, { title:'Deliverable' } ],
}

// ISOLATION: reads ONLY args (this study's workspace + batch dir). Second half of the
// two-phase split (DECISION 3): the batch runs between this and research-design-phase.
const M = args || {}
const WS = M.workspace, BATCH = M.batch_dir
if (!WS || !BATCH) throw new Error('args must include {workspace, batch_dir}')
const RUN = `cd ${WS} && bash run_env_qwen36.sh && ../.venv/bin/python`

const GATE_SCHEMA = { type:'object', required:['tally','aggregate','issues'], properties:{
  tally:{type:'object'}, aggregate:{enum:['PASS','REVISE','FAIL']},
  issues:{type:'array', items:{type:'object', required:['reviewer','verdict','points'], properties:{
    reviewer:{type:'number'}, verdict:{enum:['PASS','REVISE','FAIL']}, points:{type:'array', items:{type:'string'}} }}} } }

// STRICT produce gate: NO advance-at-cap. At the cap without a genuine PASS -> honest
// INDETERMINATE -> pilot (never manufacture a pass). Same auto-recurrence hard-stop.
async function runProduceGate(buildPrompt) {
  const history = []
  for (let round = 1; round <= 3; round++) {
    const prior = history.at(-1)?.issues ?? 'none (first build)'
    await agent(`${buildPrompt}\nWorkspace: ${WS}. Round ${round}. Address prior blocking issues verbatim: ${JSON.stringify(prior)}. Commit.`,
      { label:`produce:build:r${round}`, phase:'Produce gate' })
    const res = await agent(`In ${WS} run the produce gate: \`${RUN} run_panel.py produce <produce payload> gate_produce_round${round}.json\`. Read it; return tally + each REVISE/FAIL reviewer's blocking_issues VERBATIM.`,
      { label:`produce:panel:r${round}`, phase:'Produce gate', schema:GATE_SCHEMA })
    if (!res) throw new Error(`produce panel died round ${round}`)
    history.push(res)
    if ((res.tally.PASS ?? 0) >= 5) return { verdict:'PASS', round, history }
    if (round >= 2) {
      const r = await agent(`Recurrence judge (produce gate). Same objection recurring across rounds or near-unanimous this round? -> FUNDAMENTAL. Rounds: ${JSON.stringify(history)}.`,
        { label:`produce:recurrence:r${round}`, phase:'Produce gate',
          schema:{ type:'object', required:['fundamental','summary'], properties:{ fundamental:{type:'boolean'}, summary:{type:'string'} } } })
      if (r?.fundamental) return { verdict:'INDETERMINATE-FUNDAMENTAL', round, reason:r.summary, history }
    }
    if ((res.tally.FAIL ?? 0) >= 2) return { verdict:'FAIL', round, history }
  }
  return { verdict:'INDETERMINATE-AT-CAP', round:3, history }   // STRICT: no advance-at-cap
}

phase('Analysis')
const analysis = await agent(`In ${WS}, run analyze_confirmatory.py on ${BATCH} ARM-BLIND first: report the net-estimand primary contrast + CI + the pre-registered branch verdict; per-arm missingness + the mechanical-missingness flag; Gj as DESCRIPTIVE only (not a behavioural-mechanism claim); effect-modifiers incl. nulls. Commit.`,
  { label:'analysis', schema:{ type:'object', required:['primary','ci','branch','missingness'], properties:{
    primary:{type:'number'}, ci:{type:'array'}, branch:{type:'string'}, missingness:{type:'object'} } } })

phase('Produce gate')
const prod = await runProduceGate(`Assemble the produce-gate payload from the analysis in ${WS} (honest branch verdict; no overclaim).`)

phase('Deliverable')
const report = await agent(`In ${WS}, write the Stage-6 IMRaD deliverable. HARD RULES: REAL citations ONLY (Europe PMC + reviewer brief — NEVER fabricate DOIs/numbers); sim% != real rates (only between-arm contrasts interpretable); consolidated caveats; sim-not-trial scope; bilingual; report effect-modifiers incl. nulls honestly. Emit REPORT.html. Commit. Return path + the headline HONEST result.`,
  { label:'deliverable', schema:{ type:'object', required:['path','headline'], properties:{ path:{type:'string'}, headline:{type:'string'} } } })

return { analysis, produce:prod.verdict, produce_detail:prod, report,
  note:'Coordinator verifies produce-gate honesty + spot-checks citation reality (real DOIs) before anything reaches the principal.' }
