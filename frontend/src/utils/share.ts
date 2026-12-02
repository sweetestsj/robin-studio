export type ShareOutcome = "shared" | "downloaded" | "cancelled";

/**
 * Save or share a generated PNG/MP4 to the user's phone.
 * Prefers Web Share API with `files` (works on iPhone Safari & Android Chrome),
 * and falls back to an `<a download>` blob download on desktop/unsupported browsers.
 */
export async function saveOrShareAsset(params: {
  url: string;
  filename: string;
  title: string;
  mimeType: "image/png" | "video/mp4";
}): Promise<ShareOutcome> {
  const { url, filename, title, mimeType } = params;
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error("파일을 불러오지 못했어요.");
  }
  const blob = await response.blob();
  const file = new File([blob], filename, { type: blob.type || mimeType });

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
        // Fall through to direct download if Web Share rejects
      }
    }
  }

  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    return "downloaded";
  } finally {
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }
}
