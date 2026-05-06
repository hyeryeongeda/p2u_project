using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using frontend.ViewModels.Profile;

namespace frontend.Views.Profile;

/// <summary>
/// 마이페이지 코드비하인드.
/// PasswordBox.Password 는 보안상 바인딩이 막혀 있어 PasswordChanged 이벤트로 VM 에 동기화한다.
/// 또한 ViewModel 이 비밀번호 입력값을 비울 때(저장 성공/취소) 화면 PasswordBox 도 함께 초기화한다.
/// </summary>
public partial class MyPageView : UserControl
{
    private MyPageViewModel? _boundViewModel;

    public MyPageView()
    {
        InitializeComponent();

        DataContextChanged += OnDataContextChanged;
        Unloaded += OnUnloaded;
    }

    private void OnDataContextChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (_boundViewModel is not null)
        {
            _boundViewModel.PropertyChanged -= OnViewModelPropertyChanged;
            _boundViewModel = null;
        }

        if (e.NewValue is MyPageViewModel viewModel)
        {
            _boundViewModel = viewModel;
            _boundViewModel.PropertyChanged += OnViewModelPropertyChanged;
        }
    }

    private void OnUnloaded(object sender, RoutedEventArgs e)
    {
        if (_boundViewModel is not null)
        {
            _boundViewModel.PropertyChanged -= OnViewModelPropertyChanged;
            _boundViewModel = null;
        }
    }

    /// <summary>
    /// VM 이 입력값을 비웠을 때(취소/저장 성공) 화면의 PasswordBox 도 함께 초기화한다.
    /// VM → View 단방향 동기화. 사용자가 직접 입력한 흐름은 PasswordChanged 핸들러에서 VM 으로 반영된다.
    /// </summary>
    private void OnViewModelPropertyChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (sender is not MyPageViewModel viewModel)
        {
            return;
        }

        switch (e.PropertyName)
        {
            case nameof(MyPageViewModel.CurrentPassword):
                if (string.IsNullOrEmpty(viewModel.CurrentPassword) && CurrentPasswordBox.Password.Length > 0)
                {
                    CurrentPasswordBox.Password = string.Empty;
                }
                break;
            case nameof(MyPageViewModel.NewPassword):
                if (string.IsNullOrEmpty(viewModel.NewPassword) && NewPasswordBox.Password.Length > 0)
                {
                    NewPasswordBox.Password = string.Empty;
                }
                break;
            case nameof(MyPageViewModel.ConfirmNewPassword):
                if (string.IsNullOrEmpty(viewModel.ConfirmNewPassword) && ConfirmPasswordBox.Password.Length > 0)
                {
                    ConfirmPasswordBox.Password = string.Empty;
                }
                break;
        }
    }

    private void CurrentPasswordBox_PasswordChanged(object sender, RoutedEventArgs e)
    {
        if (sender is not PasswordBox passwordBox) { return; }

        UpdatePlaceholderVisibility(passwordBox);

        if (DataContext is MyPageViewModel viewModel)
        {
            viewModel.CurrentPassword = passwordBox.Password;
        }
    }

    private void NewPasswordBox_PasswordChanged(object sender, RoutedEventArgs e)
    {
        if (sender is not PasswordBox passwordBox) { return; }

        UpdatePlaceholderVisibility(passwordBox);

        if (DataContext is MyPageViewModel viewModel)
        {
            viewModel.NewPassword = passwordBox.Password;
        }
    }

    private void ConfirmPasswordBox_PasswordChanged(object sender, RoutedEventArgs e)
    {
        if (sender is not PasswordBox passwordBox) { return; }

        UpdatePlaceholderVisibility(passwordBox);

        if (DataContext is MyPageViewModel viewModel)
        {
            viewModel.ConfirmNewPassword = passwordBox.Password;
        }
    }

    /// <summary>
    /// PasswordBox 컨트롤 템플릿 안의 PlaceholderText 가시성을 입력값 유무에 따라 토글한다.
    /// PasswordBox.Password 는 일반 CLR 속성이라 XAML 트리거로 바인딩할 수 없어 코드비하인드에서 처리한다.
    /// 입력 시작 → Collapsed, 모두 지움 → Visible.
    /// </summary>
    private static void UpdatePlaceholderVisibility(PasswordBox passwordBox)
    {
        // 컨트롤 템플릿이 적용되기 전에는 FindName 이 null 을 돌려줄 수 있다(예: 초기 로드 직전).
        // 그 경우는 placeholder 의 기본 상태(Visible) 가 의도와 같으므로 그대로 둔다.
        if (passwordBox.Template?.FindName("PlaceholderText", passwordBox) is TextBlock placeholder)
        {
            placeholder.Visibility = string.IsNullOrEmpty(passwordBox.Password)
                ? Visibility.Visible
                : Visibility.Collapsed;
        }
    }
}
