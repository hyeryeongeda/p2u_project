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
        if (DataContext is MyPageViewModel viewModel && sender is PasswordBox passwordBox)
        {
            viewModel.CurrentPassword = passwordBox.Password;
        }
    }

    private void NewPasswordBox_PasswordChanged(object sender, RoutedEventArgs e)
    {
        if (DataContext is MyPageViewModel viewModel && sender is PasswordBox passwordBox)
        {
            viewModel.NewPassword = passwordBox.Password;
        }
    }

    private void ConfirmPasswordBox_PasswordChanged(object sender, RoutedEventArgs e)
    {
        if (DataContext is MyPageViewModel viewModel && sender is PasswordBox passwordBox)
        {
            viewModel.ConfirmNewPassword = passwordBox.Password;
        }
    }
}
