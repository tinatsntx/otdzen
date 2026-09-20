export const MAX_SCREENSHOT_BYTES = 4 * 1024 * 1024;
export const MAX_REPORT_BODY_BYTES = 6 * 1024 * 1024;

export type ReportScreenshot = {
  contentType: "image/png" | "image/jpeg";
  base64: string;
};

export function reportValidationError(route: string, appVersion: string, screenshot: ReportScreenshot | null, note: string): string | null {
  const hasControlCharacter = Array.from(route).some((character) => character.charCodeAt(0) < 32 || character.charCodeAt(0) === 127);
  if (!/^\/(?!\/)[^\s?#\\]*$/.test(route) || hasControlCharacter || route.length > 2048) {
    return "The page address is missing or invalid. Reopen this report from the page with the problem.";
  }
  if (appVersion.trim() !== appVersion || !/^[A-Za-z0-9][A-Za-z0-9._+-]{0,99}$/.test(appVersion)) {
    return "This app version is unavailable. Reload the app before reporting a problem.";
  }
  if (!screenshot?.base64) return "Attach or capture a screenshot before sending.";
  if (note.length > 1000) return "Keep your note to 1,000 characters.";
  return null;
}

export async function readScreenshot(file: Blob): Promise<ReportScreenshot> {
  if (!["image/png", "image/jpeg"].includes(file.type) || !file.size || file.size > MAX_SCREENSHOT_BYTES) {
    throw new Error("Choose a PNG or JPEG screenshot up to 4 MiB.");
  }
  const dataUrl = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read this screenshot. Try attaching it again."));
    reader.readAsDataURL(file);
  });
  return { contentType: file.type as ReportScreenshot["contentType"], base64: dataUrl.split(",", 2)[1] };
}

export async function captureScreenshot(): Promise<ReportScreenshot> {
  if (!navigator.mediaDevices?.getDisplayMedia) {
    throw new Error("Screen capture is unavailable in this browser. Attach a screenshot instead.");
  }
  const stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
  const video = document.createElement("video");
  try {
    video.srcObject = stream;
    video.muted = true;
    await video.play();
    if (!video.videoWidth || !video.videoHeight) throw new Error("The selected screen could not be captured.");
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 1920 / video.videoWidth, 1920 / video.videoHeight);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Screen capture is unavailable. Attach a screenshot instead.");
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob((value) => value ? resolve(value) : reject(new Error("Could not capture the selected screen.")), "image/png");
    });
    return await readScreenshot(blob);
  } finally {
    stream.getTracks().forEach((track) => track.stop());
    video.srcObject = null;
  }
}
