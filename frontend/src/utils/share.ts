export type ShareOutcome = "shared" | "copied" | "downloaded" | "cancelled";

async function fetchBlob(url: string): Promise<Blob> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error("Failed to load generated file.");
  }
  return response.blob();
}

function triggerBrowserDownload(blob: Blob, filename: string): void {
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
  }
}

/**
 * Always download the generated PNG/MP4 directly to the device's Downloads folder.
 */
export async function downloadAsset(params: {
  url: string;
  filename: string;
}): Promise<void> {
  const blob = await fetchBlob(params.url);
  triggerBrowserDownload(blob, params.filename);
}

/**
 * Share the generated PNG/MP4:
 * 1. Native Web Share API with files (iOS Safari, Android Chrome, macOS Safari AirDrop/Messages)
 * 2. Clipboard image copy on desktop browsers without file Web Share (e.g. macOS Chrome -> ⌘V paste)
 * 3. Direct file download fallback when neither share nor clipboard is available
 */
export async function shareAsset(params: {
  url: string;
  filename: string;
  title: string;
  mimeType: "image/png" | "video/mp4";
}): Promise<ShareOutcome> {
  const { url, filename, title, mimeType } = params;
  const blob = await fetchBlob(url);
  const resolvedType = blob.type || mimeType;
  const file = new File([blob], filename, { type: resolvedType });

  const nav = navigator as Navigator & {
    canShare?: (data: ShareData) => boolean;
  };

  if (typeof nav.share === "function" && typeof nav.canShare === "function") {
    const shareData: ShareData = { files: [file], title };
    if (nav.canShare(shareData)) {
      try {
        await nav.share(shareData);
        return "shared";
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return "cancelled";
        }
        // Fall through to clipboard or download if Web Share rejects
      }
    }
  }

  // Desktop Chrome/Edge fallback: copy PNG directly to clipboard for instant ⌘V paste
  if (
    resolvedType === "image/png" &&
    typeof navigator.clipboard?.write === "function" &&
    typeof ClipboardItem !== "undefined"
  ) {
    try {
      await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
      return "copied";
    } catch {
      // Fall through to direct download if clipboard permission is denied
    }
  }

  triggerBrowserDownload(blob, filename);
  return "downloaded";
}

/** Backward-compatible alias for legacy callers. */
export const saveOrShareAsset = shareAsset;
