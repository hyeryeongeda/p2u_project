using System;
using System.Net;

namespace frontend.Services.Api;

public sealed class ApiException : Exception
{
    public ApiException(HttpStatusCode statusCode, string responseBody, string requestPath)
        : base($"API request failed. StatusCode={(int)statusCode}, Path={requestPath}")
    {
        StatusCode = statusCode;
        ResponseBody = responseBody;
        RequestPath = requestPath;
    }

    public HttpStatusCode StatusCode { get; }

    public string ResponseBody { get; }

    public string RequestPath { get; }
}
