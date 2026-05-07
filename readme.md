# SEMES P&ID Viewer

P&ID 도면을 분석하고, 주요 설비/배관/심볼 정보를 화면에서 확인할 수 있도록 지원하는 프로젝트입니다.  
현재 프론트엔드는 C# WPF 기반으로 도면 업로드, 분석 진행, 결과 검토, 저장 흐름을 단계별 화면으로 구성합니다.

---

## 프로젝트 소개

- **프로젝트명**: SEMES P&ID Viewer
- **목표**: P&ID 도면 내 주요 객체를 식별하고, 이를 UI 상에서 시각적으로 확인할 수 있는 시스템 구현
- **진행 기간**: 2026.04 ~ 2026.05
- **유형**: SSAFY 자율프로젝트 / 기업연계 프로젝트

---

## 주요 기능

- 도면 파일 선택 및 업로드 흐름
- 분석 진행 상태와 진행률 표시
- 분석 결과 요약, 추출 객체, 연결 관계, 검토 이슈 확인
- 분석 결과 저장 흐름
- 화면별 ViewModel 기반 상태 관리와 화면 전환

---

## 기술 스택

### Frontend
- C#
- WPF
- .NET Windows (`net10.0-windows`)

### Collaboration
- GitLab / Git
- Jira
- Notion

---

## 최소 요구사항

- Windows 환경
- .NET SDK 10.x 이상
- C# WPF 프로젝트를 열 수 있는 IDE
  - Visual Studio, Rider, VS Code + C# 확장 등

---

## 실행 방법

저장소 루트에서 아래 명령을 실행합니다.

```powershell
dotnet run --project frontend/frontend.csproj
```

프론트엔드 프로젝트 디렉토리에서 실행할 경우:

```powershell
cd frontend
dotnet run
```

프론트엔드 mock/real API 전환, `PID_USE_REAL_API`, `PID_API_BASE_URL` 설정 방법은 [frontend/README.md](frontend/README.md)를 확인합니다.

---

## 빌드 방법

저장소 루트에서 아래 명령을 실행합니다.

```powershell
dotnet build frontend/frontend.csproj
```

프론트엔드 솔루션 파일 기준으로 빌드할 경우:

```powershell
dotnet build S14P31S306.sln
```

---

## 프론트엔드 폴더 구조

현재 프론트엔드 프로젝트의 실제 경로는 `frontend`입니다.

```text
frontend/
├─ App.xaml
├─ App.xaml.cs
├─ MainWindow.xaml
├─ MainWindow.xaml.cs
├─ frontend.csproj
├─ Assets/
├─ Components/
├─ Controls/
├─ Core/
├─ Models/
├─ Resources/
├─ Services/
│  ├─ Analysis/
│  ├─ Api/
│  ├─ Dialog/
│  ├─ Navigation/
│  └─ Storage/
├─ State/
├─ Styles/
├─ ViewModels/
│  ├─ Auth/
│  ├─ Diagram/
│  ├─ Shell/
│  └─ Workflow/
└─ Views/
   ├─ AnalysisProgress/
   ├─ Auth/
   ├─ Diagram/
   ├─ Home/
   ├─ ResultReview/
   ├─ SaveResult/
   └─ Upload/
```

---

## MVVM 및 화면 전환 구조

- `App.xaml.cs`에서 `AppSession`, 서비스, ViewModel factory, `NavigationService`, `MainViewModel`을 생성합니다.
- `MainWindow.xaml`은 Shell 역할을 하며, 좌측 메뉴와 우측 콘텐츠 영역을 제공합니다.
- 우측 콘텐츠 영역은 `ContentControl Content="{Binding CurrentViewModel}"` 바인딩으로 현재 화면을 표시합니다.
- `App.xaml`의 `DataTemplate`이 ViewModel 타입과 View를 연결합니다.
  - `HomeViewModel` → `HomeView`
  - `UploadViewModel` → `UploadView`
  - `AnalysisProgressViewModel` → `AnalysisProgressView`
  - `ResultReviewViewModel` → `ResultReviewView`
  - `SaveResultViewModel` → `SaveResultView`
- 화면 전환은 `Services/Navigation/NavigationService.cs`의 `NavigateTo<TViewModel>()`와 `GoBack()`을 통해 처리합니다.
- 각 화면의 코드비하인드는 `InitializeComponent()` 중심으로 유지되고, 화면 상태와 명령은 `ViewModels/Workflow`의 ViewModel에서 관리합니다.

---

## 팀 구성

- Frontend : 김혜령(팀장), 김하은
- Backend : 김명진
- AI : 임경수, 박윤환
- Infra : 오언서

---
