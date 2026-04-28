namespace frontend.Models;

public static class UploadConstraints
{
    // Keep the frontend guard aligned with the current backend upload limit.
    public const int MaxUploadSizeMb = 50;
    public const long MaxUploadSizeBytes = MaxUploadSizeMb * 1024L * 1024L;
}
