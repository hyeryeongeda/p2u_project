using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Input;
using frontend.Core;
using frontend.Models;
using frontend.Services.Notifications;

namespace frontend.ViewModels.Shell;

public sealed class NotificationCenterViewModel : ObservableObject
{
    private const int DefaultLimit = 50;

    private readonly INotificationService _notificationService;
    private readonly AsyncRelayCommand _loadNotificationsCommand;
    private readonly AsyncRelayCommand _markAllAsReadCommand;
    private readonly RelayCommand<AppNotification> _markAsReadCommand;

    private bool _isOpen;
    private bool _isLoading;
    private bool _isRefreshingUnreadCount;
    private int _unreadCount;
    private string _errorMessage = string.Empty;

    public NotificationCenterViewModel(INotificationService notificationService)
    {
        _notificationService = notificationService ?? throw new ArgumentNullException(nameof(notificationService));

        _loadNotificationsCommand = new AsyncRelayCommand(LoadNotificationsAsync);
        _markAllAsReadCommand = new AsyncRelayCommand(MarkAllAsReadAsync, () => HasUnread && !IsLoading);
        _markAsReadCommand = new RelayCommand<AppNotification>(
            item => _ = MarkAsReadAsync(item),
            item => item is { IsUnread: true } && !IsLoading);

        LoadNotificationsCommand = _loadNotificationsCommand;
        ToggleNotificationCenterCommand = new RelayCommand(() => IsOpen = !IsOpen);
        MarkAsReadCommand = _markAsReadCommand;
        MarkAllAsReadCommand = _markAllAsReadCommand;
    }

    public ObservableCollection<AppNotification> Notifications { get; } = new();

    public ObservableCollection<AppNotification> Items => Notifications;

    public bool IsOpen
    {
        get => _isOpen;
        set
        {
            if (SetProperty(ref _isOpen, value))
            {
                OnPropertyChanged(nameof(IsNotificationOpen));
                if (value)
                {
                    _ = LoadNotificationsAsync();
                }
            }
        }
    }

    public bool IsNotificationOpen
    {
        get => IsOpen;
        set => IsOpen = value;
    }

    public bool IsLoading
    {
        get => _isLoading;
        private set
        {
            if (SetProperty(ref _isLoading, value))
            {
                OnPropertyChanged(nameof(IsEmpty));
                OnPropertyChanged(nameof(HasNotifications));
                RaiseCommandState();
            }
        }
    }

    public string ErrorMessage
    {
        get => _errorMessage;
        private set
        {
            if (SetProperty(ref _errorMessage, value))
            {
                OnPropertyChanged(nameof(HasError));
                OnPropertyChanged(nameof(IsEmpty));
            }
        }
    }

    public bool HasError => !string.IsNullOrWhiteSpace(ErrorMessage);

    public int UnreadCount
    {
        get => _unreadCount;
        private set
        {
            int normalized = Math.Max(0, value);
            if (SetProperty(ref _unreadCount, normalized))
            {
                OnPropertyChanged(nameof(HasUnread));
                OnPropertyChanged(nameof(UnreadCountDisplay));
                RaiseCommandState();
            }
        }
    }

    public bool HasUnread => UnreadCount > 0;

    public string UnreadCountDisplay => UnreadCount > 99 ? "99+" : UnreadCount.ToString(System.Globalization.CultureInfo.InvariantCulture);

    public bool HasNotifications => Notifications.Count > 0;

    public bool IsEmpty => !IsLoading && !HasError && Notifications.Count == 0;

    public ICommand LoadNotificationsCommand { get; }
    public ICommand ToggleNotificationCenterCommand { get; }
    public ICommand MarkAsReadCommand { get; }
    public ICommand MarkAllAsReadCommand { get; }

    public async Task RefreshUnreadCountAsync()
    {
        if (_isRefreshingUnreadCount)
        {
            return;
        }

        _isRefreshingUnreadCount = true;
        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(8));
            UnreadCount = await _notificationService.GetUnreadCountAsync(cts.Token);
        }
        catch
        {
            // 헤더 배지는 보조 정보이므로 초기 카운트 실패는 팝오버 오류 상태로 격상하지 않는다.
        }
        finally
        {
            _isRefreshingUnreadCount = false;
        }
    }

    private async Task LoadNotificationsAsync()
    {
        if (IsLoading)
        {
            return;
        }

        IsLoading = true;
        ErrorMessage = string.Empty;
        Notifications.Clear();
        RaiseListStateChanged();

        try
        {
            using CancellationTokenSource cts = new(TimeSpan.FromSeconds(12));
            IReadOnlyList<AppNotification> items =
                await _notificationService.GetNotificationsAsync(0, DefaultLimit, unreadOnly: false, cancellationToken: cts.Token);

            Notifications.Clear();
            foreach (AppNotification item in items)
            {
                Notifications.Add(item);
            }

            await RefreshUnreadCountAsync();
        }
        catch (Exception ex)
        {
            ErrorMessage = $"알림을 불러오지 못했습니다. {ex.Message}";
        }
        finally
        {
            IsLoading = false;
            RaiseListStateChanged();
        }
    }

    private async Task MarkAsReadAsync(AppNotification? item)
    {
        if (item is not { IsUnread: true } || string.IsNullOrWhiteSpace(item.Id))
        {
            return;
        }

        try
        {
            ErrorMessage = string.Empty;
            AppNotification? updated = await _notificationService.MarkAsReadAsync(item.Id, CancellationToken.None);
            item.IsRead = true;
            item.ReadAt = updated?.ReadAt ?? DateTimeOffset.Now;
            UnreadCount = Math.Max(0, UnreadCount - 1);
            await RefreshUnreadCountAsync();
        }
        catch (Exception ex)
        {
            ErrorMessage = $"읽음 처리에 실패했습니다. {ex.Message}";
        }
        finally
        {
            RaiseCommandState();
        }
    }

    private async Task MarkAllAsReadAsync()
    {
        if (!HasUnread)
        {
            return;
        }

        try
        {
            ErrorMessage = string.Empty;
            await _notificationService.MarkAllAsReadAsync(CancellationToken.None);
            foreach (AppNotification item in Notifications.Where(item => item.IsUnread))
            {
                item.IsRead = true;
                item.ReadAt = DateTimeOffset.Now;
            }
            UnreadCount = 0;
            await RefreshUnreadCountAsync();
        }
        catch (Exception ex)
        {
            ErrorMessage = $"전체 읽음 처리에 실패했습니다. {ex.Message}";
        }
        finally
        {
            RaiseCommandState();
        }
    }

    private void RaiseListStateChanged()
    {
        OnPropertyChanged(nameof(HasNotifications));
        OnPropertyChanged(nameof(IsEmpty));
        _markAsReadCommand.RaiseCanExecuteChanged();
    }

    private void RaiseCommandState()
    {
        _loadNotificationsCommand.RaiseCanExecuteChanged();
        _markAllAsReadCommand.RaiseCanExecuteChanged();
        _markAsReadCommand.RaiseCanExecuteChanged();
    }
}
