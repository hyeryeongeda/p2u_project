# Backend 만 정리 (볼륨 유지). 데이터 초기화는 'docker compose -f backend/docker-compose.yml down -v' 직접 사용.

# 한글 출력 깨짐 방지 (PS 5.1 의 cp949 콘솔 인코딩 회피).
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Set-Location (Split-Path -Parent $PSScriptRoot)

docker compose -f backend/docker-compose.yml down
Write-Host "Backend 종료" -ForegroundColor Yellow
