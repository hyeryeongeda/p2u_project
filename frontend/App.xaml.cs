using System;
using System.Windows;
using frontend.Services.Api;
using frontend.Services.Analysis;
using frontend.Services.Dialog;
using frontend.Services.Drawings;
using frontend.Services.Navigation;
using frontend.Services.Notifications;
using frontend.Services.Storage;
using frontend.Services.Users;
using frontend.State;
using frontend.ViewModels.Admin;
using frontend.ViewModels.Auth;
using frontend.ViewModels.Profile;
using frontend.ViewModels.Shell;
using frontend.ViewModels.Workflow;

namespace frontend;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);

        AppSession appSession = new();
        ViewModelFactory viewModelFactory = new();
        IFileDialogService fileDialogService = new FileDialogService();
        IUserPreferencesService userPreferencesService = new JsonFileUserPreferencesService();
        IPostLoginRouter postLoginRouter = new PostLoginRouter();
        INavigationService navigationService = new NavigationService(viewModelFactory, appSession, postLoginRouter);

        // ===== Auth / API 인프라 =====
        // 서버 API URL 은 환경 변수로 주입(미지정 시 로컬 개발 서버 기본값).
        string? rawApiBaseUrl = Environment.GetEnvironmentVariable("PID_API_BASE_URL");
        string apiBaseUrl = rawApiBaseUrl
            ?? "http://127.0.0.1:18000";

        // 시작 시점에 주입된 액세스 토큰이 있으면 이를 초기값으로 사용(예: QA 자동화).
        string? initialAccessToken = Environment.GetEnvironmentVariable("PID_API_ACCESS_TOKEN");
        AuthTokenProvider authTokenProvider = new(initialAccessToken);
        ApiClient apiClient = new(apiBaseUrl, authTokenProvider);
        AuthApiService authApiService = new(apiClient, authTokenProvider);
        AdminUserApiService adminUserApiService = new(apiClient);
        DepartmentApiService departmentApiService = new(apiClient);

        // 401/403 응답을 가로채는 sink. 인증 만료(401) 시 세션을 정리하고 Login 으로 강제 이동시킨다.
        // NavigationService 가 이미 만들어진 뒤에 sink 를 ApiClient 에 연결해야 하므로 여기서 wiring 한다.
        IApiAuthEventSink apiAuthEventSink = new ApiAuthEventSink(appSession, navigationService, authTokenProvider);
        apiClient.SetAuthEventSink(apiAuthEventSink);

        // 사전 토큰이 주입돼 있으면 세션도 인증된 상태로 부팅(비인가 접근 가드가 Home 진입을 허용하도록).
        // 식별자는 PID_API_USER_IDENTIFIER 로 보강 가능. 미지정 시 placeholder 사용.
        // role 정보가 없으므로 capability 는 None 으로 부팅된다(이후 /users/me 응답이 오면 ApplyRole 로 갱신).
        if (!string.IsNullOrWhiteSpace(authTokenProvider.AccessToken))
        {
            string injectedIdentifier = Environment.GetEnvironmentVariable("PID_API_USER_IDENTIFIER") ?? "env-token";
            appSession.Auth.SignIn(injectedIdentifier, userId: null, role: null, userName: null);
        }

        string? rawUseRealApi = Environment.GetEnvironmentVariable("PID_USE_REAL_API");
        bool useRealApi = !IsDisabled(rawUseRealApi);
        AnalysisApiService? analysisApiService = useRealApi ? new AnalysisApiService(apiClient, authTokenProvider, appSession) : null;
        IAnalysisService analysisService = CreateAnalysisService(apiClient, useRealApi, analysisApiService);
        IResultStorageService resultStorageService = CreateResultStorageService(useRealApi);
        IDrawingListService drawingListService = useRealApi && analysisApiService is not null
            ? new ApiDrawingListService(analysisApiService, appSession)
            : new MockDrawingListService();
        IDrawingAccessGrantService drawingAccessGrantService = useRealApi
            ? new ApiDrawingAccessGrantService(apiClient)
            : new MockDrawingAccessGrantService();
        IUserDirectoryService userDirectoryService = useRealApi
            ? new ApiUserDirectoryService(apiClient)
            : new MockUserDirectoryService();
        INotificationService notificationService = useRealApi
            ? new ApiNotificationService(apiClient)
            : new MockNotificationService();
        IDrawingResultService? drawingResultService = analysisApiService;
        RenderDiagnosticsLogger.LogApiModeTrace(
            rawUseRealApi,
            useRealApi,
            rawApiBaseUrl,
            apiBaseUrl,
            !string.IsNullOrWhiteSpace(initialAccessToken),
            analysisService.GetType().FullName ?? analysisService.GetType().Name,
            drawingListService.GetType().FullName ?? drawingListService.GetType().Name,
            drawingResultService?.GetType().FullName ?? "none",
            !useRealApi);

        // 분석 실행/큐잉은 세션 레벨 서비스(AnalysisRunner) 가 단독으로 소유한다.
        // 화면(VM) 라이프사이클과 무관하게 백그라운드에서 진행되며, 추가 업로드는 큐에 쌓여 순차적으로 처리된다.
        IAnalysisRunner analysisRunner = new AnalysisRunner(analysisService, appSession);
        IAnalysisEngineCatalog analysisEngineCatalog = useRealApi
            ? new ApiAnalysisEngineCatalog(apiClient)
            : new MockAnalysisEngineCatalog();

        viewModelFactory.Register(() => new HomeViewModel(appSession, navigationService, drawingListService, authTokenProvider, notificationService, drawingResultService));
        viewModelFactory.Register(() => new UploadViewModel(appSession, navigationService, fileDialogService, authTokenProvider, notificationService, analysisRunner, analysisEngineCatalog));
        viewModelFactory.Register(() => new AnalysisProgressViewModel(appSession, navigationService, analysisRunner, authTokenProvider, notificationService));
        viewModelFactory.Register(() => new ResultReviewViewModel(appSession, navigationService, authTokenProvider, notificationService, resultStorageService, drawingAccessGrantService, userDirectoryService, drawingResultService));
        viewModelFactory.Register(() => new SaveResultViewModel(appSession, navigationService, resultStorageService));
        viewModelFactory.Register(() => new SignUpViewModel(appSession, navigationService, authApiService));
        viewModelFactory.Register(() => new LoginViewModel(appSession, navigationService, authApiService, authTokenProvider, userPreferencesService));
        viewModelFactory.Register(() => new SignUpCompleteViewModel(appSession, navigationService));
        viewModelFactory.Register(() => new DrawingShareApprovalViewModel(appSession, navigationService, drawingAccessGrantService, authTokenProvider, notificationService));
        viewModelFactory.Register(() =>
        {
            // 매니저 대시보드는 두 자식 화면(도면 목록 / 도면권한-공유관리)의 ViewModel 인스턴스를 직접 보유한다.
            // 두 자식 VM 은 임베드 모드(isEmbedded: true)로 생성되어 자체 AppHeaderView 를 숨긴다.
            HomeViewModel embeddedHome =
                new(appSession, navigationService, drawingListService, authTokenProvider, notificationService, drawingResultService, isEmbedded: true);
            DrawingShareApprovalViewModel embeddedShareApproval =
                new(appSession, navigationService, drawingAccessGrantService, authTokenProvider, notificationService, isEmbedded: true);
            return new ManagerDashboardViewModel(
                appSession,
                navigationService,
                authTokenProvider,
                notificationService,
                embeddedHome,
                embeddedShareApproval);
        });
        viewModelFactory.Register(() =>
        {
            // 관리자 대시보드는 두 자식 화면(회원가입 승인 / 구성원 관리) 의 ViewModel 인스턴스를 직접 보유한다.
            // 두 자식 VM 은 본 대시보드의 ContentControl 안에서만 렌더링되므로 standalone 팩토리 등록은 두지 않는다.
            // 임베드 모드는 생성자 인자(isEmbedded: true) 로 한 번 확정되어 이후 변하지 않는다.
            UserApprovalViewModel embeddedApproval =
                new(appSession, navigationService, adminUserApiService, authApiService, authTokenProvider, notificationService, isEmbedded: true);
            MemberManagementViewModel embeddedMembers =
                new(appSession, navigationService, adminUserApiService, authApiService, departmentApiService, authTokenProvider, notificationService, isEmbedded: true);
            return new AdminDashboardViewModel(
                appSession,
                navigationService,
                authTokenProvider,
                notificationService,
                embeddedApproval,
                embeddedMembers);
        });
        viewModelFactory.Register(() => new MyPageViewModel(appSession, navigationService, authApiService, authTokenProvider, notificationService));

        // 인증 없이 접근 가능한 공개 화면 등록 (S306-285).
        navigationService.AllowUnauthenticated<LoginViewModel>();
        navigationService.AllowUnauthenticated<SignUpViewModel>();
        navigationService.AllowUnauthenticated<SignUpCompleteViewModel>();

        // 진입 가드: 각 화면이 요구하는 capability 를 명시한다. 요구사항을 충족하지 못한 사용자는
        // 인증된 경우 기본 진입(Home), 미인증인 경우 Login 으로 우회된다.
        // UserApprovalViewModel / MemberManagementViewModel 은 standalone 으로 등록되지 않으며
        // AdminDashboardViewModel 의 ContentControl 안에서만 사용되므로 별도 가드 등록을 하지 않는다.
        navigationService.SetDefaultAuthenticatedEntry<HomeViewModel>();
        navigationService.Restrict<AdminDashboardViewModel>(p => p.CanAccessAdminDashboard);
        navigationService.Restrict<ManagerDashboardViewModel>(p => p.CanAccessManagerDashboard);
        navigationService.Restrict<DrawingShareApprovalViewModel>(p => p.CanReviewDrawingShareRequests);

        MainViewModel mainViewModel = new(navigationService, appSession);

        MainWindow mainWindow = new()
        {
            DataContext = mainViewModel
        };

        MainWindow = mainWindow;
        mainWindow.Show();
    }

    private static IAnalysisService CreateAnalysisService(
        ApiClient apiClient,
        bool useRealApi,
        AnalysisApiService? analysisApiService)
    {
        // Real API is the default. MockAnalysisService is used only when PID_USE_REAL_API=false.
        if (!useRealApi)
        {
            return new MockAnalysisService();
        }

        return analysisApiService ?? new AnalysisApiService(apiClient);
    }

    private static IResultStorageService CreateResultStorageService(bool useRealApi)
    {
        if (!useRealApi)
        {
            return new MockResultStorageService();
        }

        // The backend persists analysis results during the analysis pipeline,
        // but it does not expose a separate user-triggered save endpoint yet.
        return new AutoSavedResultStorageService();
    }

    private static bool IsDisabled(string? value)
    {
        return string.Equals(value?.Trim(), "false", StringComparison.OrdinalIgnoreCase);
    }
}
