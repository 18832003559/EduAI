// Keep ordinary files intact. The upload API caps images at 20 MP and files at 16 MiB.
export async function sheetFile(file: File): Promise<File> {
  if (!file.type.startsWith("image/") && !/\.(jpe?g|png|webp|bmp|avif)$/i.test(file.name))
    return file;
  const url = URL.createObjectURL(file);
  const image = new Image();
  const canvas = document.createElement("canvas");
  const maxBytes = 16 * 1024 * 1024;
  try {
    image.src = url;
    try {
      await image.decode();
    } catch {
      // Preserve server-side format validation for images the browser cannot decode.
      return file;
    }
    const { naturalWidth: w, naturalHeight: h } = image;
    if (w * h <= 20_000_000 && file.size <= maxBytes) return file;
    const scale = Math.min(1, Math.sqrt(16_000_000 / (w * h)), 8192 / Math.max(w, h));
    canvas.width = Math.max(1, Math.floor(w * scale));
    canvas.height = Math.max(1, Math.floor(h * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("图片处理失败，请降低分辨率后重试");
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    for (const quality of [0.94, 0.85, 0.75]) {
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", quality),
      );
      if (blob && blob.size <= maxBytes)
        return new File([blob], file.name.replace(/\.[^.]+$/, "") + ".jpg", {
          type: "image/jpeg",
        });
    }
    throw new Error("图片压缩后仍过大，请分开拍摄后上传");
  } finally {
    canvas.width = canvas.height = 0;
    URL.revokeObjectURL(url);
  }
}
