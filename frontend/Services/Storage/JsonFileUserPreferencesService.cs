using System;
using System.IO;
using System.Text.Json;
using frontend.Models;

namespace frontend.Services.Storage;

/// <summary>
/// %APPDATA%/PIDAutoUI/user-preferences.json 에 사용자 환경설정을 저장/로드.
/// %APPDATA% 는 Windows 사용자별로 분리되어 있어 같은 PC 의 다른 OS 사용자에게는 노출되지 않는다.
/// </summary>
public sealed class JsonFileUserPreferencesService : IUserPreferencesService
{
    private const string FolderName = "PIDAutoUI";
    private const string FileName = "user-preferences.json";

    private static readonly JsonSerializerOptions s_jsonOptions = new()
    {
        WriteIndented = true,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase
    };

    private readonly string _filePath;

    public JsonFileUserPreferencesService()
    {
        string appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
        string folder = Path.Combine(appData, FolderName);

        try
        {
            Directory.CreateDirectory(folder);
        }
        catch (Exception)
        {
            // 디렉터리 생성에 실패해도 Save 시 다시 시도하므로 여기선 무시.
        }

        _filePath = Path.Combine(folder, FileName);
    }

    public UserPreferences Load()
    {
        try
        {
            if (!File.Exists(_filePath))
            {
                return new UserPreferences();
            }

            string json = File.ReadAllText(_filePath);
            UserPreferences? loaded = JsonSerializer.Deserialize<UserPreferences>(json, s_jsonOptions);
            return loaded ?? new UserPreferences();
        }
        catch (Exception)
        {
            // 파일이 손상되었거나 권한 문제 등 — 기본값으로 정상 진행.
            return new UserPreferences();
        }
    }

    public void Save(UserPreferences preferences)
    {
        if (preferences is null) { return; }

        try
        {
            string folder = Path.GetDirectoryName(_filePath) ?? string.Empty;
            if (!string.IsNullOrWhiteSpace(folder))
            {
                Directory.CreateDirectory(folder);
            }

            string json = JsonSerializer.Serialize(preferences, s_jsonOptions);
            File.WriteAllText(_filePath, json);
        }
        catch (Exception)
        {
            // 환경설정 저장은 best-effort. 실패가 사용자 흐름을 막지 않도록 무시.
        }
    }
}
