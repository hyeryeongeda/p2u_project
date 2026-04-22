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
            Summary = $"{drawingName}: the mock pipeline produced an automatic scene graph with nodes, pipes, panels, and review issues.",
            DiagramScene = CreateMockDiagramScene(),
            ExtractedObjects =
            [
                "Tank T-101",
                "Valve V-210",
                "Pump P-101",
                "Panel Flow"
            ],
            Connections =
            [
                "tank-1 -> valve-1",
                "valve-1 -> pump-1"
            ],
            ReviewIssues =
            [
                new ReviewIssue
                {
                    Id = "RI-001",
                    Title = "Pump discharge label should be verified",
                    Severity = "High",
                    Description = "The OCR confidence near pump P-101 is lower than the rest of the scene."
                },
                new ReviewIssue
                {
                    Id = "RI-002",
                    Title = "Valve orientation needs confirmation",
                    Severity = "Medium",
                    Description = "The automatic result inferred a horizontal valve symbol and should be checked against the source drawing."
                },
                new ReviewIssue
                {
                    Id = "RI-003",
                    Title = "Panel threshold is highlighted",
                    Severity = "Low",
                    Description = "The metric panel is rendered with a warning lamp because the value exceeds the sample warning threshold."
                }
            ],
            GeneratedDrawingSummary = "The automatic renderer built a first-pass HMI/P&ID style scene from the backend-style scene graph without manual placement.",
            ReflectedElements =
            [
                "3 nodes rendered",
                "2 routed pipes rendered",
                "1 numeric status panel rendered"
            ],
            VisualizationHint = "This mock result exercises the new scene graph renderer path. Manual review remains optional and happens after the first automatic output."
        };
    }

    private static DiagramScene CreateMockDiagramScene()
    {
        return new DiagramScene
        {
            Width = 1600,
            Height = 900,
            BackgroundStyle = new DiagramStyle
            {
                Background = "#10263B"
            },
            Nodes =
            [
                new DiagramNode
                {
                    Id = "tank-1",
                    Type = "tank",
                    TemplateKey = "tank",
                    X = 120,
                    Y = 150,
                    Width = 150,
                    Height = 280,
                    ZIndex = 20,
                    Label = "T-101",
                    FillLevel = 0.68,
                    State = "normal",
                    StateColor = "#2DD681",
                    Style = new DiagramStyle
                    {
                        Fill = "#17324D",
                        Stroke = "#A7D8F0",
                        StrokeWidth = 3
                    },
                    LabelStyle = new DiagramTextStyle
                    {
                        Color = "#F4FBFF",
                        FontSize = 14,
                        FontWeight = "SemiBold"
                    }
                },
                new DiagramNode
                {
                    Id = "valve-1",
                    Type = "valve",
                    TemplateKey = "valve",
                    X = 470,
                    Y = 250,
                    Width = 72,
                    Height = 72,
                    ZIndex = 25,
                    Label = "V-210",
                    AlarmState = "warning",
                    StateColor = "#FFC857",
                    Style = new DiagramStyle
                    {
                        Fill = "#24496F",
                        Stroke = "#B9E7F8",
                        StrokeWidth = 3
                    },
                    LabelStyle = new DiagramTextStyle
                    {
                        Color = "#F4FBFF",
                        FontSize = 13,
                        FontWeight = "SemiBold"
                    }
                },
                new DiagramNode
                {
                    Id = "pump-1",
                    Type = "pump",
                    TemplateKey = "pump",
                    X = 660,
                    Y = 218,
                    Width = 110,
                    Height = 110,
                    ZIndex = 22,
                    Label = "P-101",
                    State = "normal",
                    StateColor = "#36D6FF",
                    Style = new DiagramStyle
                    {
                        Fill = "#17324D",
                        Stroke = "#8FD8F5",
                        StrokeWidth = 3
                    },
                    LabelStyle = new DiagramTextStyle
                    {
                        Color = "#F4FBFF",
                        FontSize = 13,
                        FontWeight = "SemiBold"
                    }
                }
            ],
            Edges =
            [
                new DiagramEdge
                {
                    Id = "pipe-1",
                    From = "tank-1",
                    To = "valve-1",
                    Color = "#36D6FF",
                    StrokeWidth = 4,
                    ZIndex = 5,
                    Segments =
                    [
                        new DiagramSegment { X1 = 270, Y1 = 290, X2 = 410, Y2 = 290 },
                        new DiagramSegment { X1 = 410, Y1 = 290, X2 = 410, Y2 = 286 },
                        new DiagramSegment { X1 = 410, Y1 = 286, X2 = 470, Y2 = 286 }
                    ]
                },
                new DiagramEdge
                {
                    Id = "pipe-2",
                    From = "valve-1",
                    To = "pump-1",
                    Color = "#36D6FF",
                    StrokeWidth = 4,
                    ZIndex = 5,
                    Segments =
                    [
                        new DiagramSegment { X1 = 542, Y1 = 286, X2 = 650, Y2 = 286 }
                    ]
                }
            ],
            Panels =
            [
                new DiagramPanel
                {
                    Id = "panel-1",
                    Title = "Flow",
                    Value = "23.4",
                    Unit = "L/min",
                    PanelStyle = "metric",
                    AlarmState = "warning",
                    StateColor = "#FFC857",
                    X = 920,
                    Y = 160,
                    Width = 210,
                    Height = 110,
                    ZIndex = 30,
                    Style = new DiagramStyle
                    {
                        Background = "#12324C",
                        BorderThickness = 2
                    },
                    LabelStyle = new DiagramTextStyle
                    {
                        Color = "#F4FBFF",
                        FontSize = 13,
                        FontWeight = "SemiBold"
                    }
                }
            ],
            Annotations =
            [
                new DiagramAnnotation
                {
                    Id = "ann-1",
                    Text = "AUTO RENDER MVP",
                    X = 118,
                    Y = 80,
                    ZIndex = 40,
                    Style = new DiagramTextStyle
                    {
                        Color = "#D7ECF6",
                        FontSize = 20,
                        FontWeight = "Bold"
                    }
                }
            ]
        };
    }
}
