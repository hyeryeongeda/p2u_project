$ErrorActionPreference = 'SilentlyContinue'
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$raw = [Console]::In.ReadToEnd()
if ([string]::IsNullOrWhiteSpace($raw)) { exit 0 }

try {
    $j = $raw | ConvertFrom-Json
} catch {
    exit 0
}

$promptText = [string]$j.prompt
if ([string]::IsNullOrWhiteSpace($promptText)) { exit 0 }

$pattern = '버그|에러|이슈|원인|fix|bug|error|issue|디버깅|디버그|debug|crash|stack trace|예외|exception'

if ($promptText -match $pattern) {
    $msg = '[트러블슈팅 모드 감지] 이번 세션에 디버깅/버그 조사 키워드가 포함되어 있습니다. 작업이 끝나면 CLAUDE.md 의 "트러블슈팅 기록 규칙" 을 따르세요. 기록 대상(재발 가능성 있는 비자명 버그 / 의존성·환경 문제 / 설계적 결함)이면 사용자 컨펌 후 /troubleshoot-log 슬래시 커맨드로 frontend/HE-troubleshooting.md 끝에 5섹션 형식(이슈 요약 / 기술적 원인 / 해결 과정 / 재발 방지 / STAR)으로 append 하세요. 무조건 자동 작성하지 말고 반드시 사용자 컨펌을 먼저 받으세요.'
    $out = @{ hookSpecificOutput = @{ hookEventName = 'UserPromptSubmit'; additionalContext = $msg } }
    $out | ConvertTo-Json -Compress -Depth 5
}

exit 0
