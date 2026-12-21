$ErrorActionPreference = 'Stop'
$source = Get-Content -Raw "$PSScriptRoot/stage-up.ps1"
$health = Get-Content -Raw "$PSScriptRoot/stage-health.ps1"
# Keep the local QA cohorts explicit. A blank list enables every factory.
$matcher = [regex]::Matches($source, "'--ai[.]python-matcher-factories=([^']*)'")
if ($matcher.Count -ne 1 -or $matcher[0].Groups[1].Value -cne 'F006,QA566,QA868') {
    throw 'Unexpected pinned Stage matcher factories'
}
if ($source -notmatch '\[switch\]\$NoStageDecision' -or
    $source -notmatch 'if \(!\$NoStageDecision -and \$cKey\)' -or
    $source -match 'STAGE_DECISION_CAP' -or $source -notmatch 'dailyCap=none' -or
    $source -notmatch 'Get-StageSetting STAGE_DECISION_TIMEOUT_S' -or
    $source -notmatch '\$decisionEnvironment\.STAGE_DECISION_TIMEOUT_S = \$decisionTimeout' -or
    $source -notmatch 'Get-StageSetting STAGE_DECISION_TURN_BUDGET_S' -or
    $source -notmatch '\$decisionEnvironment\.STAGE_DECISION_TURN_BUDGET_S = \$turnBudget' -or
    $source -notmatch '\$pythonEnvironment \+= \$decisionEnvironment' -or
    $source -notmatch '--cretas.stage.decision-provider=\$\(\$decisionEnvironment.STAGE_DECISION_PROVIDER\)' -or
    $health -notmatch '6 reservations per turn.*read_set.*SmartBI upload auto-select shares the usage counter' -or
    $source -notmatch 'stage decision model=' -or $health -notmatch 'stage decision model=') {
    throw 'Stage decision undo or visibility contract missing'
}
$counter = Join-Path ([IO.Path]::GetTempPath()) ("stage-decision-missing-" + [guid]::NewGuid())
$count = & python "$PSScriptRoot/decision-check.py" count $counter
if ($LASTEXITCODE -ne 0 -or $count -cne '0') { throw 'Empty counter readout failed' }
'PASS stage decision visibility and undo contract'
