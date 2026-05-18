using System;
using System.ComponentModel;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using frontend.Models.Diagram;
using frontend.Services.Analysis;
using frontend.Services.Analysis.Dtos;
using frontend.Services.Api;
using frontend.ViewModels.Diagram;
using Microsoft.Win32;

namespace frontend.Tools;

public partial class SceneTesterWindow : Window, INotifyPropertyChanged
{
    private DiagramRendererViewModel? _renderer;
    private FileSystemWatcher? _watcher;
    private DateTime _lastReloadAtUtc;

    public DiagramRendererViewModel? Renderer
    {
        get => _renderer;
        private set
        {
            _renderer = value;
            PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(nameof(Renderer)));
        }
    }

    public event PropertyChangedEventHandler? PropertyChanged;

    public SceneTesterWindow()
    {
        InitializeComponent();
        DataContext = this;

        // 기본 경로: env > 직전 mock 파일 > 빈
        string? initial = Environment.GetEnvironmentVariable("PID_SCENE_TESTER_PATH");
        PathBox.Text = string.IsNullOrWhiteSpace(initial)
            ? @"C:\Users\SSAFY\Desktop\semeslab\final_dxf3_graph_20260518_normalized.json"
            : initial;

        WatchBox.Checked += (_, _) => StartWatching();
        WatchBox.Unchecked += (_, _) => StopWatching();
        Loaded += (_, _) => TryLoad();
        Closed += (_, _) => StopWatching();
    }

    private void OnBrowseClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Filter = "JSON (*.json)|*.json|All files (*.*)|*.*",
            CheckFileExists = true,
        };
        if (!string.IsNullOrWhiteSpace(PathBox.Text))
        {
            try { dlg.InitialDirectory = Path.GetDirectoryName(PathBox.Text); }
            catch { }
        }
        if (dlg.ShowDialog(this) == true)
        {
            PathBox.Text = dlg.FileName;
            TryLoad();
        }
    }

    private void OnLoadClick(object sender, RoutedEventArgs e) => TryLoad();

    private void TryLoad()
    {
        string path = PathBox.Text?.Trim() ?? string.Empty;
        if (string.IsNullOrWhiteSpace(path))
        {
            SetStatus("Path is empty");
            return;
        }
        if (!File.Exists(path))
        {
            SetStatus($"File not found: {path}");
            return;
        }
        try
        {
            string json = File.ReadAllText(path);
            DiagramScene? scene = TryParseScene(json);
            if (scene is null)
            {
                SetStatus("Failed to parse scene — schema not recognized.");
                return;
            }
            Renderer = new DiagramRendererViewModel(scene);
            SetStatus($"OK  nodes={scene.Nodes.Count} edges={scene.Edges.Count}  ({DateTime.Now:HH:mm:ss})");
            if (WatchBox.IsChecked == true)
            {
                StartWatching();
            }
        }
        catch (Exception ex)
        {
            SetStatus($"Error: {ex.GetType().Name}: {ex.Message}");
        }
    }

    private void SetStatus(string text) => StatusText.Text = text;

    /// <summary>입력 JSON 의 다양한 형태를 자동 분기해서 DiagramScene 으로 변환.</summary>
    private static DiagramScene? TryParseScene(string json)
    {
        using JsonDocument doc = JsonDocument.Parse(json);
        JsonElement root = doc.RootElement;
        JsonElement payload = UnwrapPayload(root);

        // 1) AI native graph (ai_graph_schema.md): image_size_px + nodes[].bbox_px / edges[].polyline_px
        //    DiagramSceneMapper.LooksLikeDiagramScene 가 scene 필드만 보고 true 를 반환해버려서
        //    AI graph 가 legacy 매핑으로 misroute 되는 버그가 있음. 우리는 AI graph 우선 검사.
        if (DrawingApiResultMapper.LooksLikeAiGraphResult(payload))
        {
            var aiDto = JsonSerializer.Deserialize<AiGraphResultDto>(payload.GetRawText(), ApiClient.JsonOptions);
            return aiDto is null ? null : AiGraphSceneMapper.Map(aiDto);
        }

        // 2) Backend normalized (DiagramScene 0.4): scene + nodes[].x/y/w/h
        if (DiagramSceneMapper.LooksLikeDiagramScene(payload))
        {
            return DiagramSceneMapper.TryMapLegacy(payload);
        }

        return null;
    }

    /// <summary>API 응답 wrapper(`data.result` 또는 `result`)면 풀어서 안쪽 payload 반환.</summary>
    private static JsonElement UnwrapPayload(JsonElement root)
    {
        if (root.ValueKind != JsonValueKind.Object) return root;
        if (root.TryGetProperty("data", out var data) && data.ValueKind == JsonValueKind.Object)
        {
            if (data.TryGetProperty("result", out var dataResult) && dataResult.ValueKind == JsonValueKind.Object)
            {
                return dataResult;
            }
            return data;
        }
        if (root.TryGetProperty("result", out var inner) && inner.ValueKind == JsonValueKind.Object)
        {
            return inner;
        }
        return root;
    }

    private void StartWatching()
    {
        StopWatching();
        string path = PathBox.Text?.Trim() ?? string.Empty;
        if (!File.Exists(path)) return;
        string? dir = Path.GetDirectoryName(path);
        string name = Path.GetFileName(path);
        if (string.IsNullOrWhiteSpace(dir) || string.IsNullOrWhiteSpace(name)) return;

        _watcher = new FileSystemWatcher(dir, name)
        {
            NotifyFilter = NotifyFilters.LastWrite | NotifyFilters.Size | NotifyFilters.CreationTime,
            EnableRaisingEvents = true,
        };
        _watcher.Changed += OnFileChangedAsync;
        _watcher.Created += OnFileChangedAsync;
    }

    private void StopWatching()
    {
        if (_watcher is null) return;
        _watcher.EnableRaisingEvents = false;
        _watcher.Changed -= OnFileChangedAsync;
        _watcher.Created -= OnFileChangedAsync;
        _watcher.Dispose();
        _watcher = null;
    }

    private async void OnFileChangedAsync(object sender, FileSystemEventArgs e)
    {
        // 에디터들이 짧은 시간에 여러 번 쓰는 경우 다 처리하지 않고 debounce.
        DateTime now = DateTime.UtcNow;
        if ((now - _lastReloadAtUtc).TotalMilliseconds < 250) return;
        _lastReloadAtUtc = now;

        // 파일 lock 풀릴 때까지 잠깐 대기 후 UI 스레드에서 reload.
        await Task.Delay(120);
        await Dispatcher.InvokeAsync(TryLoad);
    }
}
