using System.Windows;
using System.Windows.Controls;
using frontend.ViewModels.Auth;

namespace frontend.Views.Auth;

public partial class SignUpView : UserControl
{
    public SignUpView()
    {
        InitializeComponent();
    }

    /// <summary>
    /// PasswordBox.Password 는 보안상 데이터바인딩이 막혀 있어 코드비하인드로 VM 에 동기화합니다.
    /// </summary>
    private void PasswordBox_PasswordChanged(object sender, RoutedEventArgs e)
    {
        if (DataContext is not SignUpViewModel viewModel || sender is not PasswordBox passwordBox)
        {
            return;
        }

        if (ReferenceEquals(passwordBox, PrimaryPasswordBox))
        {
            viewModel.Password = passwordBox.Password;
        }
        else if (ReferenceEquals(passwordBox, ConfirmPasswordBox))
        {
            viewModel.PasswordConfirm = passwordBox.Password;
        }
    }
}
