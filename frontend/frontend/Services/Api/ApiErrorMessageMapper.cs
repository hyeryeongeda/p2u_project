using System;
using System.Net;

namespace frontend.Services.Api;

public enum DrawingApiOperation
{
    Upload,
    Run,
    Status,
    Result,
    List,
    Detail,
    Delete
}

public static class ApiErrorMessageMapper
{
    public static string ToUserMessage(DrawingApiOperation operation, ApiException exception)
    {
        string message = operation switch
        {
            DrawingApiOperation.Upload => MapUpload(exception.StatusCode),
            DrawingApiOperation.Run => MapRun(exception.StatusCode),
            DrawingApiOperation.Status => MapStatusOrResult(exception.StatusCode, "분석 상태를 조회할 수 없습니다."),
            DrawingApiOperation.Result => MapStatusOrResult(exception.StatusCode, "분석 결과를 조회할 수 없습니다."),
            DrawingApiOperation.List => MapList(exception.StatusCode),
            DrawingApiOperation.Detail => MapStatusOrResult(exception.StatusCode, "도면 정보를 조회할 수 없습니다."),
            DrawingApiOperation.Delete => MapDelete(exception.StatusCode),
            _ => "API 요청을 처리할 수 없습니다."
        };

        return $"{message} {BuildDiagnostic(exception)}";
    }

    private static string MapUpload(HttpStatusCode statusCode)
    {
        return statusCode switch
        {
            HttpStatusCode.BadRequest => "업로드 요청 형식이 올바르지 않습니다.",
            HttpStatusCode.Conflict => "이미 업로드된 도면이거나 중복된 요청입니다.",
            HttpStatusCode.RequestEntityTooLarge => "업로드 가능한 파일 크기를 초과했습니다.",
            (HttpStatusCode)422 => "지원하지 않는 도면 형식이거나 파일 내용을 처리할 수 없습니다.",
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
            HttpStatusCode.ServiceUnavailable => "분석 서버가 일시적으로 사용할 수 없습니다.",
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
            _ => fallback
        };
    }

    private static string MapList(HttpStatusCode statusCode)
    {
        return statusCode switch
        {
            HttpStatusCode.Unauthorized => "도면 목록을 조회하려면 인증이 필요합니다.",
            (HttpStatusCode)422 => "도면 목록 조회 조건이 올바르지 않습니다.",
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
            _ => "도면 삭제에 실패했습니다."
        };
    }

    private static string BuildDiagnostic(ApiException exception)
    {
        string body = exception.ResponseBody.Trim();

        if (body.Length > 180)
        {
            body = body[..180] + "...";
        }

        return string.IsNullOrWhiteSpace(body)
            ? $"(HTTP {(int)exception.StatusCode})"
            : $"(HTTP {(int)exception.StatusCode}: {body})";
    }
}
