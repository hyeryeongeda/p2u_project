using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Windows;
using frontend.Models;
using frontend.Models.Diagram;
using frontend.Services.Analysis.Dtos;

namespace frontend.Services.Analysis;

internal static class RenderDiagnosticsLogger
{
    private const string DiagnosticsEnabledEnvironmentVariable = "PID_RENDER_DIAGNOSTICS";
    private static readonly object SyncRoot = new();
    private static readonly Lazy<bool> s_isEnabled = new(ResolveIsEnabled);
    private static readonly string LogFilePath = Path.Combine(
        Path.GetTempPath(),
        "PIDAutoUI",
        "render-diagnostics.log");

    public static bool IsEnabled => s_isEnabled.Value;

    public static void LogApiModeTrace(
        string? rawUseRealApi,
        bool resolvedUseRealApi,
        string? rawApiBaseUrl,
        string resolvedApiBaseUrl,
        bool hasAccessToken,
        string analysisServiceType,
        string drawingListServiceType,
        string drawingResultServiceType,
        bool isMockMode)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "ApiModeTrace",
            $"PID_USE_REAL_API.raw={FormatRaw(rawUseRealApi)}, "
            + $"useRealApi={resolvedUseRealApi}, "
            + $"PID_API_BASE_URL.raw={FormatRaw(rawApiBaseUrl)}, "
            + $"apiBaseUrl={resolvedApiBaseUrl}, "
            + $"PID_API_ACCESS_TOKEN.present={hasAccessToken}, "
            + $"analysisService={analysisServiceType}, "
            + $"drawingListService={drawingListServiceType}, "
            + $"drawingResultService={drawingResultServiceType}, "
            + $"mockMode={isMockMode}");
    }

    public static void LogDrawingListItemTrace(
        string apiMode,
        string scope,
        string sourceServiceType,
        string? rawId,
        string? rawUuid,
        string? rawDrawingIdSnake,
        string? rawDrawingId,
        string? rawDrawingNo,
        string? rawTitleOrName,
        string? rawOriginalFilename,
        string? rawFileName,
        string? rawStatus,
        string? rawUserId,
        string? rawCreatedBy,
        string? rawOwnerId,
        string? rawProgress,
        string? rawProgressPercent,
        int mappedProgress,
        string? rawAuthorName,
        string? rawCreatedByName,
        string? rawOwnerName,
        string? rawUserName,
        string? rawDisplayName,
        string? rawNickname,
        string? rawEmail,
        string mappedAuthorDisplayName,
        bool uuidSuppressed,
        bool currentUserFallbackUsed,
        string mappedId,
        string mappedTitle,
        string mappedStatus,
        bool isVisibleCandidate)
    {
        if (!ShouldLog())
        {
            return;
        }

        string normalizedId = string.IsNullOrWhiteSpace(mappedId) ? "empty" : mappedId.Trim();
        Log(
            "DrawingListItemTrace",
            $"apiMode={apiMode}, "
            + $"scope={scope}, "
            + $"sourceServiceType={sourceServiceType}, "
            + $"raw.id={FormatRaw(rawId)}, "
            + $"raw.uuid={FormatRaw(rawUuid)}, "
            + $"raw.drawing_id={FormatRaw(rawDrawingIdSnake)}, "
            + $"raw.drawingId={FormatRaw(rawDrawingId)}, "
            + $"raw.drawing_no={FormatRaw(rawDrawingNo)}, "
            + $"raw.titleOrName={FormatRaw(rawTitleOrName)}, "
            + $"raw.original_filename={FormatRaw(rawOriginalFilename)}, "
            + $"raw.file_name={FormatRaw(rawFileName)}, "
            + $"raw.status={FormatRaw(rawStatus)}, "
            + $"raw.user_id={FormatRaw(rawUserId)}, "
            + $"raw.created_by={FormatRaw(rawCreatedBy)}, "
            + $"raw.owner_id={FormatRaw(rawOwnerId)}, "
            + $"raw.progress={FormatRaw(rawProgress)}, "
            + $"raw.progress_percent={FormatRaw(rawProgressPercent)}, "
            + $"raw.author_name={FormatRaw(rawAuthorName)}, "
            + $"raw.created_by_name={FormatRaw(rawCreatedByName)}, "
            + $"raw.owner_name={FormatRaw(rawOwnerName)}, "
            + $"raw.user_name={FormatRaw(rawUserName)}, "
            + $"raw.display_name={FormatRaw(rawDisplayName)}, "
            + $"raw.nickname={FormatRaw(rawNickname)}, "
            + $"raw.email={FormatRaw(rawEmail)}, "
            + $"mapped.DrawingItem.Id={FormatRaw(mappedId)}, "
            + $"mapped.DrawingItem.Title={FormatRaw(mappedTitle)}, "
            + $"mapped.DrawingItem.Status={FormatRaw(mappedStatus)}, "
            + $"mapped.DrawingItem.Progress={mappedProgress.ToString(CultureInfo.InvariantCulture)}, "
            + $"mapped.DrawingItem.AuthorDisplayName={FormatRaw(mappedAuthorDisplayName)}, "
            + $"uuidSuppressed={uuidSuppressed}, "
            + $"currentUserFallbackUsed={currentUserFallbackUsed}, "
            + $"isLocalId={IsLocalId(normalizedId)}, "
            + $"isGuid={Guid.TryParse(normalizedId, out _)}, "
            + $"isVisibleCandidate={isVisibleCandidate}, "
            + $"canOpenFromRealApi={Guid.TryParse(normalizedId, out _)}");
    }

    public static void LogDashboardStatusRefreshTrace(
        string drawingId,
        int listProgressBefore,
        int? statusProgress,
        int listProgressAfter,
        string listStatusBefore,
        string statusAfter,
        string result)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "DashboardStatusRefreshTrace",
            $"drawing_id={FormatRaw(drawingId)}, "
            + $"listProgressBefore={listProgressBefore.ToString(CultureInfo.InvariantCulture)}, "
            + $"statusProgress={(statusProgress.HasValue ? statusProgress.Value.ToString(CultureInfo.InvariantCulture) : "none")}, "
            + $"listProgressAfter={listProgressAfter.ToString(CultureInfo.InvariantCulture)}, "
            + $"listStatusBefore={FormatRaw(listStatusBefore)}, "
            + $"statusAfter={FormatRaw(statusAfter)}, "
            + $"result={FormatRaw(result)}");
    }

    public static void LogDrawingListFetchTrace(
        string apiMode,
        string baseUrl,
        string endpoint,
        string? scope,
        string queryParameters,
        string httpStatusCode,
        string wrapperPathDetected,
        int rawItemCount,
        int mappedItemCount,
        string? currentUserId,
        string? currentRole,
        bool tokenExists)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "DrawingListFetchTrace",
            $"apiMode={apiMode}, "
            + $"baseUrl={FormatRaw(baseUrl)}, "
            + $"endpoint={endpoint}, "
            + $"scope={FormatRaw(scope)}, "
            + $"queryParameters={FormatRaw(queryParameters)}, "
            + $"httpStatusCode={FormatRaw(httpStatusCode)}, "
            + $"wrapperPathDetected={FormatRaw(wrapperPathDetected)}, "
            + $"rawItemCount={rawItemCount}, "
            + $"mappedItemCount={mappedItemCount}, "
            + $"currentUserId={FormatRaw(currentUserId)}, "
            + $"currentRole={FormatRaw(currentRole)}, "
            + $"tokenExists={tokenExists}");
    }

    public static void LogDrawingListHttpErrorTrace(
        string endpoint,
        string? scope,
        string httpStatusCode,
        string? errorBody,
        bool tokenExists,
        string? currentUserId,
        string? currentRole,
        string probableLayer)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "DrawingListHttpErrorTrace",
            $"endpoint={endpoint}, "
            + $"scope={FormatRaw(scope)}, "
            + $"httpStatusCode={FormatRaw(httpStatusCode)}, "
            + $"errorBodyPreview={FormatRaw(RedactAndTruncate(errorBody, 1000))}, "
            + $"tokenExists={tokenExists}, "
            + $"currentUserId={FormatRaw(currentUserId)}, "
            + $"currentRole={FormatRaw(currentRole)}, "
            + $"probableLayer={FormatRaw(probableLayer)}");
    }

    public static void LogDrawingListFilterTrace(
        int beforeFilterCount,
        int afterFilterCount,
        IEnumerable<(string Id, string Title, string Reason)> removedItems,
        string selectedScope,
        string searchKeyword,
        int visibleFinalCount)
    {
        if (!ShouldLog())
        {
            return;
        }

        string removed = string.Join(
            "|",
            removedItems.Select(item =>
                $"id={FormatRaw(item.Id)}/title={FormatRaw(item.Title)}/reason={FormatRaw(item.Reason)}"));

        Log(
            "DrawingListFilterTrace",
            $"beforeFilterCount={beforeFilterCount}, "
            + $"afterFilterCount={afterFilterCount}, "
            + $"removedItems={(string.IsNullOrWhiteSpace(removed) ? "none" : removed)}, "
            + $"selectedScope={FormatRaw(selectedScope)}, "
            + $"searchKeyword={FormatRaw(searchKeyword)}, "
            + $"visibleFinalCount={visibleFinalCount}");
    }

    public static void LogDrawingListMergeTrace(
        int serverItemCount,
        int pendingItemCount,
        int mergedItemCount,
        int localItemCount,
        string selectedScope)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "DrawingListMergeTrace",
            $"serverItemCount={serverItemCount}, "
            + $"pendingItemCount={pendingItemCount}, "
            + $"mergedItemCount={mergedItemCount}, "
            + $"localItemCount={localItemCount}, "
            + $"selectedScope={FormatRaw(selectedScope)}");
    }

    public static void LogDrawingIdTrace(
        string source,
        string operation,
        params (string Name, string? Value)[] ids)
    {
        if (!ShouldLog())
        {
            return;
        }

        string idSummary = string.Join(
            ", ",
            ids.Select(id =>
            {
                string value = string.IsNullOrWhiteSpace(id.Value) ? "empty" : id.Value!.Trim();
                return $"{id.Name}={value} (local={IsLocalId(value)}, guid={Guid.TryParse(value, out _)})";
            }));

        Log("DrawingIdTrace", $"{source}.{operation}: {idSummary}");
    }

    public static void LogEndpointCallTrace(
        string source,
        string method,
        string path,
        string reason,
        string? drawingId = null,
        string statusCode = "pending",
        bool? tokenExists = null)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "AnalysisEndpointTrace",
            $"source={source}, method={method}, path={path}, drawing_id={FormatRaw(drawingId)}, statusCode={FormatRaw(statusCode)}, tokenExists={(tokenExists.HasValue ? tokenExists.Value.ToString() : "unknown")}, reason={reason}");
    }

    public static void LogAnalysisFlowTrace(
        string action,
        DrawingListItem? item,
        string intendedApiAction,
        bool willCallUpload,
        bool willCallRun,
        bool willPollStatus,
        bool willFetchResult,
        string navigationTarget,
        string reason)
    {
        if (!ShouldLog())
        {
            return;
        }

        string id = item?.Id ?? string.Empty;
        string normalizedId = string.IsNullOrWhiteSpace(id) ? "empty" : id.Trim();
        Log(
            "AnalysisFlowTrace",
            $"action={action}, "
            + $"selected.DrawingListItem.Id={FormatRaw(id)}, "
            + $"selected.DrawingListItem.Title={FormatRaw(item?.Title)}, "
            + $"selected.DrawingListItem.Status={FormatRaw(item?.Status)}, "
            + $"isGuid={Guid.TryParse(normalizedId, out _)}, "
            + $"isLocalId={IsLocalId(normalizedId)}, "
            + $"intendedApiAction={intendedApiAction}, "
            + $"willCallUpload={willCallUpload}, "
            + $"willCallRun={willCallRun}, "
            + $"willPollStatus={willPollStatus}, "
            + $"willFetchResult={willFetchResult}, "
            + $"navigationTarget={navigationTarget}, "
            + $"reason={reason}");
    }

    public static void LogAnalysisLoopTrace(
        string action,
        DrawingListItem? item,
        string source,
        bool requestRun,
        bool willCallUpload,
        bool willCallRun,
        bool willPollStatus,
        string cancellationReason,
        string latestServerStatus,
        int? latestServerProgress,
        int displayedProgress,
        string displayedStageText,
        string nextNavigationTarget)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "AnalysisLoopTrace",
            $"action={action}, "
            + $"drawing_id={FormatRaw(item?.Id)}, "
            + $"drawing_no/title={FormatRaw(item?.Title)}, "
            + $"source={FormatRaw(source)}, "
            + $"requestRun={requestRun}, "
            + $"willCallUpload={willCallUpload}, "
            + $"willCallRun={willCallRun}, "
            + $"willPollStatus={willPollStatus}, "
            + $"cancellationReason={FormatRaw(cancellationReason)}, "
            + $"latestServerStatus={FormatRaw(latestServerStatus)}, "
            + $"latestServerProgress={(latestServerProgress.HasValue ? latestServerProgress.Value.ToString(CultureInfo.InvariantCulture) : "none")}, "
            + $"displayedProgress={displayedProgress}, "
            + $"displayedStageText={FormatRaw(displayedStageText)}, "
            + $"nextNavigationTarget={FormatRaw(nextNavigationTarget)}");
    }

    public static void LogAnalysisCancelTrace(
        string action,
        DrawingListItem? item,
        string cancellationReason,
        bool willCallServerCancel,
        string serverCancelEndpoint,
        bool willDeleteRow,
        string note)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "AnalysisCancelTrace",
            $"action={action}, "
            + $"drawing_id={FormatRaw(item?.Id)}, "
            + $"drawing_no/title={FormatRaw(item?.Title)}, "
            + $"cancellationReason={FormatRaw(cancellationReason)}, "
            + $"willCallServerCancel={willCallServerCancel}, "
            + $"serverCancelEndpoint={FormatRaw(serverCancelEndpoint)}, "
            + $"willDeleteRow={willDeleteRow}, "
            + $"note={FormatRaw(note)}");
    }

    public static void LogDrawingDeleteTrace(
        string? drawingId,
        string? drawingNo,
        string? status,
        string? currentRole,
        string? currentUserId,
        string canDelete,
        string deleteEndpoint,
        string httpStatus,
        string? errorBodyPreview,
        bool tokenExists)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "DrawingDeleteTrace",
            $"drawing_id={FormatRaw(drawingId)}, "
            + $"drawing_no={FormatRaw(drawingNo)}, "
            + $"status={FormatRaw(status)}, "
            + $"currentRole={FormatRaw(currentRole)}, "
            + $"currentUserId={FormatRaw(currentUserId)}, "
            + $"canDelete={FormatRaw(canDelete)}, "
            + $"deleteEndpoint={FormatRaw(deleteEndpoint)}, "
            + $"httpStatus={FormatRaw(httpStatus)}, "
            + $"errorBodyPreview={FormatRaw(RedactAndTruncate(errorBodyPreview, 500))}, "
            + $"tokenExists={tokenExists}");
    }

    public static void LogAnalysisPollingTrace(
        string action,
        string drawingId,
        string latestServerStatus,
        int? latestServerProgress,
        int displayedProgress,
        string displayedStageText,
        bool requestRun)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "AnalysisPollingTrace",
            $"action={action}, "
            + $"drawing_id={FormatRaw(drawingId)}, "
            + $"requestRun={requestRun}, "
            + $"willCallUpload=false, "
            + $"willCallRun={requestRun}, "
            + $"willPollStatus=true, "
            + $"latestServerStatus={FormatRaw(latestServerStatus)}, "
            + $"latestServerProgress={(latestServerProgress.HasValue ? latestServerProgress.Value.ToString(CultureInfo.InvariantCulture) : "none")}, "
            + $"displayedProgress={displayedProgress}, "
            + $"displayedStageText={FormatRaw(displayedStageText)}");
    }

    public static void LogRawResultSummary(
        string apiMode,
        string payloadSource,
        string drawingId,
        JsonElement root,
        JsonElement payload)
    {
        if (!ShouldLog())
        {
            return;
        }

        JsonElement? nodes = FindArray(payload, "nodes", "symbols", "equipment", "detectedSymbols", "detected_symbols");
        JsonElement? edges = FindArray(payload, "edges", "pipes", "lines", "connections");
        JsonElement? imageSize = FindElement(payload, "image_size_px", "imageSizePx", "sceneSize", "size");
        JsonElement? width = FindElement(payload, "width", "sceneWidth");
        JsonElement? height = FindElement(payload, "height", "sceneHeight");
        string payloadType = ResolvePayloadType(payload);
        string coordinateSchema = EstimateCoordinateSchema(nodes, edges);

        Log(
            "RawResultSummary",
            $"apiMode={apiMode}, source={payloadSource}, drawing_id={drawingId}, "
            + $"wrapper={DescribeWrapper(root, payload)}, payloadType={payloadType}, "
            + $"nodes={GetArrayCount(nodes)}, edges={GetArrayCount(edges)}, "
            + $"imageOrSceneSize={FormatImageOrSceneSize(imageSize, width, height)}, "
            + $"coordinateSchema={coordinateSchema}, bboxFormat={EstimateBboxFormat(nodes)}");

        LogRawNodeSamples(nodes);
        LogRawEdgeSamples(edges);
    }

    public static void LogMockDocumentDto(string source, DrawingAnalysisDocumentDto dto)
    {
        if (!ShouldLog())
        {
            return;
        }

        DrawingAnalysisExtentsDto? extents = dto.Metadata?.DrawingExtents;
        Log(
            "mock-json-load",
            $"{source}: symbols={dto.Symbols?.Count ?? 0}, edges={dto.Edges?.Count ?? 0}, texts={dto.Texts?.Count ?? 0}, "
            + $"extents=({FormatNumber(extents?.X ?? 0d)},{FormatNumber(extents?.Y ?? 0d)},{FormatNumber(extents?.Width ?? 0d)},{FormatNumber(extents?.Height ?? 0d)})");
    }

    public static void LogAnalysisDocument(string source, AnalysisDocument document)
    {
        if (!ShouldLog())
        {
            return;
        }

        AnalysisDrawingExtents extents = document.Metadata.DrawingExtents;

        Log(
            "analysis-document",
            $"{source}: symbols={document.Symbols.Count}, edges={document.Edges.Count}, texts={document.Texts.Count}, "
            + $"firstSymbolBbox={FormatBoundingBox(document.Symbols.FirstOrDefault()?.Bbox)}, "
            + $"firstEdgePolyline={FormatPolyline(document.Edges.FirstOrDefault()?.Polyline)}, "
            + $"extents=({FormatNumber(extents.X)},{FormatNumber(extents.Y)},{FormatNumber(extents.Width)},{FormatNumber(extents.Height)})");
    }

    public static void LogDiagramScene(string source, DiagramScene scene)
    {
        if (!ShouldLog())
        {
            return;
        }

        (double minX, double maxX, double minY, double maxY) = ComputeSceneBounds(scene);

        Log(
            "diagram-scene",
            $"{source}: nodes={scene.Nodes.Count}, edges={scene.Edges.Count}, annotations={scene.Annotations.Count}, "
            + $"firstNodeBbox={FormatNode(scene.Nodes.FirstOrDefault())}, "
            + $"firstEdgePolyline={FormatSegments(scene.Edges.FirstOrDefault()?.Segments)}, "
            + $"sceneSize=({FormatNumber(scene.Width)},{FormatNumber(scene.Height)}), "
            + $"sceneBounds=({FormatNumber(minX)},{FormatNumber(maxX)},{FormatNumber(minY)},{FormatNumber(maxY)})");

        LogSceneNodeSamples(scene);
        LogSceneEdgeSamples(scene);
        LogBoundsSummary(source, scene);
    }

    public static void LogRendererBinding(string source, DiagramScene scene)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "renderer-binding",
            $"{source}: nodes={scene.Nodes.Count}, edges={scene.Edges.Count}, annotations={scene.Annotations.Count}, "
            + $"sceneSize=({FormatNumber(scene.Width)},{FormatNumber(scene.Height)})");
    }

    public static void LogRendererViewport(
        string source,
        double viewportWidth,
        double viewportHeight,
        double sceneWidth,
        double sceneHeight,
        double renderWidth,
        double renderHeight,
        Rect rawContentBounds,
        Rect effectiveContentBounds,
        Rect sceneBounds,
        Rect nodeBounds,
        Rect allEdgeBounds,
        Rect connectedEdgeBounds,
        Rect annotationBounds,
        Rect panelBounds,
        Rect labelBounds,
        Rect combinedVisualBounds,
        Rect fitCandidateBounds,
        Rect finalFitUsedBounds,
        int excludedEdgeCount,
        int excludedSegmentCount,
        string exclusionReasonCounts,
        string fitBoundsFallback,
        string fitTrigger,
        double fitScale,
        bool isInitialFitReady,
        int nodeCount,
        int edgeCount,
        int annotationCount,
        int panelCount,
        double zoom,
        double offsetX,
        double offsetY,
        double rotationAngle,
        string topBoundsContributors,
        int invalidPolylinePointCount)
    {
        if (!ShouldLog())
        {
            return;
        }

        double viewportAspectRatio = SafeAspectRatio(viewportWidth, viewportHeight);
        double fitBoundsAspectRatio = SafeAspectRatio(finalFitUsedBounds.Width, finalFitUsedBounds.Height);
        double displayedZoomPercent = zoom * 100d;

        Log(
            "renderer-viewport",
            $"{source}: viewport=({FormatNumber(viewportWidth)},{FormatNumber(viewportHeight)}), "
            + $"scene=({FormatNumber(sceneWidth)},{FormatNumber(sceneHeight)}), "
            + $"render=({FormatNumber(renderWidth)},{FormatNumber(renderHeight)}), "
            + $"rawBounds={FormatRect(rawContentBounds)}, effectiveBounds={FormatRect(effectiveContentBounds)}, "
            + $"sceneBounds={FormatRect(sceneBounds)}, nodeBounds={FormatRect(nodeBounds)}, "
            + $"allEdgeBounds={FormatRect(allEdgeBounds)}, connectedEdgeBounds={FormatRect(connectedEdgeBounds)}, "
            + $"annotationBounds={FormatRect(annotationBounds)}, panelBounds={FormatRect(panelBounds)}, "
            + $"labelBounds={FormatRect(labelBounds)}, combinedVisualBounds={FormatRect(combinedVisualBounds)}, "
            + $"fitCandidateBounds={FormatRect(fitCandidateBounds)}, finalFitUsedBounds={FormatRect(finalFitUsedBounds)}, "
            + $"selectedFitBoundsSource={fitBoundsFallback}, fitBoundsSize=({FormatNumber(finalFitUsedBounds.Width)},{FormatNumber(finalFitUsedBounds.Height)}), "
            + $"viewportAspectRatio={FormatNumber(viewportAspectRatio)}, fitBoundsAspectRatio={FormatNumber(fitBoundsAspectRatio)}, "
            + $"excludedEdges={excludedEdgeCount}, excludedSegments={excludedSegmentCount}, "
            + $"exclusionReasons=[{exclusionReasonCounts}], fitFallback={fitBoundsFallback}, fitTrigger={fitTrigger}, "
            + $"fitScale={fitScale.ToString("0.####", CultureInfo.InvariantCulture)}, "
            + $"initialFitReady={isInitialFitReady}, "
            + $"nodes={nodeCount}, edges={edgeCount}, annotations={annotationCount}, panels={panelCount}, "
            + $"camera=(zoom={zoom.ToString("0.####", CultureInfo.InvariantCulture)}, displayedZoomPercent={FormatNumber(displayedZoomPercent)}, x={FormatNumber(offsetX)}, y={FormatNumber(offsetY)}, rotation={FormatNumber(rotationAngle)}), "
            + $"topBoundsContributors=[{topBoundsContributors}], invalidPolylinePoints={invalidPolylinePointCount}");
        Log(
            "ViewportSummary",
            $"{source}: viewportWidth={FormatNumber(viewportWidth)}, viewportHeight={FormatNumber(viewportHeight)}, "
            + $"sceneBounds={FormatRect(sceneBounds)}, nodeBounds={FormatRect(nodeBounds)}, "
            + $"allEdgeBounds={FormatRect(allEdgeBounds)}, connectedEdgeBounds={FormatRect(connectedEdgeBounds)}, "
            + $"annotationBounds={FormatRect(annotationBounds)}, panelBounds={FormatRect(panelBounds)}, "
            + $"labelBounds={FormatRect(labelBounds)}, combinedVisualBounds={FormatRect(combinedVisualBounds)}, "
            + $"fitCandidateBounds={FormatRect(fitCandidateBounds)}, finalFitUsedBounds={FormatRect(finalFitUsedBounds)}, "
            + $"selectedFitBoundsSource={fitBoundsFallback}, fitBoundsWidth={FormatNumber(finalFitUsedBounds.Width)}, fitBoundsHeight={FormatNumber(finalFitUsedBounds.Height)}, "
            + $"viewportAspectRatio={FormatNumber(viewportAspectRatio)}, fitBoundsAspectRatio={FormatNumber(fitBoundsAspectRatio)}, "
            + $"excludedEdges={excludedEdgeCount}, excludedSegments={excludedSegmentCount}, "
            + $"exclusionReasons=[{exclusionReasonCounts}], fitFallback={fitBoundsFallback}, fitTrigger={fitTrigger}, "
            + $"fitScale={fitScale.ToString("0.####", CultureInfo.InvariantCulture)}, "
            + $"initialFitReady={isInitialFitReady}, "
            + $"initialZoom={fitScale.ToString("0.####", CultureInfo.InvariantCulture)}, "
            + $"currentZoom={zoom.ToString("0.####", CultureInfo.InvariantCulture)}, displayedZoomPercent={FormatNumber(displayedZoomPercent)}, "
            + $"offsetX={FormatNumber(offsetX)}, offsetY={FormatNumber(offsetY)}, rotation={FormatNumber(rotationAngle)}, "
            + $"minX={FormatNumber(effectiveContentBounds.IsEmpty ? 0d : effectiveContentBounds.X)}, "
            + $"minY={FormatNumber(effectiveContentBounds.IsEmpty ? 0d : effectiveContentBounds.Y)}, "
            + $"padding={FormatNumber(EstimateBoundsPadding(rawContentBounds, effectiveContentBounds))}, "
            + $"topBoundsContributors=[{topBoundsContributors}], invalidPolylinePoints={invalidPolylinePointCount}");
    }

    public static void LogSceneNormalization(
        string source,
        Rect rawBounds,
        Rect effectiveBounds,
        double scale,
        int nodeCount,
        int edgeCount,
        int annotationCount,
        int panelCount)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log(
            "scene-normalization",
            $"{source}: rawBounds={FormatRect(rawBounds)}, effectiveBounds={FormatRect(effectiveBounds)}, "
            + $"scale={scale.ToString("0.####", CultureInfo.InvariantCulture)}, "
            + $"nodes={nodeCount}, edges={edgeCount}, annotations={annotationCount}, panels={panelCount}");
    }

    public static void LogSceneWarning(string source, string message)
    {
        if (!ShouldLog())
        {
            return;
        }

        Log("diagram-scene-warning", $"{source}: {message}");
    }

    private static void Log(string stage, string message)
    {
        if (!ShouldLog())
        {
            return;
        }

        string line = $"{DateTimeOffset.Now:O} [{stage}] {message}";
        Trace.WriteLine(line);
        Debug.WriteLine(line);

        try
        {
            string? directory = Path.GetDirectoryName(LogFilePath);
            if (!string.IsNullOrWhiteSpace(directory))
            {
                Directory.CreateDirectory(directory);
            }

            lock (SyncRoot)
            {
                File.AppendAllText(LogFilePath, line + Environment.NewLine);
            }
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    private static bool ShouldLog()
    {
        return IsEnabled;
    }

    private static bool ResolveIsEnabled()
    {
        string? rawValue = Environment.GetEnvironmentVariable(DiagnosticsEnabledEnvironmentVariable);
        if (string.IsNullOrWhiteSpace(rawValue))
        {
            return false;
        }

        string value = rawValue.Trim();
        return value.Equals("1", StringComparison.OrdinalIgnoreCase)
            || value.Equals("true", StringComparison.OrdinalIgnoreCase)
            || value.Equals("yes", StringComparison.OrdinalIgnoreCase)
            || value.Equals("on", StringComparison.OrdinalIgnoreCase)
            || value.Equals("debug", StringComparison.OrdinalIgnoreCase);
    }

    private static void LogRawNodeSamples(JsonElement? nodes)
    {
        if (nodes is not { ValueKind: JsonValueKind.Array })
        {
            Log("RawNodeSample", "none");
            return;
        }

        int index = 0;
        foreach (JsonElement node in nodes.Value.EnumerateArray().Where(item => item.ValueKind == JsonValueKind.Object).Take(5))
        {
            JsonElement? bbox = FindElement(node, "bbox_px", "bbox", "boundingBox", "bounding_box");
            double[] bboxValues = ReadNumberArray(bbox).Take(4).ToArray();
            (double Width, double Height)? xyxy = bboxValues.Length >= 4
                ? (Math.Abs(bboxValues[2] - bboxValues[0]), Math.Abs(bboxValues[3] - bboxValues[1]))
                : null;
            (double Width, double Height)? xywh = bboxValues.Length >= 4
                ? (bboxValues[2], bboxValues[3])
                : null;

            Log(
                "RawNodeSample",
                $"#{index}: id={FirstString(node, "id", "node_id", "nodeId") ?? "empty"}, "
                + $"label={FirstString(node, "label", "name", "tag", "class_final", "class_text") ?? "empty"}, "
                + $"category={FirstString(node, "category", "type", "tag") ?? "empty"}, "
                + $"bbox_px={FormatJsonElement(bbox)}, bboxLength={bboxValues.Length}, "
                + $"xyxySize={FormatSize(xyxy)}, xywhSize={FormatSize(xywh)}, "
                + $"normalizedSuspected={LooksNormalized(bboxValues)}");
            index++;
        }
    }

    private static void LogRawEdgeSamples(JsonElement? edges)
    {
        if (edges is not { ValueKind: JsonValueKind.Array })
        {
            Log("RawEdgeSample", "none");
            return;
        }

        int index = 0;
        foreach (JsonElement edge in edges.Value.EnumerateArray().Where(item => item.ValueKind == JsonValueKind.Object).Take(5))
        {
            JsonElement? polyline = FindElement(edge, "polyline_px", "polyline", "points");
            IReadOnlyList<(double X, double Y)> points = ReadPoints(polyline);
            Log(
                "RawEdgeSample",
                $"#{index}: id={FirstString(edge, "id", "edge_id", "edgeId") ?? "empty"}, "
                + $"source={FirstString(edge, "source", "from_node", "fromNode", "from", "a") ?? "empty"}, "
                + $"target={FirstString(edge, "target", "to_node", "toNode", "to", "b") ?? "empty"}, "
                + $"pointCount={points.Count}, bounds={FormatPointBounds(points)}, "
                + $"normalizedSuspected={LooksNormalized(points.SelectMany(point => new[] { point.X, point.Y }).ToArray())}");
            index++;
        }
    }

    private static void LogSceneNodeSamples(DiagramScene scene)
    {
        int index = 0;
        foreach (DiagramNode node in scene.Nodes.Take(5))
        {
            Log(
                "SceneNodeSample",
                $"#{index}: id={node.Id}, template={node.TemplateKey}, type={node.Type}, "
                + $"x={FormatNumber(node.X)}, y={FormatNumber(node.Y)}, "
                + $"width={FormatNumber(node.Width)}, height={FormatNumber(node.Height)}, rawDelta=unavailable");
            index++;
        }
    }

    private static void LogSceneEdgeSamples(DiagramScene scene)
    {
        int index = 0;
        foreach (DiagramEdge edge in scene.Edges.Take(5))
        {
            IReadOnlyList<(double X, double Y)> points = edge.Segments
                .SelectMany(segment => new[] { (segment.X1, segment.Y1), (segment.X2, segment.Y2) })
                .ToArray();
            Log(
                "SceneEdgeSample",
                $"#{index}: id={edge.Id}, source={edge.From}, target={edge.To}, "
                + $"pointCount={points.Count}, bounds={FormatPointBounds(points)}");
            index++;
        }
    }

    private static void LogBoundsSummary(string source, DiagramScene scene)
    {
        Rect nodeBounds = ComputeNodeBounds(scene.Nodes);
        Rect edgeBounds = ComputeEdgeBounds(scene.Edges);
        Rect connectedEdgeBounds = ComputeConnectedEdgeBounds(scene.Edges);
        Rect annotationBounds = ComputeAnnotationBounds(scene.Annotations);
        Rect finalBounds = ComputeUnion(nodeBounds, edgeBounds, annotationBounds, ComputePanelBounds(scene.Panels));
        bool edgeOverExpands = !edgeBounds.IsEmpty
            && !nodeBounds.IsEmpty
            && (edgeBounds.Width > nodeBounds.Width * 3d || edgeBounds.Height > nodeBounds.Height * 3d);

        Log(
            "BoundsSummary",
            $"{source}: sceneBounds={FormatRect(new Rect(0d, 0d, scene.Width, scene.Height))}, "
            + $"nodeBounds={FormatRect(nodeBounds)}, edgeBounds={FormatRect(edgeBounds)}, "
            + $"connectedEdgeBounds={FormatRect(connectedEdgeBounds)}, "
            + $"annotationBounds={FormatRect(annotationBounds)}, finalContentBounds={FormatRect(finalBounds)}, "
            + $"edgeOverExpandsBounds={edgeOverExpands}");
    }

    private static JsonElement? FindArray(JsonElement element, params string[] names)
    {
        foreach (string name in names)
        {
            JsonElement? candidate = FindElement(element, name);
            if (candidate is { ValueKind: JsonValueKind.Array })
            {
                return candidate;
            }
        }

        return null;
    }

    private static JsonElement? FindElement(JsonElement element, params string[] names)
    {
        if (element.ValueKind != JsonValueKind.Object)
        {
            return null;
        }

        foreach (string name in names)
        {
            foreach (JsonProperty property in element.EnumerateObject())
            {
                if (string.Equals(property.Name, name, StringComparison.OrdinalIgnoreCase))
                {
                    return property.Value;
                }
            }
        }

        return null;
    }

    private static string ResolvePayloadType(JsonElement payload)
    {
        if (FindElement(payload, "image_size_px") is { ValueKind: JsonValueKind.Array }
            && FindArray(payload, "nodes") is not null
            && FindArray(payload, "edges") is not null)
        {
            return "AI graph";
        }

        if (FindElement(payload, "schemaVersion", "schema_version", "metadata", "texts") is not null)
        {
            return "analysis document";
        }

        if (FindElement(payload, "width", "height") is not null
            && FindArray(payload, "nodes") is not null)
        {
            return "legacy scene";
        }

        return "unknown";
    }

    private static string DescribeWrapper(JsonElement root, JsonElement payload)
    {
        if (root.ValueKind != JsonValueKind.Object)
        {
            return root.ValueKind.ToString();
        }

        string[] wrapperKeys = ["data", "result", "analysis", "drawing"];
        string present = string.Join(
            "|",
            wrapperKeys.Where(key => FindElement(root, key) is { ValueKind: JsonValueKind.Object }));

        return string.IsNullOrWhiteSpace(present)
            ? "none"
            : $"{present};unwrapped={(root.GetRawText() == payload.GetRawText() ? "no" : "yes")}";
    }

    private static int GetArrayCount(JsonElement? value)
    {
        return value is { ValueKind: JsonValueKind.Array } ? value.Value.GetArrayLength() : 0;
    }

    private static string FormatImageOrSceneSize(JsonElement? imageSize, JsonElement? width, JsonElement? height)
    {
        if (imageSize is not null)
        {
            return FormatJsonElement(imageSize);
        }

        if (width is not null || height is not null)
        {
            return $"({FormatJsonElement(width)},{FormatJsonElement(height)})";
        }

        return "unknown";
    }

    private static string EstimateCoordinateSchema(JsonElement? nodes, JsonElement? edges)
    {
        List<double> values = [];

        if (nodes is { ValueKind: JsonValueKind.Array })
        {
            values.AddRange(nodes.Value.EnumerateArray()
                .Select(item => FindElement(item, "bbox_px", "bbox"))
                .SelectMany(ReadNumberArray)
                .Take(40));
        }

        if (edges is { ValueKind: JsonValueKind.Array } && values.Count < 40)
        {
            values.AddRange(edges.Value.EnumerateArray()
                .Select(item => FindElement(item, "polyline_px", "polyline"))
                .SelectMany(ReadNumberArray)
                .Take(40 - values.Count));
        }

        if (values.Count == 0)
        {
            return "unknown";
        }

        return LooksNormalized(values) ? "normalized-suspected" : "pixel-or-drawing-units";
    }

    private static string EstimateBboxFormat(JsonElement? nodes)
    {
        if (nodes is not { ValueKind: JsonValueKind.Array })
        {
            return "unknown";
        }

        foreach (JsonElement node in nodes.Value.EnumerateArray())
        {
            double[] bbox = ReadNumberArray(FindElement(node, "bbox_px", "bbox")).Take(4).ToArray();
            if (bbox.Length < 4)
            {
                continue;
            }

            double xyxyWidth = bbox[2] - bbox[0];
            double xyxyHeight = bbox[3] - bbox[1];
            return xyxyWidth > 0d && xyxyHeight > 0d
                ? "xyxy-suspected"
                : "xywh-or-unknown";
        }

        return "unknown";
    }

    private static string? FirstString(JsonElement element, params string[] keys)
    {
        foreach (string key in keys)
        {
            JsonElement? value = FindElement(element, key);
            if (value is null)
            {
                continue;
            }

            if (value.Value.ValueKind == JsonValueKind.String)
            {
                return value.Value.GetString();
            }

            if (value.Value.ValueKind is JsonValueKind.Number or JsonValueKind.True or JsonValueKind.False)
            {
                return value.Value.ToString();
            }
        }

        return null;
    }

    private static IEnumerable<double> ReadNumberArray(JsonElement? value)
    {
        if (value is null)
        {
            yield break;
        }

        if (value.Value.ValueKind == JsonValueKind.Number && value.Value.TryGetDouble(out double number))
        {
            yield return number;
            yield break;
        }

        if (value.Value.ValueKind != JsonValueKind.Array)
        {
            yield break;
        }

        foreach (JsonElement item in value.Value.EnumerateArray())
        {
            if (item.ValueKind == JsonValueKind.Number && item.TryGetDouble(out number))
            {
                yield return number;
            }
            else if (item.ValueKind == JsonValueKind.Array)
            {
                foreach (double nested in ReadNumberArray(item))
                {
                    yield return nested;
                }
            }
        }
    }

    private static IReadOnlyList<(double X, double Y)> ReadPoints(JsonElement? value)
    {
        if (value is not { ValueKind: JsonValueKind.Array })
        {
            return Array.Empty<(double X, double Y)>();
        }

        List<(double X, double Y)> points = [];
        foreach (JsonElement point in value.Value.EnumerateArray())
        {
            double[] values = ReadNumberArray(point).Take(2).ToArray();
            if (values.Length >= 2)
            {
                points.Add((values[0], values[1]));
            }
        }

        return points;
    }

    private static bool LooksNormalized(IReadOnlyList<double> values)
    {
        return values.Count > 0 && values.All(value => value >= 0d && value <= 1.1d);
    }

    private static string FormatRaw(string? value)
    {
        return string.IsNullOrWhiteSpace(value) ? "unset" : value.Trim();
    }

    private static string RedactAndTruncate(string? value, int maxLength)
    {
        if (string.IsNullOrWhiteSpace(value))
        {
            return string.Empty;
        }

        string text = value.Trim();
        text = System.Text.RegularExpressions.Regex.Replace(
            text,
            @"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,""}]+",
            "$1[redacted]");
        text = System.Text.RegularExpressions.Regex.Replace(
            text,
            @"(?i)(""(?:access_?token|refresh_?token|token)""\s*:\s*"")[^""]*",
            "$1[redacted]");
        text = System.Text.RegularExpressions.Regex.Replace(
            text,
            @"(?i)((?:access_?token|refresh_?token|token)\s*[:=]\s*)[^\s,""}]+",
            "$1[redacted]");

        return text.Length <= maxLength
            ? text
            : text[..maxLength] + "...";
    }

    private static string FormatJsonElement(JsonElement? value)
    {
        if (value is null)
        {
            return "none";
        }

        string raw = value.Value.ValueKind == JsonValueKind.String
            ? value.Value.GetString() ?? string.Empty
            : value.Value.GetRawText();
        return raw.Length > 160 ? raw[..160] + "..." : raw;
    }

    private static string FormatSize((double Width, double Height)? size)
    {
        return size is null
            ? "unknown"
            : $"({FormatNumber(size.Value.Width)},{FormatNumber(size.Value.Height)})";
    }

    private static string FormatPointBounds(IReadOnlyList<(double X, double Y)> points)
    {
        if (points.Count == 0)
        {
            return "empty";
        }

        return $"minX={FormatNumber(points.Min(point => point.X))}, "
            + $"maxX={FormatNumber(points.Max(point => point.X))}, "
            + $"minY={FormatNumber(points.Min(point => point.Y))}, "
            + $"maxY={FormatNumber(points.Max(point => point.Y))}";
    }

    private static bool IsLocalId(string value)
    {
        return value.StartsWith("local-", StringComparison.OrdinalIgnoreCase);
    }

    private static double EstimateBoundsPadding(Rect rawContentBounds, Rect effectiveContentBounds)
    {
        if (rawContentBounds.IsEmpty || effectiveContentBounds.IsEmpty)
        {
            return 0d;
        }

        return Math.Max(
            Math.Abs(rawContentBounds.X - effectiveContentBounds.X),
            Math.Abs(rawContentBounds.Y - effectiveContentBounds.Y));
    }

    private static string FormatBoundingBox(AnalysisBoundingBox? bbox)
    {
        if (bbox is null)
        {
            return "none";
        }

        return $"x={FormatNumber(bbox.XMin)}, y={FormatNumber(bbox.YMin)}, width={FormatNumber(bbox.Width)}, height={FormatNumber(bbox.Height)}";
    }

    private static string FormatNode(DiagramNode? node)
    {
        if (node is null)
        {
            return "none";
        }

        return $"x={FormatNumber(node.X)}, y={FormatNumber(node.Y)}, width={FormatNumber(node.Width)}, height={FormatNumber(node.Height)}";
    }

    private static string FormatPolyline(IReadOnlyList<IReadOnlyList<double>>? polyline)
    {
        if (polyline is null || polyline.Count == 0)
        {
            return "none";
        }

        return string.Join(
            " -> ",
            polyline
                .Where(point => point.Count >= 2)
                .Select(point => $"({FormatNumber(point[0])},{FormatNumber(point[1])})"));
    }

    private static string FormatSegments(IReadOnlyList<DiagramSegment>? segments)
    {
        if (segments is null || segments.Count == 0)
        {
            return "none";
        }

        return string.Join(
            " | ",
            segments.Select(segment =>
                $"({FormatNumber(segment.X1)},{FormatNumber(segment.Y1)})->({FormatNumber(segment.X2)},{FormatNumber(segment.Y2)})"));
    }

    private static (double minX, double maxX, double minY, double maxY) ComputeSceneBounds(DiagramScene scene)
    {
        List<double> xs = [];
        List<double> ys = [];

        foreach (DiagramNode node in scene.Nodes)
        {
            xs.Add(node.X);
            xs.Add(node.X + node.Width);
            ys.Add(node.Y);
            ys.Add(node.Y + node.Height);
        }

        foreach (DiagramEdge edge in scene.Edges)
        {
            foreach (DiagramSegment segment in edge.Segments)
            {
                xs.Add(segment.X1);
                xs.Add(segment.X2);
                ys.Add(segment.Y1);
                ys.Add(segment.Y2);
            }
        }

        foreach (DiagramAnnotation annotation in scene.Annotations)
        {
            xs.Add(annotation.X);
            xs.Add(annotation.X + annotation.Width);
            ys.Add(annotation.Y);
            ys.Add(annotation.Y + annotation.Height);
        }

        foreach (DiagramPanel panel in scene.Panels)
        {
            xs.Add(panel.X);
            xs.Add(panel.X + panel.Width);
            ys.Add(panel.Y);
            ys.Add(panel.Y + panel.Height);
        }

        return xs.Count == 0
            ? (double.NaN, double.NaN, double.NaN, double.NaN)
            : (xs.Min(), xs.Max(), ys.Min(), ys.Max());
    }

    private static Rect ComputeNodeBounds(IReadOnlyList<DiagramNode> nodes)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramNode node in nodes)
        {
            bounds.Union(new Rect(node.X, node.Y, Math.Max(0d, node.Width), Math.Max(0d, node.Height)));
        }

        return bounds;
    }

    private static Rect ComputeEdgeBounds(IReadOnlyList<DiagramEdge> edges)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramEdge edge in edges)
        {
            foreach (DiagramSegment segment in edge.Segments)
            {
                double minX = Math.Min(segment.X1, segment.X2);
                double minY = Math.Min(segment.Y1, segment.Y2);
                double width = Math.Abs(segment.X2 - segment.X1);
                double height = Math.Abs(segment.Y2 - segment.Y1);
                bounds.Union(new Rect(minX, minY, width, height));
            }
        }

        return bounds;
    }

    private static Rect ComputeConnectedEdgeBounds(IReadOnlyList<DiagramEdge> edges)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramEdge edge in edges)
        {
            if (string.IsNullOrWhiteSpace(edge.From) || string.IsNullOrWhiteSpace(edge.To))
            {
                continue;
            }

            foreach (DiagramSegment segment in edge.Segments)
            {
                double minX = Math.Min(segment.X1, segment.X2);
                double minY = Math.Min(segment.Y1, segment.Y2);
                double width = Math.Abs(segment.X2 - segment.X1);
                double height = Math.Abs(segment.Y2 - segment.Y1);
                bounds.Union(new Rect(minX, minY, width, height));
            }
        }

        return bounds;
    }

    private static Rect ComputeAnnotationBounds(IReadOnlyList<DiagramAnnotation> annotations)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramAnnotation annotation in annotations)
        {
            bounds.Union(new Rect(annotation.X, annotation.Y, Math.Max(0d, annotation.Width), Math.Max(0d, annotation.Height)));
        }

        return bounds;
    }

    private static Rect ComputePanelBounds(IReadOnlyList<DiagramPanel> panels)
    {
        Rect bounds = Rect.Empty;
        foreach (DiagramPanel panel in panels)
        {
            bounds.Union(new Rect(panel.X, panel.Y, Math.Max(0d, panel.Width), Math.Max(0d, panel.Height)));
        }

        return bounds;
    }

    private static Rect ComputeUnion(params Rect[] values)
    {
        Rect bounds = Rect.Empty;
        foreach (Rect value in values)
        {
            if (!value.IsEmpty)
            {
                bounds.Union(value);
            }
        }

        return bounds;
    }

    private static string FormatRect(Rect rect)
    {
        return rect.IsEmpty
            ? "empty"
            : $"({FormatNumber(rect.X)},{FormatNumber(rect.Y)},{FormatNumber(rect.Width)},{FormatNumber(rect.Height)})";
    }

    private static double SafeAspectRatio(double width, double height)
    {
        return height > 0d && double.IsFinite(width) && double.IsFinite(height)
            ? width / height
            : double.NaN;
    }

    private static string FormatNumber(double value)
    {
        return double.IsNaN(value)
            ? "NaN"
            : value.ToString("0.##", CultureInfo.InvariantCulture);
    }
}
