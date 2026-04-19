using System.Globalization;
using System.IO;

namespace frontend.Models;

public class DrawingFile
{
    public string FileName { get; init; } = string.Empty;

    public string FilePath { get; init; } = string.Empty;

    public string Extension { get; init; } = string.Empty;

    public long FileSizeBytes { get; init; }

    public string DisplaySize => FormatFileSize(FileSizeBytes);

    public static DrawingFile FromPath(string filePath)
    {
        FileInfo fileInfo = new(filePath);

        return new DrawingFile
        {
            FileName = fileInfo.Name,
            FilePath = fileInfo.FullName,
            Extension = fileInfo.Extension.ToLowerInvariant(),
            FileSizeBytes = fileInfo.Exists ? fileInfo.Length : 0
        };
    }

    private static string FormatFileSize(long bytes)
    {
        if (bytes <= 0)
        {
            return "0 B";
        }

        string[] units = ["B", "KB", "MB", "GB"];
        double size = bytes;
        int unitIndex = 0;

        while (size >= 1024 && unitIndex < units.Length - 1)
        {
            size /= 1024;
            unitIndex++;
        }

        return string.Format(
            CultureInfo.InvariantCulture,
            size >= 100 || unitIndex == 0 ? "{0:0} {1}" : "{0:0.0} {1}",
            size,
            units[unitIndex]);
    }
}
