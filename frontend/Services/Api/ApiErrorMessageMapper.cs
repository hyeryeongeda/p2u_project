using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Net;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace frontend.Services.Api;

public enum DrawingApiOperation
{
    Upload,
    Run,
    Status,
    Result,
    List,
    Detail,
    Delete,
    Cancel
}

public static class ApiErrorMessageMapper
{
    public static string ToUserMessage(DrawingApiOperation operation, ApiException exception)
    {
        BackendApiError? apiError = TryParseBackendApiError(exception.ResponseBody);
        LogApiError(exception, apiError);

        string message = operation switch
        {
            DrawingApiOperation.Upload => MapUpload(exception.StatusCode),
            DrawingApiOperation.Run => MapRun(exception.StatusCode),
            DrawingApiOperation.Status => MapStatusOrResult(exception.StatusCode, "분석 상태를 조회할 수 없습니다."),
            DrawingApiOperation.Result => MapResult(exception.StatusCode, apiError),
            DrawingApiOperation.List => MapList(exception.StatusCode),
            DrawingApiOperation.Detail => MapStatusOrResult(exception.StatusCode, "도면 정보를 조회할 수 없습니다."),
            DrawingApiOperation.Delete => MapDelete(exception.StatusCode),
            DrawingApiOperation.Cancel => MapCancel(exception.StatusCode),
            _ => "API 요청을 처리할 수 없습니다."
        };

        message = ApplyBackendErrorHints(message, exception.StatusCode, apiError);

        return $"{message} {BuildDiagnostic(exception)}";
    }

    public static string ToDepartmentPolicyMessage(string prefix, ApiException exception)
    {
        BackendApiError? apiError = TryParseBackendApiError(exception.ResponseBody);
        LogApiError(exception, apiError);

        return BuildPolicyOrGrantMessage(prefix, exception, apiError);
    }

    public static string ToGrantPolicyMessage(string prefix, ApiException exception)
    {
        BackendApiError? apiError = TryParseBackendApiError(exception.ResponseBody);
        LogApiError(exception, apiError);

        return BuildPolicyOrGrantMessage(prefix, exception, apiError);
    }

    private static string MapUpload(HttpStatusCode statusCode)
    {
        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "도면 업로드를 위해 인증이 필요합니다.",
            HttpStatusCode.Forbidden => "도면을 업로드할 권한이 없습니다.",
            HttpStatusCode.BadRequest => "업로드 요청 형식이 올바르지 않습니다.",
            HttpStatusCode.Conflict => "이미 업로드된 도면이거나 중복된 요청입니다.",
            HttpStatusCode.RequestEntityTooLarge => "업로드 가능한 파일 크기를 초과했습니다.",
            (HttpStatusCode)422 => "지원하지 않는 도면 형식이거나 파일 내용을 처리할 수 없습니다.",
            _ when (int)statusCode >= 500 => "서버 오류로 도면 업로드에 실패했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "도면 업로드에 실패했습니다."
        };
    }

    private static string MapRun(HttpStatusCode statusCode)
    {
        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "인증이 필요합니다. 로그인 토큰을 확인해 주세요.",
            HttpStatusCode.Forbidden => "이 도면을 분석할 권한이 없습니다.",
            HttpStatusCode.NotFound => "분석할 도면을 찾을 수 없습니다.",
            HttpStatusCode.Conflict => "이미 분석 중이거나 현재 상태에서 분석을 시작할 수 없습니다.",
            (HttpStatusCode)422 => "분석 요청 입력값이 올바르지 않습니다.",
            HttpStatusCode.ServiceUnavailable => "분석 서버가 일시적으로 사용할 수 없습니다.",
            _ when (int)statusCode >= 500 => "서버 오류로 분석 실행 요청에 실패했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "분석 실행 요청에 실패했습니다."
        };
    }

    private static string MapStatusOrResult(HttpStatusCode statusCode, string fallback)
    {
        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "인증이 필요합니다. 로그인 토큰을 확인해 주세요.",
            HttpStatusCode.Forbidden => "이 도면에 접근할 권한이 없습니다.",
            HttpStatusCode.NotFound => "요청한 도면을 찾을 수 없습니다.",
            (HttpStatusCode)422 => "요청 입력값이 올바르지 않습니다.",
            _ when (int)statusCode >= 500 => "서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
            _ => fallback
        };
    }

    private static string MapResult(HttpStatusCode statusCode, BackendApiError? apiError)
    {
        if (IsResultNotReady(apiError))
        {
            return "분석 결과가 아직 준비되지 않았습니다. 잠시 후 다시 확인해 주세요.";
        }

        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "인증이 필요합니다. 로그인 토큰을 확인해 주세요.",
            HttpStatusCode.Forbidden => "이 도면의 분석 결과에 접근할 권한이 없습니다.",
            HttpStatusCode.NotFound => "분석 결과를 조회할 수 없습니다. 결과가 아직 준비되지 않았거나 도면 참조를 확인할 수 없습니다.",
            (HttpStatusCode)422 => "요청 입력값이 올바르지 않습니다.",
            _ when (int)statusCode >= 500 => "서버 오류로 분석 결과를 조회하지 못했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "분석 결과를 조회할 수 없습니다."
        };
    }

    private static string MapList(HttpStatusCode statusCode)
    {
        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "도면 목록을 조회하려면 인증이 필요합니다.",
            HttpStatusCode.Forbidden => "도면 목록을 조회할 권한이 없습니다.",
            (HttpStatusCode)422 => "도면 목록 조회 조건이 올바르지 않습니다.",
            _ when (int)statusCode >= 500 => "서버 오류로 도면 목록을 조회할 수 없습니다. 잠시 후 다시 시도해 주세요.",
            _ => "도면 목록을 조회할 수 없습니다."
        };
    }

    private static string MapDelete(HttpStatusCode statusCode)
    {
        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "도면을 삭제하려면 인증이 필요합니다.",
            HttpStatusCode.Forbidden => "이 도면을 삭제할 권한이 없습니다.",
            HttpStatusCode.NotFound => "삭제할 도면을 찾을 수 없습니다.",
            HttpStatusCode.Conflict => "분석 중이거나 잠긴 도면은 삭제할 수 없습니다.",
            (HttpStatusCode)422 => "삭제 요청 입력값이 올바르지 않습니다.",
            _ when (int)statusCode >= 500 => "서버 오류로 도면 삭제에 실패했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "도면 삭제에 실패했습니다."
        };
    }

    private static string MapCancel(HttpStatusCode statusCode)
    {
        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "분석을 취소하려면 로그인이 필요합니다.",
            HttpStatusCode.Forbidden => "이 도면의 분석을 취소할 권한이 없습니다.",
            HttpStatusCode.NotFound => "취소할 도면을 찾을 수 없습니다.",
            HttpStatusCode.Conflict => "현재 상태에서는 분석을 취소할 수 없습니다.",
            (HttpStatusCode)422 => "분석 취소 요청 형식이 올바르지 않습니다.",
            _ when (int)statusCode >= 500 => "서버 오류로 분석 취소에 실패했습니다. 잠시 후 다시 시도해 주세요.",
            _ => "분석 취소에 실패했습니다."
        };
    }

    private static string ApplyBackendErrorHints(
        string message,
        HttpStatusCode statusCode,
        BackendApiError? apiError)
    {
        if (apiError is null)
        {
            return message;
        }

        if (IsResultNotReady(apiError))
        {
            return message;
        }

        string? detailsHint = BuildDetailsHint(apiError.Details);
        if (!string.IsNullOrWhiteSpace(detailsHint))
        {
            return $"{message} {detailsHint}";
        }

        string? backendMessage = SanitizeForUi(apiError.Message, maxLength: 90);
        if (!ShouldExposeBackendMessage(statusCode, apiError.Error, backendMessage))
        {
            return message;
        }

        return string.Equals(message, backendMessage, StringComparison.OrdinalIgnoreCase)
            ? message
            : $"{message} {backendMessage}";
    }

    private static string BuildPolicyOrGrantMessage(
        string prefix,
        ApiException exception,
        BackendApiError? apiError)
    {
        string? knownMessage = MapPolicyOrGrantError(apiError?.Error);
        if (!string.IsNullOrWhiteSpace(knownMessage))
        {
            return $"{prefix} {knownMessage} {BuildDiagnostic(exception)}";
        }

        string message = exception.StatusCode switch
        {
            HttpStatusCode.Unauthorized => $"{prefix} 다시 로그인한 뒤 시도해 주세요.",
            HttpStatusCode.Forbidden => $"{prefix} 이 부서 규칙을 변경할 권한이 없습니다.",
            HttpStatusCode.NotFound => $"{prefix} 선택한 부서 또는 도면을 찾을 수 없습니다.",
            HttpStatusCode.Conflict => $"{prefix} 이미 처리 중이거나 현재 상태에서 변경할 수 없습니다.",
            (HttpStatusCode)422 => $"{prefix} 기간은 1~36500일 사이로 입력해 주세요.",
            _ when (int)exception.StatusCode >= 500 => $"{prefix} 서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
            _ => $"{prefix} 요청을 처리하지 못했습니다."
        };

        message = ApplyBackendErrorHints(message, exception.StatusCode, apiError);
        return $"{message} {BuildDiagnostic(exception)}";
    }

    private static string? MapPolicyOrGrantError(string? errorCode)
    {
        if (string.IsNullOrWhiteSpace(errorCode))
        {
            return null;
        }

        return errorCode.Trim().ToUpperInvariant() switch
        {
            "VALIDATION_ERROR" => "기간은 1~36500일 사이의 숫자로 입력해 주세요.",
            "GRANT_EXPIRES_TOO_SOON" => "만료 시각은 현재보다 최소 5분 이후여야 합니다.",
            "GRANT_DURATION_EXCEEDED" => "요청한 공유 기간이 부서의 최대 공유 기간을 넘었습니다.",
            "GRANT_PERMANENT_DISALLOWED" => "이 부서는 무기한 공유를 허용하지 않습니다. 공유 기간을 입력해 주세요.",
            "ACTIVE_GRANT_EXISTS" => "이미 활성 상태인 공유 요청이 있습니다.",
            "RE_REQUEST_DISABLED" => "거절된 공유 요청은 현재 부서 정책상 다시 요청할 수 없습니다.",
            "RE_REQUEST_COOLDOWN" => "거절된 공유 요청은 일정 시간이 지난 뒤 다시 요청할 수 있습니다.",
            "FORBIDDEN" or "HTTP_ERROR" => null,
            _ => null
        };
    }

    private static string BuildDiagnostic(ApiException exception)
    {
        return $"(HTTP {(int)exception.StatusCode})";
    }

    private static BackendApiError? TryParseBackendApiError(string responseBody)
    {
        if (string.IsNullOrWhiteSpace(responseBody))
        {
            return null;
        }

        try
        {
            using JsonDocument document = JsonDocument.Parse(responseBody);
            if (document.RootElement.ValueKind != JsonValueKind.Object)
            {
                return null;
            }

            return JsonSerializer.Deserialize<BackendApiError>(
                document.RootElement.GetRawText(),
                ApiClient.JsonOptions);
        }
        catch (JsonException)
        {
            return null;
        }
    }

    private static void LogApiError(ApiException exception, BackendApiError? apiError)
    {
        string body = exception.ResponseBody.Trim();
        if (body.Length > 2_000)
        {
            body = body[..2_000] + "...";
        }

        Debug.WriteLine(
            $"[api-error] HTTP {(int)exception.StatusCode} @ {exception.RequestPath}"
            + $" error={apiError?.Error ?? "-"} message={apiError?.Message ?? "-"} body={body}");
    }

    private static string? BuildDetailsHint(JsonElement details)
    {
        if (details.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null)
        {
            return null;
        }

        IEnumerable<string?> values = details.ValueKind switch
        {
            JsonValueKind.Array => details.EnumerateArray()
                .Select(DescribeDetailItem)
                .Where(value => !string.IsNullOrWhiteSpace(value))
                .Take(3)
                .ToArray(),
            JsonValueKind.Object => [DescribeDetailItem(details)],
            JsonValueKind.String => [SanitizeForUi(details.GetString(), maxLength: 90)],
            JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False => [details.ToString()],
            _ => []
        };

        string text = string.Join("; ", values.Where(value => !string.IsNullOrWhiteSpace(value)));
        return string.IsNullOrWhiteSpace(text)
            ? null
            : $"입력값을 확인해 주세요: {text}";
    }

    private static string? DescribeDetailItem(JsonElement item)
    {
        if (item.ValueKind != JsonValueKind.Object)
        {
            return SanitizeForUi(ToScalarString(item), maxLength: 90);
        }

        string? field = FindString(item, "field", "name", "loc", "path");
        string? detailMessage = FindString(item, "message", "msg", "detail", "reason");

        field = SanitizeForUi(field, maxLength: 40);
        detailMessage = SanitizeForUi(detailMessage, maxLength: 70);

        if (!string.IsNullOrWhiteSpace(field) && !string.IsNullOrWhiteSpace(detailMessage))
        {
            return $"{field} - {detailMessage}";
        }

        if (!string.IsNullOrWhiteSpace(detailMessage))
        {
            return detailMessage;
        }

        if (!string.IsNullOrWhiteSpace(field))
        {
            return field;
        }

        return string.Join(
            ", ",
            item.EnumerateObject()
                .Where(property => property.Value.ValueKind is JsonValueKind.String or JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False)
                .Take(3)
                .Select(property => $"{property.Name}: {SanitizeForUi(ToScalarString(property.Value), maxLength: 50)}"));
    }

    private static string? FindString(JsonElement item, params string[] names)
    {
        foreach (string name in names)
        {
            foreach (JsonProperty property in item.EnumerateObject())
            {
                if (string.Equals(property.Name, name, StringComparison.OrdinalIgnoreCase))
                {
                    return ToScalarString(property.Value);
                }
            }
        }

        return null;
    }

    private static string? ToScalarString(JsonElement value)
    {
        return value.ValueKind switch
        {
            JsonValueKind.String => value.GetString(),
            JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False => value.ToString(),
            _ => null
        };
    }

    private static bool ShouldExposeBackendMessage(
        HttpStatusCode statusCode,
        string? errorCode,
        string? backendMessage)
    {
        if (string.IsNullOrWhiteSpace(backendMessage))
        {
            return false;
        }

        if ((int)statusCode >= 500)
        {
            return false;
        }

        if (string.Equals(errorCode, "VALIDATION_ERROR", StringComparison.OrdinalIgnoreCase)
            && string.Equals(backendMessage, "Invalid input", StringComparison.OrdinalIgnoreCase))
        {
            return false;
        }

        return true;
    }

    private static bool IsResultNotReady(BackendApiError? apiError)
    {
        return ContainsResultNotReady(apiError?.Error)
            || ContainsResultNotReady(apiError?.Message);
    }

    private static bool ContainsResultNotReady(string? value)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return false;
        }

        return value.Contains("RESULT_NOT_READY", StringComparison.OrdinalIgnoreCase)
            || value.Contains("ResultNotReady", StringComparison.OrdinalIgnoreCase)
            || value.Contains("result_not_ready", StringComparison.OrdinalIgnoreCase)
            || value.Contains("not ready", StringComparison.OrdinalIgnoreCase)
            || value.Contains("not_ready", StringComparison.OrdinalIgnoreCase)
            || value.Contains("아직 준비", StringComparison.OrdinalIgnoreCase);
    }

    private static string? SanitizeForUi(string? value, int maxLength)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return null;
        }

        string text = string.Join(" ", value.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        if (LooksLikeInternalError(text))
        {
            return null;
        }

        return text.Length <= maxLength
            ? text
            : text[..maxLength] + "...";
    }

    private static bool LooksLikeInternalError(string value)
    {
        return value.Contains("System.", StringComparison.OrdinalIgnoreCase)
            || value.Contains("Exception", StringComparison.OrdinalIgnoreCase)
            || value.Contains("Traceback", StringComparison.OrdinalIgnoreCase)
            || value.Contains("StackTrace", StringComparison.OrdinalIgnoreCase)
            || value.Contains(" at ", StringComparison.OrdinalIgnoreCase);
    }

    private sealed class BackendApiError
    {
        [JsonPropertyName("error")]
        public string? Error { get; init; }

        [JsonPropertyName("message")]
        public string? Message { get; init; }

        [JsonPropertyName("status_code")]
        public int? StatusCode { get; init; }

        [JsonPropertyName("details")]
        public JsonElement Details { get; init; }
    }
}
