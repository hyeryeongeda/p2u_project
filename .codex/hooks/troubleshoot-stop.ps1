$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$marker = Join-Path '.claude' '.code-edited'

if (-not (Test-Path $marker)) { exit 0 }

Remove-Item $marker -Force

$msg = '[세션 종료 체크] 이번 세션에 코드 수정(Edit/Write/MultiEdit/NotebookEdit)이 있었습니다. 사용자에게 짧게 한 문장으로 "이슈를 /troubleshoot-log 로 기록할까요?" 라고 묻고, 사용자가 명시적으로 컨펌한 경우에만 CLAUDE.md 의 5섹션 형식(이슈 요약 / 기술적 원인 Deep Dive / 해결 과정 / 재발 방지 / STAR 요약)으로 frontend/HE-troubleshooting.md 끝에 append 하세요. 무조건 자동 생성하지 말 것. 사소한 타이포 / lint 수정 / 일회성 핫픽스 / 이미 같은 원인의 엔트리 존재 등 CLAUDE.md 의 "기록 제외 대상" 에 해당하면 묻지 말고 그냥 넘어가세요.'

$out = @{ hookSpecificOutput = @{ hookEventName = 'Stop'; additionalContext = $msg } }
$out | ConvertTo-Json -Compress -Depth 5

exit 0
