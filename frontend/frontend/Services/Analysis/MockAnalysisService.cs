using System;
using System.Threading;
using System.Threading.Tasks;
using frontend.Models;
using frontend.Models.Diagram;

namespace frontend.Services.Analysis;

public class MockAnalysisService : IAnalysisService
{
    public async Task<AnalysisResult> AnalyzeAsync(
        DrawingFile drawingFile,
        Action<int, string> progressCallback,
        bool simulateFailure,
        CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(drawingFile);
        ArgumentNullException.ThrowIfNull(progressCallback);

        (int Progress, string Message)[] steps =
        [
            (0, "Validating the uploaded drawing file."),
            (30, "Extracting symbols and labels."),
            (60, "Resolving connections and scene layout."),
            (100, "Preparing the automatic renderer output.")
        ];

        foreach ((int progress, string message) in steps)
        {
            cancellationToken.ThrowIfCancellationRequested();
            progressCallback(progress, message);
            await Task.Delay(progress == 100 ? 300 : 700, cancellationToken);

            if (simulateFailure && progress == 60)
            {
                throw new InvalidOperationException("The mock analysis service failed while preparing the automatic renderer result.");
            }
        }

        string drawingName = System.IO.Path.GetFileNameWithoutExtension(drawingFile.FileName);

        return new AnalysisResult
        {
            Summary = $"{drawingName}: the mock pipeline produced a renderer/asset integration dev scene with explicit symbolAssetKey nodes and fallback nodes for tank, valve, and pump symbols.",
            DiagramScene = CreateMockDiagramScene(),
            ExtractedObjects =
            [
                "Tank T-201 (explicit asset)",
                "Valve V-201 (explicit asset)",
                "Pump P-201 (explicit asset)",
                "Tank T-202 (fallback asset)",
                "Valve V-202 (fallback asset)",
                "Pump P-202 (fallback asset)",
                "Panel Renderer Dev Scene"
            ],
            Connections =
            [
                "tank-asset -> valve-asset",
                "valve-asset -> pump-asset",
                "tank-fallback -> valve-fallback",
                "valve-fallback -> pump-fallback"
            ],
            ReviewIssues =
            [
                new ReviewIssue
                {
                    Id = "RI-001",
                    Title = "Explicit asset row should show PNG-backed symbols",
                    Severity = "Medium",
                    Description = "The top row uses symbolAssetKey values and should render the tank, valve, and pump from Assets/DiagramSymbols without falling back to placeholder geometry."
                },
                new ReviewIssue
                {
                    Id = "RI-002",
                    Title = "Fallback row should resolve assets from templateKey/type",
                    Severity = "Medium",
                    Description = "The bottom row leaves symbolAssetKey empty on purpose so the resolver chooses assets from templateKey/type, size, rotation, and state."
                },
                new ReviewIssue
                {
                    Id = "RI-003",
                    Title = "Panel, pipes, and annotations should still use the existing renderer path",
                    Severity = "Low",
                    Description = "The scene keeps the current Canvas + ItemsControl flow for pipes, the numeric panel, and annotation overlays."
                }
            ],
            GeneratedDrawingSummary = "The dev scene is optimized for renderer and asset-link verification. The top row uses explicit symbolAssetKey values, the bottom row exercises asset fallback, and pipes/panel/annotations stay on the same renderer path.",
            ReflectedElements =
            [
                "6 nodes rendered",
                "4 routed pipes rendered",
                "1 numeric status panel rendered",
                "3 annotations rendered"
            ],
            VisualizationHint = "Top row: explicit symbolAssetKey. Bottom row: no symbolAssetKey, so the resolver falls back to templateKey/type. If any asset lookup fails, the placeholder control should remain visible."
        };
    }

    private static DiagramScene CreateMockDiagramScene()
    {
        return new DiagramScene
        {
            Width = 1680,
            Height = 980,
            BackgroundStyle = new DiagramStyle
            {
                Background = "#10263B"
            },
            Nodes =
            [
                new DiagramNode
                {
                    Id = "tank-asset",
                    Type = "tank",
                    TemplateKey = "tank",
                    SymbolAssetKey = "Tanks/탱크2_l",
                    X = 100,
                    Y = 120,
                    Width = 170,
                    Height = 300,
                    ZIndex = 20,
                    Label = "T-201",
                    FillLevel = 0.72,
                    State = "normal",
                    StateColor = "#2DD681",
                    Style = CreateNodeStyle("#17324D", "#A7D8F0"),
                    LabelStyle = CreateLabelStyle(14)
                },
                new DiagramNode
                {
                    Id = "valve-asset",
                    Type = "valve",
                    TemplateKey = "valve",
                    SymbolAssetKey = "Assets/DiagramSymbols/Valves/Valve_h_green.png",
                    X = 390,
                    Y = 238,
                    Width = 96,
                    Height = 96,
                    ZIndex = 25,
                    Label = "V-201",
                    StateColor = "#30D17A",
                    Style = CreateNodeStyle("#24496F", "#B9E7F8"),
                    LabelStyle = CreateLabelStyle(13)
                },
                new DiagramNode
                {
                    Id = "pump-asset",
                    Type = "pump",
                    TemplateKey = "pump",
                    SymbolAssetKey = "Pumps/Pump_h_red.svg",
                    X = 620,
                    Y = 214,
                    Width = 120,
                    Height = 120,
                    ZIndex = 23,
                    Label = "P-201",
                    AlarmState = "alarm",
                    StateColor = "#FF6B5F",
                    Style = CreateNodeStyle("#17324D", "#8FD8F5"),
                    LabelStyle = CreateLabelStyle(13)
                },
                new DiagramNode
                {
                    Id = "tank-fallback",
                    Type = "tank",
                    TemplateKey = "tank",
                    X = 100,
                    Y = 520,
                    Width = 140,
                    Height = 190,
                    ZIndex = 20,
                    Label = "T-202",
                    FillLevel = 0.38,
                    State = "normal",
                    StateColor = "#36D6FF",
                    Style = CreateNodeStyle("#17324D", "#A7D8F0"),
                    LabelStyle = CreateLabelStyle(14)
                },
                new DiagramNode
                {
                    Id = "valve-fallback",
                    Type = "valve",
                    TemplateKey = "valve",
                    X = 400,
                    Y = 565,
                    Width = 72,
                    Height = 72,
                    Rotation = 90,
                    ZIndex = 25,
                    Label = "V-202",
                    AlarmState = "alarm",
                    StateColor = "#FF5252",
                    Style = CreateNodeStyle("#24496F", "#B9E7F8"),
                    LabelStyle = CreateLabelStyle(13)
                },
                new DiagramNode
                {
                    Id = "pump-fallback",
                    Type = "pump",
                    TemplateKey = "pump",
                    X = 620,
                    Y = 540,
                    Width = 96,
                    Height = 120,
                    ZIndex = 23,
                    Label = "P-202",
                    State = "normal",
                    StateColor = "#36D6FF",
                    Style = CreateNodeStyle("#17324D", "#8FD8F5"),
                    LabelStyle = CreateLabelStyle(13)
                }
            ],
            Edges =
            [
                new DiagramEdge
                {
                    Id = "pipe-top-1",
                    From = "tank-asset",
                    To = "valve-asset",
                    Color = "#36D6FF",
                    StrokeWidth = 4,
                    ZIndex = 5,
                    Segments =
                    [
                        new DiagramSegment { X1 = 270, Y1 = 290, X2 = 370, Y2 = 290 },
                        new DiagramSegment { X1 = 370, Y1 = 290, X2 = 370, Y2 = 286 },
                        new DiagramSegment { X1 = 370, Y1 = 286, X2 = 390, Y2 = 286 }
                    ]
                },
                new DiagramEdge
                {
                    Id = "pipe-top-2",
                    From = "valve-asset",
                    To = "pump-asset",
                    Color = "#36D6FF",
                    StrokeWidth = 4,
                    ZIndex = 5,
                    Segments =
                    [
                        new DiagramSegment { X1 = 486, Y1 = 286, X2 = 620, Y2 = 286 }
                    ]
                },
                new DiagramEdge
                {
                    Id = "pipe-bottom-1",
                    From = "tank-fallback",
                    To = "valve-fallback",
                    Color = "#36D6FF",
                    StrokeWidth = 4,
                    ZIndex = 5,
                    Segments =
                    [
                        new DiagramSegment { X1 = 240, Y1 = 610, X2 = 360, Y2 = 610 },
                        new DiagramSegment { X1 = 360, Y1 = 610, X2 = 360, Y2 = 601 },
                        new DiagramSegment { X1 = 360, Y1 = 601, X2 = 400, Y2 = 601 }
                    ]
                },
                new DiagramEdge
                {
                    Id = "pipe-bottom-2",
                    From = "valve-fallback",
                    To = "pump-fallback",
                    Color = "#36D6FF",
                    StrokeWidth = 4,
                    ZIndex = 5,
                    Segments =
                    [
                        new DiagramSegment { X1 = 472, Y1 = 601, X2 = 620, Y2 = 601 }
                    ]
                }
            ],
            Panels =
            [
                new DiagramPanel
                {
                    Id = "panel-dev",
                    Title = "Renderer Dev Scene",
                    Value = "asset=3 / fallback=3",
                    Unit = string.Empty,
                    PanelStyle = "metric",
                    AlarmState = "warning",
                    StateColor = "#FFC857",
                    X = 930,
                    Y = 180,
                    Width = 280,
                    Height = 120,
                    ZIndex = 30,
                    Style = new DiagramStyle
                    {
                        Background = "#12324C",
                        BorderThickness = 2
                    },
                    LabelStyle = CreateLabelStyle(13)
                }
            ],
            Annotations =
            [
                new DiagramAnnotation
                {
                    Id = "ann-title",
                    Text = "DEV SCENE: ASSET LINK + FALLBACK VERIFICATION",
                    X = 96,
                    Y = 52,
                    ZIndex = 40,
                    Style = new DiagramTextStyle
                    {
                        Color = "#D7ECF6",
                        FontSize = 22,
                        FontWeight = "Bold"
                    }
                },
                new DiagramAnnotation
                {
                    Id = "ann-explicit",
                    Text = "Top row: explicit symbolAssetKey",
                    X = 100,
                    Y = 92,
                    ZIndex = 40,
                    Style = new DiagramTextStyle
                    {
                        Color = "#8FE7FF",
                        FontSize = 16,
                        FontWeight = "SemiBold"
                    }
                },
                new DiagramAnnotation
                {
                    Id = "ann-fallback",
                    Text = "Bottom row: fallback via templateKey/type",
                    X = 100,
                    Y = 474,
                    ZIndex = 40,
                    Style = new DiagramTextStyle
                    {
                        Color = "#FFD98A",
                        FontSize = 16,
                        FontWeight = "Bold"
                    }
                }
            ]
        };
    }

    private static DiagramStyle CreateNodeStyle(string fill, string stroke)
    {
        return new DiagramStyle
        {
            Fill = fill,
            Stroke = stroke,
            StrokeWidth = 3
        };
    }

    private static DiagramTextStyle CreateLabelStyle(double fontSize)
    {
        return new DiagramTextStyle
        {
            Color = "#F4FBFF",
            FontSize = fontSize,
            FontWeight = "SemiBold"
        };
    }
}
